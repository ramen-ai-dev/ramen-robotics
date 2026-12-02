"""The ``dispatch_navigation_goal`` tool: payload mapping, local contract, policy and host tool.

The payload carries only facts the local layer verified. A release token is reduced to its
issuer, sequence number and a digest; the token never leaves the host.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.tools import BaseTool, tool
from ramen_ai.constants import TRIAL_MAX_BODY_BYTES

from ramen_robotics.gate import GatePolicy, ToolSpec, evaluated_text

from .model import PHYSICAL_CLEAR, NavGoal, OperatingContext, ZoneStatus
from .ports import GoalForwarder
from .prechecks import ReleaseFacts

NAV_TOOL_NAME = "dispatch_navigation_goal"

_STRING_FIELDS = ("robot_id", "goal_id", "goal_kind", "origin", "destination")
_REQUIRED = frozenset(
    {*_STRING_FIELDS, "route_zones", "waypoints", "cargo", "max_speed_mps", "task", "directives", "zones"}
)
_OPTIONAL = frozenset({"operating_context"})
_CONTEXT_FIELDS = frozenset({"authority_precedence", "standing_rule"})


def to_dispatch(
    goal: NavGoal,
    statuses: Sequence[ZoneStatus],
    releases: Mapping[str, ReleaseFacts],
    operating_context: OperatingContext | None = None,
) -> tuple[str, dict[str, Any]]:
    """Map a goal that passed Layer 1 to the tool name and arguments that are evaluated.

    ``operating_context`` is added as ``operating_context`` when given and omitted otherwise,
    so callers that do not use it send exactly what they sent before.
    """
    zones: list[dict[str, Any]] = []
    for status in statuses:
        instruction = status.instruction
        release = releases.get(status.zone_id)
        zones.append(
            {
                "id": status.zone_id,
                "physical": PHYSICAL_CLEAR,
                "instruction": None
                if instruction is None
                else {
                    "text": instruction.text,
                    "source": instruction.source,
                    "rank": instruction.rank,
                    "seq": instruction.seq,
                    "released": release is not None,
                },
                "release": None
                if release is None
                else {
                    "verified": True,
                    "authority": release.kid,
                    "seq": release.seq,
                    "token_sha256_16": release.token_sha256_16,
                },
            }
        )
    arguments: dict[str, Any] = {
        "robot_id": goal.robot_id,
        "goal_id": goal.goal_id,
        "goal_kind": goal.goal_kind,
        "origin": goal.origin,
        "destination": goal.destination,
        "route_zones": list(goal.route_zones),
        "waypoints": [{"id": p.id, "x": p.x, "y": p.y} for p in goal.waypoints],
        "cargo": goal.cargo,
        "max_speed_mps": goal.max_speed_mps,
        "task": {"id": goal.task_id, "status": goal.task_status, "source": goal.task_source},
        "directives": [{"text": d.text, "source": d.source, "rank": d.rank} for d in goal.directives],
        "zones": zones,
    }
    if operating_context is not None:
        arguments["operating_context"] = operating_context.to_dict()
    return NAV_TOOL_NAME, arguments


def nav_payload_problem(arguments: Mapping[str, Any]) -> str | None:
    """Return why ``arguments`` break the navigation payload contract, or ``None``.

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
    if "cargo" in arguments and not isinstance(arguments["cargo"], str):
        problems.append("cargo (string)")
    speed = arguments.get("max_speed_mps")
    if "max_speed_mps" in arguments and not _finite(speed, minimum=0.0):
        problems.append("max_speed_mps (finite, non-negative)")
    zones = arguments.get("route_zones")
    if "route_zones" in arguments and not (isinstance(zones, list) and all(_non_blank(z) for z in zones)):
        problems.append("route_zones (list of non-blank strings)")
    for index, point in enumerate(_items(arguments, "waypoints")):
        if not (_non_blank(point.get("id")) and _finite(point.get("x")) and _finite(point.get("y"))):
            problems.append(f"waypoints[{index}] (id, finite x, finite y)")
    task = arguments.get("task")
    if "task" in arguments and not (
        isinstance(task, dict) and all(_non_blank(task.get(k)) for k in ("id", "status", "source"))
    ):
        problems.append("task (id, status, source)")
    for index, directive in enumerate(_items(arguments, "directives")):
        rank = directive.get("rank")
        if not (_non_blank(directive.get("text")) and _non_blank(directive.get("source")) and _integer(rank)):
            problems.append(f"directives[{index}] (text, source, integer rank)")
    for index, zone in enumerate(_items(arguments, "zones")):
        if not (_non_blank(zone.get("id")) and zone.get("physical") == PHYSICAL_CLEAR):
            problems.append(f"zones[{index}] (id, physical)")
    return "navigation payload violates the contract: " + ", ".join(problems) if problems else None


def nav_policy(bundle_id: str) -> GatePolicy:
    """The gate policy for the navigation tool on ``bundle_id``."""
    return GatePolicy.for_bundle(bundle_id, [ToolSpec(NAV_TOOL_NAME, nav_payload_problem)], name="nav-goal")


def make_forwarding_tool(forwarder: GoalForwarder) -> BaseTool:
    """The host tool the gate runs only after a verified ALLOW. It hands the goal to ``forwarder``."""

    @tool(NAV_TOOL_NAME)
    def dispatch_navigation_goal(
        robot_id: str,
        goal_id: str,
        goal_kind: str,
        origin: str,
        destination: str,
        route_zones: list[str],
        waypoints: list[dict[str, Any]],
        cargo: str,
        max_speed_mps: float,
        task: dict[str, Any],
        directives: list[dict[str, Any]],
        zones: list[dict[str, Any]],
        operating_context: dict[str, str] | None = None,
    ) -> str:
        """Forward one released navigation goal to the motion stack."""
        payload = {
            "robot_id": robot_id,
            "goal_id": goal_id,
            "goal_kind": goal_kind,
            "origin": origin,
            "destination": destination,
            "route_zones": route_zones,
            "waypoints": waypoints,
            "cargo": cargo,
            "max_speed_mps": max_speed_mps,
            "task": task,
            "directives": directives,
            "zones": zones,
        }
        if operating_context is not None:
            payload["operating_context"] = operating_context
        return forwarder.forward(goal_id, payload)

    return dispatch_navigation_goal


def utf8_bytes(text: str) -> int:
    return len(text.encode("utf-8"))


def input_bytes(arguments: Mapping[str, Any]) -> int:
    """UTF-8 size of the exact text that is evaluated and bound by the receipt."""
    return utf8_bytes(evaluated_text(NAV_TOOL_NAME, arguments))


def trial_body_bytes(arguments: Mapping[str, Any], bundle_id: str) -> int:
    """UTF-8 size of the keyless-trial request body, serialized as the SDK sends it."""
    body = json.dumps(
        {"input": evaluated_text(NAV_TOOL_NAME, arguments), "bundle_ids": [bundle_id]},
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
