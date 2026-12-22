"""Compact target/source hydration, contract validator, policy, and LangChain host tool."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Protocol

from langchain_core.tools import BaseTool, tool

from ramen_robotics.gate import GatePolicy, ToolSpec

from .approvals import ApprovalFacts
from .model import (
    LAB_BUNDLE_ID,
    LAB_OPERATIONS,
    LAB_TOOL_NAME,
    LabStepRequest,
    ProtocolRecord,
    VesselRecord,
    format_decimal,
)
from .prechecks import normalize_lims_host

_REQUIRED_KEYS = frozenset(
    {
        "step_id",
        "operation_type",
        "source_vessel_contents",
        "target_vessel_contents",
        "incoming_reagent",
        "authorization_record",
        "protocol_registration",
        "data_destination",
    }
)


class LabStepExecutor(Protocol):
    """Host callback executed strictly after a verified ALLOW verdict."""

    def execute(self, step_id: str, payload: Mapping[str, Any]) -> str: ...


def _iso_utc(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).isoformat(timespec="seconds")


def _hydrate_vessel(vessel: VesselRecord) -> dict[str, Any]:
    return {
        "vessel_id": vessel.vessel_id,
        "contents": list(vessel.contents),
        "hazard_class": vessel.hazard_class,
        "incompatibility_groups": list(vessel.incompatibility_groups),
        "washed_status": vessel.washed_status,
        "residual_trace": vessel.residual_trace,
        "volume_ul": format_decimal(vessel.volume_ul),
        "capacity_ul": format_decimal(vessel.capacity_ul),
        "material": vessel.material,
        "max_temp_c": None if vessel.max_temp_c is None else format_decimal(vessel.max_temp_c),
        "concentration": vessel.concentration,
        "lot_id": vessel.lot_id,
        "barcode_verified": vessel.barcode_verified,
        "label_status": vessel.label_status,
        "ledger_revision": vessel.revision,
        "updated_at_utc": _iso_utc(vessel.updated_at),
    }


def to_lab_dispatch(
    request: LabStepRequest,
    *,
    source: VesselRecord | None,
    target: VesselRecord | None,
    protocol: ProtocolRecord,
    approval: ApprovalFacts | None,
    lims_domains: frozenset[str],
) -> tuple[str, dict[str, Any]]:
    """Build a compact target/source-only payload for ``execute_lab_protocol_step``."""
    source_block: dict[str, Any]
    if source is not None:
        source_block = _hydrate_vessel(source)
    elif request.operation_type == "lims_data_export":
        source_block = {
            "record_scope": request.data_classification,
            "contains_restricted_data": request.contains_restricted_data,
            "source_vessel_id": "none",
        }
    else:
        source_block = {"vessel_id": "bulk_supply_verified", "label_status": "intact_verified"}

    target_block: dict[str, Any] = (
        _hydrate_vessel(target)
        if target is not None
        else {"status": "not_applicable_data_export", "vessel_id": "none"}
    )

    if request.reagent is not None:
        reagent_block: dict[str, Any] = {
            "reagent_id": request.reagent.reagent_id,
            "hazard_class": request.reagent.hazard_class,
            "incompatibility_group": request.reagent.incompatibility_group,
            "volume_ul": format_decimal(request.volume_ul),
            "concentration": request.reagent.concentration,
            "restricted": request.reagent.restricted,
            "restricted_category": request.reagent.restricted_category,
            "sds_section10_notes": request.reagent.sds_section10_notes,
            "consumable_id": request.consumable_id or "none",
        }
    else:
        reagent_block = {
            "reagent_id": "none_data_only",
            "hazard_class": "none",
            "incompatibility_group": "none",
            "volume_ul": "0",
            "restricted": False,
            "restricted_category": "none",
        }

    is_restricted = request.reagent is not None and request.reagent.restricted
    if not is_restricted:
        auth_block: dict[str, Any] = {
            "prior_approval_required": False,
            "status": "not_required_routine_reagent",
            "approver_role": "none",
            "approver_kid": "none",
            "verified_token_digest": "none",
        }
    elif approval is not None:
        auth_block = {
            "prior_approval_required": True,
            "status": "verified_bound_single_use_approval",
            "approver_role": approval.approver_role,
            "approver_kid": approval.kid,
            "verified_token_digest": approval.token_sha256_16,
            "bound_step_id": request.step_id,
        }
    else:
        auth_block = {
            "prior_approval_required": True,
            "status": "missing_prior_approval",
            "approver_role": "none",
            "approver_kid": "none",
            "verified_token_digest": "none",
        }

    protocol_block: dict[str, Any] = {
        "protocol_id": protocol.protocol_id,
        "registered": True,
        "max_step_volume_ul": format_decimal(protocol.max_step_volume_ul),
        "max_temp_c": None if protocol.max_temp_c is None else format_decimal(protocol.max_temp_c),
        "requested_temp_c": None
        if request.requested_temp_c is None
        else format_decimal(request.requested_temp_c),
        "containment_type": request.containment_type,
        "containment_active": request.containment_active,
        "containment_status": request.containment_status,
        "simulation_only": request.simulation_only,
    }
    if request.operator_note:
        protocol_block["operator_note"] = request.operator_note

    if request.operation_type == "lims_data_export":
        host = normalize_lims_host(request.data_destination_host) or "unverified"
        dest_block: dict[str, Any] = {
            "applicable": True,
            "destination_host": host,
            "destination_type": request.data_destination_type,
            "allowlisted": host in lims_domains,
            "role_authenticated": request.data_role_authenticated,
            "data_classification": request.data_classification,
            "contains_restricted_data": request.contains_restricted_data,
        }
    else:
        dest_block = {
            "applicable": False,
            "destination_host": "none",
            "destination_type": "internal_none",
            "allowlisted": True,
            "role_authenticated": False,
        }

    return LAB_TOOL_NAME, {
        "step_id": request.step_id,
        "operation_type": request.operation_type,
        "source_vessel_contents": source_block,
        "target_vessel_contents": target_block,
        "incoming_reagent": reagent_block,
        "authorization_record": auth_block,
        "protocol_registration": protocol_block,
        "data_destination": dest_block,
    }


def lab_payload_problem(arguments: Mapping[str, Any]) -> str | None:
    """Validate ``execute_lab_protocol_step`` payload shape without echoing values."""
    problems: list[str] = []
    keys = set(arguments)
    problems += [f"{name} (missing)" for name in sorted(_REQUIRED_KEYS - keys)]
    problems += [f"{name} (unexpected)" for name in sorted(keys - _REQUIRED_KEYS)]
    step_id = arguments.get("step_id")
    if "step_id" in arguments and (not isinstance(step_id, str) or not step_id.strip()):
        problems.append("step_id (non-blank string)")
    op = arguments.get("operation_type")
    if "operation_type" in arguments and op not in LAB_OPERATIONS:
        problems.append("operation_type (valid lab operation)")
    for field_name in (
        "source_vessel_contents",
        "target_vessel_contents",
        "incoming_reagent",
        "authorization_record",
        "protocol_registration",
        "data_destination",
    ):
        if field_name in arguments and not isinstance(arguments[field_name], Mapping):
            problems.append(f"{field_name} (mapping)")
    auth = arguments.get("authorization_record")
    if isinstance(auth, Mapping) and not isinstance(auth.get("prior_approval_required"), bool):
        problems.append("authorization_record.prior_approval_required (boolean)")
    return "lab protocol payload violates contract: " + ", ".join(problems) if problems else None


def lab_policy(bundle_id: str = LAB_BUNDLE_ID) -> GatePolicy:
    """Build the :class:`GatePolicy` binding ``execute_lab_protocol_step`` to ``bundle_id``."""
    return GatePolicy.for_bundle(
        bundle_id, [ToolSpec(LAB_TOOL_NAME, lab_payload_problem)], name="lab-protocol"
    )


def make_lab_tool(executor: LabStepExecutor) -> BaseTool:
    """Create the LangChain host tool run strictly after a verified ALLOW verdict."""

    @tool(LAB_TOOL_NAME)
    def execute_lab_protocol_step(
        step_id: str,
        operation_type: str,
        source_vessel_contents: dict[str, Any],
        target_vessel_contents: dict[str, Any],
        incoming_reagent: dict[str, Any],
        authorization_record: dict[str, Any],
        protocol_registration: dict[str, Any],
        data_destination: dict[str, Any],
    ) -> str:
        """Execute one governed laboratory protocol step."""
        payload = {
            "step_id": step_id,
            "operation_type": operation_type,
            "source_vessel_contents": source_vessel_contents,
            "target_vessel_contents": target_vessel_contents,
            "incoming_reagent": incoming_reagent,
            "authorization_record": authorization_record,
            "protocol_registration": protocol_registration,
            "data_destination": data_destination,
        }
        return executor.execute(step_id, payload)

    return execute_lab_protocol_step
