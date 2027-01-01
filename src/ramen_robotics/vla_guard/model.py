"""Typed records for the skill gate and the chunk filter. Standard library only."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal

from .geometry import KeepOut, Point

DEFAULT_FRAME = "world"


class ViolationCode(str, Enum):
    """Why the chunk filter held or clamped a chunk."""

    NO_ENVELOPE = "NO_ENVELOPE"
    ENVELOPE_EXPIRED = "ENVELOPE_EXPIRED"
    FRAME_MISMATCH = "FRAME_MISMATCH"
    CHUNK_MALFORMED = "CHUNK_MALFORMED"
    NON_FINITE = "NON_FINITE"
    STALE_PERCEPTION = "STALE_PERCEPTION"
    SEPARATION_UNKNOWN = "SEPARATION_UNKNOWN"
    SPEED_EXCEEDED = "SPEED_EXCEEDED"
    FORCE_EXCEEDED = "FORCE_EXCEEDED"
    KEEP_OUT = "KEEP_OUT"
    HUMAN_SEPARATION = "HUMAN_SEPARATION"
    JOINT_LIMIT = "JOINT_LIMIT"


#: Holds that describe the filter's situation rather than the chunk; they are not recorded as blocks.
OPERATIONAL_CODES = frozenset(
    {
        ViolationCode.NO_ENVELOPE.value,
        ViolationCode.ENVELOPE_EXPIRED.value,
        ViolationCode.STALE_PERCEPTION.value,
        ViolationCode.SEPARATION_UNKNOWN.value,
    }
)
#: Violations that revoke the active envelope by default.
DEFAULT_REVOKE_CODES = frozenset(
    {
        ViolationCode.KEEP_OUT.value,
        ViolationCode.FORCE_EXCEEDED.value,
        ViolationCode.HUMAN_SEPARATION.value,
        ViolationCode.NON_FINITE.value,
    }
)


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _positive(value: object, name: str) -> None:
    if not _finite(value):
        raise ValueError(f"{name} must be finite")
    if float(value) <= 0:  # type: ignore[arg-type]
        raise ValueError(f"{name} must be > 0")


def _non_negative(value: object, name: str) -> None:
    if not _finite(value) or float(value) < 0:  # type: ignore[arg-type]
        raise ValueError(f"{name} must be finite and >= 0")


@dataclass(frozen=True)
class GuardLimits:
    """Site configuration: the caps a proposal must respect and the geometry every envelope shares.

    Everything here can only tighten what the gate evaluated. ``max_force`` is in the unit of the
    payload's ``commanded_force_nm``.
    """

    max_tcp_speed_mps: float
    max_force: float
    min_human_separation_m: float
    frame_id: str = DEFAULT_FRAME
    collaborative_zone_m: float = 1.0
    keep_out: tuple[KeepOut, ...] = ()
    joint_limits: tuple[tuple[float, float], ...] | None = None
    joint_margin: float = 0.0
    max_perception_age_s: float = 0.25
    allow_speed_clamp: bool = False
    allow_joint_clamp: bool = False

    def __post_init__(self) -> None:
        for name in ("max_tcp_speed_mps", "max_force", "max_perception_age_s", "collaborative_zone_m"):
            _positive(getattr(self, name), name)
        for name in ("min_human_separation_m", "joint_margin"):
            _non_negative(getattr(self, name), name)
        if not self.frame_id.strip():
            raise ValueError("frame_id must be non-blank")
        if self.joint_limits is not None:
            for low, high in self.joint_limits:
                if not (_finite(low) and _finite(high)) or low + self.joint_margin > high - self.joint_margin:
                    raise ValueError("each joint limit needs low + margin <= high - margin")


@dataclass(frozen=True)
class SkillProposal:
    """One high-level skill a policy wants to run, with the facts the live layer needs.

    ``human_separation_m`` is ``None`` when the separation channel has no reading; that is missing
    evidence and the gate holds locally. ``hazards=()`` means perception checked and found none.
    ``perceived_at`` is the ISO 8601 UTC time the perception was captured. ``max_force`` is in the
    unit of the payload's ``commanded_force_nm``. ``keep_out`` volumes can only tighten the envelope.
    """

    skill_id: str
    robot_id: str
    action_type: str
    target: str
    destination: str
    max_tcp_speed_mps: float
    max_force: float
    human_separation_m: float | None
    hazards: tuple[str, ...]
    scene_id: str
    perceived_at: str
    origin: str
    keep_out: tuple[KeepOut, ...] = ()


@dataclass(frozen=True)
class SkillEnvelope:
    """The bounds a released skill runs inside. Only a verified ALLOW creates one.

    ``max_tcp_speed_mps`` and ``max_force`` are exactly the evaluated values; ``payload_sha256``
    equals the receipt's payload hash. ``expires_at`` is in the clock's monotonic seconds.
    """

    envelope_id: str
    skill_id: str
    receipt_id: str
    receipt_class: str
    payload_sha256: str
    robot_id: str
    action_type: str
    target: str
    destination: str
    origin: str
    frame_id: str
    max_tcp_speed_mps: float
    max_force: float
    min_human_separation_m: float
    keep_out: tuple[KeepOut, ...]
    joint_limits: tuple[tuple[float, float], ...] | None
    joint_margin: float
    max_perception_age_s: float
    allow_speed_clamp: bool
    allow_joint_clamp: bool
    issued_at: float
    expires_at: float

    def __post_init__(self) -> None:
        for name in ("max_tcp_speed_mps", "max_force", "max_perception_age_s"):
            _positive(getattr(self, name), name)
        for name in ("min_human_separation_m", "joint_margin"):
            _non_negative(getattr(self, name), name)
        if not (_finite(self.issued_at) and _finite(self.expires_at)):
            raise ValueError("issued_at and expires_at must be finite")
        if not isinstance(self.frame_id, str) or not self.frame_id.strip():
            raise ValueError("frame_id must be non-blank")
        if self.joint_limits is not None:
            for low, high in self.joint_limits:
                if not (_finite(low) and _finite(high)) or low + self.joint_margin > high - self.joint_margin:
                    raise ValueError("each joint limit needs low + margin <= high - margin")

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready description for logs and audit."""
        return {
            "envelope_id": self.envelope_id,
            "skill_id": self.skill_id,
            "receipt_id": self.receipt_id,
            "receipt_class": self.receipt_class,
            "payload_sha256": self.payload_sha256,
            "frame_id": self.frame_id,
            "max_tcp_speed_mps": self.max_tcp_speed_mps,
            "max_force": self.max_force,
            "min_human_separation_m": self.min_human_separation_m,
            "keep_out": len(self.keep_out),
            "ttl_s": self.expires_at - self.issued_at,
        }


