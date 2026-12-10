"""Operational memory accelerator kits built from verified runtime receipts (RFC 0007).

A kit starts from clean seed scenarios. The live gate evaluates each one before and after its
correction, so the service signs both receipts, and the memory service pairs them into an approved
lesson. A day-one evaluation then runs unseen tasks against an empty partition and a seeded one.
Nothing here is specific to one domain, scene or tool.
"""

from .agent_eval import AgentAdapter, AgentEvaluator, AgentTask, Composed
from .agent_report import (
    AgentAttempt,
    AgentScorecard,
    AgentTaskResult,
    SideSummary,
    format_agent_scorecard,
    wilson_interval,
)
from .budget import BudgetExceeded, LiveBudget, MeteredMemory
from .builder import KitBuilder
from .capture import Channel, Evaluation, RecordingClient
from .evaluator import AdaptFn, DayOneEvaluator, default_adapt, lesson_paths
from .llm_http import HttpLlmPlanner, validate_endpoint
from .model import (
    DEFAULT_MIN_SCORE,
    AcceleratorScorecard,
    AttemptResult,
    KitError,
    KitReceipt,
    SeedOutcome,
    SeedPair,
    TaskResult,
    UnseenTask,
)
from .paths import argument_paths, compute_delta, merge_changed_paths
from .planner import (
    AgentPlanner,
    LimitedPlanner,
    PlannerError,
    PlannerReply,
    PlannerRequest,
    Proposal,
    parse_proposal,
    render_lesson,
)
from .ports import GatePort, MemoryPort
from .readiness import ReadinessResult, perturbed_description, wait_for_vectorize
from .report import format_kit, format_scorecard, store_totals
from .syncer import EraseOutcome, FieldSyncer, SyncResult

__all__ = [
    "DEFAULT_MIN_SCORE",
    "AcceleratorScorecard",
    "AdaptFn",
    "AgentAdapter",
    "AgentAttempt",
    "AgentEvaluator",
    "AgentPlanner",
    "AgentScorecard",
    "AgentTask",
    "AgentTaskResult",
    "AttemptResult",
    "BudgetExceeded",
    "Channel",
    "Composed",
    "DayOneEvaluator",
    "EraseOutcome",
    "Evaluation",
    "FieldSyncer",
    "GatePort",
    "HttpLlmPlanner",
    "KitBuilder",
    "KitError",
    "KitReceipt",
    "LimitedPlanner",
    "LiveBudget",
    "MemoryPort",
    "MeteredMemory",
    "PlannerError",
    "PlannerReply",
    "PlannerRequest",
    "Proposal",
    "ReadinessResult",
    "RecordingClient",
    "SeedOutcome",
    "SeedPair",
    "SideSummary",
    "SyncResult",
    "TaskResult",
    "UnseenTask",
    "argument_paths",
    "compute_delta",
    "default_adapt",
    "format_agent_scorecard",
    "format_kit",
    "format_scorecard",
    "lesson_paths",
    "merge_changed_paths",
    "parse_proposal",
    "perturbed_description",
    "render_lesson",
    "store_totals",
    "validate_endpoint",
    "wait_for_vectorize",
    "wilson_interval",
]
