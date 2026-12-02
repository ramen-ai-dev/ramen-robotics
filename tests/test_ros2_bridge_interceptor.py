"""Goal interceptor and the lazy rclpy adapter, against fake action interfaces. No ROS 2 is installed."""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from ramen_robotics.gate import GateConfig, RoboticsGate
from ramen_robotics.ros2_bridge import (
    NAV_TOOL_NAME,
    GoalInterceptorCore,
    NavGateConfig,
    NavGoalGate,
    StaticZoneStateProvider,
    make_forwarding_tool,
    nav_policy,
)
from ramen_robotics.ros2_bridge.adapters.rclpy_nav2 import (
    JsonDiagnosticsPublisher,
    Nav2Forwarder,
    Nav2ProxyServer,
    Ros2UnavailableError,
)
from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.fakes_nav2 import (
    BUNDLE,
    NOW,
    ZONE,
    DictMapper,
    FakeActionClient,
    FakeActionServer,
    FakeResult,
    FakeRosNode,
    FakeServerHandle,
    ListPublisher,
    RecordingForwarder,
    decide_by_rule,
    fake_import_module,
    restriction,
    snapshot,
    status,
)


def build_core(
    tmp: Path, forwarder: Any, *, publisher: Any = None, restricted: bool = False, stage: Any = None
) -> tuple[GoalInterceptorCore, FakeRamenServer]:
    server = FakeRamenServer(decide=decide_by_rule)
    robotics = RoboticsGate(
        {NAV_TOOL_NAME: make_forwarding_tool(forwarder)},
        config=GateConfig(mode="keyed", api_key=FAKE_API_KEY),
        client=server.keyed_client(),
        policy=nav_policy(BUNDLE),
    )
    zone = status(instruction=restriction()) if restricted else status()
    gate = NavGoalGate(
        robotics,
        StaticZoneStateProvider(snapshot(zone)),
        NavGateConfig(),
        journal_path=tmp / "nav.jsonl",
        clock=lambda: NOW,
    )
    return GoalInterceptorCore(gate, DictMapper(), publisher, stage=stage), server


def test_released_goal_is_accepted_forwarded_and_published(tmp_path: Path) -> None:
    forwarder, publisher, staged = RecordingForwarder(), ListPublisher(), []
    core, _ = build_core(
        tmp_path, forwarder, publisher=publisher, stage=lambda gid, native: staged.append((gid, native))
    )
    native = {"zones": [ZONE]}
    result = core.on_goal(native, "g-1")
    assert result.accepted and forwarder.ids == ["g-1"]
    assert staged == [("g-1", native)]
    assert publisher.decisions[0]["outcome"] == "RELEASED" and publisher.decisions[0]["action"] == "FORWARD"


def test_held_goal_never_reaches_the_forwarder_and_is_published(tmp_path: Path) -> None:
    forwarder, publisher = RecordingForwarder(), ListPublisher()
    core, server = build_core(tmp_path, forwarder, publisher=publisher, restricted=True)
    result = core.on_goal({"zones": [ZONE]}, "g-1")
    assert not result.accepted and forwarder.forwarded == [] and result.reason
    assert publisher.decisions[0]["outcome"] == "BLOCKED" and publisher.decisions[0]["receipt_id"]
    assert len(server.requests) == 1


def test_stale_zone_holds_with_zero_requests(tmp_path: Path) -> None:
    forwarder, publisher = RecordingForwarder(), ListPublisher()
    core, server = build_core(tmp_path, forwarder, publisher=publisher)
    result = core.on_goal({"zones": ["zone-unknown"]}, "g-1")
    assert not result.accepted and server.requests == [] and forwarder.forwarded == []
    assert publisher.decisions[0]["codes"] == ["ZONE_STATUS_MISSING"]


def test_a_failing_publisher_never_changes_the_verdict(tmp_path: Path) -> None:
    forwarder = RecordingForwarder()
    core, _ = build_core(tmp_path, forwarder, publisher=ListPublisher(fail=True))
    assert core.on_goal({"zones": [ZONE]}, "g-1").accepted and forwarder.ids == ["g-1"]


def test_a_goal_that_cannot_be_mapped_is_held_and_published(tmp_path: Path) -> None:
    forwarder, publisher = RecordingForwarder(), ListPublisher()
    core, server = build_core(tmp_path, forwarder, publisher=publisher)
    result = core.on_goal({"no_zones": True}, "g-1")
    assert not result.accepted and result.decision is None and "KeyError" in (result.reason or "")
    assert server.requests == [] and publisher.decisions[0]["stage"] == "map"


def test_a_staging_failure_is_held_before_the_gate_runs(tmp_path: Path) -> None:
    def broken(_: str, __: Any) -> None:
        raise RuntimeError("cannot stage")

    core, server = build_core(tmp_path, RecordingForwarder(), stage=broken)
    assert not core.on_goal({"zones": [ZONE]}, "g-1").accepted and server.requests == []


# -- the adapter against fake ROS 2 modules --------------------------------------------------------


def build_proxy(
    tmp: Path, *, restricted: bool = False
) -> tuple[Nav2ProxyServer, Nav2Forwarder, FakeRamenServer, ListPublisher]:
    import_module = fake_import_module()
    forwarder = Nav2Forwarder(object(), import_module=import_module)
    publisher = ListPublisher()
    core, server = build_core(
        tmp, forwarder, publisher=publisher, restricted=restricted, stage=forwarder.stage
    )
    proxy = Nav2ProxyServer(object(), core, forwarder, exposed_name="gated", import_module=import_module)
    return proxy, forwarder, server, publisher


