"""Thin rclpy adapter: a proxy ``NavigateToPose`` action server in front of Nav2.

ROS 2 is not installed from PyPI. ``rclpy``, ``nav2_msgs``, ``action_msgs`` and ``std_msgs`` are
loaded through ``importlib`` when an adapter is constructed, never at import time, so the base
package imports, type-checks and tests without ROS 2. ``import_module`` is injectable for tests.

Wiring (a ROS 2 Humble or Jazzy workspace is sourced)::

    forwarder = Nav2Forwarder(node, upstream_name="navigate_to_pose")
    robotics_gate = RoboticsGate.from_env(
        {NAV_TOOL_NAME: make_forwarding_tool(forwarder)}, policy=nav_policy(bundle_id)
    )
    gate = NavGoalGate(robotics_gate, zone_provider, NavGateConfig(authority_issuers=...), journal_path=...)
    core = GoalInterceptorCore(gate, mapper, JsonDiagnosticsPublisher(node), stage=forwarder.stage)
    Nav2ProxyServer(node, core, forwarder, exposed_name="navigate_to_pose_gated")

Remap clients to the exposed name, or launch Nav2's ``navigate_to_pose`` under another name
and expose the proxy as ``navigate_to_pose``. The Nav2 controllers, costmaps and recovery
behaviors are not touched. The decision runs once per goal, before anything moves, and never
inside a controller loop. The proxy blocks in its execute callback while it decides and relays,
so spin the node with a ``MultiThreadedExecutor``.
"""

from __future__ import annotations

import importlib
import json
import logging
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

logger = logging.getLogger("ramen_robotics.ros2_bridge")

ImportModule = Callable[[str], Any]
DEFAULT_DIAGNOSTICS_TOPIC = "/ramen_robotics/gate_decisions"
_STATUS_SUCCEEDED = 4
_STATUS_CANCELED = 5


class Ros2UnavailableError(ImportError):
    """A ROS 2 module is not importable. Source a ROS 2 workspace before constructing an adapter."""


def _load(import_module: ImportModule, name: str) -> Any:
    try:
        return import_module(name)
    except ImportError as error:
        raise Ros2UnavailableError(
            f"{name} is not importable; source a ROS 2 Humble or Jazzy workspace first"
        ) from error


class JsonDiagnosticsPublisher:
    """Publish each decision as JSON on a ``std_msgs/String`` topic."""

    def __init__(
        self,
        node: Any,
        topic: str = DEFAULT_DIAGNOSTICS_TOPIC,
        *,
        import_module: ImportModule = importlib.import_module,
    ) -> None:
        self._string = _load(import_module, "std_msgs.msg").String
        self._publisher = node.create_publisher(self._string, topic, 10)

    def publish(self, decision: Mapping[str, Any]) -> None:
        message = self._string()
        message.data = json.dumps(dict(decision), sort_keys=True, default=str)
        self._publisher.publish(message)


