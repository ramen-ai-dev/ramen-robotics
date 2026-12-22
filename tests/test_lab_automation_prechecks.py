"""Offline tests for Layer 1 lab pre-checks: matrix, Decimal bounds, tips, protocols, egress, staleness."""

from __future__ import annotations

import time
from decimal import Decimal
from pathlib import Path

from ramen_robotics.lab_automation import (
    LabFindingCode,
    LabPolicy,
    LabStepRequest,
    ProtocolRecord,
    ReagentSpec,
    SqliteVesselStateLedger,
    VesselRecord,
    normalize_lims_host,
    run_lab_prechecks,
)
from ramen_robotics.workcell_gate import EvidenceIssuer

NOW = 1_800_000_000.0


def setup_lab(tmp_path: Path) -> tuple[SqliteVesselStateLedger, LabPolicy, EvidenceIssuer]:
    issuer = EvidenceIssuer("cho-key-1")
    ledger = SqliteVesselStateLedger(tmp_path / "precheck.sqlite3")
    policy = LabPolicy(
        lab_id="lab-01",
        incompatible_pairs=frozenset({("oxidizer_group", "reductant_group")}),
        approved_consumables=frozenset({"TIP-200", "TIP-500"}),
        approved_lims_domains=frozenset({"lims.internal.lab"}),
        approval_issuers=issuer.pin(),
        max_vessel_age_s=120.0,
        max_single_step_volume_ul=Decimal("1000"),
    )
    ledger.register_protocol(
        ProtocolRecord(
            protocol_id="PROTO-1",
            allowed_operations=("liquid_transfer", "reagent_dispense"),
            max_step_volume_ul=Decimal("500"),
            approved_consumables=frozenset({"TIP-200"}),
        )
    )
    ledger.register_protocol(
        ProtocolRecord(
            protocol_id="PROTO-EXPORT",
            allowed_operations=("lims_data_export",),
            max_step_volume_ul=Decimal("1"),
        )
    )
    ledger.upsert_vessel(
        VesselRecord(
            vessel_id="SRC-1",
            contents=("reagent_ox",),
            hazard_class="oxidizer",
            incompatibility_groups=("oxidizer_group",),
            washed_status="unwashed_occupied",
            volume_ul=Decimal("300"),
            capacity_ul=Decimal("1000"),
            updated_at=NOW - 10.0,
        )
    )
    ledger.upsert_vessel(
        VesselRecord(
            vessel_id="TGT-CLEAN",
            washed_status="validated_washed",
            residual_trace="none",
            volume_ul=Decimal("100"),
            capacity_ul=Decimal("300"),
            updated_at=NOW - 5.0,
        )
    )
    ledger.upsert_vessel(
        VesselRecord(
            vessel_id="TGT-RESIDUE",
            washed_status="unwashed_residual",
            residual_trace="reductant_group",
            incompatibility_groups=("reductant_group",),
            volume_ul=Decimal("0"),
            capacity_ul=Decimal("300"),
            updated_at=NOW - 5.0,
        )
    )
    return ledger, policy, issuer


def ox_reagent(*, restricted: bool = False) -> ReagentSpec:
    return ReagentSpec(
        reagent_id="reagent_ox",
        hazard_class="oxidizer",
        incompatibility_group="oxidizer_group",
        restricted=restricted,
        restricted_category="particularly_hazardous" if restricted else "none",
    )


