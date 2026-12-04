"""Block candidate store: scrubbing, similarity merging, file modes, export and gate wiring (offline)."""

from __future__ import annotations

import argparse
import ast
import json
import logging
import statistics
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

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
    scrub_for_storage,
)
from ramen_robotics.gate import block_store as bs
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


# -- scrubbing ---------------------------------------------------------------------------------

SECRET_SAMPLES = {
    "evidence token": "v1.mes-1.eyJjZWxsX2lkIjoiQ0VMTCJ9.c2lnbmF0dXJlc2lnbmF0dXJlc2lnbmF0dXJl",
    "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnopqrstuvwxyz0123",
    "repository token": "ghp_" + "A" * 36,
    "cloud key id": "AKIA" + "B" * 16,
    "chat token": "xoxb-" + "1234567890-" * 2,
    "provider key": "sk-" + "c" * 24,
    "bearer header": "Authorization: Bearer abcdef0123456789",
    "api key pair": "api_key=abcdef0123456789",
    "signature run": "Zm9vYmFyYmF6" * 7 + "_x",
    "private key": "-----BEGIN " + "PRIVATE KEY-----\nMIIEvQIBADANBgkq\n-----END " + "PRIVATE KEY-----",
}


@pytest.mark.parametrize("sample", list(SECRET_SAMPLES.values()), ids=list(SECRET_SAMPLES))
def test_scrub_for_storage_redacts_credential_patterns(sample: str) -> None:
    text = f"note before {sample} note after"
    cleaned = scrub_for_storage(text)
    assert sample not in cleaned and "[redacted]" in cleaned
    assert "note before" in cleaned and "note after" in cleaned
    assert scrub_for_storage(cleaned) == cleaned  # idempotent


def test_scrub_for_storage_redacts_values_under_credential_keys() -> None:
    text = json.dumps(
        {
            "tool": "t",
            "arguments": {
                "work_order_token": "abc123secretvalue",
                "nested": {"Authorization": "x", "session_cookie": "y", "api-key": "z"},
                "list": [{"password": "p4ss"}],
                "physical_key_interlock_verified": False,
                "target_object": "bracket",
            },
        }
    )
    cleaned = scrub_for_storage(text)
    for leaked in ("abc123secretvalue", "p4ss", '"x"', '"y"', '"z"'):
        assert leaked not in cleaned
    parsed = json.loads(cleaned)
    assert parsed["arguments"]["physical_key_interlock_verified"] is False
    assert parsed["arguments"]["target_object"] == "bracket"
    assert parsed["arguments"]["work_order_token"] == "[redacted]"


def test_scrub_for_storage_redacts_known_secrets_and_leaves_ordinary_text() -> None:
    assert scrub_for_storage("key is hunter2-value here", ["hunter2-value"]) == "key is [redacted] here"
    plain = evaluated_text("dispatch_manipulation", BASE_ARGS)
    assert scrub_for_storage(plain) == plain
    digest = "a" * 64
    assert scrub_for_storage(f"digest {digest}") == f"digest {digest}"  # pure hex is not a token


# -- normalization, fingerprint and similarity -------------------------------------------------


def test_normalize_masks_identifiers_and_keeps_short_numbers() -> None:
    text = (
        "Lot LOT-PF114-1124-B at 2026-11-24T12:00:00.123+00:00 id "
        "3f2b8c1e-aaaa-4bbb-8ccc-0123456789ab hash 0123456789abcdef n=1234567 speed 1.2 gap 0.6"
    )
    normalized = bs.normalize(text)
    for masked in ("lot-pf114", "2026-11-24", "3f2b8c1e", "0123456789abcdef", "1234567"):
        assert masked not in normalized
    assert "<id>" in normalized and "<ts>" in normalized and "<uuid>" in normalized
    assert "<hex>" in normalized and "<num>" in normalized
    assert "1.2" in normalized and "0.6" in normalized


def test_fingerprint_depends_on_each_structural_input() -> None:
    base = bs.prepare(observation())
    assert base is not None
    variants = {
        "bundle": observation(bundle_id="other-bundle"),
        "tool": observation(tool="adjust_plc_setpoint"),
        "keys": observation(arguments={"extra_field": 1}),
        "anchor": observation(statutory_anchors=("EU 2023/1230 Annex III",)),
        "steering": observation(steering="Stop and ask a supervisor to clear the zone."),
    }
    for name, changed in variants.items():
        prepared = bs.prepare(changed)
        assert prepared is not None and prepared.fingerprint != base.fingerprint, name
    same = bs.prepare(observation(receipt_id="22222222-2222-4222-8222-222222222222"))
    assert (
        same is not None and same.fingerprint == base.fingerprint and same.candidate_id == base.candidate_id
    )


