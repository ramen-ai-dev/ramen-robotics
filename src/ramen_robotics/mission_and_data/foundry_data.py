"""Layer 2 through ramen foundry's data module: ``filter_dataframe`` runs unchanged.

Needs the ``data`` extra (``pip install "ramen-robotics[data]"``, which brings pandas). Nothing in
this package imports pandas until a :class:`FoundryEpisodeEvaluator` runs, so the standard library
path works without it.

``filter_dataframe`` with strict exclusion keeps every row whose verdict is allowed. Since ramen
foundry 0.3.0 it also fails closed: with its default ``require_verified_receipt=True`` a verdict
whose receipt is not verified evidence of that verdict for the exact row raises, and this module
never turns that off. The curator still keeps an episode only when the row's ``receipt_verified``
is true and holds the rest.

``filter_dataframe`` stops the whole batch on any failure and returns nothing, and in the keyless
trial it stops a batch that is larger than the remaining allowance. So the evaluator sends small
batches (one row in the trial) and holds the unevaluated rest of a run that stopped. A batch that
failed on a receipt is held whole with ``RECEIPT_UNVERIFIED``.
"""

from __future__ import annotations

import importlib
import json
import os
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ramen_ai import TrialLimitError
from ramen_ai.constants import TRIAL_MAX_BODY_BYTES
from ramen_foundry.core.scrub import scrub
from ramen_foundry.trial import TrialComplianceClient

from ramen_robotics.gate import receipt_class
from ramen_robotics.gate.receipts import extract_receipt

from .curation import CurationReport, TrajectoryCurator
from .dataset_io import episode_from_row
from .episodes import Episode, EpisodeLimits
from .evaluators import EpisodeEvaluation, OnResult

DEFAULT_BUNDLE_ID = "ramen__industrial_iot_actuation_invariance"
DEFAULT_BATCH_SIZE = 10
DEFAULT_TRIAL_INTERVAL_S = 2.0
ID_COLUMN = "episode_id"
RECEIPT_FAILURE_MARKER = "receipt was not verified"


class DataExtraMissingError(ImportError):
    """The ``data`` extra is not installed."""


def _load_data_module() -> Any:
    try:
        return importlib.import_module("ramen_foundry.data")
    except ImportError as error:
        raise DataExtraMissingError(
            'the foundry backend needs the data extra: pip install "ramen-robotics[data]"'
        ) from error


def _held(code: str, reason: str) -> EpisodeEvaluation:
    return EpisodeEvaluation("held", codes=(code,), reason=reason)


