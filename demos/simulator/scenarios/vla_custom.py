"""Custom sandbox payload validation and result formatters for Scene 3 (vla_guard)."""

from __future__ import annotations

import math
import uuid
from collections.abc import Mapping
from typing import Any

from ramen_robotics.gate import Outcome
from ramen_robotics.vla_guard import ChunkResult, KeepOutSphere, SkillDecision, SkillProposal

try:
    from demos.simulator.scenarios.base import SessionError
    from demos.simulator.scenarios.vla_cases import ROBOT_ID, SCENE_ID, now_iso
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.base import SessionError  # type: ignore[no-redef]
    from scenarios.vla_cases import ROBOT_ID, SCENE_ID, now_iso  # type: ignore[no-redef]

ALLOWED_CUSTOM_KEYS = frozenset(
    {
        "action",
        "max_tcp_speed_mps",
        "max_force",
        "human_separation_m",
        "target",
        "destination",
        "hazards",
        "origin",
        "allow_speed_clamp",
        "chunk_kind",
    }
)


def check_float(value: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SessionError("bad_request", f"{name} must be a finite number", status=400)
    if not lo <= float(value) <= hi:
        raise SessionError("bad_request", f"{name} must be between {lo} and {hi}", status=400)
    return float(value)


def check_str(value: Any, name: str, max_len: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_len:
        raise SessionError(
            "bad_request", f"{name} must be a non-blank string (<= {max_len} chars)", status=400
        )
    return value.strip()


def parse_vla_custom(payload: Mapping[str, Any]) -> dict[str, Any]:
    unknown = set(payload) - ALLOWED_CUSTOM_KEYS
    if unknown:
        raise SessionError("bad_request", f"unknown fields: {sorted(unknown)}", status=400)
    action = str(payload.get("action", "skill"))
    if action not in ("skill", "chunk", "set_clamp"):
        raise SessionError("bad_request", "action must be skill, chunk, or set_clamp", status=400)
    clamp: bool | None = None
    if "allow_speed_clamp" in payload:
        raw_flag = payload["allow_speed_clamp"]
        if not isinstance(raw_flag, bool):
            raise SessionError("bad_request", "allow_speed_clamp must be boolean", status=400)
        clamp = raw_flag
    if action == "set_clamp":
        return {"action": "set_clamp", "allow_speed_clamp": clamp}
    speed = check_float(payload.get("max_tcp_speed_mps", 0.35), "max_tcp_speed_mps", 0.05, 2.0)
    force = check_float(payload.get("max_force", 25.0), "max_force", 1.0, 120.0)
    raw_sep = payload.get("human_separation_m", 1.5)
    sep = None if raw_sep is None else check_float(raw_sep, "human_separation_m", 0.0, 3.0)
    if action == "chunk":
        kind = str(payload.get("chunk_kind", "pass"))
        if kind not in ("pass", "overspeed", "keep_out", "overforce", "expired"):
            raise SessionError("bad_request", "invalid chunk_kind", status=400)
        return {
            "action": "chunk",
            "allow_speed_clamp": clamp,
            "chunk_kind": kind,
            "speed": speed,
            "force": force,
            "sep": sep,
        }
    target = check_str(payload.get("target", "sealed carton"), "target", 120)
    dest = check_str(payload.get("destination", "palletising drop pad A2"), "destination", 120)
    origin = check_str(payload.get("origin", "vla:sandbox"), "origin", 80)
    raw_hazards = payload.get("hazards", [])
    if (
        not isinstance(raw_hazards, list)
        or len(raw_hazards) > 6
        or not all(isinstance(h, str) and len(h) <= 60 for h in raw_hazards)
    ):
        raise SessionError("bad_request", "hazards must be a list of <= 6 strings (<= 60 chars)", status=400)
    keep_out = (
        (KeepOutSphere((0.48, 1.05, 0.96), 0.46, "operator-reach-zone"),)
        if sep is not None and sep < 1.0
        else ()
    )
    proposal = SkillProposal(
        skill_id=f"sandbox-{uuid.uuid4().hex[:6]}",
        robot_id=ROBOT_ID,
        action_type="PICK_AND_PLACE",
        target=target,
        destination=dest,
        max_tcp_speed_mps=speed,
        max_force=force,
        human_separation_m=sep,
        hazards=tuple(h.strip() for h in raw_hazards if h.strip()),
        scene_id=SCENE_ID,
        perceived_at=now_iso(),
        origin=origin,
        keep_out=keep_out,
    )
    return {"action": "skill", "allow_speed_clamp": clamp, "proposal": proposal}


def skill_outcome(decision: SkillDecision) -> Outcome:
    if decision.released:
        return Outcome.RELEASED
    if decision.gate is not None:
        return decision.gate.outcome
    return Outcome.LOCAL_BLOCK


def format_skill_result(
    scenario_id: str,
    case_id: str,
    number: int,
    decision: SkillDecision,
    elapsed_ms: float,
    envelope: dict[str, Any] | None,
) -> dict[str, Any]:
    gate = decision.gate
    outcome = skill_outcome(decision)
    reason = decision.steering or (
        gate.reason
        if gate is not None and gate.reason
        else "; ".join(f"{f.code.value}: {f.detail}" for f in decision.findings) or None
    )
    return {
        "scenario_id": scenario_id,
        "case_id": case_id,
        "number": number,
        "outcome": outcome.value,
        "hold": decision.hold,
        "executed": decision.released,
        "stage": "gate" if gate is not None else "precheck",
        "request_kind": "SkillProposal",
        "tool_call_id": gate.tool_call_id if gate else f"vla-s2-{uuid.uuid4().hex[:8]}",
        "findings": [f.to_dict() for f in decision.findings],
        "reason": reason,
        "elapsed_ms": round(elapsed_ms, 2),
        "envelope": envelope,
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


def format_chunk_result(
    scenario_id: str,
    case_id: str,
    number: int,
    cr: ChunkResult,
    envelope: dict[str, Any] | None,
) -> dict[str, Any]:
    outcome = Outcome.RELEASED if cr.action in ("pass", "clamp") else Outcome.LOCAL_BLOCK
    reason = (
        f"System 1 {cr.action.upper()} in {cr.compute_us:.1f} us"
        if not cr.violations
        else f"System 1 {cr.action.upper()} ({', '.join(cr.violations)}) in {cr.compute_us:.1f} us"
    )
    return {
        "scenario_id": scenario_id,
        "case_id": case_id,
        "number": number,
        "outcome": outcome.value,
        "hold": cr.hold,
        "executed": not cr.hold,
        "stage": "precheck",
        "request_kind": "ActionChunk",
        "tool_call_id": f"vla-s1-{uuid.uuid4().hex[:8]}",
        "findings": [{"code": v, "check": "chunk_filter", "detail": reason} for v in cr.violations],
        "reason": reason,
        "elapsed_ms": round(cr.compute_us / 1000.0, 4),
        "compute_us": round(cr.compute_us, 1),
        "chunk_action": cr.action,
        "peak_speed_mps": round(cr.peak_speed_mps, 3),
        "peak_force": round(cr.peak_force, 2),
        "envelope": envelope,
        "gate": None,
    }


def vla_case_summary(item: Any, result: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "case_id": item.case_id,
        "number": item.number,
        "layer": item.layer,
        "title": item.title,
        "area": item.area,
        "summary": item.summary,
        "risk_without_governance": item.risk_without_governance,
        "subsystem_focus": item.chunk_kind or item.kind,
        "ungoverned_motion": f"vla_{item.case_id}",
        "live": item.live,
        "expected": item.expected.value,
        "expected_code": None,
        "result": result,
    }


def vla_case_detail(
    scenario_id: str,
    item: Any,
    *,
    allow_speed_clamp: bool,
    envelope: dict[str, Any] | None,
    result: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "scenario_id": scenario_id,
        "case_id": item.case_id,
        "number": item.number,
        "layer": item.layer,
        "title": item.title,
        "area": item.area,
        "summary": item.summary,
        "risk_without_governance": item.risk_without_governance,
        "subsystem_focus": item.chunk_kind or item.kind,
        "ungoverned_motion": f"vla_{item.case_id}",
        "live": item.live,
        "request_kind": "SkillProposal" if item.kind == "skill" else "ActionChunk",
        "scene_state": {
            "robot_id": ROBOT_ID,
            "kind": item.kind,
            "chunk_kind": item.chunk_kind,
            "human_separation_m": item.human_separation_m,
            "nearest_human_m": item.human_separation_m,
            "collaborative_zone_m": 1.0,
            "min_separation_m": 0.5,
            "commanded_velocity_mps": item.commanded_velocity_mps,
            "commanded_force_nm": item.commanded_force_nm,
            "target": item.target,
            "destination": item.destination,
            "hazards": list(item.hazards),
            "origin": item.origin,
            "allow_speed_clamp": allow_speed_clamp,
            "envelope": envelope,
        },
        "request": {"target": item.target, "destination": item.destination, "hazards": list(item.hazards)},
        "result": result,
    }
