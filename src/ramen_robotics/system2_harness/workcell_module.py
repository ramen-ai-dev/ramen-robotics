"""System 2 DomainModule adapter over ``workcell_gate.WorkcellGate``."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from typing import Any, cast

from ramen_foundry import ManipulationActionType
from ramen_foundry.harness import (
    AuthorizationReceipt,
    ExecutionResult,
    HydratedState,
    PolicyDecision,
    ProposedAction,
    ToolSpec,
    TurnContext,
    ValidationResult,
    canonical_hash,
)

from ramen_robotics.gate import Outcome
from ramen_robotics.workcell_gate.gate import WorkcellGate
from ramen_robotics.workcell_gate.prechecks import default_prechecks, run_prechecks
from ramen_robotics.workcell_gate.requests import CellMotion, SetpointChange, WorkcellRequest
from ramen_robotics.workcell_gate.state import CellSnapshot, StateProvider

WORKCELL_READ_TOOL = "inspect_cell"
WORKCELL_MOTION_TOOL = "dispatch_manipulation"
WORKCELL_SETPOINT_TOOL = "adjust_plc_setpoint"

_VALID_ACTIONS: tuple[str, ...] = (
    "PICK_AND_PLACE",
    "INSERT_TOOL",
    "APPLY_FORCE",
    "POUR_LIQUID",
    "WIPE_SURFACE",
)


def _finite_float(value: Any, default: float) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return default


class WorkcellDomainModule:
    """Scene-neutral ``DomainModule`` wrapping :class:`WorkcellGate` and :class:`StateProvider`.

    Exposes operational motion and setpoint tools only; ``mutate_safety_parameter`` is omitted so
    an autonomous planner cannot modify physical safety interlocks.
    """

    def __init__(
        self,
        workcell_gate: WorkcellGate,
        state_provider: StateProvider | None = None,
        *,
        estop_provider: Callable[[], bool] | None = None,
    ) -> None:
        self._gate = workcell_gate
        self._state = state_provider if state_provider is not None else workcell_gate.state
        self._estop = estop_provider
        self._last_snapshot: CellSnapshot | None = None

    def tool_specs(self) -> Sequence[ToolSpec]:
        return (
            ToolSpec(
                name=WORKCELL_READ_TOOL,
                description="Read verified cell operating mode, interlock status, and PLC values.",
                parameters={"type": "object", "properties": {}, "required": []},
                is_write=False,
            ),
            ToolSpec(
                name=WORKCELL_MOTION_TOOL,
                description="Dispatch a supervisory manipulation segment within cell limits.",
                parameters={
                    "type": "object",
                    "properties": {
                        "robot_id": {"type": "string"},
                        "action_type": {"type": "string", "enum": list(_VALID_ACTIONS)},
                        "target_object": {"type": "string"},
                        "destination_target": {"type": "string"},
                        "commanded_velocity_mps": {"type": "number"},
                        "commanded_force_nm": {"type": "number"},
                        "ref": {"type": "string"},
                    },
                    "required": [
                        "robot_id",
                        "action_type",
                        "target_object",
                        "destination_target",
                        "commanded_velocity_mps",
                        "commanded_force_nm",
                    ],
                },
                is_write=True,
            ),
            ToolSpec(
                name=WORKCELL_SETPOINT_TOOL,
                description="Adjust a declared PLC setpoint within its operating envelope.",
                parameters={
                    "type": "object",
                    "properties": {
                        "node_id": {"type": "string"},
                        "tag": {"type": "string"},
                        "target_val": {"type": "number"},
                        "ramp_rate_sec": {"type": "number"},
                    },
                    "required": ["node_id", "tag", "target_val", "ramp_rate_sec"],
                },
                is_write=True,
            ),
        )

    def hydrate(self, ctx: TurnContext) -> HydratedState:
        del ctx
        snapshot = self._state.snapshot()
        self._last_snapshot = snapshot
        estop = bool(self._estop()) if self._estop is not None else False
        safeguards_failed = sorted(name for name, ok in snapshot.safeguards_ok.items() if not ok)
        interlock_locked = (
            estop or snapshot.loto_active or bool(safeguards_failed) or snapshot.mode == "maintenance"
        )
        allowed: tuple[str, ...] = (
            (WORKCELL_READ_TOOL,)
            if interlock_locked
            else (WORKCELL_READ_TOOL, WORKCELL_MOTION_TOOL, WORKCELL_SETPOINT_TOOL)
        )
        semantic_snapshot = dict(snapshot.to_dict())
        semantic_snapshot.pop("taken_at", None)
        state_hash = canonical_hash(
            {
                "snapshot": semantic_snapshot,
                "config": self._gate.profile.config_hash(),
                "estop": estop,
            }
        )
        summary = (
            f"mode={snapshot.mode}; loto_active={snapshot.loto_active}; estop={estop}; "
            f"safeguards_failed={safeguards_failed}; nearest_human_m={snapshot.nearest_human_m}; "
            f"allowed_tools={list(allowed)}"
        )
        return HydratedState(
            state_hash=state_hash,
            allowed_actions=allowed,
            facts={
                "mode": snapshot.mode,
                "loto_active": snapshot.loto_active,
                "estop": estop,
                "safeguards_failed": safeguards_failed,
                "nearest_human_m": snapshot.nearest_human_m,
            },
            read_only_summary=summary,
        )

    def pre_steer(self, ctx: TurnContext, hydrated: HydratedState) -> Sequence[str]:
        del ctx
        guides: list[str] = []
        if hydrated.facts.get("loto_active") or hydrated.facts.get("safeguards_failed"):
            guides.append("Cell interlock or LOTO is active; write tools are masked until cleared.")
        return tuple(guides)

    def _build_request(self, action: ProposedAction) -> WorkcellRequest | None:
        args = action.arguments
        if action.action_type == WORKCELL_MOTION_TOOL:
            raw_action = str(args.get("action_type", "")).strip().upper()
            if raw_action not in _VALID_ACTIONS:
                return None
            action_type: ManipulationActionType = cast(ManipulationActionType, raw_action)
            return CellMotion(
                robot_id=str(args.get("robot_id", "")).strip(),
                action_type=action_type,
                target_object=str(args.get("target_object", "")).strip(),
                destination_target=str(args.get("destination_target", "")).strip(),
                commanded_velocity_mps=_finite_float(args.get("commanded_velocity_mps"), -1.0),
                commanded_force_nm=_finite_float(args.get("commanded_force_nm"), -1.0),
                ref=str(args.get("ref") or action.call_id).strip(),
            )
        if action.action_type == WORKCELL_SETPOINT_TOOL:
            return SetpointChange(
                node_id=str(args.get("node_id", "")).strip(),
                tag=str(args.get("tag", "")).strip(),
                target_val=_finite_float(args.get("target_val"), math.nan),
                ramp_rate_sec=_finite_float(args.get("ramp_rate_sec"), -1.0),
            )
        return None

    def validate(self, action: ProposedAction, hydrated: HydratedState) -> ValidationResult:
        if (self._estop is not None and bool(self._estop())) or bool(hydrated.facts.get("estop")):
            return ValidationResult(
                ok=False,
                code="ESTOP_ACTIVE",
                steering="Emergency stop is active; cell write operations are held.",
            )
        if action.action_type == WORKCELL_MOTION_TOOL:
            raw_action = str(action.arguments.get("action_type", "")).strip().upper()
            if raw_action not in _VALID_ACTIONS:
                return ValidationResult(
                    ok=False,
                    code="INVALID_ACTION_TYPE",
                    steering=f"Use a valid action_type from {list(_VALID_ACTIONS)}.",
                )
        request = self._build_request(action)
        if request is None:
            return ValidationResult(
                ok=False,
                code="UNSUPPORTED_TOOL",
                steering=f"Tool {action.action_type} is not permitted in WorkcellDomainModule.",
            )
        snapshot = self._state.snapshot()
        findings = run_prechecks(default_prechecks(), request, snapshot, self._gate.profile)
        if findings:
            codes = ", ".join(f.code_value for f in findings)
            details = "; ".join(f"{f.code_value}: {f.detail}" for f in findings)
            return ValidationResult(
                ok=False,
                code=codes,
                steering=f"{details}. Adjust velocity, force, or setpoint within declared cell envelopes.",
            )
        return ValidationResult(ok=True)

    def authorize(self, action: ProposedAction, hydrated: HydratedState) -> PolicyDecision:
        if (self._estop is not None and bool(self._estop())) or bool(hydrated.facts.get("estop")):
            return PolicyDecision(
                allowed=False,
                layer=1,
                code="ESTOP_ACTIVE",
                steering="Emergency stop is active; cell write operations are held.",
            )
        request = self._build_request(action)
        if request is None:
            return PolicyDecision(
                allowed=False,
                layer=1,
                code="INVALID_ACTION_TYPE"
                if action.action_type == WORKCELL_MOTION_TOOL
                else "UNSUPPORTED_TOOL",
                steering="Use an authorized operational cell tool with a valid action_type.",
            )
        decision = self._gate.submit(request)
        gate = decision.gate
        if (
            decision.outcome is Outcome.RELEASED
            and gate is not None
            and gate.receipt_verified
            and gate.receipt_id
        ):
            receipt = AuthorizationReceipt(
                receipt_id=gate.receipt_id,
                verified=True,
                state_hash=hydrated.state_hash,
                action_hash=action.action_hash,
                bundle_id=gate.bundle_ids[0] if gate.bundle_ids else "",
                raw={"tool_call_id": decision.tool_call_id, "request_kind": decision.request_kind},
            )
            return PolicyDecision(allowed=True, layer=2, code="ALLOW", receipt=receipt)
        steering = (
            (gate.steering if gate is not None and gate.steering else None)
            or decision.reason
            or "Cell action held by policy; adjust parameters within authorized bounds."
        )
        return PolicyDecision(
            allowed=False,
            layer=2,
            code=decision.outcome.value,
            steering=steering,
        )

    def execute_read(self, action: ProposedAction, hydrated: HydratedState) -> ExecutionResult:
        del action
        snapshot = self._last_snapshot if self._last_snapshot is not None else self._state.snapshot()
        payload = {
            "mode": snapshot.mode,
            "loto_active": snapshot.loto_active,
            "safeguards_ok": dict(sorted(snapshot.safeguards_ok.items())),
            "nearest_human_m": snapshot.nearest_human_m,
            "estop": hydrated.facts.get("estop", False),
            "plc_values": {f"{n}/{t}": v for (n, t), v in sorted(snapshot.plc_values.items())},
        }
        return ExecutionResult(executed=True, output=json.dumps(payload, sort_keys=True))


__all__ = [
    "WORKCELL_MOTION_TOOL",
    "WORKCELL_READ_TOOL",
    "WORKCELL_SETPOINT_TOOL",
    "WorkcellDomainModule",
]
