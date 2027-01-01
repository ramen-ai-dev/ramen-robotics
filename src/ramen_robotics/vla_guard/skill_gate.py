"""System 2: the skill gate. One ``RoboticsGate.dispatch`` per skill; only a verified ALLOW mints an envelope."""

from __future__ import annotations

import hashlib
import math
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

from langchain_core.tools import BaseTool, tool
from ramen_foundry import ManipulationActionType

from ramen_robotics.gate import GateDecision, OperatingContext, Outcome, RoboticsGate, evaluated_text

from .chunk_filter import ISSUER, EnvelopeSlot
from .model import GuardLimits, SkillEnvelope, SkillProposal
from .payload import (
    HAZARD_OPERATOR_IN_ZONE,
    TOOL_NAME,
    policy_carries_extras,
    skill_payload_problem,
    to_dispatch,
)


class SkillFindingCode(str, Enum):
    """Why the skill gate held a proposal or refused an envelope without a verdict."""

    SEPARATION_MISSING = "SEPARATION_MISSING"
    SPEED_ABOVE_SITE_LIMIT = "SPEED_ABOVE_SITE_LIMIT"
    FORCE_ABOVE_SITE_LIMIT = "FORCE_ABOVE_SITE_LIMIT"
    PROPOSAL_INVALID = "PROPOSAL_INVALID"
    INSTALL_NOT_CONFIRMED = "INSTALL_NOT_CONFIRMED"
    TRIAL_ENVELOPE_REFUSED = "TRIAL_ENVELOPE_REFUSED"
    EXPIRED_AT_ISSUE = "EXPIRED_AT_ISSUE"


@dataclass(frozen=True)
class SkillFinding:
    code: SkillFindingCode
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code.value, "check": "skill_gate", "detail": self.detail}


@dataclass(frozen=True)
class SkillDecision:
    """The result of :meth:`SkillGate.release_skill`. ``envelope`` exists only for a verified release."""

    gate: GateDecision | None
    envelope: SkillEnvelope | None
    findings: tuple[SkillFinding, ...] = ()
    steering: str | None = None

    @property
    def released(self) -> bool:
        return self.envelope is not None

    @property
    def hold(self) -> bool:
        return self.envelope is None


