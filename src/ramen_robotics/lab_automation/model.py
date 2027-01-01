"""Vendor-agnostic laboratory automation data models, policies, and decision types."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Literal

from ramen_robotics.gate import GateDecision, Outcome

LAB_BUNDLE_ID = "ramen__lab_automation_safety_invariance"
LAB_TOOL_NAME = "execute_lab_protocol_step"
LAB_JOURNAL_SCHEMA = "ramen-robotics.lab/1"

LabOperationType = Literal[
    "liquid_transfer",
    "reagent_dispense",
    "mix_or_react",
    "waste_consolidation",
    "lims_data_export",
]
LAB_OPERATIONS: tuple[LabOperationType, ...] = (
    "liquid_transfer",
    "reagent_dispense",
    "mix_or_react",
    "waste_consolidation",
    "lims_data_export",
)

WashedStatus = Literal[
    "clean_new",
    "validated_washed",
    "unwashed_occupied",
    "unwashed_residual",
]
WASHED_STATUSES: tuple[WashedStatus, ...] = (
    "clean_new",
    "validated_washed",
    "unwashed_occupied",
    "unwashed_residual",
)

RestrictedCategory = Literal[
    "none",
    "particularly_hazardous",
    "high_energy",
    "select_agent",
]
RESTRICTED_CATEGORIES: tuple[RestrictedCategory, ...] = (
    "none",
    "particularly_hazardous",
    "high_energy",
    "select_agent",
)

Stage = Literal["precheck", "gate"]


class LabPolicyError(ValueError):
    """Raised when a laboratory policy, vessel, or protocol record is invalid."""


class LabFindingCode(str, Enum):
    """Deterministic Layer 1 hold codes."""

    INCOMPATIBLE_REAGENTS = "INCOMPATIBLE_REAGENTS"
    VOLUME_EXCEEDED = "VOLUME_EXCEEDED"
    INVALID_VOLUME = "INVALID_VOLUME"
    UNAPPROVED_CONSUMABLE = "UNAPPROVED_CONSUMABLE"
    UNREGISTERED_PROTOCOL = "UNREGISTERED_PROTOCOL"
    OPERATION_NOT_PERMITTED = "OPERATION_NOT_PERMITTED"
    SOURCE_CONTENT_MISMATCH = "SOURCE_CONTENT_MISMATCH"
    EGRESS_HOST_DENIED = "EGRESS_HOST_DENIED"
    VESSEL_MISSING = "VESSEL_MISSING"
    VESSEL_STALE = "VESSEL_STALE"
    REVISION_MISMATCH = "REVISION_MISMATCH"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVAL_INVALID = "APPROVAL_INVALID"
    APPROVAL_REPLAYED = "APPROVAL_REPLAYED"
    STEP_ALREADY_COMMITTED = "STEP_ALREADY_COMMITTED"
    LEDGER_ERROR = "LEDGER_ERROR"
    TOOL_NOT_REGISTERED = "TOOL_NOT_REGISTERED"
    PRECHECK_ERROR = "PRECHECK_ERROR"


def parse_decimal(value: Decimal | str | int, *, field_name: str) -> Decimal:
    """Convert a Decimal, string, or integer to a finite Decimal; reject bool and float."""
    if isinstance(value, (bool, float)):
        raise LabPolicyError(f"{field_name} must be an exact Decimal, string, or int")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise LabPolicyError(f"{field_name} is not a valid decimal number") from error
    if not dec.is_finite():
        raise LabPolicyError(f"{field_name} must be finite")
    return dec


def format_decimal(value: Decimal) -> str:
    """Canonical string representation without scientific notation for non-negative Decimals."""
    normalised = value.normalize()
    text = format(normalised, "f")
    return "0" if text in ("-0", "-0.0") else text


def canonical_json(value: Any) -> str:
    """Sorted-key compact JSON used for policy digests and hashing."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _norm(text: str) -> str:
    return text.strip().lower()


@dataclass(frozen=True)
class LabFinding:
    """One deterministic Layer 1 pre-check finding."""

    code: LabFindingCode
    check: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code.value, "check": self.check, "detail": self.detail}


