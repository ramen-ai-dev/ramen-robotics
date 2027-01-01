"""Append-only JSONL audit trail and offline re-verification.

Each dispatch is one JSON line. Lines with ``"evaluated": true`` carry the exact
evaluated text and the Schema V5 receipt, so :func:`verify_audit_file` can check
them again later with nothing but the pinned public keys.

Trial receipts (``trial_<uuid>``) verify cryptographically, but they come from the
shared public trial and are not persistent audit proof. :func:`verify_audit_file`
reports them as problems unless ``allow_trial=True``.
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .receipts import receipt_class, receipt_problem

AUDIT_SCHEMA = "ramen-robotics.audit/1"
_OPEN_FLAGS = (
    os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
)


class AuditTrail:
    """Append audit records to a JSONL file created with owner-only permissions."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def append(self, record: Mapping[str, Any]) -> None:
        line = json.dumps({"schema": AUDIT_SCHEMA, **record}, sort_keys=True, default=str) + "\n"
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._lock:
            descriptor = os.open(self.path, _OPEN_FLAGS, 0o600)
            fchmod = getattr(os, "fchmod", None)
            if callable(fchmod):
                with contextlib.suppress(OSError):
                    fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())


def _evaluated_tool_name(input_text: str) -> str | None:
    try:
        parsed = json.loads(input_text)
    except ValueError:
        return None
    tool = parsed.get("tool") if isinstance(parsed, dict) else None
    return tool if isinstance(tool, str) else None


def _parity_problems(
    number: int,
    entry: Mapping[str, Any],
    verdict: str,
    input_text: str,
    receipt: Mapping[str, Any] | None,
    derived_class: str | None,
) -> list[str]:
    problems: list[str] = []
    outcome = entry.get("outcome")
    executed = entry.get("executed")
    if verdict == "BLOCK" and (outcome == "RELEASED" or executed is True):
        problems.append(f"line {number}: BLOCK verdict cannot record RELEASED or executed")
    if outcome == "RELEASED" and executed is False:
        problems.append(f"line {number}: RELEASED outcome cannot record executed=false")
    if executed is True and outcome not in (None, "RELEASED"):
        problems.append(f"line {number}: executed=true disagrees with outcome {outcome!r}")
    rid = receipt.get("id") if receipt is not None else None
    kid = receipt.get("kid") if receipt is not None else None
    if "receipt_id" in entry and entry["receipt_id"] != rid:
        problems.append(f"line {number}: receipt_id does not match signed receipt id")
    if "kid" in entry and receipt is not None and entry["kid"] != kid:
        problems.append(f"line {number}: kid does not match signed receipt kid")
    if "receipt_class" in entry and entry["receipt_class"] != derived_class:
        problems.append(f"line {number}: receipt_class does not match signed receipt class")
    if "receipt_verified" in entry and entry["receipt_verified"] is not True:
        problems.append(f"line {number}: receipt_verified disagrees with verified receipt")
    if "tool_name" in entry:
        signed_tool = _evaluated_tool_name(input_text)
        if signed_tool is not None and entry["tool_name"] != signed_tool:
            problems.append(f"line {number}: tool_name does not match evaluated input_text")
    return problems


def verify_audit_file(
    path: str | os.PathLike[str],
    *,
    allow_trial: bool = False,
    public_keys: Mapping[str, str] | None = None,
) -> list[str]:
    """Re-verify every line. Returns problems; an empty list means every line verified.

    Trial receipts are reported as problems unless ``allow_trial`` is true. The receipt
    class is derived from the receipt id, never from the recorded field, and every
    evaluated receipt id must be unique across the file.
    """
    problems: list[str] = []
    seen_receipt_ids: set[str] = set()
    with open(path, encoding="utf-8") as handle:
        for number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                entry = json.loads(raw)
            except ValueError:
                problems.append(f"line {number}: not valid JSON")
                continue
            if not isinstance(entry, dict):
                problems.append(f"line {number}: not a JSON object")
                continue
            if entry.get("evaluated") is not True:
                if entry.get("outcome") == "RELEASED" or entry.get("executed") is True:
                    problems.append(f"line {number}: unevaluated entry cannot claim RELEASED or executed")
                continue
            verdict = entry.get("verdict")
            input_text = entry.get("input_text")
            receipt = entry.get("receipt")
            if verdict not in ("ALLOW", "BLOCK") or not isinstance(input_text, str):
                problems.append(f"line {number}: missing verdict or input_text")
                continue
            if receipt is not None and not isinstance(receipt, dict):
                problems.append(f"line {number}: receipt is not an object")
                continue
            problem = receipt_problem(
                receipt, input_text, allowed=verdict == "ALLOW", public_keys=public_keys
            )
            if problem is not None:
                problems.append(f"line {number}: {problem}")
                continue
            derived_class = receipt_class(receipt)
            if derived_class == "trial" and not allow_trial:
                problems.append(
                    f"line {number}: receipt {receipt.get('id') if receipt else None} is a trial receipt, "
                    "not persistent audit proof"
                )
                continue
            rid = receipt.get("id") if receipt is not None else None
            if isinstance(rid, str) and rid:
                if rid in seen_receipt_ids:
                    problems.append(f"line {number}: duplicate receipt id {rid}")
                else:
                    seen_receipt_ids.add(rid)
            problems.extend(_parity_problems(number, entry, verdict, input_text, receipt, derived_class))
    return problems
