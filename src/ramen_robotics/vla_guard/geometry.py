"""Keep-out volumes and the point and segment tests the chunk filter uses. Standard library only."""

from __future__ import annotations

import math
from dataclasses import dataclass

Point = tuple[float, float, float]


def _finite_point(point: Point, name: str) -> None:
    if len(point) != 3 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in point):
        raise ValueError(f"{name} must be three finite numbers")


@dataclass(frozen=True)
class KeepOutSphere:
    """A sphere the tool center point must stay out of. Coordinates are in the envelope's frame."""

    center: Point
    radius: float
    label: str = ""

    def __post_init__(self) -> None:
        _finite_point(self.center, "center")
        if not (isinstance(self.radius, (int, float)) and math.isfinite(self.radius) and self.radius >= 0):
            raise ValueError("radius must be finite and >= 0")


@dataclass(frozen=True)
class KeepOutBox:
    """An axis-aligned box the tool center point must stay out of."""

    minimum: Point
    maximum: Point
    label: str = ""

    def __post_init__(self) -> None:
        _finite_point(self.minimum, "minimum")
        _finite_point(self.maximum, "maximum")
        if any(lo > hi for lo, hi in zip(self.minimum, self.maximum, strict=True)):
            raise ValueError("minimum must not exceed maximum on any axis")


KeepOut = KeepOutSphere | KeepOutBox


def distance_squared(a: Point, b: Point) -> float:
    dx, dy, dz = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    return dx * dx + dy * dy + dz * dz


def point_in_sphere(point: Point, center: Point, radius: float) -> bool:
    return distance_squared(point, center) <= radius * radius


def point_in_box(point: Point, minimum: Point, maximum: Point) -> bool:
    return (
        minimum[0] <= point[0] <= maximum[0]
        and minimum[1] <= point[1] <= maximum[1]
        and minimum[2] <= point[2] <= maximum[2]
    )


def segment_hits_sphere(a: Point, b: Point, center: Point, radius: float) -> bool:
    """True when the move from ``a`` to ``b`` touches the sphere.

    A move that starts inside and ends outside is leaving, which is allowed; every other move
    that touches the sphere, including one that crosses it between waypoints, is a hit.
    """
    r2 = radius * radius
    if distance_squared(a, center) <= r2:
        return distance_squared(b, center) <= r2
    abx, aby, abz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    length2 = abx * abx + aby * aby + abz * abz
    if length2 == 0.0:
        return False
    t = ((center[0] - a[0]) * abx + (center[1] - a[1]) * aby + (center[2] - a[2]) * abz) / length2
    t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
    closest = (a[0] + abx * t, a[1] + aby * t, a[2] + abz * t)
    return distance_squared(closest, center) <= r2


def segment_hits_box(a: Point, b: Point, minimum: Point, maximum: Point) -> bool:
    """True when the move from ``a`` to ``b`` touches the box (a move that leaves it is allowed)."""
    if point_in_box(a, minimum, maximum):
        return point_in_box(b, minimum, maximum)
    t_enter, t_exit = 0.0, 1.0
    for axis in range(3):
        start, delta = a[axis], b[axis] - a[axis]
        low, high = minimum[axis], maximum[axis]
        if delta == 0.0:
            if start < low or start > high:
                return False
            continue
        t1, t2 = (low - start) / delta, (high - start) / delta
        if t1 > t2:
            t1, t2 = t2, t1
        t_enter, t_exit = max(t_enter, t1), min(t_exit, t2)
        if t_enter > t_exit:
            return False
    return True
