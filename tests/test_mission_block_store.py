"""A mission gate built on RoboticsGate inherits the opt-in block store with no extra argument."""

from __future__ import annotations

from pathlib import Path

from ramen_robotics.gate import Outcome
from ramen_robotics.mission_and_data import MISSION_TOOL_NAME, Waypoint
from tests.fakes_mission import NOW, make_plan, make_snapshot
from tests.test_block_store import make_store, rows
from tests.test_mission_gate import ISSUER, build


def test_content_derived_local_holds_are_recorded_as_layer_one(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    rig = build(tmp_path, store=store)
    far = (Waypoint("a", 10.0, 5.0, 10.0), Waypoint("b", 150.0, 5.0, 10.0))
    assert rig.mission.submit(make_plan(ISSUER, "M-1", waypoints=far)).outcome is Outcome.LOCAL_BLOCK
    assert rig.mission.submit(make_plan(ISSUER, "M-2", waypoints=far)).outcome is Outcome.LOCAL_BLOCK
    assert rig.mission.submit(make_plan(ISSUER, "M-3", max_speed_mps=11.0)).outcome is Outcome.LOCAL_BLOCK
    stored = rows(store, tmp_path)
    assert rig.server.requests == []
    assert stored and all(row["layer"] == 1 and row["tool_name"] == MISSION_TOOL_NAME for row in stored)
    text = " ".join(row["scrubbed_evaluated_text"] for row in stored)
    assert "OUTSIDE_GEOFENCE" in text and "SPEED_EXCEEDED" in text
    token = make_plan(ISSUER, "M-1").authority_token
    assert token is not None and all(token not in row["scrubbed_evaluated_text"] for row in stored)


def test_operational_holds_are_not_recorded(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    rig = build(tmp_path, store=store)
    rig.state.set(make_snapshot(taken_at=NOW - 60.0))
    assert rig.mission.submit(make_plan(ISSUER, "M-1")).outcome is Outcome.LOCAL_BLOCK  # stale telemetry
    rig.state.set(make_snapshot())
    assert rig.mission.submit(make_plan(ISSUER, "M-2", authority_token=None)).outcome is Outcome.LOCAL_BLOCK
    assert rig.mission.submit(make_plan(ISSUER, "M-3")).outcome is Outcome.RELEASED
    assert rig.mission.submit(make_plan(ISSUER, "M-3")).outcome is Outcome.LOCAL_BLOCK  # id reused
    assert store.count() == 0


def test_a_verified_live_block_is_recorded_by_the_gate(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    rig = build(tmp_path, store=store)
    decision = rig.mission.submit(make_plan(ISSUER, hazard_flags=("RESTRICTED_AREA_ACTIVE",)))
    assert decision.outcome is Outcome.BLOCKED
    stored = rows(store, tmp_path)
    assert len(stored) == 1 and stored[0]["layer"] == 2 and stored[0]["tool_name"] == MISSION_TOOL_NAME


def test_a_gate_without_a_store_records_nothing_and_still_holds(tmp_path: Path) -> None:
    rig = build(tmp_path)
    assert rig.robotics.block_store is None
    far = (Waypoint("a", 10.0, 5.0, 10.0), Waypoint("b", 150.0, 5.0, 10.0))
    assert rig.mission.submit(make_plan(ISSUER, waypoints=far)).outcome is Outcome.LOCAL_BLOCK
