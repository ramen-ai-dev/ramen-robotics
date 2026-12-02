"""Interfaces between the navigation gate and the host: goal mapping, forwarding, diagnostics."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from .model import NavGoal


class GoalMapper(Protocol):
    """Map a native goal (for example ``NavigateToPose``) to a :class:`NavGoal`.

    ``goal_id`` is supplied by the caller and must be unique per goal.
    """

    def to_nav_goal(self, native_goal: Any, goal_id: str) -> NavGoal: ...


class GoalForwarder(Protocol):
    """Send a released goal on to the motion stack. Called only after a verified ALLOW."""

    def forward(self, goal_id: str, payload: Mapping[str, Any]) -> str: ...


class DiagnosticsPublisher(Protocol):
    """Publish one decision, as JSON-safe data, for operators. Never changes a verdict."""

    def publish(self, decision: Mapping[str, Any]) -> None: ...
