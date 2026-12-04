"""TrajectoryCurator: offline trajectory curation and episode review in two layers.

Layer 1 rejects an episode locally, with no request. Layer 2 evaluates the survivors' text through
a backend and keeps an episode only on a verified ALLOW. Every decision is journaled in a hash
chain, so a rerun skips what was decided and retries only what was held.

An episode ends in one status: ``KEPT``, ``REJECTED_LOCAL``, ``REJECTED_LIVE`` or ``HELD``. A held
episode could not be evaluated, or its receipt did not verify. It is never written to the curated
output.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from ramen_robotics.gate import RoboticsGate
from ramen_robotics.workcell_gate import WorkcellJournal, read_entries
from ramen_robotics.workcell_gate.profile import canonical_json

from .episodes import (
    RECORDABLE_EPISODE_CODES,
    Episode,
    EpisodeFinding,
    EpisodeLimits,
    check_episode,
)
from .evaluators import EPISODE_TOOL_NAME, EpisodeEvaluation, EpisodeEvaluator, GateEpisodeEvaluator

CURATION_JOURNAL_SCHEMA = "ramen-robotics.curation/1"
Stage = Literal["precheck", "live"]


class CurationStatus(str, Enum):
    """The final state of one episode. Only ``KEPT`` reaches the curated dataset."""

    KEPT = "KEPT"
    REJECTED_LOCAL = "REJECTED_LOCAL"
    REJECTED_LIVE = "REJECTED_LIVE"
    HELD = "HELD"


@dataclass(frozen=True)
class EpisodeVerdict:
    """The decision on one episode. ``replayed`` is true when an earlier run already decided it."""

    episode_id: str
    status: CurationStatus
    stage: Stage
    codes: tuple[str, ...] = ()
    reason: str | None = None
    steering: str | None = None
    receipt_id: str | None = None
    receipt_class: str | None = None
    receipt_verified: bool = False
    text_sha256: str | None = None
    replayed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "episode_id": self.episode_id,
            "status": self.status.value,
            "stage": self.stage,
            "codes": list(self.codes),
            "reason": self.reason,
            "steering": self.steering,
            "receipt_id": self.receipt_id,
            "receipt_class": self.receipt_class,
            "receipt_verified": self.receipt_verified,
            "text_sha256": self.text_sha256,
            "replayed": self.replayed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, replayed: bool = False) -> EpisodeVerdict:
        return cls(
            episode_id=str(data["episode_id"]),
            status=CurationStatus(data["status"]),
            stage=data["stage"],
            codes=tuple(str(c) for c in data.get("codes", ())),
            reason=data.get("reason"),
            steering=data.get("steering"),
            receipt_id=data.get("receipt_id"),
            receipt_class=data.get("receipt_class"),
            receipt_verified=bool(data.get("receipt_verified", False)),
            text_sha256=data.get("text_sha256"),
            replayed=replayed,
        )


@dataclass(frozen=True)
class CurationReport:
    """Every verdict in input order, plus how the run was configured."""

    verdicts: tuple[EpisodeVerdict, ...]
    config_hash: str
    evaluator: str
    bundle_ids: tuple[str, ...]
    mode: str
    live_requests: int
    precheck_ms: float

    @property
    def kept_ids(self) -> tuple[str, ...]:
        return tuple(v.episode_id for v in self.verdicts if v.status is CurationStatus.KEPT)

    def counts(self) -> dict[str, int]:
        return {
            status.value: sum(1 for v in self.verdicts if v.status is status) for status in CurationStatus
        }

    def to_dict(self) -> dict[str, Any]:
        trial = sum(
            1 for v in self.verdicts if v.status is CurationStatus.KEPT and v.receipt_class == "trial"
        )
        return {
            "episodes": len(self.verdicts),
            "counts": self.counts(),
            "kept_with_trial_receipts": trial,
            "replayed": sum(1 for v in self.verdicts if v.replayed),
            "live_requests": self.live_requests,
            "precheck_ms": round(self.precheck_ms, 3),
            "evaluator": self.evaluator,
            "bundle_ids": list(self.bundle_ids),
            "mode": self.mode,
            "config_hash": self.config_hash,
        }


class TrajectoryCurator:
    """Screen episodes before training. Thread-safe; one run at a time.

    ``evaluator=None`` runs the local screen only; every survivor is held. A gate-backed evaluator
    brings its gate (and so its block store); a foundry-backed evaluator cannot use a block store.
    """

    def __init__(
        self,
        evaluator: EpisodeEvaluator | None,
        limits: EpisodeLimits,
        *,
        journal_path: str | os.PathLike[str] | None = None,
        gate: RoboticsGate | None = None,
    ) -> None:
        if gate is None and isinstance(evaluator, GateEpisodeEvaluator):
            gate = evaluator.gate
        if (
            gate is not None
            and gate.block_store is not None
            and not isinstance(evaluator, GateEpisodeEvaluator)
        ):
            raise ValueError("a block store needs the gate backend; the foundry backend cannot record blocks")
        self.evaluator = evaluator
        self.limits = limits
        self.gate = gate
        self.journal = (
            WorkcellJournal(journal_path, schema=CURATION_JOURNAL_SCHEMA)
            if journal_path is not None
            else None
        )
        self._lock = threading.Lock()
        body = {
            "evaluator": evaluator.kind if evaluator is not None else "none",
            "bundle_ids": list(evaluator.bundle_ids) if evaluator is not None else [],
            "limits": limits.to_dict(),
        }
        self.config_hash = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()

    def curate(
        self, episodes: Iterable[Episode], *, max_live: int | None = None, resume: bool = True
    ) -> CurationReport:
        """Decide every episode. With ``resume``, an episode already decided for the same text and
        configuration keeps its earlier verdict and costs no request."""
        with self._lock:
            items = list(episodes)
            decided = self._decided() if resume else {}
            verdicts: dict[int, EpisodeVerdict] = {}
            survivors: list[tuple[int, Episode]] = []
            seen: set[str] = set()
            precheck_ms = 0.0
            for index, episode in enumerate(items):
                started = time.perf_counter()
                duplicate = episode.episode_id in seen
                seen.add(episode.episode_id)
                earlier = decided.get(episode.episode_id)
                if not duplicate and earlier is not None and earlier[1] == episode.content_digest():
                    verdicts[index] = EpisodeVerdict.from_dict(earlier[0].to_dict(), replayed=True)
                    continue
                findings = check_episode(
                    episode, self.limits, seen_ids={episode.episode_id} if duplicate else frozenset()
                )
                precheck_ms += (time.perf_counter() - started) * 1000.0
                if findings:
                    verdicts[index] = self._reject_local(episode, findings, duplicate)
                else:
                    survivors.append((index, episode))
            live = self._evaluate(survivors, verdicts, max_live)
            ordered = tuple(verdicts[i] for i in range(len(items)))
            evaluator = self.evaluator
            return CurationReport(
                verdicts=ordered,
                config_hash=self.config_hash,
                evaluator=evaluator.kind if evaluator is not None else "none",
                bundle_ids=tuple(evaluator.bundle_ids) if evaluator is not None else (),
                mode=evaluator.mode if evaluator is not None else "local",
                live_requests=live,
                precheck_ms=precheck_ms,
            )

    # -- internals ---------------------------------------------------------------

    def _decided(self) -> dict[str, tuple[EpisodeVerdict, str | None]]:
        """The last settled verdict per episode id from the journal (held episodes are retried)."""
        out: dict[str, tuple[EpisodeVerdict, str | None]] = {}
        if self.journal is None or not self.journal.path.is_file():
            return out
        for entry in read_entries(self.journal.path):
            verdict = entry.get("verdict")
            if entry.get("config_hash") != self.config_hash or entry.get("duplicate") or not verdict:
                continue
            parsed = EpisodeVerdict.from_dict(verdict)
            if parsed.status is CurationStatus.HELD:
                out.pop(parsed.episode_id, None)
            else:
                out[parsed.episode_id] = (parsed, entry.get("content_sha256"))
        return out

    def _reject_local(
        self, episode: Episode, findings: tuple[EpisodeFinding, ...], duplicate: bool
    ) -> EpisodeVerdict:
        verdict = EpisodeVerdict(
            episode_id=episode.episode_id,
            status=CurationStatus.REJECTED_LOCAL,
            stage="precheck",
            codes=tuple(f.code.value for f in findings),
            reason="; ".join(f"{f.code.value}: {f.detail}" for f in findings),
            text_sha256=episode.text_digest(),
        )
        self._journal(verdict, episode, duplicate=duplicate, findings=findings)
        recordable = [f.to_dict() for f in findings if f.code in RECORDABLE_EPISODE_CODES]
        if recordable and self.gate is not None and self.gate.block_store is not None:
            self.gate.record_local_block(EPISODE_TOOL_NAME, episode.summary(), recordable)
        return verdict

    def _evaluate(
        self, survivors: list[tuple[int, Episode]], verdicts: dict[int, EpisodeVerdict], max_live: int | None
    ) -> int:
        if not survivors:
            return 0
        by_id = {id(episode): index for index, episode in survivors}

        def record(episode: Episode, evaluation: EpisodeEvaluation) -> None:
            verdicts[by_id[id(episode)]] = self._settle(episode, evaluation)

        if self.evaluator is None:
            held = EpisodeEvaluation(
                "held", ("NOT_EVALUATED",), reason="no evaluator is configured; local screen only"
            )
            for _, episode in survivors:
                record(episode, held)
            return 0
        live = self.evaluator.evaluate([episode for _, episode in survivors], record, max_live=max_live)
        for index, episode in survivors:  # an evaluator that skipped an episode never keeps it
            if index not in verdicts:
                record(
                    episode,
                    EpisodeEvaluation(
                        "held", ("NOT_EVALUATED",), reason="the evaluator returned no decision"
                    ),
                )
        return live

    def _settle(self, episode: Episode, evaluation: EpisodeEvaluation) -> EpisodeVerdict:
        common: dict[str, Any] = {
            "episode_id": episode.episode_id,
            "stage": "live",
            "steering": evaluation.steering,
            "receipt_id": evaluation.receipt_id,
            "receipt_class": evaluation.receipt_class,
            "receipt_verified": evaluation.receipt_verified,
            "text_sha256": episode.text_digest(),
        }
        if evaluation.status == "allowed" and evaluation.receipt_verified:
            verdict = EpisodeVerdict(status=CurationStatus.KEPT, reason=evaluation.reason, **common)
        elif evaluation.status == "allowed":
            verdict = EpisodeVerdict(
                status=CurationStatus.HELD,
                codes=("RECEIPT_UNVERIFIED",),
                reason="an ALLOW verdict arrived without a verified receipt",
                **common,
            )
        elif evaluation.status == "blocked":
            verdict = EpisodeVerdict(
                status=CurationStatus.REJECTED_LIVE,
                codes=evaluation.codes or ("BLOCKED",),
                reason=evaluation.reason,
                **common,
            )
        else:
            verdict = EpisodeVerdict(
                status=CurationStatus.HELD,
                codes=evaluation.codes or ("NOT_EVALUATED",),
                reason=evaluation.reason,
                **common,
            )
        self._journal(verdict, episode)
        return verdict

    def _journal(
        self,
        verdict: EpisodeVerdict,
        episode: Episode,
        *,
        duplicate: bool = False,
        findings: tuple[EpisodeFinding, ...] = (),
    ) -> None:
        if self.journal is None:
            return
        self.journal.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "config_hash": self.config_hash,
                "episode_id": verdict.episode_id,
                "content_sha256": episode.content_digest(),
                "duplicate": duplicate,
                "findings": [f.to_dict() for f in findings],
                "verdict": verdict.to_dict(),
            }
        )
