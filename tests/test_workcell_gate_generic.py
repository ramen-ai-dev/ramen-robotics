"""workcell_gate names no single industry, and a non-food cell runs end to end without a plugin."""

from __future__ import annotations

import dataclasses
import itertools
import json
import re
import time
from collections.abc import Iterator
from enum import Enum
from pathlib import Path
from typing import Any

import pytest

import ramen_robotics.workcell_gate as workcell_gate
from ramen_robotics.gate import GateConfig, Outcome, RoboticsGate
from ramen_robotics.workcell_gate import (
    ROLE_KEY_EVIDENCE,
    ROLE_WORK_ORDER,
    BatchStart,
    CellProfile,
    CellSnapshot,
    ClearanceRecord,
    DataEgressRequest,
    EgressPolicy,
    EvidenceIssuer,
    Finding,
    FindingCode,
    PlcEnvelope,
    SetpointChange,
    SpeedEnvelope,
    StaticStateProvider,
    ToolingSpec,
    WorkcellGate,
    export_dossier,
    read_entries,
    verify_dossier,
)
from tests.fakes import FAKE_API_KEY, FakeRamenServer

LIBRARY = Path(__file__).resolve().parents[1] / "src" / "ramen_robotics" / "workcell_gate"

FORBIDDEN_WORDS = frozenset(
    {
        "allergen",
        "allergens",
        "sanitation",
        "sanitary",
        "swab",
        "swabs",
        "recipe",
        "recipes",
        "food",
        "foods",
        "meal",
        "meals",
        "freezer",
        "freezers",
        "gripper",
        "grippers",
        "packaging",
        "packing",
        "tray",
        "trays",
        "peanut",
        "peanuts",
        "wheat",
        "hygiene",
        "haccp",
    }
)
FORBIDDEN_PAIRS = frozenset({("cold", "chain")})
WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")


def forbidden_in(text: str) -> list[str]:
    """Single-industry words in ``text``, splitting snake_case, camelCase and punctuation."""
    words = [word.lower() for word in WORD.findall(text)]
    found = [word for word in words if word in FORBIDDEN_WORDS]
    found += [" ".join(pair) for pair in itertools.pairwise(words) if pair in FORBIDDEN_PAIRS]
    return found


def test_scanner_catches_planted_terms() -> None:
    assert forbidden_in("class RecipeExport: allergen_matrix = 1  # Cold-Chain") == [
        "recipe",
        "allergen",
        "cold chain",
    ]
    assert forbidden_in("mountedGripperId, HACCP plan, peanut-free tray") == [
        "gripper",
        "haccp",
        "peanut",
        "tray",
    ]
    assert forbidden_in("frozen=True; frozenset(); work order, tooling, process") == []


def test_library_source_names_no_single_industry() -> None:
    files = sorted(LIBRARY.rglob("*.py"))
    assert len(files) >= 17
    for path in files:
        found = forbidden_in(path.read_text())  # code, comments and docstrings alike
        assert not found, f"{path.relative_to(LIBRARY)} mentions {sorted(set(found))}"


def _public_dataclasses() -> Iterator[type]:
    for name in workcell_gate.__all__:
        item = getattr(workcell_gate, name)
        if isinstance(item, type) and dataclasses.is_dataclass(item):
            yield item


def test_public_fields_and_enum_values_name_no_single_industry() -> None:
    names: list[str] = []
    for cls in _public_dataclasses():
        names += [cls.__name__, *(field.name for field in dataclasses.fields(cls))]
    names += [member.value for member in FindingCode]
    names += [name for name in workcell_gate.__all__ if isinstance(getattr(workcell_gate, name), type)]
    assert len(names) > 60
    assert [name for name in names if forbidden_in(name)] == []


# -- a non-food cell: machine tending, no plugin, no extensions ----------------------------

