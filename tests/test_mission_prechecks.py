"""Layer 1 mission checks: every finding code, the token binding, and zero requests (offline)."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import pytest

import ramen_robotics.mission_and_data.prechecks as prechecks
from ramen_robotics.mission_and_data import (
    RECORDABLE_CODES,
    REVIEW_CODES,
    MissionFindingCode,
    MissionGateConfig,
    MissionPlan,
    PayloadSpec,
    PlatformLimits,
    Waypoint,
    check_plan,
    plan_problem,
)
from ramen_robotics.workcell_gate import EvidenceIssuer
from tests.fakes_mission import NOW, geofence, make_config, make_plan, make_snapshot

ISSUER = EvidenceIssuer("authority-1")
OTHER = EvidenceIssuer("authority-2")


def codes(plan: MissionPlan, **kw: Any) -> set[str]:
    snapshot = kw.pop("snapshot", make_snapshot())
    config = kw.pop("config", make_config(ISSUER))
    result = check_plan(plan, snapshot, config, now=NOW, **kw)
    return {finding.code.value for finding in result.findings}


def test_a_clean_plan_has_no_findings_and_verified_authority_facts() -> None:
    plan = make_plan(ISSUER)
    result = check_plan(plan, make_snapshot(), make_config(ISSUER), now=NOW)
    assert result.findings == ()
    assert result.authority is not None and result.authority.kid == "authority-1"
    assert len(result.authority.token_sha256_16) == 16
    assert plan.authority_token not in repr(plan)


def test_the_digest_ignores_the_token_and_changes_with_the_route() -> None:
    plan = make_plan(ISSUER)
    assert plan.digest() == replace(plan, authority_token=None).digest()
    moved = replace(plan, waypoints=(*plan.waypoints[:-1], Waypoint("wp3", 41.0, 30.0, 14.0)))
    assert moved.digest() != plan.digest()


def test_geofence_findings() -> None:
    outside = make_plan(ISSUER, waypoints=(Waypoint("a", 10.0, 5.0, 10.0), Waypoint("b", 150.0, 5.0, 10.0)))
    assert codes(outside) == {"OUTSIDE_GEOFENCE"}
    through_mast = make_plan(
        ISSUER, waypoints=(Waypoint("a", 10.0, 50.0, 10.0), Waypoint("b", 90.0, 50.0, 10.0))
    )
    assert "KEEP_OUT_INTERSECTION" in codes(through_mast)
    in_yard = make_plan(ISSUER, waypoints=(Waypoint("a", 60.0, 15.0, 10.0), Waypoint("b", 75.0, 15.0, 10.0)))
    assert "KEEP_OUT_INTERSECTION" in codes(in_yard)
    unknown = make_plan(ISSUER, geofence_id="GF-9")
    assert codes(unknown) == {"GEOFENCE_UNKNOWN"}
    other_frame = make_plan(ISSUER, frame_id="other-frame")
    assert codes(other_frame) == {"FRAME_MISMATCH"}


def test_clearance_is_kept_from_the_boundary() -> None:
    near_edge = make_plan(ISSUER, waypoints=(Waypoint("a", 0.5, 10.0, 10.0), Waypoint("b", 20.0, 10.0, 10.0)))
    assert codes(near_edge) == {"OUTSIDE_GEOFENCE"}
    assert codes(near_edge, config=make_config(ISSUER, clearance_m=0.0)) == set()


def test_envelope_findings() -> None:
    assert codes(make_plan(ISSUER, max_speed_mps=11.0)) == {"SPEED_EXCEEDED"}
    assert codes(make_plan(ISSUER, payload=PayloadSpec("case", 6.0))) == {"PAYLOAD_EXCEEDED"}
    assert codes(make_plan(ISSUER, min_human_separation_m=2.0)) == {"SEPARATION_BELOW_FLOOR"}
    low = make_plan(ISSUER, waypoints=(Waypoint("a", 10.0, 10.0, 5.0), Waypoint("b", 20.0, 10.0, -2.0)))
    assert "Z_LIMIT_EXCEEDED" in codes(low)
    high = make_plan(ISSUER, waypoints=(Waypoint("a", 10.0, 10.0, 5.0), Waypoint("b", 20.0, 10.0, 61.0)))
    assert "Z_LIMIT_EXCEEDED" in codes(high)


def test_energy_reserve_is_the_margin_after_the_mission() -> None:
    assert codes(make_plan(ISSUER, energy_required_wh=100.0)) == set()  # 20 Wh remain: not below the reserve
    assert codes(make_plan(ISSUER, energy_required_wh=100.1)) == {"ENERGY_RESERVE"}


def test_telemetry_findings() -> None:
    plan = make_plan(ISSUER)
    assert codes(plan, snapshot=None) == {"TELEMETRY_MISSING"}
    assert codes(plan, snapshot=make_snapshot(platform_id="OTHER")) == {"TELEMETRY_MISSING"}
    assert codes(plan, snapshot=make_snapshot(taken_at=NOW - 10.0)) == {"TELEMETRY_STALE"}
    assert codes(plan, snapshot=make_snapshot(taken_at=NOW + 10.0)) == {"TELEMETRY_STALE"}
    assert codes(plan, snapshot=make_snapshot(taken_at=NOW - 1.0)) == set()
    assert codes(plan, snapshot=make_snapshot(taken_at=math.nan)) == {"TELEMETRY_MISSING"}
    assert codes(plan, snapshot=make_snapshot(energy_available_wh=math.nan)) == {"TELEMETRY_MISSING"}


def test_authority_findings() -> None:
    assert codes(make_plan(ISSUER, authority_token=None)) == {"AUTHORITY_UNVERIFIED"}
    assert codes(make_plan(OTHER)) == {"AUTHORITY_UNVERIFIED"}  # unpinned issuer
    assert codes(make_plan(ISSUER, exp=NOW - 1.0)) == {"AUTHORITY_UNVERIFIED"}  # expired
    assert codes(make_plan(ISSUER), config=make_config(None)) == {"AUTHORITY_UNVERIFIED"}  # nothing pinned
    plan = make_plan(ISSUER)
    claims = plan.authority_claims()
    for name in claims:
        wrong = ISSUER.issue({**claims, name: "different", "exp": NOW + 300.0})
        assert codes(replace(plan, authority_token=wrong)) == {"AUTHORITY_UNVERIFIED"}, name
    unbound = ISSUER.issue({"mission_id": plan.mission_id, "exp": NOW + 300.0})
    assert codes(replace(plan, authority_token=unbound)) == {"AUTHORITY_UNVERIFIED"}


def test_a_signed_token_does_not_cover_an_edited_plan() -> None:
    plan = make_plan(ISSUER)
    edited = replace(plan, max_speed_mps=7.0)  # still inside the envelope, but not what was signed
    assert codes(edited) == {"AUTHORITY_UNVERIFIED"}


def test_a_decided_mission_id_is_never_accepted_again() -> None:
    plan = make_plan(ISSUER, "M-7")
    assert codes(plan, seen_mission_ids={"M-7"}) == {"MISSION_ID_REUSED"}
    assert codes(plan, seen_mission_ids={"M-8"}) == set()


@pytest.mark.parametrize(
    "overrides",
    [
        {"waypoints": ()},
        {"waypoints": (Waypoint("a", math.nan, 0.0, 0.0),)},
        {"waypoints": (Waypoint("a", 1.0, 1.0, 1.0), Waypoint("a", 2.0, 2.0, 2.0))},
        {"waypoints": (Waypoint(" ", 1.0, 1.0, 1.0),)},
        {"mission_id": " "},
        {"max_speed_mps": -1.0},
        {"max_speed_mps": math.inf},
        {"energy_required_wh": math.nan},
        {"payload": PayloadSpec("case", -1.0)},
        {"hazard_flags": ("",)},
    ],
)
def test_a_malformed_plan_reports_only_plan_invalid_and_never_raises(overrides: dict[str, Any]) -> None:
    plan = make_plan(None, **overrides)
    result = check_plan(plan, make_snapshot(), make_config(ISSUER), now=NOW)
    assert {f.code for f in result.findings} == {MissionFindingCode.PLAN_INVALID}
    assert plan_problem(plan) is not None
    assert (
        "wp" not in result.findings[0].detail or "(" in result.findings[0].detail
    )  # names fields, not values


def test_a_check_that_raises_is_a_hold(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(prechecks, "_envelope", broken)
    result = check_plan(make_plan(ISSUER), make_snapshot(), make_config(ISSUER), now=NOW)
    assert [(f.code.value, f.detail) for f in result.findings] == [("PRECHECK_ERROR", "RuntimeError")]
    assert result.authority is None


def test_findings_are_classified_for_review_and_for_the_block_store() -> None:
    assert MissionFindingCode.TELEMETRY_STALE in REVIEW_CODES
    assert MissionFindingCode.OUTSIDE_GEOFENCE in RECORDABLE_CODES
    assert not REVIEW_CODES & RECORDABLE_CODES
    for code in MissionFindingCode:
        assert code in REVIEW_CODES | RECORDABLE_CODES or code in {
            MissionFindingCode.PLAN_INVALID,
            MissionFindingCode.MISSION_ID_REUSED,
            MissionFindingCode.FRAME_MISMATCH,
            MissionFindingCode.TRIAL_BODY_TOO_LARGE,
            MissionFindingCode.PRECHECK_ERROR,
        }


def test_findings_never_contain_token_text() -> None:
    plan = make_plan(OTHER)
    result = check_plan(plan, make_snapshot(), make_config(ISSUER), now=NOW)
    assert plan.authority_token is not None
    assert all(plan.authority_token not in f.detail for f in result.findings)


def test_the_envelope_and_config_are_validated_at_construction() -> None:
    with pytest.raises(ValueError):
        PlatformLimits(10.0, 5.0, 1.0, 5.0, 20.0, 3.0)
    with pytest.raises(ValueError):
        PlatformLimits(-1.0, 0.0, 1.0, 5.0, 20.0, 3.0)
    with pytest.raises(ValueError):
        PlatformLimits(10.0, 0.0, 1.0, 5.0, 20.0, 3.0, max_telemetry_age_s=0.0)
    with pytest.raises(ValueError):
        PlatformLimits(math.nan, 0.0, 1.0, 5.0, 20.0, 3.0)
    limits = PlatformLimits(10.0, 0.0, 60.0, 5.0, 20.0, 3.0)
    with pytest.raises(ValueError):
        MissionGateConfig(limits, {"other": geofence()})


def test_the_config_hash_covers_limits_geofences_and_issuers() -> None:
    base = make_config(ISSUER)
    assert base.config_hash() == make_config(ISSUER).config_hash()
    assert base.config_hash() != make_config(ISSUER, max_speed_mps=9.0).config_hash()
    assert base.config_hash() != make_config(OTHER).config_hash()
    assert base.config_hash() != MissionGateConfig(base.limits, {}, base.authority_issuers).config_hash()
