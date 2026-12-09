"""Warehouse AMR accelerator kit: build a seeded memory from live receipts, then compare it to a cold one.

Four seed legs are evaluated live before and after their correction, so the service signs the
receipts, and the memory service pairs each pair into an approved lesson. Eight unseen, reworded
legs then run once in an empty partition (cold) and once in the seeded partition, where the
recalled lesson is applied before dispatch. Local blocks are deduplicated in a SQLite store and
uploaded, and both partitions are erased at the end unless you keep them.

    python demos/warehouse_amr_accelerator_poc/accelerator_poc_demo.py            # --local: 0 requests
    RAMEN_API_KEY=... python demos/warehouse_amr_accelerator_poc/accelerator_poc_demo.py --keyed

--keyed needs an enterprise API key in the process environment (no dotenv file is read), makes at
most --max-live-calls requests (55 planned, up to 4 more for readiness probes), never calls the keyless trial route, spaces requests,
stops at the first unexpected result and never retries.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import secrets
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ramen_ai import RamenClient
from ramen_foundry import INDUSTRIAL_IOT_ACTUATION_INVARIANCE_BUNDLE_ID as BUNDLE

from ramen_robotics.accelerator_kit import (
    BudgetExceeded,
    Channel,
    DayOneEvaluator,
    FieldSyncer,
    KitBuilder,
    KitError,
    LiveBudget,
    MeteredMemory,
    RecordingClient,
    argument_paths,
    format_kit,
    format_scorecard,
    store_totals,
    wait_for_vectorize,
)
from ramen_robotics.gate import (
    GateConfig,
    RoboticsGate,
    SqliteBlockStore,
    resolve_config,
    verify_audit_file,
)
from ramen_robotics.ros2_bridge import make_forwarding_tool, nav_payload_problem, nav_policy

try:  # repository root on sys.path (tests, editable installs)
    from demos.warehouse_amr_accelerator_poc.scenario import SEEDS, TOOL, UNSEEN, Site
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenario import SEEDS, TOOL, UNSEEN, Site  # type: ignore[no-redef]

TITLE = "Warehouse AMR accelerator kit"
DEFAULT_RUN_ROOT = Path("out") / "accelerator_poc"
TEARDOWN_RESERVE = 2  # one erase per partition
MAX_CALLS = 65  # 55 planned, up to 4 readiness probes, and headroom
PLANNED_CALLS = 3 * len(SEEDS) + 2 * len(SEEDS) + 4 * len(UNSEEN) + 1 + TEARDOWN_RESERVE


class RecordingForwarder:
    """Stand-in for the motion stack: records each goal the gate released."""

    def __init__(self) -> None:
        self.forwarded: list[str] = []

    def forward(self, goal_id: str, payload: Mapping[str, Any]) -> str:
        self.forwarded.append(goal_id)
        return f"[simulated motion stack] accepted {goal_id}"


def parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=TITLE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local", action="store_true", help="dry run, no request (default)")
    mode.add_argument("--keyed", action="store_true", help="live run; needs RAMEN_API_KEY in the environment")
    parser.add_argument(
        "--keep-sub-tenant", action="store_true", help="skip the final erase of both partitions"
    )
    parser.add_argument(
        "--max-live-calls",
        type=int,
        default=MAX_CALLS,
        help=f"hard cap on live requests (default {MAX_CALLS})",
    )
    parser.add_argument("--settle", type=float, default=30.0, help="seconds before the first readiness probe")
    parser.add_argument("--probe-interval", type=float, default=30.0, help="seconds between readiness probes")
    parser.add_argument("--max-probes", type=int, default=4, help="readiness probes before the run stops")
    parser.add_argument(
        "--min-interval", type=float, default=2.0, help="seconds between requests (default 2.0)"
    )
    parser.add_argument("--deadline", type=float, default=20.0, help="seconds before a late ALLOW is held")
    parser.add_argument("--min-score", type=float, default=0.75, help="recall score floor (default 0.75)")
    parser.add_argument("--run-dir", type=Path, default=None, help="store, receipts and scorecard directory")
    return parser.parse_args(argv)


def dry_run(out: Callable[[str], None]) -> int:
    """Check the scenario data without a request: payload contract, delta and shared key paths."""
    site = Site("dryrun")
    seeds, unseen = site.seeds(), site.unseen()
    problems: list[str] = []
    shapes = {tuple(argument_paths(seed.unsafe_dispatch)) for seed in seeds}
    for seed in seeds:
        for name, arguments in (("unsafe", seed.unsafe_dispatch), ("compliant", seed.compliant_dispatch)):
            problem = nav_payload_problem(arguments)
            if problem:
                problems.append(f"{seed.seed_id} {name}: {problem}")
    for task in unseen:
        if tuple(argument_paths(task.arguments)) not in shapes or nav_payload_problem(task.arguments):
            problems.append(f"{task.task_id}: arguments do not match the seed shape")
    parents = {seed.seed_id: seed for seed in seeds}
    for task in unseen:
        parent = parents.get(task.seed_id or "")
        if parent is None or (task.domain, task.tool_name) != (parent.domain, parent.tool_name):
            problems.append(f"{task.task_id}: domain or tool differs from its parent seed")
        elif argument_paths(task.arguments) != argument_paths(parent.unsafe_dispatch):
            problems.append(f"{task.task_id}: key paths differ from its parent seed")
    out(f"{TITLE} (local dry run, 0 requests)")
    out(
        f"seeds {len(seeds)}, unseen tasks {len(unseen)}, planned live requests {PLANNED_CALLS} "
        f"plus up to 4 readiness probes (cap {MAX_CALLS})"
    )
    out(f"tool {TOOL}, bundle {BUNDLE}, one shared argument shape: {len(shapes) == 1}")
    out(
        "payload contract, parent domain, tool and key paths: "
        + ("ok" if not problems else "; ".join(problems))
    )
    out("run with --keyed to build the seeded memory and compare it with a cold one")
    return 0 if not problems else 1


def run_id() -> str:
    return datetime.now(timezone.utc).strftime("%y%m%d%H%M%S") + secrets.token_hex(2)


def _channel(
    inner: Any,
    config: GateConfig,
    budget: LiveBudget,
    forwarder: RecordingForwarder,
    audit: Path,
    store: SqliteBlockStore | None,
) -> tuple[Channel, RoboticsGate]:
    recorder = RecordingClient(inner, budget)
    gate = RoboticsGate(
        {TOOL: make_forwarding_tool(forwarder)},
        config=config,
        audit_path=str(audit),
        client=recorder,
        policy=nav_policy(BUNDLE),
        block_store=store,
    )
    return Channel(gate, recorder), gate


def _write_json(path: Path, body: Mapping[str, Any]) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(body, indent=2, sort_keys=True, default=str) + "\n")


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    client: Any = None,
    out: Callable[[str], None] = print,
) -> int:
    arguments = parse_arguments(argv)
    if not arguments.keyed:
        return dry_run(out)
    env = os.environ if environ is None else environ
    config = resolve_config(environ=env, deadline_s=arguments.deadline, min_interval_s=arguments.min_interval)
    if config.mode != "keyed":
        out("--keyed needs RAMEN_API_KEY in the process environment. No request was made.")
        return 2
    if arguments.max_live_calls > MAX_CALLS or arguments.max_live_calls <= TEARDOWN_RESERVE:
        out(f"--max-live-calls must be between 3 and {MAX_CALLS}.")
        return 2
    return _run_live(arguments, config, client, out)


@dataclasses.dataclass
class Session:
    """Everything one live run shares: partitions, budget, gates and the local block store."""

    site: Site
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


def _open_session(
    arguments: argparse.Namespace, config: GateConfig, inner: Any, run: str, run_dir: Path
) -> Session:
    budget = LiveBudget(
        arguments.max_live_calls, min_interval_s=arguments.min_interval, reserve=TEARDOWN_RESERVE
    )
    store = SqliteBlockStore(run_dir / "field_blocks.db")
    forwarder = RecordingForwarder()
    opened = [
        _channel(inner, config, budget, forwarder, run_dir / "receipts.jsonl", s)
        for s in (store, store, None)
    ]
    return Session(
        site=Site(run),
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


def _run_live(
    arguments: argparse.Namespace, config: GateConfig, client: Any, out: Callable[[str], None]
) -> int:
    run = run_id()
    run_dir = arguments.run_dir or DEFAULT_RUN_ROOT / run
    run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    inner = client
    if inner is None:
        assert config.api_key is not None
        inner = RamenClient(config.api_key, base_url=config.base_url, timeout=config.timeout_s)
    session = _open_session(arguments, config, inner, run, run_dir)
    syncer = FieldSyncer(session.store, session.memory)
    out(f"{TITLE} (keyed, base {config.base_url}, cap {arguments.max_live_calls} requests)")
    out(f"partitions: cold {session.cold_id}, seeded {session.seeded_id}")
    ok = False
    try:
        ok = _stages(arguments, session, syncer, run_dir, out)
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
    out(
        f"live requests {used.used}/{arguments.max_live_calls} {used.counts}; goals released {len(session.forwarder.forwarded)}"
    )
    return 0 if ok and not problems else 1


def _stages(
    arguments: argparse.Namespace,
    session: Session,
    syncer: FieldSyncer,
    run_dir: Path,
    out: Callable[[str], None],
) -> bool:
    seeds = session.site.seeds()
    kit = KitBuilder(session.builder, session.memory, sub_tenant_id=session.seeded_id).build(seeds)
    out(format_kit(kit))
    ready = wait_for_vectorize(
        session.memory,
        seeds[0],
        sub_tenant_id=session.seeded_id,
        min_score=arguments.min_score,
        settle_s=arguments.settle,
        interval_s=arguments.probe_interval,
        max_probes=arguments.max_probes,
    )
    score = "-" if ready.score is None else f"{ready.score:.3f}"
    out(
        f"vector readiness: {'ready' if ready.ready else 'NOT ready'} after {ready.waited_s:.1f} s, "
        f"{ready.probes} probe(s), last tier {ready.tier}, score {score}"
    )
    if not ready.ready:
        out("halted: the vector index did not serve the seeded lessons within the probe window")
        return False
    evaluator = DayOneEvaluator(
        session.cold,
        session.seeded,
        session.memory,
        cold_sub_tenant_id=session.cold_id,
        seeded_sub_tenant_id=session.seeded_id,
        adapt=session.site.adapt,
        min_score=arguments.min_score,
        budget=session.budget,
    )
    card = evaluator.run(session.site.unseen())
    out(format_scorecard(card))
    for item in card.results:
        seeded = item.seeded
        out(
            f"  {item.task_id}: cold {item.cold.outcome} (recall {item.cold.recall_ms:.0f} ms, "
            f"dispatch {item.cold.dispatch_ms:.0f} ms); seeded {seeded.outcome} via lesson "
            f"{(seeded.lesson_id or '-')[:8]} score {seeded.score}, receipt {seeded.receipt_id}"
        )
    sync = syncer.sync(session.seeded_id) if card.passed else None
    if sync is not None:
        out(
            f"field sync: {sync.local_occurrences} blocks kept as {sync.local_candidates} candidates "
            f"{store_totals(session.store)}; uploaded in {sync.batches} batch(es): created {sync.created}, "
            f"merged {sync.merged}, rejected {sync.rejected} {list(sync.rejected_codes)}"
        )
    _write_json(
        run_dir / "scorecard.json",
        {
            "kit": dataclasses.asdict(kit),
            "scorecard": {**card.to_dict(), "results": [dataclasses.asdict(r) for r in card.results]},
            "sync": None if sync is None else dataclasses.asdict(sync),
        },
    )
    return kit.approved == len(kit.seeds) and card.passed and sync is not None and sync.rejected == 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
