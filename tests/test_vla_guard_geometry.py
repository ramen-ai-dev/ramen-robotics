"""vla_guard geometry and model records."""

from __future__ import annotations

import dataclasses
import math

import pytest

from ramen_robotics.vla_guard import (
    ActionChunk,
    GuardLimits,
    KeepOutBox,
    KeepOutSphere,
    chunk_from_arrays,
)
from ramen_robotics.vla_guard import geometry as g


def test_sphere_and_box_validate_their_inputs() -> None:
    with pytest.raises(ValueError, match="radius"):
        KeepOutSphere((0, 0, 0), -1.0)
    with pytest.raises(ValueError, match="center"):
        KeepOutSphere((0, 0, math.nan), 1.0)
    with pytest.raises(ValueError, match="minimum"):
        KeepOutBox((0, 0), (1, 1, 1))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="exceed"):
        KeepOutBox((1, 0, 0), (0, 1, 1))


def test_point_tests_include_the_boundary() -> None:
    assert g.point_in_sphere((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), 1.0)
    assert not g.point_in_sphere((1.0001, 0.0, 0.0), (0.0, 0.0, 0.0), 1.0)
    assert g.point_in_box((1.0, 1.0, 1.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
    assert not g.point_in_box((1.0, 1.0, 1.01), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0))


@pytest.mark.parametrize(
    ("a", "b", "hit"),
    [
        ((-2.0, 0.0, 0.0), (2.0, 0.0, 0.0), True),  # crosses between waypoints
        ((-2.0, 1.5, 0.0), (2.0, 1.5, 0.0), False),  # passes outside
        ((-2.0, 1.0, 0.0), (2.0, 1.0, 0.0), True),  # grazes the surface
        ((0.0, 0.0, 0.0), (0.5, 0.0, 0.0), True),  # stays inside
        ((0.5, 0.0, 0.0), (3.0, 0.0, 0.0), False),  # leaving is allowed
        ((3.0, 0.0, 0.0), (0.5, 0.0, 0.0), True),  # entering
        ((2.0, 0.0, 0.0), (2.0, 0.0, 0.0), False),  # no movement, outside
    ],
)
def test_segment_against_a_sphere(a: g.Point, b: g.Point, hit: bool) -> None:
    assert g.segment_hits_sphere(a, b, (0.0, 0.0, 0.0), 1.0) is hit


@pytest.mark.parametrize(
    ("a", "b", "hit"),
    [
        ((-1.0, 0.5, 0.5), (2.0, 0.5, 0.5), True),  # passes through
        ((-1.0, 2.0, 0.5), (2.0, 2.0, 0.5), False),  # misses
        ((0.5, 0.5, 0.5), (0.6, 0.5, 0.5), True),  # stays inside
        ((0.5, 0.5, 0.5), (3.0, 0.5, 0.5), False),  # leaving is allowed
        ((-1.0, 0.5, 0.5), (-0.5, 0.5, 0.5), False),  # stops short
        ((-1.0, 0.5, 0.5), (0.0, 0.5, 0.5), True),  # touches a face
        ((0.5, -1.0, 0.5), (0.5, -1.0, 2.0), False),  # parallel to a slab, outside it
    ],
)
def test_segment_against_a_box(a: g.Point, b: g.Point, hit: bool) -> None:
    assert g.segment_hits_box(a, b, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)) is hit


@pytest.mark.parametrize(
    "changes",
    [
        {"max_tcp_speed_mps": 0.0},
        {"max_force": float("nan")},
        {"min_human_separation_m": -0.1},
        {"frame_id": " "},
        {"max_perception_age_s": 0.0},
        {"joint_limits": ((1.0, -1.0),)},
        {"joint_limits": ((-0.01, 0.01),), "joint_margin": 0.05},
    ],
)
def test_limits_are_validated_at_construction(changes: dict[str, object]) -> None:
    base = {"max_tcp_speed_mps": 1.0, "max_force": 10.0, "min_human_separation_m": 0.5}
    with pytest.raises(ValueError, match=r"must|needs"):
        GuardLimits(**{**base, **changes})  # type: ignore[arg-type]


class _Array:
    """Stands in for an array type: only ``tolist`` is used, nothing is imported."""

    def __init__(self, rows: object) -> None:
        self._rows = rows

    def tolist(self) -> object:
        return self._rows


def test_chunk_from_arrays_accepts_lists_and_array_likes() -> None:
    plain = chunk_from_arrays("base", 0.02, [[0.0, 0.0, 0.0], [0.1, 0.0, 0.0]], forces=[1.0, 2.0])
    wrapped = chunk_from_arrays(
        "base",
        0.02,
        _Array([[0.0, 0.0, 0.0], [0.1, 0.0, 0.0]]),
        joint_positions=_Array([[0.1, 0.2], [0.3, 0.4]]),
        tcp_speeds_mps=_Array([0.1, 0.2]),
        forces=_Array([1.0, 2.0]),
        chunk_id="c1",
    )
    assert plain.tcp_positions == wrapped.tcp_positions == ((0.0, 0.0, 0.0), (0.1, 0.0, 0.0))
    assert wrapped.joint_positions == ((0.1, 0.2), (0.3, 0.4)) and wrapped.tcp_speeds_mps == (0.1, 0.2)
    assert plain.forces == wrapped.forces == (1.0, 2.0) and wrapped.chunk_id == "c1"
    assert isinstance(wrapped, ActionChunk)
    with pytest.raises(dataclasses.FrozenInstanceError):
        wrapped.dt_s = 1.0  # type: ignore[misc]