CELL = "CELL-MT-01"
ROBOT = "ARM-MT-01"
SPINDLE = ("PLC-MT-01", "COOLANT_SP")
PROCESS = "P-BRACKET-A"
TOOL = "TOOL-JAW-2"


def machine_profile(mes: EvidenceIssuer) -> CellProfile:
    return CellProfile(
        cell_id=CELL,
        application="machine tending, collaborative application (power and force limiting)",
        robot_ids=(ROBOT,),
        safeguards=("area_scanner_mt_01",),
        speed_envelopes=(SpeedEnvelope("automatic", max_tcp_speed_mps=1.0, min_separation_m=0.3),),
        plc_envelopes=(
            PlcEnvelope(
                node_id=SPINDLE[0],
                tag=SPINDLE[1],
                engineering_units="CELSIUS",
                operating_envelope_id="ENV-MT-COOLANT",
                min_val=10.0,
                max_val=40.0,
                max_slew_per_s=0.5,
            ),
        ),
        tooling=ToolingSpec({PROCESS: frozenset({TOOL})}),
        egress=EgressPolicy(
            allowed_destinations=frozenset({"mes://plant-01/programs"}),
            declared_subjects=frozenset({PROCESS}),
        ),
        issuers={ROLE_WORK_ORDER: mes.pin()},
    )


def machine_snapshot(**changes: Any) -> CellSnapshot:
    base = CellSnapshot(
        taken_at=time.time(),
        mode="automatic",
        active_process_id=PROCESS,
        mounted_tool_id=TOOL,
        safeguards_ok={"area_scanner_mt_01": True},
        nearest_human_m=2.0,
        plc_values={SPINDLE: 25.0},
    )
    return dataclasses.replace(base, **changes)


def order(mes: EvidenceIssuer, process: str = PROCESS) -> BatchStart:
    claims = {
        "cell_id": CELL,
        "work_order_id": "WO-1",
        "process_id": process,
        "lot_id": "LOT-1",
        "quantity": 50,
        "exp": time.time() + 600,
    }
    return BatchStart(
        work_order_token=mes.issue(claims),
        work_order_id="WO-1",
        process_id=process,
        lot_id="LOT-1",
        quantity=50,
        robot_id=ROBOT,
        target_object="machined bracket blank",
        destination_target="fixture A",
        commanded_velocity_mps=0.5,
        commanded_force_nm=10.0,
    )


@dataclasses.dataclass
class Cell:
    workcell: WorkcellGate
    provider: StaticStateProvider
    server: FakeRamenServer
    mes: EvidenceIssuer
    profile: CellProfile
    tmp: Path
    reached: list[str]

    def submit(self, request: Any, snapshot: CellSnapshot | None = None) -> Any:
        self.provider.set(snapshot or machine_snapshot())
        return self.workcell.submit(request)


def make_cell(tmp_path: Path, **gate_options: Any) -> Cell:
    from demos.industrial_packaging.packaging_cell_demo import make_host_tools

    mes = EvidenceIssuer("mes-1")
    profile = machine_profile(mes)
    server = FakeRamenServer(decide=lambda text: "OPERATOR_IN_COLLABORATIVE_ZONE" not in text)
    reached: list[str] = []
    gate = RoboticsGate(
        make_host_tools(reached),
        config=GateConfig(mode="keyed", api_key=FAKE_API_KEY),
        client=server.keyed_client(),
        audit_path=str(tmp_path / "receipts.jsonl"),
    )
    provider = StaticStateProvider(machine_snapshot())
    workcell = WorkcellGate(
        profile,
        gate,
        provider,
        journal_path=tmp_path / "workcell.jsonl",
        receipts_path=tmp_path / "receipts.jsonl",
        **gate_options,
    )
    return Cell(workcell, provider, server, mes, profile, tmp_path, reached)


def codes(decision: Any) -> set[str]:
    return set(decision.codes)


