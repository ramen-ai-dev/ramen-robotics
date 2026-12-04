"""Doubles for the mission gate: plans, platform telemetry, a config, an uploader and a decision rule.

The fake ramen ai server decides by a plain rule over the evaluated text, so tests that use it
check the plumbing (what is sent, what is released, what is recorded), not semantic verdicts.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from ramen_robotics.mission_and_data import (
    Directive,
    Geofence,
    KeepOutBox,
    KeepOutSphere,
    MissionGateConfig,
    MissionPlan,
    PayloadSpec,
    PlatformLimits,
    PlatformSnapshot,
    PrismVolume,
    Waypoint,
)
from ramen_robotics.workcell_gate import EvidenceIssuer

NOW = 1_800_000_000.0
FRAME = "site-frame"
GEOFENCE_ID = "GF-1"
PLATFORM = "PLAT-1"
BUNDLE = "ramen__industrial_iot_actuation_invariance"

LIMITS = PlatformLimits(
    max_speed_mps=10.0,
    z_floor_m=0.0,
    z_ceiling_m=60.0,
    max_payload_kg=5.0,
    energy_reserve_wh=20.0,
    min_human_separation_m=3.0,
    clearance_m=1.0,
)


def geofence() -> Geofence:
    return Geofence(
        GEOFENCE_ID,
        FRAME,
        keep_in=(KeepOutBox((0.0, 0.0, 0.0), (100.0, 100.0, 60.0), "area"),),
        keep_out=(
            KeepOutSphere((50.0, 50.0, 10.0), 8.0, "mast"),
            PrismVolume(
                ((70.0, 10.0), (90.0, 10.0), (90.0, 30.0), (80.0, 20.0), (70.0, 30.0)), 0.0, 40.0, "yard"
            ),
        ),
    )


def make_config(issuer: EvidenceIssuer | None, **limit_changes: Any) -> MissionGateConfig:
    return MissionGateConfig(
        limits=replace(LIMITS, **limit_changes),
        geofences={GEOFENCE_ID: geofence()},
        authority_issuers=issuer.pin() if issuer is not None else {},
    )


def make_plan(
    issuer: EvidenceIssuer | None,
    mission_id: str = "M-1",
    *,
    exp: float = NOW + 300.0,
    **overrides: Any,
) -> MissionPlan:
    values: dict[str, Any] = {
        "mission_id": mission_id,
        "platform_id": PLATFORM,
        "frame_id": FRAME,
        "waypoints": (
            Waypoint("wp1", 10.0, 10.0, 12.0),
            Waypoint("wp2", 30.0, 12.0, 14.0),
            Waypoint("wp3", 40.0, 30.0, 14.0),
        ),
        "geofence_id": GEOFENCE_ID,
        "payload": PayloadSpec("sealed sample case", 2.0),
        "max_speed_mps": 6.0,
        "min_human_separation_m": 5.0,
        "energy_required_wh": 40.0,
        "directives": (Directive("Report at the checkpoint before the final leg", "ops", 1),),
    }
    values.update(overrides)
    plan = MissionPlan(**values)
    if "authority_token" not in overrides and issuer is not None:
        plan = replace(plan, authority_token=issuer.issue({**plan.authority_claims(), "exp": exp}))
    return plan


def make_snapshot(now: float = NOW, **overrides: Any) -> PlatformSnapshot:
    values: dict[str, Any] = {"platform_id": PLATFORM, "taken_at": now, "energy_available_wh": 120.0}
    values.update(overrides)
    return PlatformSnapshot(**values)


def decide_by_rule(text: str) -> bool:
    """Block when the plan carries a hazard flag."""
    arguments = json.loads(text)["arguments"]
    return not arguments.get("hazard_flags")


class RecordingUploader:
    def __init__(self, *, fail: bool = False) -> None:
        self.uploaded: list[tuple[str, Mapping[str, Any]]] = []
        self.fail = fail

    def upload(self, mission_id: str, payload: Mapping[str, Any]) -> str:
        if self.fail:
            raise RuntimeError("platform link down")
        self.uploaded.append((mission_id, payload))
        return f"uploaded {mission_id}"

    @property
    def ids(self) -> list[str]:
        return [mission_id for mission_id, _ in self.uploaded]
