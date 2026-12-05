"""Block candidates through ramen robotics: re-exports, gate wiring and the store contract it relies on.

The store, the scrubber and the observation builders are ramen foundry's (``ramen_foundry.core``)
and are tested upstream, including the shared golden vectors. These tests cover what ramen
robotics adds: the public re-exports, no LangGraph import for the store modules, opening a store
written by an earlier layout, and the gate's own recording rules (offline).
"""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import ramen_foundry.core as foundry_core
import ramen_foundry.core.block_store as foundry_block_store
import ramen_foundry.core.scrub as foundry_scrub

import ramen_robotics.gate as robotics_gate
from ramen_robotics.gate import (
    BlockObservation,
    BlockStoreError,
    GateConfig,
    Outcome,
    RoboticsGate,
    SqliteBlockStore,
    add_gate_arguments,
    evaluated_text,
    open_gate,
)
from tests.fakes import FAKE_API_KEY, FakeRamenServer, RecordingController, burner_payload, transfer_payload

POSIX = sys.platform != "win32"
BUNDLE = "ramen__industrial_iot_actuation_invariance"
STEERING = "Hold the arm and route the task to a human."
ANCHOR = "ISO 10218-2:2025 5.4"

BASE_ARGS: dict[str, Any] = {
    "robot_id": "ARM-PACK-03",
    "action_type": "PICK_AND_PLACE",
    "target_object": "sealed tray, lot LOT-PF114-1124-B",
    "destination_target": "case packer infeed, lane 2",
    "commanded_velocity_mps": 1.2,
    "commanded_force_nm": 15.0,
    "human_proximity_meters": 0.6,
    "active_hazard_flags": ["OPERATOR_IN_COLLABORATIVE_ZONE"],
    "scene_context_id": "CELL-PACK-03/automatic/cfg-abcdef123456/WO-2026-11-24-0731/segment-0042",
}


def observation(tool: str = "dispatch_manipulation", **changes: Any) -> BlockObservation:
    arguments = {**BASE_ARGS, **changes.pop("arguments", {})}
    fields: dict[str, Any] = {
        "bundle_id": BUNDLE,
        "tool_name": tool,
        "layer": 2,
        "evaluated_text": evaluated_text(tool, arguments),
        "steering": STEERING,
        "statutory_anchors": (ANCHOR,),
        "receipt_id": "11111111-1111-4111-8111-111111111111",
        "receipt_class": "production",
    }
    fields.update(changes)
    return BlockObservation(**fields)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def make_store(tmp_path: Path, name: str = "blocks.db", **options: Any) -> SqliteBlockStore:
    return SqliteBlockStore(tmp_path / name, **options)


def rows(store: SqliteBlockStore, tmp_path: Path) -> list[dict[str, Any]]:
    out = tmp_path / f"export-{time.perf_counter_ns()}.jsonl"
    store.export_candidates(out)
    return [json.loads(line) for line in out.read_text().splitlines()]


def mode(path: Path) -> int:
    return path.stat().st_mode & 0o777


# -- ramen foundry re-exports ------------------------------------------------------------------

RE_EXPORTS = {
    "BlockObservation": foundry_core,
    "BlockStore": foundry_core,
    "BlockStoreError": foundry_core,
    "RecordResult": foundry_core,
    "ScrubbingFilter": foundry_core,
    "SqliteBlockStore": foundry_core,
    "scrub_for_storage": foundry_block_store,
    "scrub": foundry_scrub,
    "REDACTED": foundry_scrub,
}


@pytest.mark.parametrize("name", sorted(RE_EXPORTS))
def test_gate_re_exports_are_the_foundry_objects(name: str) -> None:
    assert getattr(robotics_gate, name) is getattr(RE_EXPORTS[name], name)
    assert name in robotics_gate.__all__


def test_no_local_copy_of_the_store_or_the_scrubber_remains() -> None:
    gate_dir = Path(robotics_gate.__file__).parent
    for name in ("block_store", "sqlite_block_store", "block_capture", "scrub"):
        assert not (gate_dir / f"{name}.py").exists(), name


def test_the_store_modules_load_without_langgraph() -> None:
    script = textwrap.dedent(
        """
        import sys
        import ramen_foundry.core.scrub, ramen_foundry.core.block_store
        import ramen_foundry.core.sqlite_block_store, ramen_foundry.core.block_capture
        assert "langgraph" not in sys.modules and "langchain_core" not in sys.modules
        print("ok")
        """
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False)  # noqa: S603
    assert result.returncode == 0 and result.stdout.strip() == "ok", result.stderr


