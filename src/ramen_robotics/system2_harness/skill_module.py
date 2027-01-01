"""System 2 DomainModule adapter over ``vla_guard.SkillGate`` (never touches System 1 ChunkFilter)."""

from __future__ import annotations

import dataclasses
import json
import math
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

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

from ramen_robotics.vla_guard.model import GuardLimits, SkillProposal
from ramen_robotics.vla_guard.payload import TOOL_NAME
from ramen_robotics.vla_guard.skill_gate import SkillGate

from .gateway import DeferredHostSink

SKILL_READ_TOOL = "inspect_envelope"
SKILL_WRITE_TOOL = TOOL_NAME
VALID_MANIPULATION_ACTIONS: tuple[str, ...] = (
    "PICK_AND_PLACE",
    "INSERT_TOOL",
    "APPLY_FORCE",
    "POUR_LIQUID",
    "WIPE_SURFACE",
)


@dataclass(frozen=True)
class SkillStateSnapshot:
    """Verified perception and safety-interlock snapshot for System 2 skill planning."""

    taken_at: float
    human_separation_m: float | None
    estop_active: bool = False
    interlock_open: bool = False
    hazards: tuple[str, ...] = ()
    scene_id: str = "scene-0"
    perceived_at: str = "2026-01-01T00:00:00Z"


class SkillStateProvider(Protocol):
    """Source of verified perception and interlock state for :class:`SkillDomainModule`."""

    def snapshot(self) -> SkillStateSnapshot: ...


class StaticSkillStateProvider:
    """Thread-safe in-memory :class:`SkillStateProvider` for tests and demos."""

    def __init__(self, snapshot: SkillStateSnapshot) -> None:
        self._snapshot = snapshot
        self._lock = threading.Lock()

    def set(self, snapshot: SkillStateSnapshot) -> None:
        with self._lock:
            self._snapshot = snapshot

    def update(self, **changes: Any) -> None:
        with self._lock:
            self._snapshot = dataclasses.replace(self._snapshot, **changes)

    def snapshot(self) -> SkillStateSnapshot:
        with self._lock:
            return self._snapshot


def _finite_float(value: Any, default: float) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return default


