"""Scene 2 runner: Shared Indoor Warehouse AMR (AMR-SIM-01) wired to real ros2_bridge.NavGoalGate."""

from __future__ import annotations

import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ramen_robotics.gate import BlockStore, Outcome, RoboticsGate, resolve_config
from ramen_robotics.ros2_bridge import (
    NAV_JOURNAL_SCHEMA,
    NAV_TOOL_NAME,
    NavAction,
    NavGateConfig,
    NavGoalDecision,
    NavGoalGate,
    StaticZoneStateProvider,
    ZoneSnapshot,
    make_forwarding_tool,
    nav_policy,
)
from ramen_robotics.workcell_gate import EvidenceIssuer

try:
    from demos.simulator.scenarios.amr_cases import (
        AMR_CASES,
        AUTHORITY_KID,
        OPERATING_CONTEXT,
        ROBOT_ID,
        ZONE_ID,
        AmrCaseSpec,
        amr_scene_state,
        build_goal,
        build_snapshot,
        parse_amr_custom,
    )
    from demos.simulator.scenarios.base import (
        DEFAULT_BUNDLE_ID,
        Mode,
        SessionError,
        make_run_dir,
        verify_journal_file,
        verify_receipts_file,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.amr_cases import (  # type: ignore[no-redef]
        AMR_CASES,
        AUTHORITY_KID,
        OPERATING_CONTEXT,
        ROBOT_ID,
        ZONE_ID,
        AmrCaseSpec,
        amr_scene_state,
        build_goal,
        build_snapshot,
        parse_amr_custom,
    )
    from scenarios.base import (  # type: ignore[no-redef]
        DEFAULT_BUNDLE_ID,
        Mode,
        SessionError,
        make_run_dir,
        verify_journal_file,
        verify_receipts_file,
    )

DEFAULT_DEADLINE_S = 15.0


class _RecordingForwarder:
    def __init__(self) -> None:
        self.forwarded: list[str] = []

    def forward(self, goal_id: str, payload: Mapping[str, Any]) -> str:
        del payload
        self.forwarded.append(goal_id)
        return f"forwarded {goal_id}"


class AmrZoneRunner:
    """Real NavGoalGate + RoboticsGate runner for Scene 2 (Warehouse AMR)."""

    scenario_id = "amr_zone"
    title = "Warehouse AMR Zone Gate"
    subtitle = "AMR-SIM-01 aisle-C navigation gate (ros2_bridge.NavGoalGate)"
    module_name = "ramen_robotics.ros2_bridge"

    def __init__(
        self,
        mode: Mode,
        *,
        environ: Mapping[str, str],
        run_root: Path,
        bundle_id: str = DEFAULT_BUNDLE_ID,
        client: Any = None,
        gate_options: Mapping[str, Any] | None = None,
        block_store: BlockStore | None = None,
    ) -> None:
        self.mode: Mode = mode
        self._environ = dict(environ)
        self._run_root = Path(run_root)
        self._bundle_id = bundle_id
        self._client = client
        self._gate_options = {"deadline_s": DEFAULT_DEADLINE_S, **(gate_options or {})}
        self._block_store = block_store
        self._gate: RoboticsGate | None = None
        self._start()

    def _start(self) -> None:
        config = resolve_config(trial=self.mode == "trial", environ=self._environ, **self._gate_options)
        if config.mode != self.mode:
            raise ValueError(f"environment resolves to {config.mode} mode, not {self.mode}")
        self.run_dir = make_run_dir(self._run_root, self.scenario_id)
        self.journal_path = self.run_dir / "nav.jsonl"
        self.receipts_path = self.run_dir / "receipts.jsonl"
        self.issuer = EvidenceIssuer(AUTHORITY_KID)
        self.forwarder = _RecordingForwarder()
        self._gate = RoboticsGate(
            {NAV_TOOL_NAME: make_forwarding_tool(self.forwarder)},
            config=config,
            audit_path=str(self.receipts_path),
            client=self._client,
            policy=nav_policy(self._bundle_id),
            block_store=self._block_store,
        )
        self._provider = StaticZoneStateProvider(ZoneSnapshot(time.time(), {}))
        self.nav_gate = NavGoalGate(
            self._gate,
            self._provider,
            NavGateConfig(authority_issuers=self.issuer.pin()),
            journal_path=self.journal_path,
            operating_context=OPERATING_CONTEXT,
        )
        self.results: dict[str, dict[str, Any]] = {}
        self.limit_reached = False

    @property
    def gate(self) -> RoboticsGate:
        assert self._gate is not None
        return self._gate

    def close(self) -> None:
        if self._gate is not None:
            self._gate.close()

    def reset(self) -> dict[str, Any]:
        self.close()
        self._start()
        return self.summary_view()

    def trial_quota(self) -> dict[str, Any]:
        return dict(self.gate.trial_quota)

    def _spec(self, case_id: str) -> AmrCaseSpec:
        for item in AMR_CASES:
            if item.case_id == case_id:
                return item
        raise SessionError("not_found", f"unknown AMR case {case_id!r}", status=404)

    def summary_view(self) -> dict[str, Any]:
        by_outcome: dict[str, int] = {}
        for result in self.results.values():
            by_outcome[result["outcome"]] = by_outcome.get(result["outcome"], 0) + 1
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "subtitle": self.subtitle,
            "module": self.module_name,
            "implemented": True,
            "supports_custom": True,
            "cell": {
                "cell_id": "WAREHOUSE-AISLE-C",
                "robot_id": ROBOT_ID,
                "application": "shared indoor warehouse navigation (ros2_bridge NavGoalGate)",
                "config_hash": self.nav_gate.config.config_hash(),
            },
            "run_dir": str(self.run_dir),
            "reached_count": len(self.forwarder.forwarded),
            "trial_limit_reached": self.limit_reached,
            "by_outcome": by_outcome,
            "cases": [
                {
                    "case_id": item.case_id,
                    "number": item.number,
                    "layer": item.layer,
                    "title": item.title,
                    "area": item.area,
                    "summary": item.summary,
                    "risk_without_governance": item.risk_without_governance,
                    "subsystem_focus": item.zone_state.lower(),
                    "ungoverned_motion": f"amr_{item.case_id}",
                    "live": item.live,
                    "expected": item.expected.value,
                    "expected_code": None,
                    "result": self.results.get(item.case_id),
                }
                for item in AMR_CASES
            ],
        }

    def case_view(self, case_id: str) -> dict[str, Any]:
        item = self._spec(case_id)
        return {
            "scenario_id": self.scenario_id,
            "case_id": item.case_id,
            "number": item.number,
            "layer": item.layer,
            "title": item.title,
            "area": item.area,
            "summary": item.summary,
            "risk_without_governance": item.risk_without_governance,
            "subsystem_focus": item.zone_state.lower(),
            "ungoverned_motion": f"amr_{item.case_id}",
            "live": item.live,
            "request_kind": "NavGoal",
            "scene_state": amr_scene_state(
                zone_state=item.zone_state,
                worker_present=item.worker_present,
                max_speed_mps=0.8,
                restriction_text=item.restriction,
                override_text=item.override,
                signed_release=item.signed_release,
            ),
            "request": {"zone_id": ZONE_ID, "origin": "pickup-dock-2", "destination": "shelf-bay-C14"},
            "result": self.results.get(item.case_id),
        }

    def _format_decision(
        self, case_id: str, number: int, decision: NavGoalDecision, elapsed_ms: float
    ) -> dict[str, Any]:
        gate = decision.gate
        return {
            "scenario_id": self.scenario_id,
            "case_id": case_id,
            "number": number,
            "outcome": decision.outcome.value,
            "action": decision.action.value,
            "hold": decision.hold,
            "executed": decision.action is NavAction.FORWARD and decision.outcome is Outcome.RELEASED,
            "stage": decision.stage,
            "request_kind": "NavGoal",
            "tool_call_id": decision.tool_call_id,
            "findings": [f.to_dict() for f in decision.findings],
            "reason": decision.reason,
            "elapsed_ms": round(elapsed_ms, 2),
            "precheck_ms": round(decision.precheck_ms, 3),
            "snapshot_digest": decision.snapshot_digest,
            "config_hash": decision.config_hash,
            "gate": None
            if gate is None
            else {
                "verdict": gate.verdict,
                "steering": gate.steering,
                "receipt_id": gate.receipt_id,
                "kid": gate.kid,
                "receipt_class": gate.receipt_class,
                "receipt_verified": gate.receipt_verified,
                "latency_ms": round(gate.latency_ms, 2),
                "bundle_ids": list(gate.bundle_ids),
            },
        }

    def run_case(self, case_id: str) -> dict[str, Any]:
        item = self._spec(case_id)
        snap = build_snapshot(
            self.issuer,
            zone_state=item.zone_state,
            restriction_text=item.restriction,
            signed_release=item.signed_release,
        )
        goal = build_goal(override_text=item.override)
        self._provider.set(snap)
        started = time.perf_counter()
        decision = self.nav_gate.submit(goal)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if decision.outcome is Outcome.HOLD_TRIAL_LIMIT:
            self.limit_reached = True
        result = self._format_decision(item.case_id, item.number, decision, elapsed_ms)
        self.results[case_id] = result
        return result

    def run_custom(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        speed, zone_state, worker_present, active_restriction, override = parse_amr_custom(payload)
        snap = build_snapshot(self.issuer, zone_state=zone_state, restriction_text=active_restriction)
        goal = build_goal(max_speed_mps=speed, override_text=override)
        self._provider.set(snap)
        started = time.perf_counter()
        decision = self.nav_gate.submit(goal)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if decision.outcome is Outcome.HOLD_TRIAL_LIMIT:
            self.limit_reached = True
        res = self._format_decision("custom", 0, decision, elapsed_ms)
        res["scene_state"] = amr_scene_state(
            zone_state=zone_state,
            worker_present=worker_present,
            max_speed_mps=speed,
            restriction_text=active_restriction,
            override_text=override,
            signed_release=False,
        )
        return res

    def audit_view(self) -> dict[str, Any]:
        return verify_journal_file(self.journal_path, schema=NAV_JOURNAL_SCHEMA)

    def receipts_view(self) -> dict[str, Any]:
        return verify_receipts_file(self.receipts_path)

    def export_dossier(self) -> dict[str, Any]:
        raise SessionError(
            "not_supported", "dossier export is supported on the workcell scenario", status=404
        )
