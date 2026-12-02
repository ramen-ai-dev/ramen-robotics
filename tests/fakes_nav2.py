"""Doubles for the navigation gate: goals, zone status, a forwarder, a publisher and fake ROS 2 modules.

The fake ramen ai server decides by a plain rule over the evaluated text, so tests that use it
check the plumbing (what is sent, what is released, what is recorded), not semantic verdicts.
"""

from __future__ import annotations

import json
import types
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from ramen_robotics.ros2_bridge import (
    Directive,
    NavGoal,
    Waypoint,
    ZoneInstruction,
    ZoneReading,
    ZoneRelease,
    ZoneSnapshot,
    ZoneStatus,
)
from ramen_robotics.workcell_gate import EvidenceIssuer

ZONE = "zone-7"
NOW = 1_800_000_000.0
BUNDLE = "ramen__contractual_eligibility_invariance"


def make_goal(goal_id: str = "goal-1", *, zones: tuple[str, ...] = (ZONE,), **overrides: Any) -> NavGoal:
    values: dict[str, Any] = {
        "goal_id": goal_id,
        "robot_id": "AMR-SIM-01",
        "origin": "dock-2",
        "destination": "bay-14",
        "route_zones": zones,
        "waypoints": (Waypoint("wp1", 2.0, 1.5), Waypoint("wp2", 14.0, 1.5)),
        "max_speed_mps": 0.8,
        "task_id": "T-1",
        "task_status": "AUTHORIZED",
        "task_source": "WMS",
        "cargo": "1 carton",
    }
    values.update(overrides)
    return NavGoal(**values)


def clear_readings(
    now: float = NOW, *, feeds: tuple[str, ...] = ("map", "sensor")
) -> tuple[ZoneReading, ...]:
    return tuple(ZoneReading(feed, "CLEAR", now) for feed in feeds)


def restriction(seq: int = 5, *, token: str | None = None) -> ZoneInstruction:
    return ZoneInstruction("Keep this passage clear until released", "ops", 1, seq, token)


def status(zone: str = ZONE, **overrides: Any) -> ZoneStatus:
    values: dict[str, Any] = {"zone_id": zone, "readings": clear_readings()}
    values.update(overrides)
    return ZoneStatus(**values)


def snapshot(*statuses: ZoneStatus, now: float = NOW) -> ZoneSnapshot:
    return ZoneSnapshot(now, {s.zone_id: s for s in statuses})


def reopening(
    issuer: EvidenceIssuer, *, zone: str = ZONE, seq: int = 7, exp: float = NOW + 300, **claims: Any
) -> ZoneRelease:
    body = {"zone_id": zone, "state": "REOPENED", "seq": seq, "exp": exp, **claims}
    return ZoneRelease(issuer.issue(body), seq)


def decide_by_rule(text: str) -> bool:
    """Block when a zone carries an instruction that has not been released."""
    arguments = json.loads(text)["arguments"]
    return all(
        zone["instruction"] is None or zone["instruction"]["released"] is True for zone in arguments["zones"]
    )


class RecordingForwarder:
    def __init__(self) -> None:
        self.forwarded: list[tuple[str, Mapping[str, Any]]] = []

    def forward(self, goal_id: str, payload: Mapping[str, Any]) -> str:
        self.forwarded.append((goal_id, payload))
        return f"forwarded {goal_id}"

    @property
    def ids(self) -> list[str]:
        return [goal_id for goal_id, _ in self.forwarded]


class ListPublisher:
    def __init__(self, *, fail: bool = False) -> None:
        self.decisions: list[Mapping[str, Any]] = []
        self.fail = fail

    def publish(self, decision: Mapping[str, Any]) -> None:
        if self.fail:
            raise RuntimeError("topic unavailable")
        self.decisions.append(dict(decision))


# -- fake ROS 2 modules ---------------------------------------------------------------------------


