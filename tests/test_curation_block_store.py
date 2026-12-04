"""The curator reuses the gate's opt-in block store: local rejections and verified live blocks."""

from __future__ import annotations

from pathlib import Path

import pytest

from ramen_robotics.mission_and_data import EPISODE_TOOL_NAME, EpisodeEvaluation, TrajectoryCurator
from tests.fakes_episodes import BUNDLE, LIMITS, UNSAFE, build_rig, make_episode
from tests.test_block_store import make_store, rows


def test_content_derived_rejections_and_live_blocks_are_recorded(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    rig = build_rig(tmp_path, store=store)
    fast = ((0.0, 0.0, 0.0), (9.0, 0.0, 0.0))
    rig.curator.curate(
        [
            make_episode("ep-1"),
            make_episode("ep-2", path=fast, dt_s=1.0),
            make_episode("ep-3", text={"task": f"do it {UNSAFE}"}),
            make_episode("ep-4", text={"task": " "}),  # an operational rejection: not recorded
        ]
    )
    stored = rows(store, tmp_path)
    assert {row["layer"] for row in stored} == {1, 2} and len(stored) == 2
    assert all(row["tool_name"] == EPISODE_TOOL_NAME for row in stored)
    layer_one = next(row for row in stored if row["layer"] == 1)
    assert (
        "SPEED_EXCEEDED" in layer_one["scrubbed_evaluated_text"]
        and "ep-2" in layer_one["scrubbed_evaluated_text"]
    )


def test_a_curator_without_a_store_records_nothing_and_still_rejects(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    assert rig.gate.block_store is None
    report = rig.curator.curate([make_episode("ep-1", path=((0.0, 0.0, 0.0), (9.0, 0.0, 0.0)), dt_s=1.0)])
    assert report.verdicts[0].status.value == "REJECTED_LOCAL"


def test_a_backend_that_cannot_record_blocks_refuses_a_gate_with_a_store(tmp_path: Path) -> None:
    class Other:
        kind = "other"
        mode = "keyed"
        bundle_ids = (BUNDLE,)

        def evaluate(self, episodes: object, on_result: object, *, max_live: int | None = None) -> int:
            return 0

    store = make_store(tmp_path)
    rig = build_rig(tmp_path, store=store)
    with pytest.raises(ValueError, match="block store"):
        TrajectoryCurator(Other(), LIMITS, gate=rig.gate)
    assert EpisodeEvaluation("held").status == "held"
