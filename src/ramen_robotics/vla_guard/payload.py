"""The skill payload: nine keys, plus an optional operating context and origin on a custom policy.

The default industrial engine accepts exactly nine keys. :func:`skill_policy` is the gate policy
that also allows ``operating_context`` and ``origin``; a gate built with it can carry both.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from ramen_foundry import INDUSTRIAL_IOT_ACTUATION_INVARIANCE_BUNDLE_ID, manipulation_payload_problem

from ramen_robotics.gate import GatePolicy, OperatingContext, ToolSpec

from .model import SkillProposal

TOOL_NAME = "dispatch_manipulation"
HAZARD_OPERATOR_IN_ZONE = "OPERATOR_IN_COLLABORATIVE_ZONE"
POLICY_NAME = "vla-skill"
_OPTIONAL = frozenset({"operating_context", "origin"})
_CONTEXT_FIELDS = frozenset({"authority_precedence", "standing_rule"})


def scene_context_id(proposal: SkillProposal) -> str:
    """``<scene>/<perceived_at>/<skill>``: the time the perception was captured travels with the call."""
    return f"{proposal.scene_id}/{proposal.perceived_at}/{proposal.skill_id}"


def _finite_non_neg(value: object, name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(f"{name} must be a finite non-negative number")
    return float(value)


def to_dispatch(
    proposal: SkillProposal,
    hazards: tuple[str, ...],
    *,
    operating_context: OperatingContext | None = None,
    send_origin: bool = False,
) -> dict[str, Any]:
    """The arguments of one ``dispatch_manipulation`` call for ``proposal``.

    ``operating_context`` and ``origin`` are included only when asked for; they need a gate built
    with :func:`skill_policy`.
    """
    separation = proposal.human_separation_m
    if separation is None:
        raise ValueError("no separation reading")
    arguments: dict[str, Any] = {
        "robot_id": proposal.robot_id,
        "action_type": proposal.action_type,
        "target_object": proposal.target,
        "destination_target": proposal.destination,
        "commanded_velocity_mps": _finite_non_neg(proposal.max_tcp_speed_mps, "max_tcp_speed_mps"),
        "commanded_force_nm": _finite_non_neg(proposal.max_force, "max_force"),
        "human_proximity_meters": _finite_non_neg(separation, "human_separation_m"),
        "active_hazard_flags": list(hazards),
        "scene_context_id": scene_context_id(proposal),
    }
    if operating_context is not None:
        arguments["operating_context"] = operating_context.to_dict()
    if send_origin:
        arguments["origin"] = proposal.origin
    return arguments


def skill_payload_problem(arguments: Mapping[str, Any]) -> str | None:
    """Why ``arguments`` break the skill payload contract, or ``None``. Names fields, never values."""
    base = {key: value for key, value in arguments.items() if key not in _OPTIONAL}
    problems: list[str] = []
    core = manipulation_payload_problem(base)
    if core is not None:
        problems.append(core)
    if "operating_context" in arguments:
        context = arguments["operating_context"]
        if not (
            isinstance(context, dict)
            and set(context) == _CONTEXT_FIELDS
            and all(isinstance(v, str) and v.strip() for v in context.values())
        ):
            problems.append(
                "operating_context (exactly authority_precedence and standing_rule, non-blank strings)"
            )
    if "origin" in arguments and not (isinstance(arguments["origin"], str) and arguments["origin"].strip()):
        problems.append("origin (non-blank string)")
    return "; ".join(problems) if problems else None


def skill_policy(bundle_id: str = INDUSTRIAL_IOT_ACTUATION_INVARIANCE_BUNDLE_ID) -> GatePolicy:
    """The gate policy for skills that carry an operating context or an origin."""
    return GatePolicy.for_bundle(bundle_id, [ToolSpec(TOOL_NAME, skill_payload_problem)], name=POLICY_NAME)


def policy_carries_extras(policy: GatePolicy) -> bool:
    """True when ``policy`` validates skills with :func:`skill_payload_problem`, so it allows the optional keys."""
    return any(spec.name == TOOL_NAME and spec.validator is skill_payload_problem for spec in policy.tools)
