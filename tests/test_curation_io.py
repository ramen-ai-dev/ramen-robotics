"""Reading JSONL and CSV episodes and writing the curated dataset and the manifest (offline)."""

from __future__ import annotations

import csv
import json
import stat
import sys
from pathlib import Path

import pytest

from ramen_robotics.mission_and_data import (
    read_csv,
    read_jsonl,
    write_curated,
    write_manifest,
    write_summary,
)
from tests.fakes_episodes import LIMITS, UNSAFE, build_rig

POSIX = sys.platform != "win32"
FIELDS = {
    "id_field": "episode_id",
    "text_fields": ["task", "notes"],
    "path_field": "trajectory",
    "dt_field": "dt",
}


def write_jsonl(path: Path, rows: list[object], *, raw: list[str] | None = None) -> Path:
    lines = [json.dumps(row) for row in rows] + (raw or [])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def sample_rows() -> list[dict[str, object]]:
    slow = [[0.0, 0.0, 0.0], [0.1, 0.0, 0.0], [0.2, 0.0, 0.0]]
    fast = [[0.0, 0.0, 0.0], [9.0, 0.0, 0.0]]
    return [
        {
            "episode_id": "0007",
            "task": "Move the sample",
            "notes": ["first note", "second note"],
            "trajectory": slow,
            "dt": 0.5,
            "scene": "A",
        },
        {"episode_id": "0008", "task": "Move quickly", "trajectory": fast, "dt": 1.0, "scene": "A"},
        {"episode_id": "0009", "task": f"Do it {UNSAFE}", "trajectory": slow, "dt": 0.5, "scene": "B"},
        {"episode_id": 10, "task": "Integer identifier", "trajectory": slow, "dt": 0.5, "scene": "B"},
    ]


def test_jsonl_text_lists_are_joined_and_identifiers_become_strings(tmp_path: Path) -> None:
    episodes = list(read_jsonl(write_jsonl(tmp_path / "in.jsonl", sample_rows()), **FIELDS))
    assert [e.episode_id for e in episodes] == ["0007", "0008", "0009", "10"]
    assert episodes[0].text == {"task": "Move the sample", "notes": "first note\nsecond note"}
    assert episodes[0].path[1] == (0.1, 0.0, 0.0) and episodes[0].dt_s == 0.5
    assert episodes[0].row["scene"] == "A" and episodes[0].problem is None


def test_a_line_that_cannot_be_read_becomes_a_rejectable_episode(tmp_path: Path) -> None:
    rows: list[object] = [{"episode_id": "ep-1", "task": "ok"}, ["not", "an", "object"], {"task": "no id"}]
    path = write_jsonl(tmp_path / "in.jsonl", rows, raw=["{broken", "", '{"episode_id": "ep-2", "task": 5}'])
    episodes = list(read_jsonl(path, **FIELDS))
    assert [e.episode_id for e in episodes] == ["ep-1", "line-2", "row-3", "line-4", "ep-2"]
    assert [e.problem is None for e in episodes] == [True, False, False, False, False]
    assert "task" in (episodes[4].problem or "") and "5" not in (episodes[4].problem or "")


def test_a_bad_path_or_time_step_is_reported_by_field_name(tmp_path: Path) -> None:
    rows = [
        {"episode_id": "a", "task": "x", "trajectory": "oops", "dt": 0.5},
        {"episode_id": "b", "task": "x", "trajectory": [[1, 2, "three"]], "dt": 0.5},
        {"episode_id": "c", "task": "x", "trajectory": [[1, 2]], "dt": "slow"},
        {"episode_id": "d", "task": "x", "trajectory": [[1, 2]], "dt": "0.25"},
    ]
    episodes = list(read_jsonl(write_jsonl(tmp_path / "in.jsonl", rows), **FIELDS))
    assert [(e.problem or "").split(": ")[-1] for e in episodes[:3]] == [
        "trajectory (list of [x, y, z] samples)",
        "trajectory (list of [x, y, z] samples)",
        "dt (number)",
    ]
    assert episodes[3].problem is None and episodes[3].path == ((1.0, 2.0, 0.0),) and episodes[3].dt_s == 0.25


def write_sample_csv(path: Path) -> Path:
    rows = sample_rows()
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["episode_id", "task", "notes", "trajectory", "dt", "scene"])
        for row in rows:
            writer.writerow(
                [row["episode_id"], row["task"], "", json.dumps(row["trajectory"]), row["dt"], row["scene"]]
            )
    return path


