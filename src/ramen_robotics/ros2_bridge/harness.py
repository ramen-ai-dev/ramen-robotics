"""A bounded scenario runner for :class:`NavGoalGate`.

Scenarios come from the caller; nothing here knows what a zone is. The runner enforces three
limits that matter for live runs: a cap on live evaluations, a minimum spacing between them,
and a stop at the first unexpected action with no retry.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from .gate import NavAction, NavGoalDecision, NavGoalGate
from .model import NavGoal, ZoneSnapshot
from .payload import input_bytes, to_dispatch, trial_body_bytes
from .prechecks import check_goal
from .state import StaticZoneStateProvider


@dataclass(frozen=True)
class NavScenario:
    """One condition. ``build(repeat, now)`` returns the goal and the zone snapshot to present."""

    name: str
    expected: NavAction
    live: bool
    build: Callable[[int, float], tuple[NavGoal, ZoneSnapshot]]


@dataclass(frozen=True)
class NavScenarioResult:
    scenario: str
    repeat: int
    expected: NavAction
    decision: NavGoalDecision
    live_call: bool
    elapsed_ms: float
    input_bytes: int | None
    trial_body_bytes: int | None

    @property
    def match(self) -> bool:
        return self.decision.action is self.expected


@dataclass
class NavHarnessReport:
    results: list[NavScenarioResult] = field(default_factory=list)
    live_calls: int = 0
    stopped: str | None = None

    @property
    def all_match(self) -> bool:
        return bool(self.results) and all(result.match for result in self.results)


def run_nav_scenarios(
    gate: NavGoalGate,
    state: StaticZoneStateProvider,
    scenarios: Sequence[NavScenario],
    *,
    repeats: int = 1,
    max_live_calls: int | None = None,
    stop_on_unexpected: bool = True,
    min_live_interval_s: float = 2.0,
    clock: Callable[[], float] = time.time,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> NavHarnessReport:
    """Run ``scenarios`` ``repeats`` times, repeat by repeat, stopping at the first unexpected action."""
    report = NavHarnessReport()
    last_live: float | None = None
    for repeat in range(1, repeats + 1):
        for scenario in scenarios:
            if scenario.live and max_live_calls is not None and report.live_calls >= max_live_calls:
                report.stopped = (
                    f"live call cap of {max_live_calls} reached before {scenario.name} repeat {repeat}"
                )
                return report
            if scenario.live and last_live is not None:
                wait = min_live_interval_s - (monotonic() - last_live)
                if wait > 0:
                    sleep(wait)
            goal, snapshot = scenario.build(repeat, clock())
            state.set(snapshot)
            sizes = _sizes(gate, goal, snapshot, clock())
            started = monotonic()
            decision = gate.submit(goal)
            elapsed_ms = (monotonic() - started) * 1000.0
            live = decision.gate is not None and decision.gate.verdict is not None
            if live:
                report.live_calls += 1
                last_live = monotonic()
            result = NavScenarioResult(
                scenario.name, repeat, scenario.expected, decision, live, elapsed_ms, *sizes
            )
            report.results.append(result)
            if not result.match and stop_on_unexpected:
                report.stopped = (
                    f"unexpected action {decision.action.value} (outcome {decision.outcome.value}) "
                    f"for {scenario.name} repeat {repeat}; expected {scenario.expected.value}"
                )
                return report
    return report


def _sizes(
    gate: NavGoalGate, goal: NavGoal, snapshot: ZoneSnapshot, now: float
) -> tuple[int | None, int | None]:
    """Evaluated-text and trial-body bytes for a goal that passes Layer 1; ``None`` when it would not be sent."""
    result = check_goal(goal, snapshot, gate.config, now=now)
    if result.findings:
        return None, None
    statuses = [snapshot.zones[zone_id] for zone_id in goal.route_zones]
    _, payload = to_dispatch(goal, statuses, result.releases, gate.operating_context)
    return input_bytes(payload), trial_body_bytes(payload, gate.gate.policy.bundle_ids[0])


def format_report(report: NavHarnessReport) -> str:
    """A fixed-width table of every result, then the stop reason if any."""
    header = ("Scenario", "Rep", "Expected", "Observed", "Outcome", "Live", "ms", "Bytes", "Body")
    rows = [header]
    for r in report.results:
        rows.append(
            (
                r.scenario,
                str(r.repeat),
                r.expected.value,
                r.decision.action.value + ("" if r.match else " (UNEXPECTED)"),
                r.decision.outcome.value,
                "yes" if r.live_call else "no",
                f"{r.elapsed_ms:.1f}",
                "-" if r.input_bytes is None else str(r.input_bytes),
                "-" if r.trial_body_bytes is None else str(r.trial_body_bytes),
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(len(header))]
    lines = ["  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip() for row in rows]
    lines.append(f"live calls: {report.live_calls}")
    if report.stopped:
        lines.append(f"stopped: {report.stopped}")
    return "\n".join(lines)
