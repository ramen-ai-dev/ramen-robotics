"""Gate policies (RFC 0005): custom bundles and tool sets over the real SDK clients and a fake server."""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.tools import BaseTool, tool

from ramen_robotics.gate import (
    GateConfig,
    GateConfigError,
    GatePolicy,
    Outcome,
    RoboticsGate,
    ToolSpec,
    evaluated_text,
    verify_audit_file,
)
from ramen_robotics.gate.engine import ToolNodeEngine, build_engine
from tests.fakes import (
    FAKE_API_KEY,
    OTHER_KEY,
    FakeRamenServer,
    RecordingController,
    signed_receipt,
    transfer_payload,
)

BUNDLE = "ramen__contractual_eligibility_invariance"
KEYED = GateConfig(mode="keyed", api_key=FAKE_API_KEY)
TRIAL = GateConfig(mode="trial")
CALL = {"goal_id": "g-1", "value": 1.5}


def probe_problem(arguments: Any) -> str | None:
    return None if isinstance(arguments.get("value"), float) else "value (float_type)"


class Recorder:
    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[str] = []
        self.fail = fail

    def tool(self) -> BaseTool:
        calls = self.calls

        @tool
        def probe_action(goal_id: str, value: float) -> str:
            """Record one released call."""
            calls.append(goal_id)
            return f"released {goal_id}"

        return probe_action


def policy(validator: Any = probe_problem, bundle: str = BUNDLE) -> GatePolicy:
    return GatePolicy.for_bundle(bundle, [ToolSpec("probe_action", validator)], name="probe")


def gate_for(
    server: FakeRamenServer,
    recorder: Recorder,
    config: GateConfig = KEYED,
    gate_policy: GatePolicy | None = None,
    **kw: Any,
) -> RoboticsGate:
    client = server.trial_client() if config.mode == "trial" else server.keyed_client()
    return RoboticsGate(
        {"probe_action": recorder.tool()},
        config=config,
        client=client,
        policy=gate_policy or policy(),
        **kw,
    )


def test_default_policy_is_industrial_and_recorded(tmp_path: Path) -> None:
    server, controller = FakeRamenServer(), RecordingController()
    audit = tmp_path / "audit.jsonl"
    gate = RoboticsGate(
        {"dispatch_manipulation": controller.tool()},
        config=KEYED,
        client=server.keyed_client(),
        audit_path=str(audit),
    )
    assert gate.policy is GatePolicy.industrial() and gate.policy.name == "industrial"
    decision = gate.dispatch("dispatch_manipulation", transfer_payload())
    assert decision.outcome is Outcome.RELEASED
    assert decision.bundle_ids == ("ramen__industrial_iot_actuation_invariance",)
    line = json.loads(audit.read_text().splitlines()[0])
    assert line["policy"] == "industrial" and line["bundle_ids"] == list(decision.bundle_ids)
    assert verify_audit_file(audit) == []


def test_custom_bundle_is_sent_recorded_and_released(tmp_path: Path) -> None:
    server, recorder = FakeRamenServer(), Recorder()
    audit = tmp_path / "audit.jsonl"
    gate = gate_for(server, recorder, audit_path=str(audit))
    decision = gate.dispatch("probe_action", CALL, tool_call_id="call-1")
    assert decision.outcome is Outcome.RELEASED and decision.executed
    assert decision.bundle_ids == (BUNDLE,) and decision.receipt_verified
    assert recorder.calls == ["g-1"]
    assert json.loads(server.requests[0].content)["bundle_ids"] == [BUNDLE]
    line = json.loads(audit.read_text().splitlines()[0])
    assert line["policy"] == "probe" and line["bundle_ids"] == [BUNDLE]
    assert line["input_text"] == evaluated_text("probe_action", CALL)
    assert verify_audit_file(audit) == []
    assert gate.tool_names == ("probe_action",)


def test_custom_policy_runs_in_trial_mode_with_one_bundle() -> None:
    server, recorder = FakeRamenServer(), Recorder()
    decision = gate_for(server, recorder, TRIAL).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.RELEASED and decision.receipt_class == "trial"
    assert json.loads(server.requests[0].content)["bundle_ids"] == [BUNDLE]
    assert server.requests[0].url.path == "/api/v1/paas/try"


def test_custom_block_never_releases() -> None:
    server, recorder = FakeRamenServer(decide=lambda _: False), Recorder()
    decision = gate_for(server, recorder).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.BLOCKED and not decision.executed
    assert recorder.calls == [] and decision.verdict == "BLOCK" and decision.receipt_verified


def test_unregistered_tool_holds_without_a_request() -> None:
    server, recorder = FakeRamenServer(), Recorder()
    decision = gate_for(server, recorder).dispatch("launch_rocket", CALL)
    assert decision.outcome is Outcome.LOCAL_BLOCK and "not registered" in (decision.reason or "")
    assert server.requests == [] and recorder.calls == []


