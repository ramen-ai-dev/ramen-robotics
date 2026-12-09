"""The two seams the kit depends on: the dispatch gate and the memory service client.

``RoboticsGate`` and ramen-ai-core's ``MemoryMeshApi`` satisfy these structurally, and tests
can pass a double that does not touch the network.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal, Protocol

from ramen_robotics.gate import GateDecision

ReviewDecision = Literal["approve", "reject", "quarantine"]


class GatePort(Protocol):
    """One governed dispatch: the host tool runs only on a verified ALLOW."""

    def dispatch(
        self, tool_name: str, payload: Mapping[str, Any], *, tool_call_id: str | None = None
    ) -> GateDecision: ...


class MemoryPort(Protocol):
    """The memory service calls the kit makes. Every call names its sub-tenant partition."""

    def trap(self, request: Mapping[str, Any], *, sub_tenant_id: str) -> Mapping[str, Any]: ...

    def fix(self, request: Mapping[str, Any], *, sub_tenant_id: str) -> Mapping[str, Any]: ...

    def recall(self, request: Mapping[str, Any], *, sub_tenant_id: str) -> Mapping[str, Any]: ...

    def review_lesson(
        self,
        lesson_id: str,
        decision: ReviewDecision,
        *,
        sub_tenant_id: str,
        reason: str | None = None,
    ) -> Mapping[str, Any]: ...

    def ingest_block_batches(
        self, batches: Iterable[Mapping[str, Any]], *, sub_tenant_id: str
    ) -> Mapping[str, Any]: ...

    def erase_sub_tenant(self, sub_tenant_id: str) -> Mapping[str, Any]: ...
