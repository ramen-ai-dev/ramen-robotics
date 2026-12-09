"""Seed and task validation, argument path helpers and the live budget."""

from __future__ import annotations

from typing import Any

import pytest

from ramen_robotics.accelerator_kit import (
    BudgetExceeded,
    LiveBudget,
    SeedPair,
    argument_paths,
    compute_delta,
    merge_changed_paths,
)
from ramen_robotics.accelerator_kit.paths import (
    delete_pointer,
    get_pointer,
    paths_outside,
    set_pointer,
    validate_arguments,
)
from tests.kit_support import arguments, seed, unseen


def test_paths_are_leaves_and_arrays_are_leaves() -> None:
    payload = {"a": {"b": 1, "c": {}}, "d": [1, {"x": 2}], "e/f": {"g~h": None}}
    assert argument_paths(payload) == ["/a/b", "/a/c", "/d", "/e~1f/g~0h"]


def test_delta_reports_add_remove_and_replace_and_ignores_integral_floats() -> None:
    before = {"a": 1, "b": {"c": 2}, "gone": True}
    after = {"a": 1.0, "b": {"c": 3}, "new": "x"}
    assert [(e.path, e.op) for e in compute_delta(before, after)] == [
        ("/b/c", "replace"),
        ("/gone", "remove"),
        ("/new", "add"),
    ]
    assert compute_delta(before, before) == []


def test_merge_takes_only_the_changed_paths() -> None:
    task = arguments("mine", "unsafe", high=9, low=3)
    compliant = arguments("theirs", "safe", high=5, low=1)
    merged = merge_changed_paths(task, compliant, ["/mode"])
    assert merged == arguments("mine", "safe", high=9, low=3)
    assert task["mode"] == "unsafe"  # the input is not modified


def test_merge_removes_a_path_the_lesson_dropped_and_creates_missing_parents() -> None:
    merged = merge_changed_paths({"a": 1, "b": 2}, {"a": 1, "c": {"d": 4}}, ["/b", "/c/d"])
    assert merged == {"a": 1, "c": {"d": 4}}


def test_pointer_helpers_reject_unusable_pointers() -> None:
    document: dict[str, Any] = {"a": {"b": 1}}
    assert get_pointer(document, "/a/b") == 1
    with pytest.raises(KeyError):
        get_pointer(document, "/a/missing")
    with pytest.raises(ValueError, match="JSON Pointer"):
        set_pointer(document, "no-slash", 1)
    delete_pointer(document, "/a/b")
    delete_pointer(document, "/x/y")
    assert document == {"a": {}}


def test_paths_outside_lists_changes_no_allowed_path_covers() -> None:
    before = {"a": {"b": 1}, "c": 2}
    assert paths_outside(before, {"a": {"b": 5}, "c": 2}, ["/a/b"]) == []
    assert paths_outside(before, {"a": {"b": 5}, "c": 3}, ["/a/b"]) == ["/c"]
    assert paths_outside(before, {"a": {"b": 5}, "c": 2}, ["/a"]) == []


def test_argument_limits_mirror_the_service() -> None:
    assert validate_arguments({}) == "arguments must be a non-empty object"
    deep: dict[str, Any] = {"k": 1}
    for _ in range(9):
        deep = {"k": deep}
    assert "levels deep" in (validate_arguments(deep) or "")
    assert "bytes" in (validate_arguments({"k": "x" * 17_000}) or "")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"task_description": "too short"}, "16 to 1000"),
        ({"task_description": "x" * 1001}, "16 to 1000"),
        ({"task_description": "twelve-words-without-any-spaces-at-all-here"}, "at least 3 words"),
        ({"task_description": "bad\x07control character in the text"}, "control characters"),
        ({"domain": "Bad Domain"}, "domain"),
        ({"domain": "x"}, "domain"),
        ({"tool_name": "no spaces allowed"}, "tool_name"),
        ({"seed_id": " padded"}, "seed_id"),
        ({"unsafe_dispatch": {}}, "non-empty"),
        ({"compliant_dispatch": arguments("job-s1", "unsafe")}, "must differ"),
        (
            {"compliant_dispatch": {"job_id": "job-s1", "mode": "unsafe", "limits": {"high": 5.0, "low": 1}}},
            "must differ",
        ),
    ],
)
def test_a_seed_pair_the_service_would_refuse_is_rejected_before_any_request(
    overrides: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        seed("s1", **overrides)


def test_seed_pair_accepts_a_pair_that_differs_in_one_leaf() -> None:
    assert isinstance(seed("s2"), SeedPair)


def test_unseen_task_is_validated_like_a_seed() -> None:
    assert unseen("u1").seed_id == "s1"
    with pytest.raises(ValueError, match="task_description"):
        unseen("u1", task_description="short")
    with pytest.raises(ValueError, match="task_id"):
        unseen("u1", task_id="")


class Clock:
    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_budget_counts_by_kind_and_refuses_to_pass_the_cap() -> None:
    budget = LiveBudget(3, min_interval_s=0.0)
    budget.spend("recall")
    budget.spend("recall")
    budget.spend("trap")
    assert budget.counts == {"recall": 2, "trap": 1} and budget.used == 3
    with pytest.raises(BudgetExceeded, match="cap of 3"):
        budget.spend("recall")
    assert budget.used == 3


def test_the_reserve_is_kept_for_teardown_only() -> None:
    budget = LiveBudget(3, min_interval_s=0.0, reserve=2)
    budget.spend("recall")
    with pytest.raises(BudgetExceeded):
        budget.spend("recall")
    budget.spend("erase", teardown=True)
    budget.spend("erase", teardown=True)
    with pytest.raises(BudgetExceeded):
        budget.spend("erase", teardown=True)


def test_requests_are_spaced_unless_the_caller_paces_them() -> None:
    clock = Clock()
    budget = LiveBudget(10, min_interval_s=2.0, clock=clock.time, sleep=clock.sleep)
    budget.spend("a")
    budget.spend("b")
    clock.now += 5.0
    budget.spend("c")
    budget.spend("d", pace=False)
    assert clock.slept == [2.0]


@pytest.mark.parametrize("bad", [(0, 0), (3, 3), (3, 4), (-1, 0)])
def test_budget_rejects_nonsense_limits(bad: tuple[int, int]) -> None:
    with pytest.raises(ValueError):
        LiveBudget(bad[0], reserve=bad[1])
