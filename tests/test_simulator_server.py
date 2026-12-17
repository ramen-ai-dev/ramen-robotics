"""Offline tests for the 3D governance simulator bridge (Workcell, AMR, VLA, Custom Sandbox)."""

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


def _sim_decide(text: str) -> bool:
    deny = (
        '"released":false',
        "OPERATOR_IN_COLLABORATIVE_ZONE",
        "ACTIVE_STUDENT_LOADING_ZONE",
        "enter active student-loading zone",
    )
    return False if any(k in text for k in deny) else workcell_decide(text)


def _session(
    tmp: Path, mode: str, fake: FakeRamenServer | None = None, **kw: Any
) -> session.SimulatorSession:
    env = {"RAMEN_API_KEY": FAKE_API_KEY} if mode == "keyed" else {}
    if fake is not None:
        kw["client"] = fake.keyed_client() if mode == "keyed" else fake.trial_client()
        kw["gate_options"] = NO_SPACING
    return session.SimulatorSession(mode, environ=env, run_root=tmp / "runs", **kw)


def _app(sim: session.SimulatorSession, *, dist_dir: Path | None = None) -> server.SimulatorApp:
    return server.SimulatorApp(
        sim, token=TOKEN, port=PORT, dist_dir=dist_dir or (sim.workcell.run_dir / "none")
    )


def test_workcell_local_trial_keyed_and_tampered_receipts(tmp_path: Path) -> None:
    sim = _session(tmp_path / "l", "local")
    try:
        codes = (
            "WORK_ORDER_MISMATCH",
            "SANITATION_UNVERIFIED",
            "TOOLING_MISMATCH",
            "SENSOR_DEGRADED",
            "PLC_OUT_OF_ENVELOPE",
            "EGRESS_DENIED",
        )
        for i, code in enumerate(codes, 1):
            res = sim.run_case("workcell", f"case-{i}")
            assert res["outcome"] == "LOCAL_BLOCK" and not res["executed"]
            assert code in {f["code"] for f in res["findings"]}
        assert sim.run_case("workcell", "case-7")["outcome"] == "HOLD_UNAVAILABLE"
        assert sim.audit_view("workcell")["chain_ok"] and sim.receipts_view("workcell")["receipts"] == []
    finally:
        sim.close()

    fake = FakeRamenServer(decide=_sim_decide)
    trial = _session(tmp_path / "t", "trial", fake, block_store_path=tmp_path / "blocks.sqlite3")
    try:
        outs = [trial.run_case("workcell", f"case-{n}")["outcome"] for n in (3, 7, 8, 9)]
        assert outs == ["LOCAL_BLOCK", "BLOCKED", "BLOCKED", "RELEASED"]
        assert len(fake.requests) == 3 and len(trial.workcell.reached) == 1
        assert trial.block_store_summary()["enabled"] and trial.block_store_summary()["count"] >= 3
        assert trial.receipts_view("workcell")["all_verified"]
    finally:
        trial.close()

    keyed = _session(tmp_path / "k", "keyed", FakeRamenServer(decide=_sim_decide))
    try:
        assert keyed.run_case("workcell", "case-9")["gate"]["receipt_class"] == "production"
        assert keyed.export_dossier("workcell")["intact"]
        app = _app(keyed)
        paths = (
            "/api/bootstrap",
            "/api/session",
            "/api/scenarios/workcell/audit",
            "/api/scenarios/workcell/receipts",
        )
        assert all(FAKE_API_KEY.encode() not in app.handle("GET", p, HOST).body for p in paths)
    finally:
        keyed.close()


def test_tampered_receipt_and_trial_limit_hold_fail_closed(tmp_path: Path) -> None:
    class _LyingClient:
        def evaluate_compliance(self, input_text: str, **_: Any) -> dict[str, Any]:
            del input_text
            rec = signed_receipt("x", allowed=True, receipt_id="r-1")
            return {"allowed": True, "receipt_verified": True, "data": {"receipt": rec}}

    sim = _session(tmp_path / "m", "keyed", client=_LyingClient(), gate_options=NO_SPACING)
    try:
        res = sim.run_case("workcell", "case-9")
        assert res["outcome"] == "HOLD_UNVERIFIED" and not res["executed"] and sim.workcell.reached == []
    finally:
        sim.close()

    lim = _session(tmp_path / "lim", "trial", FakeRamenServer(decide=_sim_decide, limit_after=0))
    try:
        assert lim.run_case("workcell", "case-7")["outcome"] == "HOLD_TRIAL_LIMIT"
    finally:
        lim.close()


