"""Signed clearance between two processes, verified through ramen foundry's token verifier."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .evidence import verify_token


@dataclass(frozen=True)
class ClearanceRecord:
    """The claims a signed clearance must bind for one change from one process to the next.

    ``result`` is the outcome the issuer attests; the default is ``"PASS"``. A host plugin
    decides when a clearance is required and which issuer role signs it.
    """

    cell_id: str
    previous_process_id: str
    next_process_id: str
    result: str = "PASS"

    def expected_claims(self) -> dict[str, Any]:
        return {
            "cell_id": self.cell_id,
            "previous_process_id": self.previous_process_id,
            "next_process_id": self.next_process_id,
            "result": self.result,
        }

    def verify(
        self,
        token: str | None,
        issuers: Mapping[str, str],
        *,
        clock: Callable[[], float] = time.time,
    ) -> tuple[bool, str | None]:
        """Return ``(valid, reason)`` for ``token`` against the pinned ``issuers``."""
        return verify_token(token, issuers, self.expected_claims(), clock=clock)
