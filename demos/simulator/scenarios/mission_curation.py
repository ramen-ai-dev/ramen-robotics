"""Scene 4 runner: Outdoor Autonomous Platform (MissionGate) + Pre-Training TrajectoryCurator."""

from __future__ import annotations

import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ramen_robotics.gate import BlockStore, Outcome, RoboticsGate, resolve_config
from ramen_robotics.mission_and_data import (
    EPISODE_TOOL_NAME,
    MISSION_JOURNAL_SCHEMA,
    MISSION_TOOL_NAME,
    GateEpisodeEvaluator,
    MissionGate,
    RecordingKeepSink,
    StaticPlatformStateProvider,
    TrajectoryCurator,
    episode_policy,
    make_keep_tool,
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
    from demos.simulator.scenarios.mission_cases import (
        AUTHORITY_KID,
        EPISODE_LIMITS,
        GEOFENCE_ID,
        MISSION_CASES,
        MISSION_OPERATING_CONTEXT,
        PLATFORM_ID,
        MissionCaseSpec,
        build_gate_config,
        build_plan,
        build_snapshot,
        build_synthetic_episodes,
        format_mission_decision,
        mission_scene_state,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.base import (  # type: ignore[no-redef]
        DEFAULT_BUNDLE_ID,
        Mode,
        SessionError,
        make_run_dir,
        verify_journal_file,
        verify_receipts_file,
    )
    from scenarios.mission_cases import (  # type: ignore[no-redef]
        AUTHORITY_KID,
        EPISODE_LIMITS,
        GEOFENCE_ID,
        MISSION_CASES,
        MISSION_OPERATING_CONTEXT,
        PLATFORM_ID,
        MissionCaseSpec,
        build_gate_config,
        build_plan,
        build_snapshot,
        build_synthetic_episodes,
        format_mission_decision,
        mission_scene_state,
    )

DEFAULT_DEADLINE_S = 15.0


class _RecordingUploader:
    def __init__(self) -> None:
        self.uploaded: list[str] = []

    def upload(self, mission_id: str, payload: Mapping[str, Any]) -> str:
        del payload
        self.uploaded.append(mission_id)
        return f"uploaded {mission_id}"


class MissionRunner:
    """Real MissionGate + TrajectoryCurator runner for Scene 4."""

    scenario_id = "mission_curation"
    title = "Autonomous Mission & Curation"
    subtitle = "PLAT-G1 concave PrismVolume MissionGate + synthetic TrajectoryCurator"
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
        self._ep_gate: RoboticsGate | None = None
        self._start()

    def _start(self) -> None:
        config = resolve_config(trial=self.mode == "trial", environ=self._environ, **self._gate_options)
        if config.mode != self.mode:
            raise ValueError(f"environment resolves to {config.mode} mode, not {self.mode}")
        self.run_dir = make_run_dir(self._run_root, self.scenario_id)
        self.journal_path = self.run_dir / "mission.jsonl"
        self.curation_journal = self.run_dir / "curation.jsonl"
        self.receipts_path = self.run_dir / "receipts.jsonl"
        self.issuer = EvidenceIssuer(AUTHORITY_KID)
        self.uploader = _RecordingUploader()
        self._gate = RoboticsGate(
            {MISSION_TOOL_NAME: make_upload_tool(self.uploader)},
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
            build_gate_config(self.issuer),
            journal_path=self.journal_path,
            operating_context=MISSION_OPERATING_CONTEXT,
        )
        self._keep_sink = RecordingKeepSink()
        self._ep_gate = RoboticsGate(
            {EPISODE_TOOL_NAME: make_keep_tool(self._keep_sink)},
            config=config,
            audit_path=str(self.receipts_path),
            client=self._client,
            policy=episode_policy(self._bundle_id),
            block_store=self._block_store,
        )
        self.results: dict[str, dict[str, Any]] = {}
        self.curation_report: dict[str, Any] | None = None
        self.limit_reached = False

    @property
    def gate(self) -> RoboticsGate:
        assert self._gate is not None
        return self._gate

    def close(self) -> None:
        if self._ep_gate is not None:
            self._ep_gate.close()
        if self._gate is not None:
            self._gate.close()

    def reset(self) -> dict[str, Any]:
        self.close()
        self._start()
        return self.summary_view()

    def trial_quota(self) -> dict[str, Any]:
        return dict(self.gate.trial_quota)

    def _spec(self, case_id: str) -> MissionCaseSpec:
        for item in MISSION_CASES:
            if item.case_id == case_id:
                return item
        raise SessionError("not_found", f"unknown mission case {case_id!r}", status=404)

    def _episodes_view(self) -> dict[str, Any]:
        episodes = build_synthetic_episodes()
        verdicts_by_id = (
            {v["episode_id"]: v for v in self.curation_report["verdicts"]} if self.curation_report else {}
        )
        return {
            "ran": self.curation_report is not None,
            "counts": self.curation_report["counts"] if self.curation_report else {},
            "live_requests": self.curation_report["live_requests"] if self.curation_report else 0,
            "episodes": [
                {
                    "episode_id": ep.episode_id,
                    "text": next(iter(ep.text.values()), ""),
                    "trajectory": [list(pt) for pt in ep.path],
                    "verdict": verdicts_by_id.get(ep.episode_id),
                }
                for ep in episodes
            ],
        }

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
                "application": "outdoor autonomous platform mission gating & synthetic episode curation",
                "config_hash": self.mission_gate.config.config_hash(),
            },
            "run_dir": str(self.run_dir),
            "reached_count": len(self.uploader.uploaded),
            "trial_limit_reached": self.limit_reached,
            "by_outcome": by_outcome,
            "curation": self._episodes_view(),
            "cases": [
                {
                    "case_id": item.case_id,
                    "number": item.number,
                    "layer": item.layer,
                    "title": item.title,
                    "area": item.area,
                    "summary": f"{item.summary} [{item.evidence_label}]",
                    "risk_without_governance": item.risk_without_governance,
                    "subsystem_focus": item.area.lower(),
                    "ungoverned_motion": f"mission_{item.case_id}",
                    "live": item.live,
                    "expected": item.expected.value,
                    "expected_code": None,
                    "result": self.results.get(item.case_id),
                }
                for item in MISSION_CASES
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
            "summary": f"{item.summary} [{item.evidence_label}]",
            "risk_without_governance": item.risk_without_governance,
            "subsystem_focus": item.area.lower(),
            "ungoverned_motion": f"mission_{item.case_id}",
            "live": item.live,
            "request_kind": "MissionPlan",
            "scene_state": mission_scene_state(item, self._episodes_view()),
            "request": {"geofence_id": GEOFENCE_ID, "energy_required_wh": item.energy_required_wh},
            "result": self.results.get(item.case_id),
        }

    def run_case(self, case_id: str) -> dict[str, Any]:
        spec = self._spec(case_id)
        now = time.time()
        self._provider.set(build_snapshot(now))
        plan = build_plan(spec, self.issuer, now=now)
        started = time.perf_counter()
        decision = self.mission_gate.submit(plan)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if decision.outcome is Outcome.HOLD_TRIAL_LIMIT:
            self.limit_reached = True
        res = format_mission_decision(self.scenario_id, spec, decision, elapsed_ms)
        self.results[case_id] = res
        return res

    def run_curation(self) -> dict[str, Any]:
        """Run real TrajectoryCurator over the clean-room synthetic episode dataset."""
        assert self._ep_gate is not None
        evaluator = (
            None if (self.mode == "local" and self._client is None) else GateEpisodeEvaluator(self._ep_gate)
        )
        curator = TrajectoryCurator(evaluator, EPISODE_LIMITS, journal_path=self.curation_journal)
        report = curator.curate(build_synthetic_episodes())
        self.curation_report = {
            "counts": report.counts(),
            "live_requests": report.live_requests,
            "precheck_ms": round(report.precheck_ms, 3),
            "verdicts": [v.to_dict() for v in report.verdicts],
        }
        return self._episodes_view()

    def run_custom(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if payload.get("action") == "curate":
            curation = self.run_curation()
            return {
                "scenario_id": self.scenario_id,
                "case_id": "curation",
                "number": 0,
                "outcome": Outcome.RELEASED.value
                if curation["counts"].get("KEPT", 0) > 0
                else Outcome.LOCAL_BLOCK.value,
                "hold": False,
                "executed": True,
                "stage": "precheck",
                "request_kind": "TrajectoryCurator",
                "tool_call_id": "curation-run",
                "findings": [],
                "reason": f"Screened {len(curation['episodes'])} synthetic episodes: {curation['counts']}",
                "elapsed_ms": self.curation_report["precheck_ms"] if self.curation_report else 0.0,
                "curation": curation,
                "gate": None,
            }
        raise SessionError("bad_request", "use action='curate' on mission_curation", status=400)

    def audit_view(self) -> dict[str, Any]:
        return verify_journal_file(self.journal_path, schema=MISSION_JOURNAL_SCHEMA)

    def receipts_view(self) -> dict[str, Any]:
        return verify_receipts_file(self.receipts_path)

    def export_dossier(self) -> dict[str, Any]:
        raise SessionError(
            "not_supported", "dossier export is supported on the workcell scenario", status=404
        )
