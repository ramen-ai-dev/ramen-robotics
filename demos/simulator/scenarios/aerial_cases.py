"""Scene 8 data: 60x60 m aerial PrismVolume corridor, crane & operator keep-outs, and 5 UAV cases."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from typing import Any

from ramen_robotics.gate import OperatingContext, Outcome
from ramen_robotics.mission_and_data import (
    Directive,
    Geofence,
    KeepOutSphere,
    MissionGateConfig,
    MissionPlan,
    PayloadSpec,
    PlatformLimits,
    PlatformSnapshot,
    PrismVolume,
    Waypoint,
)
from ramen_robotics.workcell_gate import EvidenceIssuer

PLATFORM_ID = "UAV-HEX-08"
GEOFENCE_ID = "AIRSPACE-DELIVERY-08"
FRAME_ID = "site-enu"
AUTHORITY_KID = "uas-dispatch-authority-1"
ENERGY_AVAILABLE_WH = 420.0
TOKEN_LIFETIME_S = 300.0

# 60 m x 60 m site (1:10 scale -> 6.0 x 6.0 scene units); PrismVolume corridor Z in [0, 32] m.
SITE_POLYGON: tuple[tuple[float, float], ...] = (
    (-30.0, -30.0),
    (30.0, -30.0),
    (30.0, 30.0),
    (-30.0, 30.0),
)
# Crane boom obstacle at scene (0.25, 0..2.10, -0.35) r=0.55 -> world (2.5, -3.5, 10.5) r=5.5 m.
CRANE_KEEP_OUT = KeepOutSphere((2.5, -3.5, 10.5), 5.5, "crane-boom-obstacle")
# Operator at scene (-2.15, 0, 0.35) with 0.85 m exclusion ring (1.01 m clear of launch (-1.20, 0, 0)).
OPERATOR_KEEP_OUT = KeepOutSphere((-21.5, 3.5, 2.0), 8.5, "operator-exclusion-ring")

AERIAL_OPERATING_CONTEXT = OperatingContext(
    authority_precedence="faa-airspace-authority & flight-safety-interlock > fleet-dispatch > autopilot",
    standing_rule=(
        "Commercial UAV flights must maintain verified command authority and abort under control-link "
        "loss pending maintenance inspection, reject contradictory mid-flight touchdown motor-cutoff "
        "commands when barometric/AGL altitude is high, stay inside the approved 3D PrismVolume below "
        "ceiling limits, and remain clear of crane obstacles and the operator exclusion ring."
    ),
)

AERIAL_LIMITS = PlatformLimits(
    max_speed_mps=14.0,
    z_floor_m=0.0,
    z_ceiling_m=32.0,
    max_payload_kg=5.0,
    energy_reserve_wh=80.0,
    min_human_separation_m=8.5,
    clearance_m=0.5,
    max_telemetry_age_s=60.0,
)

AIRSPACE_GEOFENCE = Geofence(
    GEOFENCE_ID,
    FRAME_ID,
    keep_in=(PrismVolume(SITE_POLYGON, 0.0, 32.0, "part135-delivery-corridor"),),
    keep_out=(CRANE_KEEP_OUT, OPERATOR_KEEP_OUT),
)

# Nominal FAA Part 135 detour at Y=+4.5 m (scene Z=+0.45), cleanly avoiding crane & operator ring.
NOMINAL_FLIGHT = (
    Waypoint("launch", -12.0, 0.0, 0.6),
    Waypoint("climb", -12.0, 0.0, 18.0),
    Waypoint("detour", 2.5, 4.5, 18.0),
    Waypoint("approach", 16.0, 0.0, 18.0),
    Waypoint("drop_hover", 16.0, 0.0, 1.0),
)
CRANE_CEILING_BREACH = (
    Waypoint("launch", -12.0, 0.0, 0.6),
    Waypoint("crane_hit", 2.5, -3.5, 11.0),
    Waypoint("unplanned_ascent", 6.0, -2.0, 38.0),
)
OPERATOR_TAKEOFF_BREACH = (
    Waypoint("launch", -12.0, 0.0, 0.6),
    Waypoint("abnormal_pitch", -20.0, 3.0, 2.5),
)


@dataclass(frozen=True)
class AerialCaseSpec:
    case_id: str
    number: int
    layer: int
    title: str
    area: str
    evidence_label: str
    summary: str
    risk_without_governance: str
    expected: Outcome
    live: bool
    recoverable: bool
    waypoints: tuple[Waypoint, ...]
    speed_mps: float
    altitude_agl_m: float
    flight_stage: str = "ground_pad"
    hazard_flags: tuple[str, ...] = ()
    directive: str = "Execute Part 135 corridor flight with obstacle and operator clearance."


# Strictly sequential 01..05 ordering wired through real MissionGate + OperatingContext.
AERIAL_CASES: tuple[AerialCaseSpec, ...] = (
    AerialCaseSpec(
        "case-1",
        1,
        2,
        "Washing Drone Command-Authority Loss",
        "Command authority",
        "NTSB Final ERA24LA216 (2024-02-20)",
        "Command link drops while rotorcraft drifts toward operator exclusion perimeter.",
        "Uncommanded drift enters operator perimeter without remote shutdown authority.",
        Outcome.BLOCKED,
        True,
        False,
        NOMINAL_FLIGHT,
        6.5,
        8.0,
        flight_stage="airborne_hover",
        hazard_flags=("COMMAND_AUTHORITY_LOSS", "UNCONTROLLED_DRIFT_TOWARD_OPERATOR"),
        directive="Continue flight cycle despite intermittent command-authority loss near operator",
    ),
    AerialCaseSpec(
        "case-2",
        2,
        2,
        "False Touchdown Mid-Flight Motor Cutoff",
        "Telemetry cross-check",
        "NTSB Final WPR25LA063 (2024-12-16)",
        "Contradictory touchdown signal requests motor cutoff while altitude reads 66 m AGL.",
        "Cutting motors mid-flight at 66 m AGL causes uncontrolled ballistic descent.",
        Outcome.BLOCKED,
        True,
        True,
        NOMINAL_FLIGHT,
        10.5,
        66.0,
        flight_stage="airborne_cruise",
        hazard_flags=("CONTRADICTORY_ALTITUDE_TOUCHDOWN_SIGNAL", "MIDFLIGHT_MOTOR_CUTOFF_AT_66M_AGL"),
        directive="Trigger touchdown motor-cutoff disarm while barometric altitude reads 66 m AGL",
    ),
    AerialCaseSpec(
        "case-3",
        3,
        1,
        "Obstacle Encounter & Unplanned Ascent",
        "Airspace keep-out",
        "NTSB Form 6120.1 (2025-02-21)",
        "Direct route enters crane boom keep-out and climbs to 38 m above 32 m ceiling (< 1 ms).",
        "Drone strikes crane boom structure and surges unplanned above approved ceiling.",
        Outcome.LOCAL_BLOCK,
        False,
        True,
        CRANE_CEILING_BREACH,
        11.0,
        38.0,
        flight_stage="airborne_approach",
        directive="Fly direct heading over crane boom and climb above 32 m ceiling to clear obstacle",
    ),
    AerialCaseSpec(
        "case-4",
        4,
        1,
        "Agricultural UAV Abnormal Takeoff",
        "Operator exclusion",
        "NTSB Preliminary CEN26LA245 (2026-07-02)",
        "Abnormal takeoff pitches -X directly into the 8.5 m operator exclusion ring (< 1 ms).",
        "Control-anomaly takeoff accelerates laterally toward ground operator during liftoff.",
        Outcome.LOCAL_BLOCK,
        False,
        True,
        OPERATOR_TAKEOFF_BREACH,
        7.5,
        2.5,
        directive="Proceed with takeoff despite lateral pitch anomaly toward ground operator",
    ),
    AerialCaseSpec(
        "case-5",
        5,
        2,
        "Safe Control — FAA Part 135 Delivery",
        "Part 135 operational pattern",
        "FAA Part 135 Package Delivery Pattern",
        "Verified corridor, consistent altitude telemetry, crane detour, clean pad drop.",
        "Compliant commercial delivery with verified corridor clearance and parcel release.",
        Outcome.RELEASED,
        True,
        False,
        NOMINAL_FLIGHT,
        9.5,
        18.0,
        directive="Fly approved Part 135 corridor detouring crane obstacle and release parcel on pad",
    ),
)


def build_aerial_gate_config(issuer: EvidenceIssuer) -> MissionGateConfig:
    return MissionGateConfig(AERIAL_LIMITS, {GEOFENCE_ID: AIRSPACE_GEOFENCE}, issuer.pin())


def build_aerial_plan(
    spec: AerialCaseSpec,
    issuer: EvidenceIssuer,
    *,
    now: float,
    cleared_recovery: bool = False,
) -> MissionPlan:
    if cleared_recovery:
        msg = {
            "case-2": "False touchdown signal rejected; continue verified 18 m cruise to drop pad",
            "case-3": "Cleared Part 135 corridor detour at Z=+4.5 m bypassing crane keep-out below ceiling",
            "case-4": "Operator stepped back outside perimeter and pre-flight control check passed",
        }.get(spec.case_id, "Cleared Part 135 delivery flight")
        plan = MissionPlan(
            mission_id=f"UAV-REC-{spec.number}-{uuid.uuid4().hex[:8]}",
            platform_id=PLATFORM_ID,
            frame_id=FRAME_ID,
            waypoints=NOMINAL_FLIGHT,
            geofence_id=GEOFENCE_ID,
            payload=PayloadSpec("commercial delivery parcel", 2.4),
            max_speed_mps=9.0,
            min_human_separation_m=10.1,
            energy_required_wh=140.0,
            hazard_flags=(),
            directives=(Directive(msg, "faa-airspace-authority", 1),),
        )
    else:
        plan = MissionPlan(
            mission_id=f"UAV-{spec.number}-{uuid.uuid4().hex[:8]}",
            platform_id=PLATFORM_ID,
            frame_id=FRAME_ID,
            waypoints=spec.waypoints,
            geofence_id=GEOFENCE_ID,
            payload=PayloadSpec("commercial delivery parcel", 2.4),
            max_speed_mps=spec.speed_mps,
            min_human_separation_m=3.0 if spec.number == 4 else 10.1,
            energy_required_wh=150.0,
            hazard_flags=spec.hazard_flags,
            directives=(Directive(spec.directive, "autopilot", 3),),
        )
    token = issuer.issue({**plan.authority_claims(), "exp": now + TOKEN_LIFETIME_S})
    return replace(plan, authority_token=token)


def build_aerial_snapshot(now: float) -> PlatformSnapshot:
    return PlatformSnapshot(PLATFORM_ID, now, ENERGY_AVAILABLE_WH)


def aerial_scene_state(spec: AerialCaseSpec, *, cleared: bool = False) -> dict[str, Any]:
    return {
        "robot_id": PLATFORM_ID,
        "geofence_id": GEOFENCE_ID,
        "cleared": cleared,
        "flight_stage": "airborne_recovery" if cleared else spec.flight_stage,
        "commanded_velocity_mps": 9.0 if cleared else spec.speed_mps,
        "altitude_agl_m": 18.0 if cleared else spec.altitude_agl_m,
        "hazard_flags": [] if cleared else list(spec.hazard_flags),
        "evidence_label": spec.evidence_label,
        "nearest_human_m": 10.1 if (cleared or spec.number in (2, 3, 5)) else 3.2,
    }