def test_released_goal_is_sent_upstream_unchanged_and_the_result_is_relayed(tmp_path: Path) -> None:
    proxy, _, _, publisher = build_proxy(tmp_path)
    native = {"zones": [ZONE]}
    handle = FakeServerHandle(native)
    result = proxy._execute(handle)
    upstream = FakeActionClient.instances[0]
    assert upstream.sent == [native] and upstream.sent[0] is native
    assert handle.calls == ["succeed"] and result == "UPSTREAM-RESULT"
    assert publisher.decisions[0]["outcome"] == "RELEASED"


def test_held_goal_is_aborted_and_never_sent_upstream(tmp_path: Path) -> None:
    proxy, _, server, publisher = build_proxy(tmp_path, restricted=True)
    handle = FakeServerHandle({"zones": [ZONE]})
    result = proxy._execute(handle)
    assert handle.calls == ["abort"] and isinstance(result, FakeResult)
    assert FakeActionClient.instances[0].sent == [] and len(server.requests) == 1
    assert publisher.decisions[0]["action"] == "HOLD"


def test_upstream_refusal_and_cancellation_are_relayed(tmp_path: Path) -> None:
    proxy, _, _, _ = build_proxy(tmp_path)
    FakeActionClient.instances[0].handle.accepted = False
    refused = FakeServerHandle({"zones": [ZONE]})
    proxy._execute(refused)
    assert refused.calls == ["abort"]

    proxy, _, _, _ = build_proxy(tmp_path / "second")
    FakeActionClient.instances[0].handle.status = 5
    cancelled = FakeServerHandle({"zones": [ZONE]})
    proxy._execute(cancelled)
    assert cancelled.calls == ["canceled"]

    proxy, _, _, _ = build_proxy(tmp_path / "third")
    FakeActionClient.instances[0].handle.status = 6
    failed = FakeServerHandle({"zones": [ZONE]})
    proxy._execute(failed)
    assert failed.calls == ["abort"]


def test_feedback_and_cancel_pass_through(tmp_path: Path) -> None:
    proxy, forwarder, _, _ = build_proxy(tmp_path)
    handle = FakeServerHandle({"zones": [ZONE]})
    goal_id = bytes(handle.goal_id.uuid).hex()
    forwarder.attach(goal_id, handle)
    forwarder._feedback(goal_id, type("FB", (), {"feedback": "distance=3"})())
    assert handle.feedback == ["distance=3"]
    upstream = FakeActionClient.instances[0]
    forwarder.remember_upstream_handle(goal_id, upstream.handle)
    assert proxy._cancel(handle) == "CANCEL_ACCEPT"
    assert upstream.handle.cancelled == [True]
    forwarder.forget(goal_id)
    proxy._cancel(handle)
    assert upstream.handle.cancelled == [True]


def test_the_server_registers_with_the_exposed_name_and_a_reentrant_group(tmp_path: Path) -> None:
    build_proxy(tmp_path)
    server = FakeActionServer.instances[0]
    assert server.name == "gated" and server.kwargs["callback_group"] == "reentrant"
    assert server.kwargs["goal_callback"](object()) == "ACCEPT"
    assert FakeActionClient.instances[0].name == "navigate_to_pose"


def test_a_goal_that_was_never_staged_cannot_be_forwarded() -> None:
    forwarder = Nav2Forwarder(object(), import_module=fake_import_module())
    with pytest.raises(KeyError):
        forwarder.forward("missing", {})


def test_diagnostics_publisher_writes_json_on_the_topic() -> None:
    node = FakeRosNode()
    publisher = JsonDiagnosticsPublisher(node, "/diag", import_module=fake_import_module())
    publisher.publish({"b": 1, "a": ["x"]})
    assert json.loads(node.published[0].data) == {"a": ["x"], "b": 1}


@pytest.mark.parametrize(
    "missing", ["rclpy.action", "nav2_msgs.action", "std_msgs.msg", "rclpy.callback_groups"]
)
def test_adapters_explain_a_missing_ros2_install(missing: str) -> None:
    base = fake_import_module()

    def without(name: str) -> Any:
        if name == missing:
            raise ModuleNotFoundError(name)
        return base(name)

    with pytest.raises(Ros2UnavailableError, match="ROS 2"):
        if missing == "std_msgs.msg":
            JsonDiagnosticsPublisher(FakeRosNode(), import_module=without)
        elif missing == "rclpy.callback_groups":
            core = object()
            Nav2ProxyServer(
                object(), core, Nav2Forwarder(object(), import_module=base), import_module=without
            )
        else:
            Nav2Forwarder(object(), import_module=without)
    assert issubclass(Ros2UnavailableError, ImportError)


def test_importing_the_package_and_adapter_never_loads_ros2() -> None:
    code = textwrap.dedent(
        """
        import importlib.abc, sys

        class Block(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in {"rclpy", "nav2_msgs", "action_msgs", "std_msgs"}:
                    raise ImportError("ROS 2 must not be imported: " + name)

        sys.meta_path.insert(0, Block())
        import ramen_robotics.ros2_bridge
        import ramen_robotics.ros2_bridge.adapters.rclpy_nav2 as adapter
        try:
            adapter.Nav2Forwarder(object())
        except adapter.Ros2UnavailableError:
            print("ok")
        """
    )
    completed = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)  # noqa: S603
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "ok"