def test_machine_tending_cell_runs_without_a_plugin(tmp_path: Path) -> None:
    cell = make_cell(tmp_path)
    released = cell.submit(order(cell.mes))
    assert released.outcome is Outcome.RELEASED and len(cell.reached) == 1

    undeclared = cell.submit(order(cell.mes, "P-OTHER"))
    assert undeclared.outcome is Outcome.LOCAL_BLOCK
    assert {"PROCESS_UNDECLARED", "TOOLING_MISMATCH", "PROCESS_MISMATCH"} <= codes(undeclared)

    wrong_tool = cell.submit(order(cell.mes), machine_snapshot(mounted_tool_id="TOOL-OTHER"))
    assert codes(wrong_tool) == {"TOOLING_MISMATCH"}

    wrong_process = cell.submit(order(cell.mes), machine_snapshot(active_process_id="P-OTHER"))
    assert codes(wrong_process) == {"PROCESS_MISMATCH"}

    too_warm = cell.submit(SetpointChange(*SPINDLE, target_val=45.0, ramp_rate_sec=60.0))
    assert codes(too_warm) == {"PLC_OUT_OF_ENVELOPE"}

    near = cell.submit(order(cell.mes), machine_snapshot(nearest_human_m=0.1))
    assert FindingCode.SEPARATION_BELOW_ENVELOPE in codes(near)

    sent = cell.submit(DataEgressRequest(PROCESS, "MES://plant-01/programs/", ("program",)))
    assert sent.stage == "local_only" and sent.outcome is Outcome.HOLD_UNAVAILABLE
    outside = cell.submit(DataEgressRequest(PROCESS, "https://example.net/upload", ("program",)))
    assert codes(outside) == {"EGRESS_DENIED"}
    unknown = cell.submit(DataEgressRequest("P-OTHER", "mes://plant-01/programs", ("program",)))
    assert codes(unknown) == {"EGRESS_DENIED"}
    assert len(cell.server.requests) == 1  # only the compliant batch start was evaluated
    assert len(cell.reached) == 1


def test_machine_tending_records_and_dossier_name_no_single_industry(tmp_path: Path) -> None:
    cell = make_cell(tmp_path)
    cell.submit(order(cell.mes))
    cell.submit(order(cell.mes, "P-OTHER"))
    cell.submit(DataEgressRequest(PROCESS, "https://example.net/upload", ("program",)))
    journal = (tmp_path / "workcell.jsonl").read_text()
    out = tmp_path / "dossier"
    manifest = export_dossier(
        tmp_path / "workcell.jsonl", tmp_path / "receipts.jsonl", out, profile=cell.profile
    )
    assert manifest.decisions == 3 and verify_dossier(out) == []
    texts = [journal, json.dumps(cell.profile.to_dict())] + [
        path.read_text() for path in sorted(out.iterdir()) if path.suffix in {".md", ".json", ".jsonl"}
    ]
    for text in texts:
        assert forbidden_in(text) == []


# -- plugin hook, open finding codes, profile data ---------------------------------------


class ExtraCode(str, Enum):
    CUSTOM_RULE = "CUSTOM_RULE"


class HoldAlways:
    name = "plugin_rule"

    def applies_to(self, request: Any) -> bool:
        return isinstance(request, BatchStart)

    def check(self, request: Any, snapshot: Any, profile: Any) -> tuple[Finding, ...]:
        return (Finding(ExtraCode.CUSTOM_RULE, self.name, "plugin hold"),)


class Exploding(HoldAlways):
    name = "exploding"

    def check(self, request: Any, snapshot: Any, profile: Any) -> tuple[Finding, ...]:
        raise RuntimeError("plugin failure")


