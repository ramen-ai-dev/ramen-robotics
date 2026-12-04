"""Platform envelope and mission gate configuration. Every value is checked at construction."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ramen_robotics.workcell_gate.profile import canonical_json

from .geofence import Geofence

DEFAULT_MAX_TELEMETRY_AGE_S = 2.0


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


@dataclass(frozen=True)
class PlatformLimits:
    """What a platform may do. ``clearance_m`` is kept from every geofence boundary.

    ``z_floor_m`` and ``z_ceiling_m`` bound the vertical coordinate (altitude, depth or
    elevation, as the frame defines it). ``min_human_separation_m`` is the smallest separation a
    plan may promise to keep.
    """

    max_speed_mps: float
    z_floor_m: float
    z_ceiling_m: float
    max_payload_kg: float
    energy_reserve_wh: float
    min_human_separation_m: float
    clearance_m: float = 0.0
    max_telemetry_age_s: float = DEFAULT_MAX_TELEMETRY_AGE_S

    def __post_init__(self) -> None:
        for name in (
            "max_speed_mps",
            "z_floor_m",
            "z_ceiling_m",
            "max_payload_kg",
            "energy_reserve_wh",
            "min_human_separation_m",
            "clearance_m",
            "max_telemetry_age_s",
        ):
            if not _number(getattr(self, name)):
                raise ValueError(f"{name} must be a finite number")
        if self.z_floor_m > self.z_ceiling_m:
            raise ValueError("z_floor_m must not exceed z_ceiling_m")
        for name in (
            "max_speed_mps",
            "max_payload_kg",
            "energy_reserve_wh",
            "min_human_separation_m",
            "clearance_m",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be >= 0")
        if self.max_telemetry_age_s <= 0:
            raise ValueError("max_telemetry_age_s must be > 0")

    def to_dict(self) -> dict[str, float]:
        return {
            "max_speed_mps": self.max_speed_mps,
            "z_floor_m": self.z_floor_m,
            "z_ceiling_m": self.z_ceiling_m,
            "max_payload_kg": self.max_payload_kg,
            "energy_reserve_wh": self.energy_reserve_wh,
            "min_human_separation_m": self.min_human_separation_m,
            "clearance_m": self.clearance_m,
            "max_telemetry_age_s": self.max_telemetry_age_s,
        }


@dataclass(frozen=True)
class MissionGateConfig:
    """Layer 1 settings: the envelope, the geofence catalog and the pinned authority issuers.

    ``authority_issuers`` maps a ``kid`` to an Ed25519 public key in hex. With no issuer pinned,
    no mission is released.
    """

    limits: PlatformLimits
    geofences: Mapping[str, Geofence]
    authority_issuers: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for key, geofence in self.geofences.items():
            if key != geofence.geofence_id:
                raise ValueError("geofence catalog keys must equal each geofence_id")

    def config_hash(self) -> str:
        body: dict[str, Any] = {
            "limits": self.limits.to_dict(),
            "geofences": {key: g.to_dict() for key, g in sorted(self.geofences.items())},
            "authority_issuers": dict(sorted(self.authority_issuers.items())),
        }
        return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
