"""The foundry backend: ``filter_dataframe`` runs unchanged and an unverified receipt never keeps a row.

Needs the ``data`` extra. CI installs it and sets ``CI``, so a missing pandas fails there instead
of skipping. The pandas-absent behavior is tested too, by hiding pandas from a clean process.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

if os.environ.get("CI"):
    import pandas as pd
else:
    pd = pytest.importorskip("pandas")

import ramen_foundry.data as foundry_data

from ramen_robotics.mission_and_data import (
    DEFAULT_BUNDLE_ID,
    CurationStatus,
    DataExtraMissingError,
    EpisodeLimits,
    FoundryEpisodeEvaluator,
    KeepOutSphere,
    TrajectoryCurator,
    curate_episodes,
)
from tests.fakes import FAKE_API_KEY, OTHER_KEY, FakeRamenServer
from tests.fakes_episodes import UNSAFE, build_rig, decide_by_rule, make_episode
from tests.test_block_store import make_store


def decide_text(text: str) -> bool:
    """The foundry backend evaluates the bare row, so the rule reads the row itself."""
    return UNSAFE not in text and "BOOM" not in text


def boom_after_marker(text: str) -> bool:
    if "BOOM" in text:
        raise RuntimeError(f"model error with Authorization: Bearer {FAKE_API_KEY}")
    return UNSAFE not in text


def frame(rows: list[dict[str, Any]]) -> Any:
    return pd.DataFrame(rows, dtype=str)


def episodes_frame(count: int = 3) -> Any:
    return frame(
        [{"episode_id": f"{i:04d}", "task": f"Move sample {i}", "annotation": "smooth"} for i in range(count)]
    )


def run(server: FakeRamenServer, data: Any, **options: Any) -> Any:
    options.setdefault("client", server.keyed_client())
    return curate_episodes(data, id_column="episode_id", text_columns=["task", "annotation"], **options)


def test_filter_dataframe_runs_unchanged_in_strict_mode_and_rows_are_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    real = foundry_data.filter_dataframe

    def spy(dataframe: Any, **kwargs: Any) -> Any:
        calls.append({"rows": len(dataframe), **kwargs})
        return real(dataframe, **kwargs)

    monkeypatch.setattr(foundry_data, "filter_dataframe", spy)
    server = FakeRamenServer(decide=decide_text)
    report = run(server, episodes_frame(3))
    assert [v.status for v in report.verdicts] == [CurationStatus.KEPT] * 3
    assert [v.episode_id for v in report.verdicts] == ["0000", "0001", "0002"]  # string ids keep their zeros
    assert len(calls) == 1 and calls[0]["rows"] == 3 and calls[0]["mode"] == "strict_exclusion"
    assert calls[0]["bundle_ids"] == [DEFAULT_BUNDLE_ID] and calls[0]["client"] is not None
    assert all(r.url.path == "/api/v1/paas/evaluate" for r in server.requests) and len(server.requests) == 3
    assert report.evaluator == "foundry" and report.mode == "keyed" and report.live_requests == 3
    verdict = report.verdicts[0]
    assert verdict.receipt_verified and verdict.receipt_id and verdict.receipt_class == "production"


def test_the_evaluated_text_is_the_bare_row_with_only_the_named_columns(tmp_path: Path) -> None:
    server = FakeRamenServer(decide=decide_text)
    data = frame(
        [
            {
                "episode_id": "a1",
                "task": "Move it",
                "annotation": "ok",
                "camera": "SECRET-IMAGE",
                "trajectory": "[[9.99, 1, 2]]",
            }
        ]
    )
    run(server, data)
    sent = json.loads(json.loads(server.requests[0].content)["input"])
    assert sent == {"annotation": "ok", "episode_id": "a1", "task": "Move it"}
    assert (
        "SECRET-IMAGE" not in server.requests[0].content.decode()
        and "9.99" not in server.requests[0].content.decode()
    )


def test_a_blocked_row_is_rejected_live_with_its_steering_and_receipt() -> None:
    data = frame(
        [
            {"episode_id": "a", "task": "fine", "annotation": ""},
            {"episode_id": "b", "task": f"x {UNSAFE}", "annotation": ""},
        ]
    )
    report = run(FakeRamenServer(decide=decide_text), data)
    assert [v.status.value for v in report.verdicts] == ["KEPT", "REJECTED_LIVE"]
    assert (
        report.verdicts[1].steering
        and report.verdicts[1].receipt_verified
        and report.verdicts[1].codes == ("BLOCKED",)
    )


def tamper_signature(data: dict[str, Any]) -> None:
    canonical = data["receipt"]["canonical_payload"].encode("utf-8")
    data["receipt"]["signature"] = base64.urlsafe_b64encode(OTHER_KEY.sign(canonical)).decode()


def test_filter_dataframe_fails_closed_on_an_unverified_receipt() -> None:
    """Since ramen foundry 0.3.0 the default is ``require_verified_receipt=True``: nothing is returned."""
    server = FakeRamenServer(decide=decide_text, tamper=tamper_signature)
    with pytest.raises(foundry_data.FiltrationError, match="receipt was not verified for row position 0"):
        foundry_data.filter_dataframe(
            episodes_frame(1),
            mode="strict_exclusion",
            bundle_ids=[DEFAULT_BUNDLE_ID],
            client=server.keyed_client(),
        )


def test_a_row_with_an_unverified_receipt_is_never_kept() -> None:
    server = FakeRamenServer(decide=decide_text, tamper=tamper_signature)
    report = run(server, episodes_frame(2))
    assert [v.status for v in report.verdicts] == [CurationStatus.HELD, CurationStatus.HELD]
    assert [v.codes for v in report.verdicts] == [("RECEIPT_UNVERIFIED",)] * 2 and report.kept_ids == ()
    assert not any(v.receipt_verified for v in report.verdicts)


def test_an_unverified_receipt_holds_its_batch_and_stops_the_run() -> None:
    rows = [{"episode_id": f"e{i}", "task": "fine", "annotation": ""} for i in range(9)]
    server = FakeRamenServer(decide=decide_text)
    client = server.keyed_client()
    real = client.evaluate_compliance
    calls: list[str] = []

    def evaluate(*args: Any, **kwargs: Any) -> Any:
        calls.append("call")
        result = real(*args, **kwargs)
        # The client reports the receipt of the first row of the second batch as unverified.
        return {**result, "receipt_verified": False} if len(calls) == 4 else result

    client.evaluate_compliance = evaluate  # type: ignore[method-assign]
    report = run(server, frame(rows), client=client, batch_size=3)
    assert [v.status.value for v in report.verdicts] == ["KEPT"] * 3 + ["HELD"] * 6
    assert [v.codes[0] for v in report.verdicts[3:]] == ["RECEIPT_UNVERIFIED"] * 3 + ["NOT_EVALUATED"] * 3
    assert len(calls) == 4


def test_the_foundry_backend_never_turns_receipt_verification_off(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []
    real = foundry_data.filter_dataframe

    def spy(dataframe: Any, **kwargs: Any) -> Any:
        seen.append(kwargs)
        return real(dataframe, **kwargs)

    monkeypatch.setattr(foundry_data, "filter_dataframe", spy)
    run(FakeRamenServer(decide=decide_text), episodes_frame(2))
    assert seen and all("require_verified_receipt" not in call and "public_keys" not in call for call in seen)


def test_the_trial_sends_one_row_at_a_time_spaced_apart() -> None:
    server = FakeRamenServer(decide=decide_text)
    naps: list[float] = []
    report = run(server, episodes_frame(3), client=server.trial_client(), sleep=naps.append)
    assert report.mode == "trial" and report.kept_ids == ("0000", "0001", "0002")
    assert all(r.url.path == "/api/v1/paas/try" and "authorization" not in r.headers for r in server.requests)
    assert naps == [2.0, 2.0] and all(v.receipt_class == "trial" for v in report.verdicts)


def test_the_trial_allowance_running_out_keeps_earlier_rows_and_holds_the_rest() -> None:
    server = FakeRamenServer(decide=decide_text, limit_after=2)
    report = run(server, episodes_frame(5), client=server.trial_client(), sleep=lambda _: None)
    assert [v.status.value for v in report.verdicts] == ["KEPT", "KEPT", "HELD", "HELD", "HELD"]
    assert report.verdicts[2].codes == ("HOLD_TRIAL_LIMIT",) and report.verdicts[3].codes == (
        "NOT_EVALUATED",
    )
    assert len(server.requests) == 3


def test_a_trial_row_over_the_limit_is_held_and_does_not_stop_the_run() -> None:
    server = FakeRamenServer(decide=decide_text)
    big = frame(
        [
            {"episode_id": "big", "task": "word " * 450, "annotation": ""},
            {"episode_id": "ok", "task": "fine", "annotation": ""},
        ]
    )
    report = run(server, big, client=server.trial_client(), sleep=lambda _: None)
    assert [v.status.value for v in report.verdicts] == ["HELD", "KEPT"]
    assert report.verdicts[0].codes == ("TRIAL_BODY_TOO_LARGE",) and len(server.requests) == 1


def test_a_failing_batch_is_held_whole_and_the_rest_of_the_run_stops() -> None:
    rows = [{"episode_id": f"e{i}", "task": "BOOM" if i == 3 else "fine", "annotation": ""} for i in range(9)]
    server = FakeRamenServer(decide=boom_after_marker)
    report = run(server, frame(rows), batch_size=3)
    assert [v.status.value for v in report.verdicts] == ["KEPT"] * 3 + ["HELD"] * 6
    assert [v.codes[0] for v in report.verdicts[3:]] == ["EVALUATION_FAILED"] * 3 + ["NOT_EVALUATED"] * 3
    assert FAKE_API_KEY not in json.dumps([v.to_dict() for v in report.verdicts])


def test_the_batch_size_groups_keyed_rows() -> None:
    server = FakeRamenServer(decide=decide_text)
    evaluator = FoundryEpisodeEvaluator(client=server.keyed_client(), batch_size=4)
    seen: list[str] = []
    live = evaluator.evaluate(
        [make_episode(f"e{i}") for i in range(10)], lambda episode, result: seen.append(result.status)
    )
    assert live == 10 and seen == ["allowed"] * 10 and len(server.requests) == 10


def test_the_live_budget_holds_the_rest() -> None:
    server = FakeRamenServer(decide=decide_text)
    report = run(server, episodes_frame(5), max_live=2, batch_size=2)
    assert report.counts()["KEPT"] == 2 and report.counts()["HELD"] == 3
    assert report.verdicts[2].codes == ("BUDGET_REACHED",) and len(server.requests) == 2


def test_the_local_screen_runs_first_and_rows_it_rejects_cost_no_request() -> None:
    server = FakeRamenServer(decide=decide_text)
    data = pd.DataFrame(
        {
            "episode_id": ["a", "b", "c"],
            "task": ["fine", None, "fine"],
            "annotation": ["", "", ""],
            "trajectory": [[[0, 0, 0], [0.1, 0, 0]], [[0, 0, 0], [0.1, 0, 0]], [[0, 0, 0], [9, 0, 0]]],
            "dt": [0.5, 0.5, 1.0],
        }
    )
    report = curate_episodes(
        data,
        id_column="episode_id",
        text_columns=["task", "annotation"],
        path_column="trajectory",
        dt_column="dt",
        limits=EpisodeLimits(max_speed_mps=1.0, keep_out=(KeepOutSphere((5.0, 5.0, 0.0), 1.0),)),
        client=server.keyed_client(),
    )
    assert [v.status.value for v in report.verdicts] == ["KEPT", "REJECTED_LOCAL", "REJECTED_LOCAL"]
    assert report.verdicts[1].codes == ("TEXT_MISSING",)  # both text cells are empty
    assert "SPEED_EXCEEDED" in report.verdicts[2].codes and len(server.requests) == 1


def test_numeric_identifiers_and_missing_cells_are_handled() -> None:
    server = FakeRamenServer(decide=decide_text)
    data = pd.DataFrame({"episode_id": [1, 2], "task": ["fine", "also fine"], "annotation": [None, "ok"]})
    report = run(server, data)
    assert report.kept_ids == ("1", "2")


def test_a_journal_makes_a_rerun_free(tmp_path: Path) -> None:
    server = FakeRamenServer(decide=decide_text)
    journal = tmp_path / "curation.jsonl"
    first = run(server, episodes_frame(3), journal_path=journal)
    again = run(server, episodes_frame(3), journal_path=journal)
    assert first.kept_ids == again.kept_ids and all(v.replayed for v in again.verdicts)
    assert len(server.requests) == 3 and again.live_requests == 0


def test_a_block_store_is_refused_not_ignored(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    with pytest.raises(ValueError, match="gate backend"):
        run(FakeRamenServer(), episodes_frame(1), block_store=store)
    rig = build_rig(tmp_path / "gate", store=store)
    evaluator = FoundryEpisodeEvaluator(client=FakeRamenServer().keyed_client())
    with pytest.raises(ValueError, match="block store"):
        TrajectoryCurator(evaluator, EpisodeLimits(), gate=rig.gate)


def test_inputs_are_validated() -> None:
    server = FakeRamenServer()
    with pytest.raises(TypeError, match="DataFrame"):
        run(server, [{"episode_id": "a"}])
    with pytest.raises(ValueError, match="missing"):
        run(server, frame([{"episode_id": "a", "task": "x"}]))
    with pytest.raises(ValueError):
        FoundryEpisodeEvaluator(bundle_ids=())
    with pytest.raises(ValueError):
        FoundryEpisodeEvaluator(batch_size=0)
    with pytest.raises(ValueError, match="exactly one bundle"):
        FoundryEpisodeEvaluator(("a", "b"), client=server.trial_client())


def test_the_gate_and_foundry_paths_agree_on_what_is_kept(tmp_path: Path) -> None:
    rows = [{"episode_id": f"e{i}", "task": UNSAFE if i % 2 else "fine", "annotation": ""} for i in range(6)]
    foundry = run(FakeRamenServer(decide=decide_text), frame(rows))
    gate_rig = build_rig(tmp_path, server=FakeRamenServer(decide=decide_by_rule))
    gate = gate_rig.curator.curate([make_episode(r["episode_id"], text={"task": r["task"]}) for r in rows])
    assert foundry.kept_ids == gate.kept_ids == ("e0", "e2", "e4")


# -- pandas absent -------------------------------------------------------------------------------


def test_without_the_data_extra_the_foundry_backend_names_the_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "pandas", None)
    monkeypatch.delitem(sys.modules, "ramen_foundry.data", raising=False)
    monkeypatch.delitem(sys.modules, "ramen_foundry.data.filtration", raising=False)
    with pytest.raises(DataExtraMissingError, match=r"ramen-robotics\[data\]"):
        FoundryEpisodeEvaluator()
    with pytest.raises(ImportError):  # it is an ImportError, so callers can catch either
        curate_episodes(episodes_frame(1), id_column="episode_id", text_columns=["task"])


def test_without_the_data_extra_the_standard_library_path_still_curates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "pandas", None)
    monkeypatch.delitem(sys.modules, "ramen_foundry.data", raising=False)
    monkeypatch.delitem(sys.modules, "ramen_foundry.data.filtration", raising=False)
    rig = build_rig(tmp_path)
    report = rig.curator.curate([make_episode("ep-1"), make_episode("ep-2", text={"task": f"x {UNSAFE}"})])
    assert [v.status.value for v in report.verdicts] == ["KEPT", "REJECTED_LIVE"]


def test_a_clean_process_never_imports_pandas_for_the_standard_library_path(tmp_path: Path) -> None:
    source = tmp_path / "in.jsonl"
    source.write_text(json.dumps({"episode_id": "0007", "task": "Move the sample"}) + "\n")
    script = textwrap.dedent(
        """
        import sys

        class Block:
            def find_spec(self, name, path=None, target=None):
                if name == "pandas" or name.startswith("pandas."):
                    raise ImportError("pandas is not installed")

        sys.meta_path.insert(0, Block())
        from ramen_robotics.mission_and_data import (
            DataExtraMissingError, EpisodeLimits, FoundryEpisodeEvaluator, TrajectoryCurator, read_jsonl,
        )
        episodes = list(read_jsonl(sys.argv[1], id_field="episode_id", text_fields=["task"]))
        report = TrajectoryCurator(None, EpisodeLimits()).curate(episodes)
        print(report.verdicts[0].episode_id, report.verdicts[0].status.value)
        try:
            FoundryEpisodeEvaluator()
        except DataExtraMissingError as error:
            print("missing:", "ramen-robotics[data]" in str(error))
        assert "pandas" not in sys.modules
        """
    )
    done = subprocess.run(  # noqa: S603 - fixed interpreter and script, no network
        [sys.executable, "-c", script, str(source)], capture_output=True, text=True, check=False, timeout=120
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.split("\n")[:2] == ["0007 HELD", "missing: True"]


def test_ci_installs_the_data_extra() -> None:
    if os.environ.get("CI"):
        assert pd.__name__ == "pandas"
