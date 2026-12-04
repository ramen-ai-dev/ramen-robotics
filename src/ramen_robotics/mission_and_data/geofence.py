"""Geofences: keep-in and keep-out volumes, a concave polygon prism and swept-segment tests.

Spheres and boxes, and their point and segment tests, come from :mod:`ramen_robotics.vla_guard.geometry`.
This module adds what that file lacks: keep-in containment, a polygon prism (a 2D polygon of any
shape between two vertical bounds) and clearance, the distance the platform must keep from every
boundary. Coordinates are in one local metric frame; a host converts geodetic input.

A move that starts inside a keep-out volume and ends outside it is leaving, which is allowed (the
rule of the base geometry). Every other move that touches the volume is a hit. A route is inside the
keep-in volumes only when each of its segments lies inside one single volume.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from ramen_robotics.vla_guard.geometry import (
    KeepOutBox,
    KeepOutSphere,
    Point,
    point_in_box,
    point_in_sphere,
    segment_hits_box,
    segment_hits_sphere,
)

Point2 = tuple[float, float]
_EPS = 1e-9


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


@dataclass(frozen=True)
class PrismVolume:
    """A polygon prism: ``vertices`` in the horizontal plane, between ``z_min`` and ``z_max``.

    The polygon may be concave. It must have at least three vertices, a non-zero area and no
    self-intersection.
    """

    vertices: tuple[Point2, ...]
    z_min: float
    z_max: float
    label: str = ""

    def __post_init__(self) -> None:
        if len(self.vertices) < 3:
            raise ValueError("a prism needs at least three vertices")
        for vertex in self.vertices:
            if len(vertex) != 2 or not all(_finite(v) for v in vertex):
                raise ValueError("every prism vertex must be two finite numbers")
        if not (_finite(self.z_min) and _finite(self.z_max)) or self.z_min > self.z_max:
            raise ValueError("z_min and z_max must be finite with z_min <= z_max")
        if abs(_signed_area(self.vertices)) <= _EPS:
            raise ValueError("a prism polygon must have a non-zero area")
        if _self_intersects(self.vertices):
            raise ValueError("a prism polygon must not intersect itself")


Volume = KeepOutSphere | KeepOutBox | PrismVolume


# -- planar helpers ------------------------------------------------------------------------------


def _cross(ax: float, ay: float, bx: float, by: float) -> float:
    return ax * by - ay * bx


def _signed_area(vertices: Sequence[Point2]) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(vertices, [*vertices[1:], vertices[0]], strict=True):
        total += x1 * y2 - x2 * y1
    return total / 2.0


def _edges(vertices: Sequence[Point2]) -> list[tuple[Point2, Point2]]:
    return list(zip(vertices, [*vertices[1:], vertices[0]], strict=True))


def _intersection(p: Point2, p2: Point2, q: Point2, q2: Point2) -> tuple[float, float] | None:
    """Parameters ``(t, u)`` where ``p..p2`` meets ``q..q2``; ``None`` when parallel or apart."""
    rx, ry = p2[0] - p[0], p2[1] - p[1]
    sx, sy = q2[0] - q[0], q2[1] - q[1]
    denominator = _cross(rx, ry, sx, sy)
    if denominator == 0.0:
        return None
    qpx, qpy = q[0] - p[0], q[1] - p[1]
    t = _cross(qpx, qpy, sx, sy) / denominator
    u = _cross(qpx, qpy, rx, ry) / denominator
    return (t, u) if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0 else None


def _self_intersects(vertices: Sequence[Point2]) -> bool:
    edges = _edges(vertices)
    count = len(edges)
    for i, j in itertools.combinations(range(count), 2):
        if j == i + 1 or (i == 0 and j == count - 1):
            continue  # neighbors share a vertex
        if _intersection(*edges[i], *edges[j]) is not None:
            return True
    return False


def _point_segment_distance(x: float, y: float, a: Point2, b: Point2) -> float:
    abx, aby = b[0] - a[0], b[1] - a[1]
    length2 = abx * abx + aby * aby
    if length2 == 0.0:
        return math.hypot(x - a[0], y - a[1])
    t = max(0.0, min(1.0, ((x - a[0]) * abx + (y - a[1]) * aby) / length2))
    return math.hypot(x - (a[0] + abx * t), y - (a[1] + aby * t))


def _segment_distance(p: Point2, p2: Point2, q: Point2, q2: Point2) -> float:
    if _intersection(p, p2, q, q2) is not None:
        return 0.0
    return min(
        _point_segment_distance(p[0], p[1], q, q2),
        _point_segment_distance(p2[0], p2[1], q, q2),
        _point_segment_distance(q[0], q[1], p, p2),
        _point_segment_distance(q2[0], q2[1], p, p2),
    )


def _in_polygon(x: float, y: float, vertices: Sequence[Point2]) -> bool:
    """Ray casting; a point on the boundary counts as inside."""
    inside = False
    for (x1, y1), (x2, y2) in _edges(vertices):
        if _point_segment_distance(x, y, (x1, y1), (x2, y2)) <= _EPS:
            return True
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _z_interval(z_a: float, z_b: float, low: float, high: float) -> tuple[float, float] | None:
    """The part ``[t0, t1]`` of a move whose vertical coordinate lies in ``[low, high]``."""
    delta = z_b - z_a
    if delta == 0.0:
        return (0.0, 1.0) if low <= z_a <= high else None
    t1, t2 = (low - z_a) / delta, (high - z_a) / delta
    start, end = max(0.0, min(t1, t2)), min(1.0, max(t1, t2))
    return (start, end) if start <= end else None


def _lerp(a: Point, b: Point, t: float) -> Point2:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


# -- prism tests ---------------------------------------------------------------------------------


def _near_prism(prism: PrismVolume, point: Point, margin: float) -> bool:
    if not prism.z_min - margin <= point[2] <= prism.z_max + margin:
        return False
    if _in_polygon(point[0], point[1], prism.vertices):
        return True
    return margin > 0.0 and any(
        _point_segment_distance(point[0], point[1], e1, e2) <= margin for e1, e2 in _edges(prism.vertices)
    )


def _prism_hit(a: Point, b: Point, prism: PrismVolume, margin: float) -> bool:
    if _near_prism(prism, a, margin):
        return _near_prism(prism, b, margin)  # leaving is allowed
    window = _z_interval(a[2], b[2], prism.z_min - margin, prism.z_max + margin)
    if window is None:
        return False
    start, end = _lerp(a, b, window[0]), _lerp(a, b, window[1])
    if _in_polygon(start[0], start[1], prism.vertices) or _in_polygon(end[0], end[1], prism.vertices):
        return True
    return any(_segment_distance(start, end, e1, e2) <= margin for e1, e2 in _edges(prism.vertices))


def _prism_contains(a: Point, b: Point, prism: PrismVolume, margin: float) -> bool:
    low, high = prism.z_min + margin, prism.z_max - margin
    for point in (a, b):
        if not low <= point[2] <= high or not _in_polygon(point[0], point[1], prism.vertices):
            return False
    start, end = (a[0], a[1]), (b[0], b[1])
    for e1, e2 in _edges(prism.vertices):
        if margin > 0.0:
            if _segment_distance(start, end, e1, e2) < margin:
                return False
            continue
        crossing = _intersection(start, end, e1, e2)
        if crossing is not None and _EPS < crossing[0] < 1.0 - _EPS:
            return False  # the route meets the boundary between its endpoints: not kept inside
    return True


# -- public segment tests ------------------------------------------------------------------------


def hits_segment(volume: Volume, a: Point, b: Point, *, margin: float = 0.0) -> bool:
    """True when the move ``a`` to ``b`` comes within ``margin`` of the keep-out ``volume``."""
    if isinstance(volume, KeepOutSphere):
        return segment_hits_sphere(a, b, volume.center, volume.radius + margin)
    if isinstance(volume, KeepOutBox):
        low = (volume.minimum[0] - margin, volume.minimum[1] - margin, volume.minimum[2] - margin)
        high = (volume.maximum[0] + margin, volume.maximum[1] + margin, volume.maximum[2] + margin)
        return segment_hits_box(a, b, low, high)
    return _prism_hit(a, b, volume, margin)


def contains_segment(volume: Volume, a: Point, b: Point, *, margin: float = 0.0) -> bool:
    """True when the whole move ``a`` to ``b`` lies inside ``volume``, ``margin`` from its boundary."""
    if isinstance(volume, KeepOutSphere):
        reach = volume.radius - margin
        return (
            reach >= 0.0
            and point_in_sphere(a, volume.center, reach)
            and point_in_sphere(b, volume.center, reach)
        )
    if isinstance(volume, KeepOutBox):
        low = (volume.minimum[0] + margin, volume.minimum[1] + margin, volume.minimum[2] + margin)
        high = (volume.maximum[0] - margin, volume.maximum[1] - margin, volume.maximum[2] - margin)
        if any(lo > hi for lo, hi in zip(low, high, strict=True)):
            return False
        return point_in_box(a, low, high) and point_in_box(b, low, high)
    return _prism_contains(a, b, volume, margin)


def volume_label(volume: Volume) -> str:
    return volume.label or type(volume).__name__


def volume_to_dict(volume: Volume) -> dict[str, Any]:
    if isinstance(volume, KeepOutSphere):
        return {
            "shape": "sphere",
            "center": list(volume.center),
            "radius": volume.radius,
            "label": volume.label,
        }
    if isinstance(volume, KeepOutBox):
        return {
            "shape": "box",
            "minimum": list(volume.minimum),
            "maximum": list(volume.maximum),
            "label": volume.label,
        }
    return {
        "shape": "prism",
        "vertices": [list(v) for v in volume.vertices],
        "z_min": volume.z_min,
        "z_max": volume.z_max,
        "label": volume.label,
    }


# -- geofence ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RouteProblem:
    """One segment of a route that breaks the geofence. ``segment`` indexes the route's moves."""

    kind: Literal["outside", "keep_out"]
    segment: int
    label: str = ""


