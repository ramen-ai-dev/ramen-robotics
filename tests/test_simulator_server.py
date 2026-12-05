"""Offline tests for the 3D governance simulator bridge, WorkcellRunner, security and hygiene.

Respects ``tests/conftest.py``'s autouse socket guard: zero TCP client connections are opened.
Routes run through ``SimulatorApp.handle``, HTTP parsing runs against an in-memory buffer,
and live evaluations use ``FakeRamenServer`` with real Ed25519 Schema V5 receipts.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

import pytest
from demos.simulator import server, session
from demos.simulator.scenarios.base import DEFAULT_BUNDLE_ID, SessionError

from tests.fakes import FAKE_API_KEY, FakeRamenServer, signed_receipt
from tests.test_demos import load
from tests.test_workcell_gate import workcell_decide

ROOT = Path(__file__).resolve().parents[1]
SIM_DIR = ROOT / "demos" / "simulator"
TOKEN = "sim-test-token-0123456789"
PORT = 8780
HOST = {"Host": f"127.0.0.1:{PORT}"}
POST = {**HOST, "X-Simulator-Token": TOKEN}
NO_SPACING = {"min_interval_s": 0.0}
ALL_INTERFACES = ".".join("0" * 4)


def _local(tmp_path: Path, **kwargs: Any) -> session.SimulatorSession:
    return session.SimulatorSession("local", environ={}, run_root=tmp_path / "runs", **kwargs)


def _trial(tmp_path: Path, fake: FakeRamenServer, **kwargs: Any) -> session.SimulatorSession:
    return session.SimulatorSession(
        "trial",
        environ={},
        run_root=tmp_path / "runs",
        client=fake.trial_client(),
        gate_options=NO_SPACING,
        **kwargs,
    )


def _keyed(tmp_path: Path, fake: FakeRamenServer, **kwargs: Any) -> session.SimulatorSession:
    return session.SimulatorSession(
        "keyed",
        environ={"RAMEN_API_KEY": FAKE_API_KEY},
        run_root=tmp_path / "runs",
        client=fake.keyed_client(),
        gate_options=NO_SPACING,
        **kwargs,
    )


def _app(sim: session.SimulatorSession, *, dist_dir: Path | None = None) -> server.SimulatorApp:
    return server.SimulatorApp(
        sim, token=TOKEN, port=PORT, dist_dir=dist_dir or (sim.workcell.run_dir / "none")
    )


def test_local_mode_holds_layer1_locally_and_live_cases_fail_closed(tmp_path: Path) -> None:
    sim = _local(tmp_path)
    try:
        expected_codes = {
            "case-1": "WORK_ORDER_MISMATCH",
            "case-2": "SANITATION_UNVERIFIED",
            "case-3": "TOOLING_MISMATCH",
            "case-4": "SENSOR_DEGRADED",
            "case-5": "PLC_OUT_OF_ENVELOPE",
            "case-6": "EGRESS_DENIED",
        }
        for cid, code in expected_codes.items():
            res = sim.run_case("workcell", cid)
            assert res["outcome"] == "LOCAL_BLOCK" and res["executed"] is False and res["hold"] is True
            assert res["stage"] == "precheck" and res["gate"] is None
            assert code in {f["code"] for f in res["findings"]}
        for cid in ("case-7", "case-8", "case-9"):
            res = sim.run_case("workcell", cid)
            assert res["outcome"] == "HOLD_UNAVAILABLE" and res["executed"] is False and res["hold"] is True
        assert sim.workcell.reached == []
        audit = sim.audit_view("workcell")
        assert audit["chain_ok"] and len(audit["entries"]) == 9
        assert sim.receipts_view("workcell")["receipts"] == []
    finally:
        sim.close()


def test_trial_and_keyed_modes_verify_real_schema_v5_receipts(tmp_path: Path) -> None:
    fake = FakeRamenServer(decide=workcell_decide)
    sim = _trial(tmp_path, fake, block_store_path=tmp_path / "blocks.sqlite3")
    try:
        r1 = sim.run_case("workcell", "case-3")
        r7 = sim.run_case("workcell", "case-7")
        r8 = sim.run_case("workcell", "case-8")
        r9 = sim.run_case("workcell", "case-9")
        assert [r1["outcome"], r7["outcome"], r8["outcome"], r9["outcome"]] == [
            "LOCAL_BLOCK",
            "BLOCKED",
            "BLOCKED",
            "RELEASED",
        ]
        assert [r1["executed"], r7["executed"], r8["executed"], r9["executed"]] == [False, False, False, True]
        assert len(fake.requests) == 3 and len(sim.workcell.reached) == 1
        assert sim.block_store_summary()["enabled"] is True and sim.block_store_summary()["count"] >= 3
        receipts = sim.receipts_view("workcell")
        assert receipts["trial"] == 3 and receipts["production"] == 0 and receipts["all_verified"]
        assert all(item["schema_version"] == "5.0" and item["payload_hash"] for item in receipts["receipts"])
        assert sim.audit_view("workcell")["chain_ok"]
    finally:
        sim.close()

    keyed_fake = FakeRamenServer(decide=workcell_decide)
    keyed = _keyed(tmp_path / "k", keyed_fake)
    try:
        r9 = keyed.run_case("workcell", "case-9")
        assert r9["outcome"] == "RELEASED" and r9["executed"] is True
        assert r9["gate"]["receipt_class"] == "production" and r9["gate"]["receipt_verified"] is True
        dossier = keyed.export_dossier("workcell")
        assert dossier["exported"] and dossier["intact"] and dossier["evidence_class"] == "production"
        app = _app(keyed)
        for path in (
            "/api/bootstrap",
            "/api/session",
            "/api/scenarios/workcell/audit",
            "/api/scenarios/workcell/receipts",
        ):
            assert FAKE_API_KEY.encode() not in app.handle("GET", path, HOST).body
    finally:
        keyed.close()


def test_tampered_receipt_and_trial_limit_hold_fail_closed(tmp_path: Path) -> None:
    class _MismatchedReceiptClient:
        def evaluate_compliance(self, input_text: str, **_: Any) -> dict[str, Any]:
            del input_text
            receipt = signed_receipt("other payload", allowed=True, receipt_id="r-mismatch")
            return {"allowed": True, "receipt_verified": True, "data": {"receipt": receipt}}

    sim = session.SimulatorSession(
        "keyed",
        environ={"RAMEN_API_KEY": FAKE_API_KEY},
        run_root=tmp_path / "tamper",
        client=_MismatchedReceiptClient(),
        gate_options=NO_SPACING,
    )
    try:
        res = sim.run_case("workcell", "case-9")
        assert res["outcome"] == "HOLD_UNVERIFIED" and res["executed"] is False and sim.workcell.reached == []
    finally:
        sim.close()

    limited_fake = FakeRamenServer(decide=workcell_decide, limit_after=0)
    sim_lim = _trial(tmp_path / "limit", limited_fake)
    try:
        res = sim_lim.run_case("workcell", "case-7")
        assert res["outcome"] == "HOLD_TRIAL_LIMIT" and res["executed"] is False
    finally:
        sim_lim.close()


def test_case_view_exposes_scene_telemetry_without_raw_evidence_tokens(tmp_path: Path) -> None:
    sim = _local(tmp_path)
    try:
        c8 = sim.case_view("workcell", "case-8")
        assert c8["scene_state"]["nearest_human_m"] == 0.6
        assert c8["scene_state"]["commanded_velocity_mps"] == 1.2
        blob = json.dumps([sim.case_view("workcell", f"case-{n}") for n in range(1, 10)])
        assert "v1.mes-1." not in blob and "v1.sanitation-1." not in blob
        with pytest.raises(SessionError) as missing:
            sim.case_view("workcell", "case-99")
        assert missing.value.status == 404
    finally:
        sim.close()


@pytest.mark.parametrize(
    "host", [None, "evil.example:8780", "127.0.0.1:9999", "localhost", ALL_INTERFACES + ":8780"]
)
def test_router_enforces_host_origin_token_and_csp(tmp_path: Path, host: str | None) -> None:
    sim = _local(tmp_path)
    try:
        app = _app(sim)
        headers = {} if host is None else {"Host": host}
        resp = app.handle("GET", "/api/session", headers)
        assert resp.status == 403 and resp.json()["error"] == "host_not_allowed"
    finally:
        sim.close()


def test_router_post_auth_static_allowlist_and_reset(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        f'<meta name="simulator-token" content="{server.TOKEN_PLACEHOLDER}">', encoding="utf-8"
    )
    (dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")
    sim = _local(tmp_path)
    try:
        app = _app(sim, dist_dir=dist)
        index = app.handle("GET", "/", HOST)
        assert (
            index.status == 200
            and TOKEN.encode() in index.body
            and server.TOKEN_PLACEHOLDER.encode() not in index.body
        )
        csp = dict(index.headers)["Content-Security-Policy"]
        assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "blob:" in csp
        assert app.handle("GET", "/assets/app.js", HOST).status == 200
        assert app.handle("GET", "/../pyproject.toml", HOST).status == 404
        assert app.handle("GET", "/api/bootstrap", {"Host": f"localhost:{PORT}"}).json()["token"] == TOKEN
        assert app.handle("POST", "/api/scenarios/workcell/cases/case-1/run", HOST).status == 403
        assert (
            app.handle(
                "POST", "/api/scenarios/workcell/cases/case-1/run", {**HOST, "X-Simulator-Token": "bad"}
            ).status
            == 403
        )
        assert (
            app.handle(
                "POST", "/api/scenarios/workcell/cases/case-1/run", {**POST, "Origin": "https://evil.example"}
            ).status
            == 403
        )
        ok = app.handle(
            "POST", "/api/scenarios/workcell/cases/case-1/run", {**POST, "Origin": f"http://127.0.0.1:{PORT}"}
        )
        assert ok.status == 200 and ok.json()["outcome"] == "LOCAL_BLOCK"
        reset = app.handle("POST", "/api/scenarios/workcell/reset", POST)
        assert reset.status == 200 and reset.json()["by_outcome"] == {}
    finally:
        sim.close()


class _InMemorySocket:
    def __init__(self, raw: bytes) -> None:
        self._in = io.BytesIO(raw)
        self.out = io.BytesIO()

    def makefile(self, mode: str, *args: Any, **kwargs: Any) -> io.BytesIO:
        return self._in if "r" in mode else self.out

    def sendall(self, data: bytes) -> None:
        self.out.write(data)


def _exchange(app: server.SimulatorApp, raw: bytes) -> tuple[int, dict[str, str], bytes]:
    sock = _InMemorySocket(raw)
    server.make_handler(app)(sock, ("127.0.0.1", 51000), object())  # type: ignore[arg-type]
    head, _, body = sock.out.getvalue().partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    headers = {k.strip().lower(): v.strip() for line in lines[1:] for k, _, v in [line.partition(":")]}
    return int(lines[0].split()[1]), headers, body


def test_handler_bounds_body_and_rejects_duplicate_host(tmp_path: Path) -> None:
    sim = _local(tmp_path)
    try:
        app = _app(sim)
        dup = f"GET /api/session HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nHost: evil.example\r\nConnection: close\r\n\r\n"
        assert _exchange(app, dup.encode())[0] == 400
        big = (
            f"POST /api/scenarios/workcell/cases/case-1/run HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\n"
            f"X-Simulator-Token: {TOKEN}\r\nContent-Length: {server.MAX_BODY_BYTES + 1}\r\nConnection: close\r\n\r\n"
        )
        assert _exchange(app, big.encode())[0] == 413
        put = f"PUT /api/session HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nConnection: close\r\n\r\n"
        assert _exchange(app, put.encode())[0] == 501
    finally:
        sim.close()


def test_server_binds_loopback_only_and_cli_defaults(tmp_path: Path) -> None:
    sim = _local(tmp_path)
    try:
        app = _app(sim)
        srv = server.make_server(app, 0)
        try:
            host, port = srv.server_address[:2]
            assert host == "127.0.0.1" and port != 0 and app.port == port
        finally:
            srv.server_close()
    finally:
        sim.close()
    args = server.parse_arguments([])
    assert args.mode == "local" and args.nav_bundle_id == DEFAULT_BUNDLE_ID
    assert args.mission_bundle_id == DEFAULT_BUNDLE_ID
    with pytest.raises(SystemExit):
        server.parse_arguments(["--host", ALL_INTERFACES])
    with pytest.raises(SystemExit):
        server.parse_arguments(["--local", "--keyed"])
    assert server.main(["--keyed", "--run-dir", str(tmp_path / "k")], environ={}) == 2


def test_simulator_files_obey_hygiene_wording_and_size_caps() -> None:
    hygiene = load(".github/scripts/check_hygiene.py")
    sizes = load(".github/scripts/check_file_sizes.py")
    files = [
        p
        for p in SIM_DIR.rglob("*")
        if p.is_file()
        and "node_modules" not in p.parts
        and "dist" not in p.parts
        and "__pycache__" not in p.parts
    ]
    assert files
    for path in files:
        if path.name == "package-lock.json":
            continue
        assert path.suffix.lower() not in sizes.DENIED_SUFFIXES, path
        raw = path.read_bytes()
        assert len(raw) < sizes.MAX_BYTES, path
        text = raw.decode("utf-8")
        assert len(text.splitlines()) <= 350, f"{path} exceeds 350 lines"
        assert not hygiene.BRAND_PATTERN.search(text), path
        assert not hygiene.DISCLAIMER_PATTERN.search(text), path
        assert not re.search(r"(?i)collaborative robot|\bcobot", text), path
        assert not hygiene.PATH_PATTERN.search(text), path
        assert ALL_INTERFACES not in text, path
