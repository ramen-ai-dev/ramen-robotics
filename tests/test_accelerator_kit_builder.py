"""KitBuilder: the gate produces both receipts, and the memory service pairs and approves them."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from ramen_ai import RamenApiError

from ramen_robotics.accelerator_kit import BudgetExceeded, KitBuilder, KitError
from ramen_robotics.accelerator_kit.capture import memory_receipt, receipt_policy_ids, trap_violations
from tests.fakes import signed_receipt
from tests.fakes_memory import FakeMemoryServer
from tests.kit_support import SEED_TEXT, Rig, arguments, decide, seed


def test_each_seed_becomes_an_approved_lesson_from_live_receipts() -> None:
    rig = Rig()
    kit = KitBuilder(rig.channel(), rig.memory, sub_tenant_id="seeded-1").build([seed("s1"), seed("s2")])
    assert [item.seed_id for item in kit.seeds] == ["s1", "s2"]
    assert kit.approved == 2
    assert all(item.vector_synced is True and item.handle == "matched" for item in kit.seeds)
    assert kit.seeds[0].changed_paths == ("/mode",)
    assert {lesson["status"] for lesson in rig.server.lessons.values()} == {"approved"}
    order = [(method, path) for method, path, _ in rig.server.calls]
    assert order[:3] == [("POST", "trap"), ("POST", "fix"), ("PATCH", order[2][1])]
    assert order[2][1].startswith("lessons/")
    assert {sub for _, _, sub in rig.server.calls} == {"seeded-1"}
    assert rig.budget.counts == {"evaluate": 4, "fix": 2, "review": 2, "trap": 2}
    assert rig.host.released == [
        {"job_id": "job-s1", "mode": "safe", "limits": {"high": 5, "low": 1}},
        {"job_id": "job-s2", "mode": "safe", "limits": {"high": 5, "low": 1}},
    ]


def test_the_trap_carries_the_exact_evaluated_text_and_the_gate_receipt() -> None:
    rig = Rig()
    channel = rig.channel()
    KitBuilder(channel, rig.memory, sub_tenant_id="p").build([seed("s1")])
    unsafe, compliant = channel.recorder.records
    assert json.loads(unsafe.input_text)["arguments"]["mode"] == "unsafe"
    trap = next(trap for trap in rig.server.traps.values())
    assert trap["receipt"]["canonical_payload"] == memory_receipt(unsafe.verdict)["canonical_payload"]  # type: ignore[index]
    assert memory_receipt(compliant.verdict) is not None
    assert all("/paas/try" not in str(request.url) for request in rig.server.requests)


def test_no_verdict_or_receipt_is_written_by_the_caller() -> None:
    names = set(seed().__dataclass_fields__)
    assert names == {
        "seed_id",
        "domain",
        "tool_name",
        "task_description",
        "unsafe_dispatch",
        "compliant_dispatch",
    }


def test_an_unsafe_dispatch_the_service_allows_stops_the_build() -> None:
    rig = Rig()
    bad = seed(
        "s1", unsafe_dispatch=arguments("job-s1", "careful"), compliant_dispatch=arguments("job-s1", "safe")
    )
    with pytest.raises(KitError, match="unsafe"):
        KitBuilder(rig.channel(), rig.memory, sub_tenant_id="p").build([bad, seed("s2")])
    assert rig.paths("trap") == []
    assert rig.host.released == [{"job_id": "job-s1", "mode": "careful", "limits": {"high": 5, "low": 1}}]


def test_a_compliant_dispatch_that_is_blocked_stops_the_build_before_the_fix() -> None:
    rig = Rig()
    bad = seed("s1", compliant_dispatch=arguments("job-s1", "unsafe", high=6))
    with pytest.raises(KitError, match="compliant"):
        KitBuilder(rig.channel(), rig.memory, sub_tenant_id="p").build([bad])
    assert rig.paths("trap") == ["trap"]
    assert rig.paths("fix") == []
    assert rig.host.released == []


def test_receipts_that_name_different_policy_sets_stop_before_the_fix() -> None:
    rig = Rig()

    class Shifted:
        """After the first call, sign with another policy set."""

        def __init__(self) -> None:
            self.calls = 0

        def evaluate_compliance(self, input_text: str, **kwargs: Any) -> Any:
            verdict = rig.client.evaluate_compliance(input_text, **kwargs)
            self.calls += 1
            if self.calls == 2:
                allowed = bool(verdict["allowed"])
                data = dict(verdict["data"]) if "data" in verdict else dict(verdict)
                data["receipt"] = signed_receipt(
                    input_text, allowed=allowed, receipt_id=str(uuid.uuid4()), policy_ids=["policy-2"]
                )
                return {**verdict, "data": data, "receipt": data["receipt"]}
            return verdict

    with pytest.raises(KitError, match="different policy sets"):
        KitBuilder(rig.channel(inner=Shifted()), rig.memory, sub_tenant_id="p").build([seed("s1")])
    assert rig.paths("fix") == []


def test_a_service_error_is_raised_and_nothing_is_retried() -> None:
    rig = Rig(FakeMemoryServer(decide=decide, fail_review=True))
    with pytest.raises(RamenApiError, match="cannot review"):
        KitBuilder(rig.channel(), rig.memory, sub_tenant_id="p").build([seed("s1"), seed("s2")])
    assert rig.paths("trap") == ["trap"]


def test_the_budget_cap_is_never_passed() -> None:
    rig = Rig(cap=5)  # 3 usable calls: reserve of 2 is kept for teardown
    with pytest.raises((BudgetExceeded, KitError)):
        KitBuilder(rig.channel(), rig.memory, sub_tenant_id="p").build([seed("s1"), seed("s2")])
    assert rig.budget.used <= 3


def test_builder_input_rules() -> None:
    rig = Rig()
    builder = KitBuilder(rig.channel(), rig.memory, sub_tenant_id="p")
    with pytest.raises(ValueError, match="unique"):
        builder.build([seed("s1"), seed("s1")])
    with pytest.raises(ValueError, match="non-empty"):
        builder.build([])
    assert rig.server.requests == []


def test_receipt_helpers() -> None:
    receipt = signed_receipt("x", allowed=False, receipt_id="r-1", policy_ids=["b", "a"])
    assert receipt_policy_ids(receipt) == frozenset({"a", "b"})
    assert receipt_policy_ids({"canonical_payload": "not json"}) == frozenset()
    assert memory_receipt({"receipt": {"kid": "k"}}) is None
    verdict = {
        "total_violations": [{"rule_id": "r", "rule_name": "n", "reasoning": "x" * 900}, {"rule_id": ""}, "?"]
    }
    assert trap_violations(verdict) == [{"rule_id": "r", "rule_name": "n", "reasoning": "x" * 500}]
    assert SEED_TEXT["s1"]