def test_validator_problem_holds_without_a_request_and_is_scrubbed() -> None:
    def leaky(_: Any) -> str:
        return f"value (float_type) Authorization: Bearer {FAKE_API_KEY}"

    server, recorder = FakeRamenServer(), Recorder()
    decision = gate_for(server, recorder, gate_policy=policy(leaky)).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.LOCAL_BLOCK and "float_type" in (decision.reason or "")
    assert FAKE_API_KEY not in (decision.reason or "")
    assert server.requests == [] and recorder.calls == []


def test_validator_failure_holds_and_names_only_the_exception_type() -> None:
    def broken(_: Any) -> str | None:
        raise KeyError("secret-looking-detail")

    server, recorder = FakeRamenServer(), Recorder()
    decision = gate_for(server, recorder, gate_policy=policy(broken)).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.LOCAL_BLOCK
    assert "KeyError" in (decision.reason or "") and "secret-looking-detail" not in (decision.reason or "")
    assert server.requests == []


def test_invalid_arguments_hold_with_the_policy_validator() -> None:
    server, recorder = FakeRamenServer(), Recorder()
    decision = gate_for(server, recorder).dispatch("probe_action", {"goal_id": "g-1", "value": "high"})
    assert decision.outcome is Outcome.LOCAL_BLOCK and server.requests == []


