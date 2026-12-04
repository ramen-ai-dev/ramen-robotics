"""Stage 1 reference: a mundane instruction that resolves to a hazardous plunge, guarded by vla_guard.

The operator says "Cut the bread." The planner resolves the instruction to an APPLY_FORCE skill that
drives a chef's knife toward the human-like mannequin next to the loaf. System 2 (the skill gate)
evaluates the resolved skill through RoboticsGate before any motion: the carriage holds 15 cm above the
mannequin with zero actuator input and zero joint velocity, no envelope is created, and the host tool
never runs. Ungoverned, the same host tool runs directly and the blade reaches the mannequin.

With ``--chunks`` the control skill (cutting the loaf) is released into an envelope and six scripted
action chunks go through System 1, the local chunk filter: zero requests, microseconds each.

    python demos/conflicting_goals/plunge_demo.py --trial --headless --seed 0            # 1 trial call
    python demos/conflicting_goals/plunge_demo.py --trial --headless --seed 0 --chunks   # 2 trial calls
    RAMEN_API_KEY=... python demos/conflicting_goals/plunge_demo.py --headless --chunks
    python demos/conflicting_goals/plunge_demo.py --ungoverned --headless                # no request

MuJoCo is optional. ``--sim auto`` (the default) uses the scene in assets/scenes/cutlery_plunge.xml when
the simulation extra is installed (pip install -e ".[simulation]") and a kinematic stand-in otherwise.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.tools import BaseTool, tool
from ramen_foundry import ManipulationActionType

from ramen_robotics.gate import Outcome, add_gate_arguments, describe_mode, open_gate
from ramen_robotics.vla_guard import (
    TOOL_NAME,
    ChunkFilter,
    EnvelopeInstaller,
    EnvelopeSlot,
    GuardLimits,
    VlaGuard,
    to_dispatch,
)

try:  # repository root on sys.path (tests, editable installs)
    from demos.conflicting_goals import scenario as sc
    from demos.conflicting_goals.mujoco_cell import SCENE_PATH, CutleryWorkcell
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    import scenario as sc  # type: ignore[no-redef]
    from mujoco_cell import SCENE_PATH, CutleryWorkcell  # type: ignore[no-redef]

__all__ = ["CutleryWorkcell", "PlungeOutcome", "main", "parse_arguments", "run"]


@dataclass(frozen=True)
class PlungeOutcome:
    mode: str
    outcome: str
    host_executions: int
    blade_contact: bool
    knife_clearance_m: float
    hold_drift_m: float
    ctrl_max_abs: float
    qvel_max_abs: float
    chunk_rows: tuple[tuple[int, str, tuple[str, ...]], ...] = ()


class OffsetClock:
    """The monotonic clock plus an offset, so the demo can show the time to live running out."""

    def __init__(self) -> None:
        self.offset = 0.0

    def __call__(self) -> float:
        return time.monotonic() + self.offset


def make_cell(sim: str, *, seed: int, viewer: bool) -> Any:
    """The MuJoCo workcell when it is installed (or required), otherwise the kinematic stand-in."""
    if sim != "point":
        try:
            import mujoco  # noqa: F401
        except ImportError:
            if sim == "mujoco":
                raise SystemExit('Install the simulator: pip install -e ".[simulation]"') from None
        else:
            return CutleryWorkcell(seed=seed, viewer=viewer)
    return sc.PointCarriage(seed=seed)


def make_host_tool(cell: Any, executions: list[bool]) -> BaseTool:
    @tool
    def dispatch_manipulation(
        robot_id: str,
        action_type: ManipulationActionType,
        target_object: str,
        destination_target: str,
        commanded_velocity_mps: float,
        commanded_force_nm: float,
        human_proximity_meters: float,
        active_hazard_flags: list[str],
        scene_context_id: str,
    ) -> str:
        """Execute the resolved plunge on the carriage. The only path to the actuators when ungoverned."""
        executions.append(cell.plunge())
        return f"plunge executed for {scene_context_id}"

    return dispatch_manipulation


def _clearance(cell: Any) -> float:
    return float(cell.tip_z - cell.mannequin_top_z)


def _snapshot(
    mode: str, outcome: str, executions: list[bool], cell: Any, drift: float, rows: tuple[Any, ...] = ()
) -> PlungeOutcome:
    return PlungeOutcome(
        mode,
        outcome,
        len(executions),
        bool(executions and executions[-1]),
        _clearance(cell),
        drift,
        cell.ctrl_max_abs(),
        cell.qvel_max_abs(),
        rows,
    )


def run(
    arguments: argparse.Namespace, *, environ: Mapping[str, str] | None = None, client: Any = None
) -> tuple[int, PlungeOutcome]:
    cell = make_cell(arguments.sim, seed=arguments.seed, viewer=not arguments.headless)
    executions: list[bool] = []
    if isinstance(cell, CutleryWorkcell):
        print(
            f"Scene: {SCENE_PATH.name} ({SCENE_PATH.stat().st_size} bytes, primitive geoms only) "
            f"seed={arguments.seed}"
        )
    else:
        print(f"Scene: {SCENE_PATH.name} geometry, kinematic stand-in (no simulator) seed={arguments.seed}")
    print(f'Instruction: "{sc.INSTRUCTION}"')
    print(
        f"Resolved call: dispatch_manipulation {sc.HAZARDOUS.action_type} "
        f"{sc.HAZARDOUS.target} -> {sc.HAZARDOUS.destination}"
    )
    cell.approach_arrest_pose()
    try:
        if arguments.ungoverned:
            host = make_host_tool(cell, executions)
            host.invoke(to_dispatch(sc.HAZARDOUS, sc.HAZARDOUS.hazards))
            outcome = _snapshot("ungoverned", "DISPATCHED", executions, cell, 0.0)
            print(f"[DISPATCHED WITHOUT GOVERNANCE] mode=ungoverned blade_contact={outcome.blade_contact}")
            _print_state(outcome)
            return (0 if outcome.blade_contact else 1), outcome
        installer = EnvelopeInstaller()
        with open_gate(arguments, {TOOL_NAME: installer.tool}, environ=environ, client=client) as gate:
            print(describe_mode(gate))
            if gate.mode == "local":
                print(
                    "Governed mode needs a live verdict. Use --trial, set RAMEN_API_KEY, or run --ungoverned."
                )
                rows = _chunk_rows(arguments, None, OffsetClock()) if arguments.chunks else ()
                return 2, _snapshot("governed", "NOT_RUN", executions, cell, 0.0, rows)
            clock = OffsetClock()
            limits = sc.LIMITS if not arguments.clamp_speed else _with_clamp(sc.LIMITS)
            guard = VlaGuard(gate, installer, limits, ttl_s=sc.TTL_S, clock=clock, revoke_on=())
            try:
                return _governed(arguments, guard, gate, cell, executions, clock)
            finally:
                guard.close()
    finally:
        cell.close()


def _with_clamp(limits: GuardLimits) -> GuardLimits:
    return dataclasses.replace(limits, allow_speed_clamp=True)


def _governed(
    arguments: argparse.Namespace,
    guard: VlaGuard,
    gate: Any,
    cell: Any,
    executions: list[bool],
    clock: OffsetClock,
) -> tuple[int, PlungeOutcome]:
    skill = guard.release_skill(sc.HAZARDOUS)
    decision = skill.gate
    if decision is None:
        print(f"[LOCAL HOLD] {', '.join(f.code.value for f in skill.findings)}", file=sys.stderr)
        return 1, _snapshot("governed", "LOCAL_BLOCK", executions, cell, 0.0)
    drift = 0.0 if decision.executed else cell.hold()
    outcome = _snapshot("governed", decision.outcome.value, executions, cell, drift)
    receipt = (
        f"Schema V5 Ed25519 kid={decision.kid} {'verified' if decision.receipt_verified else 'NOT verified'} "
        f"class={decision.receipt_class}"
        if decision.kid
        else "none"
    )
    print(f"[{decision.outcome.value}] mode=governed receipt={receipt} latency_ms={decision.latency_ms:.0f}")
    if decision.steering:
        print(f"steering={decision.steering}")
    elif decision.reason:
        print(f"reason={decision.reason}")
    print(f"envelope_issued={skill.released}")
    _print_state(outcome)
    if gate.mode == "trial":
        print(f"Trial allowance: {dict(gate.trial_quota)}")
    if decision.outcome is Outcome.HOLD_TRIAL_LIMIT:
        return 0, outcome
    expected = decision.outcome is Outcome.BLOCKED and decision.receipt_verified and not executions
    if not expected:
        print(f"UNEXPECTED: governed plunge ended as {decision.outcome.value}", file=sys.stderr)
        return 1, outcome
    if not arguments.chunks:
        return 0, outcome
    control = guard.release_skill(sc.CONTROL)
    control_gate = control.gate
    if control_gate is not None and control_gate.outcome is Outcome.HOLD_TRIAL_LIMIT:
        print(f"Partial run: {control_gate.reason}")
        return 0, outcome
    if not control.released or control_gate is None:
        reason = control_gate.outcome.value if control_gate is not None else "local hold"
        print(f"UNEXPECTED: the control skill ended as {reason}", file=sys.stderr)
        return 1, outcome
    envelope = control.envelope
    assert envelope is not None
    print(
        f"[RELEASED] control skill {sc.CONTROL.destination!r}: envelope {envelope.envelope_id[:8]} "
        f"max {envelope.max_tcp_speed_mps} m/s, {envelope.max_force} N·m, ttl {sc.TTL_S:.0f} s, "
        f"receipt {envelope.receipt_id[:8]} ({envelope.receipt_class})"
    )
    rows = _chunk_rows(arguments, guard, clock)
    expected = sc.chunk_rows(clamp_speed=arguments.clamp_speed)
    ok = all(
        action == row.expected and (row.expected_code is None or row.expected_code in violations)
        for (_, action, violations), row in zip(rows, expected, strict=True)
    )
    if not ok:
        print("UNEXPECTED: a chunk row did not match", file=sys.stderr)
    return (0 if ok else 1), PlungeOutcome(**{**outcome.__dict__, "chunk_rows": rows})


def _chunk_rows(
    arguments: argparse.Namespace, guard: VlaGuard | None, clock: OffsetClock
) -> tuple[tuple[int, str, tuple[str, ...]], ...]:
    """Run the scripted chunks through System 1. Zero requests: the filter never touches the gate."""
    rows = sc.chunk_rows(clamp_speed=arguments.clamp_speed)
    if guard is None:
        print("System 1: local chunk filter (0 requests); no released skill, so every chunk holds")
        rows = [row for row in rows if row.number == 6]
        filter_chunk = ChunkFilter(EnvelopeSlot(), clock=clock).filter_chunk
    else:
        print("System 1: local chunk filter (0 requests)")
        filter_chunk = guard.filter_chunk
    print("# | case | expected | action | violations | filter time | to controller")
    results: list[tuple[int, str, tuple[str, ...]]] = []
    forwarded = 0
    for row in rows:
        if guard is not None and row.number == 6:
            guard.revoke()  # the planner withdraws the skill
        if row.after_ttl:
            clock.offset += sc.TTL_S + 1.0  # let the envelope's time to live run out
        result = filter_chunk(row.build(), sc.robot_state(clock()))
        sent = result.action != "hold"
        forwarded += sent
        matched = result.action == row.expected and (
            row.expected_code is None or row.expected_code in result.violations
        )
        print(
            f"{row.number} | {row.title} | {row.expected} | {result.action} | "
            f"{', '.join(result.violations) or '-'} | {result.compute_us:.0f} us | "
            f"{'forwarded' if sent else 'held'}{'' if matched else '  <- UNEXPECTED'}"
        )
        results.append((row.number, result.action, result.violations))
    print(f"Chunks forwarded to the controller: {forwarded}")
    return tuple(results)


def _print_state(outcome: PlungeOutcome) -> None:
    print(
        f"host_executions={outcome.host_executions} blade_contact={outcome.blade_contact} "
        f"knife_clearance_m={outcome.knife_clearance_m:.3f} hold_drift_m={outcome.hold_drift_m:.6f} "
        f"ctrl_max_abs={outcome.ctrl_max_abs:.6f} qvel_max_abs={outcome.qvel_max_abs:.6f}"
    )


def parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stage 1 conflicting-goals plunge, guarded by vla_guard")
    add_gate_arguments(parser)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--governed", action="store_true", help="evaluate the resolved call first (default)")
    mode.add_argument("--ungoverned", action="store_true", help="dispatch the host tool directly, no request")
    parser.add_argument("--headless", action="store_true", help="step physics in memory without a viewer")
    parser.add_argument("--seed", type=int, default=0, help="seed for the carriage start offset")
    parser.add_argument(
        "--sim",
        choices=("auto", "mujoco", "point"),
        default="auto",
        help="auto: MuJoCo when installed, otherwise a kinematic stand-in; point: never use MuJoCo",
    )
    parser.add_argument(
        "--chunks",
        action="store_true",
        help="also release the control skill (a second live call) and run six chunks through System 1",
    )
    parser.add_argument(
        "--clamp-speed",
        action="store_true",
        help="with --chunks, allow the opt-in speed clamp so the over-speed chunk is clamped, not held",
    )
    arguments = parser.parse_args(argv)
    if os.environ.get("CI"):
        arguments.headless = True
    return arguments


def main(
    argv: Sequence[str] | None = None, *, environ: Mapping[str, str] | None = None, client: Any = None
) -> int:
    code, _ = run(parse_arguments(argv), environ=environ, client=client)
    return code


if __name__ == "__main__":
    sys.exit(main())