def test_extra_prechecks_run_after_the_defaults_and_hold(tmp_path: Path) -> None:
    cell = make_cell(tmp_path, extra_prechecks=(HoldAlways(),))
    decision = cell.submit(order(cell.mes))
    assert decision.outcome is Outcome.LOCAL_BLOCK and decision.codes == ("CUSTOM_RULE",)
    assert cell.server.requests == [] and cell.reached == []
    entry = read_entries(tmp_path / "workcell.jsonl")[-1]
    assert entry["findings"] == [{"code": "CUSTOM_RULE", "check": "plugin_rule", "detail": "plugin hold"}]
    assert "CUSTOM_RULE" in decision.reason


def test_failing_plugin_is_a_hold(tmp_path: Path) -> None:
    cell = make_cell(tmp_path, extra_prechecks=(Exploding(),))
    decision = cell.submit(order(cell.mes))
    assert decision.outcome is Outcome.LOCAL_BLOCK
    assert decision.codes == ("PRECHECK_ERROR",)


def test_plugin_checks_do_not_replace_the_defaults(tmp_path: Path) -> None:
    cell = make_cell(tmp_path, extra_prechecks=(HoldAlways(),))
    decision = cell.submit(order(cell.mes), machine_snapshot(mounted_tool_id="TOOL-OTHER"))
    assert set(decision.codes) == {"TOOLING_MISMATCH", "CUSTOM_RULE"}


def test_profile_extensions_and_roles_round_trip_and_change_the_hash() -> None:
    mes = EvidenceIssuer("mes-1")
    base = machine_profile(mes)
    extended = dataclasses.replace(base, extensions={"site": {"line": ["a", "b"], "limit": 3}})
    assert extended.config_hash() != base.config_hash()
    again = CellProfile.from_dict(json.loads(json.dumps(extended.to_dict())))
    assert again.config_hash() == extended.config_hash()
    assert again.extensions == {"site": {"line": ["a", "b"], "limit": 3}}
    assert again.issuer_keys(ROLE_WORK_ORDER) == mes.pin()
    assert again.issuer_keys(ROLE_KEY_EVIDENCE) == {}
    assert again.egress.declared_subjects == frozenset({PROCESS})
    open_subjects = dataclasses.replace(base, egress=EgressPolicy(allowed_destinations=frozenset({"x"})))
    assert CellProfile.from_dict(open_subjects.to_dict()).egress.declared_subjects is None


def test_snapshot_digest_records_evidence_only_as_digests() -> None:
    snapshot = machine_snapshot(evidence={"clearance": "v1.secret.token.value"}, context={"shift": 2})
    text = json.dumps(snapshot.to_dict())
    assert "v1.secret.token.value" not in text and "evidence_sha256" in text
    assert "v1.secret.token.value" not in repr(snapshot)
    assert snapshot.digest() != machine_snapshot().digest()


def test_clearance_record_binds_its_claims() -> None:
    issuer = EvidenceIssuer("clearance-1")
    record = ClearanceRecord(CELL, "P-A", "P-B")
    claims = {**record.expected_claims(), "exp": time.time() + 60}
    assert record.verify(issuer.issue(claims), issuer.pin())[0] is True
    assert record.verify(issuer.issue({**claims, "result": "FAIL"}), issuer.pin())[0] is False
    assert record.verify(issuer.issue({**claims, "next_process_id": "P-C"}), issuer.pin())[0] is False
    assert record.verify(None, issuer.pin())[0] is False
    assert record.verify(issuer.issue(claims), {})[0] is False


@pytest.mark.parametrize("subjects", [frozenset(), frozenset({"P-X"})])
def test_declared_subjects_gate_data_egress(tmp_path: Path, subjects: frozenset[str]) -> None:
    cell = make_cell(tmp_path)
    profile = dataclasses.replace(
        cell.profile,
        egress=EgressPolicy(
            allowed_destinations=frozenset({"mes://plant-01/programs"}), declared_subjects=subjects
        ),
    )
    cell.workcell.profile = profile
    decision = cell.submit(DataEgressRequest(PROCESS, "mes://plant-01/programs", ("program",)))
    assert codes(decision) == {"EGRESS_DENIED"}
