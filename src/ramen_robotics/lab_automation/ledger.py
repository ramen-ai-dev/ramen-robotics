"""VesselStateLedger protocol and standard-library SQLite implementation.

Stores cumulative vessel contents, hazard classes, wash status, exact Decimal volumes,
registered protocols, approved LIMS egress domains, monotonic revisions, and single-use
Ed25519 approval digests in WAL mode with owner-only permissions (0o700 directory, 0o600 file).
"""

from __future__ import annotations

import contextlib
import math
import os
import sqlite3
import threading
from pathlib import Path
from typing import Protocol, runtime_checkable

from ._sqlite_codec import (
    PROTOCOL_SELECT,
    SCHEMA_SQL,
    USER_VERSION,
    VESSEL_SELECT,
    row_to_protocol,
    row_to_vessel,
    write_protocol,
    write_vessel,
)
from .model import ProtocolRecord, VesselRecord

DEFAULT_BUSY_TIMEOUT_S = 1.0
_SIDECARS = ("-wal", "-shm", "-journal")


class LedgerError(RuntimeError):
    """Raised when the vessel state ledger cannot read or persist state."""


class RevisionConflictError(LedgerError):
    """Raised when a commit's expected revision no longer matches the ledger."""


class DuplicateApprovalError(LedgerError):
    """Raised when a single-use approval digest has already been consumed."""


@runtime_checkable
class VesselStateLedger(Protocol):
    """State contract for laboratory vessel history, protocols, LIMS hosts, and approvals."""

    def revision(self) -> int: ...

    def get_vessel(self, vessel_id: str) -> VesselRecord | None: ...

    def upsert_vessel(self, vessel: VesselRecord) -> int: ...

    def get_protocol(self, protocol_id: str) -> ProtocolRecord | None: ...

    def register_protocol(self, protocol: ProtocolRecord) -> int: ...

    def list_lims_domains(self) -> frozenset[str]: ...

    def register_lims_domain(self, domain: str) -> int: ...

    def is_approval_consumed(self, token_digest: str) -> bool: ...

    def is_step_committed(self, step_id: str) -> bool: ...

    def apply_step_commit(
        self,
        *,
        step_id: str,
        expected_revision: int,
        source_update: VesselRecord | None,
        target_update: VesselRecord | None,
        approval_digest: str | None,
        committed_at: float,
    ) -> int: ...

    def close(self) -> None: ...


