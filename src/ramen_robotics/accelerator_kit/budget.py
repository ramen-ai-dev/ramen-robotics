"""A hard cap and pacing for live requests, shared by evaluations and memory calls."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Any

from .ports import MemoryPort, ReviewDecision


class BudgetExceeded(RuntimeError):
    """The next live request would pass the cap. Nothing was sent."""


class LiveBudget:
    """Counts live requests by kind and refuses to pass ``max_calls``.

    ``reserve`` keeps that many calls back for teardown, which is the only kind of request allowed
    to use them. Requests are spaced at least ``min_interval_s`` apart unless the caller already
    paces them (the gate paces its own evaluations).
    """

    def __init__(
        self,
        max_calls: int,
        *,
        min_interval_s: float = 2.0,
        reserve: int = 0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_calls < 1 or reserve < 0 or reserve >= max_calls or min_interval_s < 0:
            raise ValueError("max_calls must be positive, reserve below it, and min_interval_s not negative")
        self.max_calls = max_calls
        self.min_interval_s = min_interval_s
        self.reserve = reserve
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None
        self._counts: dict[str, int] = {}

    @property
    def used(self) -> int:
        return sum(self._counts.values())

    @property
    def counts(self) -> dict[str, int]:
        return dict(sorted(self._counts.items()))

    def spend(self, kind: str, *, pace: bool = True, teardown: bool = False) -> None:
        limit = self.max_calls if teardown else self.max_calls - self.reserve
        if self.used + 1 > limit:
            raise BudgetExceeded(f"live request cap of {self.max_calls} reached; {kind} was not sent")
        if pace and self._last is not None:
            wait = self.min_interval_s - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()
        self._counts[kind] = self._counts.get(kind, 0) + 1


class MeteredMemory:
    """A :class:`MemoryPort` that spends from a :class:`LiveBudget` before each request."""

    def __init__(self, inner: MemoryPort, budget: LiveBudget) -> None:
        self._inner = inner
        self._budget = budget

    def trap(self, request: Mapping[str, Any], *, sub_tenant_id: str) -> Mapping[str, Any]:
        self._budget.spend("trap")
        return self._inner.trap(request, sub_tenant_id=sub_tenant_id)

    def fix(self, request: Mapping[str, Any], *, sub_tenant_id: str) -> Mapping[str, Any]:
        self._budget.spend("fix")
        return self._inner.fix(request, sub_tenant_id=sub_tenant_id)

    def recall(self, request: Mapping[str, Any], *, sub_tenant_id: str) -> Mapping[str, Any]:
        self._budget.spend("recall")
        return self._inner.recall(request, sub_tenant_id=sub_tenant_id)

    def review_lesson(
        self,
        lesson_id: str,
        decision: ReviewDecision,
        *,
        sub_tenant_id: str,
        reason: str | None = None,
    ) -> Mapping[str, Any]:
        self._budget.spend("review")
        return self._inner.review_lesson(lesson_id, decision, sub_tenant_id=sub_tenant_id, reason=reason)

    def ingest_block_batches(
        self, batches: Iterable[Mapping[str, Any]], *, sub_tenant_id: str
    ) -> Mapping[str, Any]:
        def counted() -> Iterator[Mapping[str, Any]]:
            for batch in batches:
                self._budget.spend("ingest")
                yield batch

        return self._inner.ingest_block_batches(counted(), sub_tenant_id=sub_tenant_id)

    def erase_sub_tenant(self, sub_tenant_id: str) -> Mapping[str, Any]:
        self._budget.spend("erase", teardown=True)
        return self._inner.erase_sub_tenant(sub_tenant_id)
