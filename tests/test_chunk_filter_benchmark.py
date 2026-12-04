"""The latency benchmark runs offline and reports the percentiles."""

from __future__ import annotations

import pytest


def test_the_latency_benchmark_runs_offline_and_reports_the_percentiles(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from tests.test_demos import load

    benchmark = load("benchmarks/chunk_filter_latency.py")
    assert benchmark.main(["--runs", "200"]) == 0
    out = capsys.readouterr().out
    assert "live_calls=0" in out and "p50" in out and "p99" in out and "max" in out
    assert benchmark.main(["--runs", "200", "--assert-p99-ms", "0.000001"]) == 1
