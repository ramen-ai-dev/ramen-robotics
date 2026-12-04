"""System 1: the local chunk filter. Standard library only, no network, no gate calls.

Every action chunk is checked against the active :class:`SkillEnvelope` before it reaches the
controller. With no valid unexpired envelope the filter holds. The hot path reads one reference,
does arithmetic and returns a result; recording a hold for later review is handed to an optional
reporter that only appends to a bounded queue.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Literal, Protocol

from .geometry import KeepOutBox, KeepOutSphere, Point, segment_hits_box, segment_hits_sphere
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


class _Issuer:
    """Capability held by the skill gate; it keeps an envelope from being installed by accident."""


ISSUER = _Issuer()


class EnvelopeSlot:
    """The one place the active envelope lives. System 2 installs it; System 1 reads it.

    ``install`` needs the skill gate's issuer capability, so an envelope is not created by code that
    skipped the gate. This guards against mistakes, not against code that is determined to cheat.
    """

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
    limits = envelope.joint_limits
    margin = envelope.joint_margin
    return _Compiled(
        envelope.envelope_id,
        spheres,
        boxes,
        None if limits is None else tuple(low + margin for low, _ in limits),
        None if limits is None else tuple(high - margin for _, high in limits),
    )


class ChunkFilter:
    """Check each chunk against the envelope in the slot. Thread-safe for concurrent readers.

    ``forward_kinematics`` maps one joint row to a TCP point. It is only used to re-derive TCP
    positions after a joint clamp; without it a joint clamp is a hold.
    """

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
        if not (now < envelope.expires_at):
            return self._finish(started, "hold", None, {_EXPIRED}, envelope)
        if chunk.frame_id != envelope.frame_id:
            return self._finish(started, "hold", None, {_FRAME}, envelope)
        context: set[str] = set()
        if state.humans is None:
            context.add(_NO_SEPARATION)
        if not (now - state.perceived_at <= envelope.max_perception_age_s):  # also catches NaN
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
        if not found <= _CLAMPABLE:
            return self._finish(
                started, "hold", None, found, envelope, peak_speed, peak_force, len(chunk.tcp_positions)
            )
        clamped = self._clamp(envelope, compiled, chunk, state, found, peak_speed)
        if clamped is None:
            return self._finish(
                started, "hold", None, found, envelope, peak_speed, peak_force, len(chunk.tcp_positions)
            )
        return self._finish(started, "clamp", clamped, found, envelope, peak_speed, peak_force)

    def hold_chunk(self, state: RobotState, like: ActionChunk) -> ActionChunk:
        """A chunk shaped like ``like`` that stays where the robot is, with zero speed and force."""
        steps = len(like.tcp_positions)
        joints = None
        if state.joint_positions is not None:
            row = tuple(state.joint_positions)
            joints = tuple(row for _ in range(steps))
        return ActionChunk(
            frame_id=like.frame_id,
            dt_s=like.dt_s,
            tcp_positions=tuple(state.tcp_position for _ in range(steps)),
            joint_positions=joints,
            tcp_speeds_mps=tuple(0.0 for _ in range(steps)),
            forces=tuple(0.0 for _ in range(steps)),
            chunk_id=like.chunk_id,
        )

    # -- internals -----------------------------------------------------------------------------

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
        return ChunkResult(
            action,
            chunk,
            violations,
            None if envelope is None else envelope.envelope_id,
            (time.perf_counter_ns() - started) / 1000.0,
            peak_speed,
            peak_force,
        )

    def _scan(
        self, envelope: SkillEnvelope, compiled: _Compiled, chunk: ActionChunk, state: RobotState
    ) -> tuple[set[str], float, float]:
        tcp, dt = chunk.tcp_positions, chunk.dt_s
        count = len(tcp)
        speeds, forces, joints = chunk.tcp_speeds_mps, chunk.forces, chunk.joint_positions
        if count == 0 or not (isinstance(dt, (int, float)) and _isfinite(dt) and dt > 0):
            raise ValueError("chunk needs steps and a positive step interval")
        if (speeds is not None and len(speeds) != count) or (forces is not None and len(forces) != count):
            raise ValueError("optional arrays must match the step count")
        limit_low, limit_high = compiled.joint_low, compiled.joint_high
        if limit_low is not None:
            if joints is None or len(joints) != count:
                raise ValueError("joint limits are set but the chunk has no joint targets")
        elif joints is not None and len(joints) != count:
            raise ValueError("joint targets must match the step count")
        found: set[str] = set()
        vmax, fmax = envelope.max_tcp_speed_mps, envelope.max_force
        step_limit = vmax * dt
        separation = envelope.min_human_separation_m
        humans = state.humans or ()
        dynamic: list[tuple[Point, float, str]] = [
            (h.position, separation + h.radius, _HUMAN) for h in humans
        ]
        dynamic += [(o.position, o.radius, _KEEP_OUT) for o in state.obstacles]
        spheres = compiled.spheres
        boxes = compiled.boxes
        peak_speed = peak_force = 0.0
        prev = state.tcp_position
        for index in range(count):
            point = tcp[index]
            x, y, z = point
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
                if not _isfinite(commanded):
                    found.add(_NON_FINITE)
                    break
                if commanded > peak_speed:
                    peak_speed = commanded
                if commanded > vmax:
                    found.add(_SPEED)
            if forces is not None:
                load = abs(forces[index])
                if not _isfinite(load):
                    found.add(_NON_FINITE)
                    break
                if load > peak_force:
                    peak_force = load
                if load > fmax:
                    found.add(_FORCE)
            if spheres or dynamic or boxes:
                half = moved * 0.5
                mx, my, mz = (prev[0] + x) * 0.5, (prev[1] + y) * 0.5, (prev[2] + z) * 0.5
                for center, radius in spheres:
                    reach = radius + half
                    dx, dy, dz = mx - center[0], my - center[1], mz - center[2]
                    if dx * dx + dy * dy + dz * dz <= reach * reach and segment_hits_sphere(
                        prev, point, center, radius
                    ):
                        found.add(_KEEP_OUT)
                        break
                for center, radius, code in dynamic:
                    reach = radius + half
                    dx, dy, dz = mx - center[0], my - center[1], mz - center[2]
                    if dx * dx + dy * dy + dz * dz <= reach * reach and segment_hits_sphere(
                        prev, point, center, radius
                    ):
                        found.add(code)
                for low, high in boxes:
                    if (
                        max(prev[0], x) < low[0]
                        or min(prev[0], x) > high[0]
                        or max(prev[1], y) < low[1]
                        or min(prev[1], y) > high[1]
                        or max(prev[2], z) < low[2]
                        or min(prev[2], z) > high[2]
                    ):
                        continue
                    if segment_hits_box(prev, point, low, high):
                        found.add(_KEEP_OUT)
                        break
            if limit_low is not None and limit_high is not None and joints is not None:
                row = joints[index]
                if len(row) != len(limit_low):
                    raise ValueError("joint row width differs from the joint limits")
                for joint in range(len(limit_low)):
                    value = row[joint]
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
        """A clamped copy of ``chunk``, or ``None`` when a clamp is not allowed or cannot be verified."""
        if _SPEED in found and not envelope.allow_speed_clamp:
            return None
        if _JOINT in found and not (envelope.allow_joint_clamp and self._fk is not None):
            return None
        adjusted = chunk
        if _JOINT in found and compiled.joint_low is not None and compiled.joint_high is not None:
            low, high = compiled.joint_low, compiled.joint_high
            assert chunk.joint_positions is not None and self._fk is not None
            rows = []
            points: list[Point] = []
            for row, point in zip(chunk.joint_positions, chunk.tcp_positions, strict=True):
                clipped = tuple(min(max(v, low[j]), high[j]) for j, v in enumerate(row))
                changed = clipped != tuple(row)
                rows.append(clipped)
                points.append(self._fk(clipped) if changed else point)
            adjusted = replace(chunk, joint_positions=tuple(rows), tcp_positions=tuple(points))
            peak_speed = (
                max(
                    (_dist(a, b) for a, b in zip((state.tcp_position, *points), points, strict=False)),
                    default=0.0,
                )
                / chunk.dt_s
            )
        factor = 1.0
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
