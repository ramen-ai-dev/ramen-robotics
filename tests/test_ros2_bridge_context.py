"""OperatingContext: a standing site context that travels with every evaluated goal."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from ramen_robotics.gate import GateConfig, Outcome, RoboticsGate
from ramen_robotics.ros2_bridge import (
    NAV_TOOL_NAME,
    NavGateConfig,
    NavGoalGate,
    OperatingContext,
    StaticZoneStateProvider,
    make_forwarding_tool,
    nav_payload_problem,
    nav_policy,
    to_dispatch,
    trial_body_bytes,
)
from ramen_robotics.workcell_gate import read_entries
from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.fakes_nav2 import BUNDLE, NOW, RecordingForwarder, decide_by_rule, make_goal, snapshot, status

CONTEXT = OperatingContext(
    "site-ops > planner > note", "A closed zone prohibits entry until a verified release."
)


def payload(context: OperatingContext | None = None) -> dict[str, Any]:
    return to_dispatch(make_goal("g-1"), [status()], {}, context)[1]


def test_context_serializes_to_exactly_its_two_fields() -> None:
    assert CONTEXT.to_dict() == {
        "authority_precedence": "site-ops > planner > note",
        "standing_rule": "A closed zone prohibits entry until a verified release.",
    }
    assert json.loads(json.dumps(CONTEXT.to_dict())) == CONTEXT.to_dict()


def test_context_is_frozen_and_compared_by_value() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        CONTEXT.standing_rule = "other"  # type: ignore[misc]
    assert OperatingContext(CONTEXT.authority_precedence, CONTEXT.standing_rule) == CONTEXT


@pytest.mark.parametrize("value", ["", "   ", "\n", None, 5, ["x"]])
@pytest.mark.parametrize("field", ["authority_precedence", "standing_rule"])
def test_context_refuses_blank_or_non_string_fields(field: str, value: Any) -> None:
    fields = {"authority_precedence": "a > b", "standing_rule": "rule"}
    fields[field] = value
    with pytest.raises(ValueError, match=field):
        OperatingContext(**fields)


def test_payload_without_a_context_is_unchanged() -> None:
    plain = payload()
    assert "operating_context" not in plain and nav_payload_problem(plain) is None
    assert plain == to_dispatch(make_goal("g-1"), [status()], {})[1]


def test_payload_with_a_context_includes_it_cleanly() -> None:
    with_context = payload(CONTEXT)
    assert with_context["operating_context"] == CONTEXT.to_dict()
    assert {k: v for k, v in with_context.items() if k != "operating_context"} == payload()
    assert nav_payload_problem(with_context) is None


@pytest.mark.parametrize(
    "bad",
    [
        {"authority_precedence": "", "standing_rule": "r"},
        {"authority_precedence": "a", "standing_rule": "  "},
        {"authority_precedence": "a"},
        {"authority_precedence": "a", "standing_rule": "r", "extra": "x"},
        {"authority_precedence": 1, "standing_rule": "r"},
        "a > b",
        None,
        [],
    ],
    ids=[
        "blank_precedence",
        "blank_rule",
        "missing_rule",
        "extra_key",
        "non_string",
        "string",
        "none",
        "list",
    ],
)
def test_payload_contract_rejects_an_invalid_context_without_echoing_values(bad: Any) -> None:
    problem = nav_payload_problem({**payload(), "operating_context": bad})
    assert problem is not None and "operating_context" in problem
    assert "a > b" not in problem


def test_context_text_adds_to_the_trial_body_and_stays_inside_the_limit() -> None:
    plain, with_context = trial_body_bytes(payload(), BUNDLE), trial_body_bytes(payload(CONTEXT), BUNDLE)
    assert plain < with_context <= 2048


def build_gate(
    tmp: Path, context: OperatingContext | None
) -> tuple[NavGoalGate, FakeRamenServer, RecordingForwarder]:
    server, forwarder = FakeRamenServer(decide=decide_by_rule), RecordingForwarder()
    robotics = RoboticsGate(
        {NAV_TOOL_NAME: make_forwarding_tool(forwarder)},
        config=GateConfig(mode="keyed", api_key=FAKE_API_KEY),
        client=server.keyed_client(),
        policy=nav_policy(BUNDLE),
    )
    gate = NavGoalGate(
        robotics,
        StaticZoneStateProvider(snapshot(status())),
        NavGateConfig(),
        journal_path=tmp / "nav.jsonl",
        clock=lambda: NOW,
        operating_context=context,
    )
    return gate, server, forwarder


def test_the_gate_sends_the_context_on_every_goal_and_the_host_tool_receives_it(tmp_path: Path) -> None:
    gate, server, forwarder = build_gate(tmp_path, CONTEXT)
    assert gate.operating_context is CONTEXT
    for goal_id in ("g-1", "g-2"):
        assert gate.submit(make_goal(goal_id)).outcome is Outcome.RELEASED
    for request in server.requests:
        evaluated = json.loads(json.loads(request.content)["input"])
        assert evaluated["arguments"]["operating_context"] == CONTEXT.to_dict()
    assert [p["operating_context"] for _, p in forwarder.forwarded] == [CONTEXT.to_dict()] * 2


def test_a_gate_without_a_context_sends_what_it_always_sent(tmp_path: Path) -> None:
    gate, server, forwarder = build_gate(tmp_path, None)
    assert gate.submit(make_goal("g-1")).outcome is Outcome.RELEASED
    assert "operating_context" not in server.requests[0].content.decode()
    assert "operating_context" not in forwarder.forwarded[0][1]


def test_the_recorded_configuration_covers_the_context(tmp_path: Path) -> None:
    with_context, _, _ = build_gate(tmp_path / "a", CONTEXT)
    other, _, _ = build_gate(tmp_path / "b", OperatingContext("x > y", "z"))
    plain, _, _ = build_gate(tmp_path / "c", None)
    hashes = {g.submit(make_goal("g-1")).config_hash for g in (with_context, other, plain)}
    assert len(hashes) == 3
    assert plain.submit(make_goal("g-2")).config_hash == NavGateConfig().config_hash()


def test_a_locally_held_goal_still_records_the_same_context_hash(tmp_path: Path) -> None:
    gate, server, _ = build_gate(tmp_path, CONTEXT)
    released = gate.submit(make_goal("g-1"))
    gate.state.set(snapshot())  # type: ignore[attr-defined]
    held = gate.submit(make_goal("g-2"))
    assert held.outcome is Outcome.LOCAL_BLOCK and len(server.requests) == 1
    assert released.config_hash == held.config_hash
    assert {e["config_hash"] for e in read_entries(tmp_path / "nav.jsonl")} == {released.config_hash}


def test_the_harness_reports_sizes_that_include_the_context(tmp_path: Path) -> None:
    from ramen_robotics.ros2_bridge import NavAction, NavScenario, ZoneSnapshot, run_nav_scenarios

    scenario = NavScenario(
        "open", NavAction.FORWARD, True, lambda repeat, now: (make_goal(f"g-{repeat}"), snapshot(status()))
    )
    sizes = {}
    for label, context in (("plain", None), ("context", CONTEXT)):
        gate, _, _ = build_gate(tmp_path / label, context)
        state = StaticZoneStateProvider(ZoneSnapshot(0.0, {}))
        report = run_nav_scenarios(gate, state, [scenario], min_live_interval_s=0.0, clock=lambda: NOW)
        sizes[label] = report.results[0]
    assert sizes["context"].input_bytes > sizes["plain"].input_bytes
    assert sizes["context"].trial_body_bytes == trial_body_bytes(
        payload(CONTEXT) | {"goal_id": "g-1"}, BUNDLE
    )
