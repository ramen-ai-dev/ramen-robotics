"""Offline tests for SkillDomainModule (speed de-rating, E-STOP masking, System 1 isolation)."""

from __future__ import annotations

import inspect
import time

from demos.system2_harness_demo.fakes import ScriptedPlannerAdapter, derate_script, estop_masked_script
from ramen_foundry.harness import TurnContext

from ramen_robotics.gate import GateConfig, RoboticsGate
from ramen_robotics.system2_harness import (
    SKILL_READ_TOOL,
    SKILL_WRITE_TOOL,
    DeferredHostSink,
    RoboticsExecutionGateway,
    SkillDomainModule,
    SkillStateSnapshot,
    StaticSkillStateProvider,
    build_system2_harness,
)
from ramen_robotics.vla_guard import EnvelopeInstaller, GuardLimits, SkillGate, chunk_filter, skill_policy
from tests.fakes import FAKE_API_KEY, TEST_PUBLIC_KEYS, FakeRamenServer


def _make_skill_module(
    *,
    estop_active: bool = False,
    interlock_open: bool = False,
    human_separation_m: float | None = 1.5,
) -> tuple[SkillDomainModule, DeferredHostSink]:
    limits = GuardLimits(max_tcp_speed_mps=0.5, max_force=30.0, min_human_separation_m=0.8)
    installer = EnvelopeInstaller()
    server = FakeRamenServer(decide=lambda _text: True)
    gate = RoboticsGate(
        {SKILL_WRITE_TOOL: installer.tool},
        config=GateConfig(mode="keyed", api_key=FAKE_API_KEY),
        client=server.keyed_client(),
        public_keys=TEST_PUBLIC_KEYS,
        policy=skill_policy(),
    )
    skill_gate = SkillGate(gate, installer, limits)
    state = StaticSkillStateProvider(
        SkillStateSnapshot(
            taken_at=time.time(),
            human_separation_m=human_separation_m,
            estop_active=estop_active,
            interlock_open=interlock_open,
            scene_id="cell-scene-1",
        )
    )
    sink = DeferredHostSink()
    return SkillDomainModule(skill_gate, limits, state, sink=sink), sink


def test_skill_overspeed_block_steering_triggers_derate() -> None:
    module, sink = _make_skill_module()
    llm = ScriptedPlannerAdapter(derate_script())
    executed: list[tuple[float, str]] = []
    gateway = RoboticsExecutionGateway(
        {
            SKILL_WRITE_TOOL: lambda action, receipt: (
                executed.append((float(action.arguments["max_tcp_speed_mps"]), receipt.receipt_id))
                or "envelope confirmed"
            )
        }
    )
    harness = build_system2_harness(llm=llm, module=module, gateway=gateway)
    outcome = harness.run(TurnContext(run_id="skill-derate", user_request="Place PART-A."))

    assert outcome.status == "COMPLETED"
    assert outcome.repair_loops == 1
    assert outcome.blocked_decisions[0].code == "SPEED_ABOVE_SITE_LIMIT"
    assert len(executed) == 1
    assert executed[0][0] == 0.4
    assert sink.consume(executed[0][1]) is not None


def test_skill_masks_write_tool_under_estop_interlock_or_missing_separation() -> None:
    for case_name, kwargs in (
        ("estop", {"estop_active": True}),
        ("interlock", {"interlock_open": True}),
        ("missing_sep", {"human_separation_m": None}),
    ):
        module, _sink = _make_skill_module(**kwargs)
        llm = ScriptedPlannerAdapter(estop_masked_script())
        executed: list[str] = []
        gateway = RoboticsExecutionGateway(
            {SKILL_WRITE_TOOL: lambda a, r, out=executed: out.append(r.receipt_id) or "ok"}
        )
        harness = build_system2_harness(llm=llm, module=module, gateway=gateway)
        outcome = harness.run(TurnContext(run_id=f"skill-{case_name}", user_request="Run skill."))

        assert outcome.status == "COMPLETED"
        assert llm.seen_tool_names[0] == (SKILL_READ_TOOL,)
        assert executed == []


def test_system1_chunk_filter_has_zero_harness_imports() -> None:
    src = inspect.getsource(chunk_filter)
    assert "ramen_foundry" not in src
    assert "system2_harness" not in src
    assert "BrainHarness" not in src


def test_skill_invalid_action_type_steers_and_recovers() -> None:
    from ramen_foundry.harness import LlmReply, ProposedAction

    module, _sink = _make_skill_module()
    write_spec = next(spec for spec in module.tool_specs() if spec.name == SKILL_WRITE_TOOL)
    enum_vals = write_spec.parameters["properties"]["action_type"]["enum"]
    assert "PICK_AND_PLACE" in enum_vals

    llm = ScriptedPlannerAdapter(
        [
            LlmReply(
                content="Using PLACE.",
                tool_calls=(
                    ProposedAction(
                        call_id="bad-act",
                        action_type=SKILL_WRITE_TOOL,
                        object_id="s-1",
                        arguments={
                            "robot_id": "CELL-ARM-01",
                            "action_type": "PLACE",
                            "target": "PART-A",
                            "destination": "FIXTURE-2",
                            "max_tcp_speed_mps": 0.4,
                            "max_force": 15.0,
                        },
                    ),
                ),
            ),
            LlmReply(
                content="Switching to PICK_AND_PLACE per steering.",
                tool_calls=(
                    ProposedAction(
                        call_id="good-act",
                        action_type=SKILL_WRITE_TOOL,
                        object_id="s-1",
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
            LlmReply(content="Recovered with PICK_AND_PLACE.", tool_calls=()),
        ]
    )
    executed: list[str] = []
    gateway = RoboticsExecutionGateway({SKILL_WRITE_TOOL: lambda a, r: executed.append(r.receipt_id) or "ok"})
    harness = build_system2_harness(llm=llm, module=module, gateway=gateway)
    outcome = harness.run(TurnContext(run_id="skill-act-recover", user_request="Place PART-A."))

    assert outcome.status == "COMPLETED"
    assert outcome.repair_loops == 1
    assert outcome.blocked_decisions[0].code == "INVALID_ACTION_TYPE"
    assert len(executed) == 1
