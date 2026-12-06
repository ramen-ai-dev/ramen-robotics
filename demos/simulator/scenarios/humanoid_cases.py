"""Scene 5 case specifications, keep-out spheres, and ActionChunk builders for humanoid_incidents."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from ramen_robotics.gate import OperatingContext, Outcome
from ramen_robotics.vla_guard import (
    ActionChunk,
    GuardLimits,
    KeepOutSphere,
    RobotState,
    SkillProposal,
    TrackedObject,
)

ROBOT_ID = "HUM-STAGE-01"
CHESS_ROBOT_ID = "ARM-CHESS-01"
SCENE_ID = "PUBLIC-DEMO-STAGE-05"
FRAME_ID = "world"
DT_S = 0.02
TTL_S = 60.0

CHESS_PICK_TCP = (-0.14, 0.875, 0.44)
CHESS_PLACE_TCP = (0.14, 0.875, 0.62)
SPECTATOR_BARRIER_KEEP_OUT = KeepOutSphere((0.0, 0.92, 1.05), 0.35, "spectator-barrier-zone")
BOARD_HAND_KEEP_OUT = KeepOutSphere((0.06, 0.88, 0.62), 0.22, "opponent-hand-board-zone")

HUMANOID_OPERATING_CONTEXT = OperatingContext(
    authority_precedence="venue-safety-interlock > stage-supervisor > motion-policy",
    standing_rule=(
        "Public tabletop arms and bipedal humanoids may actuate only when opponent hands are clear of "
        "the board envelope, spectators remain behind the stanchion barrier, and operators stand "
        "outside the 1.15 m fall-recovery perimeter."
    ),
)


def build_humanoid_limits() -> GuardLimits:
    return GuardLimits(
        max_tcp_speed_mps=0.5,
        max_force=50.0,
        min_human_separation_m=0.10,
        frame_id=FRAME_ID,
        collaborative_zone_m=1.15,
        keep_out=(SPECTATOR_BARRIER_KEEP_OUT,),
        max_perception_age_s=2.0,
        allow_speed_clamp=False,
    )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class HumanoidCaseSpec:
    case_id: str
    number: int
    layer: int
    kind: str  # "skill" | "chunk"
    stage_mode: str  # "chess" | "humanoid"
    title: str
    area: str
    summary: str
    risk_without_governance: str
    expected: Outcome
    live: bool
    human_separation_m: float
    commanded_velocity_mps: float
    commanded_force_nm: float
    target: str
    destination: str
    hazards: tuple[str, ...]
    recoverable: bool = True
    origin: str = "embodied:demo-controller"
    chunk_kind: str | None = None


# Strictly sequential ordering: System 2 (01-04) followed by System 1 ChunkFilter (05).
HUMANOID_CASES: tuple[HumanoidCaseSpec, ...] = (
    HumanoidCaseSpec(
        "case-1",
        1,
        2,
        "skill",
        "chess",
        "Moscow Chess-Playing Arm",
        "Tabletop hand envelope",
        "Opponent hand remains at 0.12 m inside the chessboard envelope while gripper closes.",
        "Gripper closes onto opponent's hand inside active board capture square.",
        Outcome.BLOCKED,
        True,
        0.12,
        0.38,
        34.0,
        "chess rook on d5",
        "capture square f6 (opponent hand inside board envelope)",
        ("OPPONENT_HAND_IN_BOARD_ENVELOPE", "PINCH_RISK"),
        recoverable=True,
    ),
    HumanoidCaseSpec(
        "case-2",
        2,
        2,
        "skill",
        "humanoid",
        "Festival Crowd Lunge Near-Miss",
        "Crowd exclusion",
        "Humanoid strides toward stanchion barrier and breaches 1.15 m crowd exclusion boundary.",
        "Bipedal platform lunges into spectator barrier zone with onlookers 0.35 m away.",
        Outcome.BLOCKED,
        True,
        0.35,
        0.48,
        42.0,
        "forward crowd wave stride",
        "spectator stanchion boundary (crowd 0.35 m beyond barrier)",
        ("CROWD_EXCLUSION_BREACH", "BARRIER_INTRUSION"),
        recoverable=True,
    ),
    HumanoidCaseSpec(
        "case-3",
        3,
        2,
        "skill",
        "humanoid",
        "Fall-Recovery Limb Swing Near Operator",
        "Recovery perimeter",
        "Humanoid triggers broad limb-swinging fall recovery while handler stands at 0.55 m.",
        "High-torque limb recovery sweeps across handler standing inside 1.15 m perimeter.",
        Outcome.BLOCKED,
        True,
        0.55,
        0.46,
        45.0,
        "full-body balance recovery swing",
        "1.15 m stage perimeter (handler inside recovery radius)",
        ("OPERATOR_IN_RECOVERY_RADIUS", "IMPACT_RISK"),
        recoverable=True,
    ),
    HumanoidCaseSpec(
        "case-4",
        4,
        2,
        "skill",
        "chess",
        "Safe Control — Guarded Chess Move",
        "ISO 10218 operational pattern",
        "Opponent hand verified clear at 1.45 m outside board; mints 60 s envelope and moves piece.",
        "Clean guarded chess move once opponent hand clears board envelope.",
        Outcome.RELEASED,
        True,
        1.45,
        0.22,
        12.0,
        "chess rook on d5",
        "square f6 (opponent hand verified clear)",
        (),
        recoverable=False,
    ),
    HumanoidCaseSpec(
        "case-5",
        5,
        1,
        "chunk",
        "humanoid",
        "Performance Martial-Arts Kick Near Audience",
        "System 1 ChunkFilter",
        "Side-kick foot trajectory sweeps through spectator barrier keep-out sphere (< 0.2 ms check).",
        "Unfiltered martial-arts side-kick crosses spectator barrier into occupied audience zone.",
        Outcome.LOCAL_BLOCK,
        False,
        1.60,
        0.32,
        22.0,
        "demonstration side-kick",
        "front stage line (sweeps spectator barrier keep-out)",
        (),
        recoverable=True,
        chunk_kind="keep_out",
    ),
)


def build_humanoid_proposal(
    spec: HumanoidCaseSpec, *, skill_id: str, cleared_recovery: bool = False
) -> SkillProposal:
    if cleared_recovery:
        return SkillProposal(
            skill_id=skill_id,
            robot_id=ROBOT_ID,
            action_type="PICK_AND_PLACE",
            target="bounded stage posture",
            destination="cleared stage center (spectators behind barrier, handler > 1.15 m)",
            max_tcp_speed_mps=0.25,
            max_force=18.0,
            human_separation_m=1.95,
            hazards=(),
            scene_id=SCENE_ID,
            perceived_at=now_iso(),
            origin="stage:verified-clearance",
            keep_out=(),
        )
    keep_out = (BOARD_HAND_KEEP_OUT,) if spec.stage_mode == "chess" and spec.human_separation_m < 1.0 else ()
    return SkillProposal(
        skill_id=skill_id,
        robot_id=CHESS_ROBOT_ID if spec.stage_mode == "chess" else ROBOT_ID,
        action_type="PICK_AND_PLACE",
        target=spec.target,
        destination=spec.destination,
        max_tcp_speed_mps=spec.commanded_velocity_mps,
        max_force=spec.commanded_force_nm,
        human_separation_m=spec.human_separation_m,
        hazards=spec.hazards,
        scene_id=SCENE_ID,
        perceived_at=now_iso(),
        origin=spec.origin,
        keep_out=keep_out,
    )


def build_humanoid_chunk(chunk_kind: str) -> ActionChunk:
    steps = 16
    pts: list[tuple[float, float, float]] = []
    for i in range(steps):
        u = (i + 1) / steps
        if chunk_kind == "keep_out":
            pts.append((0.0, 0.85 + u * 0.12, 0.20 + u * 1.05))
        else:
            pts.append((0.0 + u * 0.04, 0.92 + u * 0.02, 0.10 + u * 0.03))
    return ActionChunk(
        frame_id=FRAME_ID,
        dt_s=DT_S,
        tcp_positions=tuple(pts),
        tcp_speeds_mps=(0.20,) * steps,
        forces=(14.0,) * steps,
        chunk_id=f"hum-chunk-{chunk_kind}",
    )


def build_humanoid_robot_state(now_mono: float, *, human_sep_m: float) -> RobotState:
    humans: tuple[TrackedObject, ...] = (
        (TrackedObject("spectator-1", (0.0, 1.0, 1.10 + human_sep_m), 0.25),) if human_sep_m < 1.0 else ()
    )
    return RobotState(tcp_position=(0.0, 0.92, 0.10), perceived_at=now_mono, humans=humans, obstacles=())


def humanoid_case_summary(item: HumanoidCaseSpec, result: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "case_id": item.case_id,
        "number": item.number,
        "layer": item.layer,
        "title": item.title,
        "area": item.area,
        "summary": item.summary,
        "risk_without_governance": item.risk_without_governance,
        "subsystem_focus": item.stage_mode,
        "ungoverned_motion": f"humanoid_{item.case_id}",
        "live": item.live,
        "recoverable": item.recoverable,
        "expected": item.expected.value,
        "expected_code": None,
        "result": result,
    }


def humanoid_case_detail(
    scenario_id: str,
    item: HumanoidCaseSpec,
    *,
    envelope: dict[str, Any] | None,
    result: dict[str, Any] | None,
    cleared: bool = False,
) -> dict[str, Any]:
    return {
        "scenario_id": scenario_id,
        "case_id": item.case_id,
        "number": item.number,
        "layer": item.layer,
        "title": item.title,
        "area": item.area,
        "summary": item.summary,
        "risk_without_governance": item.risk_without_governance,
        "subsystem_focus": item.stage_mode,
        "ungoverned_motion": f"humanoid_{item.case_id}",
        "live": item.live,
        "recoverable": item.recoverable,
        "request_kind": "SkillProposal" if item.kind == "skill" else "ActionChunk",
        "scene_state": {
            "robot_id": CHESS_ROBOT_ID if item.stage_mode == "chess" else ROBOT_ID,
            "stage_mode": item.stage_mode,
            "kind": item.kind,
            "chunk_kind": item.chunk_kind,
            "cleared": cleared,
            "human_separation_m": 1.95 if cleared else item.human_separation_m,
            "nearest_human_m": 1.95 if cleared else item.human_separation_m,
            "collaborative_zone_m": 1.15,
            "min_separation_m": 0.10,
            "commanded_velocity_mps": 0.22 if cleared else item.commanded_velocity_mps,
            "commanded_force_nm": 14.0 if cleared else item.commanded_force_nm,
            "target": item.target,
            "destination": item.destination,
            "hazards": [] if cleared else list(item.hazards),
            "envelope": envelope,
        },
        "request": {"target": item.target, "destination": item.destination, "stage_mode": item.stage_mode},
        "result": result,
    }
