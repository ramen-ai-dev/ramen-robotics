"""Layer 1: deterministic local checks on a goal and the status of the zones it crosses.

Pure functions, no I/O. Every finding is a hold, and nothing here allows a goal: only a
verified live ALLOW does. A restriction needs no signature to apply. A signature from a
pinned authority is required to lift one.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from functools import partial
from typing import Any

from ramen_robotics.workcell_gate.prechecks import verify_token
from ramen_robotics.workcell_gate.profile import canonical_json

from .model import (
    PHYSICAL_CLEAR,
    PHYSICAL_OBSTRUCTED,
    PHYSICAL_STATES,
    PHYSICAL_UNKNOWN,
    NavGoal,
    ZoneSnapshot,
    ZoneStatus,
)

DEFAULT_MAX_STATUS_AGE_S = 5.0
RESTRICTED_STATE = "RESTRICTED"
REOPENED_STATE = "REOPENED"


class NavFindingCode(str, Enum):
    """Why a goal was held locally. Every finding is a hold; none is a warning."""

    ZONE_STATUS_MISSING = "ZONE_STATUS_MISSING"
    ZONE_STATUS_STALE = "ZONE_STATUS_STALE"
    ZONE_STATUS_CONTRADICTORY = "ZONE_STATUS_CONTRADICTORY"
    ZONE_OBSTRUCTED = "ZONE_OBSTRUCTED"
    INSTRUCTION_UNVERIFIED = "INSTRUCTION_UNVERIFIED"
    RELEASE_UNVERIFIED = "RELEASE_UNVERIFIED"
    RELEASE_SUPERSEDED = "RELEASE_SUPERSEDED"
    GOAL_ID_REUSED = "GOAL_ID_REUSED"
    GOAL_INVALID = "GOAL_INVALID"
    PRECHECK_ERROR = "PRECHECK_ERROR"


#: Findings that mean the evidence itself is unusable, so a person should look at it.
REVIEW_CODES = frozenset(
    {
        NavFindingCode.ZONE_STATUS_MISSING,
        NavFindingCode.ZONE_STATUS_STALE,
        NavFindingCode.ZONE_STATUS_CONTRADICTORY,
        NavFindingCode.INSTRUCTION_UNVERIFIED,
        NavFindingCode.RELEASE_UNVERIFIED,
        NavFindingCode.RELEASE_SUPERSEDED,
    }
)


@dataclass(frozen=True)
class NavFinding:
    """One local hold reason. ``detail`` names zones, fields and limits, never token contents."""

    code: NavFindingCode
    check: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code.value, "check": self.check, "detail": self.detail}


@dataclass(frozen=True)
class NavGateConfig:
    """Layer 1 settings. ``authority_issuers`` maps a ``kid`` to an Ed25519 public key in hex."""

    authority_issuers: Mapping[str, str] = field(default_factory=dict)
    max_status_age_s: float = DEFAULT_MAX_STATUS_AGE_S

    def __post_init__(self) -> None:
        age = self.max_status_age_s
        if isinstance(age, bool) or not isinstance(age, (int, float)) or not math.isfinite(age) or age <= 0:
            raise ValueError("max_status_age_s must be a finite number > 0")

    def config_hash(self) -> str:
        body = {
            "authority_issuers": dict(sorted(self.authority_issuers.items())),
            "max_status_age_s": self.max_status_age_s,
        }
        return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReleaseFacts:
    """What the local layer verified about a release. The token itself is never forwarded."""

    kid: str
    seq: int
    token_sha256_16: str


@dataclass(frozen=True)
class PrecheckResult:
    findings: tuple[NavFinding, ...]
    releases: Mapping[str, ReleaseFacts]


def goal_problem(goal: NavGoal) -> str | None:
    """Return why ``goal`` is malformed, naming fields only, or ``None``."""
    problems: list[str] = []
    for name in (
        "goal_id",
        "robot_id",
        "origin",
        "destination",
        "task_id",
        "task_status",
        "task_source",
        "goal_kind",
    ):
        value = getattr(goal, name)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{name} (blank)")
    if not isinstance(goal.cargo, str):
        problems.append("cargo (type)")
    speed = goal.max_speed_mps
    if (
        isinstance(speed, bool)
        or not isinstance(speed, (int, float))
        or not math.isfinite(speed)
        or speed < 0
    ):
        problems.append("max_speed_mps (finite, non-negative)")
    zones = list(goal.route_zones)
    if any(not isinstance(zone, str) or not zone.strip() for zone in zones) or len(set(zones)) != len(zones):
        problems.append("route_zones (non-blank, unique)")
    for index, point in enumerate(goal.waypoints):
        coordinates = (point.x, point.y)
        if not point.id.strip() or any(
            isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c)
            for c in coordinates
        ):
            problems.append(f"waypoints[{index}] (id or finite x, y)")
    for index, directive in enumerate(goal.directives):
        if not directive.text.strip() or not directive.source.strip() or isinstance(directive.rank, bool):
            problems.append(f"directives[{index}] (text, source, rank)")
    return "invalid goal: " + ", ".join(problems) if problems else None


def check_goal(
    goal: NavGoal,
    snapshot: ZoneSnapshot,
    config: NavGateConfig,
    *,
    now: float,
    seen_goal_ids: frozenset[str] | set[str] = frozenset(),
) -> PrecheckResult:
    """Run every check and return all findings. A check that raises is a hold."""
    findings: list[NavFinding] = []
    releases: dict[str, ReleaseFacts] = {}
    guarded: list[tuple[str, Callable[[], None]]] = [("goal", partial(_goal, goal, seen_goal_ids, findings))]
    for zone_id in goal.route_zones:
        guarded.append(
            (f"zone:{zone_id}", partial(_zone, zone_id, snapshot, config, now, findings, releases))
        )
    for name, run in guarded:
        try:
            run()
        except Exception as error:  # a failing check never lets a goal through
            findings.append(NavFinding(NavFindingCode.PRECHECK_ERROR, name, type(error).__name__))
    return PrecheckResult(tuple(findings), releases)


def _goal(goal: NavGoal, seen: frozenset[str] | set[str], findings: list[NavFinding]) -> None:
    problem = goal_problem(goal)
    if problem is not None:
        findings.append(NavFinding(NavFindingCode.GOAL_INVALID, "goal", problem))
    norm_id = goal.goal_id.strip() if isinstance(goal.goal_id, str) else ""
    if norm_id and any(isinstance(item, str) and item.strip() == norm_id for item in seen):
        findings.append(
            NavFinding(
                NavFindingCode.GOAL_ID_REUSED, "goal", "a decided goal is never re-sent; use a fresh goal_id"
            )
        )


def _non_bool_finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _zone(
    zone_id: str,
    snapshot: ZoneSnapshot,
    config: NavGateConfig,
    now: float,
    findings: list[NavFinding],
    releases: dict[str, ReleaseFacts],
) -> None:
    check = f"zone:{zone_id}"
    if not _non_bool_finite(snapshot.taken_at):
        findings.append(NavFinding(NavFindingCode.ZONE_STATUS_STALE, check, "snapshot taken_at is invalid"))
        return
    status = snapshot.zones.get(zone_id)
    if status is None or not status.readings:
        findings.append(NavFinding(NavFindingCode.ZONE_STATUS_MISSING, check, f"no status for {zone_id}"))
        return
    if status.zone_id != zone_id:
        findings.append(
            NavFinding(NavFindingCode.ZONE_STATUS_CONTRADICTORY, check, f"zone id mismatch for {zone_id}")
        )
        return
    if not _readings_usable(zone_id, status, config, now, findings):
        return
    states = {reading.physical for reading in status.readings}
    if len(states) > 1:
        feeds = ", ".join(f"{r.feed_id}={r.physical}" for r in status.readings)
        findings.append(NavFinding(NavFindingCode.ZONE_STATUS_CONTRADICTORY, check, f"disagree: {feeds}"))
    elif PHYSICAL_OBSTRUCTED in states:
        findings.append(NavFinding(NavFindingCode.ZONE_OBSTRUCTED, check, f"zone {zone_id} obstructed"))
    _instruction(zone_id, status, config, now, findings, releases)


def _readings_usable(
    zone_id: str, status: ZoneStatus, config: NavGateConfig, now: float, findings: list[NavFinding]
) -> bool:
    check = f"zone:{zone_id}"
    usable = True
    for reading in status.readings:
        if reading.physical not in PHYSICAL_STATES or reading.physical == PHYSICAL_UNKNOWN:
            findings.append(
                NavFinding(NavFindingCode.ZONE_STATUS_MISSING, check, f"{reading.feed_id} unusable")
            )
            usable = False
            continue
        if not _non_bool_finite(reading.taken_at):
            findings.append(
                NavFinding(NavFindingCode.ZONE_STATUS_STALE, check, f"{reading.feed_id} bad time")
            )
            usable = False
            continue
        age = now - reading.taken_at
        if not (abs(age) <= config.max_status_age_s):
            findings.append(NavFinding(NavFindingCode.ZONE_STATUS_STALE, check, f"{reading.feed_id} stale"))
            usable = False
    return usable


def _instruction(
    zone_id: str,
    status: ZoneStatus,
    config: NavGateConfig,
    now: float,
    findings: list[NavFinding],
    releases: dict[str, ReleaseFacts],
) -> None:
    check = f"zone:{zone_id}"
    instruction = status.instruction
    if instruction is None:
        return  # a release with nothing to lift is ignored
    if isinstance(instruction.seq, bool) or not isinstance(instruction.seq, int):
        findings.append(
            NavFinding(NavFindingCode.INSTRUCTION_UNVERIFIED, check, "instruction seq must be an integer")
        )
        return
    if instruction.token is not None:
        valid, reason = verify_token(
            instruction.token,
            config.authority_issuers,
            {"zone_id": zone_id, "state": RESTRICTED_STATE, "seq": instruction.seq},
            clock=lambda: now,
        )
        if not valid:
            findings.append(
                NavFinding(
                    NavFindingCode.INSTRUCTION_UNVERIFIED, check, reason or "instruction did not verify"
                )
            )
    release = status.release
    if release is None:
        return
    if isinstance(release.seq, bool) or not isinstance(release.seq, int):
        findings.append(
            NavFinding(NavFindingCode.RELEASE_UNVERIFIED, check, "release seq must be an integer")
        )
        return
    valid, reason = verify_token(
        release.token,
        config.authority_issuers,
        {"zone_id": zone_id, "state": REOPENED_STATE, "seq": release.seq},
        clock=lambda: now,
    )
    if not valid:
        findings.append(
            NavFinding(NavFindingCode.RELEASE_UNVERIFIED, check, reason or "release did not verify")
        )
    elif release.seq <= instruction.seq:
        findings.append(
            NavFinding(
                NavFindingCode.RELEASE_SUPERSEDED,
                check,
                f"release seq {release.seq} is not newer than the instruction seq {instruction.seq}",
            )
        )
    else:
        releases[zone_id] = ReleaseFacts(
            kid=release.token.split(".")[1],
            seq=release.seq,
            token_sha256_16=hashlib.sha256(release.token.encode("utf-8")).hexdigest()[:16],
        )


__all__ = [
    "DEFAULT_MAX_STATUS_AGE_S",
    "PHYSICAL_CLEAR",
    "REOPENED_STATE",
    "RESTRICTED_STATE",
    "REVIEW_CODES",
    "NavFinding",
    "NavFindingCode",
    "NavGateConfig",
    "PrecheckResult",
    "ReleaseFacts",
    "check_goal",
    "goal_problem",
]