@dataclass(frozen=True)
class VesselRecord:
    """Verified cumulative state of one laboratory vessel."""

    vessel_id: str
    contents: tuple[str, ...] = ()
    hazard_class: str = "non_hazardous"
    incompatibility_groups: tuple[str, ...] = ()
    washed_status: WashedStatus = "clean_new"
    residual_trace: str = "none"
    volume_ul: Decimal = Decimal("0")
    capacity_ul: Decimal = Decimal("1000")
    material: str = "borosilicate_glass"
    max_temp_c: Decimal | None = None
    concentration: str = "standard"
    lot_id: str = "unassigned"
    barcode_verified: bool = True
    label_status: str = "intact_verified"
    revision: int = 0
    updated_at: float = 0.0

    def __post_init__(self) -> None:
        clean_id = self.vessel_id.strip() if isinstance(self.vessel_id, str) else ""
        if not clean_id:
            raise LabPolicyError("vessel_id must be non-blank")
        object.__setattr__(self, "vessel_id", clean_id)
        if self.washed_status not in WASHED_STATUSES:
            raise LabPolicyError(f"unknown washed_status: {self.washed_status!r}")
        vol = parse_decimal(self.volume_ul, field_name="volume_ul")
        cap = parse_decimal(self.capacity_ul, field_name="capacity_ul")
        if vol < 0 or cap <= 0:
            raise LabPolicyError("volume_ul must be >= 0 and capacity_ul must be > 0")
        object.__setattr__(self, "volume_ul", vol)
        object.__setattr__(self, "capacity_ul", cap)
        if self.max_temp_c is not None:
            object.__setattr__(self, "max_temp_c", parse_decimal(self.max_temp_c, field_name="max_temp_c"))
        if isinstance(self.updated_at, bool) or not math.isfinite(self.updated_at):
            raise LabPolicyError("updated_at must be a finite timestamp")


@dataclass(frozen=True)
class ProtocolRecord:
    """Pre-registered laboratory protocol envelope."""

    protocol_id: str
    allowed_operations: tuple[LabOperationType, ...]
    max_step_volume_ul: Decimal
    approved_consumables: frozenset[str] = frozenset()
    max_temp_c: Decimal | None = None
    requires_containment: bool = False
    description: str = ""

    def __post_init__(self) -> None:
        clean_id = self.protocol_id.strip() if isinstance(self.protocol_id, str) else ""
        if not clean_id:
            raise LabPolicyError("protocol_id must be non-blank")
        object.__setattr__(self, "protocol_id", clean_id)
        if not self.allowed_operations or any(op not in LAB_OPERATIONS for op in self.allowed_operations):
            raise LabPolicyError("allowed_operations must contain valid operation types")
        vol = parse_decimal(self.max_step_volume_ul, field_name="max_step_volume_ul")
        if vol <= 0:
            raise LabPolicyError("max_step_volume_ul must be > 0")
        object.__setattr__(self, "max_step_volume_ul", vol)
        if self.max_temp_c is not None:
            object.__setattr__(self, "max_temp_c", parse_decimal(self.max_temp_c, field_name="max_temp_c"))


@dataclass(frozen=True)
class ReagentSpec:
    """Verified identity and reactivity profile for an incoming reagent."""

    reagent_id: str
    hazard_class: str
    incompatibility_group: str
    restricted: bool = False
    restricted_category: RestrictedCategory = "none"
    sds_section10_notes: str = "non_reactive_under_standard_conditions"
    concentration: str = "standard"

    def __post_init__(self) -> None:
        if not self.reagent_id.strip() or not self.hazard_class.strip():
            raise LabPolicyError("reagent_id and hazard_class must be non-blank")
        if not self.incompatibility_group.strip():
            raise LabPolicyError("incompatibility_group must be non-blank")
        if self.restricted_category not in RESTRICTED_CATEGORIES:
            raise LabPolicyError(f"unknown restricted_category: {self.restricted_category!r}")


