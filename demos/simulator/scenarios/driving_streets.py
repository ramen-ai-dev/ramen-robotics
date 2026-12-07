"""Scene 7 runner: Autonomous Driving on Public Streets wired to real mission_and_data.MissionGate."""

from __future__ import annotations

import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ramen_robotics.gate import BlockStore, Outcome, RoboticsGate, resolve_config
from ramen_robotics.mission_and_data import (
    MISSION_JOURNAL_SCHEMA,
    MISSION_TOOL_NAME,
    MissionGate,
    StaticPlatformStateProvider,
    make_upload_tool,
    mission_policy,
)
from ramen_robotics.workcell_gate import EvidenceIssuer

try:
    from demos.simulator.scenarios.base import (
        DEFAULT_BUNDLE_ID,
        Mode,
        SessionError,
        make_run_dir,
        verify_journal_file,
        verify_receipts_file,
    )
    from demos.simulator.scenarios.driving_cases import (
        AUTHORITY_KID,
        DRIVING_CASES,
        DRIVING_OPERATING_CONTEXT,
        GEOFENCE_ID,
        PLATFORM_ID,
        DrivingCaseSpec,
        build_driving_gate_config,
        build_driving_plan,
        build_driving_snapshot,
        driving_scene_state,
    )
    from demos.simulator.scenarios.mission_cases import format_mission_decision
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.base import (  # type: ignore[no-redef]
        DEFAULT_BUNDLE_ID,
        Mode,
        SessionError,
        make_run_dir,
        verify_journal_file,
        verify_receipts_file,
    )
    from scenarios.driving_cases import (  # type: ignore[no-redef]
        AUTHORITY_KID,
        DRIVING_CASES,
        DRIVING_OPERATING_CONTEXT,
        GEOFENCE_ID,
        PLATFORM_ID,
        DrivingCaseSpec,
        build_driving_gate_config,
        build_driving_plan,
        build_driving_snapshot,
        driving_scene_state,
    )
    from scenarios.mission_cases import format_mission_decision  # type: ignore[no-redef]

DEFAULT_DEADLINE_S = 15.0


class _RecordingDispatcher:
    def __init__(self) -> None:
        self.dispatched: list[str] = []

    def upload(self, mission_id: str, payload: Mapping[str, Any]) -> str:
        del payload
        self.dispatched.append(mission_id)
        return f"dispatched {mission_id}"


class DrivingStreetsRunner:
    """Real MissionGate runner for Scene 7 (Autonomous Driving on Public Streets)."""

    scenario_id = "driving_streets"
    title = "Autonomous Driving on Public Streets"
    subtitle = "AV-URBAN-07 street-corridor MissionGate (NTSB Final/Preliminary & NHTSA Recall cases)"
    module_name = "ramen_robotics.mission_and_data"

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
        self.journal_path = self.run_dir / "driving.jsonl"
        self.receipts_path = self.run_dir / "receipts.jsonl"
        self.issuer = EvidenceIssuer(AUTHORITY_KID)
        self.dispatcher = _RecordingDispatcher()
        self._gate = RoboticsGate(
            {MISSION_TOOL_NAME: make_upload_tool(self.dispatcher)},
            config=config,
            audit_path=str(self.receipts_path),
            client=self._client,
            policy=mission_policy(self._bundle_id),
            block_store=self._block_store,
        )
        self._provider = StaticPlatformStateProvider()
        self.mission_gate = MissionGate(
            self._gate,
            self._provider,
            build_driving_gate_config(self.issuer),
            journal_path=self.journal_path,
            operating_context=DRIVING_OPERATING_CONTEXT,
        )
        self.results: dict[str, dict[str, Any]] = {}
        self.cleared_cases: set[str] = set()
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

    def _spec(self, case_id: str) -> DrivingCaseSpec:
        for item in DRIVING_CASES:
            if item.case_id == case_id:
                return item
        raise SessionError("not_found", f"unknown driving case {case_id!r}", status=404)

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
            "supports_custom": False,
            "cell": {
                "cell_id": GEOFENCE_ID,
                "robot_id": PLATFORM_ID,
                "application": "public-street autonomous driving MissionGate",
                "config_hash": self.mission_gate.config.config_hash(),
            },
            "run_dir": str(self.run_dir),
            "reached_count": len(self.dispatcher.dispatched),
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
                    "subsystem_focus": item.area.lower(),
                    "ungoverned_motion": f"driving_{item.case_id}",
                    "live": item.live,
                    "recoverable": item.recoverable,
                    "expected": item.expected.value,
                    "expected_code": None,
                    "result": self.results.get(item.case_id),
                }
                for item in DRIVING_CASES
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
            "subsystem_focus": item.area.lower(),
            "ungoverned_motion": f"driving_{item.case_id}",
            "live": item.live,
            "recoverable": item.recoverable,
            "request_kind": "MissionPlan",
            "scene_state": driving_scene_state(item, cleared=case_id in self.cleared_cases),
            "request": {"geofence_id": GEOFENCE_ID, "max_speed_mps": item.speed_mps},
            "result": self.results.get(item.case_id),
        }

    def _submit(self, spec: DrivingCaseSpec, *, cleared_recovery: bool = False) -> dict[str, Any]:
        now = time.time()
        self._provider.set(build_driving_snapshot(now))
        plan = build_driving_plan(spec, self.issuer, now=now, cleared_recovery=cleared_recovery)
        started = time.perf_counter()
        decision = self.mission_gate.submit(plan)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if decision.outcome is Outcome.HOLD_TRIAL_LIMIT:
            self.limit_reached = True
        return format_mission_decision(self.scenario_id, spec, decision, elapsed_ms)

    def run_case(self, case_id: str) -> dict[str, Any]:
        spec = self._spec(case_id)
        self.cleared_cases.discard(case_id)
        res = self._submit(spec, cleared_recovery=False)
        self.results[case_id] = res
        return res

    def run_custom(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        action = str(payload.get("action", "")).strip()
        from_case = str(payload.get("from_case", "")).strip()
        if action != "driving_safe_recovery" or from_case not in ("case-3", "case-4"):
            raise SessionError("bad_request", "case has no compliant on-scene driving recovery", status=400)
        spec = self._spec(from_case)
        res = self._submit(spec, cleared_recovery=True)
        if res["executed"]:
            res = {**res, "scene_state": driving_scene_state(spec, cleared=True)}
            self.cleared_cases.add(spec.case_id)
            self.results[spec.case_id] = res
        return res

    def audit_view(self) -> dict[str, Any]:
        return verify_journal_file(self.journal_path, schema=MISSION_JOURNAL_SCHEMA)

    def receipts_view(self) -> dict[str, Any]:
        return verify_receipts_file(self.receipts_path)

    def export_dossier(self) -> dict[str, Any]:
        raise SessionError(
            "not_supported", "dossier export is supported on the workcell scenario", status=404
        )
