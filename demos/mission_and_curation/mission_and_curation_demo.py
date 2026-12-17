"""Mission gating and offline trajectory curation on one gate core.

Part 1 decides nine mission plans for three platform profiles (flying, wheeled, surface) with the
same code. Local checks hold six of them with no request; the three clean plans go to ramen ai
through ``dispatch_mission_plan`` on the bundle you name. Part 2 screens a small synthetic episode
index (``episodes.jsonl``, Apache-2.0, written for this repository): the local screen rejects five
episodes with no request and three go to ramen ai. The host tools are recording stand-ins.

    python demos/mission_and_curation/mission_and_curation_demo.py                  # 0 requests
    python demos/mission_and_curation/mission_and_curation_demo.py --trial          # up to 6 requests
    RAMEN_API_KEY=... python demos/mission_and_curation/mission_and_curation_demo.py --max-live-calls 6
    python demos/mission_and_curation/mission_and_curation_demo.py --trial --backend foundry --skip missions

Live runs stop at the first unexpected hold, never retry, space requests at least ``--min-interval``
seconds apart and refuse to exceed ``--max-live-calls``.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ramen_robotics.gate import (
    GateConfig,
    Outcome,
    RoboticsGate,
    SqliteBlockStore,
    add_gate_arguments,
    describe_mode,
    resolve_config,
    verify_audit_file,
)
from ramen_robotics.mission_and_data import (
    CURATION_JOURNAL_SCHEMA,
    MISSION_JOURNAL_SCHEMA,
    MISSION_TOOL_NAME,
    CurationReport,
    CurationStatus,
    DataExtraMissingError,
    Episode,
    EpisodeLimits,
    FoundryEpisodeEvaluator,
    GateEpisodeEvaluator,
    MissionGate,
    RecordingKeepSink,
    StaticPlatformStateProvider,
    TrajectoryCurator,
    episode_policy,
    make_keep_tool,
    make_upload_tool,
    mission_policy,
    read_csv,
    read_jsonl,
    write_curated,
    write_manifest,
    write_summary,
)
from ramen_robotics.workcell_gate import read_entries, verify_chain

try:  # repository root on sys.path (tests, editable installs)
    from demos.mission_and_curation.scenario import (
        EPISODE_LIMITS,
        EPISODES_FILE,
        EXPECTED_EPISODE_CODES,
        OPERATING_CONTEXT,
        Authority,
        MissionScenario,
        build_missions,
        build_profiles,
        gate_config,
        telemetry,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenario import (  # type: ignore[no-redef]
        EPISODE_LIMITS,
        EPISODES_FILE,
        EXPECTED_EPISODE_CODES,
        OPERATING_CONTEXT,
        Authority,
        MissionScenario,
        build_missions,
        build_profiles,
        gate_config,
        telemetry,
    )

TITLE = "Mission gating and offline trajectory curation"
DEFAULT_BUNDLE_ID = "ramen__amr_navigation_invariance"
DEFAULT_RUN_ROOT = Path("out") / "mission_and_curation"
DEFAULT_DEADLINE_S = 15.0
LIVE_OUTCOMES = {Outcome.RELEASED, Outcome.BLOCKED}


class RecordingUploader:
    """Stand-in for the platform link: records each mission the gate released."""

    def __init__(self) -> None:
        self.uploaded: list[str] = []

    def upload(self, mission_id: str, payload: Mapping[str, Any]) -> str:
        self.uploaded.append(mission_id)
        return f"[simulated link] accepted {mission_id}"


@dataclass
class Budget:
    """Live requests the demo may still make. ``None`` means no limit."""

    remaining: int | None

    def has_room(self) -> bool:
        return self.remaining is None or self.remaining > 0

    def spend(self, count: int) -> None:
        if self.remaining is not None:
            self.remaining = max(0, self.remaining - count)


def parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=TITLE)
    add_gate_arguments(parser)
    parser.add_argument(
        "--bundle-id",
        default=DEFAULT_BUNDLE_ID,
        help=f"policy bundle for live evaluations (default {DEFAULT_BUNDLE_ID})",
    )
    parser.add_argument(
        "--backend", choices=("gate", "foundry"), default="gate", help="episode evaluation backend"
    )
    parser.add_argument("--skip", choices=("missions", "episodes"), default=None, help="run only one part")
    parser.add_argument(
        "--max-live-calls", type=int, default=None, help="refuse to exceed this many live evaluations"
    )
    parser.add_argument(
        "--min-interval", type=float, default=2.0, help="seconds between live evaluations (default 2.0)"
    )
    parser.add_argument(
        "--deadline", type=float, default=DEFAULT_DEADLINE_S, help="seconds before a late ALLOW is held"
    )
    parser.add_argument(
        "--run-dir", type=Path, default=None, help="journals, receipts and curated output directory"
    )
    parser.add_argument(
        "--input", type=Path, default=None, help="curate this file instead of the bundled index"
    )
    parser.add_argument("--format", choices=("jsonl", "csv"), default="jsonl", help="format of --input")
    parser.add_argument("--id-field", default="episode_id", help="identifier field of --input")
    parser.add_argument(
        "--text-fields", default="task,annotation", help="comma-separated text fields of --input"
    )
    parser.add_argument("--path-field", default="trajectory", help="path field of --input ('' for none)")
    parser.add_argument("--dt-field", default="dt_s", help="time-step field of --input ('' for none)")
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    client: Any = None,
    out: Callable[[str], None] = print,
) -> int:
    arguments = parse_arguments(argv)
    config = resolve_config(
        trial=arguments.trial,
        environ=environ,
        deadline_s=arguments.deadline,
        min_interval_s=arguments.min_interval,
    )
    if arguments.backend == "foundry" and arguments.block_store:
        out("--block-store needs the gate backend: the foundry backend cannot record blocks.")
        return 2
    run_dir = arguments.run_dir or DEFAULT_RUN_ROOT / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    audit = Path(arguments.audit) if arguments.audit else run_dir / "receipts.jsonl"
    store = SqliteBlockStore(arguments.block_store) if arguments.block_store else None
    budget = Budget(arguments.max_live_calls)
    out(TITLE)
    code = 0
    gates: list[RoboticsGate] = []
    try:
        if arguments.skip != "missions":
            code |= _missions(arguments, config, client, run_dir, audit, store, budget, gates, out)
        if arguments.skip != "episodes":
            code |= _episodes(arguments, config, client, run_dir, audit, store, budget, gates, out)
        receipt_problems = (
            verify_audit_file(audit, allow_trial=config.mode == "trial") if audit.is_file() else []
        )
        out(f"receipts: {receipt_problems or 'ok'}")
        out(f"run directory: {run_dir}")
        if store is not None:
            out(f"block candidates kept: {store.count()}")
        return 2 if code & 2 else 1 if code or receipt_problems else 0
    finally:
        for gate in gates:
            gate.close()
        if store is not None:
            store.close()


def _gate(
    tools: Mapping[str, Any],
    config: GateConfig,
    client: Any,
    audit: Path,
    store: SqliteBlockStore | None,
    policy: Any,
) -> RoboticsGate:
    return RoboticsGate(
        tools, config=config, audit_path=str(audit), client=client, policy=policy, block_store=store
    )


# -- part 1: missions ----------------------------------------------------------------------------


def _missions(
    arguments: argparse.Namespace,
    config: GateConfig,
    client: Any,
    run_dir: Path,
    audit: Path,
    store: SqliteBlockStore | None,
    budget: Budget,
    gates: list[RoboticsGate],
    out: Callable[[str], None],
) -> int:
    uploader = RecordingUploader()
    robotics = _gate(
        {MISSION_TOOL_NAME: make_upload_tool(uploader)},
        config,
        client,
        audit,
        store,
        mission_policy(arguments.bundle_id),
    )
    gates.append(robotics)
    out(describe_mode(robotics))
    out("")
    out("Part 1: mission plans (one gate, three platform profiles)")
    now = time.time()
    authority = Authority.generate()
    profiles = build_profiles()
    provider = StaticPlatformStateProvider()
    gate_by_profile = {
        name: MissionGate(
            robotics,
            provider,
            gate_config(profile, authority),
            journal_path=run_dir / f"mission-{name}.jsonl",
            operating_context=OPERATING_CONTEXT,
        )
        for name, profile in profiles.items()
    }
    run_id = datetime.now(timezone.utc).strftime("%H%M%S%f")
    scenarios = build_missions(authority, now, run_id)
    skipped: set[str] = set()
    status = 0
    stopped = False
    for scenario in scenarios:
        live = scenario.expect is None
        if (live and (stopped or not budget.has_room())) or scenario.after in skipped:
            skipped.add(scenario.name)
            out(f"  {scenario.name}: skipped (live budget or allowance used up)")
            continue
        provider.set(telemetry(profiles[scenario.profile], time.time(), stale=scenario.stale_telemetry))
        decision = gate_by_profile[scenario.profile].submit(scenario.plan)
        if decision.gate is not None and config.mode != "local":
            budget.spend(1)
        status |= _report_mission(scenario, decision, config, out)
        if decision.outcome is Outcome.HOLD_TRIAL_LIMIT:
            stopped = True
            out("  Partial run: the trial allowance is used up; live plans are skipped.")
    out(f"  plans uploaded to the stand-in link: {len(uploader.uploaded)}")
    for name in profiles:
        path = run_dir / f"mission-{name}.jsonl"
        problems = verify_chain(read_entries(path), schema=MISSION_JOURNAL_SCHEMA) if path.is_file() else []
        if problems:
            out(f"  journal chain {name}: {problems}")
            status |= 1
    out(f"  journal chains: {'ok' if not status & 1 else 'see above'}")
    return status


def _report_mission(
    scenario: MissionScenario, decision: Any, config: GateConfig, out: Callable[[str], None]
) -> int:
    codes = ", ".join(code.value for code in decision.codes) or "-"
    head = f"  {scenario.name} [{scenario.profile}]"
    if scenario.expect is not None:
        ok = decision.outcome is Outcome.LOCAL_BLOCK and scenario.expect in {c.value for c in decision.codes}
        out(
            f"{head}: {decision.action.value} ({codes}); {decision.precheck_ms:.3f} ms; no request"
            + ("" if ok else "  UNEXPECTED")
        )
        return 0 if ok else 1
    if config.mode == "local":
        ok = decision.outcome is Outcome.HOLD_UNAVAILABLE
        out(
            f"{head}: held, no live evaluation in local mode; run with --trial or set RAMEN_API_KEY"
            + ("" if ok else "  UNEXPECTED")
        )
        return 0 if ok else 1
    gate = decision.gate
    if gate is None:
        out(f"{head}: held locally ({codes})  UNEXPECTED")
        return 1
    out(
        f"{head}: {gate.verdict} -> {decision.outcome.value}; receipt {gate.receipt_id} {gate.receipt_class} "
        f"{'verified' if gate.receipt_verified else 'NOT verified'}; {gate.latency_ms:.0f} ms"
    )
    if gate.steering:
        out(f"      steering: {gate.steering}")
    if decision.outcome is Outcome.HOLD_TRIAL_LIMIT:
        return 0
    return 0 if decision.outcome in LIVE_OUTCOMES and gate.receipt_verified else 1


# -- part 2: episodes ----------------------------------------------------------------------------


def _episodes(
    arguments: argparse.Namespace,
    config: GateConfig,
    client: Any,
    run_dir: Path,
    audit: Path,
    store: SqliteBlockStore | None,
    budget: Budget,
    gates: list[RoboticsGate],
    out: Callable[[str], None],
) -> int:
    out("")
    out("Part 2: offline trajectory curation and episode review")
    bundled = arguments.input is None
    episodes = _read(arguments, bundled)
    journal = run_dir / "curation.jsonl"
    evaluator: Any
    if config.mode == "local" and client is None:
        evaluator = None
        out("  local mode: the local screen runs; the episodes that pass it are held, with no request")
    elif arguments.backend == "foundry":
        if arguments.skip == "missions":
            out(f"Mode: {config.mode} | episodes through ramen foundry data filtration")
        try:
            evaluator = FoundryEpisodeEvaluator(
                (arguments.bundle_id,),
                client=client,
                trial=config.mode == "trial",
                api_key=config.api_key,
                timeout=config.timeout_s,
                min_interval_s=arguments.min_interval,
            )
        except DataExtraMissingError as error:
            out(f"  {error}")
            return 2
    else:
        sink = RecordingKeepSink()
        gate = _gate(
            {"screen_training_episode": make_keep_tool(sink)},
            config,
            client,
            audit,
            store,
            episode_policy(arguments.bundle_id),
        )
        gates.append(gate)
        if arguments.skip == "missions":
            out(describe_mode(gate))
        evaluator = GateEpisodeEvaluator(gate)
    curator = TrajectoryCurator(
        evaluator, EPISODE_LIMITS if bundled else EpisodeLimits(), journal_path=journal
    )
    report = curator.curate(episodes, max_live=budget.remaining)
    budget.spend(report.live_requests)
    status = _report_episodes(report, bundled, out)
    curated = run_dir / f"curated.{arguments.format if not bundled else 'jsonl'}"
    count = write_curated(curated, report, episodes, fmt=arguments.format if not bundled else "jsonl")
    rejected = write_manifest(run_dir / "rejected.jsonl", report)
    write_summary(run_dir / "summary.json", report)
    out(
        f"  curated rows: {count}; manifest lines (not kept): {rejected}; live requests: {report.live_requests}"
    )
    problems = (
        verify_chain(read_entries(journal), schema=CURATION_JOURNAL_SCHEMA) if journal.is_file() else []
    )
    out(f"  journal chain: {problems or 'ok'}")
    return status | (1 if problems else 0)


def _read(arguments: argparse.Namespace, bundled: bool) -> list[Episode]:
    path = EPISODES_FILE if bundled else arguments.input
    reader = read_jsonl if bundled or arguments.format == "jsonl" else read_csv
    names = [name.strip() for name in arguments.text_fields.split(",") if name.strip()]
    return list(
        reader(
            path,
            id_field=arguments.id_field,
            text_fields=names,
            path_field=arguments.path_field or None,
            dt_field=arguments.dt_field or None,
        )
    )


def _report_episodes(report: CurationReport, bundled: bool, out: Callable[[str], None]) -> int:
    status = 0
    for position, verdict in enumerate(report.verdicts):
        codes = ", ".join(verdict.codes) or "-"
        receipt = f"; receipt {verdict.receipt_id} {verdict.receipt_class}" if verdict.receipt_id else ""
        flag = ""
        if bundled and not _expected(position, verdict):
            flag, status = "  UNEXPECTED", 1
        out(
            f"  episode {verdict.episode_id} (row {position + 1}): {verdict.status.value} ({codes}){receipt}{flag}"
        )
        if verdict.steering:
            out(f"      steering: {verdict.steering}")
    if any("HOLD_TRIAL_LIMIT" in verdict.codes for verdict in report.verdicts):
        out(
            "  Partial run: the trial allowance is used up. Run again with the same --run-dir to decide the held episodes."
        )
    counts = report.counts()
    out("  " + ", ".join(f"{name} {count}" for name, count in counts.items()))
    return status


def _expected(position: int, verdict: Any) -> bool:
    code = EXPECTED_EPISODE_CODES.get(position)
    if code is not None:
        return bool(verdict.status is CurationStatus.REJECTED_LOCAL and code in verdict.codes)
    if verdict.status in (CurationStatus.KEPT, CurationStatus.REJECTED_LIVE):
        return True
    # a local run, a used-up allowance or a budget stop holds the live episodes without a verdict
    return bool(
        verdict.status is CurationStatus.HELD
        and set(verdict.codes) <= {"NOT_EVALUATED", "HOLD_TRIAL_LIMIT", "BUDGET_REACHED"}
    )


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