def test_fingerprint_uses_the_finding_when_there_is_no_anchor() -> None:
    a = bs.prepare(observation(statutory_anchors=(), finding="RULE-A"))
    b = bs.prepare(observation(statutory_anchors=(), finding="RULE-B"))
    assert a is not None and b is not None and a.fingerprint != b.fingerprint
    assert a.anchor_or_finding == "RULE-A"


def test_allow_returns_before_any_scrubbing() -> None:
    calls: list[object] = []

    def spy(text: object, secrets: Any = ()) -> str:
        calls.append(text)
        return str(text)

    assert bs.prepare(observation(verdict="ALLOW"), scrubber=spy) is None
    assert calls == []


def test_prepare_rejects_an_unknown_layer() -> None:
    with pytest.raises(ValueError, match="layer"):
        bs.prepare(observation(layer=3))


@pytest.mark.parametrize("value", [0, -0.1, 1.01, float("nan"), True, "0.8"])
def test_threshold_is_validated(value: Any, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="similarity_threshold"):
        make_store(tmp_path, similarity_threshold=value)


def test_threshold_is_inclusive_at_the_boundary() -> None:
    prepared = bs.prepare(observation())
    assert prepared is not None
    four, five = frozenset({1, 2, 3, 4}), frozenset({1, 2, 3, 4, 5})
    assert bs.jaccard(four, five) == 0.8
    stored = [("c1", "other-hash", five)]
    shaped = prepared.__class__(**{**prepared.__dict__, "shingles": four})
    assert bs.best_match(shaped, stored, 0.8) == ("c1", 0.8)
    assert bs.best_match(shaped, stored, 0.81) is None


def test_one_changed_number_merges_and_two_do_not_at_the_default_threshold() -> None:
    first = bs.prepare(observation())
    one = bs.prepare(observation(arguments={"human_proximity_meters": 0.55}))
    two = bs.prepare(observation(arguments={"human_proximity_meters": 0.55, "commanded_velocity_mps": 1.4}))
    assert first is not None and one is not None and two is not None
    assert bs.jaccard(first.shingles, one.shingles) >= bs.DEFAULT_SIMILARITY_THRESHOLD
    assert bs.jaccard(first.shingles, two.shingles) < bs.DEFAULT_SIMILARITY_THRESHOLD


def test_shingle_round_trip_is_stable() -> None:
    hashes = bs.shingle_hashes(bs.normalize("hold the arm and route the task to a human"))
    assert bs.unpack_shingles(bs.pack_shingles(hashes)) == hashes
    assert bs.shingle_hashes("") == frozenset() and bs.jaccard(frozenset(), frozenset()) == 1.0


def test_compute_path_stays_under_a_millisecond() -> None:
    stored = [
        (f"id{i}", f"hash{i}", bs.unpack_shingles(bs.pack_shingles(range(i, i + 45)))) for i in range(64)
    ]
    timings = []
    for step in range(200):
        started = time.perf_counter()
        prepared = bs.prepare(observation(arguments={"human_proximity_meters": 0.5 + step / 1000}))
        assert prepared is not None
        bs.best_match(prepared, stored, 0.8)
        timings.append((time.perf_counter() - started) * 1000)
    assert statistics.median(timings) < 1.0


def test_block_store_module_imports_only_the_standard_library_and_scrub() -> None:
    source = Path(bs.__file__).read_text()
    allowed_relative = {"scrub"}
    stdlib = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else None
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [(node.module or "").split(".")[0]]
        elif isinstance(node, ast.ImportFrom):
            assert node.module in allowed_relative, f"relative import of {node.module}"
            continue
        else:
            continue
        for name in names:
            assert stdlib is None or name in stdlib, f"{name} is not in the standard library"
            assert name not in {"ramen_foundry", "ramen_ai", "langchain_core", "langgraph", "ramen_robotics"}


# -- SqliteBlockStore --------------------------------------------------------------------------


