"""The gate's side of an opt-in block store: which dispatch outcome becomes which store write.

The store, the observation builders and the recorder are ramen foundry's
(:mod:`ramen_foundry.core`). This module only maps a gate decision onto them, so the gate can
write after it has released its lock, and it never lets a store problem change a verdict.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Protocol

from ramen_foundry.core.block_capture import BlockRecorder, local_hold
from ramen_foundry.core.scrub import scrub

from .receipts import extract_receipt

if TYPE_CHECKING:
    from .gate import GateDecision

LOCAL_VALIDATION_CODE = "LOCAL_VALIDATION"


class CapturedEvaluation(Protocol):
    """The evaluated text and verdict the gate kept for one live call."""

    @property
    def input_text(self) -> str: ...
    @property
    def verdict(self) -> Mapping[str, Any] | None: ...


__all__ = ["LOCAL_VALIDATION_CODE", "pending_block", "record_local_findings"]


def pending_block(
    blocks: BlockRecorder | None,
    decision: GateDecision,
    payload: Mapping[str, Any],
    local_problem: str | None,
    capture: CapturedEvaluation | None,
) -> Callable[[], None] | None:
    """The store write for one dispatch, if any: a verified live BLOCK or a gate-level hold.

    The caller runs the returned callable once the gate lock is released.
    """
    if blocks is None:
        return None
    outcome = decision.outcome.value
    if outcome == "BLOCKED" and decision.receipt_verified and capture is not None and capture.input_text:
        verdict = capture.verdict
        if verdict is None:
            return None
        text, receipt = capture.input_text, extract_receipt(verdict)
        return lambda: blocks.record_live(
            tool_name=decision.tool_name,
            input_text=text,
            verdict=verdict,
            steering=decision.steering,
            receipt=receipt,
        )
    if outcome == "LOCAL_BLOCK" and local_problem is not None:
        return lambda: blocks.record_local(
            tool_name=decision.tool_name,
            arguments=payload,
            code=LOCAL_VALIDATION_CODE,
            detail=local_problem,
        )
    return None


def record_local_findings(
    blocks: BlockRecorder,
    bundle_id: str,
    tool_name: str,
    arguments: Mapping[str, Any],
    findings: Sequence[Mapping[str, Any]],
    steering: str | None,
    secrets: Sequence[str],
    log: logging.Logger,
) -> None:
    """Keep one layer 1 candidate for several findings. Never raises."""
    try:
        blocks.store.record(
            local_hold(
                bundle_id=bundle_id,
                tool_name=tool_name,
                arguments=arguments,
                findings=findings,
                steering=steering,
                secrets=secrets,
            )
        )
    except Exception as error:  # a store problem never changes a verdict
        log.warning(
            "block store could not record a local hold: %s",
            scrub(f"{type(error).__name__}: {error}", secrets),
        )
