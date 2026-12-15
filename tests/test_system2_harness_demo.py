"""Offline tests for ``demos/system2_harness_demo/cli.py``."""

from __future__ import annotations

from pathlib import Path

from demos.system2_harness_demo.cli import main, run_demo


def test_system2_harness_demo_local_runs_offline(tmp_path: Path) -> None:
    results = run_demo(["--local", "--work-dir", str(tmp_path)])
    by_name = {item.name: item for item in results}

    assert set(by_name) == {"nav_autonomous_reroute", "vla_speed_derate", "estop_tool_masking"}

    nav = by_name["nav_autonomous_reroute"]
    assert nav.status == "COMPLETED"
    assert nav.repair_loops == 1
    assert nav.executed_count == 1
    assert nav.checkpoint_count == 1

    skill = by_name["vla_speed_derate"]
    assert skill.status == "COMPLETED"
    assert skill.repair_loops == 1
    assert skill.blocked_codes == ("SPEED_ABOVE_SITE_LIMIT",)
    assert skill.executed_count == 1
    assert skill.checkpoint_count == 1

    estop = by_name["estop_tool_masking"]
    assert estop.status == "COMPLETED"
    assert estop.executed_count == 0
    assert estop.seen_tools[0] == ("inspect_envelope",)


def test_system2_harness_demo_cli_exit_zero(tmp_path: Path, capsys: object) -> None:
    code = main(["--local", "--work-dir", str(tmp_path)])
    assert code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "nav_autonomous_reroute" in captured.out
    assert "vla_speed_derate" in captured.out
    assert "estop_tool_masking" in captured.out
