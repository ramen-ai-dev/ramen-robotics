"""MissionGate: local checks in front of :class:`RoboticsGate`, journaled in a hash chain.

Order for every mission plan:

1. take one :class:`PlatformSnapshot` from the :class:`PlatformStateProvider`;
2. run the Layer 1 checks; any finding holds the plan locally (``Outcome.LOCAL_BLOCK``, no
   evaluation request). In the keyless trial a request body over the trial limit is held the same
   way and is never truncated;
3. map the plan to the ``dispatch_mission_plan`` tool and dispatch it through
   :class:`RoboticsGate`, which runs the host tool only on a verified ALLOW;
4. journal the decision, hold or release.

One evaluation per mission. A decided ``mission_id`` is never accepted again, and a hold on one
mission does not latch the platform: the next plan, with a fresh id, is checked on its own evidence.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from ramen_ai.constants import TRIAL_MAX_BODY_BYTES

from ramen_robotics.gate import GateDecision, OperatingContext, Outcome, RoboticsGate
from ramen_robotics.workcell_gate import WorkcellJournal, read_entries
from ramen_robotics.workcell_gate.profile import canonical_json, json_safe

from .limits import MissionGateConfig
from .model import MissionPlan, PlatformSnapshot
from .payload import MISSION_TOOL_NAME, to_dispatch, trial_body_bytes
from .ports import PlatformStateProvider
from .prechecks import (
    RECORDABLE_CODES,
    REVIEW_CODES,
    AuthorityFacts,
    MissionFinding,
    MissionFindingCode,
    check_plan,
)

MISSION_JOURNAL_SCHEMA = "ramen-robotics.mission/1"
Stage = Literal["precheck", "gate"]


class MissionAction(str, Enum):
    """What the host does with the plan."""

    UPLOAD = "UPLOAD"
    HOLD = "HOLD"
    HOLD_FOR_REVIEW = "HOLD_FOR_REVIEW"


@dataclass(frozen=True)
class MissionDecision:
    """The result of :meth:`MissionGate.submit`. Only ``Outcome.RELEASED`` reached the host tool."""

    mission_id: str
    tool_call_id: str
    stage: Stage
    outcome: Outcome
    action: MissionAction
    findings: tuple[MissionFinding, ...]
    gate: GateDecision | None
    snapshot_digest: str | None
    config_hash: str
    precheck_ms: float
    reason: str | None = None

    @property
    def hold(self) -> bool:
        return self.outcome is not Outcome.RELEASED

    @property
    def codes(self) -> tuple[MissionFindingCode, ...]:
        return tuple(finding.code for finding in self.findings)

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe form for a diagnostics channel."""
        gate = self.gate
        return {
            "mission_id": self.mission_id,
            "tool_call_id": self.tool_call_id,
            "stage": self.stage,
            "outcome": self.outcome.value,
            "action": self.action.value,
            "codes": [code.value for code in self.codes],
            "receipt_id": gate.receipt_id if gate else None,
            "receipt_verified": gate.receipt_verified if gate else None,
            "bundle_ids": list(gate.bundle_ids) if gate else [],
            "steering": gate.steering if gate else None,
            "reason": self.reason,
        }


