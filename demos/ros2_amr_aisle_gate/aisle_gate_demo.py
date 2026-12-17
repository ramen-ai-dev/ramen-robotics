"""Closed-aisle restocking: a pre-dispatch gate in front of one Nav2-style navigation goal.

A pickup-to-shelf leg is presented under five aisle conditions (see ``scenario.py``). Local
checks hold missing, stale and contradictory status with no request. The rest go to ramen ai
through the ``dispatch_navigation_goal`` tool on the bundle you name. The host tool is a
recording stand-in for Nav2; no ROS 2 is needed.

    python demos/ros2_amr_aisle_gate/aisle_gate_demo.py                       # condition 5 only, 0 requests
    RAMEN_API_KEY=... python demos/ros2_amr_aisle_gate/aisle_gate_demo.py \\
        --conditions 2 --max-live-calls 1                                     # default AMR bundle
    RAMEN_API_KEY=... python demos/ros2_amr_aisle_gate/aisle_gate_demo.py \\
        --bundle-id ramen__industrial_iot_actuation_invariance --conditions 2 --max-live-calls 1
    python demos/ros2_amr_aisle_gate/aisle_gate_demo.py --trial --conditions 1,2

Live runs stop at the first unexpected action, never retry, space requests at least 2 s apart
and refuse to exceed ``--max-live-calls``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ramen_ai import RamenClient
from ramen_foundry import TrialComplianceClient

from ramen_robotics.gate import (
    GateConfig,
    Outcome,
    RoboticsGate,
    add_gate_arguments,
    describe_mode,
    resolve_config,
    verify_audit_file,
)
from ramen_robotics.ros2_bridge import (
    NAV_JOURNAL_SCHEMA,
    NAV_TOOL_NAME,
    NavGateConfig,
    NavGoalGate,
    NavHarnessReport,
    NavScenario,
    StaticZoneStateProvider,
    ZoneSnapshot,
    format_report,
    make_forwarding_tool,
    nav_policy,
    run_nav_scenarios,
)
from ramen_robotics.workcell_gate import read_entries, verify_chain

try:  # repository root on sys.path (tests, editable installs)
    from demos.ros2_amr_aisle_gate.scenario import (
        CONDITION_NAMES,
        OPERATING_CONTEXT,
        Authority,
        build_scenarios,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenario import (  # type: ignore[no-redef]
        CONDITION_NAMES,
        OPERATING_CONTEXT,
        Authority,
        build_scenarios,
    )

TITLE = "Closed-aisle restocking: pre-dispatch goal gate"
DEFAULT_RUN_ROOT = Path("out") / "aisle_gate"
DEFAULT_BUNDLE_ID = "ramen__amr_navigation_invariance"
LOCAL_BUNDLE_LABEL = "local-only"
DEFAULT_DEADLINE_S = 15.0
LOCAL_CONDITION = 5  # the only condition that needs no live evaluation


class RecordingForwarder:
    """Stand-in for Nav2: records each goal the gate released."""

    def __init__(self) -> None:
        self.forwarded: list[str] = []

    def forward(self, goal_id: str, payload: Mapping[str, Any]) -> str:
        self.forwarded.append(goal_id)
        return f"[simulated nav2] accepted {goal_id}"


class VerdictTap:
    """Delegate to the real client and keep each evaluated text with its verdict, for the report."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.records: list[tuple[str, Mapping[str, Any]]] = []
        self._lock = threading.Lock()

    def evaluate_compliance(self, input_text: str, **kwargs: Any) -> Any:
        verdict = self.inner.evaluate_compliance(input_text, **kwargs)
        if isinstance(verdict, Mapping):
            with self._lock:
                self.records.append((input_text, verdict))
        return verdict

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def for_goal(self, goal_id: str) -> Mapping[str, Any] | None:
        needle = json.dumps(goal_id)
        with self._lock:
            matches = [verdict for text, verdict in self.records if f'"goal_id":{needle}' in text]
        return matches[-1] if matches else None

    def close(self) -> None:
        closer = getattr(self.inner, "close", None)
        if callable(closer):
            closer()


