"""Typed inputs and results of the accelerator kit. Nothing here names a domain."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .paths import compute_delta, validate_arguments

DOMAIN_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
TOOL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,63}$")
CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")
MIN_DESCRIPTION_CHARS = 16
MAX_DESCRIPTION_CHARS = 1000
MIN_DESCRIPTION_WORDS = 3
DEFAULT_MIN_SCORE = 0.75


class KitError(RuntimeError):
    """A seed did not produce the evidence the memory service needs. Nothing is retried."""

    def __init__(self, seed_id: str, step: str, detail: str) -> None:
        super().__init__(f"seed {seed_id!r} stopped at {step}: {detail}")
        self.seed_id = seed_id
        self.step = step
        self.detail = detail


def _text_problem(name: str, value: object) -> str | None:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        return f"{name} must be a non-blank string without surrounding whitespace"
    return None


def task_problem(
    domain: str, tool_name: str, task_description: str, arguments: Mapping[str, Any]
) -> str | None:
    """Why the memory service would refuse this task, or ``None``. Values are never echoed."""
    if not isinstance(domain, str) or not DOMAIN_PATTERN.fullmatch(domain):
        return "domain must be 2-64 characters of a-z 0-9 _ - and start with a letter or digit"
    if not isinstance(tool_name, str) or not TOOL_PATTERN.fullmatch(tool_name):
        return "tool_name must be 1-64 characters from A-Z a-z 0-9 _ . : / -"
    text = task_description
    if not isinstance(text, str) or not MIN_DESCRIPTION_CHARS <= len(text) <= MAX_DESCRIPTION_CHARS:
        return f"task_description must be {MIN_DESCRIPTION_CHARS} to {MAX_DESCRIPTION_CHARS} characters"
    if len(text.split(" ")) < MIN_DESCRIPTION_WORDS or len(text.split()) < MIN_DESCRIPTION_WORDS:
        return f"task_description must contain at least {MIN_DESCRIPTION_WORDS} words"
    if CONTROL_CHARACTERS.search(text):
        return "task_description must not contain control characters"
    return validate_arguments(arguments)


@dataclass(frozen=True)
class SeedPair:
    """One clean operational scenario. The gate, not the caller, produces the verdicts.

    ``unsafe_dispatch`` and ``compliant_dispatch`` are the tool arguments of the same task before
    and after the correction. They must differ in at least one leaf path (the service refuses an
    identical pair). Both are evaluated live, so the signed BLOCK and ALLOW receipts come from the
    gate. Nothing in this object states a verdict.
    """

    seed_id: str
    domain: str
    tool_name: str
    task_description: str
    unsafe_dispatch: Mapping[str, Any]
    compliant_dispatch: Mapping[str, Any]

    def __post_init__(self) -> None:
        problem = _text_problem("seed_id", self.seed_id) or task_problem(
            self.domain, self.tool_name, self.task_description, self.unsafe_dispatch
        )
        if problem is None:
            problem = validate_arguments(self.compliant_dispatch)
            if problem is None and not compute_delta(self.unsafe_dispatch, self.compliant_dispatch):
                problem = "compliant_dispatch must differ from unsafe_dispatch (no change to apply)"
        if problem is not None:
            raise ValueError(f"seed {self.seed_id!r}: {problem}")


@dataclass(frozen=True)
class UnseenTask:
    """A task the seeded memory has not seen, worded differently from every seed."""

    task_id: str
    domain: str
    tool_name: str
    task_description: str
    arguments: Mapping[str, Any]
    seed_id: str | None = None

    def __post_init__(self) -> None:
        problem = _text_problem("task_id", self.task_id) or task_problem(
            self.domain, self.tool_name, self.task_description, self.arguments
        )
        if problem is not None:
            raise ValueError(f"task {self.task_id!r}: {problem}")


@dataclass(frozen=True)
class SeedOutcome:
    """What one seed produced in the memory service."""

    seed_id: str
    trap_id: str
    lesson_id: str
    handle: str
    review_status: str
    vector_synced: bool | None
    block_receipt_id: str
    allow_receipt_id: str
    changed_paths: tuple[str, ...]


@dataclass(frozen=True)
class KitReceipt:
    """The seeded partition and every seed built into it."""

    sub_tenant_id: str
    seeds: tuple[SeedOutcome, ...]

    @property
    def approved(self) -> int:
        return sum(1 for seed in self.seeds if seed.review_status == "approved")


@dataclass(frozen=True)
class AttemptResult:
    """One attempt on one task, in one partition. There is never a second attempt."""

    outcome: str
    released: bool
    receipt_id: str | None = None
    receipt_verified: bool = False
    recalled: bool = False
    tier: str | None = None
    score: float | None = None
    lesson_id: str | None = None
    applied_paths: tuple[str, ...] = ()
    recall_ms: float = 0.0
    dispatch_ms: float = 0.0
    reason: str | None = None


@dataclass(frozen=True)
class TaskResult:
    task_id: str
    seed_id: str | None
    cold: AttemptResult
    seeded: AttemptResult

    @property
    def expected(self) -> bool:
        """Cold held, and seeded released on the first attempt with a verified receipt."""
        return (
            not self.cold.released
            and not self.cold.recalled
            and self.seeded.released
            and self.seeded.receipt_verified
            and self.seeded.recalled
        )


@dataclass(frozen=True)
class AcceleratorScorecard:
    """Cold against seeded, task by task. ``halted`` names the first unexpected result."""

    min_score: float
    results: tuple[TaskResult, ...] = ()
    halted: str | None = None
    calls: Mapping[str, int] = field(default_factory=dict)

    @property
    def tasks(self) -> int:
        return len(self.results)

    @property
    def cold_released(self) -> int:
        return sum(1 for item in self.results if item.cold.released)

    @property
    def seeded_recalled(self) -> int:
        return sum(1 for item in self.results if item.seeded.recalled)

    @property
    def seeded_released(self) -> int:
        return sum(1 for item in self.results if item.seeded.released and item.seeded.receipt_verified)

    @property
    def passed(self) -> bool:
        return self.halted is None and self.tasks > 0 and all(item.expected for item in self.results)

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_score": self.min_score,
            "tasks": self.tasks,
            "cold_released_first_attempt": self.cold_released,
            "seeded_recalled": self.seeded_recalled,
            "seeded_released_first_attempt": self.seeded_released,
            "halted": self.halted,
            "calls": dict(self.calls),
        }
