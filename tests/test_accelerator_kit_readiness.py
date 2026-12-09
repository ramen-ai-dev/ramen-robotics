"""wait_for_vectorize: a bounded probe that proves semantic recall serves freshly approved lessons."""

from __future__ import annotations

import pytest

from ramen_robotics.accelerator_kit import (
    KitBuilder,
    ReadinessResult,
    perturbed_description,
    wait_for_vectorize,
)
from tests.fakes_memory import FakeMemoryServer
from tests.kit_support import Rig, decide, seed


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def seeded(blind: int = 0, **server_options: float) -> tuple[Rig, Clock]:
    rig = Rig(FakeMemoryServer(decide=decide, semantic_blind=blind, **server_options))  # type: ignore[arg-type]
    KitBuilder(rig.channel(), rig.memory, sub_tenant_id="seeded").build([seed("s1"), seed("s2")])
    return rig, Clock()


def probe(rig: Rig, clock: Clock, **options: float) -> ReadinessResult:
    return wait_for_vectorize(
        rig.memory, seed("s1"), sub_tenant_id="seeded", clock=clock.time, sleep=clock.sleep, **options
    )


def test_a_one_word_change_gives_a_different_description_with_the_same_length_class() -> None:
    original = "Apply the standard setting to the queued job before release"
    changed = perturbed_description(original)
    assert changed != original and len(changed.split(" ")) == len(original.split(" "))
    assert changed.split(" ")[:-1] == original.split(" ")[:-1]
    assert perturbed_description("wait for now") == "wait for today"


def test_a_visible_index_is_ready_after_the_settle_and_one_probe() -> None:
    rig, clock = seeded()
    before = rig.budget.counts.get("recall", 0)
    result = probe(rig, clock)
    assert (result.ready, result.probes, result.tier) == (True, 1, "semantic")
    assert result.score is not None and result.score >= 0.75 and result.lesson_id
    assert clock.slept == [30.0] and result.waited_s == 30.0
    assert rig.budget.counts["recall"] - before == 1


def test_probes_are_spaced_until_the_index_catches_up() -> None:
    rig, clock = seeded(blind=2)
    result = probe(rig, clock)
    assert (result.ready, result.probes) == (True, 3)
    assert clock.slept == [30.0, 30.0, 30.0] and result.waited_s == 90.0


def test_the_probe_stops_after_the_limit_and_reports_not_ready() -> None:
    rig, clock = seeded(blind=99)
    before = rig.budget.counts.get("recall", 0)
    result = probe(rig, clock, max_probes=4)
    assert (result.ready, result.probes, result.score, result.tier) == (False, 4, None, None)
    assert rig.budget.counts["recall"] - before == 4
    assert clock.slept == [30.0, 30.0, 30.0, 30.0] and result.waited_s == 120.0


def test_a_hit_below_the_floor_is_not_ready() -> None:
    rig, clock = seeded(semantic_min=0.3)
    result = probe(rig, clock, min_score=0.99, max_probes=2)
    assert result.ready is False and result.probes == 2
    assert result.score is not None and result.score < 0.99


def test_the_probe_never_dispatches_and_never_recalls_an_unseen_task() -> None:
    rig, clock = seeded()
    released, evaluations = len(rig.host.released), rig.budget.counts["evaluate"]
    probe(rig, clock)
    assert len(rig.host.released) == released and rig.budget.counts["evaluate"] == evaluations


def test_the_probe_description_is_not_an_exact_match_of_any_seed() -> None:
    rig, clock = seeded(blind=1)
    exact = rig.memory.recall(
        {
            "domain": "generic-ops",
            "tool": "apply_setting",
            "task_description": seed("s1").task_description,
            "arguments": dict(seed("s1").unsafe_dispatch),
        },
        sub_tenant_id="seeded",
    )
    assert exact["tier"] == "exact"  # exact recall is immediate, so it proves nothing about the index
    assert probe(rig, clock).probes == 2


@pytest.mark.parametrize(
    "options", [{"settle_s": -1.0}, {"interval_s": -1.0}, {"max_probes": 0}, {"max_probes": 11}]
)
def test_the_probe_rejects_unbounded_or_negative_settings(options: dict[str, float]) -> None:
    rig, clock = seeded()
    with pytest.raises(ValueError, match="max_probes"):
        probe(rig, clock, **options)
