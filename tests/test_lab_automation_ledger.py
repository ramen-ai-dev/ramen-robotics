"""Offline tests for SqliteVesselStateLedger, permissions, WAL mode, Decimal fidelity, and revisions."""

from __future__ import annotations

import os
import sqlite3
import stat
from decimal import Decimal
from pathlib import Path

import pytest

from ramen_robotics.lab_automation import (
    DuplicateApprovalError,
    LabPolicy,
    LabPolicyError,
    LedgerError,
    ProtocolRecord,
    RevisionConflictError,
    SqliteVesselStateLedger,
    VesselRecord,
    VesselStateLedger,
)


def test_sqlite_ledger_permissions_wal_and_protocol_conformance(tmp_path: Path) -> None:
    db_dir = tmp_path / "secure_ledger"
    db_path = db_dir / "vessels.sqlite3"
    with SqliteVesselStateLedger(db_path) as ledger:
        assert isinstance(ledger, VesselStateLedger)
        assert ledger.revision() == 0

        if os.name == "posix":
            assert stat.S_IMODE(db_dir.stat().st_mode) == 0o700
            assert stat.S_IMODE(db_path.stat().st_mode) == 0o600

        conn = sqlite3.connect(str(db_path))
        try:
            mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            assert mode == "wal"
        finally:
            conn.close()

        rev1 = ledger.upsert_vessel(
            VesselRecord(
                vessel_id="V-DEC-1",
                contents=("reagent_a",),
                hazard_class="mild_acid",
                incompatibility_groups=("weak_acid",),
                washed_status="unwashed_occupied",
                volume_ul=Decimal("123.456789"),
                capacity_ul=Decimal("1000.000001"),
                max_temp_c=Decimal("37.5"),
                updated_at=1_700_000_000.0,
            )
        )
        assert rev1 == 1
        loaded = ledger.get_vessel("V-DEC-1")
        assert loaded is not None
        assert loaded.volume_ul == Decimal("123.456789")
        assert loaded.capacity_ul == Decimal("1000.000001")
        assert loaded.max_temp_c == Decimal("37.5")
        assert loaded.revision == 1

        rev2 = ledger.register_protocol(
            ProtocolRecord(
                protocol_id="P-01",
                allowed_operations=("liquid_transfer", "reagent_dispense"),
                max_step_volume_ul=Decimal("500.25"),
                approved_consumables=frozenset({"TIP-1"}),
                max_temp_c=Decimal("65.0"),
                requires_containment=True,
                description="General liquid handling",
            )
        )
        assert rev2 == 2
        proto = ledger.get_protocol("P-01")
        assert proto is not None
        assert proto.max_step_volume_ul == Decimal("500.25")
        assert proto.requires_containment is True

        rev3 = ledger.register_lims_domain("LIMS.Internal.Lab")
        assert rev3 == 3
        assert ledger.list_lims_domains() == frozenset({"lims.internal.lab"})

    if os.name == "posix":
        assert stat.S_IMODE(db_path.stat().st_mode) == 0o600
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{db_path}{suffix}")
            if sidecar.exists():
                assert stat.S_IMODE(sidecar.stat().st_mode) == 0o600


def test_apply_step_commit_checks_revision_and_single_use_approvals(tmp_path: Path) -> None:
    db_path = tmp_path / "ledger.sqlite3"
    with SqliteVesselStateLedger(db_path) as ledger:
        v1 = VesselRecord(
            vessel_id="V-1",
            contents=("r1",),
            volume_ul=Decimal("100.00"),
            capacity_ul=Decimal("500.00"),
            updated_at=100.0,
        )
        rev = ledger.upsert_vessel(v1)
        assert rev == 1

        with pytest.raises(RevisionConflictError):
            ledger.apply_step_commit(
                step_id="s1",
                expected_revision=0,
                source_update=None,
                target_update=v1,
                approval_digest=None,
                committed_at=101.0,
            )

        updated = VesselRecord(
            vessel_id="V-1",
            contents=("r1", "r2"),
            volume_ul=Decimal("150.25"),
            capacity_ul=Decimal("500.00"),
            washed_status="unwashed_occupied",
            updated_at=101.0,
        )
        new_rev = ledger.apply_step_commit(
            step_id="s1",
            expected_revision=rev,
            source_update=None,
            target_update=updated,
            approval_digest="digest-abc",
            committed_at=101.0,
        )
        assert new_rev == 2
        assert ledger.is_step_committed("s1") is True
        assert ledger.is_approval_consumed("digest-abc") is True
        stored = ledger.get_vessel("V-1")
        assert stored is not None and stored.volume_ul == Decimal("150.25") and stored.revision == 2

        with pytest.raises(LedgerError):
            ledger.apply_step_commit(
                step_id="s1",
                expected_revision=new_rev,
                source_update=None,
                target_update=None,
                approval_digest=None,
                committed_at=102.0,
            )

        with pytest.raises(DuplicateApprovalError):
            ledger.apply_step_commit(
                step_id="s2",
                expected_revision=new_rev,
                source_update=None,
                target_update=None,
                approval_digest="digest-abc",
                committed_at=102.0,
            )

    with pytest.raises(LedgerError):
        ledger.revision()


def test_decimal_and_policy_validation_rejects_floats_and_non_finite() -> None:
    with pytest.raises(LabPolicyError):
        VesselRecord(vessel_id="V-F", volume_ul=1.5)  # type: ignore[arg-type]
    with pytest.raises(LabPolicyError):
        VesselRecord(vessel_id="V-N", volume_ul=Decimal("NaN"))
    with pytest.raises(LabPolicyError):
        VesselRecord(vessel_id="V-Z", capacity_ul=Decimal("0"))
    with pytest.raises(LabPolicyError):
        LabPolicy(lab_id="bad:id")
    with pytest.raises(LabPolicyError):
        LabPolicy(lab_id="ok", max_vessel_age_s=-1.0)
    with pytest.raises(LabPolicyError):
        ProtocolRecord(protocol_id="P", allowed_operations=(), max_step_volume_ul=Decimal("10"))
