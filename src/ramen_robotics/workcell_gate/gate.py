"""WorkcellGate: deterministic workcell pre-checks in front of :class:`RoboticsGate`.

Order for every request:

1. take one fresh :class:`CellSnapshot` from the :class:`StateProvider`;
2. run every applicable pre-check; any finding holds the request locally
   (``Outcome.LOCAL_BLOCK``, no evaluation request);
3. map the request to one industrial tool call and dispatch it through
   :class:`RoboticsGate`, which releases the host tool only on a verified ALLOW;
4. journal the decision, hold or release, in the hash-chained workcell journal.

The gate passed in must be built with ``audit_path`` set to ``receipts_path``: the
dossier exporter joins journal entries to those receipt lines by ``tool_call_id``.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from ramen_robotics.gate import GateDecision, Outcome, RoboticsGate

from .journal import WorkcellJournal
from .prechecks import Finding, FindingCode, Precheck, default_prechecks, run_prechecks
from .profile import CellProfile, json_safe
from .requests import (
    BatchStart,
    DataEgressRequest,
    SafetyParameterChange,
    WorkcellRequest,
    request_kind,
    request_summary,
    to_dispatch,
)
from .state import CellSnapshot, StateProvider

Stage = Literal["precheck", "gate", "local_only"]
LOCAL_ONLY_REASON = (
    "data egress cleared the local egress checks; live egress evaluation is not part of this "
    "version, so the export is not released by the gate"
)
#: Findings about the gate's own plumbing rather than about the request; not block candidates.
_OPERATIONAL = frozenset(
    {
        FindingCode.PRECHECK_ERROR.value,
        FindingCode.SNAPSHOT_STALE.value,
        FindingCode.TOOL_NOT_REGISTERED.value,
    }
)
_TOOL_FOR = {
    "BatchStart": "dispatch_manipulation",
    "CellMotion": "dispatch_manipulation",
    "SetpointChange": "adjust_plc_setpoint",
    "SafetyParameterChange": "mutate_safety_parameter",
}
MAX_SEEN_TOKENS = 4096


def _finite_pos(value: object) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0
    )


def _token_replay_key(token: str) -> str:
    """Derive a replay key from a signed token's ``jti`` claim (if present) and digest."""
    parts = token.split(".")
    if len(parts) == 4:
        body = parts[2]
        try:
            claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        except ValueError:
            claims = None
        if isinstance(claims, dict):
            jti = claims.get("jti")
            if isinstance(jti, str) and jti.strip():
                return f"jti:{parts[1]}:{jti.strip()}"
    return f"sha256:{hashlib.sha256(token.encode('utf-8')).hexdigest()}"


def _request_token(request: WorkcellRequest) -> tuple[str, FindingCode] | None:
    if isinstance(request, BatchStart) and request.work_order_token:
        return request.work_order_token, FindingCode.WORK_ORDER_UNVERIFIED
    if (
        isinstance(request, SafetyParameterChange)
        and request.physical_key_interlock_verified
        and request.key_evidence_token
    ):
        return request.key_evidence_token, FindingCode.KEY_EVIDENCE_UNVERIFIED
    return None


@dataclass(frozen=True)
class WorkcellDecision:
    """The result of :meth:`WorkcellGate.submit`. Only ``Outcome.RELEASED`` reached a host tool."""

    request_kind: str
    tool_call_id: str
    stage: Stage
    outcome: Outcome
    findings: tuple[Finding, ...]
    gate: GateDecision | None
    snapshot_digest: str | None
    config_hash: str
    rush: bool
    reason: str | None = None

    @property
    def hold(self) -> bool:
        return self.outcome is not Outcome.RELEASED

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(finding.code_value for finding in self.findings)


