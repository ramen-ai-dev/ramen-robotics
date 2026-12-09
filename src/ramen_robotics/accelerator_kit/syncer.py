"""FieldSyncer: send a local block store's deduplicated candidates to a partition, and tear it down.

The store already merged repeated blocks, so each distinct block is uploaded once with its
occurrence count. Uploading the same batches again is safe. Trial lines and lines the service
cannot accept never leave the store (see ``SqliteBlockStore.export_batches``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ramen_robotics.gate import SqliteBlockStore

from .ports import MemoryPort

__all__ = ["EraseOutcome", "FieldSyncer", "SyncResult"]

ABSENT_CODE = "SUB_TENANT_NOT_FOUND"


@dataclass(frozen=True)
class SyncResult:
    """What one upload sent and what the service did with it."""

    local_candidates: int
    local_occurrences: int
    batches: int
    created: int
    merged: int
    rejected: int
    rejected_codes: tuple[str, ...] = ()

    @property
    def accepted(self) -> int:
        return self.created + self.merged


@dataclass(frozen=True)
class EraseOutcome:
    sub_tenant_id: str
    erased: bool
    lessons_removed: int = 0
    error: str | None = None
    already_absent: bool = False


class FieldSyncer:
    """Upload ``store`` to a partition with ``MemoryMeshApi.ingest_block_batches``."""

    def __init__(self, store: SqliteBlockStore, memory: MemoryPort) -> None:
        self._store = store
        self._memory = memory

    def sync(self, sub_tenant_id: str, *, min_occurrences: int = 1) -> SyncResult:
        batches = list(self._store.export_batches(min_occurrences=min_occurrences))
        lines = [line for batch in batches for line in batch["candidates"]]
        occurrences = sum(int(line.get("occurrence_count", 1)) for line in lines)
        total: dict[str, Any] = {"batches": 0, "created": 0, "merged": 0, "rejected": 0, "rejected_lines": []}
        if batches:
            total = dict(self._memory.ingest_block_batches(batches, sub_tenant_id=sub_tenant_id))
        codes = tuple(sorted({str(line.get("code")) for line in total["rejected_lines"]}))
        return SyncResult(
            local_candidates=len(lines),
            local_occurrences=occurrences,
            batches=int(total["batches"]),
            created=int(total["created"]),
            merged=int(total["merged"]),
            rejected=int(total["rejected"]),
            rejected_codes=codes,
        )

    def erase(self, sub_tenant_ids: Sequence[str]) -> tuple[EraseOutcome, ...]:
        """Erase each partition, in order. One failure does not stop the others.

        A partition that was never written to does not exist. The service answers
        ``SUB_TENANT_NOT_FOUND``, which counts as erased with nothing removed.
        """
        outcomes: list[EraseOutcome] = []
        for sub_tenant_id in sub_tenant_ids:
            try:
                result = self._memory.erase_sub_tenant(sub_tenant_id)
                outcomes.append(EraseOutcome(sub_tenant_id, True, int(result.get("lessons_removed", 0))))
            except Exception as error:  # report it and keep erasing the rest
                if getattr(error, "code", None) == ABSENT_CODE:  # never written to, so nothing to erase
                    outcomes.append(EraseOutcome(sub_tenant_id, True, already_absent=True))
                else:
                    outcomes.append(EraseOutcome(sub_tenant_id, False, error=type(error).__name__))
        return tuple(outcomes)
