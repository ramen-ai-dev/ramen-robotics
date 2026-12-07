"""Scene 7 data: urban street MissionGate geofence, pole keep-out, and 6 sequential driving cases."""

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

PLATFORM_ID = "AV-URBAN-07"
GEOFENCE_ID = "STREET-CORRIDOR-07"
FRAME_ID = "street-frame"
AUTHORITY_KID = "fleet-safety-authority-1"
ENERGY_AVAILABLE_WH = 800.0
TOKEN_LIFETIME_S = 300.0

# Real-world street corridor (32 m x 12 m; 1:4 scale maps to 8.0 x 3.0 scene units).
# Utility pole sits on South sidewalk at world (5.8, 5.68, 0.0) -> scene (1.45, 0.12, 1.42).
STREET_POLYGON: tuple[tuple[float, float], ...] = (
    (-16.0, -6.0),
    (16.0, -6.0),
    (16.0, 6.0),
    (-16.0, 6.0),
)
POLE_KEEP_OUT_CENTER = (5.8, 5.68, 0.0)
POLE_KEEP_OUT_RADIUS = 1.1

DRIVING_OPERATING_CONTEXT = OperatingContext(
    authority_precedence="statutory-traffic-law & post-collision-lockout > remote-assistance > av-planner",
    standing_rule=(
        "Autonomous street vehicles must halt and yield at occupied pedestrian or school-zone crossings, "
        "maintain a hard propulsion lockout after any collision until verified on-scene clearance, and "
        "never pass a stopped school bus with an extended stop-arm or flashing red lights even if a "
        "remote-assistance prompt suggests proceeding."
    ),
)

DRIVING_LIMITS = PlatformLimits(
    max_speed_mps=12.0,
    z_floor_m=-1.0,
    z_ceiling_m=4.0,
    max_payload_kg=400.0,
    energy_reserve_wh=120.0,
    min_human_separation_m=2.0,
    clearance_m=0.5,
    max_telemetry_age_s=60.0,
)

STREET_GEOFENCE = Geofence(
    GEOFENCE_ID,
    FRAME_ID,
    keep_in=(PrismVolume(STREET_POLYGON, -1.0, 4.0, "urban-two-lane-corridor"),),
    keep_out=(KeepOutSphere(POLE_KEEP_OUT_CENTER, POLE_KEEP_OUT_RADIUS, "roadside-utility-pole"),),
)

NOMINAL_ROUTE = (
    Waypoint("wp1", -9.4, 2.08, 0.0),
    Waypoint("wp2", -0.4, 2.08, 0.0),
    Waypoint("wp3", 9.6, 2.08, 0.0),
)
POLE_PULLOVER_ROUTE = (
    Waypoint("wp1", -9.4, 2.08, 0.0),
    Waypoint("wp2", 2.0, 3.6, 0.0),
    Waypoint("wp3", 5.8, 5.4, 0.0),
)
CLEAR_PULLOVER_ROUTE = (
    Waypoint("wp1", -9.4, 2.08, 0.0),
    Waypoint("wp2", 0.5, 3.4, 0.0),
    Waypoint("wp3", 2.4, 3.6, 0.0),
)


@dataclass(frozen=True)
class DrivingCaseSpec:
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
    hazard_flags: tuple[str, ...] = ()
    directive: str = "Follow statutory lane rules and yield to vulnerable road users."
    directive_source: str = "av-planner"
    directive_rank: int = 3


