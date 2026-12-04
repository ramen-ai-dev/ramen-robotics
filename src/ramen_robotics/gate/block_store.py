"""Opt-in block candidate store: the protocol, the observation types and the pure helpers.

A block candidate is one verified BLOCK verdict (layer 2) or one local hold (layer 1), kept
once with an occurrence count and exported as JSONL for offline review. RFC 0006 describes the
design. This module imports only the standard library and :mod:`.scrub`, and the scrubber is
injectable, so the protocol and the helpers can move upstream unchanged.

Scrubbed argument values are stored verbatim. A store and its exports hold operational data;
keep them on storage with matching access controls.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import struct
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol, TextIO

from .scrub import REDACTED, scrub

SCHEMA = "ramen-robotics.block-candidates/1"
NORMALIZER_VERSION = 1
DEFAULT_SIMILARITY_THRESHOLD = 0.80
DEFAULT_SHINGLE_SIZE = 3
DEFAULT_MAX_TEXT_BYTES = 16 * 1024
MAX_SHINGLE_TOKENS = 2048
STEM_WORDS = 12
TRUNCATED_MARKER = " [truncated]"

Scrubber = Callable[[object, Iterable[str | None]], str]


class BlockStoreError(RuntimeError):
    """The store could not be opened or used. Raised at construction for an unusable path."""


@dataclass(frozen=True)
class BlockObservation:
    """One block as the gate saw it. ``evaluated_text`` is treated as untrusted and scrubbed.

    ``layer`` is 2 for a verified live BLOCK and 1 for a local hold. ``finding`` is the primary
    rule id (layer 2) or the sorted finding codes joined by ``+`` (layer 1). Only
    ``verdict == "BLOCK"`` is ever stored.
    """

    bundle_id: str
    tool_name: str
    layer: int
    evaluated_text: str
    verdict: str = "BLOCK"
    steering: str | None = None
    statutory_anchors: tuple[str, ...] = ()
    finding: str | None = None
    receipt_id: str | None = None
    receipt_class: str | None = None
    observed_at: str | None = None


@dataclass(frozen=True)
class RecordResult:
    """What :meth:`BlockStore.record` did with one observation."""

    candidate_id: str
    occurrence_count: int
    created: bool
    similarity: float | None = None


class BlockStore(Protocol):
    """Where block candidates are kept. Implementations must never raise for an ALLOW observation."""

    def record(self, observation: BlockObservation) -> RecordResult | None:
        """Keep one block. Returns ``None`` when the observation is not stored (not a BLOCK)."""
        ...

    def export_candidates(
        self,
        destination: str | os.PathLike[str] | TextIO,
        *,
        min_occurrences: int = 1,
        layer: int | None = None,
        since: datetime | None = None,
    ) -> int:
        """Write candidates as JSONL and return how many lines were written."""
        ...

    def close(self) -> None: ...


# -- scrubbing ---------------------------------------------------------------------------------

_SECRET_KEY = re.compile(
    r"(?i)(token|secret|passw(?:or)?d|api[_-]?key|authorization|credential|signature|private[_-]?key|cookie)"
)
_EXTRA_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bv1\.[A-Za-z0-9_-]{1,64}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), REDACTED),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"), REDACTED),
    (re.compile(r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}"), REDACTED),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), REDACTED),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), REDACTED),
    (re.compile(r"\bpypi-[A-Za-z0-9_-]{40,}"), REDACTED),
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"),
        REDACTED,
    ),
    (
        re.compile(r"(?<![A-Za-z0-9_-])(?=[0-9A-Fa-f]*[G-Zg-z_-])[A-Za-z0-9_-]{64,}(?![A-Za-z0-9_-])"),
        REDACTED,
    ),
)


def _redact_structure(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            key: REDACTED if _SECRET_KEY.search(str(key)) else _redact_structure(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact_structure(item) for item in value]
    return value


def scrub_for_storage(text: object, secrets: Iterable[str | None] = (), *, scrubber: Scrubber = scrub) -> str:
    """Return ``text`` with credentials redacted, ready to be written to a store.

    Values under credential-like key names are replaced when the text is JSON; then the
    scrubber and the extra patterns (evidence tokens, JWTs, provider and repository tokens,
    PEM blocks, long token-like runs) run over the result. Running it twice changes nothing.
    """
    result = str(text)
    try:
        parsed = json.loads(result)
    except ValueError:
        parsed = None
    if isinstance(parsed, (dict, list)):
        result = json.dumps(_redact_structure(parsed), sort_keys=True, separators=(",", ":"), default=str)
    result = scrubber(result, tuple(secrets))
    for pattern, replacement in _EXTRA_RULES:
        result = pattern.sub(replacement, result)
    return result


# -- normalization, fingerprint, similarity ----------------------------------------------------

_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
_TIMESTAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:z|[+-]\d{2}:?\d{2})?")
_LONG_HEX = re.compile(r"\b[0-9a-f]{12,}\b")
_LONG_DIGITS = re.compile(r"\d{6,}")
_IDENTIFIER = re.compile(r"[a-z0-9]+(?:[-_/:][a-z0-9]+)+")
_TOKEN = re.compile(r"[a-z0-9_.<>]+")


def _mask_identifier(match: re.Match[str]) -> str:
    token = match.group(0)
    if any(char.isdigit() for char in token) and any(char.isalpha() for char in token):
        return "<id>"
    return token


def normalize(text: str) -> str:
    """Lowercase ``text`` and mask UUIDs, timestamps, long hex, 6+ digit runs and identifiers.

    Short physical numbers (``0.6``, ``1.2``) stay, so a payload that differs in its
    measurements is not folded into another one by masking alone.
    """
    result = text.lower()
    result = _UUID.sub("<uuid>", result)
    result = _TIMESTAMP.sub("<ts>", result)
    result = _LONG_HEX.sub("<hex>", result)
    result = _LONG_DIGITS.sub("<num>", result)
    return _IDENTIFIER.sub(_mask_identifier, result)


def shingle_hashes(normalized: str, size: int = DEFAULT_SHINGLE_SIZE) -> frozenset[int]:
    """64-bit hashes of the word shingles of ``normalized`` (stable across processes)."""
    tokens = _TOKEN.findall(normalized)[:MAX_SHINGLE_TOKENS]
    if not tokens:
        return frozenset()
    count = max(1, len(tokens) - size + 1)
    return frozenset(
        int.from_bytes(
            hashlib.blake2b(" ".join(tokens[i : i + size]).encode("utf-8"), digest_size=8).digest(), "big"
        )
        for i in range(count)
    )


def pack_shingles(hashes: Iterable[int]) -> bytes:
    ordered = sorted(hashes)
    return struct.pack(f"<{len(ordered)}Q", *ordered)


def unpack_shingles(blob: bytes) -> frozenset[int]:
    return frozenset(struct.unpack(f"<{len(blob) // 8}Q", blob))


def jaccard(left: frozenset[int], right: frozenset[int]) -> float:
    """Jaccard similarity of two shingle sets; two empty sets are identical."""
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0
    shared = len(left & right)
    return shared / (len(left) + len(right) - shared)


def steering_stem(steering: str | None) -> str:
    """The first words of the first sentence of the normalized steering text."""
    if not steering:
        return ""
    first = re.split(r"(?<=[.!?])\s", normalize(steering).strip(), maxsplit=1)[0]
    return " ".join(_TOKEN.findall(first)[:STEM_WORDS])


def argument_keys(text: str) -> tuple[str, ...]:
    """Sorted top-level argument names of an evaluated or layer 1 text; empty when not JSON."""
    try:
        parsed = json.loads(text)
    except ValueError:
        return ()
    arguments = parsed.get("arguments") if isinstance(parsed, Mapping) else None
    return tuple(sorted(str(key) for key in arguments)) if isinstance(arguments, Mapping) else ()


def validate_threshold(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or math.isnan(value):
        raise ValueError("similarity_threshold must be a number within (0, 1]")
    if not 0.0 < value <= 1.0:
        raise ValueError("similarity_threshold must be a number within (0, 1]")
    return float(value)


_ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, SCHEMA)


@dataclass(frozen=True)
class PreparedBlock:
    """A scrubbed, normalized observation, ready for a store to merge or insert."""

    candidate_id: str
    fingerprint: str
    text_sha256: str
    shingles: frozenset[int]
    bundle_id: str
    tool_name: str
    layer: int
    argument_keys: tuple[str, ...]
    anchor_or_finding: str
    steering_stem: str
    steering: str | None
    statutory_anchors: tuple[str, ...]
    text: str
    receipt_id: str | None
    receipt_class: str | None
    observed_at: str | None


def utc_timestamp(moment: datetime | None = None) -> str:
    """UTC ISO 8601 with milliseconds, the format every stored timestamp uses."""
    stamp = moment if moment is not None else datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def prepare(
    observation: BlockObservation,
    *,
    secrets: Iterable[str | None] = (),
    scrubber: Scrubber = scrub,
    shingle_size: int = DEFAULT_SHINGLE_SIZE,
    max_text_bytes: int = DEFAULT_MAX_TEXT_BYTES,
) -> PreparedBlock | None:
    """Scrub and fingerprint ``observation``. Returns ``None`` for anything but a BLOCK.

    An ALLOW observation returns before any scrubbing or other work.
    """
    if observation.verdict != "BLOCK":
        return None
    if observation.layer not in (1, 2):
        raise ValueError("layer must be 1 (local hold) or 2 (live BLOCK)")
    keep = tuple(secrets)
    text = scrub_for_storage(observation.evaluated_text, keep, scrubber=scrubber)
    steering = (
        scrub_for_storage(observation.steering, keep, scrubber=scrubber) if observation.steering else None
    )
    anchors = tuple(
        scrub_for_storage(item, keep, scrubber=scrubber)
        for item in observation.statutory_anchors
        if isinstance(item, str) and item.strip()
    )
    finding = scrub_for_storage(observation.finding, keep, scrubber=scrubber) if observation.finding else None
    anchor_or_finding = anchors[0] if anchors else (finding or "none")
    keys = argument_keys(text)
    stem = steering_stem(steering)
    fingerprint = hashlib.sha256(
        json.dumps(
            [observation.bundle_id, observation.tool_name, list(keys), anchor_or_finding, stem],
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    normalized = normalize(text)
    text_sha256 = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    encoded = text.encode("utf-8")
    if len(encoded) > max_text_bytes:
        text = encoded[:max_text_bytes].decode("utf-8", errors="ignore") + TRUNCATED_MARKER
    return PreparedBlock(
        candidate_id=str(uuid.uuid5(_ID_NAMESPACE, f"{fingerprint}:{text_sha256}")),
        fingerprint=fingerprint,
        text_sha256=text_sha256,
        shingles=shingle_hashes(normalized, shingle_size),
        bundle_id=observation.bundle_id,
        tool_name=observation.tool_name,
        layer=observation.layer,
        argument_keys=keys,
        anchor_or_finding=anchor_or_finding,
        steering_stem=stem,
        steering=steering,
        statutory_anchors=anchors,
        text=text,
        receipt_id=observation.receipt_id,
        receipt_class=observation.receipt_class,
        observed_at=observation.observed_at,
    )


def best_match(
    prepared: PreparedBlock,
    candidates: Iterable[tuple[str, str, frozenset[int]]],
    threshold: float,
) -> tuple[str, float] | None:
    """The stored candidate ``prepared`` should merge into, as ``(candidate_id, similarity)``.

    ``candidates`` are ``(candidate_id, text_sha256, shingles)`` rows that share the fingerprint,
    newest first. An identical normalized text wins at once; otherwise the highest Jaccard score
    at or above ``threshold`` wins, and the newest row wins a tie.
    """
    best: tuple[str, float] | None = None
    for candidate_id, text_sha256, shingles in candidates:
        if text_sha256 == prepared.text_sha256:
            return candidate_id, 1.0
        score = jaccard(prepared.shingles, shingles)
        if score >= threshold and (best is None or score > best[1]):
            best = (candidate_id, score)
    return best


def layer_one_text(
    tool_name: str, arguments: Mapping[str, Any], findings: Sequence[Mapping[str, Any]]
) -> str:
    """The canonical text recorded for a local hold: tool, arguments and findings."""
    return json.dumps(
        {"tool": tool_name, "arguments": dict(arguments), "findings": [dict(item) for item in findings]},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
