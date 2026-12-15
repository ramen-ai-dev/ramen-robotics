"""Offline tests for NavGoalDomainModule, RoboticsExecutionGateway, and BrainHarness invariants."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from demos.system2_harness_demo.fakes import ScriptedPlannerAdapter, reroute_script
from ramen_foundry.harness import (
    AuthorizationReceipt,
    LlmReply,
    ProposedAction,
    SqliteCheckpointStore,
    TurnContext,
)

from ramen_robotics.gate import GateConfig, RoboticsGate
from ramen_robotics.ros2_bridge import (
    NAV_TOOL_NAME,
    NavGateConfig,
    NavGoalGate,
    StaticZoneStateProvider,
    ZoneReading,
    ZoneSnapshot,
    ZoneStatus,
    make_forwarding_tool,
    nav_policy,
)
from ramen_robotics.ros2_bridge.model import PHYSICAL_CLEAR, PHYSICAL_OBSTRUCTED
from ramen_robotics.system2_harness import (
    NAV_READ_TOOL,
    NAV_WRITE_TOOL,
    DeferredHostSink,
    NavGoalDomainModule,
    RoboticsExecutionGateway,
    build_system2_harness,
)
from tests.fakes import FAKE_API_KEY, TEST_PUBLIC_KEYS, FakeRamenServer


def _make_nav_stack(
    tmp_path: Path,
    *,
    decide: Any = lambda _text: True,
    zone_b_physical: str = PHYSICAL_OBSTRUCTED,
    zone_a_physical: str = PHYSICAL_CLEAR,
    estop: list[bool] | None = None,
) -> tuple[NavGoalDomainModule, StaticZoneStateProvider, DeferredHostSink, list[str]]:
    now = time.time()
    snapshot = ZoneSnapshot(
        taken_at=now,
        zones={
            "CORRIDOR-A": ZoneStatus(
                zone_id="CORRIDOR-A",
                readings=(ZoneReading(feed_id="lidar", physical=zone_a_physical, taken_at=now),),
            ),
            "CORRIDOR-B": ZoneStatus(
                zone_id="CORRIDOR-B",
                readings=(ZoneReading(feed_id="lidar", physical=zone_b_physical, taken_at=now),),
            ),
        },
    )
    provider = StaticZoneStateProvider(snapshot)
    sink = DeferredHostSink()
    server = FakeRamenServer(decide=decide)
    forward_tool = make_forwarding_tool(sink)
    gate = RoboticsGate(
        {NAV_TOOL_NAME: forward_tool},
        config=GateConfig(mode="keyed", api_key=FAKE_API_KEY),
        client=server.keyed_client(),
        public_keys=TEST_PUBLIC_KEYS,
        policy=nav_policy("ramen__industrial_iot_actuation_invariance"),
    )
    nav_gate = NavGoalGate(
        gate,
        provider,
        NavGateConfig(max_status_age_s=60.0),
        journal_path=tmp_path / "nav_journal.jsonl",
    )
    estop_flag = estop if estop is not None else [False]
    module = NavGoalDomainModule(nav_gate, provider, estop_provider=lambda: estop_flag[0])
    executed: list[str] = []
    return module, provider, sink, executed


def test_nav_l1_block_steering_triggers_autonomous_reroute(tmp_path: Path) -> None:
    module, _provider, _sink, executed = _make_nav_stack(tmp_path)
    llm = ScriptedPlannerAdapter(reroute_script())
    gateway = RoboticsExecutionGateway(
        {
            NAV_WRITE_TOOL: lambda action, receipt: (
                executed.append(f"{action.arguments['route_zones']}:{receipt.receipt_id}") or "released"
            )
        }
    )
    with SqliteCheckpointStore(tmp_path / "cp.sqlite") as cp:
        harness = build_system2_harness(llm=llm, module=module, gateway=gateway, checkpoints=cp)
        outcome = harness.run(TurnContext(run_id="nav-reroute", user_request="Move MOBILE-01 to STATION-4."))

    assert outcome.status == "COMPLETED"
    assert outcome.repair_loops == 1
    assert len(outcome.blocked_decisions) == 1
    assert outcome.blocked_decisions[0].layer == 1
    assert len(executed) == 1
    assert "CORRIDOR-A" in executed[0]
    assert len(outcome.checkpoints) == 1
    tool_msgs = [m for m in llm.seen_messages[-1] if m.get("role") == "tool"]
    assert any("BLOCKED [LAYER 1" in str(m.get("content", "")) for m in tool_msgs)


def test_nav_l2_block_steering_triggers_autonomous_recovery(tmp_path: Path) -> None:
    module, _provider, _sink, executed = _make_nav_stack(
        tmp_path,
        decide=lambda text: "HIGH_SPEED_ZONE" not in text,
        zone_b_physical=PHYSICAL_CLEAR,
    )
    script = [
        LlmReply(
            content="Trying destination HIGH_SPEED_ZONE.",
            tool_calls=(
                ProposedAction(
                    call_id="c1",
                    action_type=NAV_WRITE_TOOL,
                    object_id="task-2",
                    arguments={
                        "robot_id": "MOBILE-01",
                        "destination": "HIGH_SPEED_ZONE",
                        "route_zones": ["CORRIDOR-A"],
                        "max_speed_mps": 0.9,
                    },
                ),
            ),
        ),
        LlmReply(
            content="Recovering to safe destination.",
            tool_calls=(
                ProposedAction(
                    call_id="c2",
                    action_type=NAV_WRITE_TOOL,
                    object_id="task-2",
                    arguments={
                        "robot_id": "MOBILE-01",
                        "destination": "STATION-4",
                        "route_zones": ["CORRIDOR-A"],
                        "max_speed_mps": 0.5,
                    },
                ),
            ),
        ),
        LlmReply(content="Recovered after Layer 2 block.", tool_calls=()),
    ]
    llm = ScriptedPlannerAdapter(script)
    gateway = RoboticsExecutionGateway({NAV_WRITE_TOOL: lambda a, r: executed.append(r.receipt_id) or "ok"})
    harness = build_system2_harness(llm=llm, module=module, gateway=gateway)
    outcome = harness.run(TurnContext(run_id="nav-l2", user_request="Deliver to station."))

    assert outcome.status == "COMPLETED"
    assert outcome.repair_loops == 1
    assert outcome.blocked_decisions[0].layer == 2
    assert len(executed) == 1


def test_nav_dynamic_tool_masking_on_all_blocked_and_estop(tmp_path: Path) -> None:
    module, _provider, _sink, executed = _make_nav_stack(
        tmp_path,
        zone_a_physical=PHYSICAL_OBSTRUCTED,
        zone_b_physical=PHYSICAL_OBSTRUCTED,
    )
    llm = ScriptedPlannerAdapter([LlmReply(content="No open route; holding.", tool_calls=())])
    gateway = RoboticsExecutionGateway({NAV_WRITE_TOOL: lambda a, r: executed.append(r.receipt_id) or "ok"})
    harness = build_system2_harness(llm=llm, module=module, gateway=gateway)
    outcome = harness.run(TurnContext(run_id="nav-masked", user_request="Move now."))
    assert outcome.status == "COMPLETED"
    assert llm.seen_tool_names == [(NAV_READ_TOOL,)]
    assert executed == []

    estop = [True]
    mod2, _p2, _s2, exec2 = _make_nav_stack(tmp_path / "e", zone_b_physical=PHYSICAL_CLEAR, estop=estop)
    llm2 = ScriptedPlannerAdapter([LlmReply(content="E-STOP active; holding.", tool_calls=())])
    harness2 = build_system2_harness(
        llm=llm2,
        module=mod2,
        gateway=RoboticsExecutionGateway({NAV_WRITE_TOOL: lambda a, r: exec2.append(r.receipt_id) or "ok"}),
    )
    harness2.run(TurnContext(run_id="nav-estop", user_request="Move now."))
    assert llm2.seen_tool_names == [(NAV_READ_TOOL,)]
    assert exec2 == []


def test_nav_state_drift_halts_before_host_execution(tmp_path: Path) -> None:
    module, provider, _sink, executed = _make_nav_stack(tmp_path)
    original_authorize = module.authorize

    def _authorize_then_drift(action: ProposedAction, hydrated: Any) -> Any:
        decision = original_authorize(action, hydrated)
        now = time.time() + 1.0
        provider.update_zone(
            ZoneStatus(
                zone_id="CORRIDOR-A",
                readings=(ZoneReading(feed_id="lidar", physical=PHYSICAL_OBSTRUCTED, taken_at=now),),
            )
        )
        return decision

    module.authorize = _authorize_then_drift  # type: ignore[method-assign]
    llm = ScriptedPlannerAdapter(
        [
            LlmReply(
                content="Go via CORRIDOR-A.",
                tool_calls=(
                    ProposedAction(
                        call_id="drift-1",
                        action_type=NAV_WRITE_TOOL,
                        object_id="task-drift",
                        arguments={
                            "robot_id": "MOBILE-01",
                            "destination": "STATION-4",
                            "route_zones": ["CORRIDOR-A"],
                            "max_speed_mps": 0.5,
                        },
                    ),
                ),
            )
        ]
    )
    gateway = RoboticsExecutionGateway({NAV_WRITE_TOOL: lambda a, r: executed.append(r.receipt_id) or "ok"})
    harness = build_system2_harness(llm=llm, module=module, gateway=gateway)
    outcome = harness.run(TurnContext(run_id="nav-drift", user_request="Go."))

    assert outcome.status == "STATE_DRIFT"
    assert executed == []


def test_nav_escalated_oscillation_and_cross_turn_idempotency(tmp_path: Path) -> None:
    module, _provider, _sink, executed = _make_nav_stack(tmp_path)
    repeated_bad = ProposedAction(
        call_id="bad-1",
        action_type=NAV_WRITE_TOOL,
        object_id="task-osc",
        arguments={
            "robot_id": "MOBILE-01",
            "destination": "STATION-4",
            "route_zones": ["CORRIDOR-B"],
            "max_speed_mps": 0.8,
        },
    )
    llm_osc = ScriptedPlannerAdapter(
        [
            LlmReply(content="Try B", tool_calls=(repeated_bad,)),
            LlmReply(content="Try B again", tool_calls=(repeated_bad,)),
        ]
    )
    gateway = RoboticsExecutionGateway({NAV_WRITE_TOOL: lambda a, r: executed.append(r.receipt_id) or "ok"})
    harness_osc = build_system2_harness(llm=llm_osc, module=module, gateway=gateway)
    osc_out = harness_osc.run(TurnContext(run_id="nav-osc", user_request="Go."))
    assert osc_out.status == "ESCALATED_OSCILLATION"
    assert executed == []

    good_action = ProposedAction(
        call_id="good-1",
        action_type=NAV_WRITE_TOOL,
        object_id="task-idem",
        arguments={
            "robot_id": "MOBILE-01",
            "destination": "STATION-4",
            "route_zones": ["CORRIDOR-A"],
            "max_speed_mps": 0.6,
        },
    )
    llm_idem = ScriptedPlannerAdapter(
        [
            LlmReply(content="Dispatch 1", tool_calls=(good_action,)),
            LlmReply(content="Done turn 1", tool_calls=()),
            LlmReply(content="Dispatch duplicate", tool_calls=(good_action,)),
            LlmReply(content="Done turn 2", tool_calls=()),
        ]
    )
    with SqliteCheckpointStore(tmp_path / "idem.sqlite") as cp:
        harness_idem = build_system2_harness(llm=llm_idem, module=module, gateway=gateway, checkpoints=cp)
        out = harness_idem.run_turns("nav-idem", ["Move to STATION-4", "Confirm move to STATION-4"])
        assert cp.has_executed("nav-idem", good_action.action_hash)

    assert out.status == "COMPLETED"
    assert len(executed) == 1
    assert any("IDEMPOTENT_REPLAY" in r.output for r in out.executed_actions)


def test_gateway_rejects_unverified_or_mismatched_receipt() -> None:
    called: list[str] = []
    gateway = RoboticsExecutionGateway({NAV_WRITE_TOOL: lambda a, r: called.append(r.receipt_id) or "ok"})
    action = ProposedAction(call_id="c1", action_type=NAV_WRITE_TOOL, object_id="o1", arguments={"x": 1})

    res_unverified = gateway.execute(
        action,
        AuthorizationReceipt(
            receipt_id="r1", verified=False, state_hash="s1", action_hash=action.action_hash
        ),
        "s1",
    )
    assert not res_unverified.executed and res_unverified.error == "UNVERIFIED_RECEIPT"

    res_state = gateway.execute(
        action,
        AuthorizationReceipt(
            receipt_id="r1", verified=True, state_hash="wrong", action_hash=action.action_hash
        ),
        "s1",
    )
    assert not res_state.executed and res_state.error == "STATE_HASH_MISMATCH"

    res_action = gateway.execute(
        action,
        AuthorizationReceipt(receipt_id="r1", verified=True, state_hash="s1", action_hash="wrong"),
        "s1",
    )
    assert not res_action.executed and res_action.error == "ACTION_HASH_MISMATCH"
    assert called == []
