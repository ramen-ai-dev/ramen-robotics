"""Backend service for local Operator Console views (System 2 Trace & Compliance/Shadow Audit)."""

from __future__ import annotations

import io
import json
import sqlite3
import threading
from collections.abc import Mapping
from typing import Any

from ramen_foundry.core.shadow_report import render_shadow_report
from ramen_foundry.harness import HttpOpenAiLlmAdapter

from ramen_robotics.gate import SqliteBlockStore

try:
    from demos.simulator.console_trace import TRACE_SCENARIOS, execute_system2_trace
    from demos.simulator.scenarios.base import SessionError
    from demos.simulator.session import SimulatorSession
    from demos.system2_harness_demo.fakes import (
        ScriptedPlannerAdapter,
        derate_script,
        estop_masked_script,
        reroute_script,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    import importlib.util
    from pathlib import Path

    from console_trace import TRACE_SCENARIOS, execute_system2_trace  # type: ignore[no-redef]
    from scenarios.base import SessionError  # type: ignore[no-redef]
    from session import SimulatorSession  # type: ignore[no-redef]

    _fakes_path = Path(__file__).resolve().parents[1] / "system2_harness_demo" / "fakes.py"
    _spec = importlib.util.spec_from_file_location("_system2_harness_demo_fakes", _fakes_path)
    assert _spec is not None and _spec.loader is not None
    _fakes = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_fakes)
    ScriptedPlannerAdapter = _fakes.ScriptedPlannerAdapter
    derate_script = _fakes.derate_script
    estop_masked_script = _fakes.estop_masked_script
    reroute_script = _fakes.reroute_script


