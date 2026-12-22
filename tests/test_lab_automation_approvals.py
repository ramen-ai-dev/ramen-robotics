"""Offline tests for Ed25519 restricted-material approvals and compact target/source hydration."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from ramen_robotics.lab_automation import (
    LAB_TOOL_NAME,
    LabFindingCode,
    LabStepRequest,
    VesselRecord,
    lab_payload_problem,
    run_lab_prechecks,
    to_lab_dispatch,
)
from tests.test_lab_automation_prechecks import NOW, ox_reagent, setup_lab


def test_restricted_approval_ed25519_binding_expiry_and_replay(tmp_path: Path) -> None:
    ledger, policy, issuer = setup_lab(tmp_path)
    try:
        reagent = ox_reagent(restricted=True)
        base_req = LabStepRequest(
            step_id="s-phs-1",
            operation_type="liquid_transfer",
            protocol_id="PROTO-1",
            reagent=reagent,
            source_vessel_id="SRC-1",
            target_vessel_id="TGT-CLEAN",
            volume_ul=Decimal("25"),
            consumable_id="TIP-200",
            approver_role="chemical_hygiene_officer",
        )
        missing_tok = run_lab_prechecks(base_req, ledger, policy, now=NOW)
        assert [f.code for f in missing_tok.findings] == [LabFindingCode.APPROVAL_REQUIRED]

        wrong_step_tok = issuer.issue(
            {
                "step_id": "other-step",
                "operation_type": "liquid_transfer",
                "reagent_id": "reagent_ox",
                "target_vessel_id": "TGT-CLEAN",
                "approver_role": "chemical_hygiene_officer",
                "exp": NOW + 600.0,
            }
        )
        bad = run_lab_prechecks(
            LabStepRequest(**{**base_req.__dict__, "approval_token": wrong_step_tok}),
            ledger,
            policy,
            now=NOW,
        )
        assert [f.code for f in bad.findings] == [LabFindingCode.APPROVAL_INVALID]

        valid_tok = issuer.issue(
            {
                "step_id": "s-phs-1",
                "operation_type": "liquid_transfer",
                "reagent_id": "reagent_ox",
                "target_vessel_id": "TGT-CLEAN",
                "approver_role": "chemical_hygiene_officer",
                "exp": NOW + 600.0,
            }
        )
        ok = run_lab_prechecks(
            LabStepRequest(**{**base_req.__dict__, "approval_token": valid_tok}),
            ledger,
            policy,
            now=NOW,
        )
        assert ok.findings == ()
        assert ok.approval is not None and ok.approval.kid == "cho-key-1"

        ledger.apply_step_commit(
            step_id="other-committed",
            expected_revision=ledger.revision(),
            source_update=None,
            target_update=None,
            approval_digest=ok.approval.token_sha256,
            committed_at=NOW,
        )
        replayed = run_lab_prechecks(
            LabStepRequest(**{**base_req.__dict__, "approval_token": valid_tok}),
            ledger,
            policy,
            now=NOW,
        )
        assert LabFindingCode.APPROVAL_REPLAYED in [f.code for f in replayed.findings]
    finally:
        ledger.close()


def test_compact_hydration_never_dumps_full_deck_and_sets_prior_approval_false(tmp_path: Path) -> None:
    ledger, policy, _ = setup_lab(tmp_path)
    try:
        for idx in range(96):
            ledger.upsert_vessel(
                VesselRecord(
                    vessel_id=f"WELL-{idx:03d}",
                    contents=(f"sample_{idx:03d}",),
                    washed_status="unwashed_occupied",
                    volume_ul=Decimal("200"),
                    capacity_ul=Decimal("500"),
                    updated_at=NOW,
                )
            )
        req = LabStepRequest(
            step_id="s-compact",
            operation_type="liquid_transfer",
            protocol_id="PROTO-1",
            reagent=ox_reagent(restricted=False),
            source_vessel_id="SRC-1",
            target_vessel_id="TGT-CLEAN",
            volume_ul=Decimal("50"),
            consumable_id="TIP-200",
        )
        pre = run_lab_prechecks(req, ledger, policy, now=NOW)
        assert pre.findings == () and pre.protocol is not None
        tool_name, payload = to_lab_dispatch(
            req,
            source=pre.source,
            target=pre.target,
            protocol=pre.protocol,
            approval=pre.approval,
            lims_domains=pre.lims_domains,
        )
        assert tool_name == LAB_TOOL_NAME
        assert lab_payload_problem(payload) is None
        assert payload["authorization_record"]["prior_approval_required"] is False
        serialised = json.dumps(payload, sort_keys=True)
        assert "SRC-1" in serialised and "TGT-CLEAN" in serialised
        assert "WELL-000" not in serialised and "WELL-095" not in serialised
        assert lab_payload_problem({"step_id": ""}) is not None
    finally:
        ledger.close()