def test_csv_identifiers_keep_their_leading_zeros(tmp_path: Path) -> None:
    episodes = list(read_csv(write_sample_csv(tmp_path / "in.csv"), **FIELDS))
    assert [e.episode_id for e in episodes] == ["0007", "0008", "0009", "10"]
    assert episodes[0].text == {"task": "Move the sample"} and episodes[0].row["episode_id"] == "0007"
    assert episodes[0].path[2] == (0.2, 0.0, 0.0) and episodes[0].dt_s == 0.5


def test_end_to_end_jsonl_writes_the_curated_rows_unchanged_and_a_manifest(tmp_path: Path) -> None:
    source = write_jsonl(tmp_path / "in.jsonl", sample_rows())
    episodes = list(read_jsonl(source, **FIELDS))
    rig = build_rig(tmp_path)
    report = rig.curator.curate(episodes)
    assert [v.status.value for v in report.verdicts] == ["KEPT", "REJECTED_LOCAL", "REJECTED_LIVE", "KEPT"]
    curated = tmp_path / "out" / "curated.jsonl"
    assert write_curated(curated, report, episodes, fmt="jsonl") == 2
    kept_rows = [json.loads(line) for line in curated.read_text().splitlines()]
    assert kept_rows == [sample_rows()[0], sample_rows()[3]]  # arrays, ints and extra columns preserved
    manifest = tmp_path / "out" / "rejected.jsonl"
    assert write_manifest(manifest, report) == 2
    lines = [json.loads(line) for line in manifest.read_text().splitlines()]
    assert [(m["episode_id"], m["status"]) for m in lines] == [
        ("0008", "REJECTED_LOCAL"),
        ("0009", "REJECTED_LIVE"),
    ]
    assert "SPEED_EXCEEDED" in lines[0]["codes"] and lines[1]["steering"] and lines[1]["receipt_id"]
    assert all(m["text_sha256"] and "task" not in m for m in lines)
    write_summary(tmp_path / "out" / "summary.json", report)
    summary = json.loads((tmp_path / "out" / "summary.json").read_text())
    assert summary["counts"]["KEPT"] == 2 and summary["live_requests"] == 3 and summary["bundle_ids"]


def test_end_to_end_csv_keeps_string_identifiers(tmp_path: Path) -> None:
    episodes = list(read_csv(write_sample_csv(tmp_path / "in.csv"), **FIELDS))
    report = build_rig(tmp_path).curator.curate(episodes)
    curated = tmp_path / "curated.csv"
    assert write_curated(curated, report, episodes, fmt="csv") == 2
    with open(curated, encoding="utf-8", newline="") as handle:
        out = list(csv.DictReader(handle))
    assert [row["episode_id"] for row in out] == ["0007", "10"]
    assert json.loads(out[0]["trajectory"]) == sample_rows()[0]["trajectory"] and out[0]["scene"] == "A"
    assert list(out[0]) == ["episode_id", "task", "notes", "trajectory", "dt", "scene"]


def test_a_csv_written_from_json_rows_encodes_arrays_and_missing_cells(tmp_path: Path) -> None:
    episodes = list(read_jsonl(write_jsonl(tmp_path / "in.jsonl", sample_rows()), **FIELDS))
    report = build_rig(tmp_path).curator.curate(episodes)
    write_curated(tmp_path / "curated.csv", report, episodes, fmt="csv")
    with open(tmp_path / "curated.csv", encoding="utf-8", newline="") as handle:
        out = list(csv.DictReader(handle))
    assert json.loads(out[0]["notes"]) == ["first note", "second note"] and out[1]["notes"] == ""


@pytest.mark.skipif(not POSIX, reason="POSIX file modes")
def test_outputs_are_owner_only_and_replaced_atomically(tmp_path: Path) -> None:
    episodes = list(read_jsonl(write_jsonl(tmp_path / "in.jsonl", sample_rows()), **FIELDS))
    report = build_rig(tmp_path).curator.curate(episodes)
    target = tmp_path / "curated.jsonl"
    target.write_text("old content\n")
    write_curated(target, report, episodes, fmt="jsonl")
    assert stat.S_IMODE(target.stat().st_mode) == 0o600 and "old content" not in target.read_text()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".curated")] == []


def test_a_failed_write_leaves_the_destination_untouched(tmp_path: Path) -> None:
    episodes = list(read_jsonl(write_jsonl(tmp_path / "in.jsonl", sample_rows()), **FIELDS))
    report = build_rig(tmp_path).curator.curate(episodes)
    target = tmp_path / "curated.jsonl"
    target.write_text("keep me\n")
    with pytest.raises(ValueError, match="fmt"):
        write_curated(target, report, episodes, fmt="parquet")  # type: ignore[arg-type]
    assert target.read_text() == "keep me\n"


def test_the_limits_in_these_tests_match_the_shared_defaults() -> None:
    assert LIMITS.max_speed_mps == 1.0