class ConsoleService:
    """Runs live System 2 traces and aggregates Compliance & Shadow Audit telemetry."""

    def __init__(
        self,
        session: SimulatorSession,
        *,
        llm_base_url: str = "http://127.0.0.1:1234/v1",
        llm_model: str = "local-model",
        llm_api_key_env: str | None = None,
    ) -> None:
        self._session = session
        self._llm_base_url = llm_base_url
        self._llm_model = llm_model
        self._llm_api_key_env = llm_api_key_env
        self._lock = threading.Lock()
        self._checkpoint_path = session.run_root / "console_checkpoints.sqlite3"
        self._last_trace: dict[str, Any] | None = None
        self._last_verification: dict[str, Any] | None = None

    def trace_view(self) -> dict[str, Any]:
        return {
            "mode": self._session.mode,
            "llm_base_url": self._llm_base_url if self._session.mode == "keyed" else None,
            "llm_model": self._llm_model if self._session.mode == "keyed" else None,
            "scenarios": list(TRACE_SCENARIOS),
            "last_trace": self._last_trace,
        }

    @staticmethod
    def _opt_bool(payload: Mapping[str, Any], key: str, default: bool) -> bool:
        if key not in payload:
            return default
        value = payload[key]
        if not isinstance(value, bool):
            raise SessionError("bad_request", f"{key} must be a boolean", status=400)
        return value

    def run_trace(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        scenario_id = str(payload.get("scenario_id", "nav_reroute"))
        valid_ids = {item["id"] for item in TRACE_SCENARIOS}
        if scenario_id not in valid_ids:
            raise SessionError("bad_request", f"unknown trace scenario: {scenario_id!r}", status=400)
        estop_active = self._opt_bool(payload, "estop_active", scenario_id == "estop_loto_masking")
        loto_active = self._opt_bool(payload, "loto_active", False)
        use_live_llm = self._opt_bool(payload, "use_live_llm", False)
        use_keyed = self._session.mode == "keyed" and use_live_llm
        with self._lock:
            self._checkpoint_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if use_keyed:
                with HttpOpenAiLlmAdapter(
                    base_url=self._llm_base_url,
                    model=self._llm_model,
                    api_key_env=self._llm_api_key_env,
                ) as llm:
                    result = execute_system2_trace(
                        scenario_id,
                        llm,
                        run_root=self._session.run_root,
                        checkpoint_path=self._checkpoint_path,
                        nav_bundle_id=self._session.nav_bundle_id,
                        keyed=True,
                        estop_active=estop_active,
                        loto_active=loto_active,
                    )
            else:
                script = (
                    reroute_script()
                    if scenario_id == "nav_reroute"
                    else estop_masked_script()
                    if (estop_active or loto_active or scenario_id == "estop_loto_masking")
                    else derate_script()
                )
                result = execute_system2_trace(
                    scenario_id,
                    ScriptedPlannerAdapter(script),
                    run_root=self._session.run_root,
                    checkpoint_path=self._checkpoint_path,
                    nav_bundle_id=self._session.nav_bundle_id,
                    keyed=False,
                    estop_active=estop_active,
                    loto_active=loto_active,
                )
            self._last_trace = result
            return result

    def compliance_view(self) -> dict[str, Any]:
        events: list[dict[str, Any]] = []
        for sid in self._session.scenario_ids:
            audit = self._session.audit_view(sid)
            for entry in audit.get("entries", []):
                events.append(
                    {
                        "id": f"journal:{sid}:{entry.get('seq')}",
                        "source": "journal",
                        "scenario_id": sid,
                        "outcome": str(entry.get("outcome", "UNKNOWN")),
                        "stage": str(entry.get("stage", "L1")),
                        "detail": str(entry.get("request_kind", "dispatch")),
                        "codes": list(entry.get("codes", [])),
                        "digest": str(entry.get("entry_sha256", "")),
                    }
                )
        events.extend(self._read_block_store_events())
        events.extend(self._read_checkpoints())
        return {
            "mode": self._session.mode,
            "block_store": self._session.block_store_summary(),
            "shadow_report": self._shadow_summary(),
            "verification": self._last_verification,
            "events": events[-120:],
        }

    def _read_block_store_events(self) -> list[dict[str, Any]]:
        store = self._session.block_store
        if not isinstance(store, SqliteBlockStore):
            return []
        buf = io.StringIO()
        store.export_candidates(buf)
        rows: list[dict[str, Any]] = []
        for idx, raw in enumerate(buf.getvalue().splitlines(), 1):
            if not raw.strip():
                continue
            item = json.loads(raw)
            fp = str(item.get("fingerprint", ""))
            occ = int(item.get("occurrence_count", 1))
            tool = str(item.get("tool_name", "dispatch"))
            layer = item.get("layer", "?")
            verdict_cls = item.get("verdict_class") or item.get("outcome") or "BLOCK"
            rows.append(
                {
                    "id": f"block:{idx}:{fp[:10]}",
                    "source": "block_store",
                    "scenario_id": str(item.get("bundle_id", "ramen")),
                    "outcome": "BLOCKED",
                    "stage": f"L{layer}",
                    "detail": f"{tool} (x{occ})",
                    "codes": [str(verdict_cls)],
                    "digest": fp,
                }
            )
        return rows

    def _shadow_summary(self) -> dict[str, Any]:
        store = self._session.block_store
        empty = {"totals": {"occurrences": 0, "candidates": 0, "distinct_classes": 0}, "classes": []}
        if not isinstance(store, SqliteBlockStore):
            return empty
        report = render_shadow_report(store, title="ramen robotics simulator")
        data = report.data if isinstance(report.data, dict) else {}
        return {
            "totals": dict(data.get("totals", empty["totals"])),
            "classes": list(data.get("classes", []))[:6],
        }

    def _read_checkpoints(self) -> list[dict[str, Any]]:
        if not self._checkpoint_path.is_file() or self._checkpoint_path.is_symlink():
            return []
        rows: list[dict[str, Any]] = []
        try:
            with sqlite3.connect(self._checkpoint_path) as conn:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "run_checkpoints" in tables:
                    cols = [r[1] for r in conn.execute('PRAGMA table_info("run_checkpoints")')]
                    cursor = conn.execute('SELECT * FROM "run_checkpoints" ORDER BY rowid DESC LIMIT 25')
                elif "checkpoints" in tables:
                    cols = [r[1] for r in conn.execute('PRAGMA table_info("checkpoints")')]
                    cursor = conn.execute('SELECT * FROM "checkpoints" ORDER BY rowid DESC LIMIT 25')
                else:
                    return []
                for idx, rec in enumerate(cursor.fetchall(), 1):
                    mapped = dict(zip(cols, rec, strict=False))
                    run_id = str(mapped.get("run_id") or f"run-{idx}")
                    turn = mapped.get("turn_index", mapped.get("turn", idx))
                    rows.append(
                        {
                            "id": f"ckpt:{run_id}:{turn}:{idx}",
                            "source": "checkpoint",
                            "scenario_id": run_id,
                            "outcome": str(mapped.get("status") or "CHECKPOINT"),
                            "stage": f"TURN_{turn}",
                            "detail": "BrainHarness SQLite checkpoint",
                            "codes": [],
                            "digest": str(mapped.get("state_hash") or mapped.get("action_hash") or ""),
                        }
                    )
        except sqlite3.Error:
            return []
        return rows

    def verify_all_receipts(self) -> dict[str, Any]:
        total = verified = production = trial = 0
        per_scenario: list[dict[str, Any]] = []
        for sid in self._session.scenario_ids:
            snap = self._session.receipts_view(sid)
            items = snap.get("receipts", [])
            total += len(items)
            verified += sum(1 for item in items if item.get("verified"))
            production += int(snap.get("production", 0))
            trial += int(snap.get("trial", 0))
            if items:
                per_scenario.append(
                    {"scenario_id": sid, "count": len(items), "all_verified": bool(snap.get("all_verified"))}
                )
        summary = {
            "total": total,
            "verified": verified,
            "production": production,
            "trial": trial,
            "all_verified": total == verified,
            "scenarios": per_scenario,
        }
        self._last_verification = summary
        return summary

    def export_workcell_dossier(self) -> dict[str, Any]:
        return self._session.export_dossier("workcell")
