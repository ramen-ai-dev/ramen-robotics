"""Wiring shared by both modes of the demo: partitions, budget, gates, store, teardown and receipts check."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import secrets
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ramen_ai import RamenClient

from ramen_robotics.accelerator_kit import (
    BudgetExceeded,
    Channel,
    FieldSyncer,
    KitError,
    LiveBudget,
    MeteredMemory,
    RecordingClient,
)
from ramen_robotics.gate import GateConfig, RoboticsGate, SqliteBlockStore, verify_audit_file
from ramen_robotics.ros2_bridge import make_forwarding_tool, nav_policy

try:  # repository root on sys.path (tests, editable installs)
    from demos.warehouse_amr_accelerator_poc.scenario import TOOL
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenario import TOOL  # type: ignore[no-redef]

BUNDLE = "ramen__amr_navigation_invariance"
DEFAULT_RUN_ROOT = Path("out") / "accelerator_poc"
TEARDOWN_RESERVE = 2  # one erase per partition
MAX_CALLS = 65

Stages = Callable[[argparse.Namespace, "Session", FieldSyncer, Path, Callable[[str], None]], bool]


class RecordingForwarder:
    """Stand-in for the motion stack: records each goal the gate released."""

    def __init__(self) -> None:
        self.forwarded: list[str] = []

    def forward(self, goal_id: str, payload: Mapping[str, Any]) -> str:
        self.forwarded.append(goal_id)
        return f"[simulated motion stack] accepted {goal_id}"


@dataclasses.dataclass
class Session:
    """Everything one live run shares: partitions, budget, gates and the local block store."""

    site: Any
    cold_id: str
    seeded_id: str
    budget: LiveBudget
    memory: MeteredMemory
    store: SqliteBlockStore
    builder: Channel
    cold: Channel
    seeded: Channel
    gates: list[RoboticsGate]
    forwarder: RecordingForwarder


def run_id() -> str:
    return datetime.now(timezone.utc).strftime("%y%m%d%H%M%S") + secrets.token_hex(2)


def write_json(path: Path, body: Mapping[str, Any]) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(body, indent=2, sort_keys=True, default=str) + "\n")


def _channel(
    inner: Any,
    config: GateConfig,
    budget: LiveBudget,
    forwarder: RecordingForwarder,
    audit: Path,
    store: SqliteBlockStore | None,
    *,
    bundle_id: str = BUNDLE,
) -> tuple[Channel, RoboticsGate]:
    recorder = RecordingClient(inner, budget)
    gate = RoboticsGate(
        {TOOL: make_forwarding_tool(forwarder)},
        config=config,
        audit_path=str(audit),
        client=recorder,
        policy=nav_policy(bundle_id),
        block_store=store,
    )
    return Channel(gate, recorder), gate


def open_session(
    arguments: argparse.Namespace, config: GateConfig, inner: Any, run: str, run_dir: Path, site: Any
) -> Session:
    budget = LiveBudget(
        arguments.max_live_calls, min_interval_s=arguments.min_interval, reserve=TEARDOWN_RESERVE
    )
    store = SqliteBlockStore(run_dir / "field_blocks.db")
    forwarder = RecordingForwarder()
    bundle_id = getattr(arguments, "bundle_id", BUNDLE)
    opened = [
        _channel(inner, config, budget, forwarder, run_dir / "receipts.jsonl", s, bundle_id=bundle_id)
        for s in (store, store, None)
    ]
    return Session(
        site=site,
        cold_id=f"kit-cold-{run}",
        seeded_id=f"kit-seeded-{run}",
        budget=budget,
        memory=MeteredMemory(inner.memory, budget),
        store=store,
        builder=opened[0][0],
        cold=opened[1][0],
        seeded=opened[2][0],
        gates=[gate for _, gate in opened],
        forwarder=forwarder,
    )


def run_live(
    arguments: argparse.Namespace,
    config: GateConfig,
    client: Any,
    out: Callable[[str], None],
    *,
    title: str,
    make_site: Callable[[str], Any],
    stages: Stages,
) -> int:
    """Open a session, run ``stages``, always erase both partitions (unless kept), re-verify the receipts."""
    run = run_id()
    run_dir = arguments.run_dir or DEFAULT_RUN_ROOT / run
    run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    inner = client
    if inner is None:
        assert config.api_key is not None
        inner = RamenClient(config.api_key, base_url=config.base_url, timeout=config.timeout_s)
    session = open_session(arguments, config, inner, run, run_dir, make_site(run))
    syncer = FieldSyncer(session.store, session.memory)
    out(f"{title} (keyed, base {config.base_url}, cap {arguments.max_live_calls} requests)")
    out(f"partitions: cold {session.cold_id}, seeded {session.seeded_id}")
    ok = False
    try:
        ok = stages(arguments, session, syncer, run_dir, out)
    except (KitError, BudgetExceeded) as error:
        out(f"stopped: {error}")
    finally:
        pair = (session.cold_id, session.seeded_id)
        erased = () if arguments.keep_sub_tenant else syncer.erase(pair)
        for outcome in erased:
            status = (
                ("ok, partition was never written" if outcome.already_absent else "ok")
                if outcome.erased
                else outcome.error
            )
            out(f"erase {outcome.sub_tenant_id}: {status}, lessons removed {outcome.lessons_removed}")
        if arguments.keep_sub_tenant:
            out(f"kept partitions {pair[0]} and {pair[1]}; erase them later with the memory API")
        ok = ok and all(item.erased for item in erased)
        for gate in session.gates:
            gate.close()
        session.store.close()
        if client is None:
            inner.close()
    audit = run_dir / "receipts.jsonl"
    problems = verify_audit_file(audit) if audit.is_file() else []
    out(f"receipts re-verified from {audit.name}: {problems or 'ok'}")
    used = session.budget
    released = len(session.forwarder.forwarded)
    out(f"live requests {used.used}/{arguments.max_live_calls} {used.counts}; goals released {released}")
    return 0 if ok and not problems else 1
