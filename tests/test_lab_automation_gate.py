"""Offline tests for LabProtocolGate: auto-commit, two-phase commit, replay, block store, and tampering."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ramen_robotics.gate import (
    Outcome,
    RoboticsGate,
    SqliteBlockStore,
    resolve_config,
    verify_audit_file,
)
from ramen_robotics.lab_automation import (
    LAB_JOURNAL_SCHEMA,
    LAB_TOOL_NAME,
    LabFindingCode,
    LabPolicy,
    LabProtocolGate,
    LabStepRequest,
    ProtocolRecord,
    ReagentSpec,
    RevisionConflictError,
    SqliteVesselStateLedger,
    VesselRecord,
    lab_policy,
    make_lab_tool,
)
from ramen_robotics.workcell_gate import EvidenceIssuer, read_entries, verify_chain
from tests.fakes import FAKE_API_KEY, FakeRamenServer
from tests.test_lab_automation_demo import fake_lab_server

NOW = 1_800_000_000.0


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def execute(self, step_id: str, payload: dict[str, Any]) -> str:  # type: ignore[override]
        self.calls.append(step_id)
        return f"done:{step_id}"


def test_gate_auto_commit_single_use_replay_block_store_and_journal(tmp_path: Path) -> None:
    issuer = EvidenceIssuer("cho-1")
    server = fake_lab_server()
    exec_rec = _Recorder()
    audit_path = tmp_path / "audit.jsonl"
    journal_path = tmp_path / "journal.jsonl"
    store = SqliteBlockStore(str(tmp_path / "blocks.sqlite3"))
    try:
        with (
            SqliteVesselStateLedger(tmp_path / "ledger.sqlite3") as ledger,
            RoboticsGate(
                {LAB_TOOL_NAME: make_lab_tool(exec_rec)},
                config=resolve_config(environ={"RAMEN_API_KEY": FAKE_API_KEY}),
                audit_path=str(audit_path),
                client=server.keyed_client(),
                policy=lab_policy(),
                block_store=store,
            ) as robotics_gate,
        ):
            policy = LabPolicy(
                lab_id="lab-g1",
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
                    contents=("r_phs",),
                    hazard_class="phs",
                    incompatibility_groups=("phs",),
                    washed_status="unwashed_occupied",
                    volume_ul=Decimal("200"),
                    updated_at=NOW,
                )
            )
            ledger.upsert_vessel(VesselRecord("TGT", washed_status="validated_washed", updated_at=NOW))
            gate = LabProtocolGate(
                policy, robotics_gate, ledger, journal_path=journal_path, clock=lambda: NOW
            )

            reagent = ReagentSpec(
                "r_phs", "phs", "phs", restricted=True, restricted_category="particularly_hazardous"
            )
            token = issuer.issue(
                {
                    "step_id": "step-ok",
                    "operation_type": "liquid_transfer",
                    "reagent_id": "r_phs",
                    "target_vessel_id": "TGT",
                    "approver_role": "cho",
                    "exp": NOW + 300.0,
                }
            )
            d1 = gate.submit(
                LabStepRequest(
                    step_id="step-no-tok",
                    operation_type="liquid_transfer",
                    protocol_id="P1",
                    reagent=reagent,
                    source_vessel_id="SRC",
                    target_vessel_id="TGT",
                    volume_ul=Decimal("50"),
                    consumable_id="TIP-1",
                )
            )
            assert d1.outcome is Outcome.LOCAL_BLOCK and d1.hold and len(server.requests) == 0

            d2 = gate.submit(
                LabStepRequest(
                    step_id="step-ok",
                    operation_type="liquid_transfer",
                    protocol_id="P1",
                    reagent=reagent,
                    source_vessel_id="SRC",
                    target_vessel_id="TGT",
                    volume_ul=Decimal("50"),
                    consumable_id="TIP-1",
                    approval_token=token,
                    approver_role="cho",
                )
            )
            assert d2.outcome is Outcome.RELEASED and d2.committed and exec_rec.calls == ["step-ok"]
            src_after = ledger.get_vessel("SRC")
            tgt_after = ledger.get_vessel("TGT")
            assert src_after is not None and src_after.volume_ul == Decimal("150")
            assert (
                tgt_after is not None
                and tgt_after.volume_ul == Decimal("50")
                and "r_phs" in tgt_after.contents
            )

            d3 = gate.submit(
                LabStepRequest(
                    step_id="step-ok",
                    operation_type="liquid_transfer",
                    protocol_id="P1",
                    reagent=reagent,
                    source_vessel_id="SRC",
                    target_vessel_id="TGT",
                    volume_ul=Decimal("50"),
                    consumable_id="TIP-1",
                    approval_token=token,
                    approver_role="cho",
                )
            )
            assert d3.outcome is Outcome.LOCAL_BLOCK
            assert LabFindingCode.APPROVAL_REPLAYED in d3.codes
            assert LabFindingCode.STEP_ALREADY_COMMITTED in d3.codes
            assert len(server.requests) == 1

        assert verify_audit_file(audit_path, allow_trial=False) == []
        assert verify_chain(read_entries(journal_path), schema=LAB_JOURNAL_SCHEMA) == []
        assert store.count() >= 1
    finally:
        store.close()


def test_two_phase_commit_and_revision_conflict(tmp_path: Path) -> None:
    server = fake_lab_server()
    exec_rec = _Recorder()
    with (
        SqliteVesselStateLedger(tmp_path / "two_phase.sqlite3") as ledger,
        RoboticsGate(
            {LAB_TOOL_NAME: make_lab_tool(exec_rec)},
            config=resolve_config(environ={"RAMEN_API_KEY": FAKE_API_KEY}),
            client=server.keyed_client(),
            policy=lab_policy(),
        ) as rg,
    ):
        policy = LabPolicy(lab_id="lab-2p", approved_consumables=frozenset({"TIP-1"}))
        ledger.register_protocol(ProtocolRecord("P1", ("reagent_dispense",), Decimal("500")))
        ledger.upsert_vessel(VesselRecord("T1", washed_status="clean_new", updated_at=NOW))
        gate = LabProtocolGate(
            policy, rg, ledger, journal_path=tmp_path / "j.jsonl", auto_commit=False, clock=lambda: NOW
        )
        req = LabStepRequest(
            step_id="tp-1",
            operation_type="reagent_dispense",
            protocol_id="P1",
            reagent=ReagentSpec("buf", "non_hazardous", "neutral"),
            target_vessel_id="T1",
            volume_ul=Decimal("40"),
            consumable_id="TIP-1",
        )
        dec = gate.submit(req)
        assert dec.outcome is Outcome.RELEASED and dec.committed is False
        assert gate.pending_step_ids() == ("tp-1",)
        t_before = ledger.get_vessel("T1")
        assert t_before is not None and t_before.volume_ul == Decimal("0")

        ledger.register_lims_domain("extra.internal.lab")
        with pytest.raises(RevisionConflictError):
            gate.commit_step("tp-1")

        req2 = LabStepRequest(**{**req.__dict__, "step_id": "tp-2"})
        dec2 = gate.submit(req2)
        assert dec2.outcome is Outcome.RELEASED and not dec2.committed
        new_rev = gate.commit_step("tp-2")
        t_after = ledger.get_vessel("T1")
        assert t_after is not None and t_after.volume_ul == Decimal("40") and t_after.revision == new_rev


def test_tampered_receipt_holds_without_committing(tmp_path: Path) -> None:
    def corrupt(data: dict[str, Any]) -> None:
        data["receipt"]["signature"] = "invalid-sig"

    server = FakeRamenServer(decide=lambda _: True, tamper=corrupt)
    exec_rec = _Recorder()
    with (
        SqliteVesselStateLedger(tmp_path / "t.sqlite3") as ledger,
        RoboticsGate(
            {LAB_TOOL_NAME: make_lab_tool(exec_rec)},
            config=resolve_config(environ={"RAMEN_API_KEY": FAKE_API_KEY}),
            client=server.keyed_client(),
            policy=lab_policy(),
        ) as rg,
    ):
        policy = LabPolicy(lab_id="lab-t", approved_consumables=frozenset({"TIP-1"}))
        ledger.register_protocol(ProtocolRecord("P1", ("reagent_dispense",), Decimal("500")))
        ledger.upsert_vessel(VesselRecord("T1", washed_status="clean_new", updated_at=NOW))
        gate = LabProtocolGate(policy, rg, ledger, journal_path=tmp_path / "j.jsonl", clock=lambda: NOW)
        dec = gate.submit(
            LabStepRequest(
                step_id="tamper-1",
                operation_type="reagent_dispense",
                protocol_id="P1",
                reagent=ReagentSpec("buf", "non_hazardous", "neutral"),
                target_vessel_id="T1",
                volume_ul=Decimal("25"),
                consumable_id="TIP-1",
            )
        )
        assert dec.outcome is Outcome.HOLD_UNVERIFIED and not dec.committed and exec_rec.calls == []
        stored = ledger.get_vessel("T1")
        assert stored is not None and stored.volume_ul == Decimal("0")