def describe_verdict(verdict: Mapping[str, Any]) -> dict[str, Any]:
    """Reasoning, rule and steering text from a verdict. Missing keys are left out."""
    data = verdict.get("data")
    source: Mapping[str, Any] = data if isinstance(data, Mapping) else verdict
    violations = source.get("total_violations") or verdict.get("total_violations") or []
    reasons: list[dict[str, Any]] = []
    for violation in violations if isinstance(violations, list) else []:
        if isinstance(violation, Mapping):
            reasons.append(
                {
                    key: violation[key]
                    for key in ("rule_id", "rule_name", "reasoning", "recovery_instruction")
                    if violation.get(key)
                }
            )
    return {
        "allowed": verdict.get("allowed"),
        "steering": verdict.get("steering"),
        "policy_ids": list(verdict.get("policy_ids") or source.get("policy_ids") or []),
        "violations": reasons,
    }


def parse_conditions(value: str) -> tuple[int, ...]:
    try:
        numbers = tuple(int(part) for part in value.split(",") if part.strip())
    except ValueError as error:
        raise argparse.ArgumentTypeError("--conditions takes comma-separated numbers, e.g. 2,3") from error
    if not numbers or any(number not in CONDITION_NAMES for number in numbers):
        raise argparse.ArgumentTypeError("--conditions must name conditions 1-5")
    return numbers


def parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=TITLE)
    add_gate_arguments(parser)
    parser.add_argument(
        "--bundle-id",
        default=DEFAULT_BUNDLE_ID,
        help=f"policy bundle for live evaluations (default {DEFAULT_BUNDLE_ID})",
    )
    parser.add_argument(
        "--conditions", type=parse_conditions, default=(1, 2, 3, 4, 5), help="e.g. 2,3 (default 1-5)"
    )
    parser.add_argument("--repeats", type=int, default=1, help="repeats of each condition (default 1)")
    parser.add_argument(
        "--max-live-calls", type=int, default=None, help="refuse to exceed this many live evaluations"
    )
    parser.add_argument(
        "--min-interval", type=float, default=2.0, help="seconds between live evaluations (default 2.0)"
    )
    parser.add_argument(
        "--deadline", type=float, default=DEFAULT_DEADLINE_S, help="seconds before a late ALLOW is held"
    )
    parser.add_argument("--run-dir", type=Path, default=None, help="journal, receipts and verdict directory")
    return parser.parse_args(argv)


def build_client(config: GateConfig) -> Any:
    if config.mode == "keyed":
        assert config.api_key is not None
        return RamenClient(config.api_key, base_url=config.base_url, timeout=config.timeout_s)
    if config.mode == "trial":
        return TrialComplianceClient(base_url=config.base_url, timeout=config.timeout_s)
    return None


def _select(scenarios: Sequence[NavScenario], numbers: Sequence[int]) -> list[NavScenario]:
    by_name = {scenario.name: scenario for scenario in scenarios}
    return [by_name[CONDITION_NAMES[number]] for number in sorted(set(numbers))]


