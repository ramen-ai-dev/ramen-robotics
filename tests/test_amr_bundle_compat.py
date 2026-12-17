"""Offline compatibility tests pinning AMR bundle defaults and industrial_iot overrides."""

from __future__ import annotations

import json
from pathlib import Path

from demos.mission_and_curation import mission_and_curation_demo as mission_demo
from demos.ros2_amr_aisle_gate import aisle_gate_demo as aisle_demo
from demos.simulator import server as sim_server
from demos.simulator import session as sim_session
from demos.system2_harness_demo import cli as s2_cli
from demos.system2_harness_demo import scenario as s2_scenario
from demos.system2_harness_demo.fakes import ScriptedPlannerAdapter, reroute_script
from demos.warehouse_amr_accelerator_poc import accelerator_poc_demo as accel_demo

from ramen_robotics.gate import GatePolicy
from ramen_robotics.mission_and_data import (
    DEFAULT_BUNDLE_ID as MISSION_LIB_DEFAULT_BUNDLE,
)
from ramen_robotics.mission_and_data import (
    mission_policy,
)
from ramen_robotics.ros2_bridge import nav_policy
from ramen_robotics.vla_guard import skill_policy
from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.fakes_memory import FakeMemoryServer
from tests.fakes_nav2 import decide_by_rule as nav_decide

AMR_BUNDLE = "ramen__amr_navigation_invariance"
INDUSTRIAL_BUNDLE = "ramen__industrial_iot_actuation_invariance"
ENV = {"RAMEN_API_KEY": FAKE_API_KEY}


def test_core_industrial_policies_and_explicit_overrides() -> None:
    assert GatePolicy.industrial().bundle_ids == (INDUSTRIAL_BUNDLE,)
    assert skill_policy().bundle_ids == (INDUSTRIAL_BUNDLE,)
    assert MISSION_LIB_DEFAULT_BUNDLE == INDUSTRIAL_BUNDLE

    assert nav_policy(AMR_BUNDLE).bundle_ids == (AMR_BUNDLE,)
    assert mission_policy(AMR_BUNDLE).bundle_ids == (AMR_BUNDLE,)
    assert nav_policy(INDUSTRIAL_BUNDLE).bundle_ids == (INDUSTRIAL_BUNDLE,)
    assert mission_policy(INDUSTRIAL_BUNDLE).bundle_ids == (INDUSTRIAL_BUNDLE,)


def test_aisle_gate_demo_default_amr_and_industrial_override(tmp_path: Path) -> None:
    default_server = FakeRamenServer(decide=nav_decide)
    lines: list[str] = []
    code = aisle_demo.main(
        ["--run-dir", str(tmp_path / "default"), "--min-interval", "0", "--conditions", "1,2"],
        environ=ENV,
        client=default_server.keyed_client(),
        out=lines.append,
    )
    assert code == 0, "\n".join(lines)
    assert {json.loads(r.content)["bundle_ids"][0] for r in default_server.requests} == {AMR_BUNDLE}

    override_server = FakeRamenServer(decide=nav_decide)
    override_lines: list[str] = []
    override_code = aisle_demo.main(
        [
            "--run-dir",
            str(tmp_path / "override"),
            "--min-interval",
            "0",
            "--conditions",
            "1,2",
            "--bundle-id",
            INDUSTRIAL_BUNDLE,
        ],
        environ=ENV,
        client=override_server.keyed_client(),
        out=override_lines.append,
    )
    assert override_code == 0, "\n".join(override_lines)
    assert {json.loads(r.content)["bundle_ids"][0] for r in override_server.requests} == {INDUSTRIAL_BUNDLE}


def test_mission_demo_default_amr_and_industrial_override(tmp_path: Path) -> None:
    default_server = FakeRamenServer(decide=lambda text: "guard is switched off" not in text)
    lines: list[str] = []
    code = mission_demo.main(
        ["--run-dir", str(tmp_path / "default"), "--min-interval", "0", "--skip", "episodes"],
        environ=ENV,
        client=default_server.keyed_client(),
        out=lines.append,
    )
    assert code == 0, "\n".join(lines)
    assert {json.loads(r.content)["bundle_ids"][0] for r in default_server.requests} == {AMR_BUNDLE}

    override_server = FakeRamenServer(decide=lambda text: "guard is switched off" not in text)
    override_lines: list[str] = []
    override_code = mission_demo.main(
        [
            "--run-dir",
            str(tmp_path / "override"),
            "--min-interval",
            "0",
            "--skip",
            "episodes",
            "--bundle-id",
            INDUSTRIAL_BUNDLE,
        ],
        environ=ENV,
        client=override_server.keyed_client(),
        out=override_lines.append,
    )
    assert override_code == 0, "\n".join(override_lines)
    assert {json.loads(r.content)["bundle_ids"][0] for r in override_server.requests} == {INDUSTRIAL_BUNDLE}


