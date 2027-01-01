"""Keep-out volumes and the point and segment tests the chunk filter uses. Standard library only."""

from __future__ import annotations

import math
from dataclasses import dataclass

Point = tuple[float, float, float]


def _finite_num(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _finite_point(point: Point, name: str) -> None:
    if len(point) != 3 or not all(_finite_num(v) for v in point):
        raise ValueError(f"{name} must be three finite numbers")


@dataclass(frozen=True)
class KeepOutSphere:
    """A sphere the tool center point must stay out of. Coordinates are in the envelope's frame."""

    center: Point
    radius: float
    label: str = ""

    def __post_init__(self) -> None:
        _finite_point(self.center, "center")
        if not (_finite_num(self.radius) and self.radius >= 0):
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

    A move that starts inside and exits strictly away from ``center`` is allowed; staying inside
    or crossing closer to ``center`` before exiting is a hit.
    """
    r2 = radius * radius
    if distance_squared(a, center) <= r2:
        if distance_squared(b, center) <= r2:
            return True
        dot = (
            (center[0] - a[0]) * (b[0] - a[0])
            + (center[1] - a[1]) * (b[1] - a[1])
            + (center[2] - a[2]) * (b[2] - a[2])
        )
        return dot > 0.0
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


def scan_segment_volumes(
    prev: Point,
    point: Point,
    moved: float,
    spheres: tuple[tuple[Point, float], ...],
    dynamic: list[tuple[Point, float, str]],
    boxes: tuple[tuple[Point, Point], ...],
    found: set[str],
    keep_out_code: str,
) -> None:
    """Record every keep-out sphere, dynamic obstacle/human, or box hit by ``prev -> point``."""
    x, y, z = point
    half = moved * 0.5
    mx, my, mz = (prev[0] + x) * 0.5, (prev[1] + y) * 0.5, (prev[2] + z) * 0.5
    for center, radius in spheres:
        reach = radius + half
        dx, dy, dz = mx - center[0], my - center[1], mz - center[2]
        if dx * dx + dy * dy + dz * dz <= reach * reach and segment_hits_sphere(prev, point, center, radius):
            found.add(keep_out_code)
            break
    for center, radius, code in dynamic:
        reach = radius + half
        dx, dy, dz = mx - center[0], my - center[1], mz - center[2]
        if dx * dx + dy * dy + dz * dz <= reach * reach and segment_hits_sphere(prev, point, center, radius):
            found.add(code)
    for low, high in boxes:
        if not (
            max(prev[0], x) < low[0]
            or min(prev[0], x) > high[0]
            or max(prev[1], y) < low[1]
            or min(prev[1], y) > high[1]
            or max(prev[2], z) < low[2]
            or min(prev[2], z) > high[2]
        ) and segment_hits_box(prev, point, low, high):
            found.add(keep_out_code)
            break