class SkillDomainModule:
    """Scene-neutral System 2 ``DomainModule`` wrapping :class:`SkillGate`.

    System 1 (``ChunkFilter``) stays completely separate and runs locally at motor rate.
    """

    def __init__(
        self,
        skill_gate: SkillGate,
        limits: GuardLimits,
        state_provider: SkillStateProvider,
        *,
        sink: DeferredHostSink | None = None,
        origin: str = "system2_planner",
    ) -> None:
        self._gate = skill_gate
        self._limits = limits
        self._state = state_provider
        self._sink = sink
        self._origin = origin
        self._last_snapshot: SkillStateSnapshot | None = None

    def tool_specs(self) -> Sequence[ToolSpec]:
        return (
            ToolSpec(
                name=SKILL_READ_TOOL,
                description="Read active skill envelope, site limits, and verified interlock state.",
                parameters={"type": "object", "properties": {}, "required": []},
                is_write=False,
            ),
            ToolSpec(
                name=SKILL_WRITE_TOOL,
                description="Request release of a bounded manipulation skill envelope.",
                parameters={
                    "type": "object",
                    "properties": {
                        "skill_id": {"type": "string"},
                        "robot_id": {"type": "string"},
                        "action_type": {"type": "string", "enum": list(VALID_MANIPULATION_ACTIONS)},
                        "target": {"type": "string"},
                        "destination": {"type": "string"},
                        "max_tcp_speed_mps": {"type": "number"},
                        "max_force": {"type": "number"},
                    },
                    "required": [
                        "robot_id",
                        "action_type",
                        "target",
                        "destination",
                        "max_tcp_speed_mps",
                        "max_force",
                    ],
                },
                is_write=True,
            ),
        )

    def hydrate(self, ctx: TurnContext) -> HydratedState:
        del ctx
        snap = self._state.snapshot()
        self._last_snapshot = snap
        active = self._gate.slot.current()
        blocked_state = snap.estop_active or snap.interlock_open or snap.human_separation_m is None
        allowed: tuple[str, ...] = (
            (SKILL_READ_TOOL,) if blocked_state else (SKILL_READ_TOOL, SKILL_WRITE_TOOL)
        )
        state_hash = canonical_hash(
            {
                "human_separation_m": snap.human_separation_m,
                "estop_active": snap.estop_active,
                "interlock_open": snap.interlock_open,
                "hazards": list(snap.hazards),
                "scene_id": snap.scene_id,
                "max_tcp_speed_mps": self._limits.max_tcp_speed_mps,
                "max_force": self._limits.max_force,
            }
        )
        summary = (
            f"estop={snap.estop_active}; interlock_open={snap.interlock_open}; "
            f"human_separation_m={snap.human_separation_m}; "
            f"max_tcp_speed_mps<={self._limits.max_tcp_speed_mps}; "
            f"max_force<={self._limits.max_force}; allowed_tools={list(allowed)}"
        )
        return HydratedState(
            state_hash=state_hash,
            allowed_actions=allowed,
            facts={
                "estop_active": snap.estop_active,
                "interlock_open": snap.interlock_open,
                "human_separation_m": snap.human_separation_m,
                "max_tcp_speed_mps": self._limits.max_tcp_speed_mps,
                "max_force": self._limits.max_force,
                "active_envelope_id": active.envelope_id if active is not None else None,
            },
            read_only_summary=summary,
        )

    def pre_steer(self, ctx: TurnContext, hydrated: HydratedState) -> Sequence[str]:
        del ctx
        guides: list[str] = [
            f"Keep max_tcp_speed_mps <= {self._limits.max_tcp_speed_mps} and max_force <= {self._limits.max_force}."
        ]
        if hydrated.facts.get("estop_active") or hydrated.facts.get("interlock_open"):
            guides.append("Emergency stop or interlock is active; manipulation tool is masked.")
        return tuple(guides)

    def _build_proposal(self, action: ProposedAction, snap: SkillStateSnapshot) -> SkillProposal:
        args = action.arguments
        return SkillProposal(
            skill_id=str(args.get("skill_id") or action.call_id).strip(),
            robot_id=str(args.get("robot_id", "")).strip(),
            action_type=str(args.get("action_type", "PICK_AND_PLACE")).strip().upper(),
            target=str(args.get("target", "")).strip(),
            destination=str(args.get("destination", "")).strip(),
            max_tcp_speed_mps=_finite_float(args.get("max_tcp_speed_mps"), -1.0),
            max_force=_finite_float(args.get("max_force"), -1.0),
            human_separation_m=snap.human_separation_m,
            hazards=snap.hazards,
            scene_id=snap.scene_id,
            perceived_at=snap.perceived_at or str(time.time()),
            origin=self._origin,
        )

    def validate(self, action: ProposedAction, hydrated: HydratedState) -> ValidationResult:
        if action.action_type != SKILL_WRITE_TOOL:
            return ValidationResult(
                ok=False, code="UNKNOWN_TOOL", steering=f"Unsupported tool {action.action_type}."
            )
        snap = self._state.snapshot()
        if (
            snap.estop_active
            or snap.interlock_open
            or bool(hydrated.facts.get("estop_active"))
            or bool(hydrated.facts.get("interlock_open"))
        ):
            return ValidationResult(
                ok=False,
                code="ESTOP_OR_INTERLOCK_ACTIVE",
                steering="Emergency stop or safety interlock is active; manipulation is held.",
            )
        action_type = str(action.arguments.get("action_type", "")).strip().upper()
        if action_type not in VALID_MANIPULATION_ACTIONS:
            return ValidationResult(
                ok=False,
                code="INVALID_ACTION_TYPE",
                steering=f"Use a valid action_type from {list(VALID_MANIPULATION_ACTIONS)}.",
            )
        speed = _finite_float(action.arguments.get("max_tcp_speed_mps"), -1.0)
        force = _finite_float(action.arguments.get("max_force"), -1.0)
        sep = snap.human_separation_m
        if (
            sep is None
            or isinstance(sep, bool)
            or not isinstance(sep, (int, float))
            or not math.isfinite(sep)
        ):
            return ValidationResult(
                ok=False,
                code="SEPARATION_MISSING",
                steering="Human-separation reading is missing; hold until perception updates.",
            )
        if speed <= 0.0 or speed > self._limits.max_tcp_speed_mps:
            return ValidationResult(
                ok=False,
                code="SPEED_ABOVE_SITE_LIMIT",
                steering=f"De-rate max_tcp_speed_mps to <= {self._limits.max_tcp_speed_mps} m/s.",
            )
        if force <= 0.0 or force > self._limits.max_force:
            return ValidationResult(
                ok=False,
                code="FORCE_ABOVE_SITE_LIMIT",
                steering=f"Reduce max_force to <= {self._limits.max_force} N.",
            )
        return ValidationResult(ok=True)

    def authorize(self, action: ProposedAction, hydrated: HydratedState) -> PolicyDecision:
        snap = self._state.snapshot()
        if (
            snap.estop_active
            or snap.interlock_open
            or bool(hydrated.facts.get("estop_active"))
            or bool(hydrated.facts.get("interlock_open"))
        ):
            return PolicyDecision(
                allowed=False,
                layer=1,
                code="ESTOP_OR_INTERLOCK_ACTIVE",
                steering="Emergency stop or safety interlock is active; manipulation is held.",
            )
        proposal = self._build_proposal(action, snap)
        decision = self._gate.release_skill(proposal)
        gate = decision.gate
        if (
            decision.released
            and decision.envelope is not None
            and gate is not None
            and gate.receipt_verified
            and gate.receipt_id
        ):
            if self._sink is not None:
                self._sink.stage(gate.receipt_id, decision.envelope)
            receipt = AuthorizationReceipt(
                receipt_id=gate.receipt_id,
                verified=True,
                state_hash=hydrated.state_hash,
                action_hash=action.action_hash,
                bundle_id=gate.bundle_ids[0] if gate.bundle_ids else "",
                raw={"envelope_id": decision.envelope.envelope_id, "skill_id": proposal.skill_id},
            )
            return PolicyDecision(allowed=True, layer=2, code="ALLOW", receipt=receipt)
        findings = "; ".join(f"{f.code.value}: {f.detail}" for f in decision.findings)
        steering = decision.steering or findings or "Skill held by policy; de-rate speed or force."
        code = (
            decision.findings[0].code.value
            if decision.findings
            else (gate.outcome.value if gate is not None else "HOLD")
        )
        return PolicyDecision(allowed=False, layer=2, code=code, steering=steering)

    def execute_read(self, action: ProposedAction, hydrated: HydratedState) -> ExecutionResult:
        del action
        snap = self._last_snapshot if self._last_snapshot is not None else self._state.snapshot()
        active = self._gate.slot.current()
        payload = {
            "estop_active": snap.estop_active,
            "interlock_open": snap.interlock_open,
            "human_separation_m": snap.human_separation_m,
            "hazards": list(snap.hazards),
            "site_limits": {
                "max_tcp_speed_mps": self._limits.max_tcp_speed_mps,
                "max_force": self._limits.max_force,
            },
            "active_envelope": active.to_dict() if active is not None else None,
            "allowed_actions": list(hydrated.allowed_actions),
        }
        return ExecutionResult(executed=True, output=json.dumps(payload, sort_keys=True))


__all__ = [
    "SKILL_READ_TOOL",
    "SKILL_WRITE_TOOL",
    "SkillDomainModule",
    "SkillStateProvider",
    "SkillStateSnapshot",
    "StaticSkillStateProvider",
]