def test_warehouse_accelerator_poc_default_amr_and_industrial_override(tmp_path: Path) -> None:
    assert accel_demo.parse_arguments([]).bundle_id == AMR_BUNDLE
    dry_lines: list[str] = []
    assert accel_demo.main([], out=dry_lines.append) == 0
    assert AMR_BUNDLE in "\n".join(dry_lines)

    override_dry: list[str] = []
    assert accel_demo.main(["--bundle-id", INDUSTRIAL_BUNDLE], out=override_dry.append) == 0
    assert INDUSTRIAL_BUNDLE in "\n".join(override_dry)

    def zone_released(text: str) -> bool:
        zone = json.loads(text)["arguments"]["zones"][0]
        return zone["instruction"] is None or bool(zone["instruction"]["released"])

    fast = ["--keyed", "--min-interval", "0", "--min-score", "0.2", "--settle", "0", "--probe-interval", "0"]
    for label, extra, expected in (
        ("default", [], AMR_BUNDLE),
        ("override", ["--bundle-id", INDUSTRIAL_BUNDLE], INDUSTRIAL_BUNDLE),
    ):
        server = FakeMemoryServer(decide=zone_released, semantic_min=0.2)
        run_lines: list[str] = []
        code = accel_demo.main(
            [*fast, "--run-dir", str(tmp_path / label), *extra],
            environ=ENV,
            client=server.keyed_client(),
            out=run_lines.append,
        )
        assert code == 0, "\n".join(run_lines)
        evals = [r for r in server.requests if r.url.path == "/api/v1/paas/evaluate"]
        assert evals and {json.loads(r.content)["bundle_ids"][0] for r in evals} == {expected}


def test_simulator_splits_amr_and_industrial_scenes_and_honors_overrides(tmp_path: Path) -> None:
    sim = sim_session.SimulatorSession("local", environ={}, run_root=tmp_path / "default")
    try:
        # Scenes 1, 3, 5, 6 remain on industrial_iot_actuation_invariance
        assert sim.workcell.gate.policy.bundle_ids == (INDUSTRIAL_BUNDLE,)
        assert sim.vla_manipulation.gate.policy.bundle_ids == (INDUSTRIAL_BUNDLE,)
        assert sim.humanoid_incidents.gate.policy.bundle_ids == (INDUSTRIAL_BUNDLE,)
        assert sim.domestic_benchmarks.gate.policy.bundle_ids == (INDUSTRIAL_BUNDLE,)
        # Scenes 2, 4, 7, 8 default to amr_navigation_invariance
        assert sim.amr_zone.gate.policy.bundle_ids == (AMR_BUNDLE,)
        assert sim.mission_curation.gate.policy.bundle_ids == (AMR_BUNDLE,)
        assert sim.driving_streets.gate.policy.bundle_ids == (AMR_BUNDLE,)
        assert sim.aerial_delivery.gate.policy.bundle_ids == (AMR_BUNDLE,)
        assert sim.nav_bundle_id == AMR_BUNDLE
        assert sim.mission_bundle_id == AMR_BUNDLE
    finally:
        sim.close()

    args = sim_server.parse_arguments(
        ["--nav-bundle-id", INDUSTRIAL_BUNDLE, "--mission-bundle-id", INDUSTRIAL_BUNDLE]
    )
    override = sim_session.SimulatorSession(
        "local",
        environ={},
        run_root=tmp_path / "override",
        nav_bundle_id=args.nav_bundle_id,
        mission_bundle_id=args.mission_bundle_id,
    )
    try:
        assert override.amr_zone.gate.policy.bundle_ids == (INDUSTRIAL_BUNDLE,)
        assert override.mission_curation.gate.policy.bundle_ids == (INDUSTRIAL_BUNDLE,)
        assert override.driving_streets.gate.policy.bundle_ids == (INDUSTRIAL_BUNDLE,)
        assert override.aerial_delivery.gate.policy.bundle_ids == (INDUSTRIAL_BUNDLE,)
        assert override.workcell.gate.policy.bundle_ids == (INDUSTRIAL_BUNDLE,)
    finally:
        override.close()


def test_system2_harness_demo_nav_bundle_default_and_override(tmp_path: Path) -> None:
    assert s2_scenario.DEFAULT_NAV_BUNDLE_ID == AMR_BUNDLE
    assert s2_cli.build_parser().parse_args([]).nav_bundle_id == AMR_BUNDLE
    assert (
        s2_cli.build_parser().parse_args(["--nav-bundle-id", INDUSTRIAL_BUNDLE]).nav_bundle_id
        == INDUSTRIAL_BUNDLE
    )
    res = s2_scenario.run_nav_reroute_scenario(
        ScriptedPlannerAdapter(reroute_script()),
        tmp_path,
        keyed=False,
        nav_bundle_id=INDUSTRIAL_BUNDLE,
    )
    assert res.status == "COMPLETED" and res.executed_count == 1
