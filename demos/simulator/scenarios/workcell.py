"""Scene 1 runner: Industrial Workcell (CELL-PACK-03) wired to real WorkcellGate + RoboticsGate."""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ramen_robotics.gate import BlockStore, Outcome, RoboticsGate, resolve_config
from ramen_robotics.workcell_gate import (
    JOURNAL_SCHEMA,
    BatchStart,
    DossierError,
    StaticStateProvider,
    WorkcellDecision,
    WorkcellGate,
    export_dossier,
    verify_dossier,
)
from ramen_robotics.workcell_gate.profile import json_safe
from ramen_robotics.workcell_gate.requests import request_summary

try:
    from demos.simulator.scenarios.base import (
        Mode,
        SessionError,
        make_run_dir,
        token_claims_for_display,
        verify_journal_file,
        verify_receipts_file,
    )
    from demos.simulator.scenarios.workcell_cases import WorkcellCase, build_cases
    from demos.simulator.scenarios.workcell_profile import (
        ROBOT_ID,
        WorkcellIssuers,
        build_prechecks,
        build_profile,
        make_host_tools,
        scene_state_dict,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.base import (  # type: ignore[no-redef]
        Mode,
        SessionError,
        make_run_dir,
        token_claims_for_display,
        verify_journal_file,
        verify_receipts_file,
    )
    from scenarios.workcell_cases import WorkcellCase, build_cases  # type: ignore[no-redef]
    from scenarios.workcell_profile import (  # type: ignore[no-redef]
        ROBOT_ID,
        WorkcellIssuers,
        build_prechecks,
        build_profile,
        make_host_tools,
        scene_state_dict,
    )

DEFAULT_DEADLINE_S = 15.0


class WorkcellRunner:
    """Real WorkcellGate + RoboticsGate runner for Scene 1 (CELL-PACK-03)."""

    scenario_id = "workcell"
    title = "Industrial Workcell"
    subtitle = "CELL-PACK-03 collaborative application (ISO 10218-2:2025)"
    module_name = "ramen_robotics.workcell_gate"

    def __init__(
        self,
        mode: Mode,
        *,
        environ: Mapping[str, str],
        run_root: Path,
        client: Any = None,
        gate_options: Mapping[str, Any] | None = None,
        block_store: BlockStore | None = None,
        allow_trial_dossier: bool = False,
    ) -> None:
        self.mode: Mode = mode
        self._environ = dict(environ)
        self._run_root = Path(run_root)
        self._client = client
        self._gate_options = {"deadline_s": DEFAULT_DEADLINE_S, **(gate_options or {})}
        self._block_store = block_store
        self.allow_trial_dossier = allow_trial_dossier
        self._gate: RoboticsGate | None = None
        self._start()

    def _start(self) -> None:
        config = resolve_config(trial=self.mode == "trial", environ=self._environ, **self._gate_options)
        if config.mode != self.mode:
            raise ValueError(f"environment resolves to {config.mode} mode, not {self.mode}")
        self.run_dir = make_run_dir(self._run_root, self.scenario_id)
        self.journal_path = self.run_dir / "workcell.jsonl"
        self.receipts_path = self.run_dir / "receipts.jsonl"
        self.issuers = WorkcellIssuers.generate()
        self.profile = build_profile(self.issuers)
        (self.run_dir / "profile.json").write_text(
            json.dumps(self.profile.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        self.reached: list[str] = []
        self._gate = RoboticsGate(
            make_host_tools(self.reached),
            config=config,
            audit_path=str(self.receipts_path),
            client=self._client,
            block_store=self._block_store,
        )
        first = build_cases(self.issuers)[0]
        self._provider = StaticStateProvider(first.snapshot)
        self.workcell = WorkcellGate(
            self.profile,
            self._gate,
            self._provider,
            journal_path=self.journal_path,
            receipts_path=self.receipts_path,
            extra_prechecks=build_prechecks(),
        )
        self.results: dict[str, dict[str, Any]] = {}
        self.limit_reached = False
        self.dossier: dict[str, Any] | None = None
        self._exports = 0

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

    def _case(self, case_id: str) -> WorkcellCase:
        for item in build_cases(self.issuers):
            if item.case_id == case_id:
                return item
        raise SessionError("not_found", f"unknown case {case_id!r}", status=404)

    def summary_view(self) -> dict[str, Any]:
        cases = [
            {
                "case_id": item.case_id,
                "number": item.number,
                "layer": item.layer,
                "title": item.title,
                "area": item.area,
                "summary": item.summary,
                "risk_without_governance": item.risk_without_governance,
                "subsystem_focus": item.subsystem_focus,
                "ungoverned_motion": item.ungoverned_motion,
                "live": item.live,
                "expected": item.expected.value,
                "expected_code": item.expected_code,
                "result": self.results.get(item.case_id),
            }
            for item in build_cases(self.issuers)
        ]
        by_outcome: dict[str, int] = {}
        for result in self.results.values():
            by_outcome[result["outcome"]] = by_outcome.get(result["outcome"], 0) + 1
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "subtitle": self.subtitle,
            "module": self.module_name,
            "implemented": True,
            "cell": {
                "cell_id": self.profile.cell_id,
                "robot_id": ROBOT_ID,
                "application": self.profile.application,
                "config_hash": self.profile.config_hash(),
            },
            "run_dir": str(self.run_dir),
            "reached_count": len(self.reached),
            "trial_limit_reached": self.limit_reached,
            "by_outcome": by_outcome,
            "cases": cases,
        }

    def case_view(self, case_id: str) -> dict[str, Any]:
        item = self._case(case_id)
        req = item.request
        work_order = None
        if isinstance(req, BatchStart):
            claims = token_claims_for_display(req.work_order_token)
            work_order = {
                "work_order_id": req.work_order_id,
                "requested_quantity": req.quantity,
                "signed_quantity": claims.get("quantity"),
            }
        return {
            "scenario_id": self.scenario_id,
            "case_id": item.case_id,
            "number": item.number,
            "layer": item.layer,
            "title": item.title,
            "area": item.area,
            "summary": item.summary,
            "risk_without_governance": item.risk_without_governance,
            "subsystem_focus": item.subsystem_focus,
            "ungoverned_motion": item.ungoverned_motion,
            "live": item.live,
            "request_kind": type(req).__name__,
            "scene_state": scene_state_dict(req, item.snapshot, self.profile, work_order),
            "request": json_safe(request_summary(req)),
            "result": self.results.get(item.case_id),
        }

    def run_case(self, case_id: str) -> dict[str, Any]:
        """Dispatch one real WorkcellGate.submit() call. Never substitutes or fabricates verdicts."""
        item = self._case(case_id)
        self._provider.set(item.snapshot)
        started = time.perf_counter()
        decision = self.workcell.submit(item.request)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if decision.outcome is Outcome.HOLD_TRIAL_LIMIT:
            self.limit_reached = True
        result = self._format_result(item, decision, elapsed_ms)
        self.results[case_id] = result
        return result

    def run_custom(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        del payload
        raise SessionError(
            "not_supported", "custom sandbox is available on amr_zone and vla_manipulation", status=404
        )

    def _format_result(
        self, item: WorkcellCase, decision: WorkcellDecision, elapsed_ms: float
    ) -> dict[str, Any]:
        gate = decision.gate
        return {
            "scenario_id": self.scenario_id,
            "case_id": item.case_id,
            "number": item.number,
            "outcome": decision.outcome.value,
            "hold": decision.hold,
            "executed": bool(gate.executed) if gate is not None else False,
            "stage": decision.stage,
            "request_kind": decision.request_kind,
            "tool_call_id": decision.tool_call_id,
            "findings": [finding.to_dict() for finding in decision.findings],
            "reason": decision.reason,
            "elapsed_ms": round(elapsed_ms, 2),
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

    def audit_view(self) -> dict[str, Any]:
        return verify_journal_file(self.journal_path, schema=JOURNAL_SCHEMA)

    def receipts_view(self) -> dict[str, Any]:
        return verify_receipts_file(self.receipts_path)

    def export_dossier(self) -> dict[str, Any]:
        if not self.results:
            raise SessionError("no_decisions", "run at least one case before exporting a dossier")
        self._exports += 1
        out = self.run_dir / f"dossier-{self._exports:02d}"
        try:
            manifest = export_dossier(
                self.journal_path,
                self.receipts_path,
                out,
                profile=self.profile,
                allow_trial=self.allow_trial_dossier,
            )
        except DossierError as error:
            raise SessionError("dossier_refused", "; ".join(error.problems)) from None
        problems = verify_dossier(out)
        self.dossier = {
            "exported": True,
            "path": str(manifest.path),
            "evidence_class": manifest.evidence_class,
            "decisions": manifest.decisions,
            "receipts": {
                "production": manifest.receipts_production,
                "trial": manifest.receipts_trial,
            },
            "chain_head": manifest.chain_head,
            "intact": not problems,
            "problems": problems,
        }
        return dict(self.dossier)
