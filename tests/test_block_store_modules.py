"""Modules that report local holds to the gate's block store: workcell_gate and ros2_bridge."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from ramen_robotics.gate import Outcome, RoboticsGate
from ramen_robotics.workcell_gate import BatchStart, DataEgressRequest, StaticStateProvider, WorkcellGate
from tests.fakes import FakeRamenServer
from tests.test_block_store import KEYED, make_store, rows
from tests.test_workcell_gate_generic import PROCESS, machine_profile, machine_snapshot, order


def workcell_with_store(tmp_path: Path, store: Any) -> tuple[WorkcellGate, StaticStateProvider, Any]:
    from demos.industrial_packaging.packaging_cell_demo import make_host_tools

    from ramen_robotics.workcell_gate import EvidenceIssuer

    mes = EvidenceIssuer("mes-1")
    server = FakeRamenServer()
    gate = RoboticsGate(
        make_host_tools([]),
        config=KEYED,
        client=server.keyed_client(),
        audit_path=str(tmp_path / "receipts.jsonl"),
        block_store=store,
    )
    provider = StaticStateProvider(machine_snapshot(), restamp=False)
    workcell = WorkcellGate(
        machine_profile(mes),
        gate,
        provider,
        journal_path=tmp_path / "workcell.jsonl",
        receipts_path=tmp_path / "receipts.jsonl",
    )
    return workcell, provider, mes


def test_workcell_local_holds_are_recorded_as_layer_one(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    workcell, provider, mes = workcell_with_store(tmp_path, store)
    provider.set(machine_snapshot(mounted_tool_id="TOOL-OTHER"))
    held = workcell.submit(order(mes))
    assert held.outcome is Outcome.LOCAL_BLOCK
    workcell.submit(order(mes))  # the same hold again
    workcell.submit(DataEgressRequest(PROCESS, "https://example.net/upload", ("program",)))
    stored = rows(store, tmp_path)
    assert len(stored) == 2 and all(row["layer"] == 1 for row in stored)
    by_tool = {row["tool_name"]: row for row in stored}
    batch = by_tool["dispatch_manipulation"]
    assert batch["occurrence_count"] == 2 and "TOOLING_MISMATCH" in batch["scrubbed_evaluated_text"]
    assert "local:DataEgressRequest" in by_tool
    assert '"work_order_token_sha256":"[redacted]"' in batch["scrubbed_evaluated_text"]


def test_workcell_operational_findings_are_not_recorded(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    workcell, provider, mes = workcell_with_store(tmp_path, store)
    provider.set(machine_snapshot(taken_at=time.time() - 3600))
    stale = workcell.submit(order(mes))
    assert "SNAPSHOT_STALE" in stale.codes and store.count() == 0


def test_workcell_released_requests_and_missing_stores_record_nothing(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    workcell, provider, mes = workcell_with_store(tmp_path, store)
    provider.set(machine_snapshot())
    assert workcell.submit(order(mes)).outcome is Outcome.RELEASED
    assert store.count() == 0
    bare, bare_provider, bare_mes = workcell_with_store(tmp_path / "bare", None)
    bare_provider.set(machine_snapshot(mounted_tool_id="TOOL-OTHER"))
    assert bare.submit(order(bare_mes)).outcome is Outcome.LOCAL_BLOCK
    assert isinstance(order(bare_mes), BatchStart)


def test_navigation_gate_local_holds_are_recorded(tmp_path: Path) -> None:
    from ramen_robotics.ros2_bridge import NAV_TOOL_NAME
    from tests.fakes_nav2 import make_goal
    from tests.test_ros2_bridge_gate import Harness, snapshot

    store = make_store(tmp_path)
    harness = Harness(tmp_path, block_store=store)
    harness.state.set(snapshot())  # no zone status at all: a layer 1 hold
    decision = harness.gate.submit(make_goal("g-1"))
    assert decision.outcome is Outcome.LOCAL_BLOCK and harness.server.requests == []
    (row,) = rows(store, tmp_path)
    assert row["layer"] == 1 and "ZONE_STATUS_MISSING" in row["scrubbed_evaluated_text"]
    assert row["tool_name"] == NAV_TOOL_NAME
    harness.state.set(snapshot())
    harness.gate.submit(make_goal("g-2"))
    (again,) = rows(store, tmp_path)
    assert again["occurrence_count"] == 2