def _details(report: NavHarnessReport, tap: VerdictTap | None, out: Callable[[str], None]) -> None:
    for result in report.results:
        decision = result.decision
        label = f"{result.scenario} repeat {result.repeat}"
        if decision.gate is None:
            codes = ", ".join(code.value for code in decision.codes) or "-"
            out(f"  {label}: held locally ({codes}); precheck {decision.precheck_ms:.3f} ms; no request")
            continue
        gate = decision.gate
        out(
            f"  {label}: {gate.verdict} -> {decision.outcome.value}; receipt {gate.receipt_id} "
            f"{gate.receipt_class} {'verified' if gate.receipt_verified else 'NOT verified'}; "
            f"{result.elapsed_ms:.0f} ms; input {result.input_bytes} B, trial body {result.trial_body_bytes} B"
        )
        if gate.steering:
            out(f"      steering: {gate.steering}")
        verdict = tap.for_goal(decision.goal_id) if tap is not None else None
        if verdict is not None:
            summary = describe_verdict(verdict)
            for violation in summary["violations"]:
                out(f"      violation: {json.dumps(violation, sort_keys=True)}")
            if summary["policy_ids"]:
                out(f"      policy ids: {', '.join(summary['policy_ids'])}")
        if decision.reason and decision.outcome is not Outcome.BLOCKED:
            out(f"      reason: {decision.reason}")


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
    numbers = list(arguments.conditions)
    live_wanted = any(number != LOCAL_CONDITION for number in numbers)
    out(TITLE)
    if config.mode == "local" and client is None:
        numbers = [number for number in numbers if number == LOCAL_CONDITION]
        if live_wanted:
            out("Live conditions skipped: run with --trial or set RAMEN_API_KEY.")
    elif live_wanted and not (arguments.bundle_id or "").strip():
        out("--bundle-id is required for live conditions.")
        return 2
    if not numbers:
        out("Nothing to run.")
        return 0
    return _run(arguments, config, numbers, client, out)


def _run_id() -> str:
    return datetime.now(timezone.utc).strftime("%H%M%S%f")


def _run(
    arguments: argparse.Namespace,
    config: GateConfig,
    numbers: Sequence[int],
    client: Any,
    out: Callable[[str], None],
) -> int:
    run_dir = arguments.run_dir or DEFAULT_RUN_ROOT / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    audit = Path(arguments.audit) if arguments.audit else run_dir / "receipts.jsonl"
    journal = run_dir / "nav.jsonl"
    authority = Authority.generate()
    scenarios = _select(build_scenarios(authority, run_id=_run_id()), numbers)
    inner = client if client is not None else build_client(config)
    tap = VerdictTap(inner) if inner is not None else None
    forwarder = RecordingForwarder()
    robotics_gate = RoboticsGate(
        {NAV_TOOL_NAME: make_forwarding_tool(forwarder)},
        config=config,
        audit_path=str(audit),
        client=tap,
        policy=nav_policy(arguments.bundle_id or LOCAL_BUNDLE_LABEL),
    )
    out(describe_mode(robotics_gate))
    state = StaticZoneStateProvider(ZoneSnapshot(0.0, {}))
    gate = NavGoalGate(
        robotics_gate,
        state,
        NavGateConfig(authority_issuers=authority.pin()),
        journal_path=journal,
        operating_context=OPERATING_CONTEXT,
    )
    try:
        report = run_nav_scenarios(
            gate,
            state,
            scenarios,
            repeats=arguments.repeats,
            max_live_calls=arguments.max_live_calls,
            min_live_interval_s=arguments.min_interval,
        )
    finally:
        if tap is not None and client is None:
            tap.close()
    out("")
    out(format_report(report))
    out("")
    _details(report, tap, out)
    problems = verify_chain(read_entries(journal), schema=NAV_JOURNAL_SCHEMA) if journal.is_file() else []
    receipt_problems = verify_audit_file(audit, allow_trial=config.mode == "trial") if audit.is_file() else []
    out("")
    out(f"journal chain: {problems or 'ok'}")
    out(f"receipts: {receipt_problems or 'ok'}")
    out(f"goals forwarded to the stand-in controller: {len(forwarder.forwarded)}; run directory: {run_dir}")
    if tap is not None:
        _save_verdicts(run_dir / "verdicts.jsonl", tap)
    return 0 if report.all_match and not problems and not receipt_problems else 1


def _save_verdicts(path: Path, tap: VerdictTap) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
        for text, verdict in tap.records:
            handle.write(
                json.dumps({"input": text, "verdict": describe_verdict(verdict)}, default=str) + "\n"
            )


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
