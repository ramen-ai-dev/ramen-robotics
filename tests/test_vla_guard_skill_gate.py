"""System 2: the skill gate mints an envelope only from a verified ALLOW, and fails closed otherwise."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import httpx
import pytest
from langchain_core.tools import tool
from ramen_ai.constants import TRIAL_MAX_BODY_BYTES
from ramen_foundry import INDUSTRIAL_IOT_ACTUATION_INVARIANCE_BUNDLE_ID

from ramen_robotics.gate import (
    GateConfig,
    GatePolicy,
    OperatingContext,
    Outcome,
    ToolSpec,
    evaluated_text,
)
from ramen_robotics.vla_guard import (
    HAZARD_OPERATOR_IN_ZONE,
    TOOL_NAME,
    EnvelopeInstaller,
    EnvelopeSlot,
    SkillFindingCode,
    SkillGate,
    skill_payload_problem,
    skill_policy,
    to_dispatch,
)
from ramen_robotics.vla_guard.payload import policy_carries_extras
from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.fakes_vla import (
    LIMITS,
    FakeClock,
    SteppingClock,
    decide_by_marker,
    make_gate,
    make_proposal,
)

CONTEXT = OperatingContext("site-ops > planner > note", "A restricted area stays closed until released.")


def make_skill_gate(gate: Any, installer: EnvelopeInstaller, clock: Any = None, **options: Any) -> SkillGate:
    return SkillGate(gate, installer, LIMITS, clock=clock or FakeClock(), **options)


def sent_arguments(server: FakeRamenServer, index: int = 0) -> dict[str, Any]:
    body = json.loads(server.requests[index].content)
    return dict(json.loads(body["input"])["arguments"])


# -- release ------------------------------------------------------------------------------------


def test_a_verified_allow_mints_a_bound_envelope_and_installs_it() -> None:
    gate, installer, server = make_gate()
    clock = FakeClock(500.0)
    skills = make_skill_gate(gate, installer, clock, ttl_s=4.0)
    decision = skills.release_skill(make_proposal())
    envelope = decision.envelope
    assert decision.released and not decision.hold and decision.gate is not None
    assert decision.gate.outcome is Outcome.RELEASED and envelope is not None
    assert skills.slot.current() is envelope
    assert envelope.max_tcp_speed_mps == 0.5 and envelope.max_force == 20.0
    assert envelope.min_human_separation_m == LIMITS.min_human_separation_m
    assert envelope.frame_id == LIMITS.frame_id and envelope.keep_out == LIMITS.keep_out
    assert envelope.receipt_id == decision.gate.receipt_id and envelope.receipt_class == "production"
    assert envelope.issued_at == 500.0 and envelope.expires_at == 504.0
    sent = json.loads(server.requests[0].content)["input"]
    assert envelope.payload_sha256 == hashlib.sha256(sent.encode()).hexdigest()
    assert envelope.to_dict()["ttl_s"] == 4.0 and "target" not in envelope.to_dict()


def test_the_nine_payload_keys_carry_the_proposal_and_the_time_anchor() -> None:
    gate, installer, server = make_gate()
    make_skill_gate(gate, installer).release_skill(make_proposal())
    arguments = sent_arguments(server)
    assert set(arguments) == {
        "robot_id",
        "action_type",
        "target_object",
        "destination_target",
        "commanded_velocity_mps",
        "commanded_force_nm",
        "human_proximity_meters",
        "active_hazard_flags",
        "scene_context_id",
    }
    assert arguments["scene_context_id"] == "SCENE-TEST/2026-11-24T12:00:00+00:00/skill-1"
    assert arguments["commanded_velocity_mps"] == 0.5 and arguments["commanded_force_nm"] == 20.0
    assert arguments["human_proximity_meters"] == 2.0 and arguments["active_hazard_flags"] == []


def test_a_human_inside_the_collaborative_zone_adds_the_derived_hazard_flag_once() -> None:
    gate, installer, server = make_gate()
    skills = make_skill_gate(gate, installer)
    skills.release_skill(make_proposal(human_separation_m=0.4, hazards=("EXISTING",)))
    skills.release_skill(make_proposal(human_separation_m=0.4, hazards=(HAZARD_OPERATOR_IN_ZONE,)))
    assert sent_arguments(server, 0)["active_hazard_flags"] == ["EXISTING", HAZARD_OPERATOR_IN_ZONE]
    assert sent_arguments(server, 1)["active_hazard_flags"] == [HAZARD_OPERATOR_IN_ZONE]


def test_proposal_keep_out_volumes_only_add_to_the_site_volumes() -> None:
    from ramen_robotics.vla_guard import KeepOutSphere

    gate, installer, _ = make_gate()
    extra = KeepOutSphere((0.0, 0.0, 0.0), 0.2, "task")
    envelope = make_skill_gate(gate, installer).release_skill(make_proposal(keep_out=(extra,))).envelope
    assert envelope is not None and envelope.keep_out == (*LIMITS.keep_out, extra)


def test_the_time_to_live_starts_when_the_proposal_is_submitted() -> None:
    gate, installer, _ = make_gate()
    clock = SteppingClock(1.0, start=10.0)  # every read of the clock is one second later
    decision = make_skill_gate(gate, installer, clock, ttl_s=5.0).release_skill(make_proposal())
    assert decision.envelope is not None
    assert decision.envelope.issued_at == 10.0 and decision.envelope.expires_at == 15.0


def test_an_envelope_that_is_expired_at_issue_is_refused() -> None:
    gate, installer, _ = make_gate()
    skills = make_skill_gate(gate, installer, SteppingClock(10.0), ttl_s=5.0)
    decision = skills.release_skill(make_proposal())
    assert decision.envelope is None and skills.slot.current() is None
    assert [f.code for f in decision.findings] == [SkillFindingCode.EXPIRED_AT_ISSUE]


# -- fail closed: every hold outcome ------------------------------------------------------------


def failing_tool() -> Any:
    @tool(TOOL_NAME)
    def dispatch_manipulation(
        robot_id: str,
        action_type: str,
        target_object: str,
        destination_target: str,
        commanded_velocity_mps: float,
        commanded_force_nm: float,
        human_proximity_meters: float,
        active_hazard_flags: list[str],
        scene_context_id: str,
    ) -> str:
        """Fails after release."""
        raise RuntimeError("installer failed")

    return dispatch_manipulation


def rejecting_policy() -> GatePolicy:
    return GatePolicy.for_bundle(
        INDUSTRIAL_IOT_ACTUATION_INVARIANCE_BUNDLE_ID,
        [ToolSpec(TOOL_NAME, lambda _: "rejected")],
        name="reject",
    )


def corrupt_signature(data: dict[str, Any]) -> None:
    data["receipt"]["signature"] = "AAAA" + data["receipt"]["signature"][4:]


HOLD_CASES: dict[str, tuple[Outcome, dict[str, Any], dict[str, Any]]] = {
    "blocked": (Outcome.BLOCKED, {}, {"target": "FORBIDDEN-TARGET part"}),
    "local_block": (Outcome.LOCAL_BLOCK, {"policy": rejecting_policy()}, {}),
    "unverified": (Outcome.HOLD_UNVERIFIED, {"server": FakeRamenServer(tamper=corrupt_signature)}, {}),
    "timeout": (
        Outcome.HOLD_TIMEOUT,
        {
            "config": GateConfig(mode="keyed", api_key=FAKE_API_KEY, deadline_s=1.0),
            "clock": SteppingClock(5.0),
        },
        {},
    ),
    "unavailable": (
        Outcome.HOLD_UNAVAILABLE,
        {"server": FakeRamenServer(fail_with=httpx.ConnectError("down"))},
        {},
    ),
    "local_mode": (Outcome.HOLD_UNAVAILABLE, {"config": GateConfig(mode="local")}, {}),
    "trial_limit": (
        Outcome.HOLD_TRIAL_LIMIT,
        {"config": GateConfig(mode="trial"), "server": FakeRamenServer(limit_after=0)},
        {},
    ),
    "tool_error": (Outcome.HOLD_TOOL_ERROR, {"tool": failing_tool()}, {}),
}


@pytest.mark.parametrize("name", list(HOLD_CASES))
def test_no_envelope_is_ever_created_from_a_hold_outcome(name: str) -> None:
    outcome, options, changes = HOLD_CASES[name]
    options = dict(options)
    if "server" in options and options["server"].decide is not decide_by_marker:
        options["server"].decide = decide_by_marker
    gate, installer, _ = make_gate(**options)
    skills = make_skill_gate(gate, installer)
    decision = skills.release_skill(make_proposal(**changes))
    assert decision.gate is not None and decision.gate.outcome is outcome
    assert decision.envelope is None and decision.hold and skills.slot.current() is None
    assert decision.gate.executed is False or outcome is Outcome.HOLD_TOOL_ERROR


def test_a_block_returns_the_steering_text_for_the_planner() -> None:
    gate, installer, _ = make_gate()
    decision = make_skill_gate(gate, installer).release_skill(make_proposal(target="FORBIDDEN-TARGET part"))
    assert decision.steering == "Hold the arm and route the task to a human."


def test_a_blocked_proposal_is_not_retried() -> None:
    gate, installer, server = make_gate()
    skills = make_skill_gate(gate, installer)
    skills.release_skill(make_proposal(target="FORBIDDEN-TARGET part"))
    assert len(server.requests) == 1


# -- local holds, zero requests -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"human_separation_m": None}, SkillFindingCode.SEPARATION_MISSING),
        ({"max_tcp_speed_mps": 1.5}, SkillFindingCode.SPEED_ABOVE_SITE_LIMIT),
        ({"max_force": 60.0}, SkillFindingCode.FORCE_ABOVE_SITE_LIMIT),
        ({"max_tcp_speed_mps": float("nan")}, SkillFindingCode.PROPOSAL_INVALID),
        ({"max_force": float("inf")}, SkillFindingCode.PROPOSAL_INVALID),
        ({"human_separation_m": -1.0}, SkillFindingCode.PROPOSAL_INVALID),
        ({"action_type": "STAB"}, SkillFindingCode.PROPOSAL_INVALID),
        ({"robot_id": " "}, SkillFindingCode.PROPOSAL_INVALID),
        ({"target": ""}, SkillFindingCode.PROPOSAL_INVALID),
        ({"scene_id": ""}, SkillFindingCode.PROPOSAL_INVALID),
        ({"max_tcp_speed_mps": "fast"}, SkillFindingCode.PROPOSAL_INVALID),
    ],
)
def test_local_findings_hold_without_a_request(changes: dict[str, Any], code: SkillFindingCode) -> None:
    gate, installer, server = make_gate()
    skills = make_skill_gate(gate, installer)
    decision = skills.release_skill(make_proposal(**changes))
    assert decision.gate is None and decision.envelope is None and server.requests == []
    assert code in [finding.code for finding in decision.findings] and skills.slot.current() is None


def test_a_missing_separation_reading_is_never_read_as_nobody_is_near() -> None:
    gate, installer, server = make_gate()
    decision = make_skill_gate(gate, installer).release_skill(make_proposal(human_separation_m=None))
    assert decision.hold and server.requests == []
    assert decision.findings[0].to_dict() == {
        "code": "SEPARATION_MISSING",
        "check": "skill_gate",
        "detail": "no human-separation reading",
    }


# -- running envelope ---------------------------------------------------------------------------


def test_a_held_new_proposal_does_not_revoke_the_running_envelope() -> None:
    gate, installer, _ = make_gate()
    skills = make_skill_gate(gate, installer)
    first = skills.release_skill(make_proposal()).envelope
    held = skills.release_skill(make_proposal(skill_id="skill-2", target="FORBIDDEN-TARGET part"))
    assert held.envelope is None and skills.slot.current() is first
    local = skills.release_skill(make_proposal(skill_id="skill-3", human_separation_m=None))
    assert local.envelope is None and skills.slot.current() is first
    second = skills.release_skill(make_proposal(skill_id="skill-4")).envelope
    assert second is not None and second is not first and skills.slot.current() is second


def test_revoke_drops_the_running_envelope_on_request() -> None:
    gate, installer, _ = make_gate()
    skills = make_skill_gate(gate, installer)
    envelope = skills.release_skill(make_proposal()).envelope
    assert envelope is not None
    assert skills.revoke("another-id") is False and skills.slot.current() is envelope
    assert skills.revoke() is True and skills.slot.current() is None


def test_a_slot_can_be_shared_with_a_filter() -> None:
    gate, installer, _ = make_gate()
    slot = EnvelopeSlot()
    skills = make_skill_gate(gate, installer, slot=slot)
    assert skills.slot is slot and skills.release_skill(make_proposal()).envelope is slot.current()


# -- trial and production receipts --------------------------------------------------------------


def test_trial_envelopes_are_allowed_by_default_and_carry_their_receipt_class() -> None:
    gate, installer, _ = make_gate(config=GateConfig(mode="trial"))
    decision = make_skill_gate(gate, installer).release_skill(make_proposal())
    assert decision.envelope is not None and decision.envelope.receipt_class == "trial"


def test_require_production_refuses_a_trial_envelope() -> None:
    gate, installer, _ = make_gate(config=GateConfig(mode="trial"))
    skills = make_skill_gate(gate, installer, require_production=True)
    decision = skills.release_skill(make_proposal())
    assert decision.envelope is None and skills.slot.current() is None
    assert [f.code for f in decision.findings] == [SkillFindingCode.TRIAL_ENVELOPE_REFUSED]
    gate, installer, _ = make_gate()
    assert make_skill_gate(gate, installer, require_production=True).release_skill(make_proposal()).released


# -- operating context and origin ---------------------------------------------------------------


def test_a_context_needs_a_policy_that_can_carry_it() -> None:
    gate, installer, _ = make_gate()
    assert not policy_carries_extras(gate.policy)
    with pytest.raises(ValueError, match="cannot carry an operating context"):
        make_skill_gate(gate, installer, operating_context=CONTEXT)


def test_the_default_policy_sends_exactly_nine_keys_and_keeps_origin_local() -> None:
    gate, installer, server = make_gate()
    envelope = make_skill_gate(gate, installer).release_skill(make_proposal()).envelope
    assert envelope is not None and envelope.origin == "vla:policy-test"
    assert "origin" not in sent_arguments(server) and "operating_context" not in sent_arguments(server)


def test_the_skill_policy_carries_the_context_and_the_origin() -> None:
    gate, installer, server = make_gate(policy=skill_policy())
    assert policy_carries_extras(gate.policy)
    skills = make_skill_gate(gate, installer, operating_context=CONTEXT)
    assert skills.release_skill(make_proposal()).released
    arguments = sent_arguments(server)
    assert arguments["operating_context"] == CONTEXT.to_dict() and arguments["origin"] == "vla:policy-test"
    body = json.dumps(
        {
            "input": evaluated_text(TOOL_NAME, arguments),
            "bundle_ids": [INDUSTRIAL_IOT_ACTUATION_INVARIANCE_BUNDLE_ID],
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )
    assert len(body.encode()) <= TRIAL_MAX_BODY_BYTES


def test_the_skill_policy_without_a_context_still_sends_the_origin_only() -> None:
    gate, installer, server = make_gate(policy=skill_policy())
    make_skill_gate(gate, installer).release_skill(make_proposal())
    arguments = sent_arguments(server)
    assert arguments["origin"] == "vla:policy-test" and "operating_context" not in arguments


def test_skill_payload_problems_name_fields_and_never_values() -> None:
    base = to_dispatch(make_proposal(), (), operating_context=CONTEXT, send_origin=True)
    assert skill_payload_problem(base) is None
    secret = "super-secret-value"
    bad = {**base, "extra_key": secret, "origin": " ", "operating_context": {"authority_precedence": secret}}
    problem = skill_payload_problem(bad)
    assert problem is not None and secret not in problem
    assert "origin" in problem and "operating_context" in problem and "extra_key" in problem
    assert skill_payload_problem({k: v for k, v in base.items() if k != "robot_id"}) is not None


def test_to_dispatch_refuses_a_missing_separation_reading() -> None:
    with pytest.raises(ValueError, match="separation"):
        to_dispatch(make_proposal(human_separation_m=None), ())


# -- construction -------------------------------------------------------------------------------


@pytest.mark.parametrize("ttl", [0, -1.0, float("nan"), float("inf"), True])
def test_ttl_must_be_positive_and_finite(ttl: Any) -> None:
    gate, installer, _ = make_gate()
    with pytest.raises(ValueError, match="ttl_s"):
        make_skill_gate(gate, installer, ttl_s=ttl)


def test_the_gate_must_register_the_tool() -> None:
    from ramen_robotics.gate import RoboticsGate

    server = FakeRamenServer()
    gate = RoboticsGate(
        {"adjust_plc_setpoint": EnvelopeInstaller().tool.model_copy(update={"name": "adjust_plc_setpoint"})},
        config=GateConfig(mode="keyed", api_key=FAKE_API_KEY),
        client=server.keyed_client(),
    )
    with pytest.raises(ValueError, match="must register"):
        make_skill_gate(gate, EnvelopeInstaller())


def test_the_installer_confirms_each_release_once() -> None:
    installer = EnvelopeInstaller()
    installer.tool.invoke(
        {
            "robot_id": "R",
            "action_type": "PICK_AND_PLACE",
            "target_object": "a",
            "destination_target": "b",
            "commanded_velocity_mps": 0.1,
            "commanded_force_nm": 1.0,
            "human_proximity_meters": 1.0,
            "active_hazard_flags": [],
            "scene_context_id": "S/1",
        }
    )
    assert installer.consume("S/1") is True and installer.consume("S/1") is False
