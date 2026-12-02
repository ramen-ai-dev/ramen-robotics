"""GoalInterceptorCore: the pure-Python decision step behind a proxy action server.

A native goal is mapped to a :class:`NavGoal`, decided by :class:`NavGoalGate`, and the
decision is published for operators. The goal reaches the motion stack only when the gate
releases it, through the forwarding tool the gate was built with. Publishing is best effort
and never changes a verdict. Nothing here imports ROS 2.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ramen_robotics.gate import Outcome, scrub

from .gate import NavAction, NavGoalDecision, NavGoalGate
from .ports import DiagnosticsPublisher, GoalMapper

logger = logging.getLogger("ramen_robotics.ros2_bridge")


@dataclass(frozen=True)
class InterceptResult:
    """``accepted`` is true only when the gate released the goal to the motion stack."""

    accepted: bool
    decision: NavGoalDecision | None
    reason: str | None = None


class GoalInterceptorCore:
    """Decide one native goal. ``stage`` is called with the goal id and native goal before the gate runs."""

    def __init__(
        self,
        gate: NavGoalGate,
        mapper: GoalMapper,
        publisher: DiagnosticsPublisher | None = None,
        *,
        stage: Callable[[str, Any], None] | None = None,
    ) -> None:
        self._gate = gate
        self._mapper = mapper
        self._publisher = publisher
        self._stage = stage

    def on_goal(self, native_goal: Any, goal_id: str) -> InterceptResult:
        try:
            goal = self._mapper.to_nav_goal(native_goal, goal_id)
            if self._stage is not None:
                self._stage(goal_id, native_goal)
        except Exception as error:  # a goal that cannot be mapped is held
            reason = f"goal could not be mapped: {type(error).__name__}"
            self._publish(
                {
                    "goal_id": goal_id,
                    "stage": "map",
                    "outcome": Outcome.HOLD_UNAVAILABLE.value,
                    "action": NavAction.HOLD.value,
                    "codes": [],
                    "reason": reason,
                }
            )
            return InterceptResult(False, None, reason)
        decision = self._gate.submit(goal)
        self._publish(decision.to_dict())
        return InterceptResult(decision.outcome is Outcome.RELEASED, decision, decision.reason)

    def _publish(self, record: dict[str, Any]) -> None:
        if self._publisher is None:
            return
        try:
            self._publisher.publish(record)
        except Exception as error:  # diagnostics never change a verdict
            logger.warning("diagnostics publish failed: %s", scrub(f"{type(error).__name__}: {error}"))