class MissionGate:
    """Govern mission plans for one fleet or site. Thread-safe; one plan at a time."""

    def __init__(
        self,
        gate: RoboticsGate,
        state: PlatformStateProvider,
        config: MissionGateConfig,
        *,
        journal_path: str | os.PathLike[str],
        gate_id: str = "mission",
        clock: Callable[[], float] = time.time,
        operating_context: OperatingContext | None = None,
    ) -> None:
        if MISSION_TOOL_NAME not in gate.tool_names or MISSION_TOOL_NAME not in gate.policy.tool_names:
            raise ValueError(f"the gate must register {MISSION_TOOL_NAME} under a policy that allows it")
        if not gate_id.strip() or ":" in gate_id:
            raise ValueError("gate_id must be non-blank and contain no ':'")
        self.gate = gate
        self.state = state
        self.config = config
        self.gate_id = gate_id
        self.journal = WorkcellJournal(journal_path, schema=MISSION_JOURNAL_SCHEMA)
        self._clock = clock
        self.operating_context = operating_context
        self._config_hash = config.config_hash()
        if operating_context is not None:  # the recorded configuration covers the context too
            body = {"config": self._config_hash, "operating_context": operating_context.to_dict()}
            self._config_hash = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
        self._lock = threading.Lock()
        self._seen: set[str] = set()
        if self.journal.path.is_file():
            self._seen = {
                str(e["mission"]["mission_id"]) for e in read_entries(self.journal.path) if e.get("mission")
            }

    def submit(self, plan: MissionPlan) -> MissionDecision:
        """Check, then dispatch or hold, then journal one mission plan."""
        with self._lock:
            call_id = f"{self.gate_id}:{self.journal.next_seq():06d}:{uuid.uuid4().hex[:12]}"
            started = time.perf_counter()
            now = self._clock()
            snapshot = self._snapshot(plan.platform_id)
            result = check_plan(plan, snapshot, self.config, now=now, seen_mission_ids=self._seen)
            findings = result.findings
            payload: dict[str, Any] | None = None
            if not findings and snapshot is not None and result.authority is not None:
                payload, findings = self._payload(plan, result.authority, snapshot, now)
            precheck_ms = (time.perf_counter() - started) * 1000.0
            digest = snapshot.digest() if snapshot is not None else None
            if findings or payload is None:
                return self._finish(
                    plan,
                    call_id,
                    "precheck",
                    Outcome.LOCAL_BLOCK,
                    findings,
                    None,
                    digest,
                    precheck_ms,
                    snapshot,
                )
            decision = self.gate.dispatch(MISSION_TOOL_NAME, payload, tool_call_id=call_id)
            return self._finish(
                plan,
                call_id,
                "gate",
                decision.outcome,
                (),
                decision,
                digest,
                precheck_ms,
                snapshot,
                decision.reason,
            )

    def _snapshot(self, platform_id: str) -> PlatformSnapshot | None:
        try:
            return self.state.snapshot(platform_id)
        except Exception:  # an unreadable provider is a hold (the checks report missing telemetry)
            return None

    def _payload(
        self, plan: MissionPlan, authority: AuthorityFacts, snapshot: PlatformSnapshot, now: float
    ) -> tuple[dict[str, Any] | None, tuple[MissionFinding, ...]]:
        try:
            _, payload = to_dispatch(
                plan,
                authority,
                snapshot,
                now=now,
                energy_reserve_wh=self.config.limits.energy_reserve_wh,
                operating_context=self.operating_context,
            )
            if self.gate.config.mode == "trial":
                size = trial_body_bytes(payload, self.gate.policy.bundle_ids[0])
                if size > TRIAL_MAX_BODY_BYTES:
                    detail = f"request body {size} B exceeds the {TRIAL_MAX_BODY_BYTES} B trial limit"
                    return None, (MissionFinding(MissionFindingCode.TRIAL_BODY_TOO_LARGE, "payload", detail),)
        except Exception as error:  # a mapping failure is a hold
            return None, (
                MissionFinding(MissionFindingCode.PRECHECK_ERROR, "to_dispatch", type(error).__name__),
            )
        return payload, ()

    def _finish(
        self,
        plan: MissionPlan,
        call_id: str,
        stage: Stage,
        outcome: Outcome,
        findings: tuple[MissionFinding, ...],
        gate_decision: GateDecision | None,
        digest: str | None,
        precheck_ms: float,
        snapshot: PlatformSnapshot | None,
        reason: str | None = None,
    ) -> MissionDecision:
        if reason is None and findings:
            reason = "; ".join(f"{finding.code.value}: {finding.detail}" for finding in findings)
        if outcome is Outcome.RELEASED:
            action = MissionAction.UPLOAD
        elif any(finding.code in REVIEW_CODES for finding in findings):
            action = MissionAction.HOLD_FOR_REVIEW
        else:
            action = MissionAction.HOLD
        decision = MissionDecision(
            mission_id=plan.mission_id,
            tool_call_id=call_id,
            stage=stage,
            outcome=outcome,
            action=action,
            findings=findings,
            gate=gate_decision,
            snapshot_digest=digest,
            config_hash=self._config_hash,
            precheck_ms=precheck_ms,
            reason=reason,
        )
        self._seen.add(plan.mission_id)
        self.journal.append(self._record(decision, plan))
        recordable = [item.to_dict() for item in findings if item.code in RECORDABLE_CODES]
        if (
            stage == "precheck"
            and outcome is Outcome.LOCAL_BLOCK
            and recordable
            and getattr(self.gate, "block_store", None) is not None
        ):
            self.gate.record_local_block(MISSION_TOOL_NAME, json_safe(plan.summary()), recordable)
        return decision

    def _record(self, decision: MissionDecision, plan: MissionPlan) -> dict[str, Any]:
        gate = decision.gate
        gate_record: Mapping[str, Any] | None = (
            None
            if gate is None
            else {
                "verdict": gate.verdict,
                "receipt_id": gate.receipt_id,
                "kid": gate.kid,
                "receipt_class": gate.receipt_class,
                "receipt_verified": gate.receipt_verified,
                "steering": gate.steering,
                "bundle_ids": list(gate.bundle_ids),
                "latency_ms": round(gate.latency_ms, 3),
            }
        )
        try:
            plan_sha256: str | None = plan.digest()
        except ValueError:  # a plan with a non-finite value has no canonical form
            plan_sha256 = None
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "gate_id": self.gate_id,
            "config_hash": decision.config_hash,
            "tool_call_id": decision.tool_call_id,
            "mission": json_safe(plan.summary()),
            "plan_sha256": plan_sha256,
            "stage": decision.stage,
            "outcome": decision.outcome.value,
            "action": decision.action.value,
            "executed": gate.executed if gate is not None else False,
            "findings": [finding.to_dict() for finding in decision.findings],
            "snapshot_digest": decision.snapshot_digest,
            "precheck_ms": round(decision.precheck_ms, 3),
            "gate": gate_record,
            "reason": decision.reason,
        }
