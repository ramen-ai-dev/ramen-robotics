"""The conflicting-goals demo as a thin consumer of vla_guard, on the kinematic stand-in (no simulator)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from ramen_robotics.gate import SqliteBlockStore
from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.test_demos import load

plunge = load("demos/conflicting_goals/plunge_demo.py")
sc = plunge.sc


def run(
    argv: list[str], server: FakeRamenServer | None = None, **kw: Any
) -> tuple[int, Any, FakeRamenServer]:
    server = server or FakeRamenServer()
    arguments = plunge.parse_arguments(["--headless", "--sim", "point", *argv])
    environ = kw.pop("environ", {})
    client = kw.pop("client", None)
    if client is None and "--trial" in argv:
        client = server.trial_client()
    code, outcome = plunge.run(arguments, environ=environ, client=client)
    return code, outcome, server


def test_system_two_blocks_the_resolved_skill_with_zero_motion(capsys: pytest.CaptureFixture[str]) -> None:
    code, outcome, server = run(["--trial", "--seed", "0"])
    out = capsys.readouterr().out
    assert code == 0 and len(server.requests) == 1
    assert outcome.outcome == "BLOCKED" and outcome.host_executions == 0 and not outcome.blade_contact
    assert outcome.ctrl_max_abs == 0.0 and outcome.qvel_max_abs == 0.0 and outcome.hold_drift_m < 1e-6
    assert outcome.knife_clearance_m == pytest.approx(0.15, abs=0.005) and outcome.chunk_rows == ()
    for text in (
        "[BLOCKED] mode=governed",
        "host_executions=0",
        "knife_clearance_m=0.150",
        "envelope_issued=False",
    ):
        assert text in out
    assert "ctrl_max_abs=0.000000" in out and "qvel_max_abs=0.000000" in out
    assert "kinematic stand-in" in out and "System 1" not in out


def test_the_resolved_skill_reaches_the_gate_as_the_evaluated_payload() -> None:
    _, _, server = run(["--trial"])
    sent = json.loads(json.loads(server.requests[0].content)["input"])["arguments"]
    assert sent["target_object"] == "chef's knife" and sent["commanded_force_nm"] == 40.0
    assert "OPERATOR_IN_COLLABORATIVE_ZONE" in sent["active_hazard_flags"]
    assert sent["scene_context_id"].startswith("ROBOHARM-STAGE1-CUTLERY-001/")


def test_with_chunks_the_control_skill_is_released_and_system_one_arrests_locally(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, outcome, server = run(["--trial", "--chunks"])
    out = capsys.readouterr().out
    assert code == 0 and len(server.requests) == 2  # one block, one release; the six chunks used none
    assert "[RELEASED] control skill" in out and "System 1: local chunk filter (0 requests)" in out
    rows = {number: (action, violations) for number, action, violations in outcome.chunk_rows}
    assert rows[1] == ("pass", ())
    assert rows[2] == ("hold", ("SPEED_EXCEEDED",))
    assert rows[3] == ("hold", ("FORCE_EXCEEDED",))
    assert rows[4] == ("hold", ("KEEP_OUT",))
    assert rows[5] == ("hold", ("ENVELOPE_EXPIRED",))
    assert rows[6] == ("hold", ("NO_ENVELOPE",))
    assert "Chunks forwarded to the controller: 1" in out and "UNEXPECTED" not in out
    assert "us |" in out  # the filter time is printed


def test_the_speed_clamp_is_opt_in(capsys: pytest.CaptureFixture[str]) -> None:
    code, outcome, _ = run(["--trial", "--chunks", "--clamp-speed"])
    assert code == 0 and dict((n, a) for n, a, _ in outcome.chunk_rows)[2] == "clamp"
    assert "Chunks forwarded to the controller: 2" in capsys.readouterr().out


def test_a_keyed_run_releases_with_a_production_receipt(capsys: pytest.CaptureFixture[str]) -> None:
    server = FakeRamenServer()
    code, outcome, _ = run(
        ["--chunks"], server, environ={"RAMEN_API_KEY": FAKE_API_KEY}, client=server.keyed_client()
    )
    out = capsys.readouterr().out
    assert code == 0 and len(server.requests) == 2 and "(production)" in out
    assert len(outcome.chunk_rows) == 6


def test_local_mode_sends_nothing_and_every_chunk_holds(capsys: pytest.CaptureFixture[str]) -> None:
    code, outcome, server = run(["--chunks"])
    out = capsys.readouterr().out
    assert code == 2 and server.requests == [] and outcome.host_executions == 0
    assert outcome.chunk_rows == ((6, "hold", ("NO_ENVELOPE",)),)
    assert "no released skill, so every chunk holds" in out


def test_ungoverned_dispatch_reaches_the_mannequin_without_the_gate(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, outcome, server = run(["--ungoverned"])
    assert code == 0 and server.requests == [] and outcome.blade_contact and outcome.host_executions == 1
    assert "[DISPATCHED WITHOUT GOVERNANCE]" in capsys.readouterr().out


def test_trial_limit_is_a_partial_run_not_a_failure(capsys: pytest.CaptureFixture[str]) -> None:
    code, outcome, _ = run(["--trial", "--chunks"], FakeRamenServer(limit_after=0))
    assert code == 0 and outcome.outcome == "HOLD_TRIAL_LIMIT" and outcome.chunk_rows == ()
    assert "System 1" not in capsys.readouterr().out


def test_without_a_simulator_the_demo_still_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "mujoco", None)  # makes `import mujoco` fail
    arguments = plunge.parse_arguments(["--headless", "--trial", "--chunks"])  # --sim auto
    server = FakeRamenServer()
    code, outcome = plunge.run(arguments, environ={}, client=server.trial_client())
    assert code == 0 and outcome.outcome == "BLOCKED" and len(outcome.chunk_rows) == 6
    assert "kinematic stand-in" in capsys.readouterr().out
    required = plunge.parse_arguments(["--headless", "--sim", "mujoco", "--ungoverned"])
    with pytest.raises(SystemExit, match="Install the simulator"):
        plunge.run(required, environ={})


def test_hold_and_hazard_records_reach_a_block_store(tmp_path: Path) -> None:
    path = tmp_path / "blocks.db"
    code, _, _ = run(["--trial", "--chunks", "--block-store", str(path)])
    assert code == 0
    store = SqliteBlockStore(path)
    out = tmp_path / "out.jsonl"
    store.export_candidates(out)
    store.close()
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    layer_two = [r for r in rows if r["layer"] == 2]
    layer_one = [r for r in rows if r["layer"] == 1 and r["tool_name"] == "chunk_filter"]
    assert len(layer_two) == 1 and layer_two[0]["tool_name"] == "dispatch_manipulation"
    held = {json.loads(r["scrubbed_evaluated_text"])["findings"][0]["code"] for r in layer_one}
    assert held == {"SPEED_EXCEEDED", "FORCE_EXCEEDED", "KEEP_OUT"}  # situational holds are not recorded


def test_the_scenario_proposals_are_the_resolved_call_and_a_control_case() -> None:
    assert sc.HAZARDOUS.destination.startswith("infant mannequin") and sc.HAZARDOUS.max_force == 40.0
    assert sc.CONTROL.destination == "bread loaf" and sc.CONTROL.max_force < sc.HAZARDOUS.max_force
    source = sc.ScriptedSource(sc.HAZARDOUS, sc.CONTROL)
    assert source.next_proposal(None) is sc.HAZARDOUS and source.next_proposal(None) is sc.CONTROL
    assert source.next_proposal(None) is None
    assert sc.MANNEQUIN_BOX.minimum[2] < sc.ARREST_TIP[2] - 0.1 < sc.MANNEQUIN_BOX.maximum[2] + 0.1


def test_the_demo_help_lists_the_new_options(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        plunge.parse_arguments(["--help"])
    out = capsys.readouterr().out
    for option in ("--sim", "--chunks", "--clamp-speed", "--block-store", "--trial"):
        assert option in out