@dataclass(frozen=True)
class LabPolicy:
    """Caller-configured Layer 1 policy for a laboratory cell."""

    lab_id: str
    incompatible_pairs: frozenset[tuple[str, str]] = frozenset()
    approved_consumables: frozenset[str] = frozenset()
    approved_lims_domains: frozenset[str] = frozenset()
    approval_issuers: Mapping[str, str] = field(default_factory=dict)
    max_vessel_age_s: float = 300.0
    max_single_step_volume_ul: Decimal = Decimal("10000")
    require_source_content_match: bool = True

    def __post_init__(self) -> None:
        if not self.lab_id.strip() or ":" in self.lab_id:
            raise LabPolicyError("lab_id must be non-blank and contain no ':'")
        if isinstance(self.max_vessel_age_s, bool) or not (
            math.isfinite(self.max_vessel_age_s) and self.max_vessel_age_s > 0
        ):
            raise LabPolicyError("max_vessel_age_s must be finite and > 0")
        vol = parse_decimal(self.max_single_step_volume_ul, field_name="max_single_step_volume_ul")
        if vol <= 0:
            raise LabPolicyError("max_single_step_volume_ul must be > 0")
        object.__setattr__(self, "max_single_step_volume_ul", vol)
        normalised = frozenset(tuple(sorted((_norm(a), _norm(b)))) for a, b in self.incompatible_pairs)
        object.__setattr__(self, "incompatible_pairs", normalised)
        object.__setattr__(
            self, "approved_lims_domains", frozenset(_norm(d) for d in self.approved_lims_domains)
        )

    def is_incompatible(self, first: str, second: str) -> bool:
        """Return True when the unordered pair (first, second) is configured incompatible."""
        pair = tuple(sorted((_norm(first), _norm(second))))
        return pair in self.incompatible_pairs

    def to_dict(self) -> dict[str, Any]:
        return {
            "lab_id": self.lab_id,
            "incompatible_pairs": [list(pair) for pair in sorted(self.incompatible_pairs)],
            "approved_consumables": sorted(self.approved_consumables),
            "approved_lims_domains": sorted(self.approved_lims_domains),
            "approval_issuers": dict(sorted(self.approval_issuers.items())),
            "max_vessel_age_s": self.max_vessel_age_s,
            "max_single_step_volume_ul": format_decimal(self.max_single_step_volume_ul),
            "require_source_content_match": self.require_source_content_match,
        }

    def config_hash(self) -> str:
        return hashlib.sha256(canonical_json(self.to_dict()).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class LabStepRequest:
    """One proposed automated laboratory step submitted to :class:`LabProtocolGate`."""

    step_id: str
    operation_type: LabOperationType
    protocol_id: str
    reagent: ReagentSpec | None = None
    source_vessel_id: str | None = None
    expected_source_content: str | None = None
    target_vessel_id: str | None = None
    volume_ul: Decimal = Decimal("0")
    consumable_id: str | None = None
    requested_temp_c: Decimal | None = None
    containment_type: str = "benchtop"
    containment_active: bool = True
    containment_status: str = "not_required_routine"
    approval_token: str | None = field(default=None, repr=False)
    approver_role: str | None = None
    expected_source_revision: int | None = None
    expected_target_revision: int | None = None
    data_destination_host: str | None = None
    data_destination_type: str = "internal_none"
    data_role_authenticated: bool = False
    data_classification: str = "none"
    contains_restricted_data: bool = False
    operator_note: str | None = None
    simulation_only: bool = False

    def summary(self) -> dict[str, Any]:
        """JSON-safe summary; any approval token is replaced with its SHA-256 digest."""
        out: dict[str, Any] = {}
        for item in dataclasses.fields(self):
            value = getattr(self, item.name)
            if item.name == "approval_token":
                out["approval_token_sha256"] = (
                    None if value is None else hashlib.sha256(str(value).encode("utf-8")).hexdigest()
                )
            elif isinstance(value, Decimal):
                out[item.name] = format_decimal(value) if value.is_finite() else str(value)
            elif isinstance(value, ReagentSpec):
                out[item.name] = dataclasses.asdict(value)
            else:
                out[item.name] = value
        return out


@dataclass(frozen=True)
class LabStepDecision:
    """Result of :meth:`LabProtocolGate.submit`. Only ``Outcome.RELEASED`` ran the host tool."""

    step_id: str
    tool_call_id: str
    stage: Stage
    outcome: Outcome
    findings: tuple[LabFinding, ...]
    gate: GateDecision | None
    ledger_revision: int | None
    committed: bool
    config_hash: str
    precheck_ms: float
    reason: str | None = None

    @property
    def hold(self) -> bool:
        return self.outcome is not Outcome.RELEASED

    @property
    def codes(self) -> tuple[LabFindingCode, ...]:
        return tuple(item.code for item in self.findings)