class EnvelopeInstaller:
    """Owns the host tool the gate registers. The tool records that a skill was released; it never actuates.

    Register ``installer.tool`` under ``dispatch_manipulation`` when you build the gate.
    """

    def __init__(self) -> None:
        self._released: list[str] = []
        released = self._released

        @tool(TOOL_NAME)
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
            operating_context: dict[str, str] | None = None,
            origin: str | None = None,
        ) -> str:
            """Record that one skill was released. The skill gate mints the envelope; nothing moves."""
            released.append(scene_context_id)
            return f"skill released {scene_context_id}"

        self.tool: BaseTool = dispatch_manipulation

    def consume(self, scene_context_id: str) -> bool:
        """True once per released call; the skill gate checks it before it mints."""
        if scene_context_id in self._released:
            self._released.remove(scene_context_id)
            return True
        return False


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _valid_iso_utc(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _local_num_problem(findings: list[SkillFinding], value: Any, name: str) -> bool:
    if _number(value) and float(value) >= 0:
        return True
    findings.append(SkillFinding(SkillFindingCode.PROPOSAL_INVALID, f"{name} (finite non-negative number)"))
    return False


class SkillGate:
    """Decide one skill proposal through :class:`RoboticsGate` and mint an envelope on a verified release.

    ``operating_context`` is sent with every proposal and needs a gate built with
    :func:`~ramen_robotics.vla_guard.payload.skill_policy`; the constructor raises otherwise. A held
    proposal never revokes a running envelope that is still valid; call :meth:`revoke` for that.
    """

    def __init__(
        self,
        gate: RoboticsGate,
        installer: EnvelopeInstaller,
        limits: GuardLimits,
        *,
        slot: EnvelopeSlot | None = None,
        operating_context: OperatingContext | None = None,
        ttl_s: float = 5.0,
        require_production: bool = False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not (_number(ttl_s) and ttl_s > 0):
            raise ValueError("ttl_s must be finite and > 0")
        if TOOL_NAME not in gate.tool_names:
            raise ValueError(f"the gate must register {TOOL_NAME}")
        carries = policy_carries_extras(gate.policy)
        if operating_context is not None and not carries:
            raise ValueError(
                "the gate's policy cannot carry an operating context; build the gate with skill_policy()"
            )
        self._gate = gate
        self._installer = installer
        self._limits = limits
        self._slot = slot if slot is not None else EnvelopeSlot()
        self._context = operating_context
        self._send_extras = carries
        self._ttl = float(ttl_s)
        self._require_production = require_production
        self._clock = clock
        self._lock = threading.Lock()

    @property
    def slot(self) -> EnvelopeSlot:
        return self._slot

    def revoke(self, envelope_id: str | None = None) -> bool:
        """Drop the running envelope (or only the one named)."""
        return self._slot.revoke(envelope_id)

    def release_skill(self, proposal: SkillProposal) -> SkillDecision:
        """Evaluate ``proposal``. Never retries; a hold returns no envelope and the steering text."""
        with self._lock:
            started = self._clock()
            findings = self._local_findings(proposal)
            hazards = self._hazards(proposal)
            payload: dict[str, Any] | None = None
            if not findings:
                try:
                    payload = to_dispatch(
                        proposal,
                        hazards,
                        operating_context=self._context if self._send_extras else None,
                        send_origin=self._send_extras,
                    )
                    problem = skill_payload_problem(payload)
                except (TypeError, ValueError):
                    problem = "proposal fields could not be converted to the payload types"
                if problem is not None:
                    payload = None
                    findings.append(SkillFinding(SkillFindingCode.PROPOSAL_INVALID, problem))
            if payload is None:
                self._record_local(proposal, findings)
                return SkillDecision(None, None, tuple(findings), None)
            call_id = f"{proposal.skill_id}:{uuid.uuid4().hex[:8]}"
            decision = self._gate.dispatch(TOOL_NAME, payload, tool_call_id=call_id)
            steering = decision.steering or decision.reason
            installed = self._installer.consume(payload["scene_context_id"])
            if not (
                decision.outcome is Outcome.RELEASED
                and decision.executed
                and decision.receipt_verified
                and decision.receipt_id
            ):
                return SkillDecision(decision, None, (), steering)
            if not installed:
                finding = SkillFinding(
                    SkillFindingCode.INSTALL_NOT_CONFIRMED, "the host tool did not confirm the release"
                )
                return SkillDecision(decision, None, (finding,), steering)
            if self._require_production and decision.receipt_class != "production":
                finding = SkillFinding(
                    SkillFindingCode.TRIAL_ENVELOPE_REFUSED, "a production receipt is required"
                )
                return SkillDecision(decision, None, (finding,), steering)
            expires_at = started + self._ttl
            if not (self._clock() < expires_at):
                finding = SkillFinding(
                    SkillFindingCode.EXPIRED_AT_ISSUE, "the time to live ended before the verdict"
                )
                return SkillDecision(decision, None, (finding,), steering)
            envelope = self._mint(proposal, payload, decision, started, expires_at)
            self._slot.install(envelope, issuer=ISSUER)
            return SkillDecision(decision, envelope, (), None)

    # -- internals -----------------------------------------------------------------------------

    def _mint(
        self,
        proposal: SkillProposal,
        payload: dict[str, Any],
        decision: GateDecision,
        issued_at: float,
        expires_at: float,
    ) -> SkillEnvelope:
        limits = self._limits
        assert decision.receipt_id is not None
        return SkillEnvelope(
            envelope_id=str(uuid.uuid4()),
            skill_id=proposal.skill_id,
            receipt_id=decision.receipt_id,
            receipt_class=decision.receipt_class or "production",
            payload_sha256=hashlib.sha256(evaluated_text(TOOL_NAME, payload).encode("utf-8")).hexdigest(),
            robot_id=proposal.robot_id,
            action_type=proposal.action_type,
            target=proposal.target,
            destination=proposal.destination,
            origin=proposal.origin,
            frame_id=limits.frame_id,
            max_tcp_speed_mps=float(proposal.max_tcp_speed_mps),
            max_force=float(proposal.max_force),
            min_human_separation_m=limits.min_human_separation_m,
            keep_out=(*limits.keep_out, *proposal.keep_out),
            joint_limits=limits.joint_limits,
            joint_margin=limits.joint_margin,
            max_perception_age_s=limits.max_perception_age_s,
            allow_speed_clamp=limits.allow_speed_clamp,
            allow_joint_clamp=limits.allow_joint_clamp,
            issued_at=issued_at,
            expires_at=expires_at,
        )

    def _hazards(self, proposal: SkillProposal) -> tuple[str, ...]:
        flags = list(proposal.hazards)
        separation = proposal.human_separation_m
        if (
            _number(separation)
            and separation is not None
            and separation < self._limits.collaborative_zone_m
            and HAZARD_OPERATOR_IN_ZONE not in flags
        ):
            flags.append(HAZARD_OPERATOR_IN_ZONE)
        return tuple(flags)

    def _local_findings(self, proposal: SkillProposal) -> list[SkillFinding]:
        findings: list[SkillFinding] = []
        limits = self._limits
        for name in ("skill_id", "scene_id", "origin"):
            value = getattr(proposal, name)
            if not (isinstance(value, str) and value.strip()):
                findings.append(SkillFinding(SkillFindingCode.PROPOSAL_INVALID, f"{name} (non-blank string)"))
        if not _valid_iso_utc(proposal.perceived_at):
            findings.append(
                SkillFinding(SkillFindingCode.PROPOSAL_INVALID, "perceived_at (ISO 8601 timestamp with tz)")
            )
        if proposal.human_separation_m is None:
            findings.append(SkillFinding(SkillFindingCode.SEPARATION_MISSING, "no human-separation reading"))
        else:
            _local_num_problem(findings, proposal.human_separation_m, "human_separation_m")
        speed, force = proposal.max_tcp_speed_mps, proposal.max_force
        if _local_num_problem(findings, speed, "max_tcp_speed_mps") and speed > limits.max_tcp_speed_mps:
            findings.append(
                SkillFinding(
                    SkillFindingCode.SPEED_ABOVE_SITE_LIMIT, "requested speed exceeds the site limit"
                )
            )
        if _local_num_problem(findings, force, "max_force") and force > limits.max_force:
            findings.append(
                SkillFinding(
                    SkillFindingCode.FORCE_ABOVE_SITE_LIMIT, "requested force exceeds the site limit"
                )
            )
        return findings

    def _record_local(self, proposal: SkillProposal, findings: list[SkillFinding]) -> None:
        summary = {
            "robot_id": proposal.robot_id,
            "action_type": proposal.action_type,
            "target": proposal.target,
            "destination": proposal.destination,
            "max_tcp_speed_mps": proposal.max_tcp_speed_mps,
            "max_force": proposal.max_force,
            "human_separation_m": proposal.human_separation_m,
            "hazards": list(proposal.hazards),
            "origin": proposal.origin,
        }
        self._gate.record_local_block(TOOL_NAME, summary, [item.to_dict() for item in findings])
