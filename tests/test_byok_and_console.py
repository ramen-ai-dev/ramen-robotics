"""Offline tests for BYOK pass-through, Operator Console API, and clip recorder CLI."""

from __future__ import annotations

import io
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from demos.simulator import record_clips, server, session
from langchain_core.tools import tool
from ramen_ai import RamenClient

from ramen_robotics.gate import (
    GateConfig,
    GateConfigError,
    GatePolicy,
    Outcome,
    RoboticsGate,
    SqliteBlockStore,
    resolve_config,
)
from tests.fakes import FAKE_API_KEY, FakeRamenServer, signed_receipt

FAKE_PROVIDER_KEY = "prov-byok-secret-0123456789abcdef"
PORT = 8780
HOST = {"Host": f"127.0.0.1:{PORT}"}
TOKEN = "console-test-token-0123456789"
POST = {**HOST, "X-Simulator-Token": TOKEN}


@tool
def dispatch_manipulation(
    robot_id: str,
    action_type: str,
    target_object: str,
    destination_target: str,
    commanded_velocity_mps: float,
    commanded_force_nm: float,
    human_proximity_meters: float,
    active_hazard_flags: list[str],
    scene_context_id: str,
) -> str:
    """Fake manipulation tool."""
    return f"ok:{scene_context_id}"


@tool
def custom_action(target: str) -> str:
    """Fake custom tool."""
    return f"custom:{target}"


def _valid_manip_payload() -> dict[str, Any]:
    return {
        "robot_id": "ARM-01",
        "action_type": "PICK_AND_PLACE",
        "target_object": "steel_bracket",
        "destination_target": "fixture_a",
        "commanded_velocity_mps": 0.2,
        "commanded_force_nm": 12.0,
        "human_proximity_meters": 2.0,
        "active_hazard_flags": [],
        "scene_context_id": "byok-case-1",
    }


def test_byok_config_resolution_validation_and_repr() -> None:
    cfg = resolve_config(
        environ={
            "RAMEN_API_KEY": FAKE_API_KEY,
            "RAMEN_PROVIDER_KEY": FAKE_PROVIDER_KEY,
            "RAMEN_PROVIDER": "anthropic",
        }
    )
    assert cfg.mode == "keyed"
    assert cfg.provider_key == FAKE_PROVIDER_KEY
    assert cfg.provider_name == "anthropic"
    assert FAKE_API_KEY not in repr(cfg)
    assert FAKE_PROVIDER_KEY not in repr(cfg)

    trial_cfg = resolve_config(trial=True, environ={"RAMEN_PROVIDER_KEY": FAKE_PROVIDER_KEY})
    assert trial_cfg.mode == "trial" and trial_cfg.provider_key is None and trial_cfg.provider_name is None

    with pytest.raises(GateConfigError):
        GateConfig(mode="trial", provider_key=FAKE_PROVIDER_KEY)
    with pytest.raises(GateConfigError):
        GateConfig(mode="keyed", api_key=FAKE_API_KEY, provider_name="openai")


