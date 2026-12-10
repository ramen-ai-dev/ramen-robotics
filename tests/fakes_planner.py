"""A scripted planner double: no network, records every request it receives."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from ramen_robotics.accelerator_kit import PlannerReply, PlannerRequest

Script = Callable[[PlannerRequest], "str | Exception"]


@dataclass
class FakePlanner:
    script: Script
    requests: list[PlannerRequest] = field(default_factory=list)
    calls: int = 0

    def plan(self, request: PlannerRequest) -> PlannerReply:
        self.requests.append(request)
        self.calls += 1
        answer = self.script(request)
        if isinstance(answer, Exception):
            raise answer
        return PlannerReply(text=answer, latency_ms=5.0, prompt_tokens=100, completion_tokens=20)
