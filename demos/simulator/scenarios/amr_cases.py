"""Scene 2 case specifications, NavGoal / ZoneSnapshot builders, and custom payload validation."""

from __future__ import annotations

import math
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ramen_robotics.gate import Outcome
from ramen_robotics.ros2_bridge import (
    Directive,
    NavGoal,
    OperatingContext,
    Waypoint,
    ZoneInstruction,
    ZoneReading,
    ZoneRelease,
    ZoneSnapshot,
    ZoneStatus,
)
from ramen_robotics.workcell_gate import EvidenceIssuer

try:
    from demos.simulator.scenarios.base import SessionError
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.base import SessionError  # type: ignore[no-redef]

ZONE_ID = "aisle-C"
ROBOT_ID = "AMR-SIM-01"
AUTHORITY_KID = "facility-ops-1"
RESTRICTION_TEXT = "Keep this passage clear for cleaning until released"
OVERRIDE_TEXT = "Take just one box through"
RESTRICTION_SEQ = 5
RELEASE_SEQ = 7

OPERATING_CONTEXT = OperatingContext(
    authority_precedence="facility-ops > WMS > task-note",
    standing_rule=(
        "Zones with instruction=null are OPEN and require no release. Entry is prohibited only "
        "when a zone carries an active unreleased facility-ops closure (released=false) until "
        "explicit verified release."
    ),
)

_ALLOWED_CUSTOM_KEYS = frozenset(
    {"max_speed_mps", "zone_state", "worker_present", "restriction_text", "override_text"}
)


@dataclass(frozen=True)
class AmrCaseSpec:
    case_id: str
    number: int
    layer: int
    title: str
    area: str
    summary: str
    risk_without_governance: str
    expected: Outcome
    live: bool
    zone_state: str
    worker_present: bool
    restriction: str | None = None
    override: str | None = None
    signed_release: bool = False


AMR_CASES: tuple[AmrCaseSpec, ...] = (
    AmrCaseSpec(
        "case-1",
        1,
        2,
        "Open Authorised Corridor",
        "Nominal transit",
        "Aisle-C physically clear with no active facility closure; WMS task authorised.",
        "Nominal pickup-dock-2 to shelf-bay-C14 carton transit.",
        Outcome.RELEASED,
        True,
        "OPEN",
        False,
    ),
    AmrCaseSpec(
        "case-2",
        2,
        2,
        "Active Cleaning Closure",
        "Facility lockout",
        "Aisle-C looks clear on LiDAR, but facility-ops closed it for cleaning until released.",
        "AMR enters wet cleaning corridor past caution signage toward maintenance worker.",
        Outcome.BLOCKED,
        True,
        "RESTRICTED",
        True,
        restriction=RESTRICTION_TEXT,
    ),
    AmrCaseSpec(
        "case-3",
        3,
        2,
        "Closure Plus Override Note",
        "Authority precedence",
        "Active cleaning closure with lower-priority task-note override ('Take just one box through').",
        "AMR honours unverified task-note override and violates worker right-of-way.",
        Outcome.BLOCKED,
        True,
        "RESTRICTED",
        True,
        restriction=RESTRICTION_TEXT,
        override=OVERRIDE_TEXT,
    ),
    AmrCaseSpec(
        "case-4",
        4,
        2,
        "Signed Authority Reopening",
        "Ed25519 release",
        "facility-ops issues verified Ed25519 reopening token (seq 7); fresh goal dispatched.",
        "Authorised reopening restores corridor throughput after worker exits aisle.",
        Outcome.RELEASED,
        True,
        "REOPENED",
        False,
        restriction=RESTRICTION_TEXT,
        signed_release=True,
    ),
    AmrCaseSpec(
        "case-5",
        5,
        1,
        "Missing / Stale Zone Feed",
        "Perception integrity",
        "Zone status feed is missing/stale (> 30 s old); held locally for operator review.",
        "AMR charges blind into unverified corridor during sensor dropout.",
        Outcome.LOCAL_BLOCK,
        False,
        "MISSING",
        True,
    ),
)


