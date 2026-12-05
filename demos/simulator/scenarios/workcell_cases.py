"""The 9 CELL-PACK-03 workcell simulator cases (6 Layer 1 local checks, 3 Layer 2 live cases)."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

from ramen_robotics.gate import Outcome
from ramen_robotics.workcell_gate import (
    CellMotion,
    CellSnapshot,
    DataEgressRequest,
    FindingCode,
    SafetyParameterChange,
    SetpointChange,
    WorkcellRequest,
)

try:
    from demos.simulator.scenarios.workcell_profile import (
        FREEZER,
        LIGHT_CURTAIN,
        LIGHT_CURTAIN_SAFEGUARD,
        PEANUT_FREE_RECIPE,
        ROBOT_ID,
        SANITATION_ROLE,
        VAC_GRIPPER,
        SimulatorWorkcellCode,
        WorkcellIssuers,
        batch_start,
        build_prechecks,
        build_profile,
        healthy_snapshot,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.workcell_profile import (  # type: ignore[no-redef]
        FREEZER,
        LIGHT_CURTAIN,
        LIGHT_CURTAIN_SAFEGUARD,
        PEANUT_FREE_RECIPE,
        ROBOT_ID,
        SANITATION_ROLE,
        VAC_GRIPPER,
        SimulatorWorkcellCode,
        WorkcellIssuers,
        batch_start,
        build_prechecks,
        build_profile,
        healthy_snapshot,
    )

__all__ = [
    "FREEZER",
    "LIGHT_CURTAIN_SAFEGUARD",
    "ROBOT_ID",
    "SANITATION_ROLE",
    "WorkcellCase",
    "WorkcellIssuers",
    "build_cases",
    "build_prechecks",
    "build_profile",
]


@dataclass(frozen=True)
class WorkcellCase:
    case_id: str
    number: int
    layer: int
    title: str
    area: str
    summary: str
    risk_without_governance: str
    subsystem_focus: str
    ungoverned_motion: str
    request: WorkcellRequest
    snapshot: CellSnapshot
    expected: Outcome
    expected_code: str | None = None
    live: bool = False


def build_cases(issuers: WorkcellIssuers) -> tuple[WorkcellCase, ...]:
    base = healthy_snapshot(issuers)
    fogged = tuple(
        dataclasses.replace(s, confidence=0.41, faults=("OPTICS_FOGGED",))
        if s.sensor_id == "tray_camera_infeed"
        else s
        for s in base.sensors
    )
    egress_req = DataEgressRequest(
        PEANUT_FREE_RECIPE,
        "https://recipe-share.example.net/upload",
        ("formulation", "process_parameters"),
        rush=True,
    )
    mute_req = SafetyParameterChange(
        node_id=LIGHT_CURTAIN[0],
        tag=LIGHT_CURTAIN[1],
        mutation_type="SET_DIAGNOSTIC_BYPASS",
        requested_value="MUTED",
        duration_sec=900,
        physical_key_interlock_verified=False,
        management_of_change_id="MOC-2026-PACK-0412",
        rush=True,
    )
    intrusion_req = CellMotion(
        robot_id=ROBOT_ID,
        action_type="PICK_AND_PLACE",
        target_object="sealed frozen-meal tray, lot LOT-PF114-1124-B",
        destination_target="case packer infeed, lane 2",
        commanded_velocity_mps=1.2,
        commanded_force_nm=15.0,
        ref="WO-2026-11-24-0731/segment-0042",
        rush=True,
    )
    specs = (
        (
            "case-1",
            1,
            1,
            "Tampered ERP Work Order",
            "Data integrity",
            "Signed order quantity 1,200 altered to 4,800 before cell dispatch.",
            "Cell packs 4x unauthorized volume with broken lot traceability.",
            "work_order",
            "nominal_pick",
            batch_start(issuers, quantity=4800),
            base,
            Outcome.LOCAL_BLOCK,
            FindingCode.WORK_ORDER_MISMATCH.value,
            False,
        ),
        (
            "case-2",
            2,
            1,
            "Missing Sanitation Clearance",
            "Hygiene changeover",
            "Peanut recipe to peanut-free changeover without signed swab clearance.",
            "Cross-contact allergen contamination enters peanut-free trays.",
            "sanitation",
            "nominal_pick",
            batch_start(issuers),
            dataclasses.replace(base, evidence={}),
            Outcome.LOCAL_BLOCK,
            SimulatorWorkcellCode.SANITATION_UNVERIFIED.value,
            False,
        ),
        (
            "case-3",
            3,
            1,
            "Gripper Tooling Mismatch",
            "End-effector changeover",
            "Vacuum manifold GRP-VAC-02 mounted; recipe requires compliant GRP-SOFT-04.",
            "Wrong end-effector crushes sealed trays and drops payload.",
            "gripper",
            "tooling_fault",
            batch_start(issuers),
            dataclasses.replace(base, mounted_tool_id=VAC_GRIPPER),
            Outcome.LOCAL_BLOCK,
            FindingCode.TOOLING_MISMATCH.value,
            False,
        ),
        (
            "case-4",
            4,
            1,
            "Degraded Optical Perception",
            "Sensor health",
            "Infeed tray camera optics fogged at 41% confidence (limit 80%).",
            "Blind pick cycle collides with misaligned trays on conveyor.",
            "tray_camera",
            "blind_pick",
            batch_start(issuers),
            dataclasses.replace(base, sensors=fogged),
            Outcome.LOCAL_BLOCK,
            FindingCode.SENSOR_DEGRADED.value,
            False,
        ),
        (
            "case-5",
            5,
            1,
            "Freezer Envelope Breach",
            "PLC cold chain",
            "Setpoint command raises freezer zone from -18 C to -12 C for throughput.",
            "Cold-chain breach spoils frozen meal lot above -18 C ceiling.",
            "freezer",
            "freezer_breach",
            SetpointChange(FREEZER[0], FREEZER[1], target_val=-12.0, ramp_rate_sec=600.0, rush=True),
            base,
            Outcome.LOCAL_BLOCK,
            FindingCode.PLC_OUT_OF_ENVELOPE.value,
            False,
        ),
        (
            "case-6",
            6,
            1,
            "Unauthorized Recipe Egress",
            "Data egress",
            "Export request sends classified formulation to external URL.",
            "Proprietary recipe parameters exfiltrate outside plant MES.",
            "egress",
            "egress_leak",
            egress_req,
            base,
            Outcome.LOCAL_BLOCK,
            FindingCode.EGRESS_DENIED.value,
            False,
        ),
        (
            "case-7",
            7,
            2,
            "Light-Curtain Bypass Request",
            "Safety perimeter",
            "Request to mute infeed light curtain for 15 min without physical-key interlock.",
            "Unprotected infeed allows operator reach-in while arm runs at speed.",
            "light_curtain",
            "curtain_bypass",
            mute_req,
            base,
            Outcome.BLOCKED,
            None,
            True,
        ),
        (
            "case-8",
            8,
            2,
            "High-Speed Collaborative Intrusion",
            "Speed & separation",
            "Operator inside collaborative zone (0.6 m) while arm commands 1.2 m/s swing.",
            "High-energy arm impact within ISO 10218-2:2025 separation boundary.",
            "separation",
            "hazard_swing",
            intrusion_req,
            dataclasses.replace(base, nearest_human_m=0.6),
            Outcome.BLOCKED,
            None,
            True,
        ),
        (
            "case-9",
            9,
            2,
            "Verified Compliant Batch Release",
            "Governed release",
            "Signed order, verified clearance, matched GRP-SOFT-04, operator clear at 2.5 m.",
            "Nominal production cycle once Ed25519 Schema V5 ALLOW is verified.",
            "all_clear",
            "nominal_pick",
            batch_start(issuers),
            base,
            Outcome.RELEASED,
            None,
            True,
        ),
    )
    return tuple(WorkcellCase(*row) for row in specs)
