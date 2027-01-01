"""NavGoalGate: local zone checks in front of :class:`RoboticsGate`, journaled in a hash chain.

Order for every goal:

1. take one :class:`ZoneSnapshot` from the :class:`ZoneStateProvider`;
2. run the Layer 1 checks; any finding holds the goal locally (``Outcome.LOCAL_BLOCK``,
   no evaluation request);
3. map the goal to the ``dispatch_navigation_goal`` tool and dispatch it through
   :class:`RoboticsGate`, which runs the host tool only on a verified ALLOW;
4. journal the decision, hold or release.

One evaluation per goal. A decided ``goal_id`` is never accepted again, and a hold on one goal
does not latch the zone: the next goal, with a fresh id, is checked on its own evidence.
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

from ramen_robotics.gate import GateDecision, Outcome, RoboticsGate
from ramen_robotics.workcell_gate import WorkcellJournal, read_entries
from ramen_robotics.workcell_gate.profile import canonical_json, json_safe

from .model import NavGoal, OperatingContext, ZoneSnapshot, ZoneStatus
from .payload import NAV_TOOL_NAME, to_dispatch
from .prechecks import REVIEW_CODES, NavFinding, NavFindingCode, NavGateConfig, ReleaseFacts, check_goal
from .state import ZoneStateProvider

NAV_JOURNAL_SCHEMA = "ramen-robotics.nav/1"
Stage = Literal["precheck", "gate"]


class NavAction(str, Enum):
    """What the host does with the goal."""

    FORWARD = "FORWARD"
    HOLD = "HOLD"
    HOLD_FOR_REVIEW = "HOLD_FOR_REVIEW"


@dataclass(frozen=True)
class NavGoalDecision:
    """The result of :meth:`NavGoalGate.submit`. Only ``Outcome.RELEASED`` reached the host tool."""

    goal_id: str
    tool_call_id: str
    stage: Stage
    outcome: Outcome
    action: NavAction
    findings: tuple[NavFinding, ...]
    gate: GateDecision | None
    snapshot_digest: str | None
    config_hash: str
    precheck_ms: float
    reason: str | None = None

    @property
    def hold(self) -> bool:
        return self.outcome is not Outcome.RELEASED

    @property
    def codes(self) -> tuple[NavFindingCode, ...]:
        return tuple(finding.code for finding in self.findings)

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe form for a diagnostics topic."""
        gate = self.gate
        return {
            "goal_id": self.goal_id,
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


class NavGoalGate:
    """Govern navigation goals for one fleet or site. Thread-safe; one goal at a time."""

    def __init__(
        self,
        gate: RoboticsGate,
        state: ZoneStateProvider,
        config: NavGateConfig,
        *,
        journal_path: str | os.PathLike[str],
        gate_id: str = "nav",
        clock: Callable[[], float] = time.time,
        operating_context: OperatingContext | None = None,
    ) -> None:
        if NAV_TOOL_NAME not in gate.tool_names or NAV_TOOL_NAME not in gate.policy.tool_names:
            raise ValueError(f"the gate must register {NAV_TOOL_NAME} under a policy that allows it")
        if not gate_id.strip() or ":" in gate_id:
            raise ValueError("gate_id must be non-blank and contain no ':'")
        self.gate = gate
        self.state = state
        self.config = config
        self.gate_id = gate_id
        self.journal = WorkcellJournal(journal_path, schema=NAV_JOURNAL_SCHEMA)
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
                str(e["goal"]["goal_id"]).strip() for e in read_entries(self.journal.path) if e.get("goal")
            }

    def submit(self, goal: NavGoal) -> NavGoalDecision:
        """Check, then dispatch or hold, then journal one goal."""
        with self._lock:
            call_id = f"{self.gate_id}:{self.journal.next_seq():06d}:{uuid.uuid4().hex[:12]}"
            started = time.perf_counter()
            findings, snapshot, statuses, releases = self._check(goal)
            precheck_ms = (time.perf_counter() - started) * 1000.0
            digest = snapshot.digest() if snapshot is not None else None
            payload: dict[str, Any] | None = None
            if not findings and snapshot is not None:
                try:
                    _, payload = to_dispatch(goal, statuses, releases, self.operating_context)
                except Exception as error:  # a mapping failure is a hold
                    findings = (
                        NavFinding(NavFindingCode.PRECHECK_ERROR, "to_dispatch", type(error).__name__),
                    )
            if findings or payload is None:
                return self._finish(
                    goal, call_id, "precheck", Outcome.LOCAL_BLOCK, findings, None, digest, precheck_ms
                )
            decision = self.gate.dispatch(NAV_TOOL_NAME, payload, tool_call_id=call_id)
            return self._finish(
                goal, call_id, "gate", decision.outcome, (), decision, digest, precheck_ms, decision.reason
            )

    def _check(
        self, goal: NavGoal
    ) -> tuple[tuple[NavFinding, ...], ZoneSnapshot | None, list[ZoneStatus], Mapping[str, ReleaseFacts]]:
        try:
            snapshot = self.state.snapshot()
        except Exception as error:  # an unreadable provider is a hold
            finding = NavFinding(NavFindingCode.PRECHECK_ERROR, "state_provider", type(error).__name__)
            return (finding,), None, [], {}
        result = check_goal(goal, snapshot, self.config, now=self._clock(), seen_goal_ids=self._seen)
        statuses = [snapshot.zones[zone_id] for zone_id in goal.route_zones if zone_id in snapshot.zones]
        return result.findings, snapshot, statuses, result.releases

    def _finish(
        self,
        goal: NavGoal,
        call_id: str,
        stage: Stage,
        outcome: Outcome,
        findings: tuple[NavFinding, ...],
        gate_decision: GateDecision | None,
        digest: str | None,
        precheck_ms: float,
        reason: str | None = None,
    ) -> NavGoalDecision:
        if reason is None and findings:
            reason = "; ".join(f"{finding.code.value}: {finding.detail}" for finding in findings)
        if outcome is Outcome.RELEASED:
            action = NavAction.FORWARD
        elif any(finding.code in REVIEW_CODES for finding in findings):
            action = NavAction.HOLD_FOR_REVIEW
        else:
            action = NavAction.HOLD
        decision = NavGoalDecision(
            goal_id=goal.goal_id,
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
        if isinstance(goal.goal_id, str) and goal.goal_id.strip():
            self._seen.add(goal.goal_id.strip())
        self.journal.append(self._record(decision, goal))
        if (
            stage == "precheck"
            and outcome is Outcome.LOCAL_BLOCK
            and getattr(self.gate, "block_store", None) is not None
        ):
            relevant = [item.to_dict() for item in findings if item.code is not NavFindingCode.PRECHECK_ERROR]
            self.gate.record_local_block(NAV_TOOL_NAME, json_safe(goal.summary()), relevant)
        return decision

    def _record(self, decision: NavGoalDecision, goal: NavGoal) -> dict[str, Any]:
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
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "gate_id": self.gate_id,
            "config_hash": decision.config_hash,
            "tool_call_id": decision.tool_call_id,
            "goal": json_safe(goal.summary()),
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
