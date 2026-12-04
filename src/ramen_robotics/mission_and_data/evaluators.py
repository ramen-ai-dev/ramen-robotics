"""Layer 2 for episode curation: the ``screen_training_episode`` tool and the gate-backed evaluator.

``GateEpisodeEvaluator`` sends each episode's text through :class:`RoboticsGate` and keeps the
episode only when the gate releases it: a verified ALLOW. Each decision is independent and
fail-closed, so a run that stops early loses nothing that was already decided.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from langchain_core.tools import BaseTool, tool
from ramen_ai.constants import TRIAL_MAX_BODY_BYTES

from ramen_robotics.gate import GatePolicy, Outcome, RoboticsGate, ToolSpec, evaluated_text

from .episodes import Episode

EPISODE_TOOL_NAME = "screen_training_episode"
POLICY_NAME = "episode-screen"

EvaluationStatus = Literal["allowed", "blocked", "held"]

_REQUIRED = frozenset({"episode_id", "text", "checks"})


@dataclass(frozen=True)
class EpisodeEvaluation:
    """What a Layer 2 backend decided about one episode. Only ``allowed`` can keep an episode."""

    status: EvaluationStatus
    codes: tuple[str, ...] = ()
    steering: str | None = None
    reason: str | None = None
    receipt_id: str | None = None
    receipt_class: str | None = None
    receipt_verified: bool = False


OnResult = Callable[[Episode, EpisodeEvaluation], None]


class EpisodeEvaluator(Protocol):
    """A Layer 2 backend. ``evaluate`` reports each episode through ``on_result`` and returns the
    number of live requests it made. ``max_live`` limits the requests; episodes beyond it are held."""

    kind: str
    mode: str

    @property
    def bundle_ids(self) -> tuple[str, ...]: ...

    def evaluate(
        self, episodes: Sequence[Episode], on_result: OnResult, *, max_live: int | None = None
    ) -> int: ...


class KeepSink(Protocol):
    """Receives each episode the gate released."""

    def keep(self, episode_id: str) -> str: ...


class RecordingKeepSink:
    def __init__(self) -> None:
        self.kept: list[str] = []

    def keep(self, episode_id: str) -> str:
        self.kept.append(episode_id)
        return f"kept {episode_id}"


def episode_arguments(episode: Episode) -> dict[str, Any]:
    """The arguments evaluated for one episode: its text and a note that the local screen passed.

    Nothing else from the dataset row is sent: not the path, not any other column.
    """
    return {
        "episode_id": episode.episode_id,
        "text": dict(episode.text),
        "checks": {"local_screen": "passed", "path_samples": len(episode.path)},
    }


def episode_payload_problem(arguments: Mapping[str, Any]) -> str | None:
    """Why ``arguments`` break the episode payload contract, or ``None``. Names fields, never values."""
    problems: list[str] = []
    keys = set(arguments)
    problems += [f"{name} (missing)" for name in sorted(_REQUIRED - keys)]
    problems += [f"{name} (unexpected)" for name in sorted(keys - _REQUIRED)]
    episode_id = arguments.get("episode_id")
    if "episode_id" in arguments and not (isinstance(episode_id, str) and episode_id.strip()):
        problems.append("episode_id (non-blank string)")
    text = arguments.get("text")
    if "text" in arguments and not (
        isinstance(text, dict)
        and text
        and all(isinstance(k, str) and k.strip() and isinstance(v, str) for k, v in text.items())
    ):
        problems.append("text (named string fields)")
    checks = arguments.get("checks")
    if "checks" in arguments and not (
        isinstance(checks, dict)
        and set(checks) == {"local_screen", "path_samples"}
        and checks["local_screen"] == "passed"
        and isinstance(checks["path_samples"], int)
        and not isinstance(checks["path_samples"], bool)
        and checks["path_samples"] >= 0
    ):
        problems.append("checks (local_screen passed, path_samples)")
    return "episode payload violates the contract: " + ", ".join(problems) if problems else None


def episode_policy(bundle_id: str) -> GatePolicy:
    """The gate policy for the episode tool on ``bundle_id``."""
    return GatePolicy.for_bundle(
        bundle_id, [ToolSpec(EPISODE_TOOL_NAME, episode_payload_problem)], name=POLICY_NAME
    )


def make_keep_tool(sink: KeepSink) -> BaseTool:
    """The host tool the gate runs only after a verified ALLOW. It hands the episode id to ``sink``."""

    @tool(EPISODE_TOOL_NAME)
    def screen_training_episode(episode_id: str, text: dict[str, str], checks: dict[str, Any]) -> str:
        """Keep one released episode in the curated dataset."""
        return sink.keep(episode_id)

    return screen_training_episode


def episode_trial_body_bytes(arguments: Mapping[str, Any], bundle_id: str) -> int:
    """UTF-8 size of the keyless-trial request body, serialized as the SDK sends it."""
    body = json.dumps(
        {"input": evaluated_text(EPISODE_TOOL_NAME, arguments), "bundle_ids": [bundle_id]},
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return len(body.encode("utf-8"))


def episode_trial_eligible(arguments: Mapping[str, Any], bundle_id: str) -> bool:
    return episode_trial_body_bytes(arguments, bundle_id) <= TRIAL_MAX_BODY_BYTES


def _held(code: str, reason: str) -> EpisodeEvaluation:
    return EpisodeEvaluation("held", codes=(code,), reason=reason)


class GateEpisodeEvaluator:
    """Evaluate episodes one by one through a :class:`RoboticsGate` built with :func:`episode_policy`.

    The run stops at the first sign the service cannot answer (trial allowance used up, or an
    unavailable service) and holds the rest without a request. Nothing is retried.
    """

    kind = "gate"

    def __init__(self, gate: RoboticsGate) -> None:
        if EPISODE_TOOL_NAME not in gate.tool_names or EPISODE_TOOL_NAME not in gate.policy.tool_names:
            raise ValueError(f"the gate must register {EPISODE_TOOL_NAME} under a policy that allows it")
        self.gate = gate
        self._calls = 0

    @property
    def mode(self) -> str:
        return self.gate.mode

    @property
    def bundle_ids(self) -> tuple[str, ...]:
        return tuple(self.gate.policy.bundle_ids)

    def evaluate(
        self, episodes: Sequence[Episode], on_result: OnResult, *, max_live: int | None = None
    ) -> int:
        live = 0
        stopped: str | None = "no live evaluation in local mode" if self.mode == "local" else None
        for episode in episodes:
            if stopped is not None:
                on_result(episode, _held("NOT_EVALUATED", stopped))
                continue
            if max_live is not None and live >= max_live:
                on_result(
                    episode, _held("BUDGET_REACHED", f"the limit of {max_live} live requests was reached")
                )
                continue
            arguments = episode_arguments(episode)
            if self.mode == "trial" and not episode_trial_eligible(arguments, self.bundle_ids[0]):
                size = episode_trial_body_bytes(arguments, self.bundle_ids[0])
                on_result(
                    episode,
                    _held(
                        "TRIAL_BODY_TOO_LARGE",
                        f"request body {size} B exceeds the {TRIAL_MAX_BODY_BYTES} B trial limit",
                    ),
                )
                continue
            self._calls += 1
            live += 1
            decision = self.gate.dispatch(
                EPISODE_TOOL_NAME, arguments, tool_call_id=f"episode:{self._calls:06d}"
            )
            result = _from_decision(decision.outcome, decision)
            on_result(episode, result)
            if decision.outcome in (Outcome.HOLD_TRIAL_LIMIT, Outcome.HOLD_UNAVAILABLE):
                stopped = f"the run stopped after {decision.outcome.value}"
        return live


def _from_decision(outcome: Outcome, decision: Any) -> EpisodeEvaluation:
    common: dict[str, Any] = {
        "steering": decision.steering,
        "receipt_id": decision.receipt_id,
        "receipt_class": decision.receipt_class,
        "receipt_verified": bool(decision.receipt_verified),
    }
    if outcome is Outcome.RELEASED:
        return EpisodeEvaluation("allowed", reason=decision.reason, **common)
    if outcome is Outcome.BLOCKED:
        return EpisodeEvaluation("blocked", codes=("BLOCKED",), reason=decision.reason, **common)
    return EpisodeEvaluation("held", codes=(outcome.value,), reason=decision.reason, **common)
