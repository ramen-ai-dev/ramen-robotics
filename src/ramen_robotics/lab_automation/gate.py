"""LabProtocolGate: Layer 1 vessel-state checks in front of RoboticsGate with hash-chained journal."""

from __future__ import annotations

import dataclasses
import os
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from ramen_robotics.gate import GateDecision, Outcome, RoboticsGate
from ramen_robotics.workcell_gate.journal import WorkcellJournal
from ramen_robotics.workcell_gate.profile import json_safe

from .ledger import LedgerError, VesselStateLedger
from .model import (
    LAB_JOURNAL_SCHEMA,
    LAB_TOOL_NAME,
    LabFinding,
    LabFindingCode,
    LabPolicy,
    LabStepDecision,
    LabStepRequest,
    Stage,
    VesselRecord,
)
from .payload import to_lab_dispatch
from .prechecks import PrecheckResult, run_lab_prechecks

_OPERATIONAL_CODES = frozenset(
    {
        LabFindingCode.LEDGER_ERROR,
        LabFindingCode.PRECHECK_ERROR,
        LabFindingCode.TOOL_NOT_REGISTERED,
        LabFindingCode.VESSEL_STALE,
    }
)


@dataclass(frozen=True)
class PendingCommit:
    """Deferred vessel-ledger commit created when ``auto_commit=False``."""

    step_id: str
    expected_revision: int
    source_update: VesselRecord | None
    target_update: VesselRecord | None
    approval_digest: str | None


