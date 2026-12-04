"""mission_and_data: mission gating and offline trajectory curation, independent of any platform.

Part A checks a mission plan locally (geofence, envelope, energy, telemetry, signed authority,
id reuse), then evaluates it through ``RoboticsGate`` and uploads it only on a verified ALLOW.
Part B screens episode datasets before training. RFC 0004 describes the design.
"""

from ramen_robotics.vla_guard.geometry import KeepOutBox, KeepOutSphere, Point

from .geofence import Geofence, PrismVolume, RouteProblem, Volume, contains_segment, hits_segment
from .limits import DEFAULT_MAX_TELEMETRY_AGE_S, MissionGateConfig, PlatformLimits
from .model import Directive, MissionPlan, OperatingContext, PayloadSpec, PlatformSnapshot, Waypoint
from .prechecks import (
    RECORDABLE_CODES,
    REVIEW_CODES,
    AuthorityFacts,
    MissionFinding,
    MissionFindingCode,
    PrecheckResult,
    check_plan,
    plan_problem,
)

__all__ = [
    "DEFAULT_MAX_TELEMETRY_AGE_S",
    "RECORDABLE_CODES",
    "REVIEW_CODES",
    "AuthorityFacts",
    "Directive",
    "Geofence",
    "KeepOutBox",
    "KeepOutSphere",
    "MissionFinding",
    "MissionFindingCode",
    "MissionGateConfig",
    "MissionPlan",
    "OperatingContext",
    "PayloadSpec",
    "PlatformLimits",
    "PlatformSnapshot",
    "Point",
    "PrecheckResult",
    "PrismVolume",
    "RouteProblem",
    "Volume",
    "Waypoint",
    "check_plan",
    "contains_segment",
    "hits_segment",
    "plan_problem",
]
