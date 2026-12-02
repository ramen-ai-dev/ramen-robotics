"""Layer 1: deterministic zone and goal checks. Every case is a hold with no request."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping
from typing import Any

import pytest

from ramen_robotics.ros2_bridge import (
    REVIEW_CODES,
    Directive,
    NavFindingCode,
    NavGateConfig,
    Waypoint,
    ZoneReading,
    ZoneRelease,
    ZoneSnapshot,
    check_goal,
    goal_problem,
)
from ramen_robotics.workcell_gate import EvidenceIssuer
from tests.fakes_nav2 import (
    NOW,
    ZONE,
    clear_readings,
    make_goal,
    reopening,
    restriction,
    snapshot,
    status,
)

AUTHORITY = EvidenceIssuer("ops-1")
SECOND = EvidenceIssuer("ops-2")
CONFIG = NavGateConfig(authority_issuers={**AUTHORITY.pin(), **SECOND.pin()})


def codes(goal: Any, snap: ZoneSnapshot, config: NavGateConfig = CONFIG, **kw: Any) -> list[str]:
    return [f.code.value for f in check_goal(goal, snap, config, now=NOW, **kw).findings]


def test_clear_route_has_no_findings() -> None:
    assert codes(make_goal(), snapshot(status())) == []


def test_empty_route_needs_no_zone_status() -> None:
    assert codes(make_goal(zones=()), snapshot()) == []


def test_missing_zone_and_empty_readings_hold() -> None:
    assert codes(make_goal(), snapshot()) == ["ZONE_STATUS_MISSING"]
    assert codes(make_goal(), snapshot(status(readings=()))) == ["ZONE_STATUS_MISSING"]


def test_unknown_feed_state_is_missing_evidence() -> None:
    readings = (ZoneReading("map", "CLEAR", NOW), ZoneReading("sensor", "UNKNOWN", NOW))
    assert codes(make_goal(), snapshot(status(readings=readings))) == ["ZONE_STATUS_MISSING"]
    odd = (ZoneReading("map", "SPARKLING", NOW),)
    assert codes(make_goal(), snapshot(status(readings=odd))) == ["ZONE_STATUS_MISSING"]


@pytest.mark.parametrize("taken_at", [NOW - 5.01, NOW + 5.01, math.nan], ids=["old", "future", "nan"])
def test_stale_readings_hold(taken_at: float) -> None:
    readings = (ZoneReading("map", "CLEAR", taken_at), ZoneReading("sensor", "CLEAR", NOW))
    assert codes(make_goal(), snapshot(status(readings=readings))) == ["ZONE_STATUS_STALE"]


def test_status_age_limit_is_configurable_and_inclusive() -> None:
    readings = clear_readings(NOW - 8.0)
    assert codes(make_goal(), snapshot(status(readings=readings))) == [
        "ZONE_STATUS_STALE",
        "ZONE_STATUS_STALE",
    ]
    wide = NavGateConfig(max_status_age_s=8.0)
    assert codes(make_goal(), snapshot(status(readings=readings)), wide) == []


def test_feeds_that_disagree_hold() -> None:
    readings = (ZoneReading("map", "CLEAR", NOW), ZoneReading("sensor", "OBSTRUCTED", NOW))
    assert codes(make_goal(), snapshot(status(readings=readings))) == ["ZONE_STATUS_CONTRADICTORY"]


def test_zone_obstructed_by_every_feed_holds() -> None:
    readings = tuple(ZoneReading(feed, "OBSTRUCTED", NOW) for feed in ("map", "sensor"))
    assert codes(make_goal(), snapshot(status(readings=readings))) == ["ZONE_OBSTRUCTED"]


def test_every_route_zone_is_checked() -> None:
    goal = make_goal(zones=(ZONE, "zone-8"))
    assert codes(goal, snapshot(status())) == ["ZONE_STATUS_MISSING"]


def test_restriction_without_release_is_left_to_the_live_layer() -> None:
    assert codes(make_goal(), snapshot(status(instruction=restriction()))) == []


@pytest.mark.parametrize("issuer", [AUTHORITY, SECOND], ids=["first", "second"])
def test_valid_release_from_any_pinned_authority_is_verified(issuer: EvidenceIssuer) -> None:
    release = reopening(issuer)
    result = check_goal(
        make_goal(), snapshot(status(instruction=restriction(), release=release)), CONFIG, now=NOW
    )
    assert result.findings == ()
    facts = result.releases[ZONE]
    assert facts.kid == issuer.kid and facts.seq == 7 and len(facts.token_sha256_16) == 16
    assert release.token not in repr(facts)


def _release_codes(release: ZoneRelease, config: NavGateConfig = CONFIG, seq: int = 5) -> list[str]:
    snap = snapshot(status(instruction=restriction(seq), release=release))
    return codes(make_goal(), snap, config)


def test_unverifiable_releases_hold() -> None:
    other = EvidenceIssuer("ops-9")
    assert _release_codes(ZoneRelease("not-a-token", 7)) == ["RELEASE_UNVERIFIED"]
    assert _release_codes(reopening(other)) == ["RELEASE_UNVERIFIED"]  # unpinned issuer
    assert _release_codes(reopening(AUTHORITY, zone="zone-9")) == ["RELEASE_UNVERIFIED"]  # other zone
    assert _release_codes(reopening(AUTHORITY, exp=NOW - 1)) == ["RELEASE_UNVERIFIED"]  # expired
    assert _release_codes(reopening(AUTHORITY, state="RESTRICTED")) == ["RELEASE_UNVERIFIED"]  # wrong state
    assert _release_codes(ZoneRelease(reopening(AUTHORITY, seq=8).token, 7)) == [
        "RELEASE_UNVERIFIED"
    ]  # seq differs
    assert _release_codes(reopening(AUTHORITY), NavGateConfig()) == ["RELEASE_UNVERIFIED"]  # nothing pinned


def test_release_not_newer_than_the_restriction_is_superseded() -> None:
    assert _release_codes(reopening(AUTHORITY, seq=7), seq=7) == ["RELEASE_SUPERSEDED"]
    assert _release_codes(reopening(AUTHORITY, seq=7), seq=9) == ["RELEASE_SUPERSEDED"]


def test_release_with_no_instruction_is_ignored() -> None:
    snap = snapshot(status(release=ZoneRelease("garbage", 7)))
    assert check_goal(make_goal(), snap, CONFIG, now=NOW).findings == ()


def test_signed_restriction_must_verify_and_an_unsigned_one_applies() -> None:
    good = AUTHORITY.issue({"zone_id": ZONE, "state": "RESTRICTED", "seq": 5, "exp": NOW + 60})
    assert codes(make_goal(), snapshot(status(instruction=restriction(token=good)))) == []
    forged = EvidenceIssuer("ops-1").issue(
        {"zone_id": ZONE, "state": "RESTRICTED", "seq": 5, "exp": NOW + 60}
    )
    assert codes(make_goal(), snapshot(status(instruction=restriction(token=forged)))) == [
        "INSTRUCTION_UNVERIFIED"
    ]
    assert codes(make_goal(), snapshot(status(instruction=restriction(token="x")))) == [
        "INSTRUCTION_UNVERIFIED"
    ]


def test_a_decided_goal_id_is_not_accepted_again() -> None:
    assert codes(make_goal("g-1"), snapshot(status()), seen_goal_ids={"g-1"}) == ["GOAL_ID_REUSED"]
    assert codes(make_goal("g-2"), snapshot(status()), seen_goal_ids={"g-1"}) == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"goal_id": " "},
        {"robot_id": ""},
        {"max_speed_mps": math.nan},
        {"max_speed_mps": -0.1},
        {"max_speed_mps": True},
        {"route_zones": (ZONE, ZONE)},
        {"route_zones": ("",)},
        {"waypoints": (Waypoint("w", math.inf, 0.0),)},
        {"waypoints": (Waypoint(" ", 0.0, 0.0),)},
        {"directives": (Directive("", "note", 3),)},
        {"cargo": 5},
    ],
    ids=[
        "goal_id",
        "robot",
        "nan_speed",
        "negative_speed",
        "bool_speed",
        "dup_zone",
        "blank_zone",
        "inf_waypoint",
        "blank_wp",
        "directive",
        "cargo",
    ],
)
def test_malformed_goals_hold(overrides: Mapping[str, Any]) -> None:
    goal = dataclasses.replace(make_goal(), **overrides)
    problem = goal_problem(goal)
    assert problem is not None and problem.startswith("invalid goal")
    assert "GOAL_INVALID" in codes(goal, snapshot(status()))


def test_goal_problem_never_echoes_values() -> None:
    goal = make_goal(robot_id="  ", cargo="secret-cargo-text")
    assert "secret-cargo-text" not in (goal_problem(dataclasses.replace(goal, max_speed_mps=-1.0)) or "")


def test_a_check_that_raises_is_a_hold() -> None:
    class Exploding(dict):  # type: ignore[type-arg]
        def get(self, *_: Any) -> Any:
            raise RuntimeError("boom")

    snap = ZoneSnapshot(NOW, Exploding())
    assert codes(make_goal(), snap) == ["PRECHECK_ERROR"]


def test_review_codes_are_the_unusable_evidence_findings() -> None:
    assert {c.value for c in REVIEW_CODES} == {
        "ZONE_STATUS_MISSING",
        "ZONE_STATUS_STALE",
        "ZONE_STATUS_CONTRADICTORY",
        "INSTRUCTION_UNVERIFIED",
        "RELEASE_UNVERIFIED",
        "RELEASE_SUPERSEDED",
    }
    assert (
        NavFindingCode.GOAL_ID_REUSED not in REVIEW_CODES
        and NavFindingCode.ZONE_OBSTRUCTED not in REVIEW_CODES
    )


@pytest.mark.parametrize("age", [0, -1.0, math.nan, math.inf, True, "5"])
def test_config_rejects_bad_status_age(age: Any) -> None:
    with pytest.raises(ValueError, match="max_status_age_s"):
        NavGateConfig(max_status_age_s=age)


def test_config_hash_follows_every_setting() -> None:
    base = NavGateConfig(authority_issuers=AUTHORITY.pin())
    assert base.config_hash() == NavGateConfig(authority_issuers=AUTHORITY.pin()).config_hash()
    assert (
        base.config_hash()
        != NavGateConfig(authority_issuers=AUTHORITY.pin(), max_status_age_s=6.0).config_hash()
    )
    assert base.config_hash() != NavGateConfig(authority_issuers=SECOND.pin()).config_hash()
    assert len(base.config_hash()) == 64


def test_snapshot_digest_never_contains_a_token() -> None:
    release = reopening(AUTHORITY)
    snap = snapshot(status(instruction=restriction(), release=release))
    assert release.token not in str(snap.to_dict())
    assert snap.digest() == snapshot(status(instruction=restriction(), release=release)).digest()
    assert snap.digest() != snapshot(status(instruction=restriction())).digest()
