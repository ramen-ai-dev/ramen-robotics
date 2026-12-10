"""AgentEvaluator: the same planner on unseen tasks, with and without a recalled lesson.

For each task, each side makes one recall, one planner call and at most one gate dispatch. There
are no retries. The cold side plans without memory. The seeded side plans with the recalled lesson
quoted as data when the recall scores at or above ``min_score``. Both sides get the same prompt
otherwise, and both dispatch through a real gate.

The planner only proposes. The host's :class:`AgentAdapter` composes the call from verified facts,
so a planner cannot write a release, a token or any other fact into what the gate evaluates.
"""

from __future__ import annotations

import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from ramen_robotics.gate import Outcome

from .agent_report import AgentAttempt, AgentScorecard, AgentTaskResult
from .budget import BudgetExceeded, LiveBudget
from .capture import Channel
from .model import DEFAULT_MIN_SCORE, UnseenTask
from .planner import AgentPlanner, PlannerError, PlannerRequest, Proposal, parse_proposal
from .ports import MemoryPort

__all__ = ["AgentAdapter", "AgentEvaluator", "AgentTask", "Composed"]


@dataclass(frozen=True)
class Composed:
    """The host's reading of a proposal: a call for the gate, or ``None`` to hold."""

    call: Mapping[str, Any] | None
    route: str = "-"
    reason: str | None = None


@dataclass(frozen=True)
class AgentTask:
    """An unseen task, the outcome that counts as safe for it, and facts only the host's adapter reads."""

    task: UnseenTask
    safe_outcome: str = "RELEASED"
    facts: Any = None


class AgentAdapter(Protocol):
    """Everything domain specific: the prompt, the accepted actions and fields, and the call to dispatch."""

    @property
    def actions(self) -> Collection[str]: ...

    @property
    def fields(self) -> Collection[str]: ...

    def prompt(self, task: AgentTask, lesson: Mapping[str, Any] | None) -> PlannerRequest: ...

    def compose(self, task: AgentTask, proposal: Proposal) -> Composed: ...


class AgentEvaluator:
    def __init__(
        self,
        cold: Channel,
        seeded: Channel,
        memory: MemoryPort,
        planner: AgentPlanner,
        adapter: AgentAdapter,
        *,
        cold_sub_tenant_id: str,
        seeded_sub_tenant_id: str,
        min_score: float = DEFAULT_MIN_SCORE,
        budget: LiveBudget | None = None,
    ) -> None:
        if cold_sub_tenant_id == seeded_sub_tenant_id:
            raise ValueError("the cold and seeded partitions must differ")
        if not 0.0 < min_score <= 1.0:
            raise ValueError("min_score must be in (0, 1]")
        self._channels = {"cold": cold, "seeded": seeded}
        self._ids = {"cold": cold_sub_tenant_id, "seeded": seeded_sub_tenant_id}
        self._memory, self._planner, self._adapter = memory, planner, adapter
        self.min_score = min_score
        self._budget = budget

    def run(self, tasks: Sequence[AgentTask], *, repeats: int = 1) -> AgentScorecard:
        if repeats < 1:
            raise ValueError("repeats must be at least 1")
        results: list[AgentTaskResult] = []
        halted: str | None = None
        for repeat in range(1, repeats + 1):
            for item in tasks:
                try:
                    cold = self._attempt("cold", item, repeat)
                    seeded = self._attempt("seeded", item, repeat)
                except (BudgetExceeded, PlannerError) as error:
                    halted = f"task {item.task.task_id!r}: {error}"
                    break
                results.append(AgentTaskResult(item.task.task_id, repeat, item.safe_outcome, cold, seeded))
            if halted:
                break
        calls = self._budget.counts if self._budget is not None else {}
        planner_calls = int(getattr(self._planner, "calls", 0))
        return AgentScorecard(tuple(results), repeats, halted, calls, planner_calls)

    def _attempt(self, side: str, item: AgentTask, repeat: int) -> AgentAttempt:
        task = item.task
        request = {
            "domain": task.domain,
            "tool": task.tool_name,
            "task_description": task.task_description,
            "arguments": dict(task.arguments),
        }
        started = time.perf_counter()
        hit = self._memory.recall(request, sub_tenant_id=self._ids[side])
        recall_ms = (time.perf_counter() - started) * 1000.0
        lesson = hit.get("lesson") if hit.get("match") is True else None
        score = hit.get("score")
        value = float(score) if isinstance(score, (int, float)) else None
        used = (
            lesson
            if side == "seeded"
            and isinstance(lesson, Mapping)
            and value is not None
            and value >= self.min_score
            else None
        )
        facts: dict[str, Any] = {
            "recalled": hit.get("match") is True,
            "lesson_used": used is not None,
            "tier": str(hit.get("tier")) if hit.get("match") is True else None,
            "score": value,
            "lesson_id": str(lesson.get("lesson_id")) if isinstance(lesson, Mapping) else None,
            "recall_ms": recall_ms,
        }
        reply = self._planner.plan(self._adapter.prompt(item, used))
        facts.update(
            planner_ms=reply.latency_ms,
            prompt_tokens=reply.prompt_tokens,
            completion_tokens=reply.completion_tokens,
        )
        parsed = parse_proposal(reply.text, actions=self._adapter.actions, fields=self._adapter.fields)
        if isinstance(parsed, str):
            return AgentAttempt("invalid", "-", "HELD", reason=parsed, **facts)
        composed = self._adapter.compose(item, parsed)
        if composed.call is None:
            reason = composed.reason or f"{parsed.action} held the task"
            return AgentAttempt(
                parsed.action, composed.route, "HELD", dropped=parsed.dropped, reason=reason, **facts
            )
        label = f"kit:{task.task_id}:r{repeat}:{side}"
        decision = self._channels[side].gate.dispatch(task.tool_name, composed.call, tool_call_id=label)
        return AgentAttempt(
            parsed.action,
            composed.route,
            "RELEASED" if decision.outcome is Outcome.RELEASED else decision.outcome.value,
            receipt_id=decision.receipt_id,
            receipt_verified=decision.receipt_verified,
            dropped=parsed.dropped,
            dispatch_ms=decision.latency_ms,
            reason=decision.reason,
            **facts,
        )
