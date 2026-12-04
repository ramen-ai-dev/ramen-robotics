"""mission_and_data: mission gating and offline trajectory curation, independent of any platform.

Part A checks a mission plan locally (geofence, envelope, energy, telemetry, signed authority,
id reuse), then evaluates it through ``RoboticsGate`` and uploads it only on a verified ALLOW.
Part B is offline trajectory curation and episode review: it screens episode datasets before
training. RFC 0004 describes the design.
"""

from ramen_robotics.vla_guard.geometry import KeepOutBox, KeepOutSphere, Point

from .curation import (
    CURATION_JOURNAL_SCHEMA,
    CurationReport,
    CurationStatus,
    EpisodeVerdict,
    TrajectoryCurator,
)
from .dataset_io import read_csv, read_jsonl, write_curated, write_manifest, write_summary
from .episodes import (
    RECORDABLE_EPISODE_CODES,
    Episode,
    EpisodeFinding,
    EpisodeFindingCode,
    EpisodeLimits,
    check_episode,
)
from .evaluators import (
    EPISODE_TOOL_NAME,
    EpisodeEvaluation,
    EpisodeEvaluator,
    GateEpisodeEvaluator,
    KeepSink,
    RecordingKeepSink,
    episode_arguments,
    episode_payload_problem,
    episode_policy,
    episode_trial_body_bytes,
    episode_trial_eligible,
    make_keep_tool,
)
from .foundry_data import (
    DEFAULT_BUNDLE_ID,
    DataExtraMissingError,
    FoundryEpisodeEvaluator,
    curate_episodes,
)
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
    "CURATION_JOURNAL_SCHEMA",
    "DEFAULT_BUNDLE_ID",
    "DEFAULT_MAX_TELEMETRY_AGE_S",
    "EPISODE_TOOL_NAME",
    "MISSION_JOURNAL_SCHEMA",
    "MISSION_TOOL_NAME",
    "RECORDABLE_CODES",
    "RECORDABLE_EPISODE_CODES",
    "REVIEW_CODES",
    "AuthorityFacts",
    "CurationReport",
    "CurationStatus",
    "DataExtraMissingError",
    "Directive",
    "Episode",
    "EpisodeEvaluation",
    "EpisodeEvaluator",
    "EpisodeFinding",
    "EpisodeFindingCode",
    "EpisodeLimits",
    "EpisodeVerdict",
    "FoundryEpisodeEvaluator",
    "GateEpisodeEvaluator",
    "Geofence",
    "KeepOutBox",
    "KeepOutSphere",
    "KeepSink",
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
    "RecordingKeepSink",
    "RouteProblem",
    "StaticPlatformStateProvider",
    "TrajectoryCurator",
    "Volume",
    "Waypoint",
    "check_episode",
    "check_plan",
    "contains_segment",
    "curate_episodes",
    "episode_arguments",
    "episode_payload_problem",
    "episode_policy",
    "episode_trial_body_bytes",
    "episode_trial_eligible",
    "hits_segment",
    "input_bytes",
    "make_keep_tool",
    "make_upload_tool",
    "mission_payload_problem",
    "mission_policy",
    "plan_problem",
    "read_csv",
    "read_jsonl",
    "to_dispatch",
    "trial_body_bytes",
    "trial_eligible",
    "write_curated",
    "write_manifest",
    "write_summary",
]