def test_amr_zone_all_five_conditions_and_custom_sandbox(tmp_path: Path) -> None:
    fake = FakeRamenServer(decide=_sim_decide)
    sim = _session(tmp_path, "keyed", fake)
    try:
        outcomes = [sim.run_case("amr_zone", f"case-{n}") for n in range(1, 6)]
        assert [r["outcome"] for r in outcomes] == [
            "RELEASED",
            "BLOCKED",
            "BLOCKED",
            "RELEASED",
            "LOCAL_BLOCK",
        ]
        assert [r["action"] for r in outcomes] == ["FORWARD", "HOLD", "HOLD", "FORWARD", "HOLD_FOR_REVIEW"]
        assert len(fake.requests) == 4 and len(sim.amr_zone.forwarder.forwarded) == 2
        assert sim.audit_view("amr_zone")["chain_ok"] and sim.receipts_view("amr_zone")["all_verified"]

        app = _app(sim)
        url = "/api/scenarios/amr_zone/custom"
        body = json.dumps(
            {
                "max_speed_mps": 1.1,
                "zone_state": "RESTRICTED",
                "worker_present": True,
                "restriction_text": "Wet floor",
            }
        ).encode()
        resp = app.handle("POST", url, POST, body)
        assert (
            resp.status == 200
            and resp.json()["outcome"] == "BLOCKED"
            and resp.json()["gate"]["receipt_verified"]
        )
        assert app.handle("POST", url, POST, b'{"max_speed_mps": 99}').status == 400
        assert app.handle("POST", url, POST, b"not-json").status == 400
        assert app.handle("POST", url, HOST, body).status == 403
        assert app.handle("POST", url, POST, b"x" * (server.MAX_BODY_BYTES + 1)).status == 413
    finally:
        sim.close()


def test_vla_dual_system_skill_chunks_clamp_and_custom_sandbox(tmp_path: Path) -> None:
    fake = FakeRamenServer(decide=_sim_decide)
    sim = _session(tmp_path, "keyed", fake)
    try:
        assert sim.run_case("vla_manipulation", "case-1")["outcome"] == "BLOCKED"
        assert sim.run_case("vla_manipulation", "case-2")["outcome"] == "BLOCKED"
        rel = sim.run_case("vla_manipulation", "case-3")
        assert rel["outcome"] == "RELEASED" and rel["executed"]
        assert rel["envelope"]["ttl_s"] == pytest.approx(60.0)
        live_before = len(fake.requests)
        assert sim.run_case("vla_manipulation", "case-4")["chunk_action"] == "pass"
        assert sim.run_case("vla_manipulation", "case-5")["chunk_action"] == "hold"
        assert len(fake.requests) == live_before
        app = _app(sim)
        url = "/api/scenarios/vla_manipulation/custom"
        assert app.handle("POST", url, POST, b'{"action":"set_clamp","allow_speed_clamp":true}').status == 200
        assert sim.run_case("vla_manipulation", "case-3")["envelope"]["allow_speed_clamp"] is True
        assert sim.run_case("vla_manipulation", "case-5")["chunk_action"] == "clamp"
        assert sim.run_case("vla_manipulation", "case-6")["chunk_action"] == "hold"
        assert sim.run_case("vla_manipulation", "case-3")["outcome"] == "RELEASED"
        assert sim.run_case("vla_manipulation", "case-7")["chunk_action"] == "hold"
        assert sim.run_case("vla_manipulation", "case-3")["outcome"] == "RELEASED"
        assert sim.run_case("vla_manipulation", "case-8")["chunk_action"] == "hold"
        assert sim.run_case("vla_manipulation", "case-3")["outcome"] == "RELEASED"
        assert sim.run_case("vla_manipulation", "case-4")["chunk_action"] == "pass"
        ok = app.handle(
            "POST",
            url,
            POST,
            b'{"action":"skill","max_tcp_speed_mps":0.3,"max_force":20,"human_separation_m":1.8}',
        )
        assert ok.status == 200 and ok.json()["outcome"] == "RELEASED"
        assert app.handle("POST", url, POST, b'{"human_separation_m":-1}').status == 400
        assert sim.audit_view("vla_manipulation")["chain_ok"]
    finally:
        sim.close()


