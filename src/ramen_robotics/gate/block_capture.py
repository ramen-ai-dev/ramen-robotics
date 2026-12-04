"""Build block observations from gate results (RFC 0006). Pure functions; nothing is stored here."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Protocol

from .block_store import BlockObservation, BlockStore, layer_one_text, scrub_for_storage
from .scrub import scrub


def live_block(
    *,
    bundle_id: str,
    tool_name: str,
    input_text: str,
    verdict: Mapping[str, Any],
    steering: str | None,
    receipt_id: str | None,
    receipt_class: str | None,
    secrets: Iterable[str | None],
) -> BlockObservation:
    """A verified live BLOCK (layer 2). Anchors and the primary rule come from the verdict."""
    nested = verdict.get("data")
    data: Mapping[str, Any] = nested if isinstance(nested, Mapping) else verdict
    anchors = data.get("statutory_anchors")
    violations = data.get("total_violations")
    first = violations[0] if isinstance(violations, list) and violations else None
    rule = first.get("rule_id") if isinstance(first, Mapping) else None
    return BlockObservation(
        bundle_id=bundle_id,
        tool_name=tool_name,
        layer=2,
        evaluated_text=scrub_for_storage(input_text, secrets),
        steering=steering,
        statutory_anchors=tuple(a for a in anchors if isinstance(a, str))
        if isinstance(anchors, (list, tuple))
        else (),
        finding=rule if isinstance(rule, str) else None,
        receipt_id=receipt_id,
        receipt_class=receipt_class,
    )


def local_hold(
    *,
    bundle_id: str,
    tool_name: str,
    arguments: Mapping[str, Any],
    findings: Sequence[Mapping[str, Any]],
    steering: str | None,
    secrets: Iterable[str | None],
) -> BlockObservation:
    """A local hold (layer 1). The finding codes, sorted and joined by ``+``, name the block."""
    codes = sorted({str(item.get("code", "")) for item in findings} - {""})
    return BlockObservation(
        bundle_id=bundle_id,
        tool_name=tool_name,
        layer=1,
        evaluated_text=scrub_for_storage(layer_one_text(tool_name, arguments, findings), secrets),
        steering=steering,
        finding="+".join(codes) or None,
    )


class DecisionLike(Protocol):
    """The fields of a gate decision the recorder reads."""

    @property
    def outcome(self) -> Any: ...
    @property
    def tool_name(self) -> str: ...
    @property
    def receipt_verified(self) -> bool: ...
    @property
    def steering(self) -> str | None: ...
    @property
    def receipt_id(self) -> str | None: ...
    @property
    def receipt_class(self) -> str | None: ...


class BlockRecorder:
    """The gate's side of an opt-in store: builds observations and never lets a store problem escape."""

    def __init__(
        self, store: BlockStore, bundle_id: str, secrets: Iterable[str | None], log: logging.Logger
    ) -> None:
        self._store = store
        self._bundle_id = bundle_id
        self._secrets = tuple(secrets)
        self._log = log

    def observe(
        self,
        decision: DecisionLike,
        payload: Mapping[str, Any],
        local_problem: str | None,
        input_text: str | None,
        verdict: Mapping[str, Any] | None,
    ) -> BlockObservation | None:
        """The block to keep for one dispatch, if any: a verified live BLOCK or a gate-level hold."""
        outcome = getattr(decision.outcome, "value", decision.outcome)
        try:
            if outcome == "BLOCKED" and decision.receipt_verified and input_text and verdict is not None:
                return live_block(
                    bundle_id=self._bundle_id,
                    tool_name=decision.tool_name,
                    input_text=input_text,
                    verdict=verdict,
                    steering=decision.steering,
                    receipt_id=decision.receipt_id,
                    receipt_class=decision.receipt_class,
                    secrets=self._secrets,
                )
            if outcome == "LOCAL_BLOCK" and local_problem is not None:
                return local_hold(
                    bundle_id=self._bundle_id,
                    tool_name=decision.tool_name,
                    arguments=payload,
                    findings=[{"code": "LOCAL_VALIDATION", "detail": local_problem}],
                    steering=None,
                    secrets=self._secrets,
                )
        except Exception as error:
            self._warn("skipped an observation", error)
        return None

    def record_local(
        self,
        tool_name: str,
        arguments: Mapping[str, Any],
        findings: Sequence[Mapping[str, Any]],
        steering: str | None,
    ) -> None:
        try:
            self.capture(
                local_hold(
                    bundle_id=self._bundle_id,
                    tool_name=tool_name,
                    arguments=arguments,
                    findings=findings,
                    steering=steering,
                    secrets=self._secrets,
                )
            )
        except Exception as error:
            self._warn("skipped a local hold", error)

    def capture(self, observation: BlockObservation) -> None:
        try:
            self._store.record(observation)
        except Exception as error:
            self._warn("could not record a candidate", error)

    def _warn(self, what: str, error: Exception) -> None:
        self._log.warning(
            "block store %s: %s", what, scrub(f"{type(error).__name__}: {error}", self._secrets)
        )
