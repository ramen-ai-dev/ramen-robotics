"""Shared types, receipt re-verification and hash-chained journal helpers for simulator scenarios."""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Protocol

from ramen_robotics.gate import receipt_class, receipt_problem
from ramen_robotics.workcell_gate import read_entries, verify_chain
from ramen_robotics.workcell_gate.journal import GENESIS

Mode = Literal["local", "trial", "keyed"]
MODES: tuple[Mode, ...] = ("local", "trial", "keyed")
DEFAULT_BUNDLE_ID = "ramen__amr_navigation_invariance"


class SessionError(RuntimeError):
    """A request the simulator refuses. ``code`` is stable; ``status`` is the HTTP status."""

    def __init__(
        self,
        code: str,
        detail: str,
        *,
        status: int = 409,
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status = status
        self.extra = dict(extra or {})


class ScenarioRunner(Protocol):
    """Uniform interface implemented by each simulator scenario module."""

    scenario_id: str
    title: str
    subtitle: str
    module_name: str

    def summary_view(self) -> dict[str, Any]: ...
    def case_view(self, case_id: str) -> dict[str, Any]: ...
    def run_case(self, case_id: str) -> dict[str, Any]: ...
    def run_custom(self, payload: Mapping[str, Any]) -> dict[str, Any]: ...
    def audit_view(self) -> dict[str, Any]: ...
    def receipts_view(self) -> dict[str, Any]: ...
    def export_dossier(self) -> dict[str, Any]: ...
    def reset(self) -> dict[str, Any]: ...
    def trial_quota(self) -> dict[str, Any]: ...
    def close(self) -> None: ...


def make_run_dir(root: Path, prefix: str) -> Path:
    """Create a fresh timestamped run directory with restricted permissions."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    for suffix in range(100):
        name = f"{prefix}-{stamp}" if suffix == 0 else f"{prefix}-{stamp}-{suffix}"
        candidate = root / name
        try:
            candidate.mkdir(parents=True, exist_ok=False, mode=0o700)
        except FileExistsError:
            continue
        return candidate
    raise RuntimeError("could not create a new simulator run directory")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            if not raw.strip():
                continue
            try:
                item = json.loads(raw)
            except ValueError:
                continue
            if isinstance(item, dict):
                rows.append(item)
    return rows


def token_claims_for_display(token: str | None) -> dict[str, Any]:
    """Decode claims from a signed evidence token for display only; never used for decisions."""
    if not token:
        return {}
    parts = token.split(".")
    if len(parts) != 4:
        return {}
    body = parts[2]
    try:
        decoded = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _canonical_fields(receipt: Mapping[str, Any] | None) -> dict[str, Any]:
    if receipt is None:
        return {}
    try:
        payload = json.loads(str(receipt.get("canonical_payload")))
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def verify_receipts_file(path: Path) -> dict[str, Any]:
    """Re-verify every evaluated Schema V5 receipt on disk against pinned ramen ai public keys."""
    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for line in read_jsonl(path):
        if line.get("evaluated") is not True:
            if line.get("outcome") == "RELEASED" or line.get("executed") is True:
                items.append(
                    {
                        "tool_call_id": line.get("tool_call_id"),
                        "receipt_id": None,
                        "kid": None,
                        "schema_version": None,
                        "payload_hash": None,
                        "timestamp": None,
                        "receipt_class": None,
                        "verdict": line.get("verdict"),
                        "outcome": line.get("outcome"),
                        "verified": False,
                        "problem": "unevaluated entry cannot claim RELEASED or executed",
                        "steering": line.get("steering"),
                        "latency_ms": line.get("latency_ms"),
                        "input_text": None,
                    }
                )
            continue
        raw = line.get("receipt")
        receipt = raw if isinstance(raw, dict) else None
        verdict = line.get("verdict")
        text = line.get("input_text")
        if verdict in ("ALLOW", "BLOCK") and isinstance(text, str):
            problem = receipt_problem(receipt, text, allowed=verdict == "ALLOW")
        else:
            problem = "missing verdict or input_text"
        rid = receipt.get("id") if receipt else None
        if problem is None and isinstance(rid, str) and rid:
            if rid in seen_ids:
                problem = f"duplicate receipt id {rid}"
            else:
                seen_ids.add(rid)
        if (
            problem is None
            and verdict == "BLOCK"
            and (line.get("outcome") == "RELEASED" or line.get("executed") is True)
        ):
            problem = "BLOCK verdict cannot record RELEASED or executed"
        derived_cls = receipt_class(receipt)
        if problem is None and "receipt_class" in line and line["receipt_class"] != derived_cls:
            problem = "receipt_class does not match signed receipt class"
        signed = _canonical_fields(receipt)
        items.append(
            {
                "tool_call_id": line.get("tool_call_id"),
                "receipt_id": rid,
                "kid": receipt.get("kid") if receipt else None,
                "schema_version": str(signed.get("schema_version"))
                if signed.get("schema_version") is not None
                else None,
                "payload_hash": signed.get("payload_hash"),
                "timestamp": signed.get("timestamp"),
                "receipt_class": derived_cls,
                "verdict": verdict,
                "outcome": line.get("outcome"),
                "verified": problem is None,
                "problem": problem,
                "steering": line.get("steering"),
                "latency_ms": line.get("latency_ms"),
                "input_text": text,
            }
        )
    production = sum(1 for item in items if item["receipt_class"] == "production")
    trial = sum(1 for item in items if item["receipt_class"] == "trial")
    return {
        "path": str(path),
        "receipts": items,
        "production": production,
        "trial": trial,
        "all_verified": all(item["verified"] for item in items),
    }


def verify_journal_file(path: Path, *, schema: str) -> dict[str, Any]:
    """Read and verify a hash-chained journal JSONL file."""
    entries = read_entries(path) if path.is_file() else []
    problems = verify_chain(entries, schema=schema)
    items: list[dict[str, Any]] = []
    previous = GENESIS
    for entry in entries:
        gate = entry.get("gate") or {}
        items.append(
            {
                "seq": entry.get("seq"),
                "timestamp": entry.get("timestamp"),
                "request_kind": entry.get("request_kind"),
                "stage": entry.get("stage"),
                "outcome": entry.get("outcome"),
                "executed": bool(entry.get("executed", False)),
                "codes": [finding.get("code") for finding in entry.get("findings") or []],
                "receipt_id": gate.get("receipt_id"),
                "receipt_class": gate.get("receipt_class"),
                "tool_call_id": entry.get("tool_call_id"),
                "prev_sha256": entry.get("prev_sha256"),
                "entry_sha256": entry.get("entry_sha256"),
                "linked": entry.get("prev_sha256") == previous,
            }
        )
        previous = str(entry.get("entry_sha256"))
    return {
        "path": str(path),
        "entries": items,
        "chain_ok": not problems,
        "problems": problems,
        "anchor": GENESIS,
        "head": entries[-1].get("entry_sha256") if entries else GENESIS,
    }
