"""FieldSyncer: deduplicated upload of a local block store, and partition teardown."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ramen_robotics.accelerator_kit import BudgetExceeded, FieldSyncer, store_totals
from tests.kit_support import TOOL, Rig, arguments, store_at


def record_blocks(rig: Rig, store: Any, count: int = 3) -> None:
    """Dispatch the same unsafe call ``count`` times and one different call once: all blocked."""
    gate = rig.channel(store).gate
    for _ in range(count):
        assert gate.dispatch(TOOL, arguments("job-1", "unsafe")).outcome.value == "BLOCKED"
    other = {**arguments("job-2", "unsafe"), "extra_note": "different shape"}
    assert gate.dispatch(TOOL, other).outcome.value == "BLOCKED"


def test_repeated_blocks_are_uploaded_once_with_their_count(tmp_path: Path) -> None:
    rig = Rig()
    with store_at(tmp_path) as store:
        record_blocks(rig, store)
        totals = store_totals(store)
        assert (totals["occurrences"], totals["candidates"]) == (4, 2)
        result = FieldSyncer(store, rig.memory).sync("seeded")
    assert (result.local_occurrences, result.local_candidates, result.batches) == (4, 2, 1)
    assert (result.created, result.merged, result.rejected, result.accepted) == (2, 0, 0, 2)
    assert sum(len(lines) for lines in rig.server.candidates.values()) == 2
    assert rig.budget.counts["ingest"] == 1


def test_uploading_the_same_store_again_merges_instead_of_duplicating(tmp_path: Path) -> None:
    rig = Rig()
    with store_at(tmp_path) as store:
        record_blocks(rig, store)
        syncer = FieldSyncer(store, rig.memory)
        syncer.sync("seeded")
        again = syncer.sync("seeded")
    assert (again.created, again.merged) == (0, 2)
    assert len(rig.server.candidates["seeded"]) == 2


def test_an_empty_store_sends_nothing(tmp_path: Path) -> None:
    rig = Rig()
    with store_at(tmp_path) as store:
        result = FieldSyncer(store, rig.memory).sync("seeded")
    assert (result.local_candidates, result.batches, result.created) == (0, 0, 0)
    assert rig.server.calls == []


def test_the_gate_records_only_verified_blocks_and_never_allowed_calls(tmp_path: Path) -> None:
    rig = Rig()
    with store_at(tmp_path) as store:
        gate = rig.channel(store).gate
        gate.dispatch(TOOL, arguments("job-1", "safe"))
        assert store.count() == 0
        gate.dispatch(TOOL, arguments("job-1", "unsafe"))
        assert store.count() == 1


def test_erase_removes_both_partitions_and_reports_each(tmp_path: Path) -> None:
    rig = Rig()
    with store_at(tmp_path) as store:
        record_blocks(rig, store)
        syncer = FieldSyncer(store, rig.memory)
        syncer.sync("seeded")
        outcomes = syncer.erase(["cold", "seeded"])
    assert [(item.sub_tenant_id, item.erased) for item in outcomes] == [("cold", True), ("seeded", True)]
    assert [item.already_absent for item in outcomes] == [True, False]  # cold was never written to
    assert outcomes[0].lessons_removed == 0 and outcomes[0].error is None
    assert rig.server.erased == ["seeded"]
    assert rig.server.candidates == {}
    assert rig.budget.counts["erase"] == 2


class FlakyMemory:
    """Fails the first erase, to show that the other partition is still erased."""

    def __init__(self) -> None:
        self.erased: list[str] = []

    def erase_sub_tenant(self, sub_tenant_id: str) -> Mapping[str, Any]:
        if not self.erased and sub_tenant_id == "cold":
            self.erased.append("attempted")
            raise RuntimeError("service unavailable")
        self.erased.append(sub_tenant_id)
        return {"erased": True, "lessons_removed": 2}

    def ingest_block_batches(
        self, batches: Iterable[Mapping[str, Any]], *, sub_tenant_id: str
    ) -> Mapping[str, Any]:
        raise BudgetExceeded("not used")


def test_one_failed_erase_does_not_stop_the_other(tmp_path: Path) -> None:
    with store_at(tmp_path) as store:
        syncer = FieldSyncer(store, FlakyMemory())  # type: ignore[arg-type]
        outcomes = syncer.erase(["cold", "seeded"])
    assert [(item.erased, item.error) for item in outcomes] == [(False, "RuntimeError"), (True, None)]
    assert outcomes[1].lessons_removed == 2


def test_a_partition_that_was_never_written_is_already_erased(tmp_path: Path) -> None:
    rig = Rig()
    with store_at(tmp_path) as store:
        (outcome,) = FieldSyncer(store, rig.memory).erase(["never-written"])
    assert (outcome.erased, outcome.already_absent, outcome.lessons_removed, outcome.error) == (
        True,
        True,
        0,
        None,
    )
    assert rig.server.calls == [("DELETE", "sub-tenants/never-written", None)]


def test_any_other_erase_error_is_still_a_failure(tmp_path: Path) -> None:
    class Denied:
        def erase_sub_tenant(self, sub_tenant_id: str) -> Mapping[str, Any]:
            raise PermissionError("denied")

    with store_at(tmp_path) as store:
        (outcome,) = FieldSyncer(store, Denied()).erase(["x"])  # type: ignore[arg-type]
    assert (outcome.erased, outcome.error) == (False, "PermissionError")