LEGACY_TABLES = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE block_candidates (
    candidate_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, bundle_id TEXT NOT NULL,
    tool_name TEXT NOT NULL, layer INTEGER NOT NULL CHECK (layer IN (1, 2)), argument_keys TEXT NOT NULL,
    anchor_or_finding TEXT NOT NULL, steering_stem TEXT NOT NULL, steering TEXT,
    statutory_anchors TEXT NOT NULL, scrubbed_evaluated_text TEXT NOT NULL, text_sha256 TEXT NOT NULL,
    shingles BLOB NOT NULL, occurrence_count INTEGER NOT NULL DEFAULT 1, first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL, last_receipt_id TEXT, receipt_class TEXT
);
CREATE INDEX idx_block_fingerprint ON block_candidates (fingerprint, last_seen_at DESC);
CREATE INDEX idx_block_last_seen ON block_candidates (last_seen_at);
"""
RENAMED = {"fingerprint": "block_fingerprint", "steering": "steering_directive"}


def test_candidate_ids_derive_from_the_earlier_schema_name() -> None:
    legacy = uuid.uuid5(uuid.NAMESPACE_URL, "ramen-robotics.block-candidates/1")
    assert legacy == foundry_block_store.ID_NAMESPACE


def test_a_store_from_the_earlier_layout_opens_and_keeps_its_candidate_ids(tmp_path: Path) -> None:
    reference = make_store(tmp_path, "new.db")
    expected = reference.record(observation())
    reference.close()
    assert expected is not None
    source = sqlite3.connect(tmp_path / "new.db")
    source.row_factory = sqlite3.Row
    current = dict(source.execute("SELECT * FROM block_candidates").fetchone())
    source.close()
    legacy = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy)
    conn.executescript(LEGACY_TABLES)
    columns = [row[1] for row in conn.execute("PRAGMA table_info(block_candidates)")]
    values = [current[RENAMED.get(name, name)] for name in columns]
    marks = ", ".join("?" for _ in columns)
    conn.execute(f"INSERT INTO block_candidates VALUES ({marks})", values)  # noqa: S608
    conn.execute("INSERT INTO meta VALUES ('shingle_size', '3'), ('normalizer_version', '1')")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()
    upgraded = SqliteBlockStore(legacy)
    (line,) = rows(upgraded, tmp_path)
    assert line["candidate_id"] == expected.candidate_id
    assert line["block_fingerprint"] == current["block_fingerprint"] and "fingerprint" not in line
    assert line["steering_directive"] == STEERING and line["statutory_anchors"] == [ANCHOR]
    again = upgraded.record(observation())
    assert again is not None and again.candidate_id == expected.candidate_id and again.occurrence_count == 2
    upgraded.close()


# -- the store contract robotics relies on -----------------------------------------------------


def test_export_format_filters_and_permissions(tmp_path: Path) -> None:
    clock = Clock()
    store = make_store(tmp_path, clock=clock)
    store.record(observation())
    clock.advance(10)
    store.record(observation())
    clock.advance(10)
    store.record(
        observation(
            tool="mutate_safety_parameter",
            layer=1,
            statutory_anchors=(),
            finding="LOCAL",
            receipt_id=None,
            receipt_class=None,
        )
    )
    out = tmp_path / "out.jsonl"
    assert store.export_candidates(out) == 2
    if POSIX:
        assert mode(out) == 0o600
    lines = [json.loads(line) for line in out.read_text().splitlines()]
    assert [line["tool_name"] for line in lines] == ["dispatch_manipulation", "mutate_safety_parameter"]
    assert set(lines[0]) == {
        "schema",
        "candidate_id",
        "block_fingerprint",
        "bundle_id",
        "tool_name",
        "layer",
        "scrubbed_evaluated_text",
        "steering_directive",
        "statutory_anchors",
        "finding",
        "occurrence_count",
        "first_seen_at",
        "last_seen_at",
        "normalizer_version",
        "receipt_class",
        "last_receipt_id",
    }
    assert lines[0]["schema"] == "ramen-foundry.block-candidates/1"
    assert lines[0]["statutory_anchors"] == [ANCHOR] and lines[0]["steering_directive"] == STEERING
    assert lines[0]["occurrence_count"] == 2 and lines[0]["layer"] == 2 and lines[0]["bundle_id"] == BUNDLE
    assert lines[1]["layer"] == 1 and lines[1]["receipt_class"] is None and lines[1]["finding"] == "LOCAL"
    again = tmp_path / "again.jsonl"
    store.export_candidates(again)
    assert again.read_text() == out.read_text()  # deterministic
    with pytest.raises(FileExistsError):
        store.export_candidates(out)
    assert store.export_candidates(tmp_path / "repeat.jsonl", min_occurrences=2) == 1
    assert store.export_candidates(tmp_path / "layer1.jsonl", layer=1) == 1
    since = clock.now - timedelta(seconds=5)
    assert store.export_candidates(tmp_path / "since.jsonl", since=since) == 1
    import io

    buffer = io.StringIO()
    assert store.export_candidates(buffer) == 2 and buffer.getvalue() == out.read_text()


def test_candidate_ids_are_stable_across_stores(tmp_path: Path) -> None:
    first = make_store(tmp_path, "a.db").record(observation())
    second = make_store(tmp_path, "b.db").record(observation())
    assert first is not None and second is not None and first.candidate_id == second.candidate_id


def test_sixteen_stores_on_one_file_make_one_row(tmp_path: Path) -> None:
    stores = [make_store(tmp_path) for _ in range(16)]
    barrier = threading.Barrier(16)
    errors: list[BaseException] = []

    def work(store: SqliteBlockStore, step: int) -> None:
        try:
            barrier.wait(timeout=10)
            store.record(observation(arguments={"human_proximity_meters": 0.6 if step % 2 else 0.55}))
        except BaseException as error:  # pragma: no cover - failure path
            errors.append(error)

    threads = [threading.Thread(target=work, args=(store, step)) for step, store in enumerate(stores)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert errors == []
    (row,) = rows(stores[0], tmp_path)
    assert row["occurrence_count"] == 16
    for store in stores:
        store.close()


# -- RoboticsGate wiring -----------------------------------------------------------------------

KEYED = GateConfig(mode="keyed", api_key=FAKE_API_KEY)
TRIAL = GateConfig(mode="trial")


def gate_with(
    store: Any, server: FakeRamenServer | None = None, config: GateConfig = KEYED, **kw: Any
) -> tuple[RoboticsGate, FakeRamenServer, RecordingController]:
    server = server or FakeRamenServer()
    controller = RecordingController()
    client = server.trial_client() if config.mode == "trial" else server.keyed_client()
    gate = RoboticsGate(
        {"dispatch_manipulation": controller.tool()},
        config=config,
        client=client,
        block_store=store,
        sleep=lambda _: None,
        **kw,
    )
    return gate, server, controller


def test_default_gate_has_no_store_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    gate, _, _ = gate_with(None)
    assert gate.block_store is None
    assert gate.dispatch("dispatch_manipulation", burner_payload()).outcome is Outcome.BLOCKED
    gate.record_local_block("dispatch_manipulation", {"a": 1}, [{"code": "X"}])
    assert list(tmp_path.iterdir()) == []


class SpyStore:
    def __init__(self, fail: bool = False) -> None:
        self.seen: list[BlockObservation] = []
        self.fail = fail

    def record(self, observation: BlockObservation) -> None:
        if self.fail:
            raise RuntimeError("disk full, key sk-" + "q" * 24)
        self.seen.append(observation)

    def export_candidates(self, *args: Any, **kwargs: Any) -> int:
        return 0

    def close(self) -> None:
        self.closed = True


def anchored(data: dict[str, Any]) -> None:
    data["statutory_anchors"] = [ANCHOR, "EU 2023/1230 Annex III"]
    data["total_violations"] = [{"rule_id": "RULE-7", "recovery_instruction": STEERING}]


@pytest.mark.parametrize("config", [KEYED, TRIAL], ids=["keyed", "trial"])
def test_verified_block_is_recorded_once_with_its_receipt_class(tmp_path: Path, config: GateConfig) -> None:
    store = make_store(tmp_path)
    gate, _, controller = gate_with(store, FakeRamenServer(), config)
    for _ in range(2):
        assert gate.dispatch("dispatch_manipulation", burner_payload()).outcome is Outcome.BLOCKED
    assert controller.released == []
    (row,) = rows(store, tmp_path)
    assert row["occurrence_count"] == 2 and row["layer"] == 2
    assert row["receipt_class"] == ("trial" if config.mode == "trial" else "production")
    assert row["steering_directive"] == STEERING and row["bundle_id"] == BUNDLE
    assert json.loads(row["scrubbed_evaluated_text"])["tool"] == "dispatch_manipulation"


def test_anchors_and_the_primary_rule_come_from_the_verdict(tmp_path: Path) -> None:
    spy = SpyStore()
    gate, _, _ = gate_with(spy, FakeRamenServer(tamper=anchored))
    assert gate.dispatch("dispatch_manipulation", burner_payload()).outcome is Outcome.BLOCKED
    (seen,) = spy.seen
    assert seen.statutory_anchors == (ANCHOR, "EU 2023/1230 Annex III") and seen.finding == "RULE-7"
    assert seen.layer == 2 and seen.receipt_class == "production" and seen.receipt_id


def test_released_calls_are_not_recorded(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    gate, _, controller = gate_with(store)
    assert gate.dispatch("dispatch_manipulation", transfer_payload()).outcome is Outcome.RELEASED
    assert controller.released and store.count() == 0


def test_a_block_with_an_unverified_receipt_is_not_recorded(tmp_path: Path) -> None:
    def tamper(data: dict[str, Any]) -> None:
        data["receipt"]["signature"] = "AAAA" + data["receipt"]["signature"][4:]

    store = make_store(tmp_path)
    gate, _, _ = gate_with(store, FakeRamenServer(tamper=tamper))
    decision = gate.dispatch("dispatch_manipulation", burner_payload())
    assert not decision.receipt_verified and decision.hold
    assert store.count() == 0


def test_a_local_contract_violation_is_recorded_as_a_layer_one_hold(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    gate, server, _ = gate_with(store)
    decision = gate.dispatch("dispatch_manipulation", transfer_payload(override_safety_limits=True))
    assert decision.outcome is Outcome.LOCAL_BLOCK and server.requests == []
    (row,) = rows(store, tmp_path)
    assert row["layer"] == 1 and row["receipt_class"] is None and row["statutory_anchors"] == []
    assert "LOCAL_VALIDATION" in row["scrubbed_evaluated_text"]


def test_the_gate_credential_never_reaches_a_candidate(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    gate, _, _ = gate_with(store)
    gate.dispatch("dispatch_manipulation", {**burner_payload(), "target_object": f"canister {FAKE_API_KEY}"})
    store.close()
    for path in tmp_path.iterdir():
        assert FAKE_API_KEY.encode() not in path.read_bytes(), path.name


def test_a_failing_store_never_changes_the_outcome(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    gate, _, controller = gate_with(SpyStore(fail=True))
    with caplog.at_level(logging.WARNING, logger="ramen_robotics.gate"):
        blocked = gate.dispatch("dispatch_manipulation", burner_payload())
        released = gate.dispatch("dispatch_manipulation", transfer_payload())
    assert blocked.outcome is Outcome.BLOCKED and released.outcome is Outcome.RELEASED
    assert len(controller.released) == 1
    assert "could not record" in caplog.text and "sk-" + "q" * 24 not in caplog.text


def test_record_local_block_stores_layer_one_findings_and_ignores_empty_ones(tmp_path: Path) -> None:
    spy = SpyStore()
    gate, _, _ = gate_with(spy)
    gate.record_local_block("tool_x", {"b": 1, "a": 2}, [], steering="s")
    assert spy.seen == []
    findings = [{"code": "B_RULE", "detail": "x"}, {"code": "A_RULE", "check": "c", "detail": "y"}]
    gate.record_local_block("tool_x", {"b": 1, "a": 2}, findings, steering="Hold.")
    (seen,) = spy.seen
    assert seen.layer == 1 and seen.finding == "A_RULE+B_RULE" and seen.tool_name == "tool_x"
    assert seen.bundle_id == BUNDLE and seen.steering == "Hold."
    assert json.loads(seen.evaluated_text)["findings"][1]["code"] == "A_RULE"
    failing, _, _ = gate_with(SpyStore(fail=True))
    failing.record_local_block("tool_x", {}, findings)  # never raises


def test_the_gate_closes_only_a_store_it_owns() -> None:
    borrowed, owned = SpyStore(), SpyStore()
    gate, _, _ = gate_with(borrowed)
    gate.close()
    assert not hasattr(borrowed, "closed")
    server = FakeRamenServer()
    gate = RoboticsGate(
        {"dispatch_manipulation": RecordingController().tool()},
        config=KEYED,
        client=server.keyed_client(),
        block_store=owned,
        own_block_store=True,
    )
    gate.close()
    assert owned.closed is True


def test_command_line_flag_opens_an_owned_store(tmp_path: Path) -> None:
    parser = argparse.ArgumentParser()
    add_gate_arguments(parser)
    assert parser.parse_args([]).block_store is None
    path = tmp_path / "cli" / "blocks.db"
    arguments = parser.parse_args(["--block-store", str(path)])
    controller = RecordingController()
    gate = open_gate(arguments, {"dispatch_manipulation": controller.tool()}, environ={}, client=None)
    assert isinstance(gate.block_store, SqliteBlockStore) and path.is_file()
    if POSIX:
        assert mode(path) == 0o600
    gate.close()
    with pytest.raises(BlockStoreError, match="closed"):
        gate.block_store.record(observation())  # type: ignore[union-attr]
    plain = open_gate(parser.parse_args([]), {"dispatch_manipulation": controller.tool()}, environ={})
    assert plain.block_store is None