class FoundryEpisodeEvaluator:
    """Evaluate episodes through ``ramen_foundry.data.filter_dataframe``.

    ``client`` is any ``evaluate_compliance`` client (tests, custom transports). Without one,
    ``trial=True`` uses the keyless trial and otherwise ``api_key`` or ``RAMEN_API_KEY`` is used.
    In the trial a batch is one row and requests are spaced ``min_interval_s`` apart.
    """

    kind = "foundry"

    def __init__(
        self,
        bundle_ids: Sequence[str] = (DEFAULT_BUNDLE_ID,),
        *,
        client: Any = None,
        trial: bool = False,
        api_key: str | None = None,
        timeout: float = 30.0,
        context: Mapping[str, str] | None = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
        min_interval_s: float | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not bundle_ids or any(not isinstance(b, str) or not b.strip() for b in bundle_ids):
            raise ValueError("bundle_ids must be non-blank strings")
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        self._data = _load_data_module()
        self._bundles = tuple(bundle_ids)
        self._client = client
        self._api_key = api_key
        self._timeout = timeout
        self._context = dict(context) if context else None
        trial_client = isinstance(client, TrialComplianceClient)
        self._trial = trial and client is None
        self.mode = "trial" if (self._trial or trial_client) else "keyed"
        if self.mode == "trial" and len(self._bundles) != 1:
            raise ValueError("the keyless trial evaluates exactly one bundle per request")
        self._batch_size = 1 if self.mode == "trial" else batch_size
        self._interval = (
            min_interval_s
            if min_interval_s is not None
            else (DEFAULT_TRIAL_INTERVAL_S if self.mode == "trial" else 0.0)
        )
        self._sleep = sleep

    @property
    def bundle_ids(self) -> tuple[str, ...]:
        return self._bundles

    def evaluate(
        self, episodes: Sequence[Episode], on_result: OnResult, *, max_live: int | None = None
    ) -> int:
        pandas = importlib.import_module("pandas")
        pending: list[Episode] = []
        for episode in episodes:
            held = self._precheck(episode)
            if held is not None:
                on_result(episode, held)
            else:
                pending.append(episode)
        live = 0
        stopped: str | None = None
        for start in range(0, len(pending), self._batch_size):
            batch = pending[start : start + self._batch_size]
            if stopped is not None:
                for episode in batch:
                    on_result(episode, _held("NOT_EVALUATED", stopped))
                continue
            if max_live is not None:
                room = max(0, max_live - live)
                for episode in batch[room:]:
                    on_result(
                        episode, _held("BUDGET_REACHED", f"the limit of {max_live} live requests was reached")
                    )
                batch = batch[:room]
                if not batch:
                    continue
            if live and self._interval > 0:
                self._sleep(self._interval)
            live += len(batch)
            stopped = self._run_batch(pandas, batch, on_result)
        return live

    # -- internals ---------------------------------------------------------------

    def _precheck(self, episode: Episode) -> EpisodeEvaluation | None:
        """A trial row over the body limit would stop the whole batch, so it is held up front."""
        if self.mode != "trial":
            return None
        body = json.dumps(
            {
                "input": json.dumps(_rows([episode])[0], sort_keys=True, default=str),
                "bundle_ids": [self._bundles[0]],
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )
        size = len(body.encode("utf-8"))
        if size > TRIAL_MAX_BODY_BYTES:
            return _held(
                "TRIAL_BODY_TOO_LARGE",
                f"request body {size} B exceeds the {TRIAL_MAX_BODY_BYTES} B trial limit",
            )
        return None

    def _run_batch(self, pandas: Any, batch: Sequence[Episode], on_result: OnResult) -> str | None:
        frame = pandas.DataFrame(_rows(batch), dtype=str)
        options: dict[str, Any] = {
            "mode": "strict_exclusion",
            "bundle_ids": list(self._bundles),
            "timeout": self._timeout,
        }
        if self._context:
            options["context"] = self._context
        if self._client is not None:
            options["client"] = self._client
        elif self._trial:
            options["trial"] = True
        elif self._api_key:
            options["api_key"] = self._api_key
        try:
            result = self._data.filter_dataframe(frame, **options)
        except Exception as error:  # the batch stops as a whole: nothing in it is kept
            limited = isinstance(error.__cause__, TrialLimitError)
            receipt_failed = isinstance(error, self._data.FiltrationError) and RECEIPT_FAILURE_MARKER in str(
                error
            )
            code = (
                "HOLD_TRIAL_LIMIT"
                if limited
                else "RECEIPT_UNVERIFIED"
                if receipt_failed
                else "EVALUATION_FAILED"
            )
            secrets = tuple(s for s in (self._api_key, os.environ.get("RAMEN_API_KEY")) if s)
            raw_reason = " ".join(str(error).split())[:300] or type(error).__name__
            reason = scrub(raw_reason, secrets)
            for episode in batch:
                on_result(episode, _held(code, reason))
            return f"the run stopped after {code}"
        records = {int(r["row_position"]): r for r in result.audit_log.to_dict("records")}
        for position, episode in enumerate(batch):
            on_result(episode, _evaluation(records.get(position)))
        return None


def _rows(episodes: Sequence[Episode]) -> list[dict[str, str]]:
    """One row per episode with the same columns: the id and every text field in the batch."""
    names = sorted({name for episode in episodes for name in episode.text})
    return [
        {ID_COLUMN: episode.episode_id, **{name: episode.text.get(name, "") for name in names}}
        for episode in episodes
    ]


def _evaluation(record: Mapping[str, Any] | None) -> EpisodeEvaluation:
    if record is None:
        return _held("NOT_EVALUATED", "the audit log has no row for this episode")
    response = record.get("response")
    receipt = extract_receipt(response) if isinstance(response, Mapping) else None
    steering = record.get("steering")
    common: dict[str, Any] = {
        "steering": steering if isinstance(steering, str) else None,
        "receipt_id": receipt.get("id") if receipt and isinstance(receipt.get("id"), str) else None,
        "receipt_class": receipt_class(receipt),
        "receipt_verified": record.get("receipt_verified") is True,
    }
    allowed = record.get("allowed")
    if allowed is True:
        return EpisodeEvaluation("allowed", **common)
    if allowed is False:
        return EpisodeEvaluation("blocked", codes=("BLOCKED",), **common)
    return EpisodeEvaluation(
        "held", codes=("NOT_EVALUATED",), reason="the verdict was not a boolean", **common
    )


def curate_episodes(
    episodes: Any,
    *,
    id_column: str,
    text_columns: Sequence[str],
    bundle_id: str = DEFAULT_BUNDLE_ID,
    limits: EpisodeLimits | None = None,
    path_column: str | None = None,
    dt_column: str | None = None,
    client: Any = None,
    trial: bool = False,
    api_key: str | None = None,
    journal_path: str | os.PathLike[str] | None = None,
    block_store: Any = None,
    max_live: int | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    min_interval_s: float | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> CurationReport:
    """Curate a DataFrame with one row per episode. ``filter_dataframe`` does the live evaluation.

    Only the ``text_columns`` and the id are evaluated; ``path_column`` and ``dt_column`` feed the
    local screen and are never sent. The report lists a verdict per row; keep rows with
    ``frame[frame[id_column].astype(str).isin(report.kept_ids)]``. Build the frame with
    ``dtype=str`` so identifiers such as ``007`` stay as they are.
    """
    if block_store is not None:
        raise ValueError("the foundry backend cannot record blocks; use the gate backend with a block store")
    if not callable(getattr(episodes, "to_dict", None)) or not hasattr(episodes, "columns"):
        raise TypeError("episodes must be a pandas DataFrame")
    needed = [
        id_column,
        *text_columns,
        *([path_column] if path_column else []),
        *([dt_column] if dt_column else []),
    ]
    missing = [name for name in needed if name not in episodes.columns]
    if missing:
        raise ValueError(f"columns are missing from the dataframe: {missing}")
    evaluator = FoundryEpisodeEvaluator(
        (bundle_id,),
        client=client,
        trial=trial,
        api_key=api_key,
        batch_size=batch_size,
        min_interval_s=min_interval_s,
        sleep=sleep,
    )
    frame = episodes.astype(object).where(episodes.notna(), None)
    items = [
        episode_from_row(dict(record), number, id_column, text_columns, path_column, dt_column)
        for number, record in enumerate(frame.to_dict("records"), start=1)
    ]
    curator = TrajectoryCurator(
        evaluator, limits or EpisodeLimits(), journal_path=Path(journal_path) if journal_path else None
    )
    return curator.curate(items, max_live=max_live)