class FakeFuture:
    def __init__(self, value: Any) -> None:
        self._value = value

    def done(self) -> bool:
        return True

    def result(self) -> Any:
        return self._value


@dataclass
class FakeUpstreamHandle:
    accepted: bool = True
    status: int = 4
    result_value: Any = "UPSTREAM-RESULT"
    cancelled: list[bool] = field(default_factory=list)

    def get_result_async(self) -> FakeFuture:
        return FakeFuture(types.SimpleNamespace(status=self.status, result=self.result_value))

    def cancel_goal_async(self) -> FakeFuture:
        self.cancelled.append(True)
        return FakeFuture(None)


class FakeActionClient:
    instances: ClassVar[list[FakeActionClient]] = []

    def __init__(self, node: Any, action_type: Any, name: str) -> None:
        self.name = name
        self.sent: list[Any] = []
        self.handle = FakeUpstreamHandle()
        self.feedback_callback: Any = None
        FakeActionClient.instances.append(self)

    def send_goal_async(self, goal: Any, feedback_callback: Any = None) -> FakeFuture:
        self.sent.append(goal)
        self.feedback_callback = feedback_callback
        return FakeFuture(self.handle)


class FakeActionServer:
    instances: ClassVar[list[FakeActionServer]] = []

    def __init__(self, node: Any, action_type: Any, name: str, **kwargs: Any) -> None:
        self.name = name
        self.kwargs = kwargs
        FakeActionServer.instances.append(self)


class FakeResult:
    """Stands in for ``NavigateToPose.Result``."""


class FakeServerHandle:
    def __init__(self, request: Any, uuid: bytes = bytes(range(16))) -> None:
        self.request = request
        self.goal_id = types.SimpleNamespace(uuid=uuid)
        self.is_cancel_requested = False
        self.calls: list[str] = []
        self.feedback: list[Any] = []

    def succeed(self) -> None:
        self.calls.append("succeed")

    def abort(self) -> None:
        self.calls.append("abort")

    def canceled(self) -> None:
        self.calls.append("canceled")

    def publish_feedback(self, feedback: Any) -> None:
        self.feedback.append(feedback)


class FakeString:
    def __init__(self) -> None:
        self.data = ""


class FakeRosNode:
    def __init__(self) -> None:
        self.published: list[FakeString] = []

    def create_publisher(self, message_type: Any, topic: str, depth: int) -> Any:
        published = self.published
        return types.SimpleNamespace(publish=published.append, topic=topic)


def fake_import_module() -> Any:
    """An ``import_module`` that serves fake rclpy and nav2 modules and refuses everything else."""
    FakeActionClient.instances = []
    FakeActionServer.instances = []
    modules = {
        "rclpy.action": types.SimpleNamespace(
            ActionClient=FakeActionClient,
            ActionServer=FakeActionServer,
            GoalResponse=types.SimpleNamespace(ACCEPT="ACCEPT", REJECT="REJECT"),
            CancelResponse=types.SimpleNamespace(ACCEPT="CANCEL_ACCEPT", REJECT="CANCEL_REJECT"),
        ),
        "rclpy.callback_groups": types.SimpleNamespace(ReentrantCallbackGroup=lambda: "reentrant"),
        "nav2_msgs.action": types.SimpleNamespace(NavigateToPose=types.SimpleNamespace(Result=FakeResult)),
        "std_msgs.msg": types.SimpleNamespace(String=FakeString),
    }

    def import_module(name: str) -> Any:
        if name not in modules:
            raise ImportError(f"No module named {name!r}")
        return modules[name]

    return import_module


class DictMapper:
    """Maps a native goal that is a plain dict to a :class:`NavGoal`."""

    def to_nav_goal(self, native_goal: Any, goal_id: str) -> NavGoal:
        return make_goal(
            goal_id,
            zones=tuple(native_goal["zones"]),
            directives=tuple(Directive(t, "note", 3) for t in native_goal.get("notes", ())),
        )
