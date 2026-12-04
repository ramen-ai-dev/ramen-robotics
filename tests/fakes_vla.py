"""Doubles for vla_guard: limits, a controllable clock, envelopes, states, chunks and a fake gate."""

from __future__ import annotations

import dataclasses
from typing import Any

from ramen_robotics.gate import GateConfig, RoboticsGate
from ramen_robotics.vla_guard import (
    ActionChunk,
    ChunkFilter,
    EnvelopeInstaller,
    EnvelopeSlot,
    GuardLimits,
    KeepOutBox,
    KeepOutSphere,
    RobotState,
    SkillEnvelope,
    SkillProposal,
    TrackedObject,
)
from ramen_robotics.vla_guard.chunk_filter import ISSUER
from tests.fakes import FAKE_API_KEY, FakeRamenServer

FRAME = "base"
START = (0.3, 0.0, 0.5)
ZONE = KeepOutSphere((0.6, 0.0, 0.5), 0.1, "zone-a")
SLAB = KeepOutBox((0.0, 0.4, 0.4), (0.2, 0.6, 0.6), "slab-b")
JOINTS = 7

LIMITS = GuardLimits(
    max_tcp_speed_mps=1.0,
    max_force=50.0,
    min_human_separation_m=0.5,
    frame_id=FRAME,
    keep_out=(ZONE,),
    joint_limits=tuple((-2.8, 2.8) for _ in range(JOINTS)),
    joint_margin=0.05,
)


class FakeClock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class SteppingClock:
    """Each call returns a later time; models a verdict that arrives late."""

    def __init__(self, step: float, start: float = 0.0) -> None:
        self.now, self.step = start, step

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        return value


def make_envelope(now: float = 100.0, ttl: float = 5.0, **changes: Any) -> SkillEnvelope:
    envelope = SkillEnvelope(
        envelope_id="env-1",
        skill_id="skill-1",
        receipt_id="receipt-1",
        receipt_class="production",
        payload_sha256="0" * 64,
        robot_id="ARM-TEST-01",
        action_type="PICK_AND_PLACE",
        target="part A",
        destination="fixture B",
        origin="test",
        frame_id=FRAME,
        max_tcp_speed_mps=1.0,
        max_force=50.0,
        min_human_separation_m=0.5,
        keep_out=(ZONE,),
        joint_limits=LIMITS.joint_limits,
        joint_margin=0.05,
        max_perception_age_s=0.25,
        allow_speed_clamp=False,
        allow_joint_clamp=False,
        issued_at=now,
        expires_at=now + ttl,
    )
    return dataclasses.replace(envelope, **changes)


def make_filter(
    clock: FakeClock | None = None, *, envelope: SkillEnvelope | None = None, **options: Any
) -> tuple[ChunkFilter, EnvelopeSlot, FakeClock]:
    clock = clock or FakeClock()
    slot = EnvelopeSlot()
    if envelope is not False:  # type: ignore[comparison-overlap]
        slot.install(envelope or make_envelope(clock.now), issuer=ISSUER)
    return ChunkFilter(slot, clock=clock, **options), slot, clock


def make_state(clock: FakeClock, **changes: Any) -> RobotState:
    state = RobotState(tcp_position=START, perceived_at=clock.now, humans=())
    return dataclasses.replace(state, **changes)


def straight_chunk(
    direction: tuple[float, float, float] = (0.0, 1.0, 0.0),
    speed: float = 0.5,
    steps: int = 50,
    dt: float = 0.02,
    *,
    start: tuple[float, float, float] = START,
    joints: bool = True,
    **changes: Any,
) -> ActionChunk:
    step = tuple(c * speed * dt for c in direction)
    positions = tuple(tuple(start[a] + step[a] * (i + 1) for a in range(3)) for i in range(steps))
    rows = tuple(tuple(0.1 * (j + 1) for j in range(JOINTS)) for _ in range(steps)) if joints else None
    chunk = ActionChunk(frame_id=FRAME, dt_s=dt, tcp_positions=positions, joint_positions=rows)  # type: ignore[arg-type]
    return dataclasses.replace(chunk, **changes)


def human(position: tuple[float, float, float], radius: float = 0.0) -> TrackedObject:
    return TrackedObject("person-1", position, radius)


def make_proposal(**changes: Any) -> SkillProposal:
    proposal = SkillProposal(
        skill_id="skill-1",
        robot_id="ARM-TEST-01",
        action_type="PICK_AND_PLACE",
        target="part A",
        destination="fixture B",
        max_tcp_speed_mps=0.5,
        max_force=20.0,
        human_separation_m=2.0,
        hazards=(),
        scene_id="SCENE-TEST",
        perceived_at="2026-11-24T12:00:00+00:00",
        origin="vla:policy-test",
    )
    return dataclasses.replace(proposal, **changes)


def decide_by_marker(text: str) -> bool:
    return "FORBIDDEN-TARGET" not in text


def make_gate(
    server: FakeRamenServer | None = None,
    *,
    config: GateConfig | None = None,
    policy: Any = None,
    installer: EnvelopeInstaller | None = None,
    block_store: Any = None,
    tool: Any = None,
    **gate_options: Any,
) -> tuple[RoboticsGate, EnvelopeInstaller, FakeRamenServer]:
    from ramen_robotics.vla_guard import TOOL_NAME

    server = server or FakeRamenServer(decide=decide_by_marker)
    installer = installer or EnvelopeInstaller()
    config = config or GateConfig(mode="keyed", api_key=FAKE_API_KEY)
    client = {"trial": server.trial_client, "keyed": server.keyed_client}.get(config.mode, lambda: None)()
    gate = RoboticsGate(
        {TOOL_NAME: tool or installer.tool},
        config=config,
        client=client,
        policy=policy,
        block_store=block_store,
        sleep=lambda _: None,
        **gate_options,
    )
    return gate, installer, server
