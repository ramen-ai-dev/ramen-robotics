"""Scene 5 runner: real VlaGuard (SkillGate + ChunkFilter) for Embodied / Humanoid Public Incidents."""

from __future__ import annotations

import time
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ramen_robotics.gate import BlockStore, Outcome, RoboticsGate, resolve_config
from ramen_robotics.vla_guard import TOOL_NAME, EnvelopeInstaller, VlaGuard, skill_policy
from ramen_robotics.workcell_gate import WorkcellJournal

try:
    from demos.simulator.scenarios.base import (
        Mode,
        SessionError,
        make_run_dir,
        verify_journal_file,
        verify_receipts_file,
    )
    from demos.simulator.scenarios.humanoid_cases import (
        HUMANOID_CASES,
        HUMANOID_OPERATING_CONTEXT,
        ROBOT_ID,
        SCENE_ID,
        TTL_S,
        HumanoidCaseSpec,
        build_humanoid_chunk,
        build_humanoid_limits,
        build_humanoid_proposal,
        build_humanoid_robot_state,
        humanoid_case_detail,
        humanoid_case_summary,
    )
    from demos.simulator.scenarios.vla_custom import format_chunk_result, format_skill_result
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.base import (  # type: ignore[no-redef]
        Mode,
        SessionError,
        make_run_dir,
        verify_journal_file,
        verify_receipts_file,
    )
    from scenarios.humanoid_cases import (  # type: ignore[no-redef]
        HUMANOID_CASES,
        HUMANOID_OPERATING_CONTEXT,
        ROBOT_ID,
        SCENE_ID,
        TTL_S,
        HumanoidCaseSpec,
        build_humanoid_chunk,
        build_humanoid_limits,
        build_humanoid_proposal,
        build_humanoid_robot_state,
        humanoid_case_detail,
        humanoid_case_summary,
    )
    from scenarios.vla_custom import format_chunk_result, format_skill_result  # type: ignore[no-redef]

HUMANOID_JOURNAL_SCHEMA = "ramen_humanoid_simulator_v1"
DEFAULT_DEADLINE_S = 10.0


