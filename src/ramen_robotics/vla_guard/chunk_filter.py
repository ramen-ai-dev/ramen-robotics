"""System 1: the local chunk filter. Standard library only, no network, no gate calls.

Every action chunk is checked against the active :class:`SkillEnvelope` before it reaches the
controller. With no valid unexpired envelope the filter holds.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Literal, Protocol

from .geometry import KeepOutBox, KeepOutSphere, Point, scan_segment_volumes
from .model import (
    DEFAULT_REVOKE_CODES,
    ActionChunk,
    ChunkResult,
    RobotState,
    SkillEnvelope,
    ViolationCode,
)

_NO_ENVELOPE = ViolationCode.NO_ENVELOPE.value
_EXPIRED = ViolationCode.ENVELOPE_EXPIRED.value
_FRAME = ViolationCode.FRAME_MISMATCH.value
_MALFORMED = ViolationCode.CHUNK_MALFORMED.value
_NON_FINITE = ViolationCode.NON_FINITE.value
_STALE = ViolationCode.STALE_PERCEPTION.value
_NO_SEPARATION = ViolationCode.SEPARATION_UNKNOWN.value
_SPEED = ViolationCode.SPEED_EXCEEDED.value
_FORCE = ViolationCode.FORCE_EXCEEDED.value
_KEEP_OUT = ViolationCode.KEEP_OUT.value
_HUMAN = ViolationCode.HUMAN_SEPARATION.value
_JOINT = ViolationCode.JOINT_LIMIT.value
_CLAMPABLE = frozenset({_SPEED, _JOINT})
_DILATION_SLACK = 1.0 + 1e-9

_isfinite = math.isfinite
_dist = math.dist


def _fnum(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and _isfinite(value)


class _Issuer:
    """Capability held by the skill gate; keeps envelopes from being installed by accident."""


ISSUER = _Issuer()


class EnvelopeSlot:
    """The one place the active envelope lives. System 2 installs it; System 1 reads it."""

    def __init__(self) -> None:
        self._envelope: SkillEnvelope | None = None
        self._lock = threading.Lock()

    def current(self) -> SkillEnvelope | None:
        return self._envelope

    def install(self, envelope: SkillEnvelope, *, issuer: object) -> None:
        if issuer is not ISSUER:
            raise PermissionError("only the skill gate installs envelopes")
        self._envelope = envelope

    def revoke(self, envelope_id: str | None = None) -> bool:
        """Drop the active envelope (or only the one named). Returns whether something was dropped."""
        with self._lock:
            current = self._envelope
            if current is None or (envelope_id is not None and current.envelope_id != envelope_id):
                return False
            self._envelope = None
            return True


class HoldSink(Protocol):
    """Receives every filtered hold; it must return immediately."""

    def offer(
        self,
        envelope: SkillEnvelope,
        violations: tuple[str, ...],
        peak_speed: float,
        peak_force: float,
        steps: int,
    ) -> None: ...


@dataclass(frozen=True)
class _Compiled:
    envelope_id: str
    spheres: tuple[tuple[Point, float], ...]
    boxes: tuple[tuple[Point, Point], ...]
    joint_low: tuple[float, ...] | None
    joint_high: tuple[float, ...] | None


def _compile(envelope: SkillEnvelope) -> _Compiled:
    spheres = tuple((v.center, v.radius) for v in envelope.keep_out if isinstance(v, KeepOutSphere))
    boxes = tuple((v.minimum, v.maximum) for v in envelope.keep_out if isinstance(v, KeepOutBox))
    limits, margin = envelope.joint_limits, envelope.joint_margin
    return _Compiled(
        envelope.envelope_id,
        spheres,
        boxes,
        None if limits is None else tuple(low + margin for low, _ in limits),
        None if limits is None else tuple(high - margin for _, high in limits),
    )


def _valid_point(point: Sequence[float]) -> bool:
    return len(point) == 3 and _fnum(point[0]) and _fnum(point[1]) and _fnum(point[2])


class ChunkFilter:
    """Check each chunk against the envelope in the slot. Thread-safe for concurrent readers."""

    def __init__(
        self,
        slot: EnvelopeSlot,
        *,
        reporter: HoldSink | None = None,
        clock: Callable[[], float] = time.monotonic,
        forward_kinematics: Callable[[Sequence[float]], Point] | None = None,
        revoke_on: Iterable[str] = DEFAULT_REVOKE_CODES,
    ) -> None:
        self._slot = slot
        self._reporter = reporter
        self._clock = clock
        self._fk = forward_kinematics
        self._revoke_on = frozenset(revoke_on)
        self._compiled: _Compiled | None = None

    def filter_chunk(self, chunk: ActionChunk, state: RobotState) -> ChunkResult:
        started = time.perf_counter_ns()
        envelope = self._slot.current()
        if envelope is None:
            return self._finish(started, "hold", None, {_NO_ENVELOPE}, None)
        now = self._clock()
        if not (_fnum(now) and now < envelope.expires_at):
            return self._finish(started, "hold", None, {_EXPIRED}, envelope)
        if chunk.frame_id != envelope.frame_id:
            return self._finish(started, "hold", None, {_FRAME}, envelope)
        context: set[str] = set()
        if state.humans is None:
            context.add(_NO_SEPARATION)
        if not (_fnum(state.perceived_at) and abs(now - state.perceived_at) <= envelope.max_perception_age_s):
            context.add(_STALE)
        if context:
            return self._finish(started, "hold", None, context, envelope)
        compiled = self._compiled
        if compiled is None or compiled.envelope_id != envelope.envelope_id:
            compiled = self._compiled = _compile(envelope)
        try:
            found, peak_speed, peak_force = self._scan(envelope, compiled, chunk, state)
        except (TypeError, ValueError, IndexError, AttributeError):
            return self._finish(started, "hold", None, {_MALFORMED}, envelope)
        if not found:
            return self._finish(started, "pass", chunk, found, envelope, peak_speed, peak_force)
        clamped = (
            self._clamp(envelope, compiled, chunk, state, found, peak_speed) if found <= _CLAMPABLE else None
        )
        if clamped is None:
            return self._finish(
                started, "hold", None, found, envelope, peak_speed, peak_force, len(chunk.tcp_positions)
            )
        return self._finish(started, "clamp", clamped, found, envelope, peak_speed, peak_force)

    def hold_chunk(self, state: RobotState, like: ActionChunk) -> ActionChunk:
        """A chunk shaped like ``like`` that stays where the robot is, with zero speed and force."""
        n = len(like.tcp_positions)
        joints = None if state.joint_positions is None else (tuple(state.joint_positions),) * n
        return ActionChunk(
            like.frame_id, like.dt_s, (state.tcp_position,) * n, joints, (0.0,) * n, (0.0,) * n, like.chunk_id
        )

    def _finish(
        self,
        started: int,
        action: Literal["pass", "clamp", "hold"],
        chunk: ActionChunk | None,
        found: set[str],
        envelope: SkillEnvelope | None,
        peak_speed: float = 0.0,
        peak_force: float = 0.0,
        steps: int = 0,
    ) -> ChunkResult:
        violations = tuple(sorted(found))
        if action == "hold" and envelope is not None and found & self._revoke_on:
            self._slot.revoke(envelope.envelope_id)
        if action != "pass" and violations and envelope is not None and self._reporter is not None:
            self._reporter.offer(envelope, violations, peak_speed, peak_force, steps)
        eid = None if envelope is None else envelope.envelope_id
        elapsed = (time.perf_counter_ns() - started) / 1000.0
        return ChunkResult(action, chunk, violations, eid, elapsed, peak_speed, peak_force)

    def _scan(
        self, envelope: SkillEnvelope, compiled: _Compiled, chunk: ActionChunk, state: RobotState
    ) -> tuple[set[str], float, float]:
        tcp, dt = chunk.tcp_positions, chunk.dt_s
        count = len(tcp)
        speeds, forces, joints = chunk.tcp_speeds_mps, chunk.forces, chunk.joint_positions
        if count == 0 or not (_fnum(dt) and dt > 0):
            raise ValueError("chunk needs steps and a positive step interval")
        if (speeds is not None and len(speeds) != count) or (forces is not None and len(forces) != count):
            raise ValueError("optional arrays must match the step count")
        limit_low, limit_high = compiled.joint_low, compiled.joint_high
        if limit_low is not None:
            if joints is None or len(joints) != count:
                raise ValueError("joint limits are set but the chunk has no joint targets")
        elif joints is not None and len(joints) != count:
            raise ValueError("joint targets must match the step count")
        prev = state.tcp_position
        if len(prev) != 3:
            raise ValueError("tcp_position must have 3 coordinates")
        if not _valid_point(prev):
            return {_NON_FINITE}, 0.0, 0.0
        separation = envelope.min_human_separation_m
        dynamic: list[tuple[Point, float, str]] = []
        for obj, code, extra in (
            *((h, _HUMAN, separation) for h in (state.humans or ())),
            *((o, _KEEP_OUT, 0.0) for o in state.obstacles),
        ):
            if not (_valid_point(obj.position) and _fnum(obj.radius) and obj.radius >= 0):
                return {_NON_FINITE}, 0.0, 0.0
            dynamic.append((obj.position, extra + obj.radius, code))
        found: set[str] = set()
        vmax, fmax = envelope.max_tcp_speed_mps, envelope.max_force
        step_limit = vmax * dt
        spheres, boxes = compiled.spheres, compiled.boxes
        peak_speed = peak_force = 0.0
        for index in range(count):
            point = tcp[index]
            x, y, z = point
            if isinstance(x, bool) or isinstance(y, bool) or isinstance(z, bool):
                raise ValueError("coordinates must not be booleans")
            if not (_isfinite(x) and _isfinite(y) and _isfinite(z)):
                found.add(_NON_FINITE)
                break
            moved = _dist(prev, point)
            speed = moved / dt
            if speed > peak_speed:
                peak_speed = speed
            if moved > step_limit:
                found.add(_SPEED)
            if speeds is not None:
                commanded = speeds[index]
                if isinstance(commanded, bool) or not isinstance(commanded, (int, float)):
                    raise ValueError("speed must be a number")
                if not _isfinite(commanded):
                    found.add(_NON_FINITE)
                    break
                if commanded < 0:
                    raise ValueError("speed must be non-negative")
                if commanded > peak_speed:
                    peak_speed = commanded
                if commanded > vmax:
                    found.add(_SPEED)
            if forces is not None:
                raw_force = forces[index]
                if isinstance(raw_force, bool) or not isinstance(raw_force, (int, float)):
                    raise ValueError("force must be a number")
                load = abs(raw_force)
                if not _isfinite(load):
                    found.add(_NON_FINITE)
                    break
                if load > peak_force:
                    peak_force = load
                if load > fmax:
                    found.add(_FORCE)
            if spheres or dynamic or boxes:
                scan_segment_volumes(prev, point, moved, spheres, dynamic, boxes, found, _KEEP_OUT)
            if limit_low is not None and limit_high is not None and joints is not None:
                row = joints[index]
                if len(row) != len(limit_low):
                    raise ValueError("joint row width differs from the joint limits")
                for joint in range(len(limit_low)):
                    value = row[joint]
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        raise ValueError("joint value must be a number")
                    if not _isfinite(value):
                        found.add(_NON_FINITE)
                        break
                    if value < limit_low[joint] or value > limit_high[joint]:
                        found.add(_JOINT)
            prev = point
        return found, peak_speed, peak_force

    def _clamp(
        self,
        envelope: SkillEnvelope,
        compiled: _Compiled,
        chunk: ActionChunk,
        state: RobotState,
        found: set[str],
        peak_speed: float,
    ) -> ActionChunk | None:
        if _SPEED in found and not envelope.allow_speed_clamp:
            return None
        if _JOINT in found and not (envelope.allow_joint_clamp and self._fk is not None):
            return None
        adjusted = chunk
        if _JOINT in found and compiled.joint_low is not None and compiled.joint_high is not None:
            low, high = compiled.joint_low, compiled.joint_high
            assert chunk.joint_positions is not None and self._fk is not None
            rows, points = [], []
            for row, point in zip(chunk.joint_positions, chunk.tcp_positions, strict=True):
                clipped = tuple(min(max(v, low[j]), high[j]) for j, v in enumerate(row))
                rows.append(clipped)
                points.append(self._fk(clipped) if clipped != tuple(row) else point)
            adjusted = replace(chunk, joint_positions=tuple(rows), tcp_positions=tuple(points))
            peak_speed = (
                max(
                    (_dist(a, b) for a, b in zip((state.tcp_position, *points), points, strict=False)),
                    default=0.0,
                )
                / chunk.dt_s
            )
        if _SPEED in found:
            factor = max(peak_speed / envelope.max_tcp_speed_mps, 1.0) * _DILATION_SLACK
            speeds = adjusted.tcp_speeds_mps
            adjusted = replace(
                adjusted,
                dt_s=adjusted.dt_s * factor,
                tcp_speeds_mps=None if speeds is None else tuple(v / factor for v in speeds),
            )
        try:
            again, _, _ = self._scan(envelope, compiled, adjusted, state)
        except (TypeError, ValueError, IndexError, AttributeError):
            return None
        return adjusted if not again else None
