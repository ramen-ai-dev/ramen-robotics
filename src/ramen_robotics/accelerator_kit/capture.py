"""Keep the evaluated text and signed receipt of each live evaluation.

``RoboticsGate`` verifies a receipt and then reports a decision. The memory service wants the
exact evaluated string and the receipt fields again, so the kit passes a :class:`RecordingClient`
as the gate's ``client``. The gate itself stays as it is.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ramen_foundry.core.receipts import extract_receipt

from .budget import LiveBudget
from .ports import GatePort

MAX_VIOLATIONS = 20


@dataclass(frozen=True)
class Evaluation:
    """One evaluated text with the verdict the service returned for it."""

    input_text: str
    verdict: Mapping[str, Any]


class RecordingClient:
    """Wrap an ``evaluate_compliance`` client and record every verdict it returns."""

    def __init__(self, inner: Any, budget: LiveBudget | None = None) -> None:
        self.inner = inner
        self.records: list[Evaluation] = []
        self._budget = budget

    def evaluate_compliance(self, input_text: str, **kwargs: Any) -> Any:
        if self._budget is not None:
            self._budget.spend("evaluate", pace=False)  # the gate paces its own evaluations
        verdict = self.inner.evaluate_compliance(input_text, **kwargs)
        if isinstance(verdict, Mapping):
            self.records.append(Evaluation(input_text, verdict))
        return verdict

    def mark(self) -> int:
        return len(self.records)

    def since(self, mark: int) -> list[Evaluation]:
        return self.records[mark:]

    def __getattr__(self, name: str) -> Any:
        if name in ("inner", "records", "_budget"):
            raise AttributeError(name)
        return getattr(self.inner, name)

    def close(self) -> None:
        closer = getattr(self.inner, "close", None)
        if callable(closer):
            closer()


@dataclass(frozen=True)
class Channel:
    """A gate together with the recorder it was built on."""

    gate: GatePort
    recorder: RecordingClient


def memory_receipt(verdict: Mapping[str, Any]) -> dict[str, str] | None:
    """The three receipt fields the memory service verifies, or ``None`` if one is missing."""
    receipt = extract_receipt(verdict)
    if receipt is None:
        return None
    fields = {name: receipt.get(name) for name in ("kid", "signature", "canonical_payload")}
    if not all(isinstance(value, str) and value for value in fields.values()):
        return None
    return {name: str(value) for name, value in fields.items()}


def receipt_policy_ids(receipt: Mapping[str, str]) -> frozenset[str]:
    """The policy ids bound into the signed payload of ``receipt``."""
    try:
        payload = json.loads(receipt["canonical_payload"])
    except (KeyError, ValueError):
        return frozenset()
    ids = payload.get("policy_ids") if isinstance(payload, dict) else None
    return frozenset(item for item in ids if isinstance(item, str)) if isinstance(ids, list) else frozenset()


def trap_violations(verdict: Mapping[str, Any]) -> list[dict[str, str]]:
    """Violation entries in the shape the memory service accepts. Malformed entries are dropped."""
    data = verdict.get("data")
    source: Mapping[str, Any] = data if isinstance(data, Mapping) else verdict
    raw = source.get("total_violations") or verdict.get("total_violations") or []
    entries: list[dict[str, str]] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, Mapping):
            continue
        rule_id, rule_name = item.get("rule_id"), item.get("rule_name")
        if not (isinstance(rule_id, str) and rule_id and isinstance(rule_name, str) and rule_name):
            continue
        entry = {"rule_id": rule_id[:128], "rule_name": rule_name[:256]}
        for key in ("reasoning", "recovery_instruction"):
            text = item.get(key)
            if isinstance(text, str) and text:
                entry[key] = text[:500]
        entries.append(entry)
    return entries[:MAX_VIOLATIONS]