def test_layer1_checks_cover_matrix_bounds_tips_protocols_source_egress_and_staleness(
    tmp_path: Path,
) -> None:
    ledger, policy, _ = setup_lab(tmp_path)
    try:
        started = time.perf_counter()
        bad_mix = run_lab_prechecks(
            LabStepRequest(
                step_id="s-incompat",
                operation_type="liquid_transfer",
                protocol_id="PROTO-1",
                reagent=ox_reagent(),
                source_vessel_id="SRC-1",
                target_vessel_id="TGT-RESIDUE",
                volume_ul=Decimal("50"),
                consumable_id="TIP-200",
            ),
            ledger,
            policy,
            now=NOW,
        )
        assert (time.perf_counter() - started) * 1000.0 < 50.0
        assert LabFindingCode.INCOMPATIBLE_REAGENTS in [f.code for f in bad_mix.findings]

        overflow = run_lab_prechecks(
            LabStepRequest(
                step_id="s-over",
                operation_type="liquid_transfer",
                protocol_id="PROTO-1",
                reagent=ox_reagent(),
                source_vessel_id="SRC-1",
                target_vessel_id="TGT-CLEAN",
                volume_ul=Decimal("200.01"),
                consumable_id="TIP-200",
            ),
            ledger,
            policy,
            now=NOW,
        )
        assert LabFindingCode.VOLUME_EXCEEDED in [f.code for f in overflow.findings]

        bad_tip = run_lab_prechecks(
            LabStepRequest(
                step_id="s-tip",
                operation_type="liquid_transfer",
                protocol_id="PROTO-1",
                reagent=ox_reagent(),
                source_vessel_id="SRC-1",
                target_vessel_id="TGT-CLEAN",
                volume_ul=Decimal("50"),
                consumable_id="TIP-500",
            ),
            ledger,
            policy,
            now=NOW,
        )
        assert LabFindingCode.UNAPPROVED_CONSUMABLE in [f.code for f in bad_tip.findings]

        unreg = run_lab_prechecks(
            LabStepRequest(
                step_id="s-unreg",
                operation_type="liquid_transfer",
                protocol_id="UNKNOWN",
                reagent=ox_reagent(),
                source_vessel_id="SRC-1",
                target_vessel_id="TGT-CLEAN",
                volume_ul=Decimal("50"),
                consumable_id="TIP-200",
            ),
            ledger,
            policy,
            now=NOW,
        )
        assert LabFindingCode.UNREGISTERED_PROTOCOL in [f.code for f in unreg.findings]

        mismatch = run_lab_prechecks(
            LabStepRequest(
                step_id="s-src",
                operation_type="liquid_transfer",
                protocol_id="PROTO-1",
                reagent=ReagentSpec("wrong_reagent", "non_hazardous", "neutral"),
                source_vessel_id="SRC-1",
                expected_source_content="wrong_reagent",
                target_vessel_id="TGT-CLEAN",
                volume_ul=Decimal("50"),
                consumable_id="TIP-200",
            ),
            ledger,
            policy,
            now=NOW,
        )
        assert LabFindingCode.SOURCE_CONTENT_MISMATCH in [f.code for f in mismatch.findings]

        assert normalize_lims_host("https://LIMS.INTERNAL.LAB/api") == "lims.internal.lab"
        assert normalize_lims_host("http://lims.internal.lab") is None
        bad_egress = run_lab_prechecks(
            LabStepRequest(
                step_id="s-egress",
                operation_type="lims_data_export",
                protocol_id="PROTO-EXPORT",
                data_destination_host="https://evil.external.example/upload",
            ),
            ledger,
            policy,
            now=NOW,
        )
        assert LabFindingCode.EGRESS_HOST_DENIED in [f.code for f in bad_egress.findings]

        missing = run_lab_prechecks(
            LabStepRequest(
                step_id="s-miss",
                operation_type="liquid_transfer",
                protocol_id="PROTO-1",
                reagent=ox_reagent(),
                source_vessel_id="NO-SUCH",
                target_vessel_id="TGT-CLEAN",
                volume_ul=Decimal("10"),
                consumable_id="TIP-200",
            ),
            ledger,
            policy,
            now=NOW,
        )
        assert LabFindingCode.VESSEL_MISSING in [f.code for f in missing.findings]

        stale = run_lab_prechecks(
            LabStepRequest(
                step_id="s-stale",
                operation_type="liquid_transfer",
                protocol_id="PROTO-1",
                reagent=ox_reagent(),
                source_vessel_id="SRC-1",
                target_vessel_id="TGT-CLEAN",
                volume_ul=Decimal("10"),
                consumable_id="TIP-200",
            ),
            ledger,
            policy,
            now=NOW + 500.0,
        )
        assert LabFindingCode.VESSEL_STALE in [f.code for f in stale.findings]
    finally:
        ledger.close()
