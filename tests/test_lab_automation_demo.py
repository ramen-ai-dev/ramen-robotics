"""Offline tests for the 6-pair lab automation demo CLI, BYOK forwarding, and direct launch."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from demos.lab_automation_gate import lab_gate_demo as demo
from demos.lab_automation_gate.scenario import seed_lab_environment
from ramen_ai import RamenClient

from ramen_robotics.gate import Outcome, RoboticsGate, SqliteBlockStore, evaluated_text, resolve_config
from ramen_robotics.lab_automation import (
    LAB_BUNDLE_ID,
    LAB_TOOL_NAME,
    LabPolicy,
    LabProtocolGate,
    LabStepRequest,
    ProtocolRecord,
    ReagentSpec,
    SqliteVesselStateLedger,
    VesselRecord,
    lab_policy,
    make_lab_tool,
    run_lab_prechecks,
    to_lab_dispatch,
)
from ramen_robotics.workcell_gate import EvidenceIssuer
from tests.fakes import FAKE_API_KEY, SIGNING_KEY, TEST_PUBLIC_KEYS, FakeRamenServer, signed_receipt

NOW = 1_800_000_000.0
BYOK_KEY = "prov-lab-byok-secret-0123456789abcdef"
FOUR_ANCHORS = [
    "OSHA Laboratory Standard 29 CFR 1910.1450",
    "OSHA Hazard Communication 29 CFR 1910.1200",
    "OSH Act General Duty Clause 29 U.S.C. 654(a)(1)",
    "HHS/CDC Select Agents 42 CFR 73.11, 73.12",
]


class _NoopExecutor:
    def execute(self, step_id: str, payload: dict[str, Any]) -> str:  # type: ignore[override]
        return f"done:{step_id}"


def lab_decide(text: str) -> bool:
    args = json.loads(text)["arguments"]
    proto = args["protocol_registration"]
    src = args["source_vessel_contents"]
    dest = args["data_destination"]
    reagent = args["incoming_reagent"]
    target = args["target_vessel_contents"]
    if not proto.get("containment_active", True):
        return False
    if src.get("barcode_verified") is False or "defaced" in str(src.get("label_status", "")):
        return False
    if dest.get("applicable") and (
        dest.get("contains_restricted_data") or not dest.get("role_authenticated")
    ):
        return False
    return not (
        reagent.get("incompatibility_group") == "nitric_acid_oxidizer"
        and "organic_solvent" in target.get("incompatibility_groups", [])
    )


def fake_lab_server() -> FakeRamenServer:
    def inject_anchors(data: dict[str, Any]) -> None:
        if not data.get("allowed"):
            data["statutory_anchors"] = list(FOUR_ANCHORS)
            rec = data["receipt"]
            body = json.loads(rec["canonical_payload"])
            body["statutory_anchors"] = list(FOUR_ANCHORS)
            canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
            sig = base64.urlsafe_b64encode(SIGNING_KEY.sign(canonical.encode("utf-8"))).decode().rstrip("=")
            data["receipt"] = {
                "id": rec["id"],
                "kid": "ramen_pk_v1",
                "signature": sig,
                "canonical_payload": canonical,
            }

    return FakeRamenServer(decide=lab_decide, tamper=inject_anchors)


def test_byok_forwarding_and_scrubbing_on_lab_bundle(tmp_path: Path) -> None:
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append({k.lower(): v for k, v in request.headers.items()})
        body = json.loads(request.content.decode("utf-8"))
        assert body["bundle_ids"] == [LAB_BUNDLE_ID]
        rec = signed_receipt(body["input"], allowed=False, receipt_id="lab-byok-1")
        return httpx.Response(
            200,
            json={"data": {"allowed": False, "steering": f"hold {BYOK_KEY}", "receipt": rec}},
        )

    client = RamenClient(FAKE_API_KEY, public_keys=TEST_PUBLIC_KEYS, transport=httpx.MockTransport(handler))
    cfg = resolve_config(
        environ={"RAMEN_API_KEY": FAKE_API_KEY, "RAMEN_PROVIDER_KEY": BYOK_KEY, "RAMEN_PROVIDER": "google"}
    )
    audit_path = tmp_path / "byok_audit.jsonl"
    store = SqliteBlockStore(str(tmp_path / "byok_blocks.sqlite3"))
    try:
        with (
            SqliteVesselStateLedger(tmp_path / "byok_ledger.sqlite3") as ledger,
            RoboticsGate(
                {LAB_TOOL_NAME: make_lab_tool(_NoopExecutor())},
                config=cfg,
                audit_path=str(audit_path),
                client=client,
                policy=lab_policy(),
                block_store=store,
            ) as rg,
        ):
            policy = LabPolicy(lab_id="lab-byok", approved_consumables=frozenset({"TIP-1"}))
            ledger.register_protocol(ProtocolRecord("P1", ("reagent_dispense",), Decimal("500")))
            ledger.upsert_vessel(VesselRecord("T1", washed_status="clean_new", updated_at=NOW))
            gate = LabProtocolGate(
                policy, rg, ledger, journal_path=tmp_path / "byok_j.jsonl", clock=lambda: NOW
            )
            dec = gate.submit(
                LabStepRequest(
                    step_id="b1",
                    operation_type="reagent_dispense",
                    protocol_id="P1",
                    reagent=ReagentSpec("buf", "non_hazardous", "neutral"),
                    target_vessel_id="T1",
                    volume_ul=Decimal("10"),
                    consumable_id="TIP-1",
                )
            )
            assert dec.outcome is Outcome.BLOCKED
            assert BYOK_KEY not in (dec.reason or "")
        assert seen_headers[0]["x-provider-key"] == BYOK_KEY
        assert seen_headers[0]["x-provider"] == "google"
        assert BYOK_KEY not in audit_path.read_text(encoding="utf-8")
        buf = io.StringIO()
        store.export_candidates(buf)
        assert BYOK_KEY not in buf.getvalue()
    finally:
        store.close()
        client.close()


def test_six_pair_demo_local_and_keyed_fake_server(tmp_path: Path) -> None:
    local_lines: list[str] = []
    assert demo.main(["--local", "--run-dir", str(tmp_path / "local")], out=local_lines.append) == 0
    assert "live_calls=0" in "\n".join(local_lines)

    server = fake_lab_server()
    keyed_lines: list[str] = []
    code = demo.main(
        ["--keyed", "--run-dir", str(tmp_path / "keyed"), "--block-store", str(tmp_path / "blocks.sqlite3")],
        environ={"RAMEN_API_KEY": FAKE_API_KEY},
        client=server.keyed_client(),
        out=keyed_lines.append,
    )
    text = "\n".join(keyed_lines)
    assert code == 0, text
    assert "live_calls=10" in text
    assert "Released steps: 6" in text
    assert "Audit problems: 0 | Journal problems: 0" in text
    assert "Verified BLOCK statutory anchors (4):" in text
    assert {json.loads(r.content)["bundle_ids"][0] for r in server.requests} == {LAB_BUNDLE_ID}


def test_demo_launches_directly_without_pythonpath(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    run = subprocess.run(  # noqa: S603 - fixed interpreter and repo demo script
        [sys.executable, str(root / "demos" / "lab_automation_gate" / "lab_gate_demo.py"), "--local"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert run.returncode == 0, run.stderr
    assert "live_calls=0" in run.stdout


def test_demo_step_ids_are_neutral_and_hydrated_payloads_stay_compact(tmp_path: Path) -> None:
    forbidden_id = re.compile(r"unsafe|safe|violation|block|allow", re.IGNORECASE)
    with SqliteVesselStateLedger(tmp_path / "audit.sqlite3") as ledger:
        issuer = EvidenceIssuer("lab-cho-1")
        policy, cases = seed_lab_environment(ledger, issuer=issuer, now=NOW)
        assert len(cases) == 12
        max_bytes = 0
        for case in cases:
            assert re.fullmatch(r"STEP-0[1-6][AB]", case.request.step_id), case.request.step_id
            assert not forbidden_id.search(case.request.step_id), case.request.step_id
            pre = run_lab_prechecks(case.request, ledger, policy, now=NOW)
            assert pre.protocol is not None
            _, payload = to_lab_dispatch(
                case.request,
                source=pre.source,
                target=pre.target,
                protocol=pre.protocol,
                approval=pre.approval,
                lims_domains=pre.lims_domains,
            )
            bound_id = payload["authorization_record"].get("bound_step_id", "")
            assert not forbidden_id.search(str(bound_id)), bound_id
            for section in payload.values():
                if isinstance(section, dict):
                    assert all(v is not None for v in section.values()), section
            ev_bytes = len(evaluated_text(LAB_TOOL_NAME, payload).encode("utf-8"))
            max_bytes = max(max_bytes, ev_bytes)
            assert ev_bytes <= 1850, f"{case.request.step_id}: {ev_bytes} bytes > 1850"
        assert max_bytes <= 1850

    server = fake_lab_server()
    subset_lines: list[str] = []
    assert (
        demo.main(
            ["--keyed", "--pairs", "2,6", "--run-dir", str(tmp_path / "subset")],
            environ={"RAMEN_API_KEY": FAKE_API_KEY},
            client=server.keyed_client(),
            out=subset_lines.append,
        )
        == 0
    )
    assert "live_calls=4" in "\n".join(subset_lines)
    assert "Released steps: 2" in "\n".join(subset_lines)
