"""Thin trust and transport core: RoboticsGate, receipts, hold policy and audit trail.

The block candidate store and the scrubber are ramen foundry's (``ramen_foundry.core``); they are
re-exported here so modules and demos import everything gate related from one place.
"""

from ramen_foundry.core.block_store import (
    BlockObservation,
    BlockStore,
    BlockStoreError,
    RecordResult,
    scrub_for_storage,
)
from ramen_foundry.core.scrub import REDACTED, ScrubbingFilter, scrub
from ramen_foundry.core.sqlite_block_store import SqliteBlockStore

from .audit import AUDIT_SCHEMA, AuditTrail, verify_audit_file
from .cli import add_gate_arguments, describe_mode, open_gate
from .config import (
    ALLOW_CUSTOM_BASE_URL_ENV,
    CANONICAL_BASE_URLS,
    DEFAULT_BASE_URL,
    GateConfig,
    GateConfigError,
    resolve_base_url,
    resolve_config,
)
from .gate import GateDecision, GateUnavailableError, Outcome, RoboticsGate
from .hold import HoldSignal, ReleaseGuard
from .operating_context import OperatingContext
from .policy import GatePolicy, ToolSpec
from .receipts import evaluated_text, receipt_class, receipt_problem
from .scenarios import Scenario, ScenarioReport, ScenarioResult, format_report, run_scenarios

__all__ = [
    "ALLOW_CUSTOM_BASE_URL_ENV",
    "AUDIT_SCHEMA",
    "CANONICAL_BASE_URLS",
    "DEFAULT_BASE_URL",
    "REDACTED",
    "AuditTrail",
    "BlockObservation",
    "BlockStore",
    "BlockStoreError",
    "GateConfig",
    "GateConfigError",
    "GateDecision",
    "GatePolicy",
    "GateUnavailableError",
    "HoldSignal",
    "OperatingContext",
    "Outcome",
    "RecordResult",
    "ReleaseGuard",
    "RoboticsGate",
    "Scenario",
    "ScenarioReport",
    "ScenarioResult",
    "ScrubbingFilter",
    "SqliteBlockStore",
    "ToolSpec",
    "add_gate_arguments",
    "describe_mode",
    "evaluated_text",
    "format_report",
    "open_gate",
    "receipt_class",
    "receipt_problem",
    "resolve_base_url",
    "resolve_config",
    "run_scenarios",
    "scrub",
    "scrub_for_storage",
    "verify_audit_file",
]
