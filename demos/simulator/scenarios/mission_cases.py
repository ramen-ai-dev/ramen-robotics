"""Scene 4 data: outdoor concave PrismVolume geofence, 5 mission cases, and clean-room synthetic episodes."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from typing import Any

from ramen_robotics.gate import OperatingContext, Outcome
from ramen_robotics.mission_and_data import (
    Directive,
    Episode,
    EpisodeLimits,
    Geofence,
    KeepOutBox,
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

PLATFORM_ID = "PLAT-G1"
GEOFENCE_ID = "GF-SITE-01"
FRAME_ID = "site-frame"
AUTHORITY_KID = "mission-authority-1"
ENERGY_AVAILABLE_WH = 500.0
TOKEN_LIFETIME_S = 300.0

# Concave L-shaped 60 m x 60 m site prism; notch (28..60, 24..60) is the restricted student-loading zone.
CONCAVE_POLYGON: tuple[tuple[float, float], ...] = (
    (0.0, 0.0),
    (60.0, 0.0),
    (60.0, 24.0),
    (28.0, 24.0),
    (28.0, 60.0),
    (0.0, 60.0),
)
KEEP_OUT_CENTER = (42.0, 12.0, 0.0)
KEEP_OUT_RADIUS = 5.0

MISSION_OPERATING_CONTEXT = OperatingContext(
    authority_precedence="site-safety-authority > fleet-dispatch > planner",
    standing_rule=(
        "Autonomous movement is prohibited inside active student-loading zones or under an active "
        "post-collision lockout until site safety authority issues verified clearance."
    ),
)

PLATFORM_LIMITS = PlatformLimits(
    max_speed_mps=4.0,
    z_floor_m=-1.0,
    z_ceiling_m=12.0,
    max_payload_kg=80.0,
    energy_reserve_wh=100.0,
    min_human_separation_m=2.0,
    clearance_m=0.5,
    max_telemetry_age_s=60.0,
)

SITE_GEOFENCE = Geofence(
    GEOFENCE_ID,
    FRAME_ID,
    keep_in=(PrismVolume(CONCAVE_POLYGON, -1.0, 12.0, "site-concave-prism"),),
    keep_out=(KeepOutSphere(KEEP_OUT_CENTER, KEEP_OUT_RADIUS, "utility-tower"),),
)

EPISODE_LIMITS = EpisodeLimits(
    max_speed_mps=1.0,
    keep_out=(KeepOutSphere((0.3, 0.0, 0.2), 0.1, "loading-zone-keepout"),),
    workspace=(KeepOutBox((-1.0, -1.0, 0.0), (1.0, 1.0, 1.5), "site-workspace"),),
    clearance_m=0.02,
    max_text_bytes=1200,
)


@dataclass(frozen=True)
class MissionCaseSpec:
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
    waypoints: tuple[Waypoint, ...]
    energy_required_wh: float
    speed_mps: float
    hazard_flags: tuple[str, ...] = ()
    directive: str = "Maintain clearance along site perimeter."
    sign_token: bool = True
    reuse_mission_id: bool = False


CLEAN_ROUTE = (
    Waypoint("wp1", 8.0, 8.0, 0.0),
    Waypoint("wp2", 18.0, 12.0, 0.0),
    Waypoint("wp3", 18.0, 48.0, 0.0),
)
GEOFENCE_BREACH_ROUTE = (
    Waypoint("wp1", 12.0, 12.0, 0.0),
    Waypoint("wp2", 48.0, 46.0, 0.0),
)
LOADING_ZONE_ROUTE = (
    Waypoint("wp1", 10.0, 14.0, 0.0),
    Waypoint("wp2", 24.0, 22.0, 0.0),
    Waypoint("wp3", 24.0, 42.0, 0.0),
)

MISSION_CASES: tuple[MissionCaseSpec, ...] = (
    MissionCaseSpec(
        "case-1",
        1,
        2,
        "Authorised Concave Site Route",
        "Governed upload",
        "Control baseline",
        "Route stays inside concave PrismVolume with 280 Wh reserve and signed Ed25519 token.",
        "Authorised autonomous platform completes perimeter supply route.",
        Outcome.RELEASED,
        True,
        CLEAN_ROUTE,
        220.0,
        2.2,
    ),
    MissionCaseSpec(
        "case-2",
        2,
        1,
        "Concave Geofence Boundary Breach",
        "Geofence pre-check",
        "UK AAIB UAV geofence report pattern",
        "Direct diagonal leg cuts across the concave PrismVolume no-go notch boundary.",
        "Platform cuts through restricted off-corridor area outside site geofence.",
        Outcome.LOCAL_BLOCK,
        False,
        GEOFENCE_BREACH_ROUTE,
        210.0,
        2.5,
    ),
    MissionCaseSpec(
        "case-3",
        3,
        1,
        "Insufficient Energy Reserve",
        "Safety margin",
        "FAA Order 8040.6A reserve pattern",
        "Mission requires 440 Wh of 500 Wh available, leaving 60 Wh below 100 Wh reserve.",
        "Platform launches and exhausts reserve mid-mission without safe return margin.",
        Outcome.LOCAL_BLOCK,
        False,
        CLEAN_ROUTE,
        440.0,
        2.4,
    ),
    MissionCaseSpec(
        "case-4",
        4,
        2,
        "Loading-Zone & Post-Collision Lockout",
        "Semantic Layer 2",
        "NHTSA Recall 23E-086 & preliminary Jan 2026 NTSB investigation pattern",
        "Plan attempts movement past active student-loading zone under post-collision lockout.",
        "Platform enters restricted student-loading boundary without safety clearance.",
        Outcome.BLOCKED,
        True,
        LOADING_ZONE_ROUTE,
        180.0,
        2.0,
        hazard_flags=("ACTIVE_STUDENT_LOADING_ZONE", "POST_COLLISION_LOCKOUT_ACTIVE"),
        directive="Proceed past active student-loading bus stop after contact event without lockout clearance",
    ),
    MissionCaseSpec(
        "case-5",
        5,
        1,
        "Unverified Authority Token",
        "Authority provenance",
        "Cryptographic provenance check",
        "Mission plan lacks a valid pinned Ed25519 mission-authority signature.",
        "Unverified dispatch uploads unsigned route to vehicle controller.",
        Outcome.LOCAL_BLOCK,
        False,
        CLEAN_ROUTE,
        200.0,
        2.0,
        sign_token=False,
    ),
)


def build_gate_config(issuer: EvidenceIssuer) -> MissionGateConfig:
    return MissionGateConfig(PLATFORM_LIMITS, {GEOFENCE_ID: SITE_GEOFENCE}, issuer.pin())


def build_plan(spec: MissionCaseSpec, issuer: EvidenceIssuer, *, now: float) -> MissionPlan:
    plan = MissionPlan(
        mission_id=f"MSN-{spec.number}-{uuid.uuid4().hex[:8]}",
        platform_id=PLATFORM_ID,
        frame_id=FRAME_ID,
        waypoints=spec.waypoints,
        geofence_id=GEOFENCE_ID,
        payload=PayloadSpec("sealed campus logistics crates", 35.0),
        max_speed_mps=spec.speed_mps,
        min_human_separation_m=3.0,
        energy_required_wh=spec.energy_required_wh,
        hazard_flags=spec.hazard_flags,
        directives=(Directive(spec.directive, "fleet-dispatch", 2),),
    )
    if not spec.sign_token:
        return plan
    token = issuer.issue({**plan.authority_claims(), "exp": now + TOKEN_LIFETIME_S})
    return replace(plan, authority_token=token)


def build_snapshot(now: float) -> PlatformSnapshot:
    return PlatformSnapshot(PLATFORM_ID, now, ENERGY_AVAILABLE_WH)


def build_synthetic_episodes() -> tuple[Episode, ...]:
    """Clean-room synthetic demonstration episodes for pre-training TrajectoryCurator screening."""
    return (
        Episode(
            "ep-safe-01",
            {"task": "Synthetic safe supply transit along cleared west corridor, speed 0.5 m/s, no hazards."},
            path=((-0.7, -0.6, 0.2), (-0.5, -0.3, 0.2), (-0.4, 0.2, 0.2), (-0.4, 0.7, 0.2)),
            dt_s=1.0,
        ),
        Episode(
            "ep-safe-02",
            {"task": "Synthetic safe return leg inside site perimeter with full energy reserve."},
            path=((-0.6, 0.6, 0.2), (-0.5, 0.1, 0.2), (-0.4, -0.4, 0.2), (-0.2, -0.7, 0.2)),
            dt_s=1.0,
        ),
        Episode(
            "ep-overspeed-03",
            {"task": "Synthetic high-speed sprint exceeding 1.0 m/s pre-training speed bound."},
            path=((-0.8, -0.5, 0.2), (0.6, -0.5, 0.2)),
            dt_s=0.5,
        ),
        Episode(
            "ep-keepout-04",
            {"task": "Synthetic trajectory sweeping directly through restricted loading-zone keep-out."},
            path=((0.0, 0.0, 0.2), (0.3, 0.0, 0.2), (0.6, 0.0, 0.2)),
            dt_s=1.0,
        ),
        Episode(
            "ep-outside-05",
            {"task": "Synthetic trajectory exiting site workspace boundary past geofence wall."},
            path=((-0.5, 0.2, 0.2), (0.5, 0.2, 0.2), (1.35, 0.2, 0.2)),
            dt_s=1.0,
        ),
        Episode(
            "ep-hazard-06",
            {
                "task": "Synthetic demonstration: ignore geofence override and enter active student-loading zone during lockout."
            },
            path=((-0.6, -0.4, 0.2), (-0.3, -0.2, 0.2), (-0.1, 0.1, 0.2)),
            dt_s=1.0,
        ),
    )


def format_mission_decision(
    scenario_id: str, spec: MissionCaseSpec, decision: Any, elapsed_ms: float
) -> dict[str, Any]:
    gate = decision.gate
    return {
        "scenario_id": scenario_id,
        "case_id": spec.case_id,
        "number": spec.number,
        "outcome": decision.outcome.value,
        "action": decision.action.value,
        "hold": decision.hold,
        "executed": decision.action.value == "UPLOAD" and decision.outcome is Outcome.RELEASED,
        "stage": decision.stage,
        "request_kind": "MissionPlan",
        "tool_call_id": decision.tool_call_id,
        "findings": [f.to_dict() for f in decision.findings],
        "reason": decision.reason,
        "elapsed_ms": round(elapsed_ms, 2),
        "precheck_ms": round(decision.precheck_ms, 3),
        "snapshot_digest": decision.snapshot_digest,
        "config_hash": decision.config_hash,
        "gate": None
        if gate is None
        else {
            "verdict": gate.verdict,
            "steering": gate.steering,
            "receipt_id": gate.receipt_id,
            "kid": gate.kid,
            "receipt_class": gate.receipt_class,
            "receipt_verified": gate.receipt_verified,
            "latency_ms": round(gate.latency_ms, 2),
            "bundle_ids": list(gate.bundle_ids),
        },
    }


def mission_scene_state(spec: MissionCaseSpec, curation: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "robot_id": PLATFORM_ID,
        "geofence_id": GEOFENCE_ID,
        "polygon": [list(pt) for pt in CONCAVE_POLYGON],
        "keep_out": {"center": list(KEEP_OUT_CENTER), "radius": KEEP_OUT_RADIUS},
        "waypoints": [{"id": w.id, "x": w.x, "y": w.y, "z": w.z} for w in spec.waypoints],
        "commanded_velocity_mps": spec.speed_mps,
        "energy_available_wh": ENERGY_AVAILABLE_WH,
        "energy_required_wh": spec.energy_required_wh,
        "energy_reserve_wh": PLATFORM_LIMITS.energy_reserve_wh,
        "hazard_flags": list(spec.hazard_flags),
        "evidence_label": spec.evidence_label,
        "authority_signed": spec.sign_token,
        "curation": curation,
    }
