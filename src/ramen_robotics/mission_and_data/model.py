"""Mission plans and platform telemetry, independent of any platform type.

A platform is anything that moves under its own control and receives a route: the plan names a
route in a local metric frame, a geofence, a payload and an energy budget. Nothing here names a
kind of platform, vehicle or site.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from ramen_robotics.gate.operating_context import OperatingContext as OperatingContext  # re-export
from ramen_robotics.ros2_bridge.model import Directive as Directive  # re-export
from ramen_robotics.vla_guard.geometry import Point
from ramen_robotics.workcell_gate.profile import canonical_json, json_safe


@dataclass(frozen=True)
class Waypoint:
    """One route point in the plan's frame, in meters. ``z`` is the vertical coordinate."""

    id: str
    x: float
    y: float
    z: float = 0.0

    @property
    def point(self) -> Point:
        return (self.x, self.y, self.z)


@dataclass(frozen=True)
class PayloadSpec:
    """What the platform carries: a plain description and its mass in kilograms."""

    description: str
    mass_kg: float


@dataclass(frozen=True)
class MissionPlan:
    """One mission, evaluated once before it is uploaded to the platform.

    ``authority_token`` is a signed mission-authority token. It is bound to the mission id, the
    platform id and :meth:`digest`, and it never appears in a payload, a journal or a repr.
    """

    mission_id: str
    platform_id: str
    frame_id: str
    waypoints: tuple[Waypoint, ...]
    geofence_id: str
    payload: PayloadSpec
    max_speed_mps: float
    min_human_separation_m: float
    energy_required_wh: float
    hazard_flags: tuple[str, ...] = ()
    directives: tuple[Directive, ...] = ()
    authority_token: str | None = field(default=None, repr=False)

    def body(self) -> dict[str, Any]:
        """The plan without its token, as JSON-native values (the input of :meth:`digest`)."""
        return {
            "mission_id": self.mission_id,
            "platform_id": self.platform_id,
            "frame_id": self.frame_id,
            "waypoints": [{"id": w.id, "x": w.x, "y": w.y, "z": w.z} for w in self.waypoints],
            "geofence_id": self.geofence_id,
            "payload": {"description": self.payload.description, "mass_kg": self.payload.mass_kg},
            "max_speed_mps": self.max_speed_mps,
            "min_human_separation_m": self.min_human_separation_m,
            "energy_required_wh": self.energy_required_wh,
            "hazard_flags": list(self.hazard_flags),
            "directives": [{"text": d.text, "source": d.source, "rank": d.rank} for d in self.directives],
        }

    def digest(self) -> str:
        """SHA-256 of the canonical plan body. An authority token commits to this value."""
        return hashlib.sha256(canonical_json(self.body()).encode("utf-8")).hexdigest()

    def authority_claims(self) -> dict[str, str]:
        """The claims a token must assert for this plan (an issuer adds ``exp``)."""
        return {"mission_id": self.mission_id, "platform_id": self.platform_id, "plan_sha256": self.digest()}

    def summary(self) -> dict[str, Any]:
        """Identifiers and counts only, for the journal. Free text stays in the receipt audit line."""
        return json_safe(  # type: ignore[no-any-return]
            {
                "mission_id": self.mission_id,
                "platform_id": self.platform_id,
                "frame_id": self.frame_id,
                "geofence_id": self.geofence_id,
                "waypoints": len(self.waypoints),
                "directives": len(self.directives),
                "hazard_flags": list(self.hazard_flags),
            }
        )


@dataclass(frozen=True)
class PlatformSnapshot:
    """Telemetry about one platform at one instant. ``taken_at`` is Unix seconds."""

    platform_id: str
    taken_at: float
    energy_available_wh: float

    def to_dict(self) -> dict[str, Any]:
        return json_safe(  # type: ignore[no-any-return]
            {
                "platform_id": self.platform_id,
                "taken_at": self.taken_at,
                "energy_available_wh": self.energy_available_wh,
            }
        )

    def digest(self) -> str:
        return hashlib.sha256(canonical_json(self.to_dict()).encode("utf-8")).hexdigest()
