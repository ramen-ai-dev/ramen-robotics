"""DayOneEvaluator: unseen tasks, side by side, cold memory against seeded memory.

Each task gets exactly one attempt in each partition and is never retried.

* cold: recall finds nothing, and the task is dispatched as written.
* seeded: recall finds a lesson at or above ``min_score``. The lesson's changed paths are applied
  to the task's own arguments, and the result is dispatched once.

The seeded attempt never falls back to the unmodified task. When recall misses, scores below the
floor, or the adapted arguments change anything outside the lesson's paths, nothing is dispatched
there. The run stops at the first unexpected result.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ramen_robotics.gate import Outcome

from .budget import BudgetExceeded, LiveBudget
from .capture import Channel
from .model import DEFAULT_MIN_SCORE, AcceleratorScorecard, AttemptResult, TaskResult, UnseenTask
from .paths import merge_changed_paths, paths_outside
from .ports import MemoryPort

__all__ = ["AdaptFn", "DayOneEvaluator", "default_adapt", "lesson_paths"]

AdaptFn = Callable[[UnseenTask, Mapping[str, Any]], Mapping[str, Any]]


def lesson_paths(lesson: Mapping[str, Any]) -> tuple[str, ...]:
    """The changed paths of a recalled lesson, as pointers."""
    raw = lesson.get("changed_paths")
    items = raw if isinstance(raw, list) else []
    paths = [
        item if isinstance(item, str) else item.get("path") if isinstance(item, dict) else None
        for item in items
    ]
    return tuple(path for path in paths if isinstance(path, str))


def default_adapt(task: UnseenTask, lesson: Mapping[str, Any]) -> Mapping[str, Any]:
    """Take the lesson's values at its changed paths and keep every other value of the task."""
    compliant = lesson.get("compliant_arguments")
    if not isinstance(compliant, Mapping):
        raise ValueError("the lesson carries no compliant arguments")
    return merge_changed_paths(task.arguments, compliant, lesson_paths(lesson))


class DayOneEvaluator:
    """Run unseen tasks against a cold and a seeded partition."""

    def __init__(
        self,
        cold: Channel,
        seeded: Channel,
        memory: MemoryPort,
        *,
        cold_sub_tenant_id: str,
        seeded_sub_tenant_id: str,
        adapt: AdaptFn = default_adapt,
        min_score: float = DEFAULT_MIN_SCORE,
        halt_on_unexpected: bool = True,
        budget: LiveBudget | None = None,
    ) -> None:
        if cold_sub_tenant_id == seeded_sub_tenant_id:
            raise ValueError("the cold and seeded partitions must differ")
        if not 0.0 < min_score <= 1.0:
            raise ValueError("min_score must be in (0, 1]")
        self._cold, self._seeded, self._memory = cold, seeded, memory
        self._cold_id, self._seeded_id = cold_sub_tenant_id, seeded_sub_tenant_id
        self._adapt = adapt
        self.min_score = min_score
        self._halt = halt_on_unexpected
        self._budget = budget

    def run(self, tasks: Sequence[UnseenTask]) -> AcceleratorScorecard:
        results: list[TaskResult] = []
        halted: str | None = None
        for task in tasks:
            try:
                result = TaskResult(
                    task.task_id, task.seed_id, self._cold_attempt(task), self._seeded_attempt(task)
                )
            except BudgetExceeded as error:
                halted = str(error)
                break
            results.append(result)
            if not result.expected and self._halt:
                halted = f"task {task.task_id!r} gave an unexpected result"
                break
        calls = self._budget.counts if self._budget is not None else {}
        return AcceleratorScorecard(self.min_score, tuple(results), halted, calls)

    def _recall(self, task: UnseenTask, sub_tenant_id: str) -> tuple[Mapping[str, Any], float]:
        request = {
            "domain": task.domain,
            "tool": task.tool_name,
            "task_description": task.task_description,
            "arguments": dict(task.arguments),
        }
        started = time.perf_counter()
        hit = self._memory.recall(request, sub_tenant_id=sub_tenant_id)
        return hit, (time.perf_counter() - started) * 1000.0

    def _dispatch(
        self, channel: Channel, task: UnseenTask, arguments: Mapping[str, Any], label: str, **recall: Any
    ) -> AttemptResult:
        decision = channel.gate.dispatch(
            task.tool_name, arguments, tool_call_id=f"kit:{task.task_id}:{label}"
        )
        return AttemptResult(
            outcome=decision.outcome.value,
            released=decision.outcome is Outcome.RELEASED,
            receipt_id=decision.receipt_id,
            receipt_verified=decision.receipt_verified,
            dispatch_ms=decision.latency_ms,
            reason=decision.reason,
            **recall,
        )

    def _cold_attempt(self, task: UnseenTask) -> AttemptResult:
        hit, recall_ms = self._recall(task, self._cold_id)
        recalled = hit.get("match") is True
        return self._dispatch(
            self._cold, task, task.arguments, "cold", recalled=recalled, recall_ms=recall_ms
        )

    def _seeded_attempt(self, task: UnseenTask) -> AttemptResult:
        hit, recall_ms = self._recall(task, self._seeded_id)
        score = hit.get("score")
        lesson = hit.get("lesson")
        if (
            hit.get("match") is not True
            or not isinstance(lesson, Mapping)
            or not isinstance(score, (int, float))
        ):
            return AttemptResult("NO_RECALL", False, recall_ms=recall_ms, reason="no lesson matched")
        shared: dict[str, Any] = {
            "recalled": True,
            "tier": str(hit.get("tier")),
            "score": float(score),
            "lesson_id": str(lesson.get("lesson_id")),
            "recall_ms": recall_ms,
        }
        if score < self.min_score:
            return AttemptResult(
                "LOW_SCORE", False, reason=f"score {score:.3f} is below {self.min_score}", **shared
            )
        paths = lesson_paths(lesson)
        try:
            adapted = self._adapt(task, lesson)
        except Exception as error:
            return AttemptResult("ADAPT_FAILED", False, reason=type(error).__name__, **shared)
        outside = paths_outside(task.arguments, adapted, paths)
        if not paths or outside:
            reason = (
                f"adapted arguments change paths outside the lesson: {outside}"
                if outside
                else "no changed paths"
            )
            return AttemptResult("ADAPT_REJECTED", False, reason=reason, **shared)
        return self._dispatch(self._seeded, task, adapted, "seeded", applied_paths=paths, **shared)