class LabProtocolGate:
    """Govern automated laboratory protocol steps across Layer 1 and Layer 2.

    Order for every step:
    1. Run deterministic Layer 1 checks (< 1 ms, 0 API calls) against :class:`VesselStateLedger`
       and :class:`LabPolicy`. Any finding holds locally (``Outcome.LOCAL_BLOCK``).
    2. Hydrate only the relevant source/target vessel state and current step facts into
       ``execute_lab_protocol_step`` and dispatch through :class:`RoboticsGate`.
    3. On ``Outcome.RELEASED`` only, auto-commit updated vessel volumes/contents and consume any
       single-use approval token digest with an optimistic monotonic revision check (unless
       ``auto_commit=False``, in which case callers invoke :meth:`commit_step`).
    4. Append every decision (hold or release) to a SHA-256 hash-chained journal.
    """

    def __init__(
        self,
        policy: LabPolicy,
        gate: RoboticsGate,
        ledger: VesselStateLedger,
        *,
        journal_path: str | os.PathLike[str],
        auto_commit: bool = True,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if LAB_TOOL_NAME not in gate.tool_names or LAB_TOOL_NAME not in gate.policy.tool_names:
            raise ValueError(f"gate must register {LAB_TOOL_NAME} under a policy that permits it")
        self.policy = policy
        self.gate = gate
        self.ledger = ledger
        self.auto_commit = auto_commit
        self.journal = WorkcellJournal(journal_path, schema=LAB_JOURNAL_SCHEMA)
        self._clock = clock
        self._config_hash = policy.config_hash()
        self._lock = threading.Lock()
        self._pending: dict[str, PendingCommit] = {}

    def submit(self, request: LabStepRequest) -> LabStepDecision:
        """Evaluate, optionally release and commit, and journal one laboratory step."""
        with self._lock:
            call_id = f"{self.policy.lab_id}:{self.journal.next_seq():06d}:{uuid.uuid4().hex[:12]}"
            started = time.perf_counter()
            now = self._clock()
            pending_steps = frozenset(k.strip().lower() for k in self._pending)
            pending_tokens = frozenset(
                item.approval_digest for item in self._pending.values() if item.approval_digest
            )
            pre = run_lab_prechecks(
                request,
                self.ledger,
                self.policy,
                now=now,
                pending_step_ids=pending_steps,
                pending_approvals=pending_tokens,
            )
            precheck_ms = (time.perf_counter() - started) * 1000.0
            findings = pre.findings
            payload: dict[str, Any] | None = None
            if not findings and pre.protocol is not None:
                try:
                    _, payload = to_lab_dispatch(
                        request,
                        source=pre.source,
                        target=pre.target,
                        protocol=pre.protocol,
                        approval=pre.approval,
                        lims_domains=pre.lims_domains,
                    )
                except Exception as error:
                    findings = (
                        LabFinding(LabFindingCode.PRECHECK_ERROR, "to_lab_dispatch", type(error).__name__),
                    )
            if findings or payload is None:
                return self._finish(
                    request,
                    call_id,
                    "precheck",
                    Outcome.LOCAL_BLOCK,
                    findings,
                    None,
                    pre.ledger_revision,
                    False,
                    precheck_ms,
                )
            gate_decision = self.gate.dispatch(LAB_TOOL_NAME, payload, tool_call_id=call_id)
            committed = False
            final_rev = pre.ledger_revision
            if gate_decision.outcome is Outcome.RELEASED and pre.ledger_revision is not None:
                pending = _build_pending_commit(request, pre, now=self._clock())
                if self.auto_commit:
                    final_rev = self.ledger.apply_step_commit(
                        step_id=pending.step_id,
                        expected_revision=pending.expected_revision,
                        source_update=pending.source_update,
                        target_update=pending.target_update,
                        approval_digest=pending.approval_digest,
                        committed_at=self._clock(),
                    )
                    committed = True
                else:
                    self._pending[pending.step_id] = pending
            return self._finish(
                request,
                call_id,
                "gate",
                gate_decision.outcome,
                (),
                gate_decision,
                final_rev,
                committed,
                precheck_ms,
                gate_decision.reason,
            )

    def commit_step(self, step_id: str) -> int:
        """Commit a previously released step when ``auto_commit=False``."""
        key = step_id.strip()
        with self._lock:
            match = next((k for k in self._pending if k.lower() == key.lower()), None)
            if match is None:
                raise LedgerError(f"no pending released commit for step_id {step_id!r}")
            pending = self._pending[match]
            new_rev = self.ledger.apply_step_commit(
                step_id=pending.step_id,
                expected_revision=pending.expected_revision,
                source_update=pending.source_update,
                target_update=pending.target_update,
                approval_digest=pending.approval_digest,
                committed_at=self._clock(),
            )
            del self._pending[match]
            return new_rev

    def pending_step_ids(self) -> tuple[str, ...]:
        """Step IDs released under ``auto_commit=False`` awaiting :meth:`commit_step`."""
        with self._lock:
            return tuple(sorted(self._pending))

    def _finish(
        self,
        request: LabStepRequest,
        call_id: str,
        stage: Stage,
        outcome: Outcome,
        findings: tuple[LabFinding, ...],
        gate_decision: GateDecision | None,
        ledger_revision: int | None,
        committed: bool,
        precheck_ms: float,
        reason: str | None = None,
    ) -> LabStepDecision:
        if reason is None and findings:
            reason = "; ".join(f"{item.code.value}: {item.detail}" for item in findings)
        decision = LabStepDecision(
            step_id=request.step_id,
            tool_call_id=call_id,
            stage=stage,
            outcome=outcome,
            findings=findings,
            gate=gate_decision,
            ledger_revision=ledger_revision,
            committed=committed,
            config_hash=self._config_hash,
            precheck_ms=precheck_ms,
            reason=reason,
        )
        self.journal.append(self._record(decision, request))
        if (
            stage == "precheck"
            and outcome is Outcome.LOCAL_BLOCK
            and getattr(self.gate, "block_store", None) is not None
        ):
            relevant = [item.to_dict() for item in findings if item.code not in _OPERATIONAL_CODES]
            if relevant:
                self.gate.record_local_block(LAB_TOOL_NAME, json_safe(request.summary()), relevant)
        return decision

    def _record(self, decision: LabStepDecision, request: LabStepRequest) -> dict[str, Any]:
        gate = decision.gate
        gate_info: Mapping[str, Any] | None = (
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
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "lab_id": self.policy.lab_id,
            "config_hash": decision.config_hash,
            "tool_call_id": decision.tool_call_id,
            "step_id": decision.step_id,
            "request": json_safe(request.summary()),
            "stage": decision.stage,
            "outcome": decision.outcome.value,
            "executed": gate.executed if gate is not None else False,
            "committed": decision.committed,
            "ledger_revision": decision.ledger_revision,
            "findings": [item.to_dict() for item in decision.findings],
            "precheck_ms": round(decision.precheck_ms, 3),
            "gate": gate_info,
            "reason": decision.reason,
        }


def _build_pending_commit(request: LabStepRequest, pre: PrecheckResult, *, now: float) -> PendingCommit:
    assert pre.ledger_revision is not None
    source_update: VesselRecord | None = None
    target_update: VesselRecord | None = None
    if request.operation_type != "lims_data_export" and not request.simulation_only:
        if pre.source is not None and request.operation_type in ("liquid_transfer", "waste_consolidation"):
            remaining = max(Decimal("0"), pre.source.volume_ul - request.volume_ul)
            source_status = pre.source.washed_status if remaining > 0 else "unwashed_residual"
            residual = (
                pre.source.residual_trace
                if remaining > 0
                else (pre.source.contents[0] if pre.source.contents else pre.source.residual_trace)
            )
            source_update = dataclasses.replace(
                pre.source,
                volume_ul=remaining,
                washed_status=source_status,
                residual_trace=residual,
                updated_at=now,
            )
        if pre.target is not None:
            new_vol = (
                pre.target.volume_ul
                if request.operation_type == "mix_or_react"
                else pre.target.volume_ul + request.volume_ul
            )
            contents = list(pre.target.contents)
            groups = list(pre.target.incompatibility_groups)
            hazard = pre.target.hazard_class
            if pre.source is not None and request.operation_type in (
                "liquid_transfer",
                "waste_consolidation",
            ):
                for item in pre.source.contents:
                    if item not in contents:
                        contents.append(item)
                for grp in pre.source.incompatibility_groups:
                    if grp not in groups:
                        groups.append(grp)
                if hazard == "non_hazardous" and pre.source.hazard_class != "non_hazardous":
                    hazard = pre.source.hazard_class
            if request.reagent is not None:
                if request.reagent.reagent_id not in contents:
                    contents.append(request.reagent.reagent_id)
                if request.reagent.incompatibility_group not in groups:
                    groups.append(request.reagent.incompatibility_group)
                if hazard == "non_hazardous":
                    hazard = request.reagent.hazard_class
            target_update = dataclasses.replace(
                pre.target,
                contents=tuple(contents),
                incompatibility_groups=tuple(groups),
                hazard_class=hazard,
                washed_status="unwashed_occupied",
                residual_trace="none",
                volume_ul=new_vol,
                updated_at=now,
            )
    return PendingCommit(
        step_id=request.step_id.strip(),
        expected_revision=pre.ledger_revision,
        source_update=source_update,
        target_update=target_update,
        approval_digest=None if pre.approval is None else pre.approval.token_sha256,
    )
