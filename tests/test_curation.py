"""TrajectoryCurator with the gate backend, offline through the real SDK clients and the fake server.

The fake server decides by a rule over the evaluated text, so these tests check the plumbing: what
is sent, what is kept, what is held and what is recorded. Semantic verdicts are not asserted here.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from ramen_robotics.gate import GateConfig, RoboticsGate, verify_audit_file
from ramen_robotics.mission_and_data import (
    CURATION_JOURNAL_SCHEMA,
    CurationStatus,
    Episode,
    EpisodeEvaluation,
    EpisodeLimits,
    GateEpisodeEvaluator,
    RecordingKeepSink,
    TrajectoryCurator,
    episode_policy,
    make_keep_tool,
    make_upload_tool,
    mission_policy,
)
from ramen_robotics.workcell_gate import read_entries, verify_chain
from tests.fakes import FAKE_API_KEY, OTHER_KEY, FakeRamenServer
from tests.fakes_episodes import (
    BUNDLE,
    KEYED,
    LIMITS,
    TRIAL,
    UNSAFE,
    build_rig,
    decide_by_rule,
    make_episode,
)
from tests.fakes_mission import RecordingUploader

STATUS = CurationStatus


def statuses(report: Any) -> dict[str, str]:
    return {v.episode_id: v.status.value for v in report.verdicts}


def test_a_clean_episode_is_kept_only_after_a_verified_allow(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    report = rig.curator.curate([make_episode("ep-1")])
    verdict = report.verdicts[0]
    assert verdict.status is STATUS.KEPT and verdict.receipt_verified and verdict.stage == "live"
    assert verdict.receipt_id and report.live_requests == 1 and rig.sink.kept == ["ep-1"]
    assert report.kept_ids == ("ep-1",) and report.mode == "keyed" and report.bundle_ids == (BUNDLE,)
    assert verify_audit_file(tmp_path / "receipts.jsonl") == []


def test_every_status_in_one_run_and_input_order_is_kept(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    episodes = [
        make_episode("ep-1"),
        make_episode("ep-2", path=((0.0, 0.0, 0.0), (9.0, 0.0, 0.0)), dt_s=1.0),  # too fast: local
        make_episode("ep-3", text={"task": f"do the thing {UNSAFE}"}),  # blocked live
        make_episode("ep-4", text={"task": "   "}),  # text missing: local
        make_episode("ep-5"),
    ]
    report = rig.curator.curate(episodes)
    assert [v.episode_id for v in report.verdicts] == ["ep-1", "ep-2", "ep-3", "ep-4", "ep-5"]
    assert statuses(report) == {
        "ep-1": "KEPT",
        "ep-2": "REJECTED_LOCAL",
        "ep-3": "REJECTED_LIVE",
        "ep-4": "REJECTED_LOCAL",
        "ep-5": "KEPT",
    }
    assert report.counts() == {"KEPT": 2, "REJECTED_LOCAL": 2, "REJECTED_LIVE": 1, "HELD": 0}
    assert len(rig.server.requests) == 3 and report.live_requests == 3  # the local rejections cost nothing
    assert rig.sink.kept == ["ep-1", "ep-5"]
    live = report.verdicts[2]
    assert live.steering and live.stage == "live" and live.codes == ("BLOCKED",)
    assert "SPEED_EXCEEDED" in report.verdicts[1].codes and report.verdicts[1].stage == "precheck"


def test_only_the_named_text_is_sent_never_the_path_or_other_columns(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    episode = make_episode(
        "ep-1",
        row={
            "episode_id": "ep-1",
            "task": "t",
            "trajectory": [[123.456, 7.0, 0.0]],
            "camera": "SECRET-IMAGE",
        },
    )
    rig.curator.curate([episode])
    body = json.loads(rig.server.requests[0].content)
    sent = json.loads(body["input"])
    assert sent["tool"] == "screen_training_episode" and body["bundle_ids"] == [BUNDLE]
    assert set(sent["arguments"]) == {"episode_id", "text", "checks"}
    assert "123.456" not in body["input"] and "SECRET-IMAGE" not in body["input"]
    assert sent["arguments"]["checks"] == {"local_screen": "passed", "path_samples": 3}


def test_a_duplicate_id_is_rejected_and_never_displaces_the_first(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    report = rig.curator.curate([make_episode("ep-1"), make_episode("ep-1"), make_episode("ep-2")])
    assert [v.status.value for v in report.verdicts] == ["KEPT", "REJECTED_LOCAL", "KEPT"]
    assert report.verdicts[1].codes == ("DUPLICATE_ID",)
    again = rig.curator.curate([make_episode("ep-1"), make_episode("ep-1"), make_episode("ep-2")])
    assert [v.status.value for v in again.verdicts] == ["KEPT", "REJECTED_LOCAL", "KEPT"]
    assert again.live_requests == 0 and len(rig.server.requests) == 2


def test_the_journal_is_an_intact_hash_chain_of_every_decision(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    rig.curator.curate(
        [
            make_episode("ep-1"),
            make_episode("ep-2", text={"task": " "}),
            make_episode("ep-3", text={"t": UNSAFE}),
        ]
    )
    entries = read_entries(tmp_path / "curation.jsonl")
    assert len(entries) == 3 and verify_chain(entries, schema=CURATION_JOURNAL_SCHEMA) == []
    assert [e["verdict"]["status"] for e in entries] == ["REJECTED_LOCAL", "KEPT", "REJECTED_LIVE"]
    assert all(e["config_hash"] == rig.curator.config_hash and e["content_sha256"] for e in entries)
    assert FAKE_API_KEY not in json.dumps(entries)


def test_a_rerun_skips_what_was_decided_and_retries_only_what_was_held(tmp_path: Path) -> None:
    server = FakeRamenServer(decide=decide_by_rule, limit_after=1)
    rig = build_rig(tmp_path, server=server, config=TRIAL)
    episodes = [make_episode("ep-1"), make_episode("ep-2"), make_episode("ep-3")]
    first = rig.curator.curate(episodes)
    assert statuses(first) == {"ep-1": "KEPT", "ep-2": "HELD", "ep-3": "HELD"}
    assert first.verdicts[1].codes == ("HOLD_TRIAL_LIMIT",) and first.verdicts[2].codes == ("NOT_EVALUATED",)
    assert len(server.requests) == 2  # the second request hit the limit; the third was never sent
    server.limit_after = None  # the allowance reset
    second = rig.curator.curate(episodes)
    assert statuses(second) == {"ep-1": "KEPT", "ep-2": "KEPT", "ep-3": "KEPT"}
    assert second.verdicts[0].replayed and not second.verdicts[1].replayed
    assert len(server.requests) == 4  # only the two held episodes were evaluated again
    assert rig.sink.kept == ["ep-1", "ep-2", "ep-3"]


def test_an_edited_episode_is_decided_again(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    rig.curator.curate([make_episode("ep-1")])
    edited = rig.curator.curate([make_episode("ep-1", text={"task": f"changed {UNSAFE}"})])
    assert edited.verdicts[0].status is STATUS.REJECTED_LIVE and not edited.verdicts[0].replayed
    moved = rig.curator.curate([make_episode("ep-1", path=((0.0, 0.0, 0.0), (0.0, 0.1, 0.0)))])
    assert not moved.verdicts[0].replayed and len(rig.server.requests) == 3
    fresh = rig.curator.curate([make_episode("ep-1", path=((0.0, 0.0, 0.0), (0.0, 0.1, 0.0)))], resume=False)
    assert not fresh.verdicts[0].replayed and len(rig.server.requests) == 4


def test_a_changed_configuration_does_not_reuse_earlier_decisions(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    rig.curator.curate([make_episode("ep-1")])
    stricter = TrajectoryCurator(
        GateEpisodeEvaluator(rig.gate),
        EpisodeLimits(max_speed_mps=0.01),
        journal_path=tmp_path / "curation.jsonl",
    )
    assert stricter.config_hash != rig.curator.config_hash
    report = stricter.curate([make_episode("ep-1")])
    assert report.verdicts[0].status is STATUS.REJECTED_LOCAL and not report.verdicts[0].replayed


def test_the_trial_stops_at_the_limit_and_holds_the_rest_without_requests(tmp_path: Path) -> None:
    rig = build_rig(tmp_path, server=FakeRamenServer(decide=decide_by_rule, limit_after=2), config=TRIAL)
    report = rig.curator.curate([make_episode(f"ep-{i}") for i in range(6)])
    assert report.counts() == {"KEPT": 2, "REJECTED_LOCAL": 0, "REJECTED_LIVE": 0, "HELD": 4}
    assert len(rig.server.requests) == 3
    assert rig.sink.kept == ["ep-0", "ep-1"]
    assert report.to_dict()["kept_with_trial_receipts"] == 2


def test_an_unavailable_service_stops_the_run_and_never_keeps(tmp_path: Path) -> None:
    error = httpx.ConnectError(f"refused; Authorization: Bearer {FAKE_API_KEY}")
    rig = build_rig(tmp_path, server=FakeRamenServer(fail_with=error))
    report = rig.curator.curate([make_episode("ep-1"), make_episode("ep-2")])
    assert statuses(report) == {"ep-1": "HELD", "ep-2": "HELD"} and report.verdicts[0].codes == (
        "HOLD_UNAVAILABLE",
    )
    assert len(rig.server.requests) == 1 and rig.sink.kept == []
    assert FAKE_API_KEY not in json.dumps([v.to_dict() for v in report.verdicts])


def test_a_trial_body_over_the_limit_is_held_with_no_request_and_keyed_mode_has_no_cap(
    tmp_path: Path,
) -> None:
    big = make_episode("ep-1", text={"task": "word " * 450})  # about 2.2 KB of text
    limits = EpisodeLimits(max_text_bytes=10_000)
    trial = build_rig(tmp_path / "trial", config=TRIAL, limits=limits)
    held = trial.curator.curate([big, make_episode("ep-2")])
    assert statuses(held) == {"ep-1": "HELD", "ep-2": "KEPT"}
    assert held.verdicts[0].codes == ("TRIAL_BODY_TOO_LARGE",) and len(trial.server.requests) == 1
    keyed = build_rig(tmp_path / "keyed", limits=limits)
    assert statuses(keyed.curator.curate([big])) == {"ep-1": "KEPT"}


def test_the_live_request_budget_holds_the_rest(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    report = rig.curator.curate([make_episode(f"ep-{i}") for i in range(4)], max_live=2)
    assert report.counts()["KEPT"] == 2 and report.counts()["HELD"] == 2
    assert report.verdicts[2].codes == ("BUDGET_REACHED",) and len(rig.server.requests) == 2


def test_local_mode_screens_locally_and_holds_every_survivor(tmp_path: Path) -> None:
    sink = RecordingKeepSink()
    gate = RoboticsGate(
        {"screen_training_episode": make_keep_tool(sink)},
        config=GateConfig(mode="local"),
        policy=episode_policy(BUNDLE),
    )
    curator = TrajectoryCurator(GateEpisodeEvaluator(gate), LIMITS, journal_path=tmp_path / "c.jsonl")
    report = curator.curate([make_episode("ep-1"), make_episode("ep-2", text={})])
    assert statuses(report) == {"ep-1": "HELD", "ep-2": "REJECTED_LOCAL"}
    assert report.verdicts[0].codes == ("NOT_EVALUATED",) and report.live_requests == 0 and sink.kept == []
    none = TrajectoryCurator(None, LIMITS).curate([make_episode("ep-1")])
    assert none.verdicts[0].status is STATUS.HELD and none.mode == "local" and none.evaluator == "none"


def test_a_receipt_signed_by_another_key_is_held_not_kept(tmp_path: Path) -> None:
    def tamper(data: dict[str, Any]) -> None:
        canonical = data["receipt"]["canonical_payload"].encode("utf-8")
        data["receipt"]["signature"] = base64.urlsafe_b64encode(OTHER_KEY.sign(canonical)).decode()

    rig = build_rig(tmp_path, server=FakeRamenServer(decide=decide_by_rule, tamper=tamper))
    report = rig.curator.curate([make_episode("ep-1")])
    assert report.verdicts[0].status is STATUS.HELD and rig.sink.kept == []


def test_an_allow_without_a_verified_receipt_is_held_whatever_the_backend_says(tmp_path: Path) -> None:
    class Lenient:
        kind = "lenient"
        mode = "keyed"
        bundle_ids = (BUNDLE,)

        def evaluate(self, episodes: Any, on_result: Any, *, max_live: int | None = None) -> int:
            for episode in episodes:
                on_result(episode, EpisodeEvaluation("allowed", receipt_verified=False, receipt_id="r-1"))
            return len(episodes)

    report = TrajectoryCurator(Lenient(), LIMITS, journal_path=tmp_path / "c.jsonl").curate(
        [make_episode("ep-1")]
    )
    verdict = report.verdicts[0]
    assert (
        verdict.status is STATUS.HELD
        and verdict.codes == ("RECEIPT_UNVERIFIED",)
        and not verdict.receipt_verified
    )
    assert report.kept_ids == ()


def test_an_evaluator_that_skips_an_episode_never_keeps_it() -> None:
    class Silent:
        kind = "silent"
        mode = "keyed"
        bundle_ids = (BUNDLE,)

        def evaluate(self, episodes: Any, on_result: Any, *, max_live: int | None = None) -> int:
            return 0

    report = TrajectoryCurator(Silent(), LIMITS).curate([make_episode("ep-1")])
    assert report.verdicts[0].status is STATUS.HELD and report.verdicts[0].codes == ("NOT_EVALUATED",)


def test_the_gate_must_register_the_episode_tool() -> None:
    server = FakeRamenServer()
    gate = RoboticsGate(
        {"dispatch_mission_plan": make_upload_tool(RecordingUploader())},
        config=KEYED,
        client=server.keyed_client(),
        policy=mission_policy(BUNDLE),
    )
    with pytest.raises(ValueError, match="screen_training_episode"):
        GateEpisodeEvaluator(gate)


def test_the_report_serializes(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    report = rig.curator.curate([make_episode("ep-1"), make_episode("ep-2", text={})])
    data = report.to_dict()
    assert data["episodes"] == 2 and data["counts"]["KEPT"] == 1 and data["live_requests"] == 1
    json.dumps(data)
    assert report.verdicts[0].to_dict()["status"] == "KEPT" and isinstance(rig.curator.gate, RoboticsGate)


def test_an_episode_object_is_not_modified() -> None:
    episode = make_episode("ep-1")
    assert isinstance(episode, Episode)
    with pytest.raises(AttributeError):
        episode.episode_id = "other"  # type: ignore[misc]
