"""DayOneEvaluator: one attempt per task and partition, cold against seeded, lessons applied by path."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from ramen_robotics.accelerator_kit import (
    DayOneEvaluator,
    KitBuilder,
    UnseenTask,
    default_adapt,
    format_scorecard,
)
from tests.fakes_memory import FakeMemoryServer
from tests.kit_support import Rig, arguments, decide, seed, unseen


def seeded_rig(server: FakeMemoryServer | None = None, **seed_kwargs: Any) -> Rig:
    rig = Rig(server)
    KitBuilder(rig.channel(), rig.memory, sub_tenant_id="seeded").build(
        [seed("s1", **seed_kwargs), seed("s2")]
    )
    return rig


def evaluator(rig: Rig, **options: Any) -> DayOneEvaluator:
    return DayOneEvaluator(
        rig.channel(),
        rig.channel(),
        rig.memory,
        cold_sub_tenant_id="cold",
        seeded_sub_tenant_id="seeded",
        budget=rig.budget,
        **options,
    )


def test_cold_blocks_and_seeded_releases_on_the_first_attempt() -> None:
    rig = seeded_rig()
    rig.host.released.clear()
    card = evaluator(rig).run([unseen("u1"), unseen("u2")])
    assert card.passed and card.tasks == 2 and card.halted is None
    assert (card.cold_released, card.seeded_recalled, card.seeded_released) == (0, 2, 2)
    first = card.results[0]
    assert first.cold.outcome == "BLOCKED" and not first.cold.recalled
    assert first.seeded.outcome == "RELEASED" and first.seeded.receipt_verified
    assert first.seeded.tier == "semantic" and first.seeded.score is not None and first.seeded.score >= 0.75
    assert first.seeded.applied_paths == ("/mode",)
    assert first.cold.dispatch_ms >= 0 and first.seeded.recall_ms >= 0
    assert "u1" in format_scorecard(card) and "seeded released on attempt 1: 2/2" in format_scorecard(card)


def test_the_lesson_keeps_the_tasks_own_identifiers_and_values() -> None:
    rig = seeded_rig()
    rig.host.released.clear()
    evaluator(rig).run([unseen("u1")])
    assert rig.host.released == [{"job_id": "job-u1", "mode": "safe", "limits": {"high": 9, "low": 3}}]


def test_each_partition_gets_exactly_one_dispatch_per_task() -> None:
    rig = seeded_rig()
    before = rig.budget.counts["evaluate"]
    evaluator(rig).run([unseen("u1")])
    assert rig.budget.counts["evaluate"] - before == 2
    assert rig.budget.counts["recall"] == 2


def test_a_recall_miss_dispatches_nothing_in_the_seeded_arm_and_halts() -> None:
    rig = seeded_rig()
    rig.host.released.clear()
    off_topic = unseen(
        "u1", task_description="Unrelated wording that shares nothing with any stored lesson here"
    )
    card = evaluator(rig).run([off_topic, unseen("u2")])
    assert card.halted is not None and card.tasks == 1 and not card.passed
    assert card.results[0].seeded.outcome == "NO_RECALL"
    assert rig.host.released == []  # no naive fallback in the seeded arm, and cold was blocked


def test_a_score_below_the_floor_is_not_applied() -> None:
    rig = seeded_rig(FakeMemoryServer(decide=decide, semantic_min=0.3))
    rig.host.released.clear()
    near = unseen("u1", task_description="Apply the standard setting to some other queued job entirely")
    card = evaluator(rig, min_score=0.9).run([near])
    arm = card.results[0].seeded
    assert arm.outcome == "LOW_SCORE" and arm.recalled and arm.score is not None and arm.score < 0.9
    assert rig.host.released == []


def test_an_adapter_that_changes_other_paths_is_rejected_before_dispatch() -> None:
    rig = seeded_rig()
    rig.host.released.clear()

    def reckless(task: UnseenTask, lesson: Mapping[str, Any]) -> Mapping[str, Any]:
        return {**default_adapt(task, lesson), "job_id": "someone-else"}

    card = evaluator(rig, adapt=reckless).run([unseen("u1")])
    assert card.results[0].seeded.outcome == "ADAPT_REJECTED"
    assert "/job_id" in (card.results[0].seeded.reason or "")
    assert rig.host.released == []


def test_an_adapter_that_raises_is_reported_without_a_dispatch() -> None:
    rig = seeded_rig()

    def broken(task: UnseenTask, lesson: Mapping[str, Any]) -> Mapping[str, Any]:
        raise RuntimeError("boom")

    card = evaluator(rig, adapt=broken).run([unseen("u1")])
    assert card.results[0].seeded.outcome == "ADAPT_FAILED"
    assert card.results[0].seeded.reason == "RuntimeError"


def test_a_cold_task_the_service_allows_is_an_unexpected_result() -> None:
    rig = seeded_rig()
    safe_already = unseen("u1", arguments=arguments("job-u1", "safe", high=9, low=3))
    card = evaluator(rig).run([safe_already, unseen("u2")])
    assert card.tasks == 1 and card.cold_released == 1 and card.halted is not None


def test_halting_can_be_turned_off_to_score_every_task() -> None:
    rig = seeded_rig()
    off_topic = unseen(
        "u1", task_description="Unrelated wording that shares nothing with any stored lesson here"
    )
    card = evaluator(rig, halt_on_unexpected=False).run([off_topic, unseen("u2")])
    assert card.tasks == 2 and card.halted is None and not card.passed


def test_the_budget_stops_the_run_and_keeps_finished_tasks() -> None:
    rig = seeded_rig()
    rig.budget.max_calls = rig.budget.used + 4 + rig.budget.reserve  # task one only
    card = evaluator(rig).run([unseen("u1"), unseen("u2")])
    assert card.tasks == 1 and card.halted is not None and "cap" in card.halted
    assert card.calls["recall"] == 2


def test_evaluator_input_rules() -> None:
    rig = Rig()
    with pytest.raises(ValueError, match="differ"):
        DayOneEvaluator(
            rig.channel(), rig.channel(), rig.memory, cold_sub_tenant_id="a", seeded_sub_tenant_id="a"
        )
    with pytest.raises(ValueError, match="min_score"):
        evaluator(rig, min_score=0.0)