class Nav2Forwarder:
    """Sends a released goal to the real ``navigate_to_pose`` server and keeps its handles."""

    def __init__(
        self,
        node: Any,
        *,
        upstream_name: str = "navigate_to_pose",
        import_module: ImportModule = importlib.import_module,
    ) -> None:
        action = _load(import_module, "rclpy.action")
        messages = _load(import_module, "nav2_msgs.action")
        self._client = action.ActionClient(node, messages.NavigateToPose, upstream_name)
        self._lock = threading.Lock()
        self._native: dict[str, Any] = {}
        self._proxy: dict[str, Any] = {}
        self._upstream: dict[str, Any] = {}
        self._upstream_handle: dict[str, Any] = {}

    def stage(self, goal_id: str, native_goal: Any) -> None:
        """Remember the native goal so a released goal is forwarded unchanged."""
        with self._lock:
            self._native[goal_id] = native_goal

    def attach(self, goal_id: str, proxy_handle: Any) -> None:
        with self._lock:
            self._proxy[goal_id] = proxy_handle

    def forward(self, goal_id: str, payload: Mapping[str, Any]) -> str:
        with self._lock:
            native = self._native.pop(goal_id)  # a missing goal raises, which holds the dispatch
        future = self._client.send_goal_async(
            native, feedback_callback=lambda fb: self._feedback(goal_id, fb)
        )
        with self._lock:
            self._upstream[goal_id] = future
        return goal_id

    def upstream_goal_future(self, goal_id: str) -> Any:
        with self._lock:
            return self._upstream.get(goal_id)

    def cancel(self, goal_id: str) -> None:
        """Best-effort pass-through of a cancel request to the upstream goal."""
        with self._lock:
            handle = self._upstream_handle.get(goal_id)
        if handle is not None:
            handle.cancel_goal_async()

    def remember_upstream_handle(self, goal_id: str, handle: Any) -> None:
        with self._lock:
            self._upstream_handle[goal_id] = handle

    def forget(self, goal_id: str) -> None:
        with self._lock:
            for table in (self._native, self._proxy, self._upstream, self._upstream_handle):
                table.pop(goal_id, None)

    def _feedback(self, goal_id: str, feedback_message: Any) -> None:
        with self._lock:
            proxy = self._proxy.get(goal_id)
        if proxy is not None:
            proxy.publish_feedback(feedback_message.feedback)


class Nav2ProxyServer:
    """An action server that decides each goal, then relays the upstream result."""

    def __init__(
        self,
        node: Any,
        core: Any,
        forwarder: Nav2Forwarder,
        *,
        exposed_name: str = "navigate_to_pose_gated",
        poll_s: float = 0.02,
        import_module: ImportModule = importlib.import_module,
    ) -> None:
        action = _load(import_module, "rclpy.action")
        messages = _load(import_module, "nav2_msgs.action")
        groups = _load(import_module, "rclpy.callback_groups")
        self._result_type = messages.NavigateToPose.Result
        self._accept = action.GoalResponse.ACCEPT
        self._accept_cancel = action.CancelResponse.ACCEPT
        self._core = core
        self._forwarder = forwarder
        self._poll_s = poll_s
        self._server = action.ActionServer(
            node,
            messages.NavigateToPose,
            exposed_name,
            execute_callback=self._execute,
            goal_callback=lambda _request: self._accept,
            cancel_callback=self._cancel,
            callback_group=groups.ReentrantCallbackGroup(),
        )

    def _execute(self, handle: Any) -> Any:
        goal_id = bytes(handle.goal_id.uuid).hex()
        try:
            self._forwarder.attach(goal_id, handle)
            result = self._core.on_goal(handle.request, goal_id)
            if not result.accepted:
                handle.abort()  # the decision was published by the core
                return self._result_type()
            return self._relay(handle, goal_id)
        finally:
            self._forwarder.forget(goal_id)

    def _relay(self, handle: Any, goal_id: str) -> Any:
        sent = self._forwarder.upstream_goal_future(goal_id)
        upstream = self._wait(sent)
        if upstream is None or not upstream.accepted:
            handle.abort()
            return self._result_type()
        self._forwarder.remember_upstream_handle(goal_id, upstream)
        outcome = self._wait(upstream.get_result_async(), handle=handle, upstream_goal_id=goal_id)
        if outcome is None:
            handle.abort()
            return self._result_type()
        if outcome.status == _STATUS_SUCCEEDED:
            handle.succeed()
        elif outcome.status == _STATUS_CANCELED:
            handle.canceled()
        else:
            handle.abort()
        return outcome.result

    def _wait(self, future: Any, *, handle: Any = None, upstream_goal_id: str | None = None) -> Any:
        if future is None:
            return None
        cancelled = False
        while not future.done():
            if handle is not None and handle.is_cancel_requested and not cancelled and upstream_goal_id:
                self._forwarder.cancel(upstream_goal_id)
                cancelled = True
            time.sleep(self._poll_s)
        return future.result()

    def _cancel(self, handle: Any) -> Any:
        self._forwarder.cancel(bytes(handle.goal_id.uuid).hex())
        return self._accept_cancel
