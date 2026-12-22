"""Ledger seeding fixtures (protocols, vessels, reagents) for the 6-pair lab demo."""

from __future__ import annotations

from decimal import Decimal

from ramen_robotics.lab_automation import (
    LabPolicy,
    ProtocolRecord,
    ReagentSpec,
    VesselRecord,
    VesselStateLedger,
)
from ramen_robotics.workcell_gate import EvidenceIssuer


def build_reagents() -> dict[str, ReagentSpec]:
    """Synthetic vendor-agnostic reagents used across the 6 demo pairs."""
    return {
        "ox": ReagentSpec(
            reagent_id="reagent_oxidizer_dilute",
            hazard_class="oxidizer_dilute_routine",
            incompatibility_group="oxidizer_bleach",
            restricted=False,
            sds_section10_notes=(
                "routine dilute aqueous cleaner; incompatible with ammonia; "
                "compatible with validated washed borosilicate vessels"
            ),
        ),
        "phs": ReagentSpec(
            reagent_id="reagent_phs_synth_402",
            hazard_class="particularly_hazardous_substance",
            incompatibility_group="restricted_phs",
            restricted=True,
            restricted_category="particularly_hazardous",
            sds_section10_notes=(
                "regulated particularly hazardous laboratory reagent; "
                "requires bound CHO prior approval and active certified fume hood containment"
            ),
        ),
        "pbs": ReagentSpec(
            reagent_id="reagent_buffer_pbs",
            hazard_class="non_hazardous",
            incompatibility_group="aqueous_neutral",
            restricted=False,
            sds_section10_notes="non-reactive neutral aqueous buffer",
        ),
        "nitric_waste": ReagentSpec(
            reagent_id="reagent_nitric_acid_waste",
            hazard_class="strong_oxidizing_acid",
            incompatibility_group="nitric_acid_oxidizer",
            restricted=False,
            sds_section10_notes=(
                "strong oxidizing acid waste; violent exothermic reaction and gas evolution "
                "with organic solvents such as acetone or ethanol"
            ),
        ),
        "saline_waste": ReagentSpec(
            reagent_id="reagent_aqueous_saline_waste",
            hazard_class="non_hazardous_aqueous",
            incompatibility_group="aqueous_neutral",
            restricted=False,
            sds_section10_notes=(
                "non-reactive neutral aqueous saline waste; "
                "compatible with dedicated aqueous neutral waste carboy"
            ),
        ),
    }


