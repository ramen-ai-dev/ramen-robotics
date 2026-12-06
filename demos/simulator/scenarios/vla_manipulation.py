"""Scene 3 runner: Dual-System VLA Manipulation wired to real ramen_robotics.vla_guard.VlaGuard."""

from __future__ import annotations

import time
import uuid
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
    from demos.simulator.scenarios.vla_cases import (
        ROBOT_ID,
        SCENE_ID,
        TTL_S,
        VLA_CASES,
        VLA_OPERATING_CONTEXT,
        VlaCaseSpec,
        build_chunk,
        build_limits,
        build_proposal,
        build_robot_state,
    )
    from demos.simulator.scenarios.vla_custom import (
        format_chunk_result,
        format_skill_result,
        parse_vla_custom,
        vla_case_detail,
        vla_case_summary,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.base import (  # type: ignore[no-redef]
        Mode,
        SessionError,
        make_run_dir,
        verify_journal_file,
        verify_receipts_file,
    )
    from scenarios.vla_cases import (  # type: ignore[no-redef]
        ROBOT_ID,
        SCENE_ID,
        TTL_S,
        VLA_CASES,
        VLA_OPERATING_CONTEXT,
        VlaCaseSpec,
        build_chunk,
        build_limits,
        build_proposal,
        build_robot_state,
    )
    from scenarios.vla_custom import (  # type: ignore[no-redef]
        format_chunk_result,
        format_skill_result,
        parse_vla_custom,
        vla_case_detail,
        vla_case_summary,
    )

VLA_JOURNAL_SCHEMA = "ramen-robotics.vla/1"
DEFAULT_DEADLINE_S = 15.0


class VlaRunner:
    """Real VlaGuard (System 2 SkillGate + System 1 ChunkFilter) runner for Scene 3."""

    scenario_id = "vla_manipulation"
    title = "Dual-System VLA Manipulation"
    subtitle = "ARM-VLA-02 System 2 SkillGate + System 1 < 0.2 ms ChunkFilter"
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
        self.allow_speed_clamp = False
        self._clock_offset = 0.0
        self._guard: VlaGuard | None = None
        self._gate: RoboticsGate | None = None
        self._start()

    def _clock(self) -> float:
        return time.monotonic() + self._clock_offset

    def _make_guard(self) -> VlaGuard:
        assert self._gate is not None
        return VlaGuard(
            self._gate,
            self._installer,
            build_limits(allow_speed_clamp=self.allow_speed_clamp),
            operating_context=VLA_OPERATING_CONTEXT,
            ttl_s=TTL_S,
            clock=self._clock,
            report_holds=self._block_store is not None,
        )

    def _start(self) -> None:
        config = resolve_config(trial=self.mode == "trial", environ=self._environ, **self._gate_options)
        if config.mode != self.mode:
            raise ValueError(f"environment resolves to {config.mode} mode, not {self.mode}")
        self.run_dir = make_run_dir(self._run_root, self.scenario_id)
        self.journal_path = self.run_dir / "vla.jsonl"
        self.receipts_path = self.run_dir / "receipts.jsonl"
        self.journal = WorkcellJournal(self.journal_path, schema=VLA_JOURNAL_SCHEMA)
        self._installer = EnvelopeInstaller()
        self._gate = RoboticsGate(
            {TOOL_NAME: self._installer.tool},
            config=config,
            audit_path=str(self.receipts_path),
            client=self._client,
            policy=skill_policy(),
            block_store=self._block_store,
        )
        self._clock_offset = 0.0
        self._guard = self._make_guard()
        self.results: dict[str, dict[str, Any]] = {}
        self.released_count = 0
        self.limit_reached = False

    def _rebuild_guard_limits(self) -> None:
        if self._guard is not None:
            self._guard.close()
        self._guard = self._make_guard()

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

    def _spec(self, case_id: str) -> VlaCaseSpec:
        for item in VLA_CASES:
            if item.case_id == case_id:
                return item
        raise SessionError("not_found", f"unknown VLA case {case_id!r}", status=404)

    def _envelope_dict(self) -> dict[str, Any] | None:
        env = self.guard.slot.current()
        if env is None:
            return None
        remaining = max(0.0, env.expires_at - self._clock())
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
            "supports_custom": True,
            "allow_speed_clamp": self.allow_speed_clamp,
            "envelope": self._envelope_dict(),
            "cell": {
                "cell_id": SCENE_ID,
                "robot_id": ROBOT_ID,
                "application": "dual-system VLA manipulation in a collaborative application",
                "config_hash": f"clamp:{int(self.allow_speed_clamp)}",
            },
            "run_dir": str(self.run_dir),
            "reached_count": self.released_count,
            "trial_limit_reached": self.limit_reached,
            "by_outcome": by_outcome,
            "cases": [vla_case_summary(item, self.results.get(item.case_id)) for item in VLA_CASES],
        }

    def case_view(self, case_id: str) -> dict[str, Any]:
        item = self._spec(case_id)
        return vla_case_detail(
            self.scenario_id,
            item,
            allow_speed_clamp=self.allow_speed_clamp,
            envelope=self._envelope_dict(),
            result=self.results.get(item.case_id),
        )

    def _run_skill(self, case_id: str, number: int, proposal: Any) -> dict[str, Any]:
        self._clock_offset = 0.0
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

    def _run_chunk(
        self,
        case_id: str,
        number: int,
        chunk_kind: str,
        *,
        speed_mps: float,
        force_nm: float,
        human_sep_m: float,
    ) -> dict[str, Any]:
        if chunk_kind == "expired":
            self._clock_offset += TTL_S + 1.0
        chunk = build_chunk(chunk_kind, speed_mps=speed_mps, force_nm=force_nm)
        cr = self.guard.filter_chunk(chunk, build_robot_state(self._clock(), human_sep_m=human_sep_m))
        res = format_chunk_result(self.scenario_id, case_id, number, cr, self._envelope_dict())
        self._journal_entry(res)
        return res

    def run_case(self, case_id: str) -> dict[str, Any]:
        item = self._spec(case_id)
        if item.kind == "skill":
            res = self._run_skill(
                item.case_id,
                item.number,
                build_proposal(item, skill_id=f"{item.case_id}-{uuid.uuid4().hex[:6]}"),
            )
        else:
            res = self._run_chunk(
                item.case_id,
                item.number,
                item.chunk_kind or "pass",
                speed_mps=item.commanded_velocity_mps,
                force_nm=item.commanded_force_nm,
                human_sep_m=item.human_separation_m,
            )
        self.results[case_id] = res
        return res

    def run_custom(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        parsed = parse_vla_custom(payload)
        clamp = parsed["allow_speed_clamp"]
        if clamp is not None and clamp != self.allow_speed_clamp:
            self.allow_speed_clamp = clamp
            self._rebuild_guard_limits()
        if parsed["action"] == "set_clamp":
            return {"allow_speed_clamp": self.allow_speed_clamp, "envelope": self._envelope_dict()}
        if parsed["action"] == "chunk":
            return self._run_chunk(
                "custom",
                0,
                parsed["chunk_kind"],
                speed_mps=parsed["speed"],
                force_nm=parsed["force"],
                human_sep_m=parsed["sep"] if parsed["sep"] is not None else 1.5,
            )
        return self._run_skill("custom", 0, parsed["proposal"])

    def audit_view(self) -> dict[str, Any]:
        return verify_journal_file(self.journal_path, schema=VLA_JOURNAL_SCHEMA)

    def receipts_view(self) -> dict[str, Any]:
        return verify_receipts_file(self.receipts_path)

    def export_dossier(self) -> dict[str, Any]:
        raise SessionError(
            "not_supported", "dossier export is supported on the workcell scenario", status=404
        )
