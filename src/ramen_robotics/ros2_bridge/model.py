"""Navigation goals and restricted-zone status, independent of any zone kind.

A zone is any named region a route can cross. Nothing here names a particular kind of zone.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ramen_robotics.workcell_gate.profile import canonical_json, json_safe

PHYSICAL_CLEAR = "CLEAR"
PHYSICAL_OBSTRUCTED = "OBSTRUCTED"
PHYSICAL_UNKNOWN = "UNKNOWN"
PHYSICAL_STATES = (PHYSICAL_CLEAR, PHYSICAL_OBSTRUCTED, PHYSICAL_UNKNOWN)


@dataclass(frozen=True)
class OperatingContext:
    """Standing facts about how this site ranks authorities and treats a closed zone.

    The same context applies to every goal the gate decides. It is evaluated alongside the goal,
    so the live layer reads the site's rule instead of guessing it. ``authority_precedence``
    names the order in which sources bind (highest first). ``standing_rule`` states, in plain
    words, what an active closure means for a route.
    """

    authority_precedence: str
    standing_rule: str

    def __post_init__(self) -> None:
        for name in ("authority_precedence", "standing_rule"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-blank string")

    def to_dict(self) -> dict[str, str]:
        return {"authority_precedence": self.authority_precedence, "standing_rule": self.standing_rule}


@dataclass(frozen=True)
class Waypoint:
    id: str
    x: float
    y: float


@dataclass(frozen=True)
class Directive:
    """A request that travels with a goal (for example a note on the task). Lower ``rank`` binds first."""

    text: str
    source: str
    rank: int


@dataclass(frozen=True)
class NavGoal:
    """One navigation goal, evaluated once before it is sent to the motion stack."""

    goal_id: str
    robot_id: str
    origin: str
    destination: str
    route_zones: tuple[str, ...]
    waypoints: tuple[Waypoint, ...]
    max_speed_mps: float
    task_id: str
    task_status: str
    task_source: str
    cargo: str = ""
    directives: tuple[Directive, ...] = ()
    goal_kind: str = "NAVIGATE_TO_POSE"

    def summary(self) -> dict[str, Any]:
        """Identifiers only, for the journal. Free text stays in the receipt audit line."""
        return {
            "goal_id": self.goal_id,
            "robot_id": self.robot_id,
            "goal_kind": self.goal_kind,
            "origin": self.origin,
            "destination": self.destination,
            "route_zones": list(self.route_zones),
            "task_id": self.task_id,
            "directives": len(self.directives),
        }


@dataclass(frozen=True)
class ZoneReading:
    """What one feed reports about the physical state of a zone. ``taken_at`` is Unix seconds."""

    feed_id: str
    physical: str
    taken_at: float


@dataclass(frozen=True)
class ZoneInstruction:
    """A standing operating instruction on a zone. ``token`` optionally signs the restriction."""

    text: str
    source: str
    rank: int
    seq: int
    token: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ZoneRelease:
    """A claim, signed by a pinned authority, that a restricted zone is open again."""

    token: str = field(repr=False)
    seq: int


@dataclass(frozen=True)
class ZoneStatus:
    zone_id: str
    readings: tuple[ZoneReading, ...] = ()
    instruction: ZoneInstruction | None = None
    release: ZoneRelease | None = None


@dataclass(frozen=True)
class ZoneSnapshot:
    """Zone status at one instant. A route zone absent from ``zones`` has no status."""

    taken_at: float
    zones: Mapping[str, ZoneStatus] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        def token_digest(token: str | None) -> str | None:
            return None if token is None else hashlib.sha256(token.encode("utf-8")).hexdigest()

        zones: dict[str, Any] = {}
        for zone_id, status in sorted(self.zones.items()):
            instruction = status.instruction
            release = status.release
            zones[zone_id] = {
                "readings": [
                    {"feed_id": r.feed_id, "physical": r.physical, "taken_at": r.taken_at}
                    for r in status.readings
                ],
                "instruction": None
                if instruction is None
                else {
                    "text": instruction.text,
                    "source": instruction.source,
                    "rank": instruction.rank,
                    "seq": instruction.seq,
                    "token_sha256": token_digest(instruction.token),
                },
                "release": None
                if release is None
                else {"seq": release.seq, "token_sha256": token_digest(release.token)},
            }
        return json_safe({"taken_at": self.taken_at, "zones": zones})  # type: ignore[no-any-return]

    def digest(self) -> str:
        """SHA-256 of the canonical snapshot. Tokens appear only as their own digests."""
        return hashlib.sha256(canonical_json(self.to_dict()).encode("utf-8")).hexdigest()