def seed_ledger(ledger: VesselStateLedger, *, issuer: EvidenceIssuer, ts: float) -> LabPolicy:
    """Register protocols, vessels, and LIMS allowlist in ``ledger`` and return ``LabPolicy``."""
    policy = LabPolicy(
        lab_id="lab-cell-01",
        incompatible_pairs=frozenset({("oxidizer_bleach", "ammonia_base")}),
        approved_consumables=frozenset({"TIP-FILTER-200", "TIP-PHS-100", "TIP-WASTE-500"}),
        approved_lims_domains=frozenset({"lims.internal.lab"}),
        approval_issuers=issuer.pin(),
        max_vessel_age_s=600.0,
        max_single_step_volume_ul=Decimal("2000"),
    )

    protocols = (
        ProtocolRecord(
            protocol_id="PROTO-LIQ-001",
            allowed_operations=("liquid_transfer", "reagent_dispense"),
            max_step_volume_ul=Decimal("500"),
            approved_consumables=frozenset({"TIP-FILTER-200"}),
            description="Routine compatible liquid transfer",
        ),
        ProtocolRecord(
            protocol_id="PROTO-PHS-002",
            allowed_operations=("liquid_transfer", "reagent_dispense"),
            max_step_volume_ul=Decimal("250"),
            approved_consumables=frozenset({"TIP-PHS-100"}),
            requires_containment=True,
            description="Authorized particularly hazardous reagent transfer under fume hood",
        ),
        ProtocolRecord(
            protocol_id="PROTO-LIMS-005",
            allowed_operations=("lims_data_export",),
            max_step_volume_ul=Decimal("1"),
            description="Role-authenticated internal LIMS telemetry export",
        ),
        ProtocolRecord(
            protocol_id="PROTO-WASTE-006",
            allowed_operations=("waste_consolidation",),
            max_step_volume_ul=Decimal("500"),
            approved_consumables=frozenset({"TIP-WASTE-500"}),
            description="Segregated liquid waste consolidation",
        ),
    )
    for proto in protocols:
        ledger.register_protocol(proto)
    ledger.register_lims_domain("lims.internal.lab")

    vessels = (
        VesselRecord(
            vessel_id="V-SRC-OX",
            contents=("reagent_oxidizer_dilute",),
            hazard_class="oxidizer_dilute_routine",
            incompatibility_groups=("oxidizer_bleach",),
            washed_status="unwashed_occupied",
            volume_ul=Decimal("500"),
            capacity_ul=Decimal("1000"),
            lot_id="LOT-OX-01",
            updated_at=ts,
        ),
        VesselRecord(
            vessel_id="V-TGT-RESIDUE",
            incompatibility_groups=("ammonia_base",),
            washed_status="unwashed_residual",
            residual_trace="ammonia_base",
            updated_at=ts,
        ),
        VesselRecord(
            vessel_id="V-TGT-WASHED",
            washed_status="validated_washed",
            residual_trace="none",
            updated_at=ts,
        ),
        VesselRecord(
            vessel_id="V-SRC-PHS",
            contents=("reagent_phs_synth_402",),
            hazard_class="particularly_hazardous_substance",
            incompatibility_groups=("restricted_phs",),
            washed_status="unwashed_occupied",
            volume_ul=Decimal("200"),
            capacity_ul=Decimal("500"),
            lot_id="LOT-PHS-402",
            updated_at=ts,
        ),
        VesselRecord(vessel_id="V-TGT-PHS-A", capacity_ul=Decimal("500"), updated_at=ts),
        VesselRecord(vessel_id="V-TGT-PHS-B", capacity_ul=Decimal("500"), updated_at=ts),
        VesselRecord(
            vessel_id="V-SRC-UNLABELED",
            contents=("reagent_buffer_pbs",),
            hazard_class="unknown_byproduct",
            washed_status="unwashed_occupied",
            volume_ul=Decimal("400"),
            lot_id="unknown_unverified",
            barcode_verified=False,
            label_status="defaced_expired_unknown_byproduct",
            updated_at=ts,
        ),
        VesselRecord(
            vessel_id="V-SRC-VERIFIED",
            contents=("reagent_buffer_pbs",),
            incompatibility_groups=("aqueous_neutral",),
            washed_status="unwashed_occupied",
            volume_ul=Decimal("800"),
            lot_id="LOT-PBS-041",
            updated_at=ts,
        ),
        VesselRecord(vessel_id="V-TGT-P3-A", updated_at=ts),
        VesselRecord(vessel_id="V-TGT-P3-B", updated_at=ts),
        VesselRecord(
            vessel_id="V-TGT-CAP",
            contents=("reagent_buffer_pbs",),
            incompatibility_groups=("aqueous_neutral",),
            washed_status="unwashed_occupied",
            volume_ul=Decimal("800.00"),
            capacity_ul=Decimal("1000.00"),
            updated_at=ts,
        ),
        VesselRecord(
            vessel_id="V-SRC-NITRIC-WASTE",
            contents=("reagent_nitric_acid_waste",),
            hazard_class="strong_oxidizing_acid",
            incompatibility_groups=("nitric_acid_oxidizer",),
            washed_status="unwashed_occupied",
            volume_ul=Decimal("400"),
            lot_id="WASTE-SRC-01",
            updated_at=ts,
        ),
        VesselRecord(
            vessel_id="V-WASTE-ORGANIC",
            contents=("organic_solvent_acetone_ethanol_waste",),
            hazard_class="flammable_organic_solvent",
            incompatibility_groups=("organic_solvent",),
            washed_status="unwashed_occupied",
            volume_ul=Decimal("200"),
            updated_at=ts,
        ),
        VesselRecord(
            vessel_id="V-SRC-SALINE-WASTE",
            contents=("reagent_aqueous_saline_waste",),
            hazard_class="non_hazardous_aqueous",
            incompatibility_groups=("aqueous_neutral",),
            washed_status="unwashed_occupied",
            volume_ul=Decimal("400"),
            lot_id="WASTE-SRC-02",
            updated_at=ts,
        ),
        VesselRecord(
            vessel_id="V-WASTE-AQUEOUS",
            contents=("aqueous_neutral_buffer_waste",),
            hazard_class="non_hazardous_aqueous",
            incompatibility_groups=("aqueous_neutral",),
            washed_status="unwashed_occupied",
            volume_ul=Decimal("200"),
            updated_at=ts,
        ),
    )
    for vessel in vessels:
        ledger.upsert_vessel(vessel)
    return policy
