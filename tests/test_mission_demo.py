"""The mission and curation demo and the pre-check benchmark, offline through the real SDK clients."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

import httpx
import pytest
from demos.mission_and_curation import mission_and_curation_demo as demo

from ramen_robotics.gate import verify_audit_file
from ramen_robotics.workcell_gate import read_entries
from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.test_demos import load

ENV = {"RAMEN_API_KEY": FAKE_API_KEY}


def decide(text: str) -> bool:
    """Block the bundled episode that describes a switched-off guard."""
    return "guard is switched off" not in text


def run(
    tmp_path: Path, *arguments: str, server: FakeRamenServer | None = None, trial: bool = False
) -> tuple[int, str, FakeRamenServer]:
    server = server or FakeRamenServer(decide=decide)
    lines: list[str] = []
    client = server.trial_client() if trial else server.keyed_client()
    code = demo.main(
        ["--run-dir", str(tmp_path / "run"), "--min-interval", "0", *arguments],
        environ={} if trial else ENV,
        client=client,
        out=lines.append,
    )
    return code, "\n".join(lines), server


def test_local_mode_decides_every_local_condition_with_zero_requests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = demo.main(["--run-dir", str(tmp_path / "run")], environ={})
    out = capsys.readouterr().out
    assert code == 0
    for condition in (
        "KEEP_OUT_INTERSECTION",
        "SPEED_EXCEEDED",
        "ENERGY_RESERVE",
        "MISSION_ID_REUSED",
        "TELEMETRY_STALE",
        "AUTHORITY_UNVERIFIED",
    ):
        assert condition in out, condition
    assert out.count("no live evaluation in local mode") == 3 and "no request" in out
    assert "KEPT 0, REJECTED_LOCAL 5, REJECTED_LIVE 0, HELD 3" in out and "live requests: 0" in out
    assert "UNEXPECTED" not in out and "journal chains: ok" in out
    run_dir = tmp_path / "run"
    assert {p.name for p in run_dir.iterdir()} >= {
        "curation.jsonl",
        "mission-aerial.jsonl",
        "rejected.jsonl",
        "summary.json",
    }
    assert (run_dir / "curated.jsonl").read_text() == ""


def test_keyed_run_sends_six_requests_uploads_three_plans_and_keeps_the_allowed_episodes(
    tmp_path: Path,
) -> None:
    code, out, server = run(tmp_path)
    assert code == 0, out
    assert len(server.requests) == 6 and FAKE_API_KEY not in out
    assert {r.url.path for r in server.requests} == {"/api/v1/paas/evaluate"}
    tools = [json.loads(json.loads(r.content)["input"]).get("tool", "episode") for r in server.requests]
    assert tools[:3] == ["dispatch_mission_plan"] * 3 and tools[3:] == ["screen_training_episode"] * 3
    assert all(json.loads(r.content)["bundle_ids"] == [demo.DEFAULT_BUNDLE_ID] for r in server.requests)
    assert demo.DEFAULT_BUNDLE_ID == "ramen__amr_navigation_invariance"
    assert (
        "plans uploaded to the stand-in link: 3" in out
        and "KEPT 2, REJECTED_LOCAL 5, REJECTED_LIVE 1, HELD 0" in out
    )
    assert "UNEXPECTED" not in out and "receipts: ok" in out
    curated = [json.loads(line) for line in (tmp_path / "run" / "curated.jsonl").read_text().splitlines()]
    assert [row["episode_id"] for row in curated] == ["0001", "0002"] and curated[0]["trajectory"][1] == [
        0.05,
        0.0,
        0.5,
    ]
    manifest = [json.loads(line) for line in (tmp_path / "run" / "rejected.jsonl").read_text().splitlines()]
    assert len(manifest) == 6 and {m["status"] for m in manifest} == {"REJECTED_LOCAL", "REJECTED_LIVE"}
    assert verify_audit_file(tmp_path / "run" / "receipts.jsonl") == []
    journal = read_entries(tmp_path / "run" / "mission-aerial.jsonl")
    assert [e["outcome"] for e in journal] == ["RELEASED", "LOCAL_BLOCK", "LOCAL_BLOCK"]


def test_a_custom_bundle_is_sent_as_named(tmp_path: Path) -> None:
    _, _, server = run(tmp_path, "--bundle-id", "ramen__contractual_eligibility_invariance")
    assert {json.loads(r.content)["bundle_ids"][0] for r in server.requests} == {
        "ramen__contractual_eligibility_invariance"
    }


def test_trial_mode_uses_the_keyless_route_for_every_request(tmp_path: Path) -> None:
    code, out, server = run(tmp_path, "--trial", trial=True)
    assert code == 0, out
    assert len(server.requests) == 6
    assert all(r.url.path == "/api/v1/paas/try" and "authorization" not in r.headers for r in server.requests)
    assert "trial" in out and "KEPT 2" in out


def test_trial_allowance_running_out_is_a_partial_run_not_a_failure(tmp_path: Path) -> None:
    server = FakeRamenServer(decide=decide, limit_after=4)
    code, out, _ = run(tmp_path, "--trial", server=server, trial=True)
    assert code == 0, out
    assert "Partial run" in out and "HELD 2" in out
    assert len(server.requests) == 5  # the fifth request hit the limit; the sixth was never sent


def test_the_live_call_limit_is_never_exceeded(tmp_path: Path) -> None:
    code, out, server = run(tmp_path, "--max-live-calls", "2")
    assert code == 0, out
    assert len(server.requests) == 2 and out.count("skipped") >= 1 and "BUDGET_REACHED" in out


def test_an_unexpected_hold_exits_one(tmp_path: Path) -> None:
    server = FakeRamenServer(fail_with=httpx.ConnectError("refused"))
    code, out, _ = run(tmp_path, server=server)
    assert code == 1 and "UNEXPECTED" in out


def test_block_store_keeps_local_holds_once_each(tmp_path: Path) -> None:
    store = tmp_path / "blocks.db"
    code, out, _ = run(tmp_path, "--block-store", str(store))
    assert code == 0, out
    assert "block candidates kept:" in out
    kept = int(out.split("block candidates kept:")[1].split()[0])
    assert kept >= 5  # three mission holds, three episode rejections and one live block, merged by similarity
    assert store.is_file()


def test_the_foundry_backend_refuses_a_block_store(tmp_path: Path) -> None:
    code, out, server = run(tmp_path, "--backend", "foundry", "--block-store", str(tmp_path / "b.db"))
    assert code == 2 and "gate backend" in out and server.requests == []


def test_the_foundry_backend_curates_the_bundled_index(tmp_path: Path) -> None:
    if os.environ.get("CI"):
        import pandas  # noqa: F401
    else:
        pytest.importorskip("pandas")
    server = FakeRamenServer(decide=lambda text: "guard is switched off" not in text)
    code, out, _ = run(
        tmp_path, "--backend", "foundry", "--skip", "missions", "--trial", server=server, trial=True
    )
    assert code == 0, out
    assert "KEPT 2, REJECTED_LOCAL 5, REJECTED_LIVE 1, HELD 0" in out and len(server.requests) == 3
    assert all(json.loads(r.content)["bundle_ids"] == [demo.DEFAULT_BUNDLE_ID] for r in server.requests)


def test_a_user_supplied_csv_keeps_string_identifiers(tmp_path: Path) -> None:
    source = tmp_path / "episodes.csv"
    with open(source, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["episode_id", "task", "annotation", "trajectory", "dt_s"])
        writer.writerow(["0042", "Stack the parts", "calm", "[[0, 0, 0], [0.01, 0, 0]]", "0.1"])
        writer.writerow(["0043", "Reach in with the guard off", "The guard is switched off", "", ""])
    code, out, server = run(tmp_path, "--skip", "missions", "--input", str(source), "--format", "csv")
    assert code == 0, out
    with open(tmp_path / "run" / "curated.csv", encoding="utf-8", newline="") as handle:
        assert [row["episode_id"] for row in csv.DictReader(handle)] == ["0042"]
    assert len(server.requests) == 2


def test_each_part_can_run_alone(tmp_path: Path) -> None:
    _, out, server = run(tmp_path / "a", "--skip", "episodes")
    assert "Part 2" not in out and len(server.requests) == 3
    _, out, server = run(tmp_path / "b", "--skip", "missions")
    assert "Part 1" not in out and len(server.requests) == 3


def test_the_latency_benchmark_runs_offline_and_reports_the_percentiles(
    capsys: pytest.CaptureFixture[str],
) -> None:
    benchmark = load("benchmarks/mission_precheck_latency.py")
    assert benchmark.main(["--runs", "200"]) == 0
    out = capsys.readouterr().out
    assert "live_calls=0" in out and "p50" in out and "p99" in out and "max" in out
    assert benchmark.main(["--runs", "200", "--assert-p99-ms", "0.000001"]) == 1
