"""Deferred recording of chunk-filter holds as layer 1 block candidates.

The control path only appends to a bounded queue. A daemon worker, or an explicit :meth:`flush`,
merges identical holds and writes at most one record per distinct hold per interval through
``RoboticsGate.record_local_block``. Without a block store no reporter exists and no thread starts.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ramen_robotics.gate import RoboticsGate

from .model import OPERATIONAL_CODES, SkillEnvelope

REPORT_TOOL_NAME = "chunk_filter"
_DETAIL = {
    "SPEED_EXCEEDED": "chunk speed is above the envelope bound",
    "FORCE_EXCEEDED": "chunk force is above the envelope bound",
    "KEEP_OUT": "chunk path touches a keep-out volume",
    "HUMAN_SEPARATION": "chunk path comes closer to a tracked human than the minimum separation",
    "JOINT_LIMIT": "chunk joint target is outside the limits with margin",
    "NON_FINITE": "chunk holds a value that is not finite",
    "FRAME_MISMATCH": "chunk frame differs from the envelope frame",
    "CHUNK_MALFORMED": "chunk shape or values could not be checked",
}


def _round(value: float) -> float:
    return float(f"{value:.2g}")


@dataclass
class _Entry:
    envelope: SkillEnvelope
    violations: tuple[str, ...]
    peak_speed: float = 0.0
    peak_force: float = 0.0
    steps: int = 0
    pending: int = 0
    last_written: float | None = None


class HoldReporter:
    """Queue holds on the control path; record them off it. Satisfies :class:`~.chunk_filter.HoldSink`."""

    def __init__(
        self,
        gate: RoboticsGate,
        *,
        interval_s: float = 1.0,
        max_pending: int = 256,
        clock: Callable[[], float] = time.monotonic,
        autostart: bool = True,
    ) -> None:
        if not interval_s > 0 or max_pending < 1:
            raise ValueError("interval_s must be > 0 and max_pending >= 1")
        self._gate = gate
        self._interval = interval_s
        self._max = max_pending
        self._clock = clock
        self._queue: deque[tuple[SkillEnvelope, tuple[str, ...], float, float, int]] = deque(
            maxlen=max_pending
        )
        self._entries: dict[tuple[str, tuple[str, ...]], _Entry] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._closed = False
        self.dropped = 0
        self._thread: threading.Thread | None = None
        if autostart:
            self._thread = threading.Thread(target=self._run, name="vla-guard-hold-reporter", daemon=True)
            self._thread.start()

    @classmethod
    def for_gate(cls, gate: RoboticsGate, **options: Any) -> HoldReporter | None:
        """A reporter when the gate has a block store, otherwise ``None`` (nothing to start)."""
        return cls(gate, **options) if gate.block_store is not None else None

    def offer(
        self,
        envelope: SkillEnvelope,
        violations: tuple[str, ...],
        peak_speed: float,
        peak_force: float,
        steps: int,
    ) -> None:
        """Hot path: one filter, one bounded append. Situational holds (no envelope, expiry) are not queued."""
        if self._closed:
            return
        recordable = tuple(v for v in violations if v not in OPERATIONAL_CODES)
        if not recordable:
            return
        if len(self._queue) >= self._max:
            self.dropped += 1
        self._queue.append((envelope, recordable, peak_speed, peak_force, steps))

    def flush(self) -> int:
        """Write every pending hold now. Returns how many records were written."""
        with self._lock:
            self._absorb()
            return self._write(force=True)

    def drain(self) -> int:
        """One worker pass: write the holds whose interval has elapsed. Returns how many records were written."""
        with self._lock:
            self._absorb()
            return self._write(force=False)

    def close(self) -> None:
        """Stop the worker and write what is pending. Idempotent."""
        self._closed = True
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=5.0)
        self.flush()

    def __enter__(self) -> HoldReporter:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # -- internals -----------------------------------------------------------------------------

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self.drain()

    def _absorb(self) -> None:
        while True:
            try:
                envelope, violations, speed, force, steps = self._queue.popleft()
            except IndexError:
                return
            key = (envelope.envelope_id, violations)
            entry = self._entries.get(key)
            if entry is None:
                entry = self._entries[key] = _Entry(envelope, violations)
            entry.pending += 1
            entry.peak_speed = max(entry.peak_speed, speed)
            entry.peak_force = max(entry.peak_force, force)
            entry.steps = max(entry.steps, steps)

    def _write(self, *, force: bool) -> int:
        now = self._clock()
        written = 0
        for entry in self._entries.values():
            if entry.pending == 0:
                continue
            if not force and entry.last_written is not None and now - entry.last_written < self._interval:
                continue
            envelope = entry.envelope
            arguments = {
                "skill": {
                    "robot_id": envelope.robot_id,
                    "action_type": envelope.action_type,
                    "target": envelope.target,
                    "destination": envelope.destination,
                    "origin": envelope.origin,
                },
                "limits": {
                    "max_tcp_speed_mps": envelope.max_tcp_speed_mps,
                    "max_force": envelope.max_force,
                    "min_human_separation_m": envelope.min_human_separation_m,
                },
                "chunk": {
                    "steps": entry.steps,
                    "peak_speed_mps": _round(entry.peak_speed),
                    "peak_force": _round(entry.peak_force),
                },
            }
            findings = [
                {"code": code, "check": REPORT_TOOL_NAME, "detail": _DETAIL.get(code, "chunk was held")}
                for code in entry.violations
            ]
            self._gate.record_local_block(REPORT_TOOL_NAME, arguments, findings)
            entry.pending = 0
            entry.last_written = now
            written += 1
        stale_after = 60 * self._interval
        self._entries = {
            key: entry
            for key, entry in self._entries.items()
            if entry.pending or entry.last_written is None or now - entry.last_written < stale_after
        }
        return written


__all__ = ["REPORT_TOOL_NAME", "HoldReporter"]
