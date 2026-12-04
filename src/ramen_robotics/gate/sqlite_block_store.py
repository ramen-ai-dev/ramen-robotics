"""SQLite block candidate store: one row per distinct block, merged by fingerprint and similarity.

Standard library only. The database file is created with mode ``0o600`` (its WAL and
shared-memory files follow it) and new directories with ``0o700``. RFC 0006 describes the
design. Scrubbed argument values are stored verbatim; keep the file on storage with matching
access controls.
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import threading
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO

from .block_store import (
    DEFAULT_MAX_TEXT_BYTES,
    DEFAULT_SHINGLE_SIZE,
    DEFAULT_SIMILARITY_THRESHOLD,
    NORMALIZER_VERSION,
    SCHEMA,
    BlockObservation,
    BlockStoreError,
    PreparedBlock,
    RecordResult,
    Scrubber,
    best_match,
    pack_shingles,
    prepare,
    scrub_for_storage,
    unpack_shingles,
    utc_timestamp,
    validate_threshold,
)
from .scrub import scrub

USER_VERSION = 1
DEFAULT_MAX_CANDIDATES = 10_000
DEFAULT_MAX_BUCKET_SCAN = 64
_SIDECARS = ("-wal", "-shm", "-journal")

_TABLES = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS block_candidates (
    candidate_id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    bundle_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    layer INTEGER NOT NULL CHECK (layer IN (1, 2)),
    argument_keys TEXT NOT NULL,
    anchor_or_finding TEXT NOT NULL,
    steering_stem TEXT NOT NULL,
    steering TEXT,
    statutory_anchors TEXT NOT NULL,
    scrubbed_evaluated_text TEXT NOT NULL,
    text_sha256 TEXT NOT NULL,
    shingles BLOB NOT NULL,
    occurrence_count INTEGER NOT NULL DEFAULT 1,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    last_receipt_id TEXT,
    receipt_class TEXT
);
CREATE INDEX IF NOT EXISTS idx_block_fingerprint ON block_candidates (fingerprint, last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_block_last_seen ON block_candidates (last_seen_at);
"""