class SqliteVesselStateLedger:
    """Thread-safe SQLite vessel state ledger with WAL mode and 0o700/0o600 permissions."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        busy_timeout_s: float = DEFAULT_BUSY_TIMEOUT_S,
    ) -> None:
        if (
            isinstance(busy_timeout_s, bool)
            or not isinstance(busy_timeout_s, (int, float))
            or not math.isfinite(busy_timeout_s)
            or busy_timeout_s < 0
        ):
            raise ValueError("busy_timeout_s must be finite and >= 0")
        self.path = Path(path)
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not self.path.parent.is_symlink():
                with contextlib.suppress(OSError):
                    os.chmod(self.path.parent, 0o700)
            open_flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(self.path, open_flags, 0o600)
            try:
                fchmod = getattr(os, "fchmod", None)
                if callable(fchmod):
                    with contextlib.suppress(OSError):
                        fchmod(fd, 0o600)
            finally:
                os.close(fd)
            self._restrict()
            conn = sqlite3.connect(
                str(self.path),
                timeout=float(busy_timeout_s),
                isolation_level=None,
                check_same_thread=False,
            )
            self._conn = conn
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._initialize(conn)
            self._restrict()
        except (OSError, sqlite3.Error) as error:
            self._discard()
            raise LedgerError(f"could not open vessel ledger: {type(error).__name__}: {error}") from None

    def __enter__(self) -> SqliteVesselStateLedger:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        with self._lock:
            conn, self._conn = self._conn, None
            if conn is not None:
                conn.close()
        self._restrict()

    def revision(self) -> int:
        with self._lock:
            return self._read_revision(self._require())

    def get_vessel(self, vessel_id: str) -> VesselRecord | None:
        clean = vessel_id.strip()
        if not clean:
            return None
        with self._lock:
            row = self._require().execute(VESSEL_SELECT, (clean,)).fetchone()
        return None if row is None else row_to_vessel(row)

    def upsert_vessel(self, vessel: VesselRecord) -> int:
        with self._lock:
            conn = self._require()
            conn.execute("BEGIN IMMEDIATE")
            try:
                new_rev = self._read_revision(conn) + 1
                write_vessel(conn, vessel, new_rev)
                self._write_revision(conn, new_rev)
                conn.execute("COMMIT")
                return new_rev
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def get_protocol(self, protocol_id: str) -> ProtocolRecord | None:
        clean = protocol_id.strip()
        if not clean:
            return None
        with self._lock:
            row = self._require().execute(PROTOCOL_SELECT, (clean,)).fetchone()
        return None if row is None else row_to_protocol(row)

    def register_protocol(self, protocol: ProtocolRecord) -> int:
        with self._lock:
            conn = self._require()
            conn.execute("BEGIN IMMEDIATE")
            try:
                new_rev = self._read_revision(conn) + 1
                write_protocol(conn, protocol)
                self._write_revision(conn, new_rev)
                conn.execute("COMMIT")
                return new_rev
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def list_lims_domains(self) -> frozenset[str]:
        with self._lock:
            rows = self._require().execute("SELECT domain FROM lims_domains").fetchall()
        return frozenset(str(row[0]).strip().lower() for row in rows)

    def register_lims_domain(self, domain: str) -> int:
        clean = domain.strip().lower()
        if not clean:
            raise ValueError("LIMS domain must be non-blank")
        with self._lock:
            conn = self._require()
            conn.execute("BEGIN IMMEDIATE")
            try:
                new_rev = self._read_revision(conn) + 1
                conn.execute("INSERT OR IGNORE INTO lims_domains (domain) VALUES (?)", (clean,))
                self._write_revision(conn, new_rev)
                conn.execute("COMMIT")
                return new_rev
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def is_approval_consumed(self, token_digest: str) -> bool:
        with self._lock:
            row = (
                self._require()
                .execute("SELECT 1 FROM consumed_approvals WHERE token_sha256 = ?", (token_digest,))
                .fetchone()
            )
        return row is not None

    def is_step_committed(self, step_id: str) -> bool:
        clean = step_id.strip()
        if not clean:
            return False
        with self._lock:
            row = (
                self._require()
                .execute("SELECT 1 FROM committed_steps WHERE step_id = ? COLLATE NOCASE", (clean,))
                .fetchone()
            )
        return row is not None

    def apply_step_commit(
        self,
        *,
        step_id: str,
        expected_revision: int,
        source_update: VesselRecord | None,
        target_update: VesselRecord | None,
        approval_digest: str | None,
        committed_at: float,
    ) -> int:
        clean_step = step_id.strip()
        if not clean_step:
            raise LedgerError("step_id must be non-blank")
        with self._lock:
            conn = self._require()
            conn.execute("BEGIN IMMEDIATE")
            try:
                current = self._read_revision(conn)
                if current != expected_revision:
                    raise RevisionConflictError(
                        f"ledger revision changed from {expected_revision} to {current}"
                    )
                if (
                    conn.execute(
                        "SELECT 1 FROM committed_steps WHERE step_id = ? COLLATE NOCASE", (clean_step,)
                    ).fetchone()
                    is not None
                ):
                    raise LedgerError(f"step {clean_step!r} was already committed")
                if approval_digest is not None:
                    exists = conn.execute(
                        "SELECT 1 FROM consumed_approvals WHERE token_sha256 = ?", (approval_digest,)
                    ).fetchone()
                    if exists is not None:
                        raise DuplicateApprovalError("single-use approval token was already consumed")
                    conn.execute(
                        "INSERT INTO consumed_approvals (token_sha256, step_id, consumed_at) "
                        "VALUES (?, ?, ?)",
                        (approval_digest, clean_step, float(committed_at)),
                    )
                new_rev = current + 1
                if source_update is not None:
                    write_vessel(conn, source_update, new_rev)
                if target_update is not None:
                    write_vessel(conn, target_update, new_rev)
                conn.execute(
                    "INSERT INTO committed_steps (step_id, ledger_revision, committed_at) VALUES (?, ?, ?)",
                    (clean_step, new_rev, float(committed_at)),
                )
                self._write_revision(conn, new_rev)
                conn.execute("COMMIT")
                return new_rev
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def _require(self) -> sqlite3.Connection:
        if self._conn is None:
            raise LedgerError("vessel ledger is closed")
        return self._conn

    def _discard(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            conn.close()

    def _restrict(self) -> None:
        for suffix in ("", *_SIDECARS):
            target = Path(f"{self.path}{suffix}")
            if target.exists() and not target.is_symlink():
                with contextlib.suppress(OSError):
                    os.chmod(target, 0o600)

    def _initialize(self, conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN IMMEDIATE")
        try:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > USER_VERSION:
                raise LedgerError(f"unsupported ledger schema version {version}")
            for stmt in filter(None, (part.strip() for part in SCHEMA_SQL.split(";"))):
                conn.execute(stmt)
            row = conn.execute("SELECT value FROM ledger_meta WHERE key = 'revision'").fetchone()
            if row is None:
                conn.execute("INSERT INTO ledger_meta (key, value) VALUES ('revision', '0')")
            if version < USER_VERSION:
                conn.execute(f"PRAGMA user_version = {USER_VERSION}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise

    @staticmethod
    def _read_revision(conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT value FROM ledger_meta WHERE key = 'revision'").fetchone()
        return int(row[0]) if row is not None else 0

    @staticmethod
    def _write_revision(conn: sqlite3.Connection, revision: int) -> None:
        conn.execute(
            "INSERT OR REPLACE INTO ledger_meta (key, value) VALUES ('revision', ?)", (str(revision),)
        )
