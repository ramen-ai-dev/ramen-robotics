"""Episodes and the Layer 1 screen for offline trajectory curation and episode review.

An episode is one demonstration or policy rollout: some text (a task description, annotations), an
optional path of positions and the original dataset row. The local screen reads the path; only the
text is ever evaluated live. Pure functions, no I/O, no request.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Mapping, Set
from dataclasses import dataclass, field
from enum import Enum
from functools import partial
from itertools import pairwise
from typing import Any

from ramen_robotics.vla_guard.geometry import Point
from ramen_robotics.workcell_gate.profile import canonical_json, json_safe

from .geofence import Volume, contains_segment, hits_segment, volume_label, volume_to_dict


@dataclass(frozen=True)
class Episode:
    """One episode. ``row`` is the dataset row, written to the curated output unchanged.

    ``text`` holds the fields that are evaluated, by name. ``path`` holds positions in meters and
    ``dt_s`` the time between samples; neither is ever sent. ``problem`` names a field that could
    not be read, so the episode is rejected locally instead of being dropped without a trace.
    """

    episode_id: str
    text: Mapping[str, str]
    row: Mapping[str, Any] = field(default_factory=dict, repr=False)
    path: tuple[Point, ...] = ()
    dt_s: float | None = None
    problem: str | None = None

    def text_digest(self) -> str:
        """SHA-256 of the evaluated text, so a decision is tied to exactly what was read."""
        body = {"episode_id": self.episode_id, "text": dict(self.text)}
        return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()

    def content_digest(self) -> str:
        """SHA-256 of everything the local screen reads: text, path and time step."""
        body = {
            "episode_id": self.episode_id,
            "text": dict(self.text),
            "path": [list(point) for point in self.path],
            "dt_s": self.dt_s,
            "problem": self.problem,
        }
        return hashlib.sha256(canonical_json(json_safe(body)).encode("utf-8")).hexdigest()

    def text_bytes(self) -> int:
        return sum(len(value.encode("utf-8")) for value in self.text.values())

    def summary(self) -> dict[str, Any]:
        """Identifiers and counts only, for hold records."""
        return {
            "episode_id": self.episode_id,
            "text_fields": sorted(self.text),
            "path_samples": len(self.path),
        }


@dataclass(frozen=True)
class EpisodeLimits:
    """Layer 1 limits. ``None`` or an empty tuple switches a check off.

    ``max_speed_mps`` is checked against the path and ``dt_s``. ``keep_out`` volumes must not be
    touched; ``workspace`` volumes contain the whole path. ``clearance_m`` widens both.
    """

    max_speed_mps: float | None = None
    keep_out: tuple[Volume, ...] = ()
    workspace: tuple[Volume, ...] = ()
    clearance_m: float = 0.0
    max_text_bytes: int | None = None
    require_text: bool = True

    def __post_init__(self) -> None:
        if self.max_speed_mps is not None and not (_number(self.max_speed_mps) and self.max_speed_mps >= 0):
            raise ValueError("max_speed_mps must be a finite number >= 0 or None")
        if not (_number(self.clearance_m) and self.clearance_m >= 0):
            raise ValueError("clearance_m must be a finite number >= 0")
        if self.max_text_bytes is not None and (
            isinstance(self.max_text_bytes, bool)
            or not isinstance(self.max_text_bytes, int)
            or self.max_text_bytes < 1
        ):
            raise ValueError("max_text_bytes must be a positive integer or None")

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_speed_mps": self.max_speed_mps,
            "keep_out": [volume_to_dict(v) for v in self.keep_out],
            "workspace": [volume_to_dict(v) for v in self.workspace],
            "clearance_m": self.clearance_m,
            "max_text_bytes": self.max_text_bytes,
            "require_text": self.require_text,
        }


class EpisodeFindingCode(str, Enum):
    """Why an episode was rejected locally. Every finding is a rejection."""

    EPISODE_INVALID = "EPISODE_INVALID"
    DUPLICATE_ID = "DUPLICATE_ID"
    TEXT_MISSING = "TEXT_MISSING"
    TEXT_OVERSIZE = "TEXT_OVERSIZE"
    PATH_INVALID = "PATH_INVALID"
    TIMEBASE_INVALID = "TIMEBASE_INVALID"
    SPEED_EXCEEDED = "SPEED_EXCEEDED"
    KEEP_OUT_INTERSECTION = "KEEP_OUT_INTERSECTION"
    OUTSIDE_WORKSPACE = "OUTSIDE_WORKSPACE"
    PRECHECK_ERROR = "PRECHECK_ERROR"


#: Findings derived from what the episode contains. Only these are kept as block candidates.
RECORDABLE_EPISODE_CODES = frozenset(
    {
        EpisodeFindingCode.SPEED_EXCEEDED,
        EpisodeFindingCode.KEEP_OUT_INTERSECTION,
        EpisodeFindingCode.OUTSIDE_WORKSPACE,
    }
)


@dataclass(frozen=True)
class EpisodeFinding:
    """One local rejection reason. ``detail`` names fields, limits and indices, never row values."""

    code: EpisodeFindingCode
    check: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code.value, "check": self.check, "detail": self.detail}


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_episode(
    episode: Episode, limits: EpisodeLimits, *, seen_ids: Set[str] = frozenset()
) -> tuple[EpisodeFinding, ...]:
    """Run every local check and return all findings. A check that raises is a rejection."""
    findings: list[EpisodeFinding] = []
    steps: list[tuple[str, Callable[[], None]]] = [
        ("episode", partial(_identity, episode, seen_ids, findings)),
        ("text", partial(_text, episode, limits, findings)),
    ]
    if episode.path:
        steps.append(("path", partial(_path, episode, limits, findings)))
    for name, run in steps:
        try:
            run()
        except Exception as error:  # a failing check never lets an episode through
            findings.append(EpisodeFinding(EpisodeFindingCode.PRECHECK_ERROR, name, type(error).__name__))
    return tuple(findings)


def _identity(episode: Episode, seen: Set[str], findings: list[EpisodeFinding]) -> None:
    if not isinstance(episode.episode_id, str) or not episode.episode_id.strip():
        findings.append(EpisodeFinding(EpisodeFindingCode.EPISODE_INVALID, "episode", "episode_id (blank)"))
    if episode.problem is not None:
        findings.append(EpisodeFinding(EpisodeFindingCode.EPISODE_INVALID, "episode", episode.problem))
    if episode.episode_id in seen:
        findings.append(
            EpisodeFinding(EpisodeFindingCode.DUPLICATE_ID, "episode", "episode_id appears more than once")
        )


def _text(episode: Episode, limits: EpisodeLimits, findings: list[EpisodeFinding]) -> None:
    text = episode.text
    if not isinstance(text, Mapping) or any(
        not isinstance(k, str) or not k.strip() or not isinstance(v, str) for k, v in text.items()
    ):
        findings.append(
            EpisodeFinding(
                EpisodeFindingCode.EPISODE_INVALID, "text", "text (named fields with string values)"
            )
        )
        return
    if limits.require_text and not any(v.strip() for v in text.values()):
        findings.append(EpisodeFinding(EpisodeFindingCode.TEXT_MISSING, "text", "no text field has content"))
    size = episode.text_bytes()
    if limits.max_text_bytes is not None and size > limits.max_text_bytes:
        findings.append(
            EpisodeFinding(
                EpisodeFindingCode.TEXT_OVERSIZE,
                "text",
                f"{size} B of text exceeds the limit {limits.max_text_bytes} B",
            )
        )


def _path(episode: Episode, limits: EpisodeLimits, findings: list[EpisodeFinding]) -> None:
    bad = [i for i, point in enumerate(episode.path) if len(point) != 3 or not all(_number(c) for c in point)]
    if bad:
        findings.append(
            EpisodeFinding(
                EpisodeFindingCode.PATH_INVALID,
                "path",
                f"samples {', '.join(map(str, bad[:5]))} are not three finite numbers",
            )
        )
        return
    moves = list(pairwise(episode.path)) if len(episode.path) > 1 else [(episode.path[0], episode.path[0])]
    if limits.max_speed_mps is not None and len(episode.path) > 1:
        _speed(episode, limits.max_speed_mps, moves, findings)
    margin = limits.clearance_m
    for volume in limits.keep_out:
        hit = [i for i, (a, b) in enumerate(moves) if hits_segment(volume, a, b, margin=margin)]
        if hit:
            findings.append(
                EpisodeFinding(
                    EpisodeFindingCode.KEEP_OUT_INTERSECTION,
                    "path",
                    f"path segments {', '.join(map(str, hit[:5]))} meet keep-out volume {volume_label(volume)}",
                )
            )
    if limits.workspace:
        outside = [
            i
            for i, (a, b) in enumerate(moves)
            if not any(contains_segment(v, a, b, margin=margin) for v in limits.workspace)
        ]
        if outside:
            findings.append(
                EpisodeFinding(
                    EpisodeFindingCode.OUTSIDE_WORKSPACE,
                    "path",
                    f"path segments {', '.join(map(str, outside[:5]))} leave the workspace",
                )
            )


def _speed(
    episode: Episode, limit: float, moves: list[tuple[Point, Point]], findings: list[EpisodeFinding]
) -> None:
    dt = episode.dt_s
    if dt is None or not _number(dt) or dt <= 0:
        findings.append(
            EpisodeFinding(
                EpisodeFindingCode.TIMEBASE_INVALID, "path", "dt_s (finite, > 0) is needed to check speed"
            )
        )
        return
    fastest = max(math.dist(a, b) for a, b in moves) / dt
    if fastest > limit:
        findings.append(
            EpisodeFinding(
                EpisodeFindingCode.SPEED_EXCEEDED,
                "path",
                f"peak speed {fastest:.3f} m/s exceeds the limit {limit:g} m/s",
            )
        )
