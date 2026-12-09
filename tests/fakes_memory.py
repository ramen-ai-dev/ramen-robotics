"""In-process stand-in for the memory routes (``/api/v1/memory/*``) next to the evaluate route.

The real ``RamenClient`` and its ``MemoryMeshApi`` talk to :class:`FakeMemoryServer` through
``httpx.MockTransport``, so no socket is opened. The fake keeps one partition per sub-tenant header
and models the pairing rules (open trap, receipt checks, same policy set, a real change), approved-only
recall with a word-overlap score in place of the vector score, and per-partition erasure.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
from ramen_foundry.core.receipts import VERDICT_ALLOW, VERDICT_BLOCK, signed_verdict_problem

from ramen_robotics.accelerator_kit import compute_delta
from tests.fakes import TEST_PUBLIC_KEYS, FakeRamenServer

MEMORY = "/api/v1/memory/"
_WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> frozenset[str]:
    return frozenset(_WORD.findall(text.lower()))


def overlap(a: str, b: str) -> float:
    left, right = words(a), words(b)
    return len(left & right) / len(left | right) if left | right else 0.0


@dataclass
class FakeMemoryServer(FakeRamenServer):
    semantic_min: float = 0.75
    traps: dict[str, dict[str, Any]] = field(default_factory=dict)
    lessons: dict[str, dict[str, Any]] = field(default_factory=dict)
    candidates: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    calls: list[tuple[str, str, str | None]] = field(default_factory=list)
    erased: list[str] = field(default_factory=list)
    fail_review: bool = False
    semantic_blind: int = 0  # semantic recalls that miss while the vector index catches up
    known: set[str] = field(default_factory=set)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if not path.startswith(MEMORY):
            return super()._handle(request)
        self.requests.append(request)
        sub = request.headers.get("X-Sub-Tenant-ID")
        route = path[len(MEMORY) :]
        self.calls.append((request.method, route, sub))
        body: Mapping[str, Any] = json.loads(request.content) if request.content else {}
        if route.startswith("sub-tenants/") and request.method == "DELETE":
            return self._erase(route.split("/", 1)[1])
        if sub is None:
            return self._error(400, "SUB_TENANT_REQUIRED", "X-Sub-Tenant-ID is required")
        if route == "trap":
            return self._trap(sub, body)
        if route == "fix":
            return self._fix(sub, body)
        if route == "recall":
            return self._recall(sub, body)
        if route == "block-candidates":
            return self._ingest(sub, body)
        if route.startswith("lessons/") and request.method == "PATCH":
            return self._review(sub, route.split("/", 1)[1], body)
        return self._error(404, "NOT_FOUND", route)

    @staticmethod
    def _error(status: int, code: str, message: str) -> httpx.Response:
        return httpx.Response(status, json={"success": False, "error": {"code": code, "message": message}})

    @staticmethod
    def _ok(data: Mapping[str, Any], status: int = 200) -> httpx.Response:
        return httpx.Response(status, json={"success": True, "data": dict(data)})

    @staticmethod
    def _checked(body: Mapping[str, Any], verdict: int) -> tuple[Mapping[str, Any], str | None]:
        receipt = dict(body.get("receipt") or {})
        try:
            receipt["id"] = json.loads(receipt.get("canonical_payload", ""))["id"]
        except (ValueError, KeyError, TypeError):
            return receipt, "unreadable receipt"
        problem = signed_verdict_problem(
            {"receipt": receipt}, str(body.get("evaluated_input", "")), verdict, TEST_PUBLIC_KEYS
        )
        return receipt, problem

    def _trap(self, sub: str, body: Mapping[str, Any]) -> httpx.Response:
        receipt, problem = self._checked(body, VERDICT_BLOCK)
        if problem is not None:
            return self._error(422, "RECEIPT_INVALID", problem)
        trap_id = str(uuid.uuid4())
        self.known.add(sub)
        self.traps[trap_id] = {
            "sub": sub,
            "domain": body["domain"],
            "tool": body["tool"],
            "task": body["task_description"],
            "arguments": body["arguments"],
            "receipt": receipt,
            "policies": set(json.loads(receipt["canonical_payload"])["policy_ids"]),
            "paired": False,
        }
        trap = {"recorded": True, "trap_id": trap_id, "opened_at": "x", "expires_at": "y", "joined": False}
        return self._ok({"trap": trap, "steering_directive": "Get the zone released first."}, 201)

    def _fix(self, sub: str, body: Mapping[str, Any]) -> httpx.Response:
        trap = self.traps.get(str(body.get("trap_id")))
        if trap is None or trap["sub"] != sub:
            return self._error(404, "TRAP_NOT_FOUND", "No such trap in this sub-tenant")
        if trap["paired"]:
            return self._error(409, "TRAP_ALREADY_PAIRED", "This trap already has a fix")
        receipt, problem = self._checked(body, VERDICT_ALLOW)
        if problem is not None:
            return self._error(422, "RECEIPT_INVALID", problem)
        if set(json.loads(receipt["canonical_payload"])["policy_ids"]) != trap["policies"]:
            return self._error(422, "POLICY_SET_MISMATCH", "different policy sets")
        delta = compute_delta(trap["arguments"], body["arguments"])
        if not delta:
            return self._error(422, "DEGENERATE_DELTA", "not different from the blocked arguments")
        trap["paired"] = True
        lesson_id = str(uuid.uuid4())
        self.lessons[lesson_id] = {
            "sub": sub,
            "domain": trap["domain"],
            "tool": trap["tool"],
            "task": trap["task"],
            "status": "pending_review",
            "compliant_arguments": body["arguments"],
            "changed_paths": [entry.path for entry in delta],
            "block_receipt": {"id": trap["receipt"]["id"], "signature": trap["receipt"]["signature"]},
            "allow_receipt": {"id": receipt["id"], "signature": receipt["signature"]},
        }
        pairing = {
            "paired": True,
            "handle": "matched",
            "trap_id": body["trap_id"],
            "lesson_id": lesson_id,
            "review_status": "pending_review",
        }
        return self._ok({"pairing": pairing, "receipt_verified": True}, 201)

    def _review(self, sub: str, lesson_id: str, body: Mapping[str, Any]) -> httpx.Response:
        lesson = self.lessons.get(lesson_id)
        if lesson is None or lesson["sub"] != sub:
            return self._error(404, "LESSON_NOT_FOUND", "No such lesson")
        if self.fail_review:
            return self._error(409, "INVALID_TRANSITION", "cannot review")
        lesson["status"] = "approved" if body.get("decision") == "approve" else "rejected"
        return self._ok({"lesson_id": lesson_id, "review_status": lesson["status"], "vector_synced": True})

    def _recall(self, sub: str, body: Mapping[str, Any]) -> httpx.Response:
        wanted = ("approved", "pending_review") if body.get("include_pending") else ("approved",)
        best: tuple[float, str] | None = None
        for lesson_id, lesson in self.lessons.items():
            if (lesson["sub"], lesson["domain"], lesson["tool"]) != (sub, body["domain"], body["tool"]):
                continue
            if lesson["status"] not in wanted:
                continue
            score = overlap(lesson["task"], str(body["task_description"]))
            if best is None or score > best[0]:
                best = (score, lesson_id)
        if best is None or best[0] < self.semantic_min:
            return self._ok({"match": False})
        lesson = self.lessons[best[1]]
        wire = {
            "lesson_id": best[1],
            "review_status": lesson["status"],
            "domain": lesson["domain"],
            "tool": lesson["tool"],
            "steering_directive": "Get the zone released first.",
            "compliant_arguments": lesson["compliant_arguments"],
            "changed_paths": lesson["changed_paths"],
            "block_receipt": lesson["block_receipt"],
            "allow_receipt": lesson["allow_receipt"],
        }
        exact = words(lesson["task"]) == words(str(body["task_description"]))
        if not exact and self.semantic_blind > 0:
            self.semantic_blind -= 1
            return self._ok({"match": False})
        tier = "exact" if exact else "semantic"
        return self._ok({"match": True, "tier": tier, "score": 1.0 if exact else best[0], "lesson": wire})

    def _ingest(self, sub: str, body: Mapping[str, Any]) -> httpx.Response:
        self.known.add(sub)
        store = self.candidates.setdefault(sub, {})
        results: list[dict[str, Any]] = []
        for line in body["candidates"]:
            status = "merged" if line["candidate_id"] in store else "created"
            store.setdefault(line["candidate_id"], line)
            results.append({"candidate_id": line["candidate_id"], "status": status})
        summary = {
            name: sum(1 for item in results if item["status"] == name) for name in ("created", "merged")
        }
        return self._ok({"results": results, "summary": {**summary, "rejected": 0}}, 201)

    def _erase(self, sub: str) -> httpx.Response:
        if sub not in self.known:
            return self._error(404, "SUB_TENANT_NOT_FOUND", "No such sub-tenant")
        self.known.discard(sub)
        removed = [key for key, lesson in self.lessons.items() if lesson["sub"] == sub]
        for key in removed:
            del self.lessons[key]
        self.traps = {key: trap for key, trap in self.traps.items() if trap["sub"] != sub}
        self.candidates.pop(sub, None)
        self.erased.append(sub)
        return self._ok({"erased": True, "lessons_removed": len(removed)})