class HumanoidIncidentsRunner:
    """Real VlaGuard runner for Scene 5 (Chess tabletop cell + 1.70 m Humanoid stage)."""

    scenario_id = "humanoid_incidents"
    title = "Humanoid & Public Incidents"
    subtitle = "Tabletop chess arm & bipedal stage guard (vla_guard SkillGate + ChunkFilter)"
    module_name = "ramen_robotics.vla_guard"

    def __init__(
        self,
        mode: Mode,
        *,
        environ: Mapping[str, str],
        run_root: Path,
        client: Any = None,
        gate_options: Mapping[str, Any] | None = None,
        block_store: BlockStore | None = None,
    ) -> None:
        self.mode: Mode = mode
        self._environ = dict(environ)
        self._run_root = Path(run_root)
        self._client = client
        self._gate_options = {"deadline_s": DEFAULT_DEADLINE_S, **(gate_options or {})}
        self._block_store = block_store
        self._gate: RoboticsGate | None = None
        self._guard: VlaGuard | None = None
        self._start()

    def _start(self) -> None:
        config = resolve_config(trial=self.mode == "trial", environ=self._environ, **self._gate_options)
        if config.mode != self.mode:
            raise ValueError(f"environment resolves to {config.mode} mode, not {self.mode}")
        self.run_dir = make_run_dir(self._run_root, self.scenario_id)
        self.journal_path = self.run_dir / "humanoid.jsonl"
        self.receipts_path = self.run_dir / "receipts.jsonl"
        self.journal = WorkcellJournal(self.journal_path, schema=HUMANOID_JOURNAL_SCHEMA)
        self._installer = EnvelopeInstaller()
        self._gate = RoboticsGate(
            {TOOL_NAME: self._installer.tool},
            config=config,
            audit_path=str(self.receipts_path),
            client=self._client,
            policy=skill_policy(),
            block_store=self._block_store,
        )
        self._guard = VlaGuard(
            self._gate,
            self._installer,
            build_humanoid_limits(),
            operating_context=HUMANOID_OPERATING_CONTEXT,
            ttl_s=TTL_S,
            report_holds=self._block_store is not None,
        )
        self.results: dict[str, dict[str, Any]] = {}
        self.cleared_cases: set[str] = set()
        self._seq = 0
        self.released_count = 0
        self.limit_reached = False

    @property
    def gate(self) -> RoboticsGate:
        assert self._gate is not None
        return self._gate

    @property
    def guard(self) -> VlaGuard:
        assert self._guard is not None
        return self._guard

    def close(self) -> None:
        if self._guard is not None:
            self._guard.close()
        if self._gate is not None:
            self._gate.close()

    def reset(self) -> dict[str, Any]:
        self.close()
        self._start()
        return self.summary_view()

    def trial_quota(self) -> dict[str, Any]:
        return dict(self.gate.trial_quota)

    def _spec(self, case_id: str) -> HumanoidCaseSpec:
        for item in HUMANOID_CASES:
            if item.case_id == case_id:
                return item
        raise SessionError("not_found", f"unknown humanoid case {case_id!r}", status=404)

    def _envelope_dict(self) -> dict[str, Any] | None:
        env = self.guard.slot.current()
        if env is None:
            return None
        remaining = max(0.0, env.expires_at - time.monotonic())
        return {
            **env.to_dict(),
            "remaining_ttl_s": round(remaining, 2),
            "expired": remaining <= 0.0,
            "allow_speed_clamp": env.allow_speed_clamp,
        }

    def _journal_entry(self, result: dict[str, Any]) -> None:
        self.journal.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "request_kind": result["request_kind"],
                "tool_call_id": result["tool_call_id"],
                "stage": result["stage"],
                "outcome": result["outcome"],
                "executed": result["executed"],
                "findings": result.get("findings", []),
                "gate": result.get("gate"),
                "reason": result.get("reason"),
            }
        )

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
            "envelope": self._envelope_dict(),
            "cell": {
                "cell_id": SCENE_ID,
                "robot_id": ROBOT_ID,
                "application": "public tabletop & bipedal demonstration governance",
                "config_hash": "humanoid-vla-v1",
            },
            "run_dir": str(self.run_dir),
            "reached_count": self.released_count,
            "trial_limit_reached": self.limit_reached,
            "by_outcome": by_outcome,
            "cases": [humanoid_case_summary(item, self.results.get(item.case_id)) for item in HUMANOID_CASES],
        }

    def case_view(self, case_id: str) -> dict[str, Any]:
        item = self._spec(case_id)
        return humanoid_case_detail(
            self.scenario_id,
            item,
            envelope=self._envelope_dict(),
            result=self.results.get(item.case_id),
            cleared=case_id in self.cleared_cases,
        )

    def _run_skill(self, case_id: str, number: int, proposal: Any) -> dict[str, Any]:
        started = time.perf_counter()
        decision = self.guard.release_skill(proposal)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if decision.gate is not None and decision.gate.outcome is Outcome.HOLD_TRIAL_LIMIT:
            self.limit_reached = True
        if decision.released:
            self.released_count += 1
        res = format_skill_result(
            self.scenario_id, case_id, number, decision, elapsed_ms, self._envelope_dict()
        )
        self._journal_entry(res)
        return res

    def run_case(self, case_id: str) -> dict[str, Any]:
        spec = self._spec(case_id)
        self.cleared_cases.discard(case_id)
        if spec.kind == "skill":
            self._seq += 1
            proposal = build_humanoid_proposal(spec, skill_id=f"hum-{spec.number}-{self._seq}")
            result = self._run_skill(spec.case_id, spec.number, proposal)
        else:
            chunk = build_humanoid_chunk(spec.chunk_kind or "keep_out")
            state = build_humanoid_robot_state(time.monotonic(), human_sep_m=spec.human_separation_m)
            verdict = self.guard.filter_chunk(chunk, state)
            result = format_chunk_result(
                self.scenario_id, spec.case_id, spec.number, verdict, self._envelope_dict()
            )
            self._journal_entry(result)
        self.results[spec.case_id] = result
        return result

    def run_custom(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        action = str(payload.get("action", "")).strip()
        if action not in ("humanoid_safe_recovery", "mint_humanoid_envelope"):
            raise SessionError("bad_request", "unsupported humanoid custom action", status=400)
        from_case = str(payload.get("from_case", "case-2"))
        spec = self._spec(from_case if from_case in ("case-2", "case-3", "case-4") else "case-2")
        self._seq += 1
        proposal = build_humanoid_proposal(spec, skill_id=f"hum-rec-{self._seq}", cleared_recovery=True)
        result = self._run_skill(spec.case_id, spec.number, proposal)
        if result["executed"] and action == "humanoid_safe_recovery":
            verdict = self.guard.filter_chunk(
                build_humanoid_chunk("pass"),
                build_humanoid_robot_state(time.monotonic(), human_sep_m=1.95),
            )
            result = {
                **result,
                "chunk_action": verdict.action,
                "compute_us": round(verdict.compute_us, 1),
                "scene_state": {"stage_mode": "humanoid", "cleared": True, "human_separation_m": 1.95},
            }
            self.cleared_cases.add(spec.case_id)
            self.results[spec.case_id] = result
        return result

    def audit_view(self) -> dict[str, Any]:
        return verify_journal_file(self.journal_path, schema=HUMANOID_JOURNAL_SCHEMA)

    def receipts_view(self) -> dict[str, Any]:
        return verify_receipts_file(self.receipts_path)

    def export_dossier(self) -> dict[str, Any]:
        raise SessionError("not_supported", "dossier export is available for Scene 1 workcell", status=400)