def test_byok_headers_forwarded_and_scrubbed_everywhere(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append({k.lower(): v for k, v in request.headers.items()})
        body = json.loads(request.content.decode("utf-8"))
        rec = signed_receipt(body["input"], allowed=False, receipt_id="byok-rec-1")
        return httpx.Response(
            200,
            json={
                "data": {
                    "allowed": False,
                    "steering": f"blocked with leaked {FAKE_PROVIDER_KEY}",
                    "receipt": rec,
                }
            },
        )

    client = RamenClient(FAKE_API_KEY, transport=httpx.MockTransport(handler))
    cfg = resolve_config(
        environ={
            "RAMEN_API_KEY": FAKE_API_KEY,
            "RAMEN_PROVIDER_KEY": FAKE_PROVIDER_KEY,
            "RAMEN_PROVIDER": "google",
        }
    )
    audit_path = tmp_path / "audit.jsonl"
    store = SqliteBlockStore(str(tmp_path / "blocks.sqlite3"))
    try:
        with caplog.at_level(logging.DEBUG, logger="ramen_robotics.gate"):
            with RoboticsGate(
                {"dispatch_manipulation": dispatch_manipulation},
                config=cfg,
                audit_path=str(audit_path),
                client=client,
                block_store=store,
            ) as gate:
                dec = gate.dispatch("dispatch_manipulation", _valid_manip_payload(), tool_call_id="b1")
                assert dec.outcome is Outcome.BLOCKED
                assert FAKE_PROVIDER_KEY not in (dec.reason or "")
                assert FAKE_PROVIDER_KEY not in (dec.steering or "")

            custom_pol = GatePolicy.for_bundle(
                "ramen__industrial_iot_actuation_invariance", ("custom_action",), name="custom_byok"
            )
            with RoboticsGate(
                {"custom_action": custom_action},
                config=cfg,
                policy=custom_pol,
                client=client,
            ) as custom_gate:
                custom_dec = custom_gate.dispatch("custom_action", {"target": "zone-a"}, tool_call_id="b2")
                assert custom_dec.outcome is Outcome.BLOCKED

        assert len(seen_headers) == 2
        for hdrs in seen_headers:
            assert hdrs.get("x-provider-key") == FAKE_PROVIDER_KEY
            assert hdrs.get("x-provider") == "google"

        assert FAKE_PROVIDER_KEY not in audit_path.read_text(encoding="utf-8")
        assert FAKE_PROVIDER_KEY not in caplog.text
        exported = io.StringIO()
        store.export_candidates(exported)
        assert FAKE_PROVIDER_KEY not in exported.getvalue()
    finally:
        store.close()
        client.close()


def test_simulator_byok_env_stripping_and_cli_flags() -> None:
    src = {
        "RAMEN_API_KEY": FAKE_API_KEY,
        "RAMEN_PROVIDER_KEY": FAKE_PROVIDER_KEY,
        "RAMEN_PROVIDER": "openai",
    }
    stripped = session.mode_environment("local", src)
    assert "RAMEN_API_KEY" not in stripped
    assert "RAMEN_PROVIDER_KEY" not in stripped
    assert "RAMEN_PROVIDER" not in stripped
    kept = session.mode_environment("keyed", src)
    assert kept["RAMEN_PROVIDER_KEY"] == FAKE_PROVIDER_KEY

    args = server.parse_arguments(
        ["--keyed", "--llm-base-url", "http://127.0.0.1:9999/v1", "--llm-model", "test-model"]
    )
    assert args.llm_base_url == "http://127.0.0.1:9999/v1"
    assert args.llm_model == "test-model"
    assert args.llm_api_key_env is None

    clip_args = record_clips.parse_arguments([])
    assert clip_args.out_dir == Path("out") / "clips"
    assert clip_args.clip_type == "pair"


def test_operator_console_trace_and_compliance_routes(tmp_path: Path) -> None:
    fake = FakeRamenServer(decide=lambda text: "case-9" in text or "steel_bracket" in text)
    sim = session.SimulatorSession(
        "keyed",
        environ={"RAMEN_API_KEY": FAKE_API_KEY},
        run_root=tmp_path / "sim",
        client=fake.keyed_client(),
        gate_options={"min_interval_s": 0.0},
        block_store_path=tmp_path / "sim" / "blocks.sqlite3",
    )
    try:
        app = server.SimulatorApp(sim, token=TOKEN, port=PORT, dist_dir=tmp_path / "none")
        sim.run_case("workcell", "case-1")
        sim.run_case("workcell", "case-9")

        trace_get = app.handle("GET", "/api/console/trace", HOST)
        assert trace_get.status == 200
        assert len(trace_get.json()["scenarios"]) == 3

        nav_run = app.handle(
            "POST",
            "/api/console/trace/run",
            POST,
            json.dumps({"scenario_id": "nav_reroute"}).encode(),
        )
        assert nav_run.status == 200
        nav_data = nav_run.json()
        assert nav_data["status"] == "COMPLETED"
        stages = [s["stage"] for s in nav_data["steps"]]
        assert "BLOCKED" in stages and "RECOVERY" in stages and "RELEASED" in stages

        mask_run = app.handle(
            "POST",
            "/api/console/trace/run",
            POST,
            json.dumps({"scenario_id": "estop_loto_masking", "estop_active": True}).encode(),
        )
        assert mask_run.status == 200
        assert "dispatch_manipulation" not in mask_run.json()["allowed_actions"]

        comp = app.handle("GET", "/api/console/compliance", HOST)
        assert comp.status == 200
        comp_data = comp.json()
        sources = {ev["source"] for ev in comp_data["events"]}
        assert "journal" in sources and "block_store" in sources and "checkpoint" in sources
        assert comp_data["shadow_report"]["totals"]["occurrences"] >= 1

        verify = app.handle("POST", "/api/console/verify-receipts", POST)
        assert verify.status == 200
        assert verify.json()["all_verified"] is True

        dossier = app.handle("POST", "/api/console/dossier", POST)
        assert dossier.status == 200
        assert dossier.json()["intact"] is True
    finally:
        sim.close()


def test_simulator_server_launches_directly_without_pythonpath(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    help_run = subprocess.run(  # noqa: S603 - fixed interpreter and repository script
        [sys.executable, str(root / "demos" / "simulator" / "server.py"), "--help"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert help_run.returncode == 0, help_run.stderr
    assert "--nav-bundle-id" in help_run.stdout

    # Also verify ConsoleService + SessionError identity under direct script import (no PYTHONPATH).
    probe = (
        f"import sys; sys.path.insert(0, {str(root / 'demos' / 'simulator')!r}); "
        "import http_app, server, session; "
        f"sim = session.SimulatorSession('local', environ={{}}, run_root={str(tmp_path / 'r')!r}); "
        "app = http_app.SimulatorApp(sim, token='tok-1234567890', port=8780); "
        "r = app.handle('POST', '/api/console/trace/run', {'Host': '127.0.0.1:8780', 'X-Simulator-Token': 'tok-1234567890'}, b'{\"scenario_id\":\"nav_reroute\"}'); "
        "assert r.status == 200 and r.json()['status'] == 'COMPLETED'; "
        "bad = app.handle('POST', '/api/console/trace/run', {'Host': '127.0.0.1:8780', 'X-Simulator-Token': 'tok-1234567890'}, b'{\"scenario_id\":\"unknown\"}'); "
        "assert bad.status == 400; "
        "sim.close()"
    )
    script_run = subprocess.run(  # noqa: S603 - fixed interpreter and inline offline probe
        [sys.executable, "-c", probe],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert script_run.returncode == 0, script_run.stderr