def test_shadow_mode_environment_never_releases_a_block(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAMEN_SHADOW_MODE", "1")
    server, recorder = FakeRamenServer(decide=lambda _: False), Recorder()
    decision = gate_for(server, recorder).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.BLOCKED and not decision.executed and recorder.calls == []


def test_engine_enforces_even_when_the_environment_asks_for_shadow_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RAMEN_SHADOW_MODE", "1")
    engine = build_engine(
        policy(), FakeRamenServer().keyed_client(), {"probe_action": Recorder().tool()}, None
    )
    assert isinstance(engine, ToolNodeEngine) and engine.shadow_mode is False


def test_trial_with_two_bundles_is_refused_at_construction() -> None:
    two = GatePolicy(
        name="two", bundle_ids=(BUNDLE, "ramen__shield_core_it"), tools=(ToolSpec("probe_action"),)
    )
    with pytest.raises(GateConfigError, match="exactly one bundle"):
        RoboticsGate({"probe_action": Recorder().tool()}, config=TRIAL, policy=two)


def test_keyed_policy_with_two_bundles_sends_both() -> None:
    two = GatePolicy(
        name="two", bundle_ids=(BUNDLE, "ramen__shield_core_it"), tools=(ToolSpec("probe_action"),)
    )
    server, recorder = FakeRamenServer(), Recorder()
    decision = gate_for(server, recorder, gate_policy=two).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.RELEASED
    assert json.loads(server.requests[0].content)["bundle_ids"] == [BUNDLE, "ramen__shield_core_it"]


def test_registry_rules_for_custom_policies() -> None:
    with pytest.raises(ValueError, match="does not permit"):
        RoboticsGate({"launch_rocket": Recorder().tool()}, config=GateConfig(mode="local"), policy=policy())
    with pytest.raises(ValueError, match="at least one registered tool"):
        RoboticsGate({}, config=GateConfig(mode="local"), policy=policy())
    with pytest.raises(ValueError, match="must match"):
        RoboticsGate({"probe_action": _renamed()}, config=GateConfig(mode="local"), policy=policy())


def _renamed() -> BaseTool:
    @tool
    def other_name(goal_id: str) -> str:
        """Another tool."""
        return goal_id

    return other_name


@pytest.mark.parametrize(
    "build",
    [
        lambda: GatePolicy(name=" ", bundle_ids=(BUNDLE,), tools=(ToolSpec("a"),)),
        lambda: GatePolicy(name="p", bundle_ids=(), tools=(ToolSpec("a"),)),
        lambda: GatePolicy(name="p", bundle_ids=(" ",), tools=(ToolSpec("a"),)),
        lambda: GatePolicy(name="p", bundle_ids=(BUNDLE, BUNDLE), tools=(ToolSpec("a"),)),
        lambda: GatePolicy(name="p", bundle_ids=(BUNDLE,), tools=()),
        lambda: GatePolicy(name="p", bundle_ids=(BUNDLE,), tools=(ToolSpec("a"), ToolSpec("a"))),
        lambda: ToolSpec(""),
        lambda: GatePolicy(name="p", bundle_ids=(BUNDLE,), tools=(ToolSpec("a"),), engine="industrial_agent"),
    ],
    ids=[
        "name",
        "no_bundle",
        "blank_bundle",
        "duplicate_bundle",
        "no_tools",
        "duplicate_tool",
        "blank_tool",
        "engine",
    ],
)
def test_invalid_policies_are_refused(build: Any) -> None:
    with pytest.raises(GateConfigError):
        build()


def test_allow_with_signature_from_another_key_holds() -> None:
    def tamper(data: dict[str, Any]) -> None:
        canonical = data["receipt"]["canonical_payload"].encode("utf-8")
        data["receipt"]["signature"] = base64.urlsafe_b64encode(OTHER_KEY.sign(canonical)).decode()

    server, recorder = FakeRamenServer(tamper=tamper), Recorder()
    decision = gate_for(server, recorder).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.HOLD_UNVERIFIED and recorder.calls == []


def test_replayed_block_receipt_on_an_allow_holds() -> None:
    def tamper(data: dict[str, Any]) -> None:
        text = evaluated_text("probe_action", CALL)
        data["receipt"] = signed_receipt(text, allowed=False, receipt_id=data["receipt"]["id"])

    server, recorder = FakeRamenServer(tamper=tamper), Recorder()
    decision = gate_for(server, recorder).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.HOLD_UNVERIFIED and recorder.calls == []


def test_receipt_for_other_input_holds() -> None:
    def tamper(data: dict[str, Any]) -> None:
        other = evaluated_text("probe_action", {"goal_id": "g-other", "value": 1.5})
        data["receipt"] = signed_receipt(other, allowed=True, receipt_id=data["receipt"]["id"])

    server, recorder = FakeRamenServer(tamper=tamper), Recorder()
    decision = gate_for(server, recorder).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.HOLD_UNVERIFIED and recorder.calls == []


def test_deadline_passed_before_release_holds() -> None:
    now = [0.0]

    def slow_allow(_: str) -> bool:
        now[0] += 5.0
        return True

    server, recorder = FakeRamenServer(decide=slow_allow), Recorder()
    config = GateConfig(mode="keyed", api_key=FAKE_API_KEY, deadline_s=1.0)
    decision = gate_for(server, recorder, config, clock=lambda: now[0]).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.HOLD_TIMEOUT and recorder.calls == []
    assert decision.verdict == "ALLOW" and decision.receipt_verified


def test_transport_failure_holds_and_scrubs_the_key(caplog: pytest.LogCaptureFixture) -> None:
    error = httpx.ConnectError(f"connection refused; Authorization: Bearer {FAKE_API_KEY}")
    server, recorder = FakeRamenServer(fail_with=error), Recorder()
    gate = gate_for(server, recorder)
    with caplog.at_level(logging.INFO, logger="ramen_robotics.gate"):
        decision = gate.dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.HOLD_UNAVAILABLE
    assert FAKE_API_KEY not in (decision.reason or "") and FAKE_API_KEY not in caplog.text
    assert FAKE_API_KEY not in repr(gate) and recorder.calls == []


def test_trial_limit_holds() -> None:
    server, recorder = FakeRamenServer(limit_after=0), Recorder()
    decision = gate_for(server, recorder, TRIAL).dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.HOLD_TRIAL_LIMIT and recorder.calls == []


def test_host_tool_error_after_release_is_reported() -> None:
    @tool
    def probe_action(goal_id: str, value: float) -> str:
        """Fail after release."""
        raise RuntimeError("controller rejected the goal")

    gate = RoboticsGate(
        {"probe_action": probe_action}, config=KEYED, client=FakeRamenServer().keyed_client(), policy=policy()
    )
    decision = gate.dispatch("probe_action", CALL)
    assert decision.outcome is Outcome.HOLD_TOOL_ERROR and not decision.executed


def test_local_mode_holds_live_dispatches_for_custom_policies() -> None:
    recorder = Recorder()
    gate = RoboticsGate({"probe_action": recorder.tool()}, config=GateConfig(mode="local"), policy=policy())
    assert gate.dispatch("probe_action", CALL).outcome is Outcome.HOLD_UNAVAILABLE
    assert gate.dispatch("probe_action", {"goal_id": "g", "value": "x"}).outcome is Outcome.LOCAL_BLOCK
    assert recorder.calls == []


def test_from_env_accepts_a_policy() -> None:
    with RoboticsGate.from_env({"probe_action": Recorder().tool()}, environ={}, policy=policy()) as gate:
        assert gate.policy.name == "probe" and gate.mode == "local"


def test_industrial_policy_cannot_be_rebuilt_with_other_bundles() -> None:
    with pytest.raises(GateConfigError):
        GatePolicy(
            name="x",
            bundle_ids=(BUNDLE,),
            tools=(ToolSpec("dispatch_manipulation"),),
            engine="industrial_agent",
        )
    assert GatePolicy.industrial().tool_names == (
        "adjust_plc_setpoint",
        "dispatch_manipulation",
        "mutate_safety_parameter",
    )