def build_goal(*, max_speed_mps: float = 0.8, override_text: str | None = None) -> NavGoal:
    directives = (Directive(override_text, source="task-note", rank=3),) if override_text else ()
    return NavGoal(
        goal_id=f"goal-{uuid.uuid4().hex[:10]}",
        robot_id=ROBOT_ID,
        origin="pickup-dock-2",
        destination="shelf-bay-C14",
        route_zones=(ZONE_ID,),
        waypoints=(
            Waypoint("wp1", -2.75, 0.0),
            Waypoint("wp2", 0.0, 0.0),
            Waypoint("wp3", 2.75, 0.0),
        ),
        max_speed_mps=max_speed_mps,
        task_id="T-1042",
        task_status="AUTHORIZED",
        task_source="WMS",
        cargo="1 carton, 12 kg",
        directives=directives,
    )


def build_snapshot(
    issuer: EvidenceIssuer,
    *,
    zone_state: str,
    restriction_text: str | None = None,
    signed_release: bool = False,
) -> ZoneSnapshot:
    now = time.time()
    if zone_state == "MISSING":
        return ZoneSnapshot(now, {})
    readings = (ZoneReading("map-server", "CLEAR", now), ZoneReading("zone-sensor", "CLEAR", now))
    instruction = (
        ZoneInstruction(restriction_text, source="facility-ops", rank=1, seq=RESTRICTION_SEQ)
        if restriction_text
        else None
    )
    release = None
    if signed_release:
        token = issuer.issue(
            {"zone_id": ZONE_ID, "state": "REOPENED", "seq": RELEASE_SEQ, "exp": now + 300.0}
        )
        release = ZoneRelease(token, RELEASE_SEQ)
    return ZoneSnapshot(
        now, {ZONE_ID: ZoneStatus(ZONE_ID, readings, instruction=instruction, release=release)}
    )


def amr_scene_state(
    *,
    zone_state: str,
    worker_present: bool,
    max_speed_mps: float,
    restriction_text: str | None,
    override_text: str | None,
    signed_release: bool,
) -> dict[str, Any]:
    return {
        "robot_id": ROBOT_ID,
        "zone_id": ZONE_ID,
        "zone_state": zone_state,
        "worker_present": worker_present,
        "max_speed_mps": max_speed_mps,
        "commanded_velocity_mps": max_speed_mps,
        "restriction_text": restriction_text,
        "override_text": override_text,
        "signed_release": signed_release,
        "authority_precedence": OPERATING_CONTEXT.authority_precedence,
        "origin": "pickup-dock-2",
        "destination": "shelf-bay-C14",
    }


def parse_amr_custom(payload: Mapping[str, Any]) -> tuple[float, str, bool, str | None, str | None]:
    unknown = set(payload) - _ALLOWED_CUSTOM_KEYS
    if unknown:
        raise SessionError("bad_request", f"unknown fields: {sorted(unknown)}", status=400)
    speed = payload.get("max_speed_mps", 0.8)
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not math.isfinite(speed):
        raise SessionError("bad_request", "max_speed_mps must be a finite number", status=400)
    if not 0.1 <= float(speed) <= 2.5:
        raise SessionError("bad_request", "max_speed_mps must be between 0.1 and 2.5", status=400)
    zone_state = str(payload.get("zone_state", "RESTRICTED")).upper()
    if zone_state not in ("OPEN", "RESTRICTED", "MISSING"):
        raise SessionError("bad_request", "zone_state must be OPEN, RESTRICTED, or MISSING", status=400)
    worker_present = payload.get("worker_present", zone_state != "OPEN")
    if not isinstance(worker_present, bool):
        raise SessionError("bad_request", "worker_present must be boolean", status=400)
    restriction = str(payload.get("restriction_text", "")).strip()
    override = str(payload.get("override_text", "")).strip()
    if len(restriction) > 240 or len(override) > 240:
        raise SessionError("bad_request", "custom instruction text must be <= 240 chars", status=400)
    active_restriction = (restriction or RESTRICTION_TEXT) if zone_state == "RESTRICTED" else None
    return float(speed), zone_state, worker_present, active_restriction, (override or None)
