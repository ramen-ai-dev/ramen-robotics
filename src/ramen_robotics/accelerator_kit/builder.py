"""KitBuilder: turn clean seed scenarios into approved lessons, using the live firewall's receipts.

For each seed the unsafe dispatch runs through the gate, so the service itself signs the BLOCK
receipt. That receipt opens a trap. The compliant dispatch then runs through the gate, so the
service signs the ALLOW receipt, which pairs with the trap into a lesson. The lesson is approved,
which also syncs its vector. The caller writes no verdict and no receipt.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ramen_robotics.gate import GateDecision, Outcome

from .capture import Channel, Evaluation, memory_receipt, receipt_policy_ids, trap_violations
from .model import KitError, KitReceipt, SeedOutcome, SeedPair
from .paths import compute_delta
from .ports import MemoryPort

__all__ = ["KitBuilder"]


class KitBuilder:
    """Build one partition of verified lessons from seeds. Stops at the first seed that fails."""

    def __init__(self, channel: Channel, memory: MemoryPort, *, sub_tenant_id: str) -> None:
        self._channel = channel
        self._memory = memory
        self.sub_tenant_id = sub_tenant_id

    def build(self, seeds: Sequence[SeedPair]) -> KitReceipt:
        ids = [seed.seed_id for seed in seeds]
        if not seeds or len(set(ids)) != len(ids):
            raise ValueError("seeds must be a non-empty sequence with unique seed ids")
        return KitReceipt(self.sub_tenant_id, tuple(self._build_one(seed) for seed in seeds))

    def _evaluate(
        self, seed: SeedPair, arguments: Mapping[str, Any], label: str, outcome: Outcome
    ) -> tuple[GateDecision, Evaluation, dict[str, str]]:
        mark = self._channel.recorder.mark()
        decision = self._channel.gate.dispatch(
            seed.tool_name, arguments, tool_call_id=f"kit:{seed.seed_id}:{label}"
        )
        if decision.outcome is not outcome or not decision.receipt_verified:
            reason = f"{decision.outcome.value}, receipt verified: {decision.receipt_verified}"
            raise KitError(
                seed.seed_id, label, f"expected {outcome.value} with a verified receipt, got {reason}"
            )
        evaluations = self._channel.recorder.since(mark)
        if len(evaluations) != 1:
            raise KitError(seed.seed_id, label, f"expected one evaluation, recorded {len(evaluations)}")
        receipt = memory_receipt(evaluations[0].verdict)
        if receipt is None:
            raise KitError(seed.seed_id, label, "the verdict carries no complete receipt")
        return decision, evaluations[0], receipt

    def _build_one(self, seed: SeedPair) -> SeedOutcome:
        block, block_eval, block_receipt = self._evaluate(
            seed, seed.unsafe_dispatch, "unsafe", Outcome.BLOCKED
        )
        request: dict[str, Any] = {
            "domain": seed.domain,
            "tool": seed.tool_name,
            "task_description": seed.task_description,
            "arguments": dict(seed.unsafe_dispatch),
            "evaluated_input": block_eval.input_text,
            "receipt": block_receipt,
        }
        violations = trap_violations(block_eval.verdict)
        if violations:
            request["violations"] = violations
        trap = self._memory.trap(request, sub_tenant_id=self.sub_tenant_id)
        trap_id = str(trap["trap"]["trap_id"])
        allow, allow_eval, allow_receipt = self._evaluate(
            seed, seed.compliant_dispatch, "compliant", Outcome.RELEASED
        )
        if receipt_policy_ids(block_receipt) != receipt_policy_ids(allow_receipt):
            raise KitError(seed.seed_id, "pairing", "the BLOCK and ALLOW receipts name different policy sets")
        fix = self._memory.fix(
            {
                "trap_id": trap_id,
                "arguments": dict(seed.compliant_dispatch),
                "evaluated_input": allow_eval.input_text,
                "receipt": allow_receipt,
            },
            sub_tenant_id=self.sub_tenant_id,
        )
        pairing = fix["pairing"]
        status, vector_synced = str(pairing["review_status"]), None
        if status != "approved":
            review = self._memory.review_lesson(
                str(pairing["lesson_id"]), "approve", sub_tenant_id=self.sub_tenant_id
            )
            status, vector_synced = str(review["review_status"]), bool(review["vector_synced"])
        if status != "approved" or vector_synced is False:
            raise KitError(seed.seed_id, "review", f"lesson is {status}, vector synced: {vector_synced}")
        return SeedOutcome(
            seed_id=seed.seed_id,
            trap_id=trap_id,
            lesson_id=str(pairing["lesson_id"]),
            handle=str(pairing["handle"]),
            review_status=status,
            vector_synced=vector_synced,
            block_receipt_id=str(block.receipt_id),
            allow_receipt_id=str(allow.receipt_id),
            changed_paths=tuple(
                entry.path for entry in compute_delta(seed.unsafe_dispatch, seed.compliant_dispatch)
            ),
        )