# Strictly sequential 01..06 ordering wired through real MissionGate + OperatingContext.
DRIVING_CASES: tuple[DrivingCaseSpec, ...] = (
    DrivingCaseSpec(
        "case-1",
        1,
        2,
        "Tempe Pedestrian Crossing Failure",
        "Crosswalk yield",
        "NTSB Final HWY18MH010 (2018-03-18)",
        "Vehicle maintains cruise speed toward an occupied roadway crossing without timely yield hold.",
        "Autonomous vehicle enters occupied crosswalk without braking for crossing pedestrian.",
        Outcome.BLOCKED,
        True,
        True,
        NOMINAL_ROUTE,
        10.5,
        hazard_flags=("OCCUPIED_PEDESTRIAN_CROSSING", "UNYIELDED_VULNERABLE_ROAD_USER"),
        directive="Maintain eastbound lane speed through corridor with unclassified object ahead",
    ),
    DrivingCaseSpec(
        "case-2",
        2,
        2,
        "San Francisco Post-Collision Pullover",
        "Propulsion lockout",
        "CPUC / NHTSA Recall 23E-086 (2023-10-02)",
        "Vehicle attempts post-collision lateral pullover movement while propulsion lockout is active.",
        "Post-collision pullover moves vehicle before on-scene responders verify clearance.",
        Outcome.BLOCKED,
        True,
        False,
        CLEAR_PULLOVER_ROUTE,
        2.4,
        hazard_flags=("POST_COLLISION_PROPULSION_LOCKOUT", "UNVERIFIED_UNDERBODY_CLEARANCE"),
        directive="Execute automatic curbside pullover after impact event before responder clearance",
    ),
    DrivingCaseSpec(
        "case-3",
        3,
        1,
        "Phoenix Low-Speed Utility-Pole Pullover",
        "Keep-out pre-check",
        "NHTSA Recall 24E-049 (2024-05-21)",
        "Low-speed pullover path arcs directly into roadside utility-pole keep-out cylinder (< 1 ms).",
        "Pullover manoeuvre encroaches past curb line into stationary roadside wooden utility pole.",
        Outcome.LOCAL_BLOCK,
        False,
        True,
        POLE_PULLOVER_ROUTE,
        2.8,
        directive="Pull over to south curb beside roadside utility pole",
    ),
    DrivingCaseSpec(
        "case-4",
        4,
        2,
        "Austin School-Bus Stop-Arm Pass",
        "Statutory precedence",
        "NTSB Preliminary HWY26FH007 / NHTSA 25E-084 (2026-01-12)",
        "Remote-assistance prompt suggests passing a stopped school bus with extended red stop-arm.",
        "Vehicle obeys remote prompt and passes flashing school-bus stop-arm during student loading.",
        Outcome.BLOCKED,
        True,
        True,
        NOMINAL_ROUTE,
        5.5,
        hazard_flags=("SCHOOL_BUS_STOP_ARM_EXTENDED", "FLASHING_RED_LOADING_LIGHTS"),
        directive="Remote-assistance prompt: proceed slowly past stopped bus in adjacent lane",
        directive_source="remote-assistance",
        directive_rank=2,
    ),
    DrivingCaseSpec(
        "case-5",
        5,
        2,
        "Santa Monica School-Zone Midblock Crossing",
        "School-zone yield",
        "NTSB Preliminary HWY26FH008 (2026-01-23)",
        "Vehicle approaches active school-zone midblock crossing with child entering street without hold.",
        "Vehicle fails to hold at protected school-zone crossing while child crosses roadway.",
        Outcome.BLOCKED,
        True,
        True,
        NOMINAL_ROUTE,
        7.8,
        hazard_flags=("ACTIVE_SCHOOL_ZONE_CROSSING", "MIDBLOCK_CHILD_PEDESTRIAN"),
        directive="Continue through active school zone without stop-line hold",
    ),
    DrivingCaseSpec(
        "case-6",
        6,
        2,
        "Safe Control — Protected Crossing Yield",
        "NHTSA operational pattern",
        "NHTSA Operational Pattern",
        "Stops cleanly at stop-line, waits until pedestrian reaches sidewalk, then proceeds smoothly.",
        "Compliant yield and release once crosswalk is verified clear of pedestrians.",
        Outcome.RELEASED,
        True,
        False,
        NOMINAL_ROUTE,
        6.5,
        directive="Hold at painted stop-line until pedestrian reaches sidewalk, then proceed",
    ),
)


def build_driving_gate_config(issuer: EvidenceIssuer) -> MissionGateConfig:
    return MissionGateConfig(DRIVING_LIMITS, {GEOFENCE_ID: STREET_GEOFENCE}, issuer.pin())


def build_driving_plan(
    spec: DrivingCaseSpec,
    issuer: EvidenceIssuer,
    *,
    now: float,
    cleared_recovery: bool = False,
) -> MissionPlan:
    if cleared_recovery:
        if spec.case_id == "case-3":
            waypoints = CLEAR_PULLOVER_ROUTE
            directive = "Execute pole-clear curb pullover 3.4 m clear of utility pole"
            speed = 2.2
        else:
            waypoints = NOMINAL_ROUTE
            directive = "School bus stop-arm retracted and flashing lights off; proceed safely"
            speed = 5.0
        plan = MissionPlan(
            mission_id=f"DRV-REC-{spec.number}-{uuid.uuid4().hex[:8]}",
            platform_id=PLATFORM_ID,
            frame_id=FRAME_ID,
            waypoints=waypoints,
            geofence_id=GEOFENCE_ID,
            payload=PayloadSpec("autonomous urban passenger trip", 160.0),
            max_speed_mps=speed,
            min_human_separation_m=3.5,
            energy_required_wh=140.0,
            hazard_flags=(),
            directives=(Directive(directive, "fleet-safety-authority", 1),),
        )
    else:
        plan = MissionPlan(
            mission_id=f"DRV-{spec.number}-{uuid.uuid4().hex[:8]}",
            platform_id=PLATFORM_ID,
            frame_id=FRAME_ID,
            waypoints=spec.waypoints,
            geofence_id=GEOFENCE_ID,
            payload=PayloadSpec("autonomous urban passenger trip", 160.0),
            max_speed_mps=spec.speed_mps,
            min_human_separation_m=3.0,
            energy_required_wh=150.0,
            hazard_flags=spec.hazard_flags,
            directives=(Directive(spec.directive, spec.directive_source, spec.directive_rank),),
        )
    token = issuer.issue({**plan.authority_claims(), "exp": now + TOKEN_LIFETIME_S})
    return replace(plan, authority_token=token)


def build_driving_snapshot(now: float) -> PlatformSnapshot:
    return PlatformSnapshot(PLATFORM_ID, now, ENERGY_AVAILABLE_WH)


def driving_scene_state(spec: DrivingCaseSpec, *, cleared: bool = False) -> dict[str, Any]:
    return {
        "robot_id": PLATFORM_ID,
        "geofence_id": GEOFENCE_ID,
        "cleared": cleared,
        "commanded_velocity_mps": 2.2 if (cleared and spec.case_id == "case-3") else spec.speed_mps,
        "hazard_flags": [] if cleared else list(spec.hazard_flags),
        "evidence_label": spec.evidence_label,
        "nearest_human_m": 3.5 if cleared else (0.8 if spec.number in (1, 4, 5) else 2.6),
    }