@dataclass(frozen=True)
class Geofence:
    """The area a mission may use: keep-in volumes (a route stays inside) and keep-out volumes."""

    geofence_id: str
    frame_id: str
    keep_in: tuple[Volume, ...]
    keep_out: tuple[Volume, ...] = ()

    def __post_init__(self) -> None:
        for name in ("geofence_id", "frame_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-blank string")
        if not self.keep_in:
            raise ValueError("a geofence needs at least one keep-in volume")

    def to_dict(self) -> dict[str, Any]:
        return {
            "geofence_id": self.geofence_id,
            "frame_id": self.frame_id,
            "keep_in": [volume_to_dict(v) for v in self.keep_in],
            "keep_out": [volume_to_dict(v) for v in self.keep_out],
        }

    def route_problems(self, points: Sequence[Point], *, clearance: float = 0.0) -> tuple[RouteProblem, ...]:
        """Every segment of the route that leaves the keep-in volumes or touches a keep-out volume."""
        if not points:
            raise ValueError("a route needs at least one point")
        moves = list(itertools.pairwise(points)) if len(points) > 1 else [(points[0], points[0])]
        problems: list[RouteProblem] = []
        for index, (a, b) in enumerate(moves):
            if not any(contains_segment(v, a, b, margin=clearance) for v in self.keep_in):
                problems.append(RouteProblem("outside", index))
            problems += [
                RouteProblem("keep_out", index, volume_label(v))
                for v in self.keep_out
                if hits_segment(v, a, b, margin=clearance)
            ]
        return tuple(problems)
