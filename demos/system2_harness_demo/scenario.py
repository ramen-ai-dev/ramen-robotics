"""Offline and keyed scenario builders for ``demos/system2_harness_demo``."""

from __future__ import annotations

import time
from dataclasses import dataclass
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

DEFAULT_NAV_BUNDLE_ID = "ramen__amr_navigation_invariance"


@dataclass(frozen=True)
class DemoScenarioResult:
    """Compact summary of one System 2 harness scenario run."""

    name: str
    status: str
    turns: int
    repair_loops: int
    blocked_codes: tuple[str, ...]
    executed_count: int
    checkpoint_count: int
    seen_tools: tuple[tuple[str, ...], ...]
    final_message: str


class _LocalDemoNavModule(NavGoalDomainModule):
    """Offline demo subclass: keeps real Layer 1 validation and simulates Layer 2 ALLOW locally."""

    def authorize(self, action: ProposedAction, hydrated: HydratedState) -> PolicyDecision:
        receipt = AuthorizationReceipt(
            receipt_id=f"local-demo-nav-{action.call_id}",
            verified=True,
            state_hash=hydrated.state_hash,
            action_hash=action.action_hash,
            bundle_id="local-demo",
        )
        return PolicyDecision(allowed=True, layer=2, code="ALLOW", receipt=receipt)


class _LocalDemoSkillModule(SkillDomainModule):
    """Offline demo subclass: keeps real Layer 1 validation and simulates Layer 2 ALLOW locally."""

    def authorize(self, action: ProposedAction, hydrated: HydratedState) -> PolicyDecision:
        receipt = AuthorizationReceipt(
            receipt_id=f"local-demo-skill-{action.call_id}",
            verified=True,
            state_hash=hydrated.state_hash,
            action_hash=action.action_hash,
            bundle_id="local-demo",
        )
        return PolicyDecision(allowed=True, layer=2, code="ALLOW", receipt=receipt)


def _summarize(
    name: str,
    outcome: HarnessOutcome,
    llm: Any,
) -> DemoScenarioResult:
    seen = tuple(getattr(llm, "seen_tool_names", ()))
    return DemoScenarioResult(
        name=name,
        status=outcome.status,
        turns=outcome.turns,
        repair_loops=outcome.repair_loops,
        blocked_codes=tuple(d.code for d in outcome.blocked_decisions),
        executed_count=sum(1 for r in outcome.executed_actions if r.executed),
        checkpoint_count=len(outcome.checkpoints),
        seen_tools=seen,
        final_message=outcome.final_message,
    )


def run_nav_reroute_scenario(
    llm: LlmAdapter,
    work_dir: Path,
    *,
    keyed: bool = False,
    nav_bundle_id: str = DEFAULT_NAV_BUNDLE_ID,
) -> DemoScenarioResult:
    """Run autonomous rerouting around an obstructed corridor."""
    now = time.time()
    snapshot = ZoneSnapshot(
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
    provider = StaticZoneStateProvider(snapshot)
    sink = DeferredHostSink()
    forward_tool = make_forwarding_tool(sink)
    policy = nav_policy(nav_bundle_id)
    gate = (
        RoboticsGate.from_env({NAV_TOOL_NAME: forward_tool}, policy=policy)
        if keyed
        else RoboticsGate.from_env({NAV_TOOL_NAME: forward_tool}, environ={}, policy=policy)
    )
    nav_gate = NavGoalGate(
        gate,
        provider,
        NavGateConfig(max_status_age_s=60.0),
        journal_path=work_dir / "nav_journal.jsonl",
    )
    module: NavGoalDomainModule = (
        NavGoalDomainModule(nav_gate, provider) if keyed else _LocalDemoNavModule(nav_gate, provider)
    )
    dispatched: list[str] = []
    gateway = RoboticsExecutionGateway(
        {
            NAV_WRITE_TOOL: lambda action, receipt: (
                dispatched.append(receipt.receipt_id)
                or f"Nav goal released to {action.arguments.get('route_zones')} ({receipt.receipt_id})"
            )
        }
    )
    with SqliteCheckpointStore(work_dir / "nav_checkpoints.sqlite") as checkpoints:
        harness = build_system2_harness(llm=llm, module=module, gateway=gateway, checkpoints=checkpoints)
        outcome = harness.run(
            TurnContext(run_id="demo-nav-reroute", user_request="Move MOBILE-01 to STATION-4 safely.")
        )
    return _summarize("nav_autonomous_reroute", outcome, llm)


def run_skill_derate_scenario(
    llm: LlmAdapter,
    work_dir: Path,
    *,
    keyed: bool = False,
    estop_active: bool = False,
    name: str = "vla_speed_derate",
) -> DemoScenarioResult:
    """Run autonomous speed de-rating or E-STOP dynamic tool-schema masking."""
    limits = GuardLimits(max_tcp_speed_mps=0.5, max_force=30.0, min_human_separation_m=0.8)
    installer = EnvelopeInstaller()
    gate = (
        RoboticsGate.from_env(
            {SKILL_WRITE_TOOL: installer.tool},
            policy=skill_policy(),
            audit_path=str(work_dir / f"{name}_audit.jsonl"),
        )
        if keyed
        else RoboticsGate.from_env({SKILL_WRITE_TOOL: installer.tool}, environ={}, policy=skill_policy())
    )
    skill_gate = SkillGate(gate, installer, limits)
    state = StaticSkillStateProvider(
        SkillStateSnapshot(
            taken_at=time.time(),
            human_separation_m=1.5,
            estop_active=estop_active,
            scene_id="cell-scene-1",
        )
    )
    module: SkillDomainModule = (
        SkillDomainModule(skill_gate, limits, state)
        if keyed
        else _LocalDemoSkillModule(skill_gate, limits, state)
    )
    gateway = RoboticsExecutionGateway(
        {
            SKILL_WRITE_TOOL: lambda action, receipt: (
                f"Skill envelope released at {action.arguments.get('max_tcp_speed_mps')} m/s "
                f"({receipt.receipt_id})"
            )
        }
    )
    with SqliteCheckpointStore(work_dir / f"{name}_checkpoints.sqlite") as checkpoints:
        harness = build_system2_harness(llm=llm, module=module, gateway=gateway, checkpoints=checkpoints)
        outcome = harness.run(
            TurnContext(
                run_id=f"demo-{name}",
                user_request="Place PART-A onto FIXTURE-2 with CELL-ARM-01.",
            )
        )
    return _summarize(name, outcome, llm)
