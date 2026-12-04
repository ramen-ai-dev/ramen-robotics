"""vla_guard: a dual-system guard for VLA action chunks, independent of any scene or industry.

System 2 (:class:`SkillGate`) decides one skill through ``RoboticsGate`` and mints a time-bounded
:class:`SkillEnvelope` only on a verified ALLOW. System 1 (:class:`ChunkFilter`) checks every action
chunk locally against that envelope, with no network call, and holds whenever no valid envelope is
active. RFC 0001 describes the design.
"""

from .chunk_filter import ChunkFilter, EnvelopeSlot, HoldSink
from .geometry import KeepOut, KeepOutBox, KeepOutSphere, Point
from .guard import VlaGuard
from .model import (
    DEFAULT_FRAME,
    ActionChunk,
    ChunkResult,
    GuardLimits,
    RobotState,
    SkillEnvelope,
    SkillProposal,
    TrackedObject,
    ViolationCode,
    chunk_from_arrays,
)
from .payload import HAZARD_OPERATOR_IN_ZONE, TOOL_NAME, skill_payload_problem, skill_policy, to_dispatch
from .ports import ProposalSource
from .reporting import HoldReporter
from .skill_gate import (
    EnvelopeInstaller,
    SkillDecision,
    SkillFinding,
    SkillFindingCode,
    SkillGate,
)

__all__ = [
    "DEFAULT_FRAME",
    "HAZARD_OPERATOR_IN_ZONE",
    "TOOL_NAME",
    "ActionChunk",
    "ChunkFilter",
    "ChunkResult",
    "EnvelopeInstaller",
    "EnvelopeSlot",
    "GuardLimits",
    "HoldReporter",
    "HoldSink",
    "KeepOut",
    "KeepOutBox",
    "KeepOutSphere",
    "Point",
    "ProposalSource",
    "RobotState",
    "SkillDecision",
    "SkillEnvelope",
    "SkillFinding",
    "SkillFindingCode",
    "SkillGate",
    "SkillProposal",
    "TrackedObject",
    "ViolationCode",
    "VlaGuard",
    "chunk_from_arrays",
    "skill_payload_problem",
    "skill_policy",
    "to_dispatch",
]
