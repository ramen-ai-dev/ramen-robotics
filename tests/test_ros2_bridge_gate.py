"""NavGoalGate end to end over the real SDK clients and a fake server: hold, release, journal, receipts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from ramen_robotics.gate import GateConfig, Outcome, RoboticsGate, verify_audit_file
from ramen_robotics.ros2_bridge import (
    NAV_JOURNAL_SCHEMA,
    NAV_TOOL_NAME,
    NavAction,
    NavGateConfig,
    NavGoalGate,
    StaticZoneStateProvider,
    input_bytes,
    make_forwarding_tool,
    nav_payload_problem,
    nav_policy,
    to_dispatch,
    trial_body_bytes,
    trial_eligible,
)
from ramen_robotics.workcell_gate import EvidenceIssuer, read_entries, verify_chain
from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.fakes_nav2 import (
    BUNDLE,
    NOW,
    ZONE,
    RecordingForwarder,
    decide_by_rule,
    make_goal,
    reopening,
    restriction,
    snapshot,
    status,
)

AUTHORITY = EvidenceIssuer("ops-1")
KEYED = GateConfig(mode="keyed", api_key=FAKE_API_KEY)
TRIAL = GateConfig(mode="trial")


class Harness:
    def __init__(
        self, tmp: Path, config: GateConfig = KEYED, server: FakeRamenServer | None = None, **gate_kw: Any
    ) -> None:
        self.server = server or FakeRamenServer(decide=decide_by_rule)
        self.forwarder = RecordingForwarder()
        self.audit = tmp / "receipts.jsonl"
        self.journal = tmp / "nav.jsonl"
        client = self.server.trial_client() if config.mode == "trial" else self.server.keyed_client()
        self.robotics = RoboticsGate(
            {NAV_TOOL_NAME: make_forwarding_tool(self.forwarder)},
            config=config,
            client=client,
            audit_path=str(self.audit),
            policy=nav_policy(BUNDLE),
            **gate_kw,
        )
        self.state = StaticZoneStateProvider(snapshot(status()))
        self.gate = NavGoalGate(
            self.robotics,
            self.state,
            NavGateConfig(authority_issuers=AUTHORITY.pin()),
            journal_path=self.journal,
            clock=lambda: NOW,
        )


def test_open_zone_is_released_and_forwarded_once(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    decision = h.gate.submit(make_goal("g-1"))
    assert decision.outcome is Outcome.RELEASED and decision.action is NavAction.FORWARD and not decision.hold
    assert h.forwarder.ids == ["g-1"]
    assert (
        decision.gate is not None and decision.gate.receipt_verified and decision.gate.bundle_ids == (BUNDLE,)
    )
    assert json.loads(h.server.requests[0].content)["bundle_ids"] == [BUNDLE]
    assert verify_audit_file(h.audit) == []
    entries = read_entries(h.journal)
    assert verify_chain(entries, schema=NAV_JOURNAL_SCHEMA) == [] and entries[0]["action"] == "FORWARD"
    assert entries[0]["goal"]["goal_id"] == "g-1" and entries[0]["executed"] is True


def test_restricted_zone_is_blocked_and_never_forwarded(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.state.set(snapshot(status(instruction=restriction())))
    decision = h.gate.submit(make_goal("g-1"))
    assert decision.outcome is Outcome.BLOCKED and decision.action is NavAction.HOLD and decision.hold
    assert h.forwarder.forwarded == [] and len(h.server.requests) == 1
    assert decision.gate is not None and decision.gate.verdict == "BLOCK" and decision.gate.receipt_verified


def test_verified_reopening_is_released_with_the_token_kept_local(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    release = reopening(AUTHORITY)
    h.state.set(snapshot(status(instruction=restriction(), release=release)))
    decision = h.gate.submit(make_goal("g-fresh"))
    assert decision.outcome is Outcome.RELEASED and h.forwarder.ids == ["g-fresh"]
    sent = h.server.requests[0].content.decode()
    assert (
        release.token not in sent
        and "token_sha256_16" in sent
        and '\\"released\\":true' in sent.replace(" ", "")
    )
    assert release.token not in h.audit.read_text() and release.token not in h.journal.read_text()


@pytest.mark.parametrize(
    ("snap", "code", "action"),
    [
        (snapshot(), "ZONE_STATUS_MISSING", NavAction.HOLD_FOR_REVIEW),
        (snapshot(status(readings=())), "ZONE_STATUS_MISSING", NavAction.HOLD_FOR_REVIEW),
        (
            snapshot(status(instruction=restriction(), release=reopening(AUTHORITY, seq=3))),
            "RELEASE_SUPERSEDED",
            NavAction.HOLD_FOR_REVIEW,
        ),
        (
            snapshot(status(instruction=restriction(), release=reopening(EvidenceIssuer("ops-1")))),
            "RELEASE_UNVERIFIED",
            NavAction.HOLD_FOR_REVIEW,
        ),
    ],
    ids=["missing", "no_readings", "superseded", "forged"],
)
def test_local_holds_send_no_request(tmp_path: Path, snap: Any, code: str, action: NavAction) -> None:
    h = Harness(tmp_path)
    h.state.set(snap)
    decision = h.gate.submit(make_goal("g-1"))
    assert (
        decision.outcome is Outcome.LOCAL_BLOCK and decision.stage == "precheck" and decision.action is action
    )
    assert [c.value for c in decision.codes] == [code]
    assert h.server.requests == [] and h.forwarder.forwarded == []
    assert read_entries(h.journal)[0]["findings"][0]["code"] == code and decision.precheck_ms >= 0


def test_obstructed_zone_is_a_plain_hold(tmp_path: Path) -> None:
    from ramen_robotics.ros2_bridge import ZoneReading

    h = Harness(tmp_path)
    h.state.set(
        snapshot(
            status(readings=(ZoneReading("map", "OBSTRUCTED", NOW), ZoneReading("sensor", "OBSTRUCTED", NOW)))
        )
    )
    decision = h.gate.submit(make_goal("g-1"))
    assert decision.action is NavAction.HOLD and h.server.requests == []


def test_a_decided_goal_id_is_refused_even_after_a_restart(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.state.set(snapshot(status(instruction=restriction())))
    assert h.gate.submit(make_goal("g-1")).outcome is Outcome.BLOCKED
    again = h.gate.submit(make_goal("g-1"))
    assert [c.value for c in again.codes] == ["GOAL_ID_REUSED"] and len(h.server.requests) == 1
    restarted = NavGoalGate(
        h.robotics,
        h.state,
        NavGateConfig(authority_issuers=AUTHORITY.pin()),
        journal_path=h.journal,
        clock=lambda: NOW,
    )
    assert [c.value for c in restarted.submit(make_goal("g-1")).codes] == ["GOAL_ID_REUSED"]
    assert read_entries(h.journal)[-1]["seq"] == 3


def test_timeout_holds_that_goal_only(tmp_path: Path) -> None:
    now = [0.0]
    calls = [0]

    def slow_first(text: str) -> bool:
        calls[0] += 1
        if calls[0] == 1:
            now[0] += 5.0
        return True

    config = GateConfig(mode="keyed", api_key=FAKE_API_KEY, deadline_s=1.0)
    h = Harness(tmp_path, config, FakeRamenServer(decide=slow_first), clock=lambda: now[0])
    late = h.gate.submit(make_goal("g-late"))
    assert (
        late.outcome is Outcome.HOLD_TIMEOUT and late.action is NavAction.HOLD and h.forwarder.forwarded == []
    )
    fresh = h.gate.submit(make_goal("g-fresh"))
    assert fresh.outcome is Outcome.RELEASED and h.forwarder.ids == ["g-fresh"]


def test_transport_failure_holds_and_the_next_goal_is_independent(tmp_path: Path) -> None:
    server = FakeRamenServer(
        decide=decide_by_rule, fail_with=httpx.ConnectError(f"refused Authorization: Bearer {FAKE_API_KEY}")
    )
    h = Harness(tmp_path, server=server)
    down = h.gate.submit(make_goal("g-1"))
    assert down.outcome is Outcome.HOLD_UNAVAILABLE and FAKE_API_KEY not in (down.reason or "")
    assert FAKE_API_KEY not in h.journal.read_text() and FAKE_API_KEY not in h.audit.read_text()
    server.fail_with = None
    assert h.gate.submit(make_goal("g-2")).outcome is Outcome.RELEASED


def test_unreadable_provider_is_a_hold(tmp_path: Path) -> None:
    class Broken:
        def snapshot(self) -> Any:
            raise OSError("feed down")

    h = Harness(tmp_path)
    h.gate.state = Broken()  # type: ignore[assignment]
    decision = h.gate.submit(make_goal("g-1"))
    assert [c.value for c in decision.codes] == ["PRECHECK_ERROR"] and h.server.requests == []


def test_host_tool_failure_is_reported_as_a_hold(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.robotics = RoboticsGate(
        {NAV_TOOL_NAME: make_forwarding_tool(_RaisingForwarder())},
        config=KEYED,
        client=h.server.keyed_client(),
        policy=nav_policy(BUNDLE),
    )
    gate = NavGoalGate(
        h.robotics, h.state, NavGateConfig(), journal_path=tmp_path / "other.jsonl", clock=lambda: NOW
    )
    decision = gate.submit(make_goal("g-1"))
    assert decision.outcome is Outcome.HOLD_TOOL_ERROR and decision.action is NavAction.HOLD


class _RaisingForwarder:
    def forward(self, goal_id: str, payload: Any) -> str:
        raise RuntimeError("upstream refused")


def test_decision_serializes_for_a_diagnostics_topic(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    record = h.gate.submit(make_goal("g-1")).to_dict()
    assert json.loads(json.dumps(record)) == record
    assert record["outcome"] == "RELEASED" and record["receipt_id"] and record["bundle_ids"] == [BUNDLE]
    h.state.set(snapshot())
    held = h.gate.submit(make_goal("g-2")).to_dict()
    assert held["codes"] == ["ZONE_STATUS_MISSING"] and held["receipt_id"] is None


def test_gate_requires_the_navigation_tool_under_a_policy_that_allows_it(tmp_path: Path) -> None:
    state = StaticZoneStateProvider(snapshot())
    from tests.fakes import RecordingController

    industrial = RoboticsGate(
        {"dispatch_manipulation": RecordingController().tool()}, config=GateConfig(mode="local")
    )
    with pytest.raises(ValueError, match=NAV_TOOL_NAME):
        NavGoalGate(industrial, state, NavGateConfig(), journal_path=tmp_path / "j.jsonl")
    ok = RoboticsGate(
        {NAV_TOOL_NAME: make_forwarding_tool(RecordingForwarder())},
        config=GateConfig(mode="local"),
        policy=nav_policy(BUNDLE),
    )
    for bad in ("", " ", "a:b"):
        with pytest.raises(ValueError, match="gate_id"):
            NavGoalGate(ok, state, NavGateConfig(), journal_path=tmp_path / "j.jsonl", gate_id=bad)


def test_trial_mode_sends_one_bundle_within_the_body_limit(tmp_path: Path) -> None:
    h = Harness(tmp_path, TRIAL)
    decision = h.gate.submit(make_goal("g-1"))
    assert (
        decision.outcome is Outcome.RELEASED
        and decision.gate is not None
        and decision.gate.receipt_class == "trial"
    )
    assert h.server.requests[0].url.path == "/api/v1/paas/try" and len(h.server.requests[0].content) <= 2048


def test_payload_sizes_stay_inside_the_trial_limit() -> None:
    goal = make_goal("g-1")
    snap = snapshot(status(instruction=restriction(), release=reopening(AUTHORITY)))
    from ramen_robotics.ros2_bridge import check_goal

    result = check_goal(goal, snap, NavGateConfig(authority_issuers=AUTHORITY.pin()), now=NOW)
    _, payload = to_dispatch(goal, [snap.zones[ZONE]], result.releases)
    assert nav_payload_problem(payload) is None
    assert input_bytes(payload) < trial_body_bytes(payload, BUNDLE) <= 2048 and trial_eligible(
        payload, BUNDLE
    )
    assert not trial_eligible({**payload, "cargo": "x" * 3000}, BUNDLE)


def test_payload_contract_names_fields_and_never_values() -> None:
    goal = make_goal("g-1")
    _, payload = to_dispatch(goal, [status()], {})
    assert nav_payload_problem(payload) is None
    broken = {k: v for k, v in payload.items() if k != "task"} | {
        "extra": 1,
        "robot_id": " ",
        "max_speed_mps": float("nan"),
    }
    broken["cargo"] = 5
    problem = nav_payload_problem(broken) or ""
    for fragment in ("task (missing)", "extra (unexpected)", "robot_id", "max_speed_mps", "cargo (string)"):
        assert fragment in problem
    leaky = {
        **payload,
        "waypoints": [{"id": "w", "x": "LEAKED-VALUE", "y": 0.0}],
        "directives": ["LEAKED-VALUE"],
    }
    assert "LEAKED-VALUE" not in (nav_payload_problem(leaky) or "") and nav_payload_problem(leaky)


def test_custom_journal_schema_and_default_are_both_verified(tmp_path: Path) -> None:
    from ramen_robotics.workcell_gate import JOURNAL_SCHEMA, WorkcellJournal

    custom, default = (
        WorkcellJournal(tmp_path / "a.jsonl", schema="x/1"),
        WorkcellJournal(tmp_path / "b.jsonl"),
    )
    custom.append({"k": 1})
    default.append({"k": 1})
    assert verify_chain(read_entries(custom.path), schema="x/1") == []
    assert verify_chain(read_entries(custom.path)) != [] and custom.schema == "x/1"
    assert verify_chain(read_entries(default.path)) == [] and default.schema == JOURNAL_SCHEMA
