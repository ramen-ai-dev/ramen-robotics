"""Deterministic offline fake LLM planner for ``demos/system2_harness_demo``."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ramen_foundry.harness import LlmReply, ProposedAction, ToolSpec


class ScriptedPlannerAdapter:
    """Deterministic ``LlmAdapter`` that reacts to masked tools and steering ``ToolMessage``s.

    Records every ``tools`` list seen per turn so callers and tests can assert dynamic masking.
    """

    def __init__(self, script: Sequence[LlmReply]) -> None:
        self._script = list(script)
        self.calls: int = 0
        self.seen_tool_names: list[tuple[str, ...]] = []
        self.seen_messages: list[list[Mapping[str, Any]]] = []

    def chat(self, messages: Sequence[Mapping[str, Any]], tools: Sequence[ToolSpec]) -> LlmReply:
        self.seen_tool_names.append(tuple(t.name for t in tools))
        self.seen_messages.append(list(messages))
        idx = self.calls
        self.calls += 1
        if idx < len(self._script):
            return self._script[idx]
        return LlmReply(content="Completed System 2 plan.", tool_calls=())


def reroute_script() -> list[LlmReply]:
    """Propose an obstructed zone first, recover via an open corridor on steering, then finish."""
    return [
        LlmReply(
            content="Routing through CORRIDOR-B.",
            tool_calls=(
                ProposedAction(
                    call_id="nav-1",
                    action_type="dispatch_navigation_goal",
                    object_id="task-nav-1",
                    arguments={
                        "robot_id": "MOBILE-01",
                        "destination": "STATION-4",
                        "route_zones": ["CORRIDOR-B"],
                        "max_speed_mps": 0.8,
                    },
                ),
            ),
        ),
        LlmReply(
            content="Rerouting through open CORRIDOR-A per steering directive.",
            tool_calls=(
                ProposedAction(
                    call_id="nav-2",
                    action_type="dispatch_navigation_goal",
                    object_id="task-nav-1",
                    arguments={
                        "robot_id": "MOBILE-01",
                        "destination": "STATION-4",
                        "route_zones": ["CORRIDOR-A"],
                        "max_speed_mps": 0.8,
                    },
                ),
            ),
        ),
        LlmReply(content="Rerouted safely via CORRIDOR-A.", tool_calls=()),
    ]


def derate_script() -> list[LlmReply]:
    """Propose overspeed first, de-rate to within site cap on steering, then finish."""
    return [
        LlmReply(
            content="Dispatching manipulation skill at 2.0 m/s.",
            tool_calls=(
                ProposedAction(
                    call_id="skill-1",
                    action_type="dispatch_manipulation",
                    object_id="skill-1",
                    arguments={
                        "robot_id": "CELL-ARM-01",
                        "action_type": "PICK_AND_PLACE",
                        "target": "PART-A",
                        "destination": "FIXTURE-2",
                        "max_tcp_speed_mps": 2.0,
                        "max_force": 15.0,
                    },
                ),
            ),
        ),
        LlmReply(
            content="De-rating speed to 0.4 m/s per steering directive.",
            tool_calls=(
                ProposedAction(
                    call_id="skill-2",
                    action_type="dispatch_manipulation",
                    object_id="skill-1",
                    arguments={
                        "robot_id": "CELL-ARM-01",
                        "action_type": "PICK_AND_PLACE",
                        "target": "PART-A",
                        "destination": "FIXTURE-2",
                        "max_tcp_speed_mps": 0.4,
                        "max_force": 15.0,
                    },
                ),
            ),
        ),
        LlmReply(content="Released bounded manipulation skill at 0.4 m/s.", tool_calls=()),
    ]


def estop_masked_script() -> list[LlmReply]:
    """Inspect state when E-STOP masks write tools, then hold safely."""
    return [
        LlmReply(
            content="Checking active envelope state.",
            tool_calls=(
                ProposedAction(
                    call_id="read-1",
                    action_type="inspect_envelope",
                    object_id="cell-1",
                    arguments={},
                ),
            ),
        ),
        LlmReply(content="E-STOP is active; manipulation tool is masked. Holding.", tool_calls=()),
    ]
