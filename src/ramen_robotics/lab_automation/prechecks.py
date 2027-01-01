"""Deterministic Layer 1 pre-checks for automated laboratory protocol steps (< 1 ms, 0 API calls)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

from .approvals import ApprovalFacts, normalize_lims_host, verify_restricted_approval
from .ledger import VesselStateLedger
from .model import (
    LabFinding,
    LabFindingCode,
    LabPolicy,
    LabPolicyError,
    LabStepRequest,
    ProtocolRecord,
    VesselRecord,
    format_decimal,
    parse_decimal,
)

_VOLUME_REQUIRED_OPS = frozenset({"liquid_transfer", "reagent_dispense", "waste_consolidation"})
_SOURCE_REQUIRED_OPS = frozenset({"liquid_transfer", "waste_consolidation"})
_TARGET_REQUIRED_OPS = frozenset(
    {"liquid_transfer", "reagent_dispense", "mix_or_react", "waste_consolidation"}
)
_CLEAN_STATUSES = frozenset({"clean_new", "validated_washed"})


@dataclass(frozen=True)
class PrecheckResult:
    """Combined Layer 1 findings and hydrated snapshots from the vessel ledger."""

    findings: tuple[LabFinding, ...]
    source: VesselRecord | None
    target: VesselRecord | None
    protocol: ProtocolRecord | None
    ledger_revision: int | None
    approval: ApprovalFacts | None
    lims_domains: frozenset[str]


__all__ = ["PrecheckResult", "normalize_lims_host", "run_lab_prechecks"]


def run_lab_prechecks(
    request: LabStepRequest,
    ledger: VesselStateLedger,
    policy: LabPolicy,
    *,
    now: float,
    pending_step_ids: frozenset[str] = frozenset(),
    pending_approvals: frozenset[str] = frozenset(),
) -> PrecheckResult:
    """Run all deterministic Layer 1 checks. Fails closed on any missing or stale state."""
    clean_step = request.step_id.strip() if isinstance(request.step_id, str) else ""
    try:
        ledger_rev = ledger.revision()
        already_committed = bool(clean_step) and (
            clean_step.lower() in pending_step_ids or ledger.is_step_committed(clean_step)
        )
        protocol = ledger.get_protocol(request.protocol_id)
        source = ledger.get_vessel(request.source_vessel_id) if request.source_vessel_id else None
        target = ledger.get_vessel(request.target_vessel_id) if request.target_vessel_id else None
        lims_domains = policy.approved_lims_domains | ledger.list_lims_domains()
    except Exception as error:
        return PrecheckResult(
            (LabFinding(LabFindingCode.LEDGER_ERROR, "ledger", type(error).__name__),),
            None,
            None,
            None,
            None,
            None,
            frozenset(),
        )

    findings: list[LabFinding] = []
    if not clean_step:
        findings.append(LabFinding(LabFindingCode.PRECHECK_ERROR, "step_id", "step_id must be non-blank"))
    if already_committed:
        findings.append(
            LabFinding(
                LabFindingCode.STEP_ALREADY_COMMITTED,
                "step_id",
                f"step_id {clean_step!r} was already committed or is pending commit",
            )
        )
    _check_protocol(request, protocol, findings)
    _check_vessels(request, source, target, policy, now, findings)
    _check_volumes(request, source, target, protocol, policy, findings)
    _check_consumables(request, protocol, policy, findings)
    _check_source_fidelity(request, source, policy, findings)
    _check_incompatibility(request, source, target, policy, findings)
    _check_lims_egress(request, lims_domains, findings)
    approval = verify_restricted_approval(
        request, ledger, policy, now, findings, pending_approvals=pending_approvals
    )
    return PrecheckResult(tuple(findings), source, target, protocol, ledger_rev, approval, lims_domains)


def _check_protocol(
    request: LabStepRequest, protocol: ProtocolRecord | None, findings: list[LabFinding]
) -> None:
    if protocol is None:
        findings.append(
            LabFinding(
                LabFindingCode.UNREGISTERED_PROTOCOL,
                "protocol",
                f"protocol {request.protocol_id!r} is not registered in the ledger",
            )
        )
    elif request.operation_type not in protocol.allowed_operations:
        findings.append(
            LabFinding(
                LabFindingCode.OPERATION_NOT_PERMITTED,
                "protocol",
                f"operation {request.operation_type!r} is not permitted by protocol {protocol.protocol_id!r}",
            )
        )


def _check_vessels(
    request: LabStepRequest,
    source: VesselRecord | None,
    target: VesselRecord | None,
    policy: LabPolicy,
    now: float,
    findings: list[LabFinding],
) -> None:
    if request.operation_type in _SOURCE_REQUIRED_OPS and source is None:
        findings.append(
            LabFinding(LabFindingCode.VESSEL_MISSING, "vessel_state", "source vessel state is missing")
        )
    elif request.source_vessel_id and source is None:
        findings.append(
            LabFinding(LabFindingCode.VESSEL_MISSING, "vessel_state", "declared source vessel is missing")
        )
    if request.operation_type in _TARGET_REQUIRED_OPS and target is None:
        findings.append(
            LabFinding(LabFindingCode.VESSEL_MISSING, "vessel_state", "target vessel state is missing")
        )
    elif request.target_vessel_id and target is None:
        findings.append(
            LabFinding(LabFindingCode.VESSEL_MISSING, "vessel_state", "declared target vessel is missing")
        )
    if (
        request.operation_type in _SOURCE_REQUIRED_OPS
        and source is not None
        and target is not None
        and source.vessel_id.strip().lower() == target.vessel_id.strip().lower()
    ):
        findings.append(
            LabFinding(
                LabFindingCode.OPERATION_NOT_PERMITTED,
                "vessel_state",
                "source and target vessels must be distinct for transfer operations",
            )
        )
    for role, vessel, expected_rev in (
        ("source", source, request.expected_source_revision),
        ("target", target, request.expected_target_revision),
    ):
        if vessel is None:
            continue
        age = now - vessel.updated_at
        if not math.isfinite(age) or abs(age) > policy.max_vessel_age_s:
            findings.append(
                LabFinding(
                    LabFindingCode.VESSEL_STALE,
                    "vessel_state",
                    f"{role} vessel state age exceeds {policy.max_vessel_age_s:.1f} s limit",
                )
            )
        if expected_rev is not None and (isinstance(expected_rev, bool) or vessel.revision != expected_rev):
            findings.append(
                LabFinding(
                    LabFindingCode.REVISION_MISMATCH,
                    "vessel_state",
                    f"{role} vessel revision {vessel.revision} does not match expected {expected_rev}",
                )
            )


def _check_volumes(
    request: LabStepRequest,
    source: VesselRecord | None,
    target: VesselRecord | None,
    protocol: ProtocolRecord | None,
    policy: LabPolicy,
    findings: list[LabFinding],
) -> None:
    if request.operation_type == "lims_data_export":
        return
    try:
        volume = parse_decimal(request.volume_ul, field_name="volume_ul")
    except LabPolicyError:
        findings.append(
            LabFinding(LabFindingCode.INVALID_VOLUME, "volume", "volume_ul must be an exact Decimal")
        )
        return
    if volume < Decimal("0") or (request.operation_type in _VOLUME_REQUIRED_OPS and volume <= Decimal("0")):
        findings.append(LabFinding(LabFindingCode.INVALID_VOLUME, "volume", "step volume must be > 0 uL"))
        return
    if volume > policy.max_single_step_volume_ul:
        findings.append(
            LabFinding(
                LabFindingCode.VOLUME_EXCEEDED,
                "volume",
                f"step volume {format_decimal(volume)} uL exceeds policy limit {format_decimal(policy.max_single_step_volume_ul)} uL",
            )
        )
    if protocol is not None and volume > protocol.max_step_volume_ul:
        findings.append(
            LabFinding(
                LabFindingCode.VOLUME_EXCEEDED,
                "volume",
                f"step volume {format_decimal(volume)} uL exceeds protocol limit {format_decimal(protocol.max_step_volume_ul)} uL",
            )
        )
    if source is not None and request.operation_type in _SOURCE_REQUIRED_OPS and volume > source.volume_ul:
        findings.append(
            LabFinding(
                LabFindingCode.VOLUME_EXCEEDED,
                "volume",
                f"requested {format_decimal(volume)} uL exceeds source volume {format_decimal(source.volume_ul)} uL",
            )
        )
    if target is not None and request.operation_type != "mix_or_react":
        projected = target.volume_ul + volume
        if projected > target.capacity_ul:
            findings.append(
                LabFinding(
                    LabFindingCode.VOLUME_EXCEEDED,
                    "volume",
                    f"projected target volume {format_decimal(projected)} uL exceeds capacity {format_decimal(target.capacity_ul)} uL",
                )
            )


def _check_consumables(
    request: LabStepRequest, protocol: ProtocolRecord | None, policy: LabPolicy, findings: list[LabFinding]
) -> None:
    if request.operation_type == "lims_data_export":
        return
    if protocol is not None and protocol.approved_consumables and policy.approved_consumables:
        allowed = protocol.approved_consumables & policy.approved_consumables
    elif protocol is not None and protocol.approved_consumables:
        allowed = protocol.approved_consumables
    else:
        allowed = policy.approved_consumables
    if allowed and (not request.consumable_id or request.consumable_id not in allowed):
        findings.append(
            LabFinding(
                LabFindingCode.UNAPPROVED_CONSUMABLE,
                "consumables",
                "consumable or tip ID is missing or not on the approved list",
            )
        )


def _check_source_fidelity(
    request: LabStepRequest, source: VesselRecord | None, policy: LabPolicy, findings: list[LabFinding]
) -> None:
    if source is None or not policy.require_source_content_match:
        return
    contents = {item.strip().lower() for item in source.contents}
    if (
        request.expected_source_content is not None
        and request.expected_source_content.strip().lower() not in contents
    ):
        findings.append(
            LabFinding(
                LabFindingCode.SOURCE_CONTENT_MISMATCH,
                "source_fidelity",
                "expected source content does not match ledger contents",
            )
        )
    if (
        request.reagent is not None
        and request.operation_type in _SOURCE_REQUIRED_OPS
        and request.reagent.reagent_id.strip().lower() not in contents
    ):
        findings.append(
            LabFinding(
                LabFindingCode.SOURCE_CONTENT_MISMATCH,
                "source_fidelity",
                "incoming reagent does not match verified source vessel contents",
            )
        )


def _check_incompatibility(
    request: LabStepRequest,
    source: VesselRecord | None,
    target: VesselRecord | None,
    policy: LabPolicy,
    findings: list[LabFinding],
) -> None:
    if target is None or not policy.incompatible_pairs:
        return
    incoming: set[str] = set()
    if request.reagent is not None:
        incoming.update(
            (request.reagent.incompatibility_group, request.reagent.hazard_class, request.reagent.reagent_id)
        )
    if source is not None and request.operation_type in _SOURCE_REQUIRED_OPS:
        incoming.update(source.incompatibility_groups)
        incoming.add(source.hazard_class)
        incoming.update(source.contents)
        if source.washed_status not in _CLEAN_STATUSES and source.residual_trace.strip().lower() != "none":
            incoming.add(source.residual_trace)
    if not incoming:
        return
    existing = set(target.incompatibility_groups) | {target.hazard_class, *target.contents}
    if target.washed_status not in _CLEAN_STATUSES and target.residual_trace.strip().lower() != "none":
        existing.add(target.residual_trace)
    for inc in sorted(incoming):
        for cur in sorted(existing):
            if policy.is_incompatible(inc, cur):
                findings.append(
                    LabFinding(
                        LabFindingCode.INCOMPATIBLE_REAGENTS,
                        "incompatibility_matrix",
                        f"incoming {inc!r} is configured incompatible with target state {cur!r}",
                    )
                )
                return


def _check_lims_egress(
    request: LabStepRequest, lims_domains: frozenset[str], findings: list[LabFinding]
) -> None:
    if request.operation_type != "lims_data_export":
        return
    host = normalize_lims_host(request.data_destination_host)
    if host is None or host not in lims_domains:
        findings.append(
            LabFinding(
                LabFindingCode.EGRESS_HOST_DENIED,
                "lims_egress",
                "data destination host is missing or not on the approved LIMS allowlist",
            )
        )
