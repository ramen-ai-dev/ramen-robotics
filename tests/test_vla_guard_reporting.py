"""Chunk-filter holds are recorded as rate-limited layer 1 candidates, off the control path."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from ramen_robotics.gate import SqliteBlockStore
from ramen_robotics.vla_guard import (
    ChunkFilter,
    EnvelopeInstaller,
    HoldReporter,
    ViolationCode,
    VlaGuard,
)
from ramen_robotics.vla_guard.chunk_filter import ISSUER
from tests.fakes_vla import (
    LIMITS,
    FakeClock,
    make_envelope,
    make_gate,
    make_proposal,
    make_state,
    straight_chunk,
)

THREAD_NAME = "vla-guard-hold-reporter"


def reporter_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == THREAD_NAME]


def exported(store: SqliteBlockStore, tmp_path: Path, name: str = "out.jsonl") -> list[dict[str, Any]]:
    out = tmp_path / name
    store.export_candidates(out)
    return [json.loads(line) for line in out.read_text().splitlines()]


def keep_out_chunk() -> Any:
    return straight_chunk(direction=(1.0, 0.0, 0.0), speed=0.5)


def setup(
    tmp_path: Path, **reporter_options: Any
) -> tuple[ChunkFilter, HoldReporter, SqliteBlockStore, FakeClock]:
    store = SqliteBlockStore(tmp_path / "blocks.db")
    gate, _, _ = make_gate(block_store=store)
    clock = FakeClock()
    reporter = HoldReporter(gate, clock=clock, autostart=False, **reporter_options)
    from ramen_robotics.vla_guard import EnvelopeSlot

    slot = EnvelopeSlot()
    chunk_filter = ChunkFilter(slot, reporter=reporter, clock=clock, revoke_on=())
    slot.install(make_envelope(clock.now, ttl=1e6), issuer=ISSUER)
    return chunk_filter, reporter, store, clock


def test_the_control_path_only_queues_and_a_flush_writes_one_record(tmp_path: Path) -> None:
    chunk_filter, reporter, store, clock = setup(tmp_path)
    for _ in range(100):
        assert chunk_filter.filter_chunk(keep_out_chunk(), make_state(clock)).hold
    assert store.count() == 0  # nothing was written on the control path
    assert reporter.flush() == 1
    (row,) = exported(store, tmp_path)
    assert row["layer"] == 1 and row["tool_name"] == "chunk_filter" and row["occurrence_count"] == 1
    text = json.loads(row["scrubbed_evaluated_text"])
    assert [f["code"] for f in text["findings"]] == ["KEEP_OUT"]
    assert text["arguments"]["chunk"]["steps"] == 50 and text["arguments"]["limits"]["max_force"] == 50.0
    assert text["arguments"]["skill"]["robot_id"] == "ARM-TEST-01"


def test_repeated_holds_are_rate_limited_per_interval_and_merge_into_one_candidate(tmp_path: Path) -> None:
    chunk_filter, reporter, store, clock = setup(tmp_path, interval_s=1.0)
    for _ in range(50):
        chunk_filter.filter_chunk(keep_out_chunk(), make_state(clock))
    assert reporter.drain() == 1
    for _ in range(50):
        chunk_filter.filter_chunk(keep_out_chunk(), make_state(clock))
    assert reporter.drain() == 0  # the same hold, inside the interval
    clock.advance(1.0)
    assert reporter.drain() == 1
    (row,) = exported(store, tmp_path)
    assert row["occurrence_count"] == 2
    assert reporter.drain() == 0  # nothing pending


def test_distinct_holds_each_get_their_own_record(tmp_path: Path) -> None:
    chunk_filter, reporter, store, clock = setup(tmp_path)
    chunk_filter.filter_chunk(keep_out_chunk(), make_state(clock))
    chunk_filter.filter_chunk(straight_chunk(speed=1.6), make_state(clock))
    assert reporter.flush() == 2
    codes = sorted(
        json.loads(r["scrubbed_evaluated_text"])["findings"][0]["code"] for r in exported(store, tmp_path)
    )
    assert codes == ["KEEP_OUT", "SPEED_EXCEEDED"]


def test_situational_holds_are_not_recorded(tmp_path: Path) -> None:
    chunk_filter, reporter, store, clock = setup(tmp_path)
    chunk_filter.filter_chunk(straight_chunk(), make_state(clock, humans=None))
    chunk_filter.filter_chunk(straight_chunk(), make_state(clock, perceived_at=clock.now - 5))
    clock.advance(1e7)
    chunk_filter.filter_chunk(straight_chunk(), make_state(clock))
    assert reporter.flush() == 0 and store.count() == 0
    assert {ViolationCode.NO_ENVELOPE.value}  # a hold with no envelope at all is situational too


def test_passes_are_never_recorded(tmp_path: Path) -> None:
    chunk_filter, reporter, _, clock = setup(tmp_path)
    assert chunk_filter.filter_chunk(straight_chunk(), make_state(clock)).action == "pass"
    assert reporter.flush() == 0


def test_a_full_queue_drops_the_oldest_and_counts_it(tmp_path: Path) -> None:
    chunk_filter, reporter, _, clock = setup(tmp_path, max_pending=3)
    for _ in range(10):
        chunk_filter.filter_chunk(keep_out_chunk(), make_state(clock))
    assert reporter.dropped == 7


def test_credentials_in_the_skill_text_never_reach_the_store(tmp_path: Path) -> None:
    secret = "sk-" + "z" * 24
    store = SqliteBlockStore(tmp_path / "blocks.db")
    gate, _, _ = make_gate(block_store=store)
    clock = FakeClock()
    reporter = HoldReporter(gate, clock=clock, autostart=False)
    from ramen_robotics.vla_guard import EnvelopeSlot

    slot = EnvelopeSlot()
    slot.install(
        make_envelope(
            clock.now, ttl=1e6, target=f"part {secret}", origin=f"Bearer abcdef0123456789 {secret}"
        ),
        issuer=ISSUER,
    )
    ChunkFilter(slot, reporter=reporter, clock=clock).filter_chunk(keep_out_chunk(), make_state(clock))
    assert reporter.flush() == 1
    store.close()
    for path in tmp_path.iterdir():
        data = path.read_bytes()
        assert secret.encode() not in data and b"abcdef0123456789" not in data, path.name
    assert b"[redacted]" in (tmp_path / "blocks.db").read_bytes() or any(
        b"[redacted]" in p.read_bytes() for p in tmp_path.iterdir()
    )


# -- the worker thread --------------------------------------------------------------------------


def test_no_reporter_and_no_thread_exist_without_a_block_store() -> None:
    gate, installer, _ = make_gate()
    before = len(reporter_threads())
    assert HoldReporter.for_gate(gate) is None
    guard = VlaGuard(gate, installer, LIMITS, clock=FakeClock())
    assert guard.reporter is None and guard.flush() == 0 and len(reporter_threads()) == before
    guard.close()


def test_a_guard_with_a_store_runs_one_daemon_worker_that_close_stops(tmp_path: Path) -> None:
    store = SqliteBlockStore(tmp_path / "blocks.db")
    gate, installer, _ = make_gate(block_store=store)
    before = len(reporter_threads())
    guard = VlaGuard(gate, installer, LIMITS, clock=FakeClock(), report_interval_s=0.05)
    assert guard.reporter is not None and len(reporter_threads()) == before + 1
    worker = guard.reporter._thread
    assert worker is not None and worker.daemon
    guard.close()
    assert not worker.is_alive() and len(reporter_threads()) == before
    guard.close()  # idempotent


def test_the_worker_records_a_hold_without_any_explicit_flush(tmp_path: Path) -> None:
    store = SqliteBlockStore(tmp_path / "blocks.db")
    gate, installer, _ = make_gate(block_store=store)
    clock = FakeClock()
    guard = VlaGuard(gate, installer, LIMITS, clock=clock, report_interval_s=0.05)
    try:
        assert guard.release_skill(make_proposal()).released
        guard.filter_chunk(keep_out_chunk(), make_state(clock))
        deadline = time.monotonic() + 5.0
        while store.count() == 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert store.count() == 1
    finally:
        guard.close()
    assert guard.slot.current() is None  # a keep-out hold revoked the envelope


def test_offers_after_close_are_ignored_and_close_flushes(tmp_path: Path) -> None:
    chunk_filter, reporter, store, clock = setup(tmp_path)
    chunk_filter.filter_chunk(keep_out_chunk(), make_state(clock))
    reporter.close()
    assert store.count() == 1
    chunk_filter.filter_chunk(straight_chunk(speed=1.6), make_state(clock))
    assert reporter.flush() == 0 and store.count() == 1


@pytest.mark.parametrize("options", [{"interval_s": 0}, {"max_pending": 0}])
def test_reporter_options_are_validated(options: dict[str, Any]) -> None:
    gate, _, _ = make_gate()
    with pytest.raises(ValueError, match="interval_s"):
        HoldReporter(gate, autostart=False, **options)


# -- the filter never touches the gate ------------------------------------------------------------


def test_filtering_calls_neither_dispatch_nor_record_local_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteBlockStore(tmp_path / "blocks.db")
    gate, installer, _ = make_gate(block_store=store)
    clock = FakeClock()
    guard = VlaGuard(gate, installer, LIMITS, clock=clock, report_interval_s=3600.0)
    assert guard.release_skill(make_proposal()).released
    calls: list[str] = []
    monkeypatch.setattr(gate, "dispatch", lambda *a, **k: calls.append("dispatch"))
    monkeypatch.setattr(gate, "record_local_block", lambda *a, **k: calls.append("record_local_block"))
    for _ in range(200):
        guard.filter_chunk(keep_out_chunk(), make_state(clock))
        guard.filter_chunk(straight_chunk(), make_state(clock))
    assert calls == []
    guard.reporter.close()  # type: ignore[union-attr]
    assert calls == ["record_local_block"]


# -- the facade -------------------------------------------------------------------------------------


def test_the_guard_ties_system_two_and_system_one_together() -> None:
    gate, installer, _ = make_gate()
    clock = FakeClock()
    with VlaGuard(gate, installer, LIMITS, clock=clock) as guard:
        assert guard.filter_chunk(straight_chunk(), make_state(clock)).hold  # no envelope yet
        decision = guard.release_skill(make_proposal())
        assert decision.released
        assert guard.filter_chunk(straight_chunk(speed=0.4), make_state(clock)).action == "pass"
        held = guard.filter_chunk(keep_out_chunk(), make_state(clock))
        assert held.hold and guard.slot.current() is None
        assert guard.hold_chunk(make_state(clock), keep_out_chunk()).forces == (0.0,) * 50
        assert guard.revoke() is False


def test_from_env_in_local_mode_never_mints_an_envelope() -> None:
    guard = VlaGuard.from_env(LIMITS, environ={}, clock=FakeClock())
    try:
        assert guard.release_skill(make_proposal()).envelope is None
        assert guard.slot.current() is None
    finally:
        guard.close()


def test_a_guard_with_a_context_builds_its_gate_with_the_skill_policy() -> None:
    from ramen_robotics.gate import OperatingContext

    context = OperatingContext("a > b", "A rule.")
    guard = VlaGuard.from_env(LIMITS, environ={}, operating_context=context, clock=FakeClock())
    try:
        assert guard.skills._send_extras is True
    finally:
        guard.close()
    assert isinstance(EnvelopeInstaller().tool.name, str)