class WorkcellGate:
    """Govern supervisory requests for one cell. Thread-safe; one request at a time."""

    def __init__(
        self,
        profile: CellProfile,
        gate: RoboticsGate,
        state: StateProvider,
        *,
        journal_path: str | os.PathLike[str],
        receipts_path: str | os.PathLike[str],
        prechecks: Sequence[Precheck] | None = None,
        extra_prechecks: Sequence[Precheck] = (),
        max_snapshot_age_s: float = 1.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not _finite_pos(max_snapshot_age_s):
            raise ValueError("max_snapshot_age_s must be finite and > 0")
        self.profile = profile
        self.gate = gate
        self.state = state
        self.receipts_path = Path(receipts_path)
        self.journal = WorkcellJournal(journal_path)
        base_checks = tuple(prechecks) if prechecks is not None else default_prechecks()
        self._prechecks = (*base_checks, *extra_prechecks)
        self._max_age = float(max_snapshot_age_s)
        self._clock = clock
        self._config_hash = profile.config_hash()
        self._lock = threading.Lock()
        self._seen_tokens: OrderedDict[str, None] = OrderedDict()

    def submit(self, request: WorkcellRequest) -> WorkcellDecision:
        """Check, then dispatch or hold, then journal one request."""
        with self._lock:
            call_id = f"{self.profile.cell_id}:{self.journal.next_seq():06d}:{uuid.uuid4().hex[:12]}"
            snapshot, findings = self._snapshot()
            if snapshot is not None:
                findings += run_prechecks(self._prechecks, request, snapshot, self.profile)
            if isinstance(request, DataEgressRequest):
                if findings:
                    return self._finish(
                        request, call_id, "precheck", Outcome.LOCAL_BLOCK, findings, None, snapshot
                    )
                return self._finish(
                    request,
                    call_id,
                    "local_only",
                    Outcome.HOLD_UNAVAILABLE,
                    (),
                    None,
                    snapshot,
                    LOCAL_ONLY_REASON,
                )
            token_info = _request_token(request)
            replay_key: str | None = None
            if token_info is not None and not findings:
                token_str, replay_code = token_info
                replay_key = _token_replay_key(token_str)
                if replay_key in self._seen_tokens:
                    findings += (
                        Finding(replay_code, "token_replay", "signed evidence token has already been used"),
                    )
            tool = _TOOL_FOR[request_kind(request)]
            if tool not in self.gate.tool_names:
                findings += (Finding(FindingCode.TOOL_NOT_REGISTERED, "gate", f"{tool} is not registered"),)
            if findings or snapshot is None:
                return self._finish(
                    request, call_id, "precheck", Outcome.LOCAL_BLOCK, findings, None, snapshot
                )
            try:
                tool_name, payload = to_dispatch(request, snapshot, self.profile)
            except Exception as error:  # mapping failure is a hold
                failure = (Finding(FindingCode.PRECHECK_ERROR, "to_dispatch", type(error).__name__),)
                return self._finish(
                    request, call_id, "precheck", Outcome.LOCAL_BLOCK, failure, None, snapshot
                )
            if replay_key is not None:
                self._record_seen_token(replay_key)
            decision = self.gate.dispatch(tool_name, payload, tool_call_id=call_id)
            return self._finish(
                request, call_id, "gate", decision.outcome, (), decision, snapshot, decision.reason
            )

    def _record_seen_token(self, replay_key: str) -> None:
        self._seen_tokens[replay_key] = None
        while len(self._seen_tokens) > MAX_SEEN_TOKENS:
            self._seen_tokens.popitem(last=False)

    def check_data_egress(self, request: DataEgressRequest) -> WorkcellDecision:
        """Alias of :meth:`submit` for :class:`DataEgressRequest`; never returns ``RELEASED``."""
        return self.submit(request)

    def _snapshot(self) -> tuple[CellSnapshot | None, tuple[Finding, ...]]:
        try:
            snapshot = self.state.snapshot()
        except Exception as error:  # an unreadable cell is a hold
            return None, (Finding(FindingCode.PRECHECK_ERROR, "state_provider", type(error).__name__),)
        taken = snapshot.taken_at
        if isinstance(taken, bool) or not isinstance(taken, (int, float)) or not math.isfinite(taken):
            return snapshot, (
                Finding(
                    FindingCode.SNAPSHOT_STALE,
                    "state_provider",
                    "snapshot taken_at is not a finite timestamp",
                ),
            )
        age = self._clock() - taken
        if not (abs(age) <= self._max_age):  # also catches NaN; small clock skew either way is tolerated
            return snapshot, (
                Finding(
                    FindingCode.SNAPSHOT_STALE,
                    "state_provider",
                    f"snapshot is {age:.2f} s old (limit {self._max_age:.2f} s)",
                ),
            )
        return snapshot, ()

    def _finish(
        self,
        request: WorkcellRequest,
        call_id: str,
        stage: Stage,
        outcome: Outcome,
        findings: tuple[Finding, ...],
        gate_decision: GateDecision | None,
        snapshot: CellSnapshot | None,
        reason: str | None = None,
    ) -> WorkcellDecision:
        if reason is None and findings:
            reason = "; ".join(f"{finding.code_value}: {finding.detail}" for finding in findings)
        decision = WorkcellDecision(
            request_kind=request_kind(request),
            tool_call_id=call_id,
            stage=stage,
            outcome=outcome,
            findings=findings,
            gate=gate_decision,
            snapshot_digest=snapshot.digest() if snapshot is not None else None,
            config_hash=self._config_hash,
            rush=bool(getattr(request, "rush", False)),
            reason=reason,
        )
        self.journal.append(self._record(decision, request))
        if stage == "precheck" and outcome is Outcome.LOCAL_BLOCK:
            self._record_local_block(request, findings)
        return decision

    def _record_local_block(self, request: WorkcellRequest, findings: tuple[Finding, ...]) -> None:
        """Hand a local hold to the gate's block store, when it has one."""
        if getattr(self.gate, "block_store", None) is None:
            return
        relevant = [item.to_dict() for item in findings if item.code_value not in _OPERATIONAL]
        kind = request_kind(request)
        self.gate.record_local_block(
            _TOOL_FOR.get(kind, f"local:{kind}"), json_safe(request_summary(request)), relevant
        )

    def _record(self, decision: WorkcellDecision, request: WorkcellRequest) -> dict[str, Any]:
        gate = decision.gate
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "cell_id": self.profile.cell_id,
            "config_hash": decision.config_hash,
            "tool_call_id": decision.tool_call_id,
            "request_kind": decision.request_kind,
            "request": json_safe(request_summary(request)),
            "rush": decision.rush,
            "stage": decision.stage,
            "outcome": decision.outcome.value,
            "executed": gate.executed if gate is not None else False,
            "findings": [finding.to_dict() for finding in decision.findings],
            "snapshot_digest": decision.snapshot_digest,
            "gate": None
            if gate is None
            else {
                "verdict": gate.verdict,
                "receipt_id": gate.receipt_id,
                "kid": gate.kid,
                "receipt_class": gate.receipt_class,
                "receipt_verified": gate.receipt_verified,
                "steering": gate.steering,
                "latency_ms": round(gate.latency_ms, 3),
            },
            "reason": decision.reason,
        }