def test_new_store_files_and_directories_are_owner_only(tmp_path: Path) -> None:
    store = SqliteBlockStore(tmp_path / "nested" / "dir" / "blocks.db")
    store.record(observation())
    path = store.path
    store.close()
    assert path.is_file()
    if POSIX:
        assert mode(path.parent) == 0o700
        for suffix in ("", "-wal", "-shm", "-journal"):
            target = Path(f"{path}{suffix}")
            if target.exists():
                assert mode(target) == 0o600, target.name


@pytest.mark.skipif(not POSIX, reason="POSIX file modes")
def test_wal_and_shm_files_are_owner_only_while_open(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    for step in range(5):
        store.record(observation(arguments={"commanded_force_nm": float(step * 10)}))
    sidecars = [Path(f"{store.path}{suffix}") for suffix in ("-wal", "-shm")]
    assert any(p.exists() for p in sidecars)
    assert all(mode(p) == 0o600 for p in sidecars if p.exists())
    store.close()


@pytest.mark.skipif(not POSIX, reason="POSIX file modes")
def test_an_existing_loose_file_is_tightened(tmp_path: Path) -> None:
    path = tmp_path / "blocks.db"
    path.write_bytes(b"")
    path.chmod(0o644)
    SqliteBlockStore(path).close()
    assert mode(path) == 0o600


def test_identical_blocks_share_one_row_and_count(tmp_path: Path) -> None:
    clock = Clock()
    store = make_store(tmp_path, clock=clock)
    first = store.record(observation())
    assert first is not None and first.created and first.occurrence_count == 1
    clock.advance(30)
    second = store.record(observation(receipt_id="22222222-2222-4222-8222-222222222222"))
    assert second is not None and not second.created and second.occurrence_count == 2
    assert second.candidate_id == first.candidate_id and second.similarity == 1.0
    (row,) = rows(store, tmp_path)
    assert row["occurrence_count"] == 2
    assert row["first_seen_at"] == "2026-11-24T12:00:00.000+00:00"
    assert row["last_seen_at"] == "2026-11-24T12:00:30.000+00:00"
    assert store.count() == 1


def test_near_duplicates_merge_onto_the_first_occurrence(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    first = store.record(observation())
    varied = observation(
        arguments={
            "target_object": "sealed tray, lot LOT-XX999-2201-C",
            "scene_context_id": "CELL-PACK-04/automatic/cfg-123456abcdef/WO-2027-01-01-9999/segment-0099",
        }
    )
    merged = store.record(varied)
    nudged = store.record(observation(arguments={"human_proximity_meters": 0.55}))
    assert first is not None and merged is not None and nudged is not None
    assert merged.candidate_id == nudged.candidate_id == first.candidate_id
    assert nudged.occurrence_count == 3 and nudged.similarity is not None and nudged.similarity < 1.0
    (row,) = rows(store, tmp_path)
    assert "LOT-PF114-1124-B" in row["scrubbed_evaluated_text"]  # first occurrence stays canonical


def test_distinct_blocks_get_their_own_rows(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.record(observation())
    store.record(observation(tool="adjust_plc_setpoint"))
    store.record(observation(bundle_id="another-bundle"))
    store.record(observation(statutory_anchors=("EU 2023/1230 Annex III",)))
    store.record(observation(arguments={"human_proximity_meters": 0.55, "commanded_velocity_mps": 1.4}))
    assert store.count() == 5


def test_allow_observations_are_never_stored(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert store.record(observation(verdict="ALLOW")) is None
    assert store.count() == 0
    for suffix in ("", "-wal"):
        target = Path(f"{store.path}{suffix}")
        if target.exists():
            assert b"ARM-PACK-03" not in target.read_bytes()


def test_least_recently_seen_candidates_are_evicted(tmp_path: Path) -> None:
    clock = Clock()
    store = make_store(tmp_path, max_candidates=3, clock=clock)
    ids = []
    for index in range(3):
        clock.advance(1)
        result = store.record(observation(tool=f"tool_{index}"))
        assert result is not None
        ids.append(result.candidate_id)
    clock.advance(1)
    store.record(observation(tool="tool_0"))  # tool_0 seen again, so tool_1 is now the oldest
    clock.advance(1)
    store.record(observation(tool="tool_3"))
    kept = {row["candidate_id"] for row in rows(store, tmp_path)}
    assert store.count() == 3 and ids[1] not in kept and ids[0] in kept and ids[2] in kept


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
        "bundle_id",
        "tool_name",
        "scrubbed_evaluated_text",
        "steering",
        "statutory_anchors",
        "layer",
        "occurrence_count",
        "first_seen_at",
        "last_seen_at",
        "fingerprint",
        "receipt_class",
    }
    assert lines[0]["schema"] == "ramen-robotics.block-candidates/1"
    assert lines[0]["statutory_anchors"] == [ANCHOR] and lines[0]["steering"] == STEERING
    assert lines[0]["occurrence_count"] == 2 and lines[0]["layer"] == 2 and lines[0]["bundle_id"] == BUNDLE
    assert lines[1]["layer"] == 1 and lines[1]["receipt_class"] is None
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


def test_credentials_never_reach_the_database_wal_or_export(tmp_path: Path) -> None:
    store = make_store(tmp_path, extra_secrets=["host-secret-value-77"])
    samples = [*SECRET_SAMPLES.values(), "host-secret-value-77"]
    arguments = {
        "target_object": " ".join(samples),
        "work_order_token": "abc123secretvalue",
        "scene_context_id": "CELL/automatic/cfg-abcdef123456/ref",
    }
    store.record(
        observation(
            arguments=arguments,
            steering=f"Hold. Token {SECRET_SAMPLES['evidence token']} and host-secret-value-77.",
            statutory_anchors=(f"{ANCHOR} {SECRET_SAMPLES['provider key']}",),
        )
    )
    store.record(
        observation(
            tool="adjust_plc_setpoint",
            layer=1,
            statutory_anchors=(),
            finding="X",
            evaluated_text=json.dumps({"tool": "t", "arguments": {"note": SECRET_SAMPLES["jwt"]}}),
        )
    )
    export = tmp_path / "export.jsonl"
    store.export_candidates(export)
    needles = [
        "host-secret-value-77",
        "abc123secretvalue",
        "c2lnbmF0dXJlc2lnbmF0dXJl",
        "eyJhbGciOiJIUzI1NiJ9",
        "ghp_" + "A" * 36,
        "AKIA" + "B" * 16,
        "sk-" + "c" * 24,
        "abcdef0123456789",
        "MIIEvQIBADANBgkq",
        "Zm9vYmFyYmF6" * 3,
    ]
    for state in ("open", "closed"):
        files = [p for p in tmp_path.iterdir() if p.name.startswith("blocks.db") or p == export]
        assert files
        for path in files:
            data = path.read_bytes()
            for needle in needles:
                assert needle.encode() not in data, f"{needle[:12]} found in {path.name} while {state}"
        store.close()


def test_a_newer_schema_version_is_refused(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "blocks.db"
    SqliteBlockStore(path).close()
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA user_version = 99")
    connection.close()
    with pytest.raises(BlockStoreError, match="schema version 99"):
        SqliteBlockStore(path)


def test_a_store_made_with_another_shingle_size_is_refused(tmp_path: Path) -> None:
    make_store(tmp_path).close()
    with pytest.raises(BlockStoreError, match="shingle_size"):
        make_store(tmp_path, shingle_size=4)


def test_an_unusable_path_fails_at_construction(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(BlockStoreError, match="could not open"):
        SqliteBlockStore(blocker / "blocks.db")


def test_a_closed_store_refuses_work(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.close()
    store.close()  # idempotent
    with pytest.raises(BlockStoreError, match="closed"):
        store.record(observation())


def test_oversized_text_is_truncated_after_scrubbing(tmp_path: Path) -> None:
    store = make_store(tmp_path, max_text_bytes=512)
    store.record(observation(arguments={"target_object": "lorem ipsum dolor " * 300}))
    (row,) = rows(store, tmp_path)
    assert len(row["scrubbed_evaluated_text"].encode()) < 600 and row["scrubbed_evaluated_text"].endswith(
        "[truncated]"
    )


def test_sixteen_threads_on_one_store_make_one_row(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    barrier = threading.Barrier(16)
    errors: list[BaseException] = []

    def work() -> None:
        try:
            barrier.wait(timeout=10)
            store.record(observation())
        except BaseException as error:  # pragma: no cover - failure path
            errors.append(error)

    threads = [threading.Thread(target=work) for _ in range(16)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert errors == []
    (row,) = rows(store, tmp_path)
    assert row["occurrence_count"] == 16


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
    assert row["steering"] == STEERING and row["bundle_id"] == BUNDLE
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
