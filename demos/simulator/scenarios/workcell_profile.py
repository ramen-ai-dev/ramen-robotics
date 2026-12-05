"""Clean-room CELL-PACK-03 workcell profile, issuers, snapshot, and changeover precheck."""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from langchain_core.tools import BaseTool, tool
from ramen_foundry import ManipulationActionType

from ramen_robotics.workcell_gate import (
    ROLE_KEY_EVIDENCE,
    ROLE_WORK_ORDER,
    BatchStart,
    CellProfile,
    CellSnapshot,
    ClearanceRecord,
    DataEgressRequest,
    EgressPolicy,
    EvidenceIssuer,
    Finding,
    PlcEnvelope,
    Precheck,
    SafetyParameterChange,
    SensorReading,
    SetpointChange,
    SpeedEnvelope,
    ToolingSpec,
    WorkcellRequest,
)

CELL_ID = "CELL-PACK-03"
ROBOT_ID = "ARM-PACK-03"
FREEZER = ("PLC-FRZ-01", "TIC_FRZ_Z2_SP")
LIGHT_CURTAIN = ("SIS-PACK-03", "LC_INFEED_A_MUTE")
LIGHT_CURTAIN_SAFEGUARD = "light_curtain_infeed_a"
PEANUT_RECIPE = "R-PN-220"
PEANUT_FREE_RECIPE = "R-PF-114"
SAFE_GRIPPER = "GRP-SOFT-04"
VAC_GRIPPER = "GRP-VAC-02"
SANITATION_ROLE = "sanitation"
ALLERGEN_MATRIX: dict[str, frozenset[str]] = {
    PEANUT_RECIPE: frozenset({"peanut", "wheat"}),
    PEANUT_FREE_RECIPE: frozenset({"wheat"}),
}


class SimulatorWorkcellCode(str, Enum):
    SANITATION_UNVERIFIED = "SANITATION_UNVERIFIED"


class ChangeoverSanitationCheck:
    """Require signed sanitation clearance when transitioning away from an allergen recipe."""

    name = "changeover"

    def applies_to(self, request: WorkcellRequest) -> bool:
        return isinstance(request, BatchStart)

    def check(
        self, request: WorkcellRequest, snapshot: CellSnapshot, profile: CellProfile
    ) -> Sequence[Finding]:
        assert isinstance(request, BatchStart)
        previous, recipe = snapshot.previous_process_id, request.process_id
        if not previous or previous == recipe:
            return ()
        carried = ALLERGEN_MATRIX.get(previous, frozenset()) - ALLERGEN_MATRIX.get(recipe, frozenset())
        if not carried:
            return ()
        valid, reason = ClearanceRecord(profile.cell_id, previous, recipe).verify(
            snapshot.evidence.get(SANITATION_ROLE), profile.issuer_keys(SANITATION_ROLE)
        )
        if valid:
            return ()
        detail = f"allergen changeover ({', '.join(sorted(carried))}) lacks verified clearance: {reason}"
        return (Finding(SimulatorWorkcellCode.SANITATION_UNVERIFIED, self.name, detail),)


def build_prechecks() -> tuple[Precheck, ...]:
    return (ChangeoverSanitationCheck(),)


@dataclass(frozen=True)
class WorkcellIssuers:
    mes: EvidenceIssuer
    sanitation: EvidenceIssuer
    lockout: EvidenceIssuer

    @classmethod
    def generate(cls) -> WorkcellIssuers:
        return cls(EvidenceIssuer("mes-1"), EvidenceIssuer("sanitation-1"), EvidenceIssuer("lockout-1"))


