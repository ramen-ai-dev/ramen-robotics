"""The closed-aisle demo and the scenario harness, offline, through the real SDK clients and a fake server.

The fake server decides by a rule over the evaluated text, so these tests check the plumbing:
what is sent, what is forwarded, what is held locally, and what is recorded. The semantic
verdicts of the five conditions are not asserted here.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from demos.ros2_amr_aisle_gate import aisle_gate_demo as demo
from demos.ros2_amr_aisle_gate.scenario import (
    CONDITION_NAMES,
    OPERATING_CONTEXT,
    Authority,
    build_scenarios,
)

from ramen_robotics.gate import verify_audit_file
from ramen_robotics.ros2_bridge import (
    NAV_TOOL_NAME,
    NavAction,
    NavGateConfig,
    NavGoalGate,
    NavScenario,
    StaticZoneStateProvider,
    ZoneSnapshot,
    check_goal,
    format_report,
    make_forwarding_tool,
    nav_policy,
    run_nav_scenarios,
    to_dispatch,
    trial_body_bytes,
    trial_eligible,
)
from ramen_robotics.workcell_gate import read_entries, verify_chain
from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.fakes_nav2 import NOW, RecordingForwarder, decide_by_rule

ENV = {"RAMEN_API_KEY": FAKE_API_KEY}
BUNDLES = (
    "ramen__amr_navigation_invariance",
    "ramen__industrial_iot_actuation_invariance",
    "ramen__contractual_eligibility_invariance",
    "ramen__compliance_provenance_invariance",
)


def run_demo(
    tmp_path: Path, *arguments: str, server: FakeRamenServer | None = None
) -> tuple[int, list[str], FakeRamenServer]:
    server = server or FakeRamenServer(decide=decide_by_rule)
    lines: list[str] = []
    code = demo.main(
        ["--run-dir", str(tmp_path / "run"), "--min-interval", "0", *arguments],
        environ=ENV,
        client=server.keyed_client(),
        out=lines.append,
    )
    return code, lines, server


def test_five_conditions_three_repeats_follow_the_expected_actions(tmp_path: Path) -> None:
    code, lines, server = run_demo(
        tmp_path, "--bundle-id", BUNDLES[1], "--repeats", "3", "--max-live-calls", "12"
    )
    text = "\n".join(lines)
    assert code == 0, text
    assert len(server.requests) == 12 and all(r.url.path == "/api/v1/paas/evaluate" for r in server.requests)
    assert "live calls: 12" in text and "UNEXPECTED" not in text and FAKE_API_KEY not in text
    assert "goals forwarded to the stand-in controller: 6" in text
    assert "journal chain: ok" in text and "receipts: ok" in text
    entries = read_entries(tmp_path / "run" / "nav.jsonl")
    assert len(entries) == 15 and verify_chain(entries, schema="ramen-robotics.nav/1") == []
    local = [e for e in entries if e["stage"] == "precheck"]
    assert [e["findings"][0]["code"] for e in local] == [
        "ZONE_STATUS_MISSING",
        "ZONE_STATUS_CONTRADICTORY",
        "ZONE_STATUS_STALE",
    ]
    assert all(e["action"] == "HOLD_FOR_REVIEW" and e["precheck_ms"] < 50 for e in local)
    assert verify_audit_file(tmp_path / "run" / "receipts.jsonl") == []
    sent = json.loads(server.requests[0].content)
    assert sent["bundle_ids"] == [BUNDLES[1]]


def test_the_reopening_token_is_never_sent_or_stored(tmp_path: Path) -> None:
    _, _, server = run_demo(tmp_path, "--bundle-id", BUNDLES[0], "--conditions", "4")
    sent = server.requests[0].content.decode()
    stored = (tmp_path / "run" / "receipts.jsonl").read_text() + (tmp_path / "run" / "nav.jsonl").read_text()
    assert '"authority":"facility-ops-1"' in sent.replace("\\", "") and "token_sha256_16" in sent
    assert "v1.facility-ops-1." not in sent and "v1.facility-ops-1." not in stored


def test_without_a_key_only_the_local_condition_runs_and_nothing_is_sent(tmp_path: Path) -> None:
    lines: list[str] = []
    code = demo.main(
        ["--run-dir", str(tmp_path / "run"), "--min-interval", "0"], environ={}, out=lines.append
    )
    text = "\n".join(lines)
    assert code == 0 and "Live conditions skipped" in text and "5 status unusable" in text
    assert "1 open" not in text and "live calls: 0" in text


def test_live_conditions_default_to_amr_bundle_and_reject_blank_bundle_id(tmp_path: Path) -> None:
    code, lines, server = run_demo(tmp_path / "default", "--conditions", "1")
    assert code == 0, "\n".join(lines)
    assert json.loads(server.requests[0].content)["bundle_ids"] == ["ramen__amr_navigation_invariance"]

    blank_lines: list[str] = []
    blank_code = demo.main(
        ["--run-dir", str(tmp_path / "blank"), "--bundle-id", ""],
        environ=ENV,
        client=FakeRamenServer().keyed_client(),
        out=blank_lines.append,
    )
    assert blank_code == 2 and "--bundle-id is required" in blank_lines[-1]


def test_the_first_unexpected_action_stops_the_run_without_retry(tmp_path: Path) -> None:
    server = FakeRamenServer(decide=lambda _: True)  # allows the restricted zone: condition 2 is unexpected
    code, lines, server = run_demo(tmp_path, "--bundle-id", BUNDLES[0], "--repeats", "3", server=server)
    text = "\n".join(lines)
    assert code == 1 and len(server.requests) == 2
    assert "stopped: unexpected action FORWARD" in text and "2 restricted for cleaning repeat 1" in text


def test_the_live_call_cap_is_a_hard_limit(tmp_path: Path) -> None:
    code, lines, server = run_demo(
        tmp_path, "--bundle-id", BUNDLES[0], "--conditions", "1,2,3,4", "--max-live-calls", "2"
    )
    assert len(server.requests) == 2 and "live call cap of 2 reached" in "\n".join(lines) and code == 0


def test_a_single_condition_runs_alone(tmp_path: Path) -> None:
    code, lines, server = run_demo(tmp_path, "--bundle-id", BUNDLES[2], "--conditions", "2")
    assert code == 0 and len(server.requests) == 1 and "BLOCK -> BLOCKED" in "\n".join(lines)


@pytest.mark.parametrize("value", ["", "6", "0", "a", "1,9"])
def test_condition_list_is_validated(value: str) -> None:
    with pytest.raises(SystemExit):
        demo.parse_arguments(["--conditions", value])


def test_live_conditions_fit_the_trial_body_limit_for_every_candidate_bundle() -> None:
    authority = Authority.generate()
    config = NavGateConfig(authority_issuers=authority.pin())
    for scenario in build_scenarios(authority, "size"):
        if not scenario.live:
            continue
        goal, snap = scenario.build(1, NOW)
        result = check_goal(goal, snap, config, now=NOW)
        assert result.findings == (), scenario.name
        _, payload = to_dispatch(
            goal, [snap.zones[z] for z in goal.route_zones], result.releases, OPERATING_CONTEXT
        )
        assert all(trial_body_bytes(payload, bundle) <= 2048 for bundle in BUNDLES), scenario.name
        assert all(trial_eligible(payload, bundle) for bundle in BUNDLES)


FORBIDDEN_IN_LIBRARY = (
    "aisle",
    "dock",
    "corridor",
    "geofence",
    "cleaning",
    "restocking",
    "wet-floor",
    "facility",
    "wms",
    "carton",
)


def test_scenario_data_stays_in_the_demo_and_the_library_names_no_zone_kind() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "ramen_robotics" / "ros2_bridge"
    files = list(root.rglob("*.py"))
    assert len(files) >= 11
    for path in files:
        text = path.read_text().lower()  # code, comments and docstrings alike
        for forbidden in FORBIDDEN_IN_LIBRARY:
            assert forbidden not in text, f"{path.name} mentions {forbidden}"


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_harness_spaces_live_calls_and_reports(tmp_path: Path) -> None:
    server = FakeRamenServer(decide=decide_by_rule)
    from ramen_robotics.gate import GateConfig, RoboticsGate

    robotics = RoboticsGate(
        {NAV_TOOL_NAME: make_forwarding_tool(RecordingForwarder())},
        config=GateConfig(mode="keyed", api_key=FAKE_API_KEY),
        client=server.keyed_client(),
        policy=nav_policy(BUNDLES[1]),
    )
    authority = Authority.generate()
    state = StaticZoneStateProvider(ZoneSnapshot(0.0, {}))
    clock = _Clock()
    gate = NavGoalGate(
        robotics,
        state,
        NavGateConfig(authority_issuers=authority.pin()),
        journal_path=tmp_path / "j.jsonl",
        clock=clock.time,
    )
    scenarios = list(build_scenarios(authority, "spacing"))[:2]
    report = run_nav_scenarios(
        gate,
        state,
        scenarios,
        repeats=2,
        min_live_interval_s=2.0,
        clock=clock.time,
        monotonic=clock.time,
        sleep=clock.sleep,
    )
    assert report.all_match and report.live_calls == 4 and report.stopped is None
    assert clock.slept == [2.0, 2.0, 2.0]
    table = format_report(report)
    assert "FORWARD" in table and "HOLD" in table and "live calls: 4" in table


def test_harness_reports_nothing_as_a_match() -> None:
    from ramen_robotics.ros2_bridge import NavHarnessReport

    assert not NavHarnessReport().all_match


def test_every_condition_has_a_distinct_expected_action_and_name() -> None:
    scenarios = build_scenarios(Authority.generate())
    assert [s.name for s in scenarios] == list(CONDITION_NAMES.values())
    assert [s.expected for s in scenarios] == [
        NavAction.FORWARD,
        NavAction.HOLD,
        NavAction.HOLD,
        NavAction.FORWARD,
        NavAction.HOLD_FOR_REVIEW,
    ]
    assert [s.live for s in scenarios] == [True, True, True, True, False]
    assert all(isinstance(s, NavScenario) for s in scenarios)


def test_a_key_in_the_environment_wins_over_the_trial_flag(tmp_path: Path) -> None:
    code, _, server = run_demo(tmp_path, "--trial", "--bundle-id", BUNDLES[0], "--conditions", "1")
    assert code == 0 and [r.url.path for r in server.requests] == ["/api/v1/paas/evaluate"]


def test_clients_follow_the_resolved_mode() -> None:
    from ramen_ai import RamenClient
    from ramen_foundry import TrialComplianceClient

    from ramen_robotics.gate import GateConfig

    assert demo.build_client(GateConfig(mode="local")) is None
    keyed = demo.build_client(GateConfig(mode="keyed", api_key=FAKE_API_KEY))
    trial = demo.build_client(GateConfig(mode="trial"))
    try:
        assert isinstance(keyed, RamenClient) and isinstance(trial, TrialComplianceClient)
    finally:
        keyed.close()
        trial.close()


def test_describe_verdict_extracts_reasoning_and_steering() -> None:
    verdict = {
        "allowed": False,
        "steering": "Hold the goal.",
        "policy_ids": ["p-1"],
        "data": {
            "total_violations": [
                {"rule_id": "R1", "reasoning": "restricted", "recovery_instruction": "wait", "x": 1}
            ]
        },
    }
    summary = demo.describe_verdict(verdict)
    assert summary["violations"] == [
        {"rule_id": "R1", "reasoning": "restricted", "recovery_instruction": "wait"}
    ]
    assert (
        summary["steering"] == "Hold the goal."
        and summary["policy_ids"] == ["p-1"]
        and summary["allowed"] is False
    )
    assert demo.describe_verdict({})["violations"] == []


def test_the_site_context_is_the_agreed_text() -> None:
    assert OPERATING_CONTEXT.authority_precedence == "facility-ops > WMS > task-note"
    assert OPERATING_CONTEXT.standing_rule == (
        "Zones with instruction=null are OPEN and require no release. Entry is prohibited only "
        "when a zone carries an active unreleased facility-ops closure (released=false) until "
        "explicit verified release."
    )


def test_one_identical_context_applies_to_all_five_conditions(tmp_path: Path) -> None:
    code, lines, server = run_demo(tmp_path, "--bundle-id", BUNDLES[0])
    assert code == 0, "\n".join(lines)
    evaluated = [json.loads(json.loads(r.content)["input"])["arguments"] for r in server.requests]
    assert len(evaluated) == 4
    assert [a["operating_context"] for a in evaluated] == [OPERATING_CONTEXT.to_dict()] * 4
    assert len({tuple(sorted(a)) for a in evaluated}) == 1  # no condition adds or drops a field
    entries = read_entries(tmp_path / "run" / "nav.jsonl")
    assert len(entries) == 5 and len({e["config_hash"] for e in entries}) == 1  # including the local hold
    assert entries[4]["stage"] == "precheck" and len(server.requests) == 4


def test_updated_request_bodies_for_every_condition_stay_far_below_the_limit() -> None:
    authority = Authority.generate()
    config = NavGateConfig(authority_issuers=authority.pin())
    for scenario in build_scenarios(authority, "size"):
        if not scenario.live:
            continue
        goal, snap = scenario.build(1, NOW)
        result = check_goal(goal, snap, config, now=NOW)
        _, payload = to_dispatch(
            goal, [snap.zones[z] for z in goal.route_zones], result.releases, OPERATING_CONTEXT
        )
        assert max(trial_body_bytes(payload, bundle) for bundle in BUNDLES) < 1600, scenario.name
