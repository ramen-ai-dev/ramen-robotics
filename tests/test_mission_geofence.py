"""Keep-in containment, keep-out sweeps, concave prisms and clearance (pure geometry, offline)."""

from __future__ import annotations

import pytest

from ramen_robotics.mission_and_data import (
    Geofence,
    KeepOutBox,
    KeepOutSphere,
    PrismVolume,
    contains_segment,
    hits_segment,
)

#: A concave prism: a rectangle with a V-shaped notch cut into the top edge.
NOTCHED = PrismVolume(
    ((70.0, 10.0), (90.0, 10.0), (90.0, 30.0), (80.0, 20.0), (70.0, 30.0)), 0.0, 40.0, "yard"
)


def test_sphere_and_box_containment_uses_the_clearance() -> None:
    box = KeepOutBox((0.0, 0.0, 0.0), (10.0, 10.0, 10.0))
    sphere = KeepOutSphere((0.0, 0.0, 0.0), 5.0)
    assert contains_segment(box, (1.0, 1.0, 1.0), (9.0, 9.0, 9.0))
    assert not contains_segment(box, (1.0, 1.0, 1.0), (9.0, 9.0, 9.0), margin=1.5)
    assert not contains_segment(box, (1.0, 1.0, 1.0), (11.0, 5.0, 5.0))
    assert contains_segment(sphere, (0.0, 0.0, 0.0), (3.0, 0.0, 0.0))
    assert not contains_segment(sphere, (0.0, 0.0, 0.0), (4.5, 0.0, 0.0), margin=1.0)
    assert not contains_segment(sphere, (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), margin=6.0)
    assert not contains_segment(
        KeepOutBox((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)), (0.5, 0.5, 0.5), (0.5, 0.5, 0.5), margin=1.0
    )


def test_keep_out_sweep_catches_a_crossing_between_waypoints() -> None:
    sphere = KeepOutSphere((5.0, 0.0, 0.0), 1.0, "mast")
    box = KeepOutBox((4.0, -1.0, -1.0), (6.0, 1.0, 1.0), "block")
    assert hits_segment(sphere, (0.0, 0.0, 0.0), (10.0, 0.0, 0.0))
    assert hits_segment(box, (0.0, 0.0, 0.0), (10.0, 0.0, 0.0))
    assert not hits_segment(sphere, (0.0, 3.0, 0.0), (10.0, 3.0, 0.0))
    assert hits_segment(sphere, (0.0, 3.0, 0.0), (10.0, 3.0, 0.0), margin=2.5)
    assert hits_segment(box, (0.0, 2.0, 0.0), (10.0, 2.0, 0.0), margin=1.5)


def test_a_move_that_leaves_a_keep_out_volume_is_allowed() -> None:
    sphere = KeepOutSphere((0.0, 0.0, 0.0), 2.0)
    assert hits_segment(sphere, (1.0, 0.0, 0.0), (1.5, 0.0, 0.0))  # inside to inside
    assert not hits_segment(sphere, (1.0, 0.0, 0.0), (5.0, 0.0, 0.0))  # inside to outside: leaving
    assert not hits_segment(NOTCHED, (80.0, 15.0, 10.0), (80.0, 15.0, 80.0))  # leaves through the top


def test_prism_hit_concave_and_clearance() -> None:
    assert hits_segment(NOTCHED, (75.0, 35.0, 10.0), (75.0, 15.0, 10.0))  # enters the left arm
    assert not hits_segment(NOTCHED, (80.0, 35.0, 10.0), (80.0, 25.0, 10.0))  # stays in the notch
    through_notch = ((72.0, 29.0, 10.0), (88.0, 29.0, 10.0))
    assert hits_segment(NOTCHED, *through_notch, margin=1.0)  # within 1 m of an arm
    assert not hits_segment(NOTCHED, (73.0, 29.0, 10.0), (87.0, 29.0, 10.0), margin=0.0)
    assert hits_segment(NOTCHED, (60.0, 20.0, 10.0), (100.0, 20.0, 10.0))  # crosses the whole shape


