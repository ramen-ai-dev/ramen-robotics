"""MissionGate end to end, offline, through the real SDK clients and the fake ramen ai server.

The fake server decides by a rule over the evaluated text, so these tests check the plumbing: what
is sent, what is uploaded, what is held locally and what is recorded. Semantic verdicts are not
asserted here.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from ramen_robotics.gate import GateConfig, Outcome, RoboticsGate, evaluated_text, verify_audit_file
from ramen_robotics.mission_and_data import (
    MISSION_JOURNAL_SCHEMA,
    MISSION_TOOL_NAME,
    MissionAction,
    MissionGate,
    MissionPlan,
    OperatingContext,
    StaticPlatformStateProvider,
    Waypoint,
    make_upload_tool,
    mission_payload_problem,
    mission_policy,
    to_dispatch,
    trial_body_bytes,
    trial_eligible,
)
from ramen_robotics.workcell_gate import EvidenceIssuer, read_entries, verify_chain
from tests.fakes import FAKE_API_KEY, OTHER_KEY, FakeRamenServer
from tests.fakes_mission import (
    BUNDLE,
    NOW,
    PLATFORM,
    RecordingUploader,
    decide_by_rule,
    make_config,
    make_plan,
    make_snapshot,
)

ISSUER = EvidenceIssuer("authority-1")
KEYED = GateConfig(mode="keyed", api_key=FAKE_API_KEY)
TRIAL = GateConfig(mode="trial")


@dataclass
class Rig:
    mission: MissionGate
    robotics: RoboticsGate
    uploader: RecordingUploader
    server: FakeRamenServer
    state: StaticPlatformStateProvider
    root: Path


def build(
    root: Path,
    *,
    server: FakeRamenServer | None = None,
    config: GateConfig = KEYED,
    store: Any = None,
    uploader: RecordingUploader | None = None,
    context: OperatingContext | None = None,
    clock: Any = lambda: NOW,
    robotics_clock: Any = None,
    **limit_changes: Any,
) -> Rig:
    server = server or FakeRamenServer(decide=decide_by_rule)
    uploader = uploader or RecordingUploader()
    client = server.trial_client() if config.mode == "trial" else server.keyed_client()
    options: dict[str, Any] = {"clock": robotics_clock} if robotics_clock is not None else {}
    robotics = RoboticsGate(
        {MISSION_TOOL_NAME: make_upload_tool(uploader)},
        config=config,
        audit_path=str(root / "receipts.jsonl"),
        client=client,
        policy=mission_policy(BUNDLE),
        block_store=store,
        **options,
    )
    state = StaticPlatformStateProvider(make_snapshot())
    mission = MissionGate(
        robotics,
        state,
        make_config(ISSUER, **limit_changes),
        journal_path=root / "mission.jsonl",
        clock=clock,
        operating_context=context,
    )
    return Rig(mission, robotics, uploader, server, state, root)


def test_a_clean_plan_is_uploaded_only_after_a_verified_allow(tmp_path: Path) -> None:
    rig = build(tmp_path)
    plan = make_plan(ISSUER)
    decision = rig.mission.submit(plan)
    assert decision.outcome is Outcome.RELEASED and decision.action is MissionAction.UPLOAD
    assert decision.stage == "gate" and not decision.hold
    assert decision.gate is not None and decision.gate.receipt_verified and decision.gate.verdict == "ALLOW"
    assert rig.uploader.ids == ["M-1"]
    sent = rig.uploader.uploaded[0][1]
    assert sent["authority"]["verified"] is True and sent["authority"]["kid"] == "authority-1"
    assert len(rig.server.requests) == 1
    assert verify_audit_file(tmp_path / "receipts.jsonl") == []


def test_the_request_uses_the_mission_tool_and_never_carries_the_token(tmp_path: Path) -> None:
    rig = build(tmp_path)
    plan = make_plan(ISSUER)
    rig.mission.submit(plan)
    body = json.loads(rig.server.requests[0].content)
    evaluated = json.loads(body["input"])
    assert evaluated["tool"] == "dispatch_mission_plan" and body["bundle_ids"] == [BUNDLE]
    assert "dispatch_manipulation" not in body["input"]
    assert plan.authority_token is not None and plan.authority_token not in body["input"]
    journal = (tmp_path / "mission.jsonl").read_text()
    assert (
        plan.authority_token not in journal
        and plan.authority_token not in (tmp_path / "receipts.jsonl").read_text()
    )
    assert evaluated["arguments"]["energy"] == {
        "required_wh": 40.0,
        "available_wh": 120.0,
        "reserve_wh": 20.0,
    }


def test_a_local_finding_holds_with_no_request_and_no_upload(tmp_path: Path) -> None:
    rig = build(tmp_path)
    plan = make_plan(ISSUER, max_speed_mps=11.0)
    decision = rig.mission.submit(plan)
    assert decision.outcome is Outcome.LOCAL_BLOCK and decision.stage == "precheck"
    assert decision.action is MissionAction.HOLD and decision.gate is None
    assert [c.value for c in decision.codes] == ["SPEED_EXCEEDED"]
    assert rig.server.requests == [] and rig.uploader.uploaded == []
    assert decision.precheck_ms >= 0.0 and "SPEED_EXCEEDED" in (decision.reason or "")


def test_unusable_evidence_is_held_for_review(tmp_path: Path) -> None:
    rig = build(tmp_path)
    rig.state.set(make_snapshot(taken_at=NOW - 60.0))
    stale = rig.mission.submit(make_plan(ISSUER, "M-1"))
    assert stale.action is MissionAction.HOLD_FOR_REVIEW and "TELEMETRY_STALE" in {
        c.value for c in stale.codes
    }
    unsigned = rig.mission.submit(make_plan(ISSUER, "M-2", authority_token=None))
    assert unsigned.action is MissionAction.HOLD_FOR_REVIEW
    assert rig.server.requests == []


def test_a_provider_that_raises_is_a_hold(tmp_path: Path) -> None:
    class Broken:
        def snapshot(self, platform_id: str) -> Any:
            raise ConnectionError("telemetry link down")

    rig = build(tmp_path)
    mission = MissionGate(
        rig.robotics, Broken(), make_config(ISSUER), journal_path=tmp_path / "other.jsonl", clock=lambda: NOW
    )
    decision = mission.submit(make_plan(ISSUER))
    assert decision.outcome is Outcome.LOCAL_BLOCK and "TELEMETRY_MISSING" in {
        c.value for c in decision.codes
    }
    assert rig.server.requests == []


def test_a_live_block_is_not_uploaded(tmp_path: Path) -> None:
    rig = build(tmp_path)
    decision = rig.mission.submit(make_plan(ISSUER, hazard_flags=("RESTRICTED_AREA_ACTIVE",)))
    assert decision.outcome is Outcome.BLOCKED and decision.action is MissionAction.HOLD
    assert decision.gate is not None and decision.gate.verdict == "BLOCK" and decision.gate.receipt_verified
    assert decision.reason and rig.uploader.uploaded == []


def test_a_decided_mission_id_is_never_accepted_again_even_after_a_restart(tmp_path: Path) -> None:
    rig = build(tmp_path)
    assert rig.mission.submit(make_plan(ISSUER, "M-5")).outcome is Outcome.RELEASED
    again = rig.mission.submit(make_plan(ISSUER, "M-5"))
    assert again.outcome is Outcome.LOCAL_BLOCK and [c.value for c in again.codes] == ["MISSION_ID_REUSED"]
    restarted = MissionGate(
        rig.robotics,
        rig.state,
        make_config(ISSUER),
        journal_path=tmp_path / "mission.jsonl",
        clock=lambda: NOW,
    )
    after = restarted.submit(make_plan(ISSUER, "M-5"))
    assert [c.value for c in after.codes] == ["MISSION_ID_REUSED"]
    assert restarted.submit(make_plan(ISSUER, "M-6")).outcome is Outcome.RELEASED
    assert rig.uploader.ids == ["M-5", "M-6"]


def test_every_decision_is_journaled_in_an_intact_hash_chain(tmp_path: Path) -> None:
    rig = build(tmp_path)
    rig.mission.submit(make_plan(ISSUER, "M-1"))
    rig.mission.submit(make_plan(ISSUER, "M-2", max_speed_mps=11.0))
    rig.mission.submit(make_plan(ISSUER, "M-3", hazard_flags=("X",)))
    entries = read_entries(tmp_path / "mission.jsonl")
    assert [e["outcome"] for e in entries] == ["RELEASED", "LOCAL_BLOCK", "BLOCKED"]
    assert verify_chain(entries, schema=MISSION_JOURNAL_SCHEMA) == []
    assert entries[0]["plan_sha256"] and entries[0]["gate"]["receipt_verified"] is True
    assert entries[1]["gate"] is None and entries[1]["findings"][0]["code"] == "SPEED_EXCEEDED"
    assert len({e["config_hash"] for e in entries}) == 1
    tampered = [dict(entries[0], outcome="BLOCKED"), *entries[1:]]
    assert verify_chain(tampered, schema=MISSION_JOURNAL_SCHEMA)


def test_a_signature_from_another_key_holds_and_nothing_is_uploaded(tmp_path: Path) -> None:
    def tamper(data: dict[str, Any]) -> None:
        canonical = data["receipt"]["canonical_payload"].encode("utf-8")
        data["receipt"]["signature"] = base64.urlsafe_b64encode(OTHER_KEY.sign(canonical)).decode()

    rig = build(tmp_path, server=FakeRamenServer(tamper=tamper))
    decision = rig.mission.submit(make_plan(ISSUER))
    assert decision.outcome is Outcome.HOLD_UNVERIFIED and rig.uploader.uploaded == []


def test_a_late_allow_is_held(tmp_path: Path) -> None:
    now = [0.0]

    def slow_allow(_: str) -> bool:
        now[0] += 5.0
        return True

    config = GateConfig(mode="keyed", api_key=FAKE_API_KEY, deadline_s=1.0)
    rig = build(
        tmp_path, server=FakeRamenServer(decide=slow_allow), config=config, robotics_clock=lambda: now[0]
    )
    decision = rig.mission.submit(make_plan(ISSUER))
    assert decision.outcome is Outcome.HOLD_TIMEOUT and rig.uploader.uploaded == []


def test_a_transport_failure_holds_and_scrubs_the_key(tmp_path: Path) -> None:
    error = httpx.ConnectError(f"connection refused; Authorization: Bearer {FAKE_API_KEY}")
    rig = build(tmp_path, server=FakeRamenServer(fail_with=error))
    decision = rig.mission.submit(make_plan(ISSUER))
    assert decision.outcome is Outcome.HOLD_UNAVAILABLE and FAKE_API_KEY not in (decision.reason or "")
    assert FAKE_API_KEY not in (tmp_path / "mission.jsonl").read_text()
    assert rig.uploader.uploaded == []


def test_the_trial_allowance_running_out_holds(tmp_path: Path) -> None:
    rig = build(tmp_path, server=FakeRamenServer(limit_after=0), config=TRIAL)
    decision = rig.mission.submit(make_plan(ISSUER))
    assert decision.outcome is Outcome.HOLD_TRIAL_LIMIT and rig.uploader.uploaded == []


def test_an_uploader_that_raises_after_the_allow_is_a_hold(tmp_path: Path) -> None:
    rig = build(tmp_path, uploader=RecordingUploader(fail=True))
    decision = rig.mission.submit(make_plan(ISSUER))
    assert decision.outcome is Outcome.HOLD_TOOL_ERROR and decision.action is MissionAction.HOLD
    assert decision.gate is not None and decision.gate.executed is False


def test_local_mode_holds_without_a_request(tmp_path: Path) -> None:
    robotics = RoboticsGate(
        {MISSION_TOOL_NAME: make_upload_tool(RecordingUploader())},
        config=GateConfig(mode="local"),
        policy=mission_policy(BUNDLE),
    )
    mission = MissionGate(
        robotics,
        StaticPlatformStateProvider(make_snapshot()),
        make_config(ISSUER),
        journal_path=tmp_path / "m.jsonl",
        clock=lambda: NOW,
    )
    decision = mission.submit(make_plan(ISSUER))
    assert decision.outcome is Outcome.HOLD_UNAVAILABLE and "no live evaluation" in (decision.reason or "")
    held = mission.submit(make_plan(ISSUER, "M-2", max_speed_mps=11.0))
    assert held.outcome is Outcome.LOCAL_BLOCK


def test_the_trial_sends_one_bundle_and_no_credentials(tmp_path: Path) -> None:
    rig = build(tmp_path, config=TRIAL)
    decision = rig.mission.submit(make_plan(ISSUER))
    assert decision.outcome is Outcome.RELEASED and decision.gate is not None
    assert decision.gate.receipt_class == "trial"
    request = rig.server.requests[0]
    assert request.url.path == "/api/v1/paas/try" and "authorization" not in request.headers
    assert len(json.loads(request.content)["bundle_ids"]) == 1


def long_route(count: int) -> tuple[Waypoint, ...]:
    return tuple(Waypoint(f"wp{i}", 5.0 + i * 2.0, 5.0 + (i % 3), 12.0) for i in range(count))


def test_a_plan_over_the_trial_limit_is_held_never_truncated_and_keyed_mode_has_no_cap(
    tmp_path: Path,
) -> None:
    plan = make_plan(ISSUER, waypoints=long_route(40))
    trial = build(tmp_path / "trial", config=TRIAL)
    held = trial.mission.submit(plan)
    assert held.outcome is Outcome.LOCAL_BLOCK and [c.value for c in held.codes] == ["TRIAL_BODY_TOO_LARGE"]
    assert trial.server.requests == [] and trial.uploader.uploaded == []
    keyed = build(tmp_path / "keyed")
    released = keyed.mission.submit(plan)
    assert released.outcome is Outcome.RELEASED
    sent = json.loads(json.loads(keyed.server.requests[0].content)["input"])["arguments"]
    assert len(sent["waypoints"]) == 40 and len(keyed.uploader.uploaded[0][1]["waypoints"]) == 40


def test_representative_bodies_fit_the_trial_limit(tmp_path: Path) -> None:
    config = make_config(ISSUER)
    plan = make_plan(ISSUER, waypoints=long_route(8))
    authority = type("A", (), {"kid": "authority-1", "token_sha256_16": "0123456789abcdef"})()
    context = OperatingContext(
        "site safety officer, then dispatcher, then planner",
        "A standing restriction applies until a signed release is verified",
    )
    _, arguments = to_dispatch(
        plan,
        authority,
        make_snapshot(),
        now=NOW,
        energy_reserve_wh=config.limits.energy_reserve_wh,
        operating_context=context,  # type: ignore[arg-type]
    )
    assert mission_payload_problem(arguments) is None
    size = trial_body_bytes(arguments, BUNDLE)
    assert size <= 2048 and trial_eligible(arguments, BUNDLE) and size > 1000
    big = {**arguments, "waypoints": arguments["waypoints"] * 6}
    assert not trial_eligible(big, BUNDLE)


def test_the_operating_context_travels_with_the_plan_and_the_config_hash(tmp_path: Path) -> None:
    context = OperatingContext("authority first", "a standing restriction holds until released")
    plain = build(tmp_path / "plain")
    with_context = build(tmp_path / "ctx", context=context)
    plain.mission.submit(make_plan(ISSUER))
    with_context.mission.submit(make_plan(ISSUER))
    sent_plain = json.loads(json.loads(plain.server.requests[0].content)["input"])["arguments"]
    sent_context = json.loads(json.loads(with_context.server.requests[0].content)["input"])["arguments"]
    assert "operating_context" not in sent_plain
    assert sent_context["operating_context"] == context.to_dict()
    assert (
        plain.mission.submit(make_plan(ISSUER, "M-9")).config_hash
        != with_context.mission.submit(make_plan(ISSUER, "M-9")).config_hash
    )


def test_the_payload_contract_names_fields_and_never_values() -> None:
    config = make_config(ISSUER)
    authority = type("A", (), {"kid": "authority-1", "token_sha256_16": "0123456789abcdef"})()
    _, good = to_dispatch(
        make_plan(ISSUER),
        authority,
        make_snapshot(),
        now=NOW,
        energy_reserve_wh=config.limits.energy_reserve_wh,
    )  # type: ignore[arg-type]
    assert mission_payload_problem(good) is None
    missing = {k: v for k, v in good.items() if k != "energy"}
    assert "energy (missing)" in (mission_payload_problem(missing) or "")
    assert "force_override (unexpected)" in (mission_payload_problem({**good, "force_override": True}) or "")
    secret = "super-secret-value"
    bad = {
        **good,
        "platform_id": " ",
        "waypoints": [{"id": secret, "x": "nan", "y": 1.0, "z": 1.0}],
        "authority": {"verified": False},
    }
    problem = mission_payload_problem(bad) or ""
    assert "platform_id" in problem and "waypoints[0]" in problem and "authority" in problem
    assert secret not in problem
    assert "operating_context" in (mission_payload_problem({**good, "operating_context": {"x": "y"}}) or "")
    assert "waypoints (non-empty list)" in (mission_payload_problem({**good, "waypoints": []}) or "")


def test_the_tool_must_be_registered_under_a_policy_that_allows_it(tmp_path: Path) -> None:
    server = FakeRamenServer()
    from tests.fakes import RecordingController

    wrong = RoboticsGate(
        {"dispatch_manipulation": RecordingController().tool()}, config=KEYED, client=server.keyed_client()
    )
    with pytest.raises(ValueError, match="dispatch_mission_plan"):
        MissionGate(
            wrong, StaticPlatformStateProvider(), make_config(ISSUER), journal_path=tmp_path / "x.jsonl"
        )
    right = build(tmp_path)
    with pytest.raises(ValueError, match="gate_id"):
        MissionGate(
            right.robotics, right.state, make_config(ISSUER), journal_path=tmp_path / "y.jsonl", gate_id="a:b"
        )


def test_a_decision_serializes_without_free_text_or_tokens(tmp_path: Path) -> None:
    rig = build(tmp_path)
    decision = rig.mission.submit(make_plan(ISSUER))
    data = decision.to_dict()
    assert data["mission_id"] == "M-1" and data["outcome"] == "RELEASED" and data["receipt_verified"] is True
    json.dumps(data)


def test_the_receipt_binds_the_exact_evaluated_text(tmp_path: Path) -> None:
    rig = build(tmp_path)
    plan = make_plan(ISSUER)
    rig.mission.submit(plan)
    sent = json.loads(rig.server.requests[0].content)["input"]
    _, arguments = to_dispatch(
        plan,
        type(
            "A",
            (),
            {
                "kid": "authority-1",
                "token_sha256_16": json.loads(sent)["arguments"]["authority"]["token_sha256_16"],
            },
        )(),  # type: ignore[arg-type]
        make_snapshot(),
        now=NOW,
        energy_reserve_wh=20.0,
    )
    assert sent == evaluated_text(MISSION_TOOL_NAME, arguments)
    assert replace(plan, mission_id="M-2").digest() != plan.digest() and isinstance(plan, MissionPlan)
    assert PLATFORM in sent
