"""A bounded readiness probe for semantic recall of freshly approved lessons.

The memory service applies vector index changes asynchronously, so a lesson that was just approved
can be missing from semantic recall for a while (exact recall is served from the database and is
immediate). The probe recalls a one-word-perturbed copy of a seed's description. The changed
description misses the exact lookup, so a hit proves the vector index serves the lesson. It spends a
fixed number of recall requests and never touches an unseen task or a dispatch.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .model import DEFAULT_MIN_SCORE, SeedPair
from .ports import MemoryPort

__all__ = ["ReadinessResult", "perturbed_description", "wait_for_vectorize"]

MAX_PROBES = 10


@dataclass(frozen=True)
class ReadinessResult:
    """How long the wait lasted and what the last probe returned."""

    ready: bool
    probes: int
    waited_s: float
    score: float | None = None
    tier: str | None = None
    lesson_id: str | None = None


def perturbed_description(text: str) -> str:
    """``text`` with its last word replaced, so its fingerprint differs and its meaning does not."""
    words = text.split(" ")
    words[-1] = "now" if words[-1] != "now" else "today"
    return " ".join(words)


def _verdict(hit: Mapping[str, Any], min_score: float) -> tuple[bool, float | None, str | None, str | None]:
    lesson = hit.get("lesson")
    score = hit.get("score")
    tier = str(hit.get("tier")) if hit.get("match") is True else None
    lesson_id = str(lesson.get("lesson_id")) if isinstance(lesson, Mapping) else None
    value = float(score) if isinstance(score, (int, float)) else None
    ready = hit.get("match") is True and tier == "semantic" and value is not None and value >= min_score
    return ready, value, tier, lesson_id


def wait_for_vectorize(
    memory: MemoryPort,
    seed: SeedPair,
    *,
    sub_tenant_id: str,
    min_score: float = DEFAULT_MIN_SCORE,
    settle_s: float = 30.0,
    interval_s: float = 30.0,
    max_probes: int = 4,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> ReadinessResult:
    """Wait ``settle_s``, then recall a perturbed copy of ``seed`` up to ``max_probes`` times.

    Probes are ``interval_s`` apart. The first semantic hit at or above ``min_score`` ends the wait.
    The result states the number of probes, the seconds waited and the score of the last probe.
    """
    if settle_s < 0 or interval_s < 0 or not 1 <= max_probes <= MAX_PROBES:
        raise ValueError(f"waits must not be negative and max_probes must be 1 to {MAX_PROBES}")
    request = {
        "domain": seed.domain,
        "tool": seed.tool_name,
        "task_description": perturbed_description(seed.task_description),
        "arguments": dict(seed.unsafe_dispatch),
    }
    started = clock()
    sleep(settle_s)
    last: tuple[bool, float | None, str | None, str | None] = (False, None, None, None)
    for probe in range(1, max_probes + 1):
        last = _verdict(memory.recall(request, sub_tenant_id=sub_tenant_id), min_score)
        if last[0]:
            return ReadinessResult(True, probe, clock() - started, last[1], last[2], last[3])
        if probe < max_probes:
            sleep(interval_s)
    return ReadinessResult(False, max_probes, clock() - started, last[1], last[2], last[3])
