"""Operational memory accelerator kits built from verified runtime receipts (RFC 0007).

A kit starts from clean seed scenarios. The live gate evaluates each one before and after its
correction, so the service signs both receipts, and the memory service pairs them into an approved
lesson. A day-one evaluation then runs unseen tasks against an empty partition and a seeded one.
Nothing here is specific to one domain, scene or tool.
"""

from .budget import BudgetExceeded, LiveBudget, MeteredMemory
from .builder import KitBuilder
from .capture import Channel, Evaluation, RecordingClient
from .evaluator import AdaptFn, DayOneEvaluator, default_adapt, lesson_paths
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
from .ports import GatePort, MemoryPort
from .readiness import ReadinessResult, perturbed_description, wait_for_vectorize
from .report import format_kit, format_scorecard, store_totals
from .syncer import EraseOutcome, FieldSyncer, SyncResult

__all__ = [
    "DEFAULT_MIN_SCORE",
    "AcceleratorScorecard",
    "AdaptFn",
    "AttemptResult",
    "BudgetExceeded",
    "Channel",
    "DayOneEvaluator",
    "EraseOutcome",
    "Evaluation",
    "FieldSyncer",
    "GatePort",
    "KitBuilder",
    "KitError",
    "KitReceipt",
    "LiveBudget",
    "MemoryPort",
    "MeteredMemory",
    "ReadinessResult",
    "RecordingClient",
    "SeedOutcome",
    "SeedPair",
    "SyncResult",
    "TaskResult",
    "UnseenTask",
    "argument_paths",
    "compute_delta",
    "default_adapt",
    "format_kit",
    "format_scorecard",
    "lesson_paths",
    "merge_changed_paths",
    "perturbed_description",
    "store_totals",
    "wait_for_vectorize",
]
