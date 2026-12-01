"""Real ramen ai calls for the showreel.

Each chapter has one governed tool call in ``payloads.json``. ``Evaluator.evaluate(id)``
sends it exactly as ramen foundry's ``RamenToolNode`` does (sorted, compact JSON of
``{"tool", "arguments"}``, evaluated against the chapter's foundry bundle) and returns a
small, display-ready result: verdict, the policies evaluated with the standards each one
cites, the violations, the steering instructions, and the signed receipt's id.

The API key stays in this process; the browser only ever sees the result. Needs the
repository environment (``ramen_ai``, ``ramen_foundry``, ``ramen_robotics``).
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ramen_ai import RamenClient
from ramen_foundry import TrialComplianceClient, manipulation_payload_problem

from ramen_robotics.gate.config import resolve_config
from ramen_robotics.gate.scrub import scrub

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
PAYLOADS = json.loads((ROOT / "payloads.json").read_text(encoding="utf-8"))


def input_text(call: Mapping[str, Any]) -> str:
    """The exact string ramen foundry evaluates for a tool call (and the receipt hash-binds)."""
    return json.dumps(
        {"tool": call["tool"], "arguments": call["arguments"]},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def check_payloads() -> None:
    """Fail fast if a manipulation payload breaks the foundry's ManipulationDispatchPayload contract."""
    for name, call in PAYLOADS["calls"].items():
        if call["tool"] == "dispatch_manipulation":
            problem = manipulation_payload_problem(call["arguments"])
            if problem:
                raise SystemExit(f"payloads.json {name}: {problem}")


def short_anchor(text: str) -> str | None:
    """'ISO/TS 15066:2016 — collaborative ...' -> 'ISO/TS 15066:2016'. Drops ramen's own control ids."""
    text = text.strip()
    if re.search(r"Control v\d", text):
        return None  # ramen's own control family; the policy name already says it
    if text.startswith("OWASP Top 10") and " — " in text:
        return "OWASP " + text.split(" — ", 1)[1].split(":", 1)[0].strip()
    if "NIST AI 100-1" in text:
        return "NIST AI RMF 1.0"
    head = text.split(" — ", 1)[0]
    head = re.split(r",\s+(?!\d+ U\.S\.C|\d+ C\.F\.R)", head, maxsplit=1)[0]
    head = re.sub(r"\s+plus its applicable amendment$", "", head)
    return head.strip() or None


def _unique(items: list[str]) -> list[str]:
    seen: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.append(item)
    return seen


def normalize(name: str, verdict: Mapping[str, Any], latency_ms: float, source: str) -> dict[str, Any]:
    data = verdict.get("data") if isinstance(verdict.get("data"), Mapping) else {}
    policies = []
    for result in data.get("results") or []:
        anchors = [short_anchor(a) for a in result.get("statutory_anchors") or [] if isinstance(a, str)]
        policies.append(
            {
                "name": result.get("policy_name") or result.get("policy_id"),
                "allowed": result.get("allowed") is True,
                "anchors": _unique([a for a in anchors if a])[:4],
                "violations": [
                    {"reason": v.get("reasoning"), "fix": v.get("recovery_instruction")}
                    for v in result.get("violations") or []
                ],
            }
        )
    steering = verdict.get("steering") or ""
    receipt = data.get("receipt") if isinstance(data.get("receipt"), Mapping) else {}
    return {
        "id": name,
        "source": source,
        "allowed": verdict.get("allowed") is True,
        "receipt_verified": verdict.get("receipt_verified") is True,
        "receipt_id": receipt.get("id"),
        "kid": receipt.get("kid"),
        "executed_at": data.get("executed_at"),
        "latency_ms": round(latency_ms),
        "policies": policies,
        "steering": _unique([s.strip() for s in steering.split("|")]),
    }


class Evaluator:
    """Owns one ramen ai client. Mode comes from RAMEN_API_KEY (shell or repo .env) or --trial."""

    def __init__(self, *, trial: bool = False, timeout_s: float = 20.0) -> None:
        env_file = REPO / ".env"
        self.config = resolve_config(
            trial=trial, env_file=env_file if env_file.exists() else None, timeout_s=timeout_s
        )
        self.mode = self.config.mode
        self._secrets = (self.config.api_key,) if self.config.api_key else ()
        self._lock = threading.Lock()
        if self.mode == "keyed":
            self._client: Any = RamenClient(
                self.config.api_key, base_url=self.config.base_url, timeout=timeout_s
            )
        elif self.mode == "trial":
            self._client = TrialComplianceClient(base_url=self.config.base_url, timeout=timeout_s)
        else:
            self._client = None

    @property
    def live(self) -> bool:
        return self._client is not None

    def evaluate(self, name: str) -> dict[str, Any]:
        call = PAYLOADS["calls"].get(name)
        if call is None:
            raise KeyError(name)
        if not self.live:
            raise RuntimeError("no RAMEN_API_KEY and no --trial: live calls are off")
        bundle = PAYLOADS["bundles"][call["bundle"]]["id"]
        started = time.monotonic()
        try:
            with self._lock:
                verdict = self._client.evaluate_compliance(
                    input_text(call), bundle_ids=[bundle], context={"tool_name": call["tool"]}
                )
        except Exception as error:  # reported to the page, scrubbed of the key
            raise RuntimeError(scrub(f"{type(error).__name__}: {error}", self._secrets)) from None
        return normalize(name, verdict, (time.monotonic() - started) * 1000.0, "live")

    def record(self, path: Path, names: list[str] | None = None) -> None:
        """Call each chapter (all, or only ``names``) once and save the results as the offline
        fallback. Other chapters keep their saved result; chapters no longer in payloads.json
        are dropped."""
        calls = PAYLOADS["calls"]
        unknown = sorted(set(names or ()) - set(calls))
        if unknown:
            raise SystemExit(f"unknown chapter(s): {', '.join(unknown)}")
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        out: dict[str, Any] = {}
        for name, call in calls.items():
            if names and name not in names:
                if name in saved:
                    out[name] = saved[name]
                continue
            result = self.evaluate(name)
            result["source"] = "recorded"
            expected = call["expect"] == "allow"
            mark = "ok" if result["allowed"] == expected else "MISMATCH"
            print(
                f"{name:9s} {'ALLOW' if result['allowed'] else 'BLOCK'} {result['latency_ms']:5d} ms  {mark}"
            )
            out[name] = result
        path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {path}")