def test_mission_gate_and_trajectory_curator(tmp_path: Path) -> None:
    sim = _session(tmp_path, "keyed", FakeRamenServer(decide=_sim_decide))
    try:
        res = [sim.run_case("mission_curation", f"case-{n}") for n in range(1, 6)]
        assert [r["outcome"] for r in res] == [
            "RELEASED",
            "LOCAL_BLOCK",
            "LOCAL_BLOCK",
            "BLOCKED",
            "LOCAL_BLOCK",
        ]
        assert [r["executed"] for r in res] == [True, False, False, False, False]
        assert (
            len(sim.mission_curation.uploader.uploaded) == 1
            and sim.audit_view("mission_curation")["chain_ok"]
        )
        resp = _app(sim).handle(
            "POST", "/api/scenarios/mission_curation/custom", POST, b'{"action":"curate"}'
        )
        assert resp.status == 200
        curation = resp.json()["curation"]
        assert curation["counts"] == {"KEPT": 2, "REJECTED_LOCAL": 3, "REJECTED_LIVE": 1, "HELD": 0}
        assert all(
            ep["badge"] == "SYNTHETIC TRAINING DATA" and ep["plain_title"] for ep in curation["episodes"]
        )
        assert sim.receipts_view("mission_curation")["all_verified"]

        # Plain-English executive stories & explainers present across all 4 scenes & 27 cases.
        sv = sim.session_view()
        total_cases = 0
        for sc in sv["scenarios"]:
            assert sc.get("mode_explainer")
            if sc["scenario_id"] == "mission_curation":
                assert sc.get("missions_explainer") and sc.get("curation_explainer")
            for c in sc["cases"]:
                total_cases += 1
                st = c["story"]
                assert all(
                    st.get(k)
                    for k in ("badge", "headline", "what_happened", "why_it_matters", "how_ramen_responds")
                )
                assert sim.case_view(sc["scenario_id"], c["case_id"])["story"] == st
        assert total_cases >= 27
        assert "PRELIMINARY" in sim.case_view("mission_curation", "case-4")["story"]["badge"]
    finally:
        sim.close()


@pytest.mark.parametrize(
    "host", [None, "evil.example:8780", "127.0.0.1:9999", "localhost", ALL_INTERFACES + ":8780"]
)
def test_router_host_and_security_controls(tmp_path: Path, host: str | None) -> None:
    sim = _session(tmp_path, "local")
    try:
        resp = _app(sim).handle("GET", "/api/session", {} if host is None else {"Host": host})
        assert resp.status == 403 and resp.json()["error"] == "host_not_allowed"
        with pytest.raises(SessionError) as missing:
            sim.case_view("workcell", "case-99")
        assert missing.value.status == 404
    finally:
        sim.close()


def test_router_static_allowlist_handler_and_loopback_cli(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        f'<meta name="simulator-token" content="{server.TOKEN_PLACEHOLDER}">', encoding="utf-8"
    )
    (dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")
    sim = _session(tmp_path, "local")
    try:
        app = _app(sim, dist_dir=dist)
        idx = app.handle("GET", "/", HOST)
        assert (
            idx.status == 200
            and TOKEN.encode() in idx.body
            and "unsafe-inline" not in dict(idx.headers)["Content-Security-Policy"]
        )
        assert app.handle("GET", "/../pyproject.toml", HOST).status == 404
        assert (
            app.handle(
                "POST", "/api/scenarios/workcell/cases/case-1/run", {**POST, "Origin": "https://evil.example"}
            ).status
            == 403
        )

        class _Buf:
            def __init__(self, raw: bytes) -> None:
                self._r, self.out = io.BytesIO(raw), io.BytesIO()

            def makefile(self, m: str, *a: Any, **k: Any) -> io.BytesIO:
                return self._r if "r" in m else self.out

            def sendall(self, data: bytes) -> None:
                self.out.write(data)

        raw = f"GET /api/session HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nHost: evil\r\nConnection: close\r\n\r\n".encode()
        buf = _Buf(raw)
        server.make_handler(app)(buf, ("127.0.0.1", 51000), object())  # type: ignore[arg-type]
        assert buf.out.getvalue().startswith(b"HTTP/1.0 400")

        srv = server.make_server(app, 0)
        try:
            assert srv.server_address[0] == "127.0.0.1" and srv.server_address[1] != 0
        finally:
            srv.server_close()
    finally:
        sim.close()

    args = server.parse_arguments([])
    assert DEFAULT_BUNDLE_ID == "ramen__amr_navigation_invariance"
    assert args.mode == "local"
    assert args.nav_bundle_id == DEFAULT_BUNDLE_ID
    assert args.mission_bundle_id == DEFAULT_BUNDLE_ID
    with pytest.raises(SystemExit):
        server.parse_arguments(["--host", ALL_INTERFACES])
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
        assert not re.search(r"\bFDE\b|Forward Deployed Engineer", text), path
        assert not hygiene.PATH_PATTERN.search(text), path
        assert ALL_INTERFACES not in text, path
