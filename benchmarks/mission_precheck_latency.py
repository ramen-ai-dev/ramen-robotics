"""Latency of the mission Layer 1 checks on the reference plan shape. Offline: no network, no live calls.

Reference shape: a 16-waypoint route, a geofence with one keep-in box and nine keep-out volumes (six
spheres, two boxes and one concave polygon prism), the platform envelope, telemetry and a signed
authority token that is verified on every call.

    python benchmarks/mission_precheck_latency.py
    python benchmarks/mission_precheck_latency.py --runs 20000 --assert-p99-ms 2.0

Prints the median (p50), p99 and maximum of ``check_plan`` in microseconds and milliseconds.
"""

from __future__ import annotations

import argparse
import gc
import platform
import statistics
import sys
import time
from collections.abc import Sequence
from dataclasses import replace

from ramen_robotics.mission_and_data import (
    Geofence,
    KeepOutBox,
    KeepOutSphere,
    MissionGateConfig,
    MissionPlan,
    PayloadSpec,
    PlatformLimits,
    PlatformSnapshot,
    PrismVolume,
    Waypoint,
    check_plan,
)
from ramen_robotics.workcell_gate import EvidenceIssuer

WAYPOINTS = 16
NOW = 1_800_000_000.0


def reference() -> tuple[MissionPlan, PlatformSnapshot, MissionGateConfig]:
    issuer = EvidenceIssuer("bench-authority")
    spheres = tuple(
        KeepOutSphere((60.0 + 70.0 * i, 400.0 + 25.0 * i, 20.0), 12.0, f"sphere-{i}") for i in range(6)
    )
    boxes = (
        KeepOutBox((300.0, 40.0, 0.0), (340.0, 80.0, 60.0), "box-0"),
        KeepOutBox((420.0, 420.0, 0.0), (460.0, 460.0, 60.0), "box-1"),
    )
    prism = PrismVolume(
        ((500.0, 100.0), (560.0, 100.0), (560.0, 160.0), (530.0, 130.0), (500.0, 160.0)), 0.0, 60.0, "prism"
    )
    geofence = Geofence(
        "GF-BENCH",
        "bench-frame",
        keep_in=(KeepOutBox((0.0, 0.0, 0.0), (600.0, 600.0, 100.0), "area"),),
        keep_out=(*spheres, *boxes, prism),
    )
    config = MissionGateConfig(
        PlatformLimits(15.0, 0.0, 80.0, 5.0, 20.0, 3.0, clearance_m=2.0),
        {geofence.geofence_id: geofence},
        issuer.pin(),
    )
    waypoints = tuple(
        Waypoint(f"wp{i}", 10.0 + 30.0 * i, 10.0 + 8.0 * (i % 4), 30.0 + (i % 3)) for i in range(WAYPOINTS)
    )
    plan = MissionPlan(
        mission_id="M-BENCH",
        platform_id="PLAT-BENCH",
        frame_id="bench-frame",
        waypoints=waypoints,
        geofence_id="GF-BENCH",
        payload=PayloadSpec("sealed sample case", 2.0),
        max_speed_mps=8.0,
        min_human_separation_m=5.0,
        energy_required_wh=40.0,
    )
    signed = replace(plan, authority_token=issuer.issue({**plan.authority_claims(), "exp": NOW + 600.0}))
    return signed, PlatformSnapshot("PLAT-BENCH", NOW, 120.0), config


def measure(runs: int) -> list[float]:
    """Per-call durations of ``check_plan`` in milliseconds, after a warm-up."""
    plan, snapshot, config = reference()
    for _ in range(200):
        assert check_plan(plan, snapshot, config, now=NOW).findings == ()
    timings: list[float] = []
    gc.collect()
    gc.disable()
    try:
        for _ in range(runs):
            started = time.perf_counter()
            check_plan(plan, snapshot, config, now=NOW)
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
    parser = argparse.ArgumentParser(description="Mission pre-check latency on the reference plan shape")
    parser.add_argument("--runs", type=int, default=5000, help="measured calls (default 5000)")
    parser.add_argument("--assert-p99-ms", type=float, default=None, help="exit 1 when p99 is not below this")
    arguments = parser.parse_args(argv)
    if arguments.runs < 100:
        parser.error("--runs must be at least 100")
    stats = summarize(measure(arguments.runs))
    print(
        f"python {platform.python_version()} {platform.machine()} | {WAYPOINTS} waypoints, 9 keep-out volumes, signed authority"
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
