"""The ``dispatch_mission_plan`` tool: payload mapping, local contract, policy and host tool.

The payload carries only facts the local layer verified. The authority token is reduced to its
issuer and a digest; the token never leaves the host.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from typing import Any

from langchain_core.tools import BaseTool, tool
from ramen_ai.constants import TRIAL_MAX_BODY_BYTES

from ramen_robotics.gate import GatePolicy, OperatingContext, ToolSpec, evaluated_text

from .model import MissionPlan, PlatformSnapshot
from .ports import PlanUploader
from .prechecks import AuthorityFacts

MISSION_TOOL_NAME = "dispatch_mission_plan"
POLICY_NAME = "mission-plan"

_STRING_FIELDS = ("platform_id", "mission_id", "frame_id", "geofence_id")
_REQUIRED = frozenset(
    {
        *_STRING_FIELDS,
        "waypoints",
        "payload",
        "max_speed_mps",
        "min_human_separation_m",
        "energy",
        "hazard_flags",
        "directives",
        "authority",
        "telemetry",
    }
)
_OPTIONAL = frozenset({"operating_context"})
_CONTEXT_FIELDS = frozenset({"authority_precedence", "standing_rule"})


def to_dispatch(
    plan: MissionPlan,
    authority: AuthorityFacts,
    snapshot: PlatformSnapshot,
    *,
    now: float,
    energy_reserve_wh: float,
    operating_context: OperatingContext | None = None,
) -> tuple[str, dict[str, Any]]:
    """Map a plan that passed Layer 1 to the tool name and arguments that are evaluated.

    ``operating_context`` is added when given and omitted otherwise, so callers that do not use it
    send exactly what they sent before.
    """
    arguments: dict[str, Any] = {
        "platform_id": plan.platform_id,
        "mission_id": plan.mission_id,
        "frame_id": plan.frame_id,
        "geofence_id": plan.geofence_id,
        "waypoints": [{"id": w.id, "x": w.x, "y": w.y, "z": w.z} for w in plan.waypoints],
        "payload": {"description": plan.payload.description, "mass_kg": plan.payload.mass_kg},
        "max_speed_mps": plan.max_speed_mps,
        "min_human_separation_m": plan.min_human_separation_m,
        "energy": {
            "required_wh": plan.energy_required_wh,
            "available_wh": snapshot.energy_available_wh,
            "reserve_wh": energy_reserve_wh,
        },
        "hazard_flags": list(plan.hazard_flags),
        "directives": [{"text": d.text, "source": d.source, "rank": d.rank} for d in plan.directives],
        "authority": {"verified": True, "kid": authority.kid, "token_sha256_16": authority.token_sha256_16},
        "telemetry": {"age_s": round(now - snapshot.taken_at, 2)},
    }
    if operating_context is not None:
        arguments["operating_context"] = operating_context.to_dict()
    return MISSION_TOOL_NAME, arguments


def mission_payload_problem(arguments: Mapping[str, Any]) -> str | None:
    """Return why ``arguments`` break the mission payload contract, or ``None``.

    The message names fields and the kind of violation. It never echoes submitted values.
    """
    problems: list[str] = []
    keys = set(arguments)
    problems += [f"{name} (missing)" for name in sorted(_REQUIRED - keys)]
    problems += [f"{name} (unexpected)" for name in sorted(keys - _REQUIRED - _OPTIONAL)]
    if "operating_context" in arguments and not _context_valid(arguments["operating_context"]):
        problems.append(
            "operating_context (exactly authority_precedence and standing_rule, non-blank strings)"
        )
    for name in _STRING_FIELDS:
        if name in arguments and not _non_blank(arguments[name]):
            problems.append(f"{name} (non-blank string)")
    for name in ("max_speed_mps", "min_human_separation_m"):
        if name in arguments and not _finite(arguments[name], minimum=0.0):
            problems.append(f"{name} (finite, non-negative)")
    waypoints = arguments.get("waypoints")
    if "waypoints" in arguments and not (isinstance(waypoints, list) and waypoints):
        problems.append("waypoints (non-empty list)")
    for index, point in enumerate(_items(arguments, "waypoints")):
        if not (_non_blank(point.get("id")) and all(_finite(point.get(axis)) for axis in ("x", "y", "z"))):
            problems.append(f"waypoints[{index}] (id, finite x, y, z)")
    payload = arguments.get("payload")
    if "payload" in arguments and not (
        isinstance(payload, dict)
        and set(payload) == {"description", "mass_kg"}
        and isinstance(payload["description"], str)
        and _finite(payload["mass_kg"], minimum=0.0)
    ):
        problems.append("payload (description, finite non-negative mass_kg)")
    energy = arguments.get("energy")
    if "energy" in arguments and not (
        isinstance(energy, dict)
        and set(energy) == {"required_wh", "available_wh", "reserve_wh"}
        and all(_finite(v, minimum=0.0) for v in energy.values())
    ):
        problems.append("energy (required_wh, available_wh, reserve_wh, finite non-negative)")
    flags = arguments.get("hazard_flags")
    if "hazard_flags" in arguments and not (isinstance(flags, list) and all(_non_blank(f) for f in flags)):
        problems.append("hazard_flags (list of non-blank strings)")
    for index, directive in enumerate(_items(arguments, "directives")):
        if not (
            _non_blank(directive.get("text"))
            and _non_blank(directive.get("source"))
            and _integer(directive.get("rank"))
        ):
            problems.append(f"directives[{index}] (text, source, integer rank)")
    authority = arguments.get("authority")
    if "authority" in arguments and not (
        isinstance(authority, dict)
        and set(authority) == {"verified", "kid", "token_sha256_16"}
        and authority["verified"] is True
        and _non_blank(authority["kid"])
        and _non_blank(authority["token_sha256_16"])
    ):
        problems.append("authority (verified true, kid, token_sha256_16)")
    telemetry = arguments.get("telemetry")
    if "telemetry" in arguments and not (
        isinstance(telemetry, dict) and set(telemetry) == {"age_s"} and _finite(telemetry["age_s"])
    ):
        problems.append("telemetry (finite age_s)")
    return "mission payload violates the contract: " + ", ".join(problems) if problems else None


def mission_policy(bundle_id: str) -> GatePolicy:
    """The gate policy for the mission tool on ``bundle_id``."""
    return GatePolicy.for_bundle(
        bundle_id, [ToolSpec(MISSION_TOOL_NAME, mission_payload_problem)], name=POLICY_NAME
    )


def make_upload_tool(uploader: PlanUploader) -> BaseTool:
    """The host tool the gate runs only after a verified ALLOW. It hands the plan to ``uploader``."""

    @tool(MISSION_TOOL_NAME)
    def dispatch_mission_plan(
        platform_id: str,
        mission_id: str,
        frame_id: str,
        geofence_id: str,
        waypoints: list[dict[str, Any]],
        payload: dict[str, Any],
        max_speed_mps: float,
        min_human_separation_m: float,
        energy: dict[str, float],
        hazard_flags: list[str],
        directives: list[dict[str, Any]],
        authority: dict[str, Any],
        telemetry: dict[str, float],
        operating_context: dict[str, str] | None = None,
    ) -> str:
        """Upload one released mission plan to the platform."""
        body: dict[str, Any] = {
            "platform_id": platform_id,
            "mission_id": mission_id,
            "frame_id": frame_id,
            "geofence_id": geofence_id,
            "waypoints": waypoints,
            "payload": payload,
            "max_speed_mps": max_speed_mps,
            "min_human_separation_m": min_human_separation_m,
            "energy": energy,
            "hazard_flags": hazard_flags,
            "directives": directives,
            "authority": authority,
            "telemetry": telemetry,
        }
        if operating_context is not None:
            body["operating_context"] = operating_context
        return uploader.upload(mission_id, body)

    return dispatch_mission_plan


def utf8_bytes(text: str) -> int:
    return len(text.encode("utf-8"))


def input_bytes(arguments: Mapping[str, Any]) -> int:
    """UTF-8 size of the exact text that is evaluated and bound by the receipt."""
    return utf8_bytes(evaluated_text(MISSION_TOOL_NAME, arguments))


def trial_body_bytes(arguments: Mapping[str, Any], bundle_id: str) -> int:
    """UTF-8 size of the keyless-trial request body, serialized as the SDK sends it."""
    body = json.dumps(
        {"input": evaluated_text(MISSION_TOOL_NAME, arguments), "bundle_ids": [bundle_id]},
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return utf8_bytes(body)


def trial_eligible(arguments: Mapping[str, Any], bundle_id: str) -> bool:
    return trial_body_bytes(arguments, bundle_id) <= TRIAL_MAX_BODY_BYTES


def _context_valid(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == _CONTEXT_FIELDS
        and all(_non_blank(value[name]) for name in _CONTEXT_FIELDS)
    )


def _non_blank(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _finite(value: Any, *, minimum: float | None = None) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return False
    return minimum is None or value >= minimum


def _items(arguments: Mapping[str, Any], name: str) -> list[Mapping[str, Any]]:
    """Dict items of a list field; a non-dict item is replaced by an empty mapping so it reports as invalid."""
    value = arguments.get(name)
    if not isinstance(value, list):
        return [{}] if name in arguments else []
    return [item if isinstance(item, dict) else {} for item in value]
