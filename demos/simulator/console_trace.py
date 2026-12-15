"""System 2 BrainHarness trace execution helpers for the local Operator Console."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from ramen_foundry.harness import (
    AuthorizationReceipt,
    HarnessOutcome,
    HydratedState,
    LlmAdapter,
    PolicyDecision,
    ProposedAction,
    SqliteCheckpointStore,
    TurnContext,
)

from ramen_robotics.gate import RoboticsGate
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
    NAV_WRITE_TOOL,
    SKILL_WRITE_TOOL,
    DeferredHostSink,
    NavGoalDomainModule,
    RoboticsExecutionGateway,
    SkillDomainModule,
    SkillStateSnapshot,
    StaticSkillStateProvider,
    build_system2_harness,
)
from ramen_robotics.vla_guard import EnvelopeInstaller, GuardLimits, SkillGate, skill_policy

TRACE_SCENARIOS: tuple[dict[str, str], ...] = (
    {
        "id": "nav_reroute",
        "title": "AMR Corridor Reroute",
        "module": "NavGoalDomainModule",
        "summary": "Proposes obstructed CORRIDOR-B -> BLOCK (steering_directive) -> autonomous reroute -> RELEASED.",
    },
    {
        "id": "skill_derate",
        "title": "VLA Speed De-Rating",
        "module": "SkillDomainModule",
        "summary": "Proposes 1.2 m/s skill above 0.5 m/s cap -> BLOCK (steering) -> autonomous de-rate -> RELEASED.",
    },
    {
        "id": "estop_loto_masking",
        "title": "E-STOP / LOTO Tool Masking",
        "module": "SkillDomainModule",
        "summary": "Active E-STOP or LOTO interlock masks actuation tools out of allowed_actions, leaving read-only tools.",
    },
)


class _LocalNavModule(NavGoalDomainModule):
    def authorize(self, action: ProposedAction, hydrated: HydratedState) -> PolicyDecision:
        receipt = AuthorizationReceipt(
            receipt_id=f"local-nav-{action.call_id}",
            verified=True,
            state_hash=hydrated.state_hash,
            action_hash=action.action_hash,
            bundle_id="local-trace",
        )
        return PolicyDecision(allowed=True, layer=2, code="ALLOW", receipt=receipt)


class _LocalSkillModule(SkillDomainModule):
    def authorize(self, action: ProposedAction, hydrated: HydratedState) -> PolicyDecision:
        receipt = AuthorizationReceipt(
            receipt_id=f"local-skill-{action.call_id}",
            verified=True,
            state_hash=hydrated.state_hash,
            action_hash=action.action_hash,
            bundle_id="local-trace",
        )
        return PolicyDecision(allowed=True, layer=2, code="ALLOW", receipt=receipt)


def _format_trace(
    scenario_id: str,
    outcome: HarnessOutcome,
    seen_tools: tuple[tuple[str, ...], ...],
    *,
    estop_active: bool,
    loto_active: bool,
    planner_mode: str,
) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []
    for idx, blocked in enumerate(outcome.blocked_decisions, 1):
        steps.append(
            {
                "step": len(steps) + 1,
                "stage": "PROPOSED",
                "turn": idx,
                "action_type": scenario_id,
                "code": "PROPOSED_ACTION",
                "steering_directive": None,
                "receipt_id": None,
                "summary": f"Turn {idx}: planner proposed actuation command for policy check.",
            }
        )
        steps.append(
            {
                "step": len(steps) + 1,
                "stage": "BLOCKED",
                "turn": idx,
                "action_type": scenario_id,
                "code": blocked.code,
                "steering_directive": blocked.steering,
                "receipt_id": None,
                "summary": blocked.steering or "Blocked by Layer 1/2 policy",
            }
        )
        steps.append(
            {
                "step": len(steps) + 1,
                "stage": "RECOVERY",
                "turn": idx,
                "action_type": "planner_repair",
                "code": "IN_LOOP_REPAIR",
                "steering_directive": blocked.steering,
                "receipt_id": None,
                "summary": "Autonomous in-loop recovery: revised parameters to satisfy steering directive.",
            }
        )
    for idx, executed in enumerate(outcome.executed_actions, 1):
        steps.append(
            {
                "step": len(steps) + 1,
                "stage": "RELEASED" if executed.executed else "HOLD",
                "turn": idx + len(outcome.blocked_decisions),
                "action_type": "controller_release",
                "code": "RELEASED" if executed.executed else (executed.error or "HOLD"),
                "steering_directive": None,
                "receipt_id": executed.receipt_id,
                "summary": executed.output,
            }
        )
    allowed_actions = list(seen_tools[-1]) if seen_tools else []
    if not steps:
        steps.append(
            {
                "step": 1,
                "stage": "MASKED",
                "turn": outcome.turns,
                "action_type": "tool_mask",
                "code": "INTERLOCK_ACTIVE",
                "steering_directive": "Write actuation tools masked while E-STOP/LOTO is active.",
                "receipt_id": None,
                "summary": outcome.final_message or "Completed with read-only tools only.",
            }
        )
    return {
        "scenario_id": scenario_id,
        "status": outcome.status,
        "planner_mode": planner_mode,
        "turns": outcome.turns,
        "repair_loops": outcome.repair_loops,
        "executed_count": sum(1 for r in outcome.executed_actions if r.executed),
        "checkpoint_count": len(outcome.checkpoints),
        "estop_active": estop_active,
        "loto_active": loto_active,
        "allowed_actions": allowed_actions,
        "seen_tools_by_turn": [list(t) for t in seen_tools],
        "final_message": outcome.final_message,
        "steps": steps,
    }


def execute_system2_trace(
    scenario_id: str,
    llm: LlmAdapter,
    *,
    run_root: Path,
    checkpoint_path: Path,
    nav_bundle_id: str,
    keyed: bool,
    estop_active: bool,
    loto_active: bool,
) -> dict[str, Any]:
    """Run one real ``system2_harness`` scenario and return a serializable trace."""
    now = time.time()
    interlock = estop_active or loto_active
    planner_mode = "keyed_llm" if keyed else "local_scripted"
    with SqliteCheckpointStore(checkpoint_path) as checkpoints:
        if scenario_id == "nav_reroute":
            snap = ZoneSnapshot(
                taken_at=now,
                zones={
                    "CORRIDOR-A": ZoneStatus(
                        zone_id="CORRIDOR-A",
                        readings=(ZoneReading(feed_id="lidar", physical=PHYSICAL_CLEAR, taken_at=now),),
                    ),
                    "CORRIDOR-B": ZoneStatus(
                        zone_id="CORRIDOR-B",
                        readings=(ZoneReading(feed_id="lidar", physical=PHYSICAL_OBSTRUCTED, taken_at=now),),
                    ),
                },
            )
            provider = StaticZoneStateProvider(snap)
            sink = DeferredHostSink()
            gate = RoboticsGate.from_env(
                {NAV_TOOL_NAME: make_forwarding_tool(sink)},
                environ=None if keyed else {},
                policy=nav_policy(nav_bundle_id),
            )
            nav_gate = NavGoalGate(
                gate,
                provider,
                NavGateConfig(max_status_age_s=60.0),
                journal_path=run_root / "console_nav_journal.jsonl",
            )
            module: Any = (
                NavGoalDomainModule(nav_gate, provider) if keyed else _LocalNavModule(nav_gate, provider)
            )
            gateway = RoboticsExecutionGateway(
                {NAV_WRITE_TOOL: lambda a, r: f"Released {a.arguments.get('route_zones')} ({r.receipt_id})"}
            )
            harness = build_system2_harness(llm=llm, module=module, gateway=gateway, checkpoints=checkpoints)
            outcome = harness.run(
                TurnContext(
                    run_id=f"trace-nav-{int(now * 1000)}",
                    user_request="Move pallet from A1 to B2 avoiding blocked corridors.",
                )
            )
        else:
            limits = GuardLimits(max_tcp_speed_mps=0.5, max_force=30.0, min_human_separation_m=0.8)
            installer = EnvelopeInstaller()
            s_gate = RoboticsGate.from_env(
                {SKILL_WRITE_TOOL: installer.tool},
                environ=None if keyed else {},
                policy=skill_policy(),
            )
            skill_gate = SkillGate(s_gate, installer, limits)
            s_provider = StaticSkillStateProvider(
                SkillStateSnapshot(
                    taken_at=now,
                    human_separation_m=1.5,
                    estop_active=interlock,
                    scene_id="loto-active" if loto_active else "cell-scene-1",
                )
            )
            s_module: Any = (
                SkillDomainModule(skill_gate, limits, s_provider)
                if keyed
                else _LocalSkillModule(skill_gate, limits, s_provider)
            )
            s_gateway = RoboticsExecutionGateway(
                {
                    SKILL_WRITE_TOOL: lambda a, r: (
                        f"Envelope armed at {a.arguments.get('max_tcp_speed_mps')} m/s ({r.receipt_id})"
                    )
                }
            )
            harness = build_system2_harness(
                llm=llm, module=s_module, gateway=s_gateway, checkpoints=checkpoints
            )
            outcome = harness.run(
                TurnContext(
                    run_id=f"trace-skill-{int(now * 1000)}",
                    user_request="Pick bracket within 0.5 m/s limit; hold if E-STOP/LOTO active.",
                )
            )
    seen = tuple(getattr(llm, "seen_tool_names", ()))
    return _format_trace(
        scenario_id,
        outcome,
        seen,
        estop_active=estop_active,
        loto_active=loto_active,
        planner_mode=planner_mode,
    )
