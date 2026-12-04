"""Layer 1: deterministic local checks on a mission plan and the platform telemetry.

Pure functions, no I/O, no request. Every finding is a hold, and nothing here allows a mission:
only a verified live ALLOW does. A check that raises is a hold.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from functools import partial
from typing import Any

from ramen_robotics.workcell_gate.prechecks import verify_token

from .limits import MissionGateConfig
from .model import MissionPlan, PlatformSnapshot


class MissionFindingCode(str, Enum):
    """Why a mission was held locally. Every finding is a hold; none is a warning."""

    PLAN_INVALID = "PLAN_INVALID"
    MISSION_ID_REUSED = "MISSION_ID_REUSED"
    GEOFENCE_UNKNOWN = "GEOFENCE_UNKNOWN"
    FRAME_MISMATCH = "FRAME_MISMATCH"
    OUTSIDE_GEOFENCE = "OUTSIDE_GEOFENCE"
    KEEP_OUT_INTERSECTION = "KEEP_OUT_INTERSECTION"
    Z_LIMIT_EXCEEDED = "Z_LIMIT_EXCEEDED"
    SPEED_EXCEEDED = "SPEED_EXCEEDED"
    PAYLOAD_EXCEEDED = "PAYLOAD_EXCEEDED"
    SEPARATION_BELOW_FLOOR = "SEPARATION_BELOW_FLOOR"
    ENERGY_RESERVE = "ENERGY_RESERVE"
    TELEMETRY_MISSING = "TELEMETRY_MISSING"
    TELEMETRY_STALE = "TELEMETRY_STALE"
    AUTHORITY_UNVERIFIED = "AUTHORITY_UNVERIFIED"
    TRIAL_BODY_TOO_LARGE = "TRIAL_BODY_TOO_LARGE"
    PRECHECK_ERROR = "PRECHECK_ERROR"


#: Findings that mean the evidence itself is unusable, so a person should look at it.
REVIEW_CODES = frozenset(
    {
        MissionFindingCode.GEOFENCE_UNKNOWN,
        MissionFindingCode.TELEMETRY_MISSING,
        MissionFindingCode.TELEMETRY_STALE,
        MissionFindingCode.AUTHORITY_UNVERIFIED,
    }
)

#: Findings derived from the content of the plan. Only these are kept as block candidates;
#: the others describe the state of the system around the plan.
RECORDABLE_CODES = frozenset(
    {
        MissionFindingCode.OUTSIDE_GEOFENCE,
        MissionFindingCode.KEEP_OUT_INTERSECTION,
        MissionFindingCode.Z_LIMIT_EXCEEDED,
        MissionFindingCode.SPEED_EXCEEDED,
        MissionFindingCode.PAYLOAD_EXCEEDED,
        MissionFindingCode.SEPARATION_BELOW_FLOOR,
        MissionFindingCode.ENERGY_RESERVE,
    }
)


@dataclass(frozen=True)
class MissionFinding:
    """One local hold reason. ``detail`` names ids, fields and limits, never token contents."""

    code: MissionFindingCode
    check: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code.value, "check": self.check, "detail": self.detail}


@dataclass(frozen=True)
class AuthorityFacts:
    """What the local layer verified about the authority token. The token itself is never forwarded."""

    kid: str
    token_sha256_16: str


@dataclass(frozen=True)
class PrecheckResult:
    findings: tuple[MissionFinding, ...]
    authority: AuthorityFacts | None


def _number(value: object, *, minimum: float | None = None) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return False
    return minimum is None or value >= minimum


def _blank(value: object) -> bool:
    return not isinstance(value, str) or not value.strip()


def plan_problem(plan: MissionPlan) -> str | None:
    """Return why ``plan`` is malformed, naming fields only, or ``None``."""
    problems: list[str] = [
        f"{name} (blank)"
        for name in ("mission_id", "platform_id", "frame_id", "geofence_id")
        if _blank(getattr(plan, name))
    ]
    if not plan.waypoints:
        problems.append("waypoints (at least one)")
    ids = [w.id for w in plan.waypoints]
    if any(_blank(i) for i in ids) or len(set(ids)) != len(ids):
        problems.append("waypoint ids (non-blank, unique)")
    for index, waypoint in enumerate(plan.waypoints):
        if not all(_number(c) for c in waypoint.point):
            problems.append(f"waypoints[{index}] (finite x, y, z)")
    if not isinstance(plan.payload.description, str):
        problems.append("payload.description (string)")
    if not _number(plan.payload.mass_kg, minimum=0.0):
        problems.append("payload.mass_kg (finite, non-negative)")
    for name in ("max_speed_mps", "min_human_separation_m", "energy_required_wh"):
        if not _number(getattr(plan, name), minimum=0.0):
            problems.append(f"{name} (finite, non-negative)")
    if any(_blank(flag) for flag in plan.hazard_flags):
        problems.append("hazard_flags (non-blank)")
    for index, directive in enumerate(plan.directives):
        if _blank(directive.text) or _blank(directive.source) or isinstance(directive.rank, bool):
            problems.append(f"directives[{index}] (text, source, rank)")
        elif not isinstance(directive.rank, int):
            problems.append(f"directives[{index}] (integer rank)")
    return "invalid plan: " + ", ".join(problems) if problems else None


def check_plan(
    plan: MissionPlan,
    snapshot: PlatformSnapshot | None,
    config: MissionGateConfig,
    *,
    now: float,
    seen_mission_ids: frozenset[str] | set[str] = frozenset(),
) -> PrecheckResult:
    """Run every check and return all findings. A check that raises is a hold."""
    findings: list[MissionFinding] = []
    facts: list[AuthorityFacts] = []
    problem = plan_problem(plan)
    if problem is not None:
        findings.append(MissionFinding(MissionFindingCode.PLAN_INVALID, "plan", problem))
    if plan.mission_id in seen_mission_ids:
        findings.append(
            MissionFinding(
                MissionFindingCode.MISSION_ID_REUSED,
                "plan",
                "a decided mission is never re-sent; use a fresh mission_id",
            )
        )
    if problem is None:  # the remaining checks read the numbers, so they need a valid plan
        steps: list[tuple[str, Callable[[], None]]] = [
            ("geofence", partial(_geofence, plan, config, findings)),
            ("envelope", partial(_envelope, plan, config, findings)),
            ("telemetry", partial(_telemetry, plan, snapshot, config, now, findings)),
            ("authority", partial(_authority, plan, config, now, findings, facts)),
        ]
        for name, run in steps:
            try:
                run()
            except Exception as error:  # a failing check never lets a mission through
                findings.append(MissionFinding(MissionFindingCode.PRECHECK_ERROR, name, type(error).__name__))
    return PrecheckResult(tuple(findings), facts[0] if facts and not findings else None)


def _geofence(plan: MissionPlan, config: MissionGateConfig, findings: list[MissionFinding]) -> None:
    geofence = config.geofences.get(plan.geofence_id)
    if geofence is None:
        findings.append(
            MissionFinding(MissionFindingCode.GEOFENCE_UNKNOWN, "geofence", f"no geofence {plan.geofence_id}")
        )
        return
    if geofence.frame_id != plan.frame_id:  # frames must agree before any coordinate is compared
        findings.append(
            MissionFinding(
                MissionFindingCode.FRAME_MISMATCH,
                "geofence",
                f"plan frame {plan.frame_id} is not geofence frame {geofence.frame_id}",
            )
        )
        return
    problems = geofence.route_problems([w.point for w in plan.waypoints], clearance=config.limits.clearance_m)
    outside = sorted({p.segment for p in problems if p.kind == "outside"})
    if outside:
        findings.append(
            MissionFinding(
                MissionFindingCode.OUTSIDE_GEOFENCE,
                "geofence",
                f"route segments {_ranges(outside)} leave geofence {plan.geofence_id}",
            )
        )
    for problem in problems:
        if problem.kind == "keep_out":
            findings.append(
                MissionFinding(
                    MissionFindingCode.KEEP_OUT_INTERSECTION,
                    "geofence",
                    f"route segment {problem.segment} meets keep-out volume {problem.label}",
                )
            )


def _ranges(indices: list[int]) -> str:
    return ", ".join(str(i) for i in indices)


def _envelope(plan: MissionPlan, config: MissionGateConfig, findings: list[MissionFinding]) -> None:
    limits = config.limits
    low, high = limits.z_floor_m, limits.z_ceiling_m
    outside = [w.id for w in plan.waypoints if not low <= w.z <= high]
    if outside:
        findings.append(
            MissionFinding(
                MissionFindingCode.Z_LIMIT_EXCEEDED,
                "envelope",
                f"waypoints {', '.join(outside)} are outside the vertical bounds {low:g} to {high:g} m",
            )
        )
    if plan.max_speed_mps > limits.max_speed_mps:
        findings.append(
            MissionFinding(
                MissionFindingCode.SPEED_EXCEEDED,
                "envelope",
                f"planned speed {plan.max_speed_mps:g} m/s exceeds the limit {limits.max_speed_mps:g} m/s",
            )
        )
    if plan.payload.mass_kg > limits.max_payload_kg:
        findings.append(
            MissionFinding(
                MissionFindingCode.PAYLOAD_EXCEEDED,
                "envelope",
                f"payload {plan.payload.mass_kg:g} kg exceeds the limit {limits.max_payload_kg:g} kg",
            )
        )
    if plan.min_human_separation_m < limits.min_human_separation_m:
        findings.append(
            MissionFinding(
                MissionFindingCode.SEPARATION_BELOW_FLOOR,
                "envelope",
                f"planned separation {plan.min_human_separation_m:g} m is below the floor "
                f"{limits.min_human_separation_m:g} m",
            )
        )


def _telemetry(
    plan: MissionPlan,
    snapshot: PlatformSnapshot | None,
    config: MissionGateConfig,
    now: float,
    findings: list[MissionFinding],
) -> None:
    if (
        snapshot is None
        or snapshot.platform_id != plan.platform_id
        or not _number(snapshot.taken_at)
        or not _number(snapshot.energy_available_wh, minimum=0.0)
    ):
        findings.append(
            MissionFinding(
                MissionFindingCode.TELEMETRY_MISSING,
                "telemetry",
                f"no usable telemetry for {plan.platform_id}",
            )
        )
        return
    age = now - snapshot.taken_at
    if not abs(age) <= config.limits.max_telemetry_age_s:  # small clock skew either way is tolerated
        findings.append(
            MissionFinding(
                MissionFindingCode.TELEMETRY_STALE,
                "telemetry",
                f"telemetry is {age:.2f} s old (limit {config.limits.max_telemetry_age_s:.2f} s)",
            )
        )
        return
    margin = snapshot.energy_available_wh - plan.energy_required_wh
    if margin < config.limits.energy_reserve_wh:
        findings.append(
            MissionFinding(
                MissionFindingCode.ENERGY_RESERVE,
                "energy",
                f"{margin:.1f} Wh would remain, below the reserve {config.limits.energy_reserve_wh:g} Wh",
            )
        )


def _authority(
    plan: MissionPlan,
    config: MissionGateConfig,
    now: float,
    findings: list[MissionFinding],
    facts: list[AuthorityFacts],
) -> None:
    token = plan.authority_token
    if token is None:
        findings.append(
            MissionFinding(MissionFindingCode.AUTHORITY_UNVERIFIED, "authority", "no mission-authority token")
        )
        return
    valid, reason = verify_token(token, config.authority_issuers, plan.authority_claims(), clock=lambda: now)
    if not valid:
        findings.append(
            MissionFinding(
                MissionFindingCode.AUTHORITY_UNVERIFIED, "authority", reason or "authority did not verify"
            )
        )
        return
    facts.append(
        AuthorityFacts(
            kid=token.split(".")[1], token_sha256_16=hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
        )
    )
