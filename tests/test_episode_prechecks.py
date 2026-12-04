"""Layer 1 episode screen: every finding code, with zero requests (offline)."""

from __future__ import annotations

import math
from typing import Any

import pytest

import ramen_robotics.mission_and_data.episodes as episodes_module
from ramen_robotics.mission_and_data import (
    RECORDABLE_EPISODE_CODES,
    Episode,
    EpisodeFindingCode,
    EpisodeLimits,
    KeepOutBox,
    KeepOutSphere,
    check_episode,
)
from tests.fakes_episodes import LIMITS, make_episode


def codes(episode: Episode, limits: EpisodeLimits = LIMITS, **kw: Any) -> set[str]:
    return {finding.code.value for finding in check_episode(episode, limits, **kw)}


def test_a_clean_episode_has_no_findings() -> None:
    assert check_episode(make_episode(), LIMITS) == ()


def test_text_findings() -> None:
    assert codes(make_episode(text={"task": "  ", "annotation": ""})) == {"TEXT_MISSING"}
    assert codes(make_episode(text={})) == {"TEXT_MISSING"}
    assert codes(make_episode(text={})) == {"TEXT_MISSING"}
    assert codes(make_episode(text={"task": "x" * 1600})) == {"TEXT_OVERSIZE"}
    assert codes(make_episode(text={"task": "é" * 800})) == {"TEXT_OVERSIZE"}  # bytes, not characters
    assert codes(
        make_episode(text={"task": 5}),
    ) == {"EPISODE_INVALID"}  # type: ignore[dict-item]
    assert codes(make_episode(text={" ": "x"})) == {"EPISODE_INVALID"}
    assert codes(make_episode(text={}), EpisodeLimits(require_text=False)) == set()


def test_identity_findings() -> None:
    assert codes(Episode(" ", {"task": "x"})) == {"EPISODE_INVALID"}
    assert codes(make_episode("ep-1"), seen_ids={"ep-1"}) == {"DUPLICATE_ID"}
    unreadable = Episode("ep-2", {"task": "x"}, problem="unreadable fields: trajectory (list of samples)")
    found = check_episode(unreadable, LIMITS)
    assert [f.code for f in found] == [EpisodeFindingCode.EPISODE_INVALID] and "trajectory" in found[0].detail


def test_path_findings() -> None:
    assert codes(make_episode(path=((0.0, 0.0, 0.0), (math.nan, 0.0, 0.0)))) == {"PATH_INVALID"}
    assert codes(make_episode(path=((0.0, 0.0, 0.0), (math.inf, 0.0, 0.0)))) == {"PATH_INVALID"}
    assert codes(make_episode(path=((0.0, 0.0),))) == {"PATH_INVALID"}  # type: ignore[arg-type]


def test_speed_is_checked_against_the_time_step() -> None:
    fast = make_episode(path=((0.0, 0.0, 0.0), (3.0, 0.0, 0.0)), dt_s=1.0)
    assert codes(fast) == {"SPEED_EXCEEDED"}
    assert codes(make_episode(path=((0.0, 0.0, 0.0), (3.0, 0.0, 0.0)), dt_s=10.0)) == set()
    assert codes(make_episode(dt_s=None)) == {"TIMEBASE_INVALID"}
    assert codes(make_episode(dt_s=0.0)) == {"TIMEBASE_INVALID"}
    assert codes(make_episode(dt_s=math.nan)) == {"TIMEBASE_INVALID"}
    assert codes(make_episode(dt_s=None), EpisodeLimits()) == set()  # no speed limit, no time step needed


def test_keep_out_and_workspace_sweeps_catch_a_crossing_between_samples() -> None:
    through = make_episode(path=((3.0, 5.0, 0.0), (7.0, 5.0, 0.0)), dt_s=10.0)
    assert codes(through) == {"KEEP_OUT_INTERSECTION"}
    near = make_episode(path=((3.0, 7.0, 0.0), (7.0, 7.0, 0.0)), dt_s=10.0)
    assert codes(near) == set()
    assert codes(near, EpisodeLimits(keep_out=(KeepOutSphere((5.0, 5.0, 0.0), 1.0),), clearance_m=1.5)) == {
        "KEEP_OUT_INTERSECTION"
    }
    box = KeepOutBox((-1.0, -1.0, -1.0), (1.0, 1.0, 1.0))
    work = EpisodeLimits(workspace=(box,))
    assert codes(make_episode(path=((0.0, 0.0, 0.0), (0.5, 0.5, 0.0))), work) == set()
    assert codes(make_episode(path=((0.0, 0.0, 0.0), (2.0, 0.0, 0.0))), work) == {"OUTSIDE_WORKSPACE"}


def test_findings_name_indices_and_limits_never_text() -> None:
    episode = make_episode(
        text={"task": "SECRET-TEXT " * 200}, path=((3.0, 5.0, 0.0), (7.0, 5.0, 0.0)), dt_s=0.1
    )
    details = " ".join(f.detail for f in check_episode(episode, LIMITS))
    assert "SECRET-TEXT" not in details and "fixture" in details


def test_a_check_that_raises_is_a_rejection(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(episodes_module, "_path", broken)
    found = check_episode(make_episode(), LIMITS)
    assert [(f.code.value, f.detail) for f in found] == [("PRECHECK_ERROR", "RuntimeError")]


def test_recordable_codes_are_the_content_derived_ones() -> None:
    assert {
        EpisodeFindingCode.SPEED_EXCEEDED,
        EpisodeFindingCode.KEEP_OUT_INTERSECTION,
        EpisodeFindingCode.OUTSIDE_WORKSPACE,
    } == RECORDABLE_EPISODE_CODES


def test_digests_track_what_was_read() -> None:
    base = make_episode()
    assert base.text_digest() == make_episode().text_digest()
    assert base.text_digest() != make_episode(text={"task": "other"}).text_digest()
    moved = make_episode(path=((0.0, 0.0, 0.0), (0.1, 0.0, 0.0), (0.3, 0.1, 0.0)))
    assert base.text_digest() == moved.text_digest() and base.content_digest() != moved.content_digest()
    assert base.summary() == {"episode_id": "ep-1", "text_fields": ["annotation", "task"], "path_samples": 3}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_speed_mps": -1.0},
        {"max_speed_mps": math.nan},
        {"clearance_m": -0.1},
        {"max_text_bytes": 0},
        {"max_text_bytes": True},
    ],
)
def test_limits_are_validated(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        EpisodeLimits(**kwargs)