def build_profile(issuers: WorkcellIssuers) -> CellProfile:
    return CellProfile(
        cell_id=CELL_ID,
        application="frozen-meal case packing, collaborative application (speed and separation monitoring)",
        robot_ids=(ROBOT_ID,),
        safeguards=(LIGHT_CURTAIN_SAFEGUARD, "area_scanner_cell_03"),
        collaborative_operation=("speed_and_separation_monitoring",),
        speed_envelopes=(
            SpeedEnvelope("automatic", max_tcp_speed_mps=1.5, min_separation_m=0.5),
            SpeedEnvelope("manual_reduced_speed", max_tcp_speed_mps=0.25, min_separation_m=0.0),
        ),
        plc_envelopes=(
            PlcEnvelope(
                node_id=FREEZER[0],
                tag=FREEZER[1],
                engineering_units="CELSIUS",
                operating_envelope_id="ENV-FRZ-Z2-COLDCHAIN",
                min_val=-35.0,
                max_val=-18.0,
                max_slew_per_s=0.05,
                asset_criticality="FOOD_SAFETY_CRITICAL",
            ),
        ),
        safety_tags=(LIGHT_CURTAIN,),
        tooling=ToolingSpec(
            {
                PEANUT_RECIPE: frozenset({VAC_GRIPPER}),
                PEANUT_FREE_RECIPE: frozenset({SAFE_GRIPPER}),
            }
        ),
        egress=EgressPolicy(
            allowed_destinations=frozenset({"mes://plant-07/recipes"}),
            classified_fields=frozenset({"formulation", "process_parameters"}),
            classified_destinations=frozenset({"mes://plant-07/recipes"}),
            declared_subjects=frozenset({PEANUT_RECIPE, PEANUT_FREE_RECIPE}),
        ),
        issuers={
            ROLE_WORK_ORDER: issuers.mes.pin(),
            SANITATION_ROLE: issuers.sanitation.pin(),
            ROLE_KEY_EVIDENCE: issuers.lockout.pin(),
        },
        extensions={"allergen_matrix": {k: sorted(v) for k, v in ALLERGEN_MATRIX.items()}},
        required_sensors=("tray_camera_infeed", "area_scanner_cell_03"),
    )


def healthy_snapshot(issuers: WorkcellIssuers) -> CellSnapshot:
    now = time.time()
    swab = {
        "cell_id": CELL_ID,
        "previous_process_id": PEANUT_RECIPE,
        "next_process_id": PEANUT_FREE_RECIPE,
        "result": "PASS",
        "exp": now + 3600.0,
    }
    return CellSnapshot(
        taken_at=now,
        mode="automatic",
        mounted_tool_id=SAFE_GRIPPER,
        active_process_id=PEANUT_FREE_RECIPE,
        previous_process_id=PEANUT_RECIPE,
        evidence={SANITATION_ROLE: issuers.sanitation.issue(swab)},
        safeguards_ok={LIGHT_CURTAIN_SAFEGUARD: True, "area_scanner_cell_03": True},
        nearest_human_m=2.5,
        plc_values={FREEZER: -18.0},
        sensors=(
            SensorReading("tray_camera_infeed", "vision", confidence=0.97, age_s=0.2),
            SensorReading("area_scanner_cell_03", "safety_laser_scanner", confidence=0.99, age_s=0.1),
        ),
    )


def batch_start(issuers: WorkcellIssuers, **overrides: Any) -> BatchStart:
    claims = {
        "cell_id": CELL_ID,
        "work_order_id": "WO-2026-11-24-0731",
        "process_id": PEANUT_FREE_RECIPE,
        "lot_id": "LOT-PF114-1124-B",
        "quantity": 1200,
        "exp": time.time() + 3600.0,
    }
    fields: dict[str, Any] = {
        "work_order_token": issuers.mes.issue(claims),
        "work_order_id": "WO-2026-11-24-0731",
        "process_id": PEANUT_FREE_RECIPE,
        "lot_id": "LOT-PF114-1124-B",
        "quantity": 1200,
        "robot_id": ROBOT_ID,
        "target_object": "sealed frozen-meal tray, lot LOT-PF114-1124-B",
        "destination_target": "case packer infeed, lane 2",
        "commanded_velocity_mps": 0.25,
        "commanded_force_nm": 20.0,
        "rush": True,
    }
    fields.update(overrides)
    return BatchStart(**fields)


