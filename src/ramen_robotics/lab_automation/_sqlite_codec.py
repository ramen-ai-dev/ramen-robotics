"""SQLite schema and row codecs for :class:`~ramen_robotics.lab_automation.SqliteVesselStateLedger`."""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal
from typing import Any, cast

from .model import (
    LabOperationType,
    ProtocolRecord,
    VesselRecord,
    WashedStatus,
    format_decimal,
    parse_decimal,
)

USER_VERSION = 1

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ledger_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vessels (
    vessel_id TEXT PRIMARY KEY COLLATE NOCASE,
    contents_json TEXT NOT NULL,
    hazard_class TEXT NOT NULL,
    incompatibility_groups_json TEXT NOT NULL,
    washed_status TEXT NOT NULL,
    residual_trace TEXT NOT NULL,
    volume_ul TEXT NOT NULL,
    capacity_ul TEXT NOT NULL,
    material TEXT NOT NULL,
    max_temp_c TEXT,
    concentration TEXT NOT NULL,
    lot_id TEXT NOT NULL,
    barcode_verified INTEGER NOT NULL,
    label_status TEXT NOT NULL,
    revision INTEGER NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS protocols (
    protocol_id TEXT PRIMARY KEY COLLATE NOCASE,
    allowed_operations_json TEXT NOT NULL,
    max_step_volume_ul TEXT NOT NULL,
    approved_consumables_json TEXT NOT NULL,
    max_temp_c TEXT,
    requires_containment INTEGER NOT NULL,
    description TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lims_domains (
    domain TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS consumed_approvals (
    token_sha256 TEXT PRIMARY KEY,
    step_id TEXT NOT NULL,
    consumed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS committed_steps (
    step_id TEXT PRIMARY KEY COLLATE NOCASE,
    ledger_revision INTEGER NOT NULL,
    committed_at REAL NOT NULL
);
"""

VESSEL_SELECT = (
    "SELECT vessel_id, contents_json, hazard_class, incompatibility_groups_json, "
    "washed_status, residual_trace, volume_ul, capacity_ul, material, max_temp_c, "
    "concentration, lot_id, barcode_verified, label_status, revision, updated_at "
    "FROM vessels WHERE vessel_id = ? COLLATE NOCASE"
)

PROTOCOL_SELECT = (
    "SELECT protocol_id, allowed_operations_json, max_step_volume_ul, "
    "approved_consumables_json, max_temp_c, requires_containment, description "
    "FROM protocols WHERE protocol_id = ? COLLATE NOCASE"
)


def write_vessel(conn: sqlite3.Connection, vessel: VesselRecord, revision: int) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO vessels "
        "(vessel_id, contents_json, hazard_class, incompatibility_groups_json, washed_status, "
        "residual_trace, volume_ul, capacity_ul, material, max_temp_c, concentration, lot_id, "
        "barcode_verified, label_status, revision, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            vessel.vessel_id,
            json.dumps(list(vessel.contents)),
            vessel.hazard_class,
            json.dumps(list(vessel.incompatibility_groups)),
            vessel.washed_status,
            vessel.residual_trace,
            format_decimal(vessel.volume_ul),
            format_decimal(vessel.capacity_ul),
            vessel.material,
            None if vessel.max_temp_c is None else format_decimal(vessel.max_temp_c),
            vessel.concentration,
            vessel.lot_id,
            1 if vessel.barcode_verified else 0,
            vessel.label_status,
            revision,
            float(vessel.updated_at),
        ),
    )


def write_protocol(conn: sqlite3.Connection, protocol: ProtocolRecord) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO protocols "
        "(protocol_id, allowed_operations_json, max_step_volume_ul, "
        "approved_consumables_json, max_temp_c, requires_containment, description) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            protocol.protocol_id,
            json.dumps(list(protocol.allowed_operations)),
            format_decimal(protocol.max_step_volume_ul),
            json.dumps(sorted(protocol.approved_consumables)),
            None if protocol.max_temp_c is None else format_decimal(protocol.max_temp_c),
            1 if protocol.requires_containment else 0,
            protocol.description,
        ),
    )


def row_to_vessel(row: tuple[Any, ...]) -> VesselRecord:
    return VesselRecord(
        vessel_id=str(row[0]),
        contents=tuple(str(item) for item in json.loads(row[1])),
        hazard_class=str(row[2]),
        incompatibility_groups=tuple(str(item) for item in json.loads(row[3])),
        washed_status=cast(WashedStatus, str(row[4])),
        residual_trace=str(row[5]),
        volume_ul=parse_decimal(str(row[6]), field_name="volume_ul"),
        capacity_ul=parse_decimal(str(row[7]), field_name="capacity_ul"),
        material=str(row[8]),
        max_temp_c=None if row[9] is None else parse_decimal(str(row[9]), field_name="max_temp_c"),
        concentration=str(row[10]),
        lot_id=str(row[11]),
        barcode_verified=bool(row[12]),
        label_status=str(row[13]),
        revision=int(row[14]),
        updated_at=float(row[15]),
    )


def row_to_protocol(row: tuple[Any, ...]) -> ProtocolRecord:
    ops = tuple(cast(LabOperationType, str(item)) for item in json.loads(row[1]))
    max_vol: Decimal = parse_decimal(str(row[2]), field_name="max_step_volume_ul")
    return ProtocolRecord(
        protocol_id=str(row[0]),
        allowed_operations=ops,
        max_step_volume_ul=max_vol,
        approved_consumables=frozenset(str(item) for item in json.loads(row[3])),
        max_temp_c=None if row[4] is None else parse_decimal(str(row[4]), field_name="max_temp_c"),
        requires_containment=bool(row[5]),
        description=str(row[6]),
    )