def test_prism_vertical_window() -> None:
    assert not hits_segment(NOTCHED, (80.0, 15.0, 50.0), (60.0, 15.0, 50.0))  # above the prism
    assert hits_segment(NOTCHED, (60.0, 15.0, 50.0), (100.0, 15.0, 30.0))  # descends into it along the way
    assert hits_segment(NOTCHED, (60.0, 15.0, 50.0), (100.0, 15.0, 10.0))  # descends into it
    assert not hits_segment(NOTCHED, (60.0, 15.0, 41.5), (80.0, 15.0, 41.5))
    assert hits_segment(
        NOTCHED, (60.0, 15.0, 41.5), (80.0, 15.0, 41.5), margin=2.0
    )  # within the vertical margin


def test_prism_containment_requires_the_whole_segment_inside() -> None:
    assert contains_segment(NOTCHED, (75.0, 15.0, 10.0), (85.0, 15.0, 10.0))
    assert not contains_segment(
        NOTCHED, (75.0, 24.0, 10.0), (85.0, 24.0, 10.0)
    )  # both ends inside, notch between
    assert not contains_segment(NOTCHED, (75.0, 15.0, 10.0), (95.0, 15.0, 10.0))
    assert not contains_segment(NOTCHED, (75.0, 15.0, 10.0), (85.0, 15.0, 50.0))  # above the top bound
    assert contains_segment(NOTCHED, (75.0, 15.0, 10.0), (85.0, 15.0, 10.0), margin=4.0)
    assert not contains_segment(NOTCHED, (75.0, 15.0, 10.0), (85.0, 15.0, 10.0), margin=6.0)
    assert contains_segment(NOTCHED, (75.0, 15.0, 10.0), (75.0, 15.0, 10.0))  # a single point


@pytest.mark.parametrize(
    "build",
    [
        lambda: PrismVolume(((0.0, 0.0), (1.0, 0.0)), 0.0, 1.0),
        lambda: PrismVolume(((0.0, 0.0), (1.0, 0.0), (2.0, 0.0)), 0.0, 1.0),
        lambda: PrismVolume(((0.0, 0.0), (1.0, 1.0), (1.0, 0.0), (0.0, 1.0)), 0.0, 1.0),
        lambda: PrismVolume(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0)), 2.0, 1.0),
        lambda: PrismVolume(((0.0, 0.0), (1.0, 0.0), (float("nan"), 1.0)), 0.0, 1.0),
    ],
)
def test_prism_rejects_a_degenerate_shape(build: object) -> None:
    with pytest.raises(ValueError):
        build()  # type: ignore[operator]


def test_geofence_reports_outside_and_keep_out_segments() -> None:
    fence = Geofence(
        "GF",
        "frame",
        keep_in=(KeepOutBox((0.0, 0.0, 0.0), (100.0, 100.0, 60.0)),),
        keep_out=(KeepOutSphere((50.0, 50.0, 10.0), 8.0, "mast"),),
    )
    clean = [(10.0, 10.0, 10.0), (30.0, 10.0, 10.0)]
    assert fence.route_problems(clean) == ()
    route = [(10.0, 10.0, 10.0), (50.0, 50.0, 10.0), (120.0, 50.0, 10.0)]
    kinds = [(p.kind, p.segment, p.label) for p in fence.route_problems(route)]
    assert ("keep_out", 0, "mast") in kinds
    assert ("outside", 1, "") in kinds
    assert fence.route_problems([(10.0, 10.0, 10.0)]) == ()
    assert [p.kind for p in fence.route_problems([(150.0, 10.0, 10.0)])] == ["outside"]
    with pytest.raises(ValueError):
        fence.route_problems([])


def test_geofence_validates_its_fields() -> None:
    with pytest.raises(ValueError):
        Geofence("", "frame", keep_in=(KeepOutBox((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)),))
    with pytest.raises(ValueError):
        Geofence("GF", "frame", keep_in=())
    assert Geofence("GF", "frame", keep_in=(NOTCHED,)).to_dict()["keep_in"][0]["shape"] == "prism"


def test_a_route_inside_two_overlapping_volumes_must_fit_one_of_them() -> None:
    left = KeepOutBox((0.0, 0.0, 0.0), (10.0, 10.0, 10.0))
    right = KeepOutBox((8.0, 0.0, 0.0), (20.0, 10.0, 10.0))
    fence = Geofence("GF", "frame", keep_in=(left, right))
    assert fence.route_problems([(1.0, 5.0, 5.0), (9.0, 5.0, 5.0), (19.0, 5.0, 5.0)]) == ()
    assert [p.segment for p in fence.route_problems([(1.0, 5.0, 5.0), (19.0, 5.0, 5.0)])] == [0]