class SqliteBlockStore:
    """A :class:`~ramen_robotics.gate.block_store.BlockStore` backed by one SQLite file.

    ``record`` scrubs the observation, fingerprints it, and either merges it into the
    candidate it matches (same fingerprint and an identical normalized text, or a Jaccard
    similarity of at least ``similarity_threshold``) or inserts a new candidate. The first
    occurrence stays the canonical text. At most ``max_candidates`` rows are kept; the least
    recently seen are evicted first. Thread-safe; several processes may share one file.
    """

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
        max_candidates: int = DEFAULT_MAX_CANDIDATES,
        max_bucket_scan: int = DEFAULT_MAX_BUCKET_SCAN,
        max_text_bytes: int = DEFAULT_MAX_TEXT_BYTES,
        shingle_size: int = DEFAULT_SHINGLE_SIZE,
        extra_secrets: Iterable[str | None] = (),
        scrubber: Scrubber = scrub,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.similarity_threshold = validate_threshold(similarity_threshold)
        if max_candidates < 1 or max_bucket_scan < 1 or shingle_size < 1 or max_text_bytes < 256:
            raise ValueError(
                "max_candidates, max_bucket_scan and shingle_size must be >= 1; max_text_bytes >= 256"
            )
        self.max_candidates = max_candidates
        self._max_bucket_scan = max_bucket_scan
        self._max_text_bytes = max_text_bytes
        self._shingle_size = shingle_size
        self._secrets = tuple(secret for secret in extra_secrets if secret)
        self._scrubber = scrubber
        self._clock = clock
        self._lock = threading.Lock()
        self.path = Path(path)
        self._conn: sqlite3.Connection | None = None
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            descriptor = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
            os.close(descriptor)
            self._restrict()
            conn = sqlite3.connect(str(self.path), timeout=5.0, isolation_level=None, check_same_thread=False)
            self._conn = conn
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._initialize(conn)
            self._restrict()
        except (OSError, sqlite3.Error) as error:
            self._discard()
            raise BlockStoreError(
                f"could not open the block store: {type(error).__name__}: {error}"
            ) from None
        except BlockStoreError:
            self._discard()
            raise

    # -- BlockStore --------------------------------------------------------------------------

    def record(self, observation: BlockObservation) -> RecordResult | None:
        prepared = prepare(
            observation,
            secrets=self._secrets,
            scrubber=self._scrubber,
            shingle_size=self._shingle_size,
            max_text_bytes=self._max_text_bytes,
        )
        if prepared is None:
            return None
        seen_at = prepared.observed_at or utc_timestamp(self._clock() if self._clock else None)
        with self._lock:
            conn = self._require()
            conn.execute("BEGIN IMMEDIATE")
            try:
                result = self._merge_or_insert(conn, prepared, seen_at)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            return result

    def export_candidates(
        self,
        destination: str | os.PathLike[str] | TextIO,
        *,
        min_occurrences: int = 1,
        layer: int | None = None,
        since: datetime | None = None,
    ) -> int:
        """Write candidates as JSONL, oldest first. A path destination must not exist yet."""
        clauses: list[str] = ["occurrence_count >= ?"]
        params: list[Any] = [min_occurrences]
        if layer is not None:
            clauses.append("layer = ?")
            params.append(layer)
        if since is not None:
            clauses.append("last_seen_at >= ?")
            params.append(utc_timestamp(since))
        # The WHERE clause is assembled from the literal fragments above; every value is a parameter.
        query = (
            "SELECT candidate_id, bundle_id, tool_name, scrubbed_evaluated_text, steering, statutory_anchors, "  # noqa: S608
            "layer, occurrence_count, first_seen_at, last_seen_at, fingerprint, receipt_class "
            f"FROM block_candidates WHERE {' AND '.join(clauses)} ORDER BY first_seen_at, candidate_id"
        )
        if isinstance(destination, (str, os.PathLike)):
            descriptor = os.open(os.fspath(destination), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                return self._export(query, params, handle)
        return self._export(query, params, destination)

    def close(self) -> None:
        with self._lock:
            conn, self._conn = self._conn, None
            if conn is not None:
                conn.close()
        self._restrict()

    # -- extras ------------------------------------------------------------------------------

    def count(self) -> int:
        """Number of stored candidates."""
        with self._lock:
            row = self._require().execute("SELECT COUNT(*) FROM block_candidates").fetchone()
        return int(row[0])

    def __enter__(self) -> SqliteBlockStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"SqliteBlockStore(path={str(self.path)!r}, threshold={self.similarity_threshold})"

    # -- internals ---------------------------------------------------------------------------

    def _require(self) -> sqlite3.Connection:
        if self._conn is None:
            raise BlockStoreError("the block store is closed")
        return self._conn

    def _discard(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            conn.close()

    def _restrict(self) -> None:
        """Keep the database and its sidecar files owner-only."""
        for suffix in ("", *_SIDECARS):
            target = Path(f"{self.path}{suffix}")
            if target.exists():
                with contextlib.suppress(OSError):  # platforms without POSIX modes
                    os.chmod(target, 0o600)

    def _initialize(self, conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN IMMEDIATE")
        try:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > USER_VERSION:
                raise BlockStoreError(
                    f"the block store has schema version {version}; this release reads {USER_VERSION}"
                )
            for statement in filter(None, (part.strip() for part in _TABLES.split(";"))):
                conn.execute(statement)
            expected = {
                "shingle_size": str(self._shingle_size),
                "normalizer_version": str(NORMALIZER_VERSION),
            }
            for key, value in expected.items():
                row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
                if row is None:
                    conn.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (key, value))
                elif row[0] != value:
                    raise BlockStoreError(f"the block store was created with {key}={row[0]}, not {value}")
            if version < USER_VERSION:
                conn.execute(f"PRAGMA user_version = {USER_VERSION}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise

    def _merge_or_insert(self, conn: sqlite3.Connection, block: PreparedBlock, seen_at: str) -> RecordResult:
        existing = conn.execute(
            "SELECT 1 FROM block_candidates WHERE candidate_id = ?", (block.candidate_id,)
        ).fetchone()
        target: tuple[str, float] | None = (block.candidate_id, 1.0) if existing else None
        if target is None:
            rows = conn.execute(
                "SELECT candidate_id, text_sha256, shingles FROM block_candidates WHERE fingerprint = ? "
                "ORDER BY last_seen_at DESC, rowid DESC LIMIT ?",
                (block.fingerprint, self._max_bucket_scan),
            ).fetchall()
            target = best_match(
                block,
                ((row[0], row[1], unpack_shingles(row[2])) for row in rows),
                self.similarity_threshold,
            )
        if target is not None:
            candidate_id, similarity = target
            conn.execute(
                "UPDATE block_candidates SET occurrence_count = occurrence_count + 1, "
                "last_seen_at = MAX(last_seen_at, ?), last_receipt_id = COALESCE(?, last_receipt_id), "
                "receipt_class = COALESCE(?, receipt_class) WHERE candidate_id = ?",
                (seen_at, block.receipt_id, block.receipt_class, candidate_id),
            )
            count = int(
                conn.execute(
                    "SELECT occurrence_count FROM block_candidates WHERE candidate_id = ?", (candidate_id,)
                ).fetchone()[0]
            )
            return RecordResult(candidate_id, count, False, similarity)
        conn.execute(
            "INSERT INTO block_candidates (candidate_id, fingerprint, bundle_id, tool_name, layer, "
            "argument_keys, anchor_or_finding, steering_stem, steering, statutory_anchors, "
            "scrubbed_evaluated_text, text_sha256, shingles, occurrence_count, first_seen_at, "
            "last_seen_at, last_receipt_id, receipt_class) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, "
            "?, ?, ?, ?)",
            (
                block.candidate_id,
                block.fingerprint,
                block.bundle_id,
                block.tool_name,
                block.layer,
                json.dumps(list(block.argument_keys)),
                block.anchor_or_finding,
                block.steering_stem,
                block.steering,
                json.dumps(list(block.statutory_anchors)),
                block.text,
                block.text_sha256,
                pack_shingles(block.shingles),
                seen_at,
                seen_at,
                block.receipt_id,
                block.receipt_class,
            ),
        )
        self._evict(conn)
        return RecordResult(block.candidate_id, 1, True, None)

    def _evict(self, conn: sqlite3.Connection) -> None:
        total = int(conn.execute("SELECT COUNT(*) FROM block_candidates").fetchone()[0])
        if total > self.max_candidates:
            conn.execute(
                "DELETE FROM block_candidates WHERE candidate_id IN (SELECT candidate_id FROM block_candidates "
                "ORDER BY last_seen_at ASC, rowid ASC LIMIT ?)",
                (total - self.max_candidates,),
            )

    def _export(self, query: str, params: list[Any], handle: TextIO) -> int:
        written = 0
        with self._lock:
            cursor = self._require().execute(query, params)
            while rows := cursor.fetchmany(256):
                for row in rows:
                    line = {
                        "schema": SCHEMA,
                        "candidate_id": row[0],
                        "bundle_id": row[1],
                        "tool_name": row[2],
                        "scrubbed_evaluated_text": scrub_for_storage(
                            row[3], self._secrets, scrubber=self._scrubber
                        ),
                        "steering": None
                        if row[4] is None
                        else scrub_for_storage(row[4], self._secrets, scrubber=self._scrubber),
                        "statutory_anchors": json.loads(row[5]),
                        "layer": row[6],
                        "occurrence_count": row[7],
                        "first_seen_at": row[8],
                        "last_seen_at": row[9],
                        "fingerprint": row[10],
                        "receipt_class": row[11],
                    }
                    handle.write(json.dumps(line, sort_keys=True) + "\n")
                    written += 1
        return written
