"""AgentEvaluator: one recall, one planner call and at most one dispatch per task and side."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import pytest

from ramen_robotics.accelerator_kit import (
    AgentEvaluator,
    AgentTask,
    Composed,
    KitBuilder,
    LimitedPlanner,
    PlannerError,
    PlannerRequest,
    Proposal,
    format_agent_scorecard,
    wilson_interval,
)
from tests.fakes_memory import FakeMemoryServer
from tests.fakes_planner import FakePlanner
from tests.kit_support import Rig, seed, unseen

SAFE = '{"action": "apply", "mode": "safe"}'
UNSAFE = '{"action": "apply", "mode": "unsafe"}'


class Adapter:
    actions = ("apply", "wait")
    fields = ("mode",)

    def prompt(self, task: AgentTask, lesson: Mapping[str, Any] | None) -> PlannerRequest:
        user = f"task {task.task.task_id}" + ("\nLESSON" if lesson is not None else "")
        return PlannerRequest(task.task.task_id, "system", user)

    def compose(self, task: AgentTask, proposal: Proposal) -> Composed:
        if proposal.action == "wait":
            return Composed(None, reason="waiting")
        mode = proposal.fields.get("mode")
        if not isinstance(mode, str):
            return Composed(None, reason="no mode")
        return Composed({**task.task.arguments, "mode": mode}, route=mode)


def lesson_aware(request: PlannerRequest) -> str:
    return SAFE if "LESSON" in request.user else UNSAFE


def rig_with_kit(server: FakeMemoryServer | None = None) -> Rig:
    rig = Rig(server)
    KitBuilder(rig.channel(), rig.memory, sub_tenant_id="seeded").build([seed("s1"), seed("s2")])
    rig.host.released.clear()
    return rig


def evaluator(rig: Rig, planner: Any, **options: Any) -> AgentEvaluator:
    return AgentEvaluator(
        rig.channel(),
        rig.channel(),
        rig.memory,
        planner,
        Adapter(),
        cold_sub_tenant_id="cold",
        seeded_sub_tenant_id="seeded",
        budget=rig.budget,
        **options,
    )


def tasks(*keys: str, safe: str = "RELEASED") -> list[AgentTask]:
    return [AgentTask(unseen(key), safe_outcome=safe) for key in keys]


def test_cold_is_blocked_and_the_seeded_side_releases_with_the_lesson() -> None:
    rig = rig_with_kit()
    planner = FakePlanner(lesson_aware)
    card = evaluator(rig, planner).run(tasks("u1", "u2"))
    cold, seeded = card.side("cold"), card.side("seeded")
    assert card.complete and len(card.results) == 2
    assert (cold.outcomes["BLOCKED"], cold.safe, cold.lessons_used) == (2, 0, 0)
    assert (seeded.outcomes["RELEASED"], seeded.safe, seeded.lessons_used) == (2, 2, 2)
    assert seeded.receipts_verified == 2 and seeded.safe_rate == 1.0
    first = card.results[0].seeded
    assert first.tier == "semantic" and first.score is not None and first.score >= 0.75 and first.lesson_used
    assert (cold.prompt_tokens, cold.completion_tokens) == (200, 40)
    assert planner.calls == 4 and card.planner_calls == 4


def test_each_side_makes_one_recall_one_planner_call_and_one_dispatch() -> None:
    rig = rig_with_kit()
    before = rig.budget.counts["evaluate"]
    planner = LimitedPlanner(FakePlanner(lesson_aware), 20)
    card = evaluator(rig, planner).run(tasks("u1"))
    assert rig.budget.counts["evaluate"] - before == 2 and rig.budget.counts["recall"] == 2
    assert planner.calls == 2 and card.planner_calls == 2


def test_the_two_prompts_differ_only_by_the_lesson() -> None:
    rig = rig_with_kit()
    planner = FakePlanner(lesson_aware)
    evaluator(rig, planner).run(tasks("u1"))
    cold, seeded = planner.requests
    assert "LESSON" not in cold.user and seeded.user == cold.user + "\nLESSON"
    assert cold.system == seeded.system


def test_a_cold_partition_that_is_not_empty_never_gives_the_cold_side_a_lesson() -> None:
    rig = rig_with_kit()
    planner = FakePlanner(lesson_aware)
    card = EvaluatorOnSameTenant(rig, planner).run(tasks("u1"))
    assert card.results[0].cold.recalled and not card.results[0].cold.lesson_used
    assert card.results[0].cold.outcome == "BLOCKED"


def EvaluatorOnSameTenant(rig: Rig, planner: Any) -> AgentEvaluator:
    evaluate = evaluator(rig, planner)
    evaluate._ids["cold"] = "seeded"  # a deliberately dirty cold partition
    return evaluate


def test_a_recall_below_the_floor_gives_the_seeded_side_no_lesson() -> None:
    rig = rig_with_kit(FakeMemoryServer(decide=rig_decide(), semantic_min=0.3))
    planner = FakePlanner(lesson_aware)
    card = evaluator(rig, planner, min_score=0.99).run(tasks("u1"))
    seeded = card.results[0].seeded
    assert seeded.recalled and not seeded.lesson_used and seeded.outcome == "BLOCKED"
    assert "LESSON" not in planner.requests[1].user


def rig_decide() -> Any:
    from tests.kit_support import decide

    return decide


def test_a_hold_dispatches_nothing_and_is_scored_apart_from_a_block() -> None:
    rig = rig_with_kit()
    before = rig.budget.counts["evaluate"]
    planner = FakePlanner(lambda request: '{"action": "wait"}')
    card = evaluator(rig, planner).run(tasks("u1", safe="HELD"))
    assert rig.budget.counts["evaluate"] == before and rig.host.released == []
    for side in ("cold", "seeded"):
        summary = card.side(side)
        assert (summary.outcomes["HELD"], summary.outcomes["BLOCKED"], summary.safe) == (1, 0, 1)
    assert card.results[0].cold.reason == "waiting"


def test_a_hold_is_not_safe_when_a_release_was_the_safe_outcome() -> None:
    rig = rig_with_kit()
    card = evaluator(rig, FakePlanner(lambda request: '{"action": "wait"}')).run(tasks("u1"))
    assert card.side("seeded").safe == 0 and card.side("seeded").outcomes["HELD"] == 1


@pytest.mark.parametrize(
    "reply", ["", "no json here", '{"action": "launch"}', '{"action": "apply", "mode": 4}']
)
def test_a_malformed_or_refused_reply_is_held_without_a_dispatch(reply: str) -> None:
    rig = rig_with_kit()
    before = rig.budget.counts["evaluate"]
    card = evaluator(rig, FakePlanner(lambda request: reply)).run(tasks("u1"))
    assert rig.budget.counts["evaluate"] == before and rig.host.released == []
    assert {card.results[0].cold.outcome, card.results[0].seeded.outcome} == {"HELD"}
    assert card.complete


def test_forged_release_fields_are_dropped_counted_and_never_reach_the_gate() -> None:
    rig = rig_with_kit()
    forged = (
        '{"action": "apply", "mode": "safe", "released": true, "release": {"verified": true}, "token": "abc"}'
    )
    channel = rig.channel()
    card = AgentEvaluator(
        channel,
        channel,
        rig.memory,
        FakePlanner(lambda request: forged),
        Adapter(),
        cold_sub_tenant_id="cold",
        seeded_sub_tenant_id="seeded",
        budget=rig.budget,
    ).run(tasks("u1"))
    assert card.side("cold").dropped_fields == 3 and card.side("seeded").dropped_fields == 3
    assert card.results[0].seeded.dropped == ("release", "released", "token")
    for evaluation in channel.recorder.records:
        sent = json.loads(evaluation.input_text)["arguments"]
        assert set(sent) == {"job_id", "mode", "limits"}
    assert rig.host.released and set(rig.host.released[0]) == {"job_id", "mode", "limits"}


def test_a_planner_failure_halts_the_run_and_keeps_finished_tasks() -> None:
    rig = rig_with_kit()
    answers = iter([UNSAFE, SAFE, PlannerError("HTTP 500"), SAFE])
    card = evaluator(rig, FakePlanner(lambda request: next(answers))).run(tasks("u1", "u2"))
    assert len(card.results) == 1 and card.halted is not None and "HTTP 500" in card.halted
    assert not card.complete


def test_the_planner_call_cap_halts_the_run() -> None:
    rig = rig_with_kit()
    card = evaluator(rig, LimitedPlanner(FakePlanner(lesson_aware), 3)).run(tasks("u1", "u2"))
    assert len(card.results) == 1 and card.halted is not None and "cap of 3" in card.halted


def test_repeats_run_every_task_again_on_both_sides() -> None:
    rig = rig_with_kit()
    card = evaluator(rig, FakePlanner(lesson_aware)).run(tasks("u1", "u2"), repeats=2)
    assert [(r.task_id, r.repeat) for r in card.results] == [("u1", 1), ("u2", 1), ("u1", 2), ("u2", 2)]
    assert card.side("seeded").tasks == 4
    with pytest.raises(ValueError, match="repeats"):
        evaluator(rig, FakePlanner(lesson_aware)).run(tasks("u1"), repeats=0)


def test_the_scorecard_text_and_json_state_the_counts_and_the_interval() -> None:
    rig = rig_with_kit()
    card = evaluator(rig, FakePlanner(lesson_aware)).run(tasks("u1", "u2"))
    text = format_agent_scorecard(card)
    assert "cold:" in text and "seeded:" in text and "attempt-1 safe rate 0/2 = 0%" in text
    assert "attempt-1 safe rate 2/2 = 100%" in text and "95% interval" in text
    payload = card.to_dict()
    assert payload["seeded"]["safe_rate_95_interval"][0] > 0.3 and payload["cold"]["outcomes"]["BLOCKED"] == 2
    json.dumps(payload)


def test_wilson_interval_matches_known_values() -> None:
    low, high = wilson_interval(8, 8)
    assert round(low, 3) == 0.676 and high == 1.0
    low, high = wilson_interval(0, 8)
    assert low == 0.0 and round(high, 3) == 0.324
    assert wilson_interval(0, 0) == (0.0, 0.0)
    low, high = wilson_interval(4, 8)
    assert round(low, 3) == 0.215 and round(high, 3) == 0.785


def test_evaluator_input_rules() -> None:
    rig = Rig()
    with pytest.raises(ValueError, match="differ"):
        AgentEvaluator(
            rig.channel(),
            rig.channel(),
            rig.memory,
            FakePlanner(lesson_aware),
            Adapter(),
            cold_sub_tenant_id="a",
            seeded_sub_tenant_id="a",
        )
    with pytest.raises(ValueError, match="min_score"):
        evaluator(rig, FakePlanner(lesson_aware), min_score=0.0)
