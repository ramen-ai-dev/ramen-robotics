"""Latency of the System 1 chunk filter on the reference chunk shape. Offline: no network, no live calls.

Reference shape: a 7-joint arm, 50-step chunks, 8 keep-out volumes (6 spheres, 2 boxes) and 2 tracked
humans, with commanded speeds and forces checked on every step.

    python benchmarks/chunk_filter_latency.py
    python benchmarks/chunk_filter_latency.py --runs 20000 --assert-p99-ms 1.0

Prints the median (p50), p99 and maximum of ``filter_chunk`` in microseconds and milliseconds.
"""

from __future__ import annotations

import argparse
import gc
import platform
import statistics
import sys
import time
from collections.abc import Sequence

from ramen_robotics.vla_guard import (
    ActionChunk,
    ChunkFilter,
    EnvelopeSlot,
    KeepOutBox,
    KeepOutSphere,
    RobotState,
    SkillEnvelope,
    TrackedObject,
)
from ramen_robotics.vla_guard.chunk_filter import ISSUER

STEPS, JOINTS, DT = 50, 7, 0.02


def reference_envelope(now: float) -> SkillEnvelope:
    spheres = tuple(KeepOutSphere((1.0 + 0.3 * i, 0.9 + 0.1 * i, 0.4), 0.12) for i in range(6))
    boxes = (KeepOutBox((-1.0, 1.5, 0.0), (-0.5, 2.0, 0.5)), KeepOutBox((0.0, 0.4, 0.4), (0.2, 0.6, 0.6)))
    return SkillEnvelope(
        envelope_id="bench",
        skill_id="bench",
        receipt_id="bench",
        receipt_class="production",
        payload_sha256="0" * 64,
        robot_id="ARM-BENCH-01",
        action_type="PICK_AND_PLACE",
        target="part",
        destination="fixture",
        origin="benchmark",
        frame_id="base",
        max_tcp_speed_mps=2.0,
        max_force=50.0,
        min_human_separation_m=0.5,
        keep_out=(*spheres, *boxes),
        joint_limits=tuple((-2.8, 2.8) for _ in range(JOINTS)),
        joint_margin=0.05,
        max_perception_age_s=0.25,
        allow_speed_clamp=False,
        allow_joint_clamp=False,
        issued_at=now,
        expires_at=now + 1e9,
    )


def reference_chunk() -> tuple[ActionChunk, RobotState]:
    start = (0.3, 0.0, 0.5)
    step = 0.4 * DT
    positions = tuple((start[0], start[1] - step * (i + 1), start[2]) for i in range(STEPS))
    joints = tuple(tuple(0.1 * (j + 1) for j in range(JOINTS)) for _ in range(STEPS))
    chunk = ActionChunk(
        "base", DT, positions, joint_positions=joints, tcp_speeds_mps=(0.4,) * STEPS, forces=(5.0,) * STEPS
    )
    humans = (TrackedObject("person-1", (2.0, -1.0, 0.5)), TrackedObject("person-2", (-1.5, 1.0, 0.5)))
    return chunk, RobotState(tcp_position=start, perceived_at=0.0, humans=humans)


def measure(runs: int) -> list[float]:
    """Per-call durations of ``filter_chunk`` in milliseconds, after a warm-up."""
    slot = EnvelopeSlot()
    slot.install(reference_envelope(0.0), issuer=ISSUER)
    chunk_filter = ChunkFilter(slot, clock=lambda: 0.0)
    chunk, state = reference_chunk()
    for _ in range(200):
        assert chunk_filter.filter_chunk(chunk, state).action == "pass"
    timings: list[float] = []
    gc.collect()
    gc.disable()
    try:
        for _ in range(runs):
            started = time.perf_counter()
            chunk_filter.filter_chunk(chunk, state)
            timings.append((time.perf_counter() - started) * 1000.0)
    finally:
        gc.enable()
    return timings


def summarize(timings: Sequence[float]) -> dict[str, float]:
    ordered = sorted(timings)
    return {
        "p50_ms": statistics.median(ordered),
        "p99_ms": ordered[min(len(ordered) - 1, int(len(ordered) * 0.99))],
        "max_ms": ordered[-1],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chunk filter latency on the reference chunk shape")
    parser.add_argument("--runs", type=int, default=5000, help="measured calls (default 5000)")
    parser.add_argument("--assert-p99-ms", type=float, default=None, help="exit 1 when p99 is not below this")
    arguments = parser.parse_args(argv)
    if arguments.runs < 100:
        parser.error("--runs must be at least 100")
    stats = summarize(measure(arguments.runs))
    print(
        f"python {platform.python_version()} {platform.machine()} | {STEPS} steps, {JOINTS} joints, 8 volumes, 2 humans"
    )
    print(f"runs={arguments.runs} live_calls=0")
    for name, value in stats.items():
        print(f"{name[:-3]:<4} {value * 1000.0:9.1f} us  {value:8.4f} ms")
    if arguments.assert_p99_ms is not None and not stats["p99_ms"] < arguments.assert_p99_ms:
        print(f"p99 {stats['p99_ms']:.4f} ms is not below {arguments.assert_p99_ms} ms", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
