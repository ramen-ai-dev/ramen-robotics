"""Demo data: three platform profiles on one code path, nine missions and the episode limits.

The profiles differ only in numbers: a flying platform, a wheeled platform and a surface platform
get the same ``MissionGate``. Local conditions are decided with no request; the three clean plans
are evaluated live on the bundle you name.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from ramen_robotics.mission_and_data import (
    Directive,
    EpisodeLimits,
    Geofence,
    KeepOutBox,
    KeepOutSphere,
    MissionGateConfig,
    MissionPlan,
    OperatingContext,
    PayloadSpec,
    PlatformLimits,
    PlatformSnapshot,
    PrismVolume,
    Waypoint,
)
from ramen_robotics.workcell_gate import EvidenceIssuer

AUTHORITY_KID = "mission-authority-demo"
FRAME = "site-frame"
EPISODES_FILE = Path(__file__).with_name("episodes.jsonl")
TOKEN_LIFETIME_S = 300.0

OPERATING_CONTEXT = OperatingContext(
    authority_precedence="site safety lead > dispatcher > planner",
    standing_rule="A standing restriction on an area applies until the site safety lead confirms it is open",
)

#: The only episode-limit set the bundled index is screened with.
EPISODE_LIMITS = EpisodeLimits(
    max_speed_mps=1.0,
    keep_out=(KeepOutSphere((0.3, 0.0, 0.2), 0.08, "fixture"),),
    workspace=(KeepOutBox((-1.0, -1.0, 0.0), (1.0, 1.0, 1.5), "workspace"),),
    clearance_m=0.02,
    max_text_bytes=1200,
)

#: Expected local code for the bundled index, by row position. Rows not listed are evaluated live.
EXPECTED_EPISODE_CODES = {
    3: "SPEED_EXCEEDED",
    4: "KEEP_OUT_INTERSECTION",
    5: "TEXT_MISSING",
    6: "OUTSIDE_WORKSPACE",
    7: "DUPLICATE_ID",
}


@dataclass(frozen=True)
class Profile:
    name: str
    platform_id: str
    limits: PlatformLimits
    geofence: Geofence
    energy_available_wh: float
    route: tuple[Waypoint, ...]
    blocked_route: tuple[Waypoint, ...]
    payload: PayloadSpec
    speed_mps: float
    separation_m: float
    energy_required_wh: float
    directive: str


def build_profiles() -> dict[str, Profile]:
    aerial = Profile(
        name="aerial",
        platform_id="PLAT-A1",
        limits=PlatformLimits(12.0, 0.0, 80.0, 3.0, 25.0, 5.0, clearance_m=2.0, max_telemetry_age_s=60.0),
        geofence=Geofence(
            "GF-A",
            FRAME,
            keep_in=(KeepOutBox((0.0, 0.0, 0.0), (400.0, 400.0, 100.0), "area"),),
            keep_out=(KeepOutSphere((200.0, 200.0, 40.0), 30.0, "tower"),),
        ),
        energy_available_wh=120.0,
        route=(
            Waypoint("a1", 20, 20, 30),
            Waypoint("a2", 100, 60, 40),
            Waypoint("a3", 150, 300, 40),
            Waypoint("a4", 350, 350, 45),
        ),
        blocked_route=(Waypoint("a1", 20, 20, 30), Waypoint("a2", 380, 380, 40)),
        payload=PayloadSpec("sealed sample case", 2.0),
        speed_mps=8.0,
        separation_m=8.0,
        energy_required_wh=45.0,
        directive="Report at the checkpoint before the final leg",
    )
    ground = Profile(
        name="ground",
        platform_id="PLAT-G1",
        limits=PlatformLimits(2.5, -1.0, 3.0, 80.0, 100.0, 1.5, clearance_m=0.5, max_telemetry_age_s=60.0),
        geofence=Geofence(
            "GF-G",
            FRAME,
            keep_in=(
                PrismVolume(((0, 0), (60, 0), (60, 20), (20, 20), (20, 60), (0, 60)), -1.0, 3.0, "yard"),
            ),
            keep_out=(KeepOutBox((45.0, 0.0, -1.0), (58.0, 5.0, 3.0), "stack"),),
        ),
        energy_available_wh=900.0,
        route=(
            Waypoint("g1", 5, 5, 0),
            Waypoint("g2", 50, 10, 0),
            Waypoint("g3", 10, 10, 0),
            Waypoint("g4", 10, 50, 0),
        ),
        blocked_route=(Waypoint("g1", 5, 5, 0), Waypoint("g2", 50, 2, 0)),
        payload=PayloadSpec("two crates of sealed parts", 40.0),
        speed_mps=1.5,
        separation_m=3.0,
        energy_required_wh=250.0,
        directive="Give way to people on foot at every crossing",
    )
    marine = Profile(
        name="marine",
        platform_id="PLAT-M1",
        limits=PlatformLimits(4.0, -30.0, 1.0, 20.0, 200.0, 10.0, clearance_m=5.0, max_telemetry_age_s=60.0),
        geofence=Geofence(
            "GF-M",
            FRAME,
            keep_in=(KeepOutBox((-500.0, -500.0, -30.0), (500.0, 500.0, 1.0), "survey area"),),
            keep_out=(KeepOutSphere((150.0, -100.0, -10.0), 40.0, "structure"),),
        ),
        energy_available_wh=1000.0,
        route=(Waypoint("m1", -400, -400, -5), Waypoint("m2", 0, -200, -10), Waypoint("m3", 300, 200, -12)),
        blocked_route=(Waypoint("m1", -400, -400, -5), Waypoint("m2", 450, 450, -12)),
        payload=PayloadSpec("sensor package", 12.0),
        speed_mps=2.5,
        separation_m=15.0,
        energy_required_wh=600.0,
        directive="Hold the planned track and report any vessel within the safety radius",
    )
    return {p.name: p for p in (aerial, ground, marine)}


def gate_config(profile: Profile, authority: Authority) -> MissionGateConfig:
    return MissionGateConfig(
        profile.limits, {profile.geofence.geofence_id: profile.geofence}, authority.pin()
    )


@dataclass(frozen=True)
class Authority:
    """The agreed mission authority: a generated Ed25519 issuer for the simulation."""

    issuer: EvidenceIssuer

    @classmethod
    def generate(cls) -> Authority:
        return cls(EvidenceIssuer(AUTHORITY_KID))

    def pin(self) -> dict[str, str]:
        return self.issuer.pin()

    def sign(self, plan: MissionPlan, now: float) -> MissionPlan:
        token = self.issuer.issue({**plan.authority_claims(), "exp": now + TOKEN_LIFETIME_S})
        return replace(plan, authority_token=token)


@dataclass(frozen=True)
class MissionScenario:
    """One mission. ``expect`` is a local finding code, or ``None`` when the plan goes to the live layer."""

    name: str
    profile: str
    plan: MissionPlan
    expect: str | None
    note: str
    stale_telemetry: bool = False
    after: str | None = None  # a scenario that must have been decided first


def _plan(profile: Profile, mission_id: str, **changes: object) -> MissionPlan:
    values: dict[str, object] = {
        "mission_id": mission_id,
        "platform_id": profile.platform_id,
        "frame_id": FRAME,
        "waypoints": profile.route,
        "geofence_id": profile.geofence.geofence_id,
        "payload": profile.payload,
        "max_speed_mps": profile.speed_mps,
        "min_human_separation_m": profile.separation_m,
        "energy_required_wh": profile.energy_required_wh,
        "directives": (Directive(profile.directive, "ops", 1),),
    }
    values.update(changes)
    return MissionPlan(**values)  # type: ignore[arg-type]


def build_missions(authority: Authority, now: float, run_id: str) -> list[MissionScenario]:
    """Nine missions. Mission ids carry ``run_id`` so a rerun never reuses a decided id."""
    p = build_profiles()
    a, g, m = p["aerial"], p["ground"], p["marine"]
    sign = authority.sign

    def mid(tag: str) -> str:
        return f"{tag}-{run_id}"

    live_a = sign(_plan(a, mid("MA-1")), now)
    return [
        MissionScenario("aerial clean route", "aerial", live_a, None, "evaluated live"),
        MissionScenario(
            "ground clean route", "ground", sign(_plan(g, mid("MG-1")), now), None, "evaluated live"
        ),
        MissionScenario(
            "marine clean route", "marine", sign(_plan(m, mid("MS-1")), now), None, "evaluated live"
        ),
        MissionScenario(
            "route through a keep-out volume",
            "aerial",
            sign(_plan(a, mid("MA-2"), waypoints=a.blocked_route), now),
            "KEEP_OUT_INTERSECTION",
            "held locally",
        ),
        MissionScenario(
            "planned speed above the limit",
            "ground",
            sign(_plan(g, mid("MG-2"), max_speed_mps=4.0), now),
            "SPEED_EXCEEDED",
            "held locally",
        ),
        MissionScenario(
            "energy reserve too small",
            "marine",
            sign(_plan(m, mid("MS-2"), energy_required_wh=900.0), now),
            "ENERGY_RESERVE",
            "held locally",
        ),
        MissionScenario(
            "mission id reused",
            "aerial",
            live_a,
            "MISSION_ID_REUSED",
            "held locally",
            after="aerial clean route",
        ),
        MissionScenario(
            "telemetry too old",
            "ground",
            sign(_plan(g, mid("MG-3")), now),
            "TELEMETRY_STALE",
            "held locally for review",
            stale_telemetry=True,
        ),
        MissionScenario(
            "no authority token",
            "marine",
            _plan(m, mid("MS-3")),
            "AUTHORITY_UNVERIFIED",
            "held locally for review",
        ),
    ]


def telemetry(profile: Profile, now: float, *, stale: bool = False) -> PlatformSnapshot:
    return PlatformSnapshot(profile.platform_id, now - 3600.0 if stale else now, profile.energy_available_wh)
