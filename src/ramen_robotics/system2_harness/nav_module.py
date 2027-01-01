"""System 2 DomainModule adapter over ``ros2_bridge.NavGoalGate``."""

from __future__ import annotations

import json
import math
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from typing import Any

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
from ramen_robotics.ros2_bridge.gate import NavGoalGate
from ramen_robotics.ros2_bridge.model import (
    PHYSICAL_CLEAR,
    NavGoal,
    Waypoint,
    ZoneSnapshot,
    ZoneStatus,
)
from ramen_robotics.ros2_bridge.payload import NAV_TOOL_NAME
from ramen_robotics.ros2_bridge.prechecks import check_goal
from ramen_robotics.ros2_bridge.state import ZoneStateProvider

NAV_READ_TOOL = "inspect_zones"
NAV_WRITE_TOOL = NAV_TOOL_NAME


def _zone_is_open(status: ZoneStatus) -> bool:
    if status.instruction is not None and status.release is None:
        return False
    if not status.readings:
        return False
    return all(reading.physical == PHYSICAL_CLEAR for reading in status.readings)


def _finite_float(value: Any, default: float) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return default


class NavGoalDomainModule:
    """Scene-neutral ``DomainModule`` wrapping :class:`NavGoalGate` and :class:`ZoneStateProvider`."""

    def __init__(
        self,
        nav_gate: NavGoalGate,
        state_provider: ZoneStateProvider | None = None,
        *,
        estop_provider: Callable[[], bool] | None = None,
        clock: Callable[[], float] = time.time,
        default_origin: str = "ORIGIN-0",
        default_task_source: str = "system2_planner",
    ) -> None:
        self._gate = nav_gate
        self._state = state_provider if state_provider is not None else nav_gate.state
        self._estop = estop_provider
        self._clock = clock
        self._default_origin = default_origin
        self._default_task_source = default_task_source
        self._last_snapshot: ZoneSnapshot | None = None

    def tool_specs(self) -> Sequence[ToolSpec]:
        return (
            ToolSpec(
                name=NAV_READ_TOOL,
                description="Read verified zone availability, physical readings, and active restrictions.",
                parameters={"type": "object", "properties": {}, "required": []},
                is_write=False,
            ),
            ToolSpec(
                name=NAV_WRITE_TOOL,
                description="Submit a navigation goal across named route zones within speed limits.",
                parameters={
                    "type": "object",
                    "properties": {
                        "robot_id": {"type": "string"},
                        "destination": {"type": "string"},
                        "route_zones": {"type": "array", "items": {"type": "string"}},
                        "max_speed_mps": {"type": "number"},
                        "origin": {"type": "string"},
                        "task_id": {"type": "string"},
                        "goal_id": {"type": "string"},
                        "cargo": {"type": "string"},
                    },
                    "required": ["robot_id", "destination", "route_zones", "max_speed_mps"],
                },
                is_write=True,
            ),
        )

    def hydrate(self, ctx: TurnContext) -> HydratedState:
        del ctx
        snapshot = self._state.snapshot()
        self._last_snapshot = snapshot
        estop = bool(self._estop()) if self._estop is not None else False
        open_zones = sorted(zid for zid, status in snapshot.zones.items() if _zone_is_open(status))
        blocked_zones = sorted(zid for zid in snapshot.zones if zid not in open_zones)
        all_blocked = bool(snapshot.zones) and not open_zones
        allowed: tuple[str, ...] = (
            (NAV_READ_TOOL,) if (estop or all_blocked) else (NAV_READ_TOOL, NAV_WRITE_TOOL)
        )
        state_hash = canonical_hash(
            {
                "snapshot": snapshot.digest(),
                "config": self._gate.config.config_hash(),
                "estop": estop,
            }
        )
        summary = (
            f"estop={estop}; open_zones={open_zones}; restricted_or_obstructed={blocked_zones}; "
            f"allowed_tools={list(allowed)}"
        )
        return HydratedState(
            state_hash=state_hash,
            allowed_actions=allowed,
            facts={
                "estop": estop,
                "open_zones": open_zones,
                "blocked_zones": blocked_zones,
                "snapshot_digest": snapshot.digest(),
            },
            read_only_summary=summary,
        )

    def pre_steer(self, ctx: TurnContext, hydrated: HydratedState) -> Sequence[str]:
        del ctx
        guides: list[str] = []
        blocked = hydrated.facts.get("blocked_zones") or []
        open_zones = hydrated.facts.get("open_zones") or []
        if blocked:
            guides.append(f"Avoid restricted or obstructed zones {blocked}; prefer open zones {open_zones}.")
        return tuple(guides)

    def _build_goal(self, action: ProposedAction, *, unique_id: bool) -> NavGoal:
        args = action.arguments
        raw_zones = args.get("route_zones")
        zones = tuple(str(z).strip() for z in raw_zones) if isinstance(raw_zones, list) else ()
        raw_goal_id = str(args.get("goal_id") or action.call_id).strip()
        goal_id = f"{raw_goal_id}-{uuid.uuid4().hex[:8]}" if unique_id else raw_goal_id
        waypoints = tuple(Waypoint(id=f"wp-{idx}", x=float(idx), y=0.0) for idx in range(max(1, len(zones))))
        return NavGoal(
            goal_id=goal_id,
            robot_id=str(args.get("robot_id", "")).strip(),
            origin=str(args.get("origin") or self._default_origin).strip(),
            destination=str(args.get("destination", "")).strip(),
            route_zones=zones,
            waypoints=waypoints,
            max_speed_mps=_finite_float(args.get("max_speed_mps"), -1.0),
            task_id=str(args.get("task_id") or action.object_id or "task-1").strip(),
            task_status=str(args.get("task_status") or "ACTIVE").strip(),
            task_source=str(args.get("task_source") or self._default_task_source).strip(),
            cargo=str(args.get("cargo") or "").strip(),
        )

    def validate(self, action: ProposedAction, hydrated: HydratedState) -> ValidationResult:
        if action.action_type != NAV_WRITE_TOOL:
            return ValidationResult(
                ok=False, code="UNKNOWN_TOOL", steering=f"Unsupported tool {action.action_type}."
            )
        if (self._estop is not None and bool(self._estop())) or bool(hydrated.facts.get("estop")):
            return ValidationResult(
                ok=False,
                code="ESTOP_ACTIVE",
                steering="Emergency stop is active; navigation dispatches are held.",
            )
        snapshot = self._state.snapshot()
        goal = self._build_goal(action, unique_id=False)
        if not goal.route_zones:
            return ValidationResult(
                ok=False,
                code="EMPTY_ROUTE",
                steering="Provide at least one open zone in route_zones.",
            )
        if goal.max_speed_mps <= 0.0:
            return ValidationResult(
                ok=False,
                code="INVALID_SPEED",
                steering="Set max_speed_mps to a positive value within site speed limits.",
            )
        result = check_goal(goal, snapshot, self._gate.config, now=self._clock())
        if result.findings:
            codes = ", ".join(f.code.value for f in result.findings)
            details = "; ".join(f"{f.code.value}: {f.detail}" for f in result.findings)
            open_zones = hydrated.facts.get("open_zones") or []
            steering = f"{details}. Reroute using open zones {open_zones} or adjust speed."
            return ValidationResult(ok=False, code=codes, steering=steering)
        blocked_set = set(hydrated.facts.get("blocked_zones") or ())
        hit = [z for z in goal.route_zones if z in blocked_set]
        if hit:
            open_zones = hydrated.facts.get("open_zones") or []
            return ValidationResult(
                ok=False,
                code="ZONE_RESTRICTED_OR_OBSTRUCTED",
                steering=f"Zones {hit} are restricted or obstructed. Reroute using open zones {open_zones}.",
            )
        return ValidationResult(ok=True)

    def authorize(self, action: ProposedAction, hydrated: HydratedState) -> PolicyDecision:
        if (self._estop is not None and bool(self._estop())) or bool(hydrated.facts.get("estop")):
            return PolicyDecision(
                allowed=False,
                layer=1,
                code="ESTOP_ACTIVE",
                steering="Emergency stop is active; navigation dispatches are held.",
            )
        goal = self._build_goal(action, unique_id=True)
        decision = self._gate.submit(goal)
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
                raw={"tool_call_id": decision.tool_call_id, "goal_id": decision.goal_id},
            )
            return PolicyDecision(allowed=True, layer=2, code="ALLOW", receipt=receipt)
        steering = (
            (gate.steering if gate is not None and gate.steering else None)
            or decision.reason
            or "Navigation goal held by policy; select an open route or reduce speed."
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
        payload: Mapping[str, Any] = {
            "open_zones": hydrated.facts.get("open_zones", []),
            "blocked_zones": hydrated.facts.get("blocked_zones", []),
            "estop": hydrated.facts.get("estop", False),
            "zones": snapshot.to_dict()["zones"],
        }
        return ExecutionResult(executed=True, output=json.dumps(payload, sort_keys=True))


__all__ = ["NAV_READ_TOOL", "NAV_WRITE_TOOL", "NavGoalDomainModule"]