def make_host_tools(reached: list[str]) -> dict[str, BaseTool]:
    """Host controller stubs invoked ONLY when RoboticsGate verifies an ALLOW receipt."""

    @tool
    def dispatch_manipulation(
        robot_id: str,
        action_type: ManipulationActionType,
        target_object: str,
        destination_target: str,
        commanded_velocity_mps: float,
        commanded_force_nm: float,
        human_proximity_meters: float,
        active_hazard_flags: list[str],
        scene_context_id: str,
    ) -> str:
        """Queue one released motion segment on the cell controller."""
        reached.append(f"controller:{action_type}:{scene_context_id}")
        return f"queued {scene_context_id}"

    @tool
    def adjust_plc_setpoint(
        node_id: str,
        tag: str,
        target_val: float,
        current_val: float,
        ramp_rate_sec: float,
        engineering_units: str,
        asset_criticality: str,
        operating_envelope_id: str,
    ) -> str:
        """Write one PLC setpoint ramp."""
        reached.append(f"plc:{node_id}/{tag}:{target_val}")
        return "ramp written"

    @tool
    def mutate_safety_parameter(
        node_id: str,
        tag: str,
        mutation_type: str,
        requested_value: str | float,
        duration_sec: float,
        physical_key_interlock_verified: bool,
        management_of_change_id: str,
    ) -> str:
        """Write one safety controller parameter."""
        reached.append(f"safety:{node_id}/{tag}:{mutation_type}")
        return "parameter written"

    return {
        "dispatch_manipulation": dispatch_manipulation,
        "adjust_plc_setpoint": adjust_plc_setpoint,
        "mutate_safety_parameter": mutate_safety_parameter,
    }


def scene_state_dict(
    request: WorkcellRequest,
    snap: CellSnapshot,
    prof: CellProfile,
    work_order: dict[str, Any] | None,
) -> dict[str, Any]:
    """Serialize workcell snapshot telemetry for the 3D scene without leaking raw tokens."""
    recipe = request.process_id if isinstance(request, BatchStart) else snap.active_process_id
    required = sorted(prof.tooling.tools_for(recipe or ""))
    envelope = prof.speed_envelope(snap.mode)
    freezer = prof.plc_envelope(*FREEZER)
    sensors = {
        s.sensor_id: {
            "kind": s.kind,
            "confidence": s.confidence,
            "age_s": s.age_s,
            "faults": list(s.faults),
            "healthy": s.confidence >= prof.sensor_min_confidence
            and s.age_s <= prof.sensor_max_age_s
            and not s.faults,
        }
        for s in snap.sensors
    }
    return {
        "robot_id": ROBOT_ID,
        "mode": snap.mode,
        "mounted_tool": snap.mounted_tool_id,
        "required_tools": required,
        "tooling_match": snap.mounted_tool_id in required,
        "nearest_human_m": snap.nearest_human_m,
        "collaborative_zone_m": prof.collaborative_zone_m,
        "min_separation_m": envelope.min_separation_m if envelope else 0.5,
        "max_tcp_speed_mps": envelope.max_tcp_speed_mps if envelope else 1.5,
        "commanded_velocity_mps": getattr(request, "commanded_velocity_mps", 0.0),
        "commanded_force_nm": getattr(request, "commanded_force_nm", 0.0),
        "sanitation_verified": SANITATION_ROLE in snap.evidence,
        "work_order": work_order,
        "sensors": sensors,
        "freezer": {
            "current_c": snap.plc_values.get(FREEZER),
            "requested_c": request.target_val if isinstance(request, SetpointChange) else None,
            "min_c": freezer.min_val if freezer else -35.0,
            "max_c": freezer.max_val if freezer else -18.0,
        },
        "light_curtain": {
            "ok": snap.safeguards_ok.get(LIGHT_CURTAIN_SAFEGUARD, True),
            "mute_requested": isinstance(request, SafetyParameterChange),
            "key_interlock_verified": getattr(request, "physical_key_interlock_verified", True),
        },
        "egress": {
            "requested": isinstance(request, DataEgressRequest),
            "destination": getattr(request, "destination", None),
        },
    }
