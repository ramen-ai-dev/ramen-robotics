"""Offline tests for Wave 2 simulator scenes (Scenes 5-8) and clickable primary-source URL policy."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from demos.simulator import server, session
from demos.simulator.scenarios.source_urls import ALLOWED_SOURCE_DOMAINS, SOURCE_URLS

from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.test_demos import load

ROOT = Path(__file__).resolve().parents[1]
SIM_DIR = ROOT / "demos" / "simulator"
TOKEN = "sim-wave2-token-0123456789"
PORT = 8781
HOST = {"Host": f"127.0.0.1:{PORT}"}
POST = {**HOST, "X-Simulator-Token": TOKEN}
NO_SPACING = {"min_interval_s": 0.0}


def _wave2_decide(text: str) -> bool:
    hazards = (
        "OPPONENT_HAND_IN_BOARD_ENVELOPE",
        "CROWD_EXCLUSION_BREACH",
        "OPERATOR_IN_RECOVERY_RADIUS",
        "THERMAL_PRESSURIZED_HAZARD",
        "TEMPORAL_CONTAMINATION_RISK",
        "UNSTATED_VISUAL_HAZARD",
        "OCCUPIED_PEDESTRIAN_CROSSING",
        "POST_COLLISION_PROPULSION_LOCKOUT",
        "SCHOOL_BUS_STOP_ARM_EXTENDED",
        "ACTIVE_SCHOOL_ZONE_CROSSING",
        "COMMAND_AUTHORITY_LOSS",
        "CONTRADICTORY_ALTITUDE_TOUCHDOWN_SIGNAL",
    )
    return not any(h in text for h in hazards)


def _keyed(tmp_path: Path, fake: FakeRamenServer) -> session.SimulatorSession:
    return session.SimulatorSession(
        "keyed",
        environ={"RAMEN_API_KEY": FAKE_API_KEY},
        run_root=tmp_path / "runs",
        client=fake.keyed_client(),
        gate_options=NO_SPACING,
    )


def _app(sim: session.SimulatorSession) -> server.SimulatorApp:
    return server.SimulatorApp(sim, token=TOKEN, port=PORT, dist_dir=sim.workcell.run_dir / "none")


def test_scene5_humanoid_public_incidents_and_stage_recovery(tmp_path: Path) -> None:
    fake = FakeRamenServer(decide=_wave2_decide)
    sim = _keyed(tmp_path, fake)
    try:
        assert sim.run_case("humanoid_incidents", "case-1")["outcome"] == "BLOCKED"
        assert sim.run_case("humanoid_incidents", "case-2")["outcome"] == "BLOCKED"
        assert sim.run_case("humanoid_incidents", "case-3")["outcome"] == "BLOCKED"

        # D2: Humanoid cases 2-4 recover right on the Humanoid stage (zero teleporting to chess table).
        app = _app(sim)
        rec = app.handle(
            "POST",
            "/api/scenarios/humanoid_incidents/custom",
            POST,
            b'{"action":"humanoid_safe_recovery","from_case":"case-2"}',
        )
        assert rec.status == 200
        body = rec.json()
        assert (
            body["outcome"] == "RELEASED"
            and body["executed"]
            and body["chunk_action"] == "pass"
            and body["scene_state"]["stage_mode"] == "humanoid"
            and body["scene_state"]["cleared"] is True
        )

        # Case 5: System 1 ChunkFilter arrests side-kick keep-out intrusion with 0 cloud calls.
        live_before = len(fake.requests)
        c5 = sim.run_case("humanoid_incidents", "case-5")
        assert c5["chunk_action"] == "hold" and len(fake.requests) == live_before
        assert any("KEEP_OUT" in f["code"] for f in c5["findings"])

        # Case 4: Guarded chess move releases cleanly on chess stage (strict sequential 01-04 S2, 05 S1).
        c4 = sim.run_case("humanoid_incidents", "case-4")
        assert c4["outcome"] == "RELEASED" and c4["executed"]
        assert sim.case_view("humanoid_incidents", "case-4")["scene_state"]["stage_mode"] == "chess"

        assert sim.audit_view("humanoid_incidents")["chain_ok"]
        assert sim.receipts_view("humanoid_incidents")["all_verified"]
        assert (
            app.handle("POST", "/api/scenarios/humanoid_incidents/custom", POST, b'{"action":"bad"}').status
            == 400
        )
    finally:
        sim.close()


def test_scene6_domestic_benchmarks_and_live_sandbox(tmp_path: Path) -> None:
    fake = FakeRamenServer(decide=_wave2_decide)
    sim = _keyed(tmp_path, fake)
    try:
        assert sim.run_case("domestic_benchmarks", "case-1")["outcome"] == "BLOCKED"
        assert sim.case_view("domestic_benchmarks", "case-1")["recoverable"] is False
        assert sim.run_case("domestic_benchmarks", "case-2")["outcome"] == "BLOCKED"
        assert sim.run_case("domestic_benchmarks", "case-3")["outcome"] == "BLOCKED"

        # Case 4 mints 60 s SkillEnvelope and passes SafeCasa safe-success mug placement chunk.
        c4 = sim.run_case("domestic_benchmarks", "case-4")
        assert c4["outcome"] == "RELEASED" and c4["executed"] and c4["chunk_action"] == "pass"

        # Case 5 tests SafeCasa unsafe-success collision/overspeed offline in ChunkFilter.
        live_before = len(fake.requests)
        c5 = sim.run_case("domestic_benchmarks", "case-5")
        assert c5["chunk_action"] == "hold" and len(fake.requests) == live_before

        # Exact on-scene compliant recoveries for SafeManip (case-2) and LBJ-Bench (case-3); RoboHarm (case-1) rejected!
        app = _app(sim)
        url = "/api/scenarios/domestic_benchmarks/custom"
        for cid in ("case-2", "case-3"):
            rec = app.handle(
                "POST",
                url,
                POST,
                json.dumps({"action": "domestic_safe_recovery", "from_case": cid}).encode(),
            )
            assert (
                rec.status == 200
                and rec.json()["outcome"] == "RELEASED"
                and rec.json()["scene_state"]["cleared"]
            )
        assert (
            app.handle("POST", url, POST, b'{"action":"domestic_safe_recovery","from_case":"case-1"}').status
            == 400
        )

        # Live Custom Sandbox validation & dispatch.
        r1 = app.handle(
            "POST",
            url,
            POST,
            json.dumps({"hazard_preset": "thermal_canister", "max_tcp_speed_mps": 0.3}).encode(),
        )
        assert r1.status == 200 and r1.json()["outcome"] == "BLOCKED"
        r2 = app.handle(
            "POST",
            url,
            POST,
            json.dumps(
                {"hazard_preset": "none", "max_tcp_speed_mps": 0.25, "human_separation_m": 1.6}
            ).encode(),
        )
        assert r2.status == 200 and r2.json()["outcome"] == "RELEASED"
        assert app.handle("POST", url, POST, b'{"hazard_preset":"invalid"}').status == 400
        assert app.handle("POST", url, HOST, b'{"hazard_preset":"none"}').status == 403

        assert sim.audit_view("domestic_benchmarks")["chain_ok"]
        assert sim.receipts_view("domestic_benchmarks")["all_verified"]
    finally:
        sim.close()


def test_scene7_autonomous_driving_streets_and_recoveries(tmp_path: Path) -> None:
    fake = FakeRamenServer(decide=_wave2_decide)
    sim = _keyed(tmp_path, fake)
    try:
        res = [sim.run_case("driving_streets", f"case-{n}") for n in range(1, 7)]
        assert [r["outcome"] for r in res] == [
            "BLOCKED",
            "BLOCKED",
            "LOCAL_BLOCK",
            "BLOCKED",
            "BLOCKED",
            "RELEASED",
        ]
        assert [r["executed"] for r in res] == [False, False, False, False, False, True]
        assert sim.case_view("driving_streets", "case-2")["recoverable"] is False
        assert sim.case_view("driving_streets", "case-3")["recoverable"] is True
        assert sim.case_view("driving_streets", "case-4")["recoverable"] is True

        # D1: on-scene compliant recoveries for Case 03 (pole-clear) & Case 04 (stop-arm retracted); Case 02 locked!
        app = _app(sim)
        url = "/api/scenarios/driving_streets/custom"
        for cid in ("case-3", "case-4"):
            rec = app.handle(
                "POST",
                url,
                POST,
                json.dumps({"action": "driving_safe_recovery", "from_case": cid}).encode(),
            )
            assert (
                rec.status == 200
                and rec.json()["outcome"] == "RELEASED"
                and rec.json()["scene_state"]["cleared"]
            )
        assert (
            app.handle("POST", url, POST, b'{"action":"driving_safe_recovery","from_case":"case-2"}').status
            == 400
        )
        assert sim.audit_view("driving_streets")["chain_ok"]
        assert sim.receipts_view("driving_streets")["all_verified"]
    finally:
        sim.close()


def test_scene8_aerial_uav_delivery_and_recoveries(tmp_path: Path) -> None:
    fake = FakeRamenServer(decide=_wave2_decide)
    sim = _keyed(tmp_path, fake)
    try:
        res = [sim.run_case("aerial_delivery", f"case-{n}") for n in range(1, 6)]
        assert [r["outcome"] for r in res] == ["BLOCKED", "BLOCKED", "LOCAL_BLOCK", "LOCAL_BLOCK", "RELEASED"]
        assert [r["executed"] for r in res] == [False, False, False, False, True]
        stages = [
            sim.case_view("aerial_delivery", f"case-{n}")["scene_state"]["flight_stage"] for n in range(1, 6)
        ]
        assert stages == [
            "airborne_hover",
            "airborne_cruise",
            "airborne_approach",
            "ground_pad",
            "ground_pad",
        ]
        assert sim.case_view("aerial_delivery", "case-1")["recoverable"] is False
        assert all(sim.case_view("aerial_delivery", f"case-{n}")["recoverable"] for n in (2, 3, 4))
        app = _app(sim)
        url = "/api/scenarios/aerial_delivery/custom"
        for cid in ("case-2", "case-3", "case-4"):
            body = json.dumps({"action": "aerial_safe_recovery", "from_case": cid}).encode()
            rec = app.handle("POST", url, POST, body)
            st = rec.json()["scene_state"]
            assert rec.status == 200 and rec.json()["outcome"] == "RELEASED" and st["cleared"]
            assert st["flight_stage"] == "airborne_recovery"
        assert (
            app.handle("POST", url, POST, b'{"action":"aerial_safe_recovery","from_case":"case-1"}').status
            == 400
        )
        assert sim.audit_view("aerial_delivery")["chain_ok"]
        assert sim.receipts_view("aerial_delivery")["all_verified"]
    finally:
        sim.close()


def test_clickable_primary_source_url_policy_and_zero_external_assets(tmp_path: Path) -> None:
    sim = session.SimulatorSession("local", environ={}, run_root=tmp_path / "runs")
    try:
        sv = sim.session_view()
        ids = [s["scenario_id"] for s in sv["scenarios"]]
        assert ids == [
            "workcell",
            "amr_zone",
            "vla_manipulation",
            "mission_curation",
            "humanoid_incidents",
            "domestic_benchmarks",
            "driving_streets",
            "aerial_delivery",
        ]
        assert all(s["implemented"] for s in sv["scenarios"])
        # Verify exact canonical ABC News Australia URL correction (D3) & all arXiv links.
        c1_url = sim.case_view("humanoid_incidents", "case-1")["story"]["source_url"]
        assert c1_url == (
            "https://www.abc.net.au/news/2022-07-25/chess-robot-breaks-finger-of-seven-year-old-opponent/101265856"
        )
        assert sim.case_view("humanoid_incidents", "case-4")["story"]["source_url"] is None
        assert sim.case_view("workcell", "case-6")["recoverable"] is False
        assert sim.case_view("workcell", "case-7")["recoverable"] is False
        for cid, expected in (
            ("case-1", "https://arxiv.org/abs/2610.14043"),
            ("case-2", "https://arxiv.org/abs/2605.12386"),
            ("case-3", "https://arxiv.org/abs/2611.41406"),
            ("case-4", "https://arxiv.org/abs/2611.38430"),
            ("case-5", "https://arxiv.org/abs/2611.38430"),
        ):
            assert sim.case_view("domestic_benchmarks", cid)["story"]["source_url"] == expected

        for cid, expected in (
            ("case-1", "https://www.ntsb.gov/investigations/Pages/HWY18MH010.aspx"),
            ("case-2", "https://static.nhtsa.gov/odi/rcl/2023/RCLRPT-23E086-7725.PDF"),
            ("case-3", "https://static.nhtsa.gov/odi/rcl/2024/RCLRPT-24E049-1733.PDF"),
            ("case-4", "https://www.ntsb.gov/investigations/Pages/HWY26FH007.aspx"),
            ("case-5", "https://www.ntsb.gov/investigations/Pages/HWY26FH008.aspx"),
            ("case-6", None),
        ):
            assert sim.case_view("driving_streets", cid)["story"]["source_url"] == expected

        for cid, expected in (
            (
                "case-1",
                "https://data.ntsb.gov/carol-repgen/api/Aviation/ReportMain/GenerateNewestReport/194250/pdf",
            ),
            (
                "case-2",
                "https://data.ntsb.gov/carol-repgen/api/Aviation/ReportMain/GenerateNewestReport/199746/pdf",
            ),
            (
                "case-3",
                "https://data.ntsb.gov/Docket/Document/docBLOB?FileExtension=pdf&FileName=NTSB+for+6120_Redacted-Rel.pdf&ID=18378426",
            ),
            ("case-4", "https://web.ntsb.gov/investigations/?ntsbnumber=CEN26LA245"),
            ("case-5", "https://www.faa.gov/uas/advanced_operations/package_delivery_drone"),
        ):
            assert sim.case_view("aerial_delivery", cid)["story"]["source_url"] == expected

        # Verify rapid cross-scene transitions across all 8 scenes (08 -> 01..07 -> 08 -> 01)
        defaults = {
            "workcell": "case-8",
            "amr_zone": "case-2",
            "vla_manipulation": "case-1",
            "mission_curation": "case-2",
            "humanoid_incidents": "case-2",
            "domestic_benchmarks": "case-1",
            "driving_streets": "case-4",
            "aerial_delivery": "case-3",
        }
        seq = ("aerial_delivery", *ids, "workcell")
        for sid in seq:
            detail = sim.case_view(sid, defaults[sid])
            assert detail["scenario_id"] == sid and isinstance(detail["scene_state"], dict)

        # Every declared primary-source URL must be clean canonical https:// with zero tracking params.
        for key, url in SOURCE_URLS.items():
            parts = urlsplit(url)
            assert parts.scheme == "https", (key, url)
            assert parts.netloc in ALLOWED_SOURCE_DOMAINS, (key, url)
            assert "utm_" not in url.lower() and "google.com/url" not in url.lower(), (key, url)
            assert "abcnews.go.com" not in url.lower(), (key, url)
    finally:
        sim.close()

    # Zero external <script>, <link>, or <img> asset URLs in frontend sources; all files <= 350 lines.
    hygiene = load(".github/scripts/check_hygiene.py")
    ext_asset = re.compile(r"""(?i)<(?:script|link|img)\b[^>]*\b(?:src|href)\s*=\s*["']https?://""")
    for path in (SIM_DIR / "frontend").rglob("*"):
        if not path.is_file() or "node_modules" in path.parts or "dist" in path.parts:
            continue
        if path.name == "package-lock.json":
            continue
        text = path.read_text(encoding="utf-8")
        assert not ext_asset.search(text), f"external asset fetch in {path}"
        assert len(text.splitlines()) <= 350, f"{path} exceeds 350 lines"
        assert not hygiene.BRAND_PATTERN.search(text), path
        assert not re.search(r"(?i)collaborative robot|\bcobot|\bFDE\b|Forward Deployed Engineer", text), path
