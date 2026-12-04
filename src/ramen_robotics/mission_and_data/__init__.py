"""mission_and_data: mission gating and offline trajectory curation, independent of any platform.

Part A checks a mission plan locally (geofence, envelope, energy, telemetry, signed authority,
id reuse), then evaluates it through ``RoboticsGate`` and uploads it only on a verified ALLOW.
Part B screens episode datasets before training. RFC 0004 describes the design.
"""

from ramen_robotics.vla_guard.geometry import KeepOutBox, KeepOutSphere, Point

from .gate import MISSION_JOURNAL_SCHEMA, MissionAction, MissionDecision, MissionGate
from .geofence import Geofence, PrismVolume, RouteProblem, Volume, contains_segment, hits_segment
from .limits import DEFAULT_MAX_TELEMETRY_AGE_S, MissionGateConfig, PlatformLimits
from .model import Directive, MissionPlan, OperatingContext, PayloadSpec, PlatformSnapshot, Waypoint
from .payload import (
    MISSION_TOOL_NAME,
    input_bytes,
    make_upload_tool,
    mission_payload_problem,
    mission_policy,
    to_dispatch,
    trial_body_bytes,
    trial_eligible,
)
from .ports import PlanUploader, PlatformStateProvider, StaticPlatformStateProvider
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
    "MISSION_JOURNAL_SCHEMA",
    "MISSION_TOOL_NAME",
    "RECORDABLE_CODES",
    "REVIEW_CODES",
    "AuthorityFacts",
    "Directive",
    "Geofence",
    "KeepOutBox",
    "KeepOutSphere",
    "MissionAction",
    "MissionDecision",
    "MissionFinding",
    "MissionFindingCode",
    "MissionGate",
    "MissionGateConfig",
    "MissionPlan",
    "OperatingContext",
    "PayloadSpec",
    "PlanUploader",
    "PlatformLimits",
    "PlatformSnapshot",
    "PlatformStateProvider",
    "Point",
    "PrecheckResult",
    "PrismVolume",
    "RouteProblem",
    "StaticPlatformStateProvider",
    "Volume",
    "Waypoint",
    "check_plan",
    "contains_segment",
    "hits_segment",
    "input_bytes",
    "make_upload_tool",
    "mission_payload_problem",
    "mission_policy",
    "plan_problem",
    "to_dispatch",
    "trial_body_bytes",
    "trial_eligible",
]