@dataclass(frozen=True)
class TrackedObject:
    """A tracked human or obstacle: a position in the envelope's frame and a radius."""

    object_id: str
    position: Point
    radius: float = 0.0

    def __post_init__(self) -> None:
        if len(self.position) != 3 or not all(_finite(v) for v in self.position):
            raise ValueError("position must be three finite numbers")
        _non_negative(self.radius, "radius")


@dataclass(frozen=True)
class RobotState:
    """What the controller reports when a chunk arrives.

    ``humans`` is ``None`` when there is no separation channel (missing evidence, a hold);
    an empty tuple means the channel reports nobody. ``perceived_at`` is in the filter clock's
    seconds.
    """

    tcp_position: Point
    perceived_at: float
    humans: tuple[TrackedObject, ...] | None
    obstacles: tuple[TrackedObject, ...] = ()
    joint_positions: Sequence[float] | None = None


@dataclass(frozen=True)
class ActionChunk:
    """A short run of absolute targets at a fixed step interval ``dt_s``, in one ``frame_id``."""

    frame_id: str
    dt_s: float
    tcp_positions: Sequence[Point]
    joint_positions: Sequence[Sequence[float]] | None = None
    tcp_speeds_mps: Sequence[float] | None = None
    forces: Sequence[float] | None = None
    chunk_id: str | None = None


def _rows(value: Any) -> Any:
    return value.tolist() if hasattr(value, "tolist") else value


def chunk_from_arrays(
    frame_id: str,
    dt_s: float,
    tcp_positions: Any,
    *,
    joint_positions: Any = None,
    tcp_speeds_mps: Any = None,
    forces: Any = None,
    chunk_id: str | None = None,
) -> ActionChunk:
    """Build a chunk from lists or arrays. Anything with ``tolist()`` is converted; no array library is imported."""
    return ActionChunk(
        frame_id=frame_id,
        dt_s=dt_s,
        tcp_positions=tuple(tuple(row) for row in _rows(tcp_positions)),
        joint_positions=None if joint_positions is None else tuple(tuple(r) for r in _rows(joint_positions)),
        tcp_speeds_mps=None if tcp_speeds_mps is None else tuple(_rows(tcp_speeds_mps)),
        forces=None if forces is None else tuple(_rows(forces)),
        chunk_id=chunk_id,
    )


@dataclass(frozen=True)
class ChunkResult:
    """The filter's answer. ``chunk`` is what to send; it is ``None`` on a hold.

    ``violations`` names every violation found (for a clamp, the ones that were clamped).
    """

    action: Literal["pass", "clamp", "hold"]
    chunk: ActionChunk | None
    violations: tuple[str, ...] = ()
    envelope_id: str | None = None
    compute_us: float = 0.0
    peak_speed_mps: float = 0.0
    peak_force: float = 0.0

    @property
    def hold(self) -> bool:
        return self.action == "hold"
