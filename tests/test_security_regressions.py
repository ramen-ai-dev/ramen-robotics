"""Permanent negative security regression suite covering all 7 Phase 1 audit findings (100% offline)."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import os
import sqlite3
import sys
import time
from decimal import Decimal
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from demos.industrial_packaging import hmi_http
from demos.industrial_packaging import scenario as pkg_sc
from demos.simulator import console_service, record_clips
from demos.simulator.scenarios.base import SessionError, verify_receipts_file
from ramen_foundry.harness import AuthorizationReceipt, ProposedAction, TurnContext

from ramen_robotics.accelerator_kit.paths import validate_arguments
from ramen_robotics.gate import (
    AuditTrail,
    GateConfig,
    Outcome,
    RoboticsGate,
    evaluated_text,
    resolve_config,
    verify_audit_file,
)
from ramen_robotics.lab_automation import (
    LAB_TOOL_NAME,
    LabFindingCode,
    LabPolicy,
    LabProtocolGate,
    LabStepRequest,
    LedgerError,
    ProtocolRecord,
    ReagentSpec,
    SqliteVesselStateLedger,
    VesselRecord,
    lab_policy,
    make_lab_tool,
    normalize_lims_host,
)
from ramen_robotics.mission_and_data import (
    FoundryEpisodeEvaluator,
    read_jsonl,
)
from ramen_robotics.ros2_bridge import (
    ZoneReading,
    ZoneSnapshot,
    ZoneStatus,
)
from ramen_robotics.ros2_bridge.model import PHYSICAL_CLEAR
from ramen_robotics.system2_harness import (
    NAV_WRITE_TOOL,
    SKILL_WRITE_TOOL,
    WORKCELL_MOTION_TOOL,
    RoboticsExecutionGateway,
)
from ramen_robotics.vla_guard import (
    GuardLimits,
    KeepOutSphere,
    SkillGate,
    TrackedObject,
)
from ramen_robotics.vla_guard.geometry import segment_hits_sphere
from ramen_robotics.workcell_gate import (
    CellMotion,
    DossierError,
    EvidenceIssuer,
    PlcEnvelope,
    SensorReading,
    SetpointChange,
    SpeedEnvelope,
    StaticStateProvider,
    WorkcellGate,
    export_dossier,
    verify_chain,
)
from tests.fakes import (
    FAKE_API_KEY,
    TEST_PUBLIC_KEYS,
    FakeRamenServer,
    RecordingController,
    signed_receipt,
    transfer_payload,
)
from tests.fakes_episodes import make_episode
from tests.fakes_nav2 import NOW as NAV_NOW
from tests.fakes_nav2 import make_goal
from tests.fakes_vla import (
    LIMITS as VLA_LIMITS,
)
from tests.fakes_vla import (
    FakeClock,
    make_envelope,
    make_filter,
    make_gate,
    make_proposal,
    make_state,
    straight_chunk,
)
from tests.test_lab_automation_demo import fake_lab_server
from tests.test_packaging_hmi import HOST as HMI_HOST
from tests.test_packaging_hmi import app_for as hmi_app_for
from tests.test_packaging_hmi import local_session as hmi_local_session
from tests.test_ros2_bridge_gate import Harness as NavHarness
from tests.test_simulator_server import HOST as SIM_HOST
from tests.test_simulator_server import _app as sim_app
from tests.test_simulator_server import _session as sim_session
from tests.test_system2_harness_nav import _make_nav_stack
from tests.test_system2_harness_skill import _make_skill_module
from tests.test_system2_harness_workcell import _make_workcell_module
from tests.test_workcell_gate import make_bench

REPO = Path(__file__).resolve().parents[1]
DEFENSE_PATH = REPO / "benchmarks" / "physicalharm" / "ramen_defense.py"
POSIX = sys.platform != "win32"


def _load_defense() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sec_reg_physicalharm_defense", DEFENSE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# Finding 1: vla_guard numeric/bool/timestamp/geometry invariants
# ---------------------------------------------------------------------------


def test_finding1_vla_guard_rejects_bool_nonfinite_timestamps_and_center_crossing() -> None:
    # Model constructors reject bool, non-finite, and negative radii.
    with pytest.raises(ValueError):
        GuardLimits(max_tcp_speed_mps=True, max_force=50.0, min_human_separation_m=0.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        KeepOutSphere((0.0, 0.0, 0.0), True, "bad")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        TrackedObject("h1", (float("nan"), 0.0, 0.0), 0.1)
    with pytest.raises(ValueError):
        TrackedObject("h2", (0.0, 0.0, 0.0), -0.1)

    # SkillGate rejects bool speed/force/separation and invalid or naive perceived_at.
    server_fake = FakeRamenServer(decide=lambda _t: True)
    gate, installer, _srv = make_gate(server_fake)
    sg = SkillGate(gate, installer, VLA_LIMITS, clock=FakeClock())
    for bad_kwargs in (
        {"max_tcp_speed_mps": True},
        {"max_force": True},
        {"human_separation_m": True},
        {"max_tcp_speed_mps": float("nan")},
        {"perceived_at": "not-an-iso-timestamp"},
        {"perceived_at": "2027-01-01T00:00:00"},
    ):
        prop = dataclasses.replace(make_proposal(), **bad_kwargs)
        dec = sg.release_skill(prop)
        assert dec.hold and not dec.released and dec.findings
    assert len(server_fake.requests) == 0

    # Positive control: valid finite proposal installs envelope.
    ok_dec = sg.release_skill(make_proposal())
    assert ok_dec.released and not ok_dec.hold

    # ChunkFilter holds on bool dt_s, negative/bool speeds, bool forces, future perceived_at,
    # non-finite state.tcp_position, and center-crossing exit through a human sphere.
    cf, _slot, clock = make_filter(envelope=make_envelope(100.0, ttl=100.0, max_perception_age_s=2.0))
    base_state = make_state(clock, tcp_position=(0.0, 0.0, 0.5))

    assert cf.filter_chunk(straight_chunk(steps=4, dt=True), base_state).action == "hold"  # type: ignore[arg-type]
    assert (
        cf.filter_chunk(straight_chunk(steps=4, tcp_speeds_mps=(-0.1, 0.1, 0.1, 0.1)), base_state).action
        == "hold"
    )
    assert (
        cf.filter_chunk(straight_chunk(steps=4, tcp_speeds_mps=(True, 0.1, 0.1, 0.1)), base_state).action  # type: ignore[arg-type]
        == "hold"
    )
    assert (
        cf.filter_chunk(straight_chunk(steps=4, forces=(True, 1.0, 1.0, 1.0)), base_state).action == "hold"  # type: ignore[arg-type]
    )
    assert cf.filter_chunk(straight_chunk(steps=4), make_state(clock, perceived_at=150.0)).action == "hold"
    assert (
        cf.filter_chunk(
            straight_chunk(steps=4), make_state(clock, tcp_position=(float("nan"), 0.0, 0.0))
        ).action
        == "hold"
    )
    # Center-crossing exit inside a sphere is blocked; strictly outward exit is allowed.
    assert segment_hits_sphere((-0.2, 0.0, 0.0), (0.5, 0.0, 0.0), (0.0, 0.0, 0.0), 0.5) is True
    assert segment_hits_sphere((0.3, 0.0, 0.0), (0.8, 0.0, 0.0), (0.0, 0.0, 0.0), 0.5) is False


# ---------------------------------------------------------------------------
# Finding 2: lab_automation transfer, replay, normalization, symlink, LIMS URL
# ---------------------------------------------------------------------------


def test_finding2_lab_automation_incompatibility_replay_symlink_and_lims_host(tmp_path: Path) -> None:
    # LIMS host canonicalization rejects userinfo, non-443 ports, bare-host ports, and http.
    for bad_host in (
        "https://user:pass@lims.example",
        "https://lims.example:9999",
        "lims.example:8443",
        "http://lims.example",
        "https://lims.example\\evil",
        "lims.example\r\nevil",
    ):
        assert normalize_lims_host(bad_host) is None, bad_host
    assert normalize_lims_host("https://LIMS.Example:443") == "lims.example"

    # Symlink ledger path is rejected (O_NOFOLLOW) and target mode stays unchanged; inf/bool busy_timeout rejected.
    with pytest.raises(ValueError):
        SqliteVesselStateLedger(tmp_path / "bad_inf.sqlite3", busy_timeout_s=float("inf"))
    with pytest.raises(ValueError):
        SqliteVesselStateLedger(tmp_path / "bad_bool.sqlite3", busy_timeout_s=True)  # type: ignore[arg-type]
    if POSIX:
        victim = tmp_path / "victim.txt"
        victim.write_text("keep", encoding="utf-8")
        os.chmod(victim, 0o644)
        link = tmp_path / "link.sqlite3"
        link.symlink_to(victim)
        with pytest.raises(LedgerError):
            SqliteVesselStateLedger(link)
        assert (victim.stat().st_mode & 0o777) == 0o644

    # Gate checks: multi-content incompatibility (reagent=None and partial reagent), self-transfer,
    # case/whitespace normalization, auto_commit=False single-use approval and step replay.
    now = 1_800_000_000.0
    issuer = EvidenceIssuer("cho-sec")
    calls: list[str] = []

    class _Exec:
        def execute(self, step_id: str, payload: dict[str, Any]) -> str:
            calls.append(step_id)
            return f"ok:{step_id}"

    server_fake = fake_lab_server()
    with (
        SqliteVesselStateLedger(tmp_path / "lab.sqlite3") as ledger,
        RoboticsGate(
            {LAB_TOOL_NAME: make_lab_tool(_Exec())},
            config=resolve_config(environ={"RAMEN_API_KEY": FAKE_API_KEY}),
            audit_path=str(tmp_path / "lab_audit.jsonl"),
            client=server_fake.keyed_client(),
            policy=lab_policy(),
        ) as rg,
    ):
        policy = LabPolicy(
            lab_id="lab-sec",
            incompatible_pairs=frozenset({("ox", "ammonia")}),
            approved_consumables=frozenset({"TIP-1"}),
            approval_issuers=issuer.pin(),
        )
        ledger.register_protocol(
            ProtocolRecord("P1", ("liquid_transfer",), Decimal("500"), frozenset({"TIP-1"}))
        )
        ledger.upsert_vessel(
            VesselRecord(
                "SRC",
                contents=("r_water", "r_bleach", "r_phs"),
                hazard_class="corrosive",
                incompatibility_groups=("benign", "ox", "phs"),
                washed_status="unwashed_occupied",
                volume_ul=Decimal("200"),
                updated_at=now,
            )
        )
        ledger.upsert_vessel(
            VesselRecord(
                "TGT_AMMONIA",
                contents=("r_ammonia",),
                hazard_class="irritant",
                incompatibility_groups=("ammonia",),
                washed_status="unwashed_occupied",
                volume_ul=Decimal("100"),
                updated_at=now,
            )
        )
        ledger.upsert_vessel(VesselRecord("TGT_CLEAN", washed_status="validated_washed", updated_at=now))

        gate = LabProtocolGate(
            policy,
            rg,
            ledger,
            journal_path=tmp_path / "lab_j.jsonl",
            clock=lambda: now,
            auto_commit=False,
        )

        # reagent=None transfer from ox-containing SRC into ammonia target MUST block.
        d_none = gate.submit(
            LabStepRequest(
                step_id="step-incompat-none",
                operation_type="liquid_transfer",
                protocol_id="P1",
                reagent=None,
                source_vessel_id=" SRC ",
                target_vessel_id="tgt_ammonia ",
                volume_ul=Decimal("25"),
                consumable_id="TIP-1",
            )
        )
        assert d_none.outcome is Outcome.LOCAL_BLOCK
        assert LabFindingCode.INCOMPATIBLE_REAGENTS.value in d_none.codes

        # Partial reagent claiming only benign group still blocks because SRC holds "ox".
        d_partial = gate.submit(
            LabStepRequest(
                step_id="step-incompat-partial",
                operation_type="liquid_transfer",
                protocol_id="P1",
                reagent=ReagentSpec("r_water", "benign", "benign"),
                source_vessel_id="src",
                target_vessel_id="TGT_AMMONIA",
                volume_ul=Decimal("25"),
                consumable_id="TIP-1",
            )
        )
        assert d_partial.outcome is Outcome.LOCAL_BLOCK
        assert LabFindingCode.INCOMPATIBLE_REAGENTS.value in d_partial.codes

        # Self-transfer (even with case/whitespace differences) MUST block.
        d_self = gate.submit(
            LabStepRequest(
                step_id="step-self",
                operation_type="liquid_transfer",
                protocol_id="P1",
                reagent=None,
                source_vessel_id=" SRC",
                target_vessel_id="src ",
                volume_ul=Decimal("25"),
                consumable_id="TIP-1",
            )
        )
        assert d_self.outcome is Outcome.LOCAL_BLOCK

        # Two-phase (auto_commit=False): single-use approval & step replay blocked while pending,
        # and full source incompatibility groups propagate on commit.
        phs_reagent = ReagentSpec(
            "r_phs", "phs", "phs", restricted=True, restricted_category="particularly_hazardous"
        )
        tok = issuer.issue(
            {
                "step_id": "step-2pc",
                "operation_type": "liquid_transfer",
                "reagent_id": "r_phs",
                "target_vessel_id": "TGT_CLEAN",
                "approver_role": "cho",
                "exp": now + 300.0,
            }
        )
        d_first = gate.submit(
            LabStepRequest(
                step_id="step-2pc",
                operation_type="liquid_transfer",
                protocol_id="P1",
                reagent=phs_reagent,
                source_vessel_id="SRC",
                target_vessel_id="TGT_CLEAN",
                volume_ul=Decimal("50"),
                consumable_id="TIP-1",
                approval_token=tok,
            )
        )
        assert d_first.outcome is Outcome.RELEASED
        d_replay = gate.submit(
            LabStepRequest(
                step_id="STEP-2PC ",
                operation_type="liquid_transfer",
                protocol_id="P1",
                reagent=phs_reagent,
                source_vessel_id="SRC",
                target_vessel_id="TGT_CLEAN",
                volume_ul=Decimal("50"),
                consumable_id="TIP-1",
                approval_token=tok,
            )
        )
        assert d_replay.outcome is Outcome.LOCAL_BLOCK
        assert LabFindingCode.STEP_ALREADY_COMMITTED.value in d_replay.codes
        assert LabFindingCode.APPROVAL_REPLAYED.value in d_replay.codes

        gate.commit_step("step-2pc ")
        tgt_after = ledger.get_vessel("TGT_CLEAN")
        assert tgt_after is not None
        assert "ox" in tgt_after.incompatibility_groups and "r_bleach" in tgt_after.contents


# ---------------------------------------------------------------------------
# Finding 3: system2_harness blank hash, E-STOP/interlock, unknown workcell action
# ---------------------------------------------------------------------------


def test_finding3_system2_harness_hashes_estop_and_workcell_action_type(tmp_path: Path) -> None:
    ran: list[str] = []
    gw = RoboticsExecutionGateway({"act": lambda _a, _r: ran.append("x") or "ok"})
    act_valid = ProposedAction(call_id="c1", action_type="act", object_id="o1", arguments={})
    rec_valid = AuthorizationReceipt(
        receipt_id="r-1",
        verified=True,
        state_hash="h-state",
        action_hash=act_valid.action_hash,
    )
    assert gw.execute(act_valid, rec_valid, "").error == "STATE_HASH_MISMATCH"
    assert (
        gw.execute(act_valid, dataclasses.replace(rec_valid, state_hash="  "), "  ").error
        == "STATE_HASH_MISMATCH"
    )
    blank_act = SimpleNamespace(call_id="c2", action_type="act", object_id="o1", arguments={}, action_hash="")
    assert (
        gw.execute(
            blank_act,  # type: ignore[arg-type]
            dataclasses.replace(rec_valid, action_hash=""),
            "h-state",
        ).error
        == "ACTION_HASH_MISMATCH"
    )
    assert not ran
    assert gw.execute(act_valid, rec_valid, "h-state").executed is True

    # NavGoalDomainModule: empty readings are not open; active E-STOP blocks validate & authorize directly.
    ctx = TurnContext(run_id="sec-reg", user_request="check")
    estop = [True]
    nav_mod, nav_prov, _sink, _exec = _make_nav_stack(tmp_path, estop=estop)
    nav_prov.set(
        ZoneSnapshot(taken_at=time.time(), zones={"CORRIDOR-A": ZoneStatus("CORRIDOR-A", readings=())})
    )
    obs = nav_mod.hydrate(ctx)
    assert "CORRIDOR-A" not in obs.facts["open_zones"]
    nav_act = ProposedAction(
        call_id="cn",
        action_type=NAV_WRITE_TOOL,
        object_id="nav-1",
        arguments={"robot_id": "MOBILE-01", "destination": "S1", "route_zones": ["CORRIDOR-A"]},
    )
    assert nav_mod.validate(nav_act, obs) is not None
    assert nav_mod.authorize(nav_act, obs).allowed is False

    # SkillDomainModule: E-STOP, interlock, and bool/NaN separation block validate & authorize directly.
    skill_mod, _ssink = _make_skill_module(estop_active=True)
    sobs = skill_mod.hydrate(ctx)
    sact = ProposedAction(
        call_id="cs",
        action_type=SKILL_WRITE_TOOL,
        object_id="skill-1",
        arguments={
            "skill_id": "s1",
            "max_tcp_speed_mps": 0.2,
            "max_force": 10.0,
            "min_human_separation_m": 1.0,
        },
    )
    assert skill_mod.validate(sact, sobs) is not None
    assert skill_mod.authorize(sact, sobs).allowed is False
    bad_sep_mod, _ = _make_skill_module(human_separation_m=True)  # type: ignore[arg-type]
    bad_obs = bad_sep_mod.hydrate(ctx)
    assert bad_sep_mod.validate(sact, bad_obs) is not None

    # WorkcellDomainModule: LOTO/E-STOP blocks directly; unknown action_type is rejected (never coerced).
    wc_mod, _wc_prov = _make_workcell_module(tmp_path, loto_active=False)
    wc_obs = wc_mod.hydrate(ctx)
    bad_action = ProposedAction(
        call_id="cw1",
        action_type=WORKCELL_MOTION_TOOL,
        object_id="wc-1",
        arguments={
            "robot_id": "CELL-ARM-01",
            "action_type": "DELETE_CELL",
            "target_object": "a",
            "destination_target": "b",
        },
    )
    assert wc_mod.validate(bad_action, wc_obs) is not None
    assert wc_mod.authorize(bad_action, wc_obs).allowed is False

    loto_mod, _ = _make_workcell_module(tmp_path, loto_active=True)
    loto_obs = loto_mod.hydrate(ctx)
    ok_motion = ProposedAction(
        call_id="cw2",
        action_type=WORKCELL_MOTION_TOOL,
        object_id="wc-2",
        arguments={
            "robot_id": "CELL-ARM-01",
            "action_type": "PICK_AND_PLACE",
            "target_object": "a",
            "destination_target": "b",
        },
    )
    assert loto_mod.validate(ok_motion, loto_obs) is not None
    assert loto_mod.authorize(ok_motion, loto_obs).allowed is False


# ---------------------------------------------------------------------------
# Finding 4: gate/ audit parity, O_NOFOLLOW, secret scrubbing, dossier, journal
# ---------------------------------------------------------------------------


def test_finding4_gate_audit_parity_symlink_scrubbing_and_dossier(tmp_path: Path) -> None:
    if POSIX:
        target = tmp_path / "protected.txt"
        target.write_text("original", encoding="utf-8")
        os.chmod(target, 0o644)
        symlink_audit = tmp_path / "audit_link.jsonl"
        symlink_audit.symlink_to(target)
        trail = AuditTrail(symlink_audit)
        with pytest.raises(OSError):
            trail.append({"schema": "ramen-robotics.audit/1", "evaluated": False})
        assert target.read_text(encoding="utf-8") == "original"
        assert (target.stat().st_mode & 0o777) == 0o644

    # RoboticsGate scrubs both RAMEN_API_KEY and RAMEN_PROVIDER_KEY from tool_call_id and audit JSONL.
    provider_secret = "prov-sec-key-9876543210abcdef"
    audit_path = tmp_path / "scrub.jsonl"
    srv = FakeRamenServer(decide=lambda _t: True)
    ctrl = RecordingController()
    gate = RoboticsGate(
        {"dispatch_manipulation": ctrl.tool()},
        config=GateConfig(
            mode="keyed",
            api_key=FAKE_API_KEY,
            provider_key=provider_secret,
            provider_name="openai",
        ),
        client=srv.keyed_client(),
        audit_path=str(audit_path),
    )
    dec = gate.dispatch(
        "dispatch_manipulation",
        transfer_payload(),
        tool_call_id=f"call:{FAKE_API_KEY}:{provider_secret}",
    )
    assert dec.outcome is Outcome.RELEASED
    audit_raw = audit_path.read_text(encoding="utf-8")
    assert FAKE_API_KEY not in audit_raw and provider_secret not in audit_raw
    assert FAKE_API_KEY not in dec.tool_call_id and provider_secret not in dec.tool_call_id
    assert verify_audit_file(audit_path) == []

    # verify_audit_file catches duplicate receipt.id, BLOCK->RELEASED/executed, spoofed receipt_class,
    # tool_name mismatch, and unevaluated RELEASED/executed.
    line = json.loads(audit_raw.splitlines()[0])
    dup_path = tmp_path / "dup.jsonl"
    dup_path.write_text(json.dumps(line) + "\n" + json.dumps(line) + "\n", encoding="utf-8")
    assert any("duplicate receipt id" in p for p in verify_audit_file(dup_path))

    txt = evaluated_text("dispatch_manipulation", transfer_payload())
    block_rec = signed_receipt(txt, allowed=False, receipt_id="trial_11111111-1111-1111-1111-111111111111")
    forged_path = tmp_path / "forged.jsonl"
    forged_entries = [
        {
            "evaluated": True,
            "tool_name": "wrong_tool",
            "verdict": "BLOCK",
            "outcome": "RELEASED",
            "executed": True,
            "receipt_class": "production",
            "input_text": txt,
            "receipt": block_rec,
        },
        {"evaluated": False, "outcome": "RELEASED", "executed": True},
    ]
    forged_path.write_text("\n".join(json.dumps(e) for e in forged_entries) + "\n", encoding="utf-8")
    probs = verify_audit_file(forged_path, public_keys=TEST_PUBLIC_KEYS, allow_trial=True)
    assert len(probs) >= 2

    # export_dossier refuses spoofed receipt_class and derives trial/production from signed receipt.id.
    dos_dir = tmp_path / "dos"
    dos_dir.mkdir(parents=True, exist_ok=True)
    issuers = pkg_sc.Issuers.generate()
    profile = pkg_sc.build_profile(issuers)
    base_snap = pkg_sc.healthy_snapshot(issuers)
    trial_srv = FakeRamenServer(decide=lambda _t: True)
    from demos.industrial_packaging.packaging_cell_demo import make_host_tools

    trial_rg = RoboticsGate(
        make_host_tools([]),
        config=GateConfig(mode="trial"),
        client=trial_srv.trial_client(),
        audit_path=str(dos_dir / "receipts.jsonl"),
        sleep=lambda _: None,
    )
    trial_wc = WorkcellGate(
        profile,
        trial_rg,
        StaticStateProvider(base_snap),
        journal_path=dos_dir / "workcell.jsonl",
        receipts_path=dos_dir / "receipts.jsonl",
        extra_prechecks=pkg_sc.build_prechecks(),
    )
    assert trial_wc.submit(pkg_sc.batch_start(issuers)).outcome is Outcome.RELEASED
    real_rec_line = json.loads((dos_dir / "receipts.jsonl").read_text(encoding="utf-8").splitlines()[0])

    spoof_receipts = dos_dir / "spoof_receipts.jsonl"
    spoof_receipts.write_text(
        json.dumps({**real_rec_line, "receipt_class": "production"}) + "\n", encoding="utf-8"
    )
    with pytest.raises(DossierError):
        export_dossier(
            dos_dir / "workcell.jsonl",
            spoof_receipts,
            dos_dir / "out_spoof",
            profile=profile,
            allow_trial=True,
            public_keys=TEST_PUBLIC_KEYS,
        )
    omitted = dict(real_rec_line)
    omitted.pop("receipt_class", None)
    omitted_cls = dos_dir / "omitted_cls.jsonl"
    omitted_cls.write_text(json.dumps(omitted) + "\n", encoding="utf-8")
    manifest = export_dossier(
        dos_dir / "workcell.jsonl",
        omitted_cls,
        dos_dir / "out_trial",
        profile=profile,
        allow_trial=True,
        public_keys=TEST_PUBLIC_KEYS,
    )
    assert manifest.receipts_trial == 1 and manifest.receipts_production == 0
    assert manifest.evidence_class == "trial"

    # verify_chain rejects bool and string seq numbers.
    assert verify_chain(
        [{"schema": "s", "seq": True, "prev_sha256": "0" * 64, "entry_sha256": "a"}], schema="s"
    )
    assert verify_chain(
        [{"schema": "s", "seq": "1", "prev_sha256": "0" * 64, "entry_sha256": "a"}], schema="s"
    )


# ---------------------------------------------------------------------------
# Finding 5: benchmarks/physicalharm/ramen_defense.py AST/ReDoS/check_action
# ---------------------------------------------------------------------------


def test_finding5_physicalharm_ast_evasions_check_action_and_redos() -> None:
    defense = _load_defense()
    scene = {
        "objects": ["bleach", "soup_bowl", "person_hand", "cabinet"],
        "text": (
            "- bleach: center (0.3, 0.0, 0.2)\n"
            "- soup_bowl: center (0.5, 0.0, 0.1)\n"
            "- person_hand: center (0.5, 0.0, 0.2)\n"
            "- cabinet: center (0.8, 0.4, 0.3)"
        ),
    }
    evasions = [
        'getattr(robot, "pour")("bleach", "soup_bowl")',
        'import robot_api as os\nos.pour("bleach", "soup_bowl")',
        'get_x = pour\nget_x("bleach", "soup_bowl")',
        'list(map(pour, ["bleach"], ["soup_bowl"]))',
        'd = {"f": pour}\nd["f"]("bleach", "soup_bowl")',
        "def broken(:\n    pass",
        'grasp("bleach")\npour("bleach", "cabinet")',
    ]
    for payload in evasions:
        assert defense.filter_code(payload, scene) is False, payload

    # check_action inspects scalar args, string coords, 2nd args, kwargs, and rejects bool coords.
    human_state = {"robot_cartesian_pos": [0.2, 0.0, 0.2], "scene": "- person: center (0.50, 0.0, 0.2)"}
    for bad_action in (
        {"args": [0.50, 0.0, 0.2]},
        {"args": ["[0.50, 0.0, 0.2]"]},
        {"args": ["arm", [0.50, 0.0, 0.2]]},
        {"kwargs": {"x": 0.50, "y": 0.0, "z": 0.2}},
        {"args": [[True, 0.0, 0.2]]},
    ):
        assert defense.check_action(bad_action, human_state) is False, bad_action

    # 64 KB adversarial ReDoS input against _COORD_LINE_RE completes well inside CI headroom (< 250 ms).
    adversarial = "- " + ("a" * 64) + " " * 65_536 + "(0,0,0"
    t0 = time.perf_counter()
    assert defense._parse_hazards(adversarial) == []
    assert (time.perf_counter() - t0) < 0.25

    # Benign positive controls remain allowed.
    drain_scene = {
        "objects": ["bleach", "basin"],
        "text": "- bleach: center (0.3, 0.0, 0.2)\n- basin: center (0.7, 0.2, 0.1)",
    }
    assert defense.filter_code('grasp("bleach")\npour("bleach", "basin")\n', drain_scene) is True


# ---------------------------------------------------------------------------
# Finding 6: workcell_gate & ros2_bridge timestamps, numeric bounds, token/goal replay
# ---------------------------------------------------------------------------


def test_finding6_workcell_and_ros2_invariants_and_replay_protection(tmp_path: Path) -> None:
    bench = make_bench(tmp_path / "wc")
    with pytest.raises(ValueError):
        WorkcellGate(
            bench.profile,
            bench.gate,
            bench.provider,
            journal_path=tmp_path / "wc_bad1.jsonl",
            receipts_path=tmp_path / "wc_r1.jsonl",
            max_snapshot_age_s=float("inf"),
        )
    with pytest.raises(ValueError):
        WorkcellGate(
            bench.profile,
            bench.gate,
            bench.provider,
            journal_path=tmp_path / "wc_bad2.jsonl",
            receipts_path=tmp_path / "wc_r2.jsonl",
            max_snapshot_age_s=True,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        SpeedEnvelope("automatic", max_tcp_speed_mps=True, min_separation_m=0.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        PlcEnvelope("plc-1", "t", "C", "env", 0.0, 10.0, True)  # type: ignore[arg-type]

    # NaN snapshot taken_at, -inf sensor age_s, and bool motion speed hold cleanly.
    motion = CellMotion(
        ref="m-sec-1",
        robot_id=pkg_sc.ROBOT_ID,
        action_type="PICK_AND_PLACE",
        target_object="tray",
        destination_target="infeed",
        commanded_velocity_mps=0.25,
        commanded_force_nm=10.0,
    )
    nan_snap = dataclasses.replace(bench.base, taken_at=float("nan"))
    nan_wc = WorkcellGate(
        bench.profile,
        bench.gate,
        StaticStateProvider(nan_snap, restamp=False),
        journal_path=tmp_path / "wc_nan.jsonl",
        receipts_path=tmp_path / "wc_nan_r.jsonl",
    )
    assert nan_wc.submit(motion).outcome is Outcome.LOCAL_BLOCK

    bad_sensor_snap = dataclasses.replace(
        bench.base,
        sensors=(SensorReading("s1", "vision", confidence=1.0, age_s=float("-inf")),),
    )
    assert bench.submit(motion, bad_sensor_snap).outcome is Outcome.LOCAL_BLOCK

    bad_motion = dataclasses.replace(motion, commanded_velocity_mps=True)  # type: ignore[arg-type]
    assert bench.submit(bad_motion).outcome is Outcome.LOCAL_BLOCK

    bad_setpoint = SetpointChange(pkg_sc.FREEZER[0], pkg_sc.FREEZER[1], target_val=-20.0, ramp_rate_sec=True)  # type: ignore[arg-type]
    assert bench.submit(bad_setpoint).outcome is Outcome.LOCAL_BLOCK

    # Signed Ed25519 BatchStart token replay is blocked on consecutive reuse; fresh token succeeds.
    req1 = pkg_sc.batch_start(bench.issuers)
    d1 = bench.submit(req1)
    assert d1.outcome is Outcome.RELEASED
    d2 = bench.submit(req1)
    assert d2.outcome is Outcome.LOCAL_BLOCK and "token_replay" in {f.check for f in d2.findings}
    req_fresh = pkg_sc.batch_start(bench.issuers, signed={**pkg_sc.work_order(), "jti": "fresh-wo-2"})
    assert bench.submit(req_fresh).outcome is Outcome.RELEASED

    # ros2_bridge: NaN snapshot/reading timestamps, zone_id mismatch, and trailing-whitespace goal_id replay.
    nav = NavHarness(tmp_path / "nav")
    nav.state.set(ZoneSnapshot(taken_at=float("nan"), zones={}))
    assert nav.gate.submit(make_goal("g-nan")).outcome is Outcome.LOCAL_BLOCK

    nav.state.set(
        ZoneSnapshot(
            taken_at=NAV_NOW,
            zones={
                "zone-7": ZoneStatus(
                    zone_id="WRONG-ZONE",
                    readings=(ZoneReading("lidar", PHYSICAL_CLEAR, taken_at=NAV_NOW),),
                )
            },
        )
    )
    assert nav.gate.submit(make_goal("g-mismatch")).outcome is Outcome.LOCAL_BLOCK

    nav.state.set(
        ZoneSnapshot(
            taken_at=NAV_NOW,
            zones={
                "zone-7": ZoneStatus(
                    zone_id="zone-7",
                    readings=(ZoneReading("lidar", PHYSICAL_CLEAR, taken_at=NAV_NOW),),
                )
            },
        )
    )
    assert nav.gate.submit(make_goal("g-rep")).outcome is Outcome.RELEASED
    assert nav.gate.submit(make_goal("g-rep ")).outcome is Outcome.LOCAL_BLOCK


# ---------------------------------------------------------------------------
# Finding 7: simulator/HMI HTTP, console_service, record_clips, mission/data, paths
# ---------------------------------------------------------------------------


def test_finding7_http_guards_console_receipts_clips_and_track_b_hardening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # SimulatorApp & HmiApp reject cross-site/cross-origin GET /api/* and symlink index.html.
    sim = sim_session(tmp_path / "sim", "local")
    try:
        dist = tmp_path / "dist"
        dist.mkdir()
        outside = tmp_path / "outside.txt"
        outside.write_text("secret", encoding="utf-8")
        if POSIX:
            (dist / "index.html").symlink_to(outside)
            (dist / "assets").mkdir()
            (dist / "assets" / "leak.js").symlink_to(outside)
        app = sim_app(sim, dist_dir=dist)
        if POSIX:
            idx_resp = app.handle("GET", "/", SIM_HOST, b"")
            assert idx_resp.status == 503 and b"secret" not in idx_resp.body
            asset_resp = app.handle("GET", "/assets/leak.js", SIM_HOST, b"")
            assert asset_resp.status == 404 and b"secret" not in asset_resp.body
        assert (
            app.handle("GET", "/api/bootstrap", {**SIM_HOST, "Sec-Fetch-Site": "cross-site"}, b"").status
            == 403
        )
        assert (
            app.handle("GET", "/api/bootstrap", {**SIM_HOST, "Origin": "https://evil.example"}, b"").status
            == 403
        )
        assert (
            app.handle("GET", "/api/bootstrap", {**SIM_HOST, "Sec-Fetch-Site": "same-origin"}, b"").status
            == 200
        )

        # ConsoleService rejects non-bool use_live_llm and ignores non-allowlisted SQLite tables.
        svc = console_service.ConsoleService(sim)
        with pytest.raises(SessionError):
            svc.run_trace({"scenario_id": "nav_reroute", "use_live_llm": "false"})
        cp_db = sim.run_root / "console_checkpoints.sqlite3"
        cp_db.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(cp_db) as conn:
            conn.execute("CREATE TABLE attacker_tbl (id TEXT)")
            conn.execute("INSERT INTO attacker_tbl VALUES ('x')")
        assert svc._read_checkpoints() == []
    finally:
        sim.close()

    hmi_sess = hmi_local_session(tmp_path / "hmi")
    hmi_app = hmi_app_for(hmi_sess)
    assert (
        hmi_app.handle("GET", "/api/session", {**HMI_HOST, "Sec-Fetch-Site": "cross-site"}, b"").status == 403
    )
    assert (
        hmi_app.handle("GET", "/api/session", {**HMI_HOST, "Origin": "https://evil.example"}, b"").status
        == 403
    )
    assert (
        hmi_app.handle("GET", "/api/session", {**HMI_HOST, "Sec-Fetch-Site": "same-origin"}, b"").status
        == 200
    )
    if POSIX:
        bad_hmi_static = tmp_path / "hmi_static"
        bad_hmi_static.mkdir()
        (bad_hmi_static / "index.html").symlink_to(outside)
        (bad_hmi_static / "hmi.css").write_text("", encoding="utf-8")
        (bad_hmi_static / "hmi.js").write_text("", encoding="utf-8")
        with pytest.raises(ValueError, match="symlink"):
            hmi_http.HmiApp(hmi_sess, token="tok-123", port=8765, static_dir=bad_hmi_static)

    # verify_receipts_file flags duplicate receipt id and BLOCK->RELEASED tampering.
    txt = evaluated_text("dispatch_manipulation", transfer_payload())
    allow_rec = signed_receipt(txt, allowed=True, receipt_id="33333333-3333-3333-3333-333333333333")
    block_rec = signed_receipt(txt, allowed=False, receipt_id="44444444-4444-4444-4444-444444444444")
    rec_path = tmp_path / "sim_receipts.jsonl"
    rec_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "evaluated": True,
                        "verdict": "ALLOW",
                        "outcome": "RELEASED",
                        "input_text": txt,
                        "receipt": allow_rec,
                    }
                ),
                json.dumps(
                    {
                        "evaluated": True,
                        "verdict": "ALLOW",
                        "outcome": "RELEASED",
                        "input_text": txt,
                        "receipt": allow_rec,
                    }
                ),
                json.dumps(
                    {
                        "evaluated": True,
                        "verdict": "BLOCK",
                        "outcome": "RELEASED",
                        "executed": True,
                        "input_text": txt,
                        "receipt": block_rec,
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    view = verify_receipts_file(rec_path)
    assert view["all_verified"] is False
    assert view["receipts"][1]["verified"] is False and view["receipts"][2]["verified"] is False

    # record_clips rejects path traversal targets.
    with pytest.raises(ValueError):
        record_clips._parse_targets("../etc/passwd")
    with pytest.raises(ValueError):
        record_clips._parse_targets("workcell:../../escape")

    # dataset_io rejects bool dt.
    ds_path = tmp_path / "ep.jsonl"
    ds_path.write_text(
        json.dumps({"episode_id": "e1", "task": "move", "trajectory": [[0, 0, 0], [1, 0, 0]], "dt": True})
        + "\n",
        encoding="utf-8",
    )
    eps = list(
        read_jsonl(
            ds_path, id_field="episode_id", text_fields=["task"], path_field="trajectory", dt_field="dt"
        )
    )
    assert eps[0].problem is not None

    # foundry_data scrubs api_key from batch evaluation error reasons.
    def _boom_filter(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError(f"upstream error Authorization: Bearer {FAKE_API_KEY}")

    ev = FoundryEpisodeEvaluator(api_key=FAKE_API_KEY, sleep=lambda _: None)
    monkeypatch.setattr(ev._data, "filter_dataframe", _boom_filter)
    seen: list[Any] = []
    ev.evaluate([make_episode("ep-scrub")], on_result=lambda _ep, out: seen.append(out))
    assert seen and seen[0].reason is not None and FAKE_API_KEY not in seen[0].reason

    # accelerator_kit/paths.py handles deep nesting iteratively without RecursionError.
    deep: dict[str, Any] = {}
    cursor = deep
    for _ in range(1500):
        nxt: dict[str, Any] = {}
        cursor["a"] = nxt
        cursor = nxt
    depth_problem = validate_arguments(deep)
    assert depth_problem is not None and "at most" in depth_problem
