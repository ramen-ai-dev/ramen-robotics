"""Plain-text and JSON views of a run. Reports hold identifiers and counts, never evaluated text."""

from __future__ import annotations

from typing import Any

from ramen_foundry.core.shadow_report import render_shadow_report

from ramen_robotics.gate import SqliteBlockStore

from .model import AcceleratorScorecard, AttemptResult, KitReceipt


def _score(attempt: AttemptResult) -> str:
    return "-" if attempt.score is None else f"{attempt.score:.3f}"


def _tier(attempt: AttemptResult) -> str:
    return attempt.tier or "-"


def format_scorecard(card: AcceleratorScorecard) -> str:
    """A fixed-width table: one row per task, cold outcome next to the seeded outcome."""
    rows = [
        ("task", "cold", "seeded", "tier", "score", "recall ms", "applied paths", "receipt verified"),
    ]
    for item in card.results:
        seeded = item.seeded
        rows.append(
            (
                item.task_id,
                item.cold.outcome,
                seeded.outcome,
                _tier(seeded),
                _score(seeded),
                f"{seeded.recall_ms:.0f}",
                ",".join(seeded.applied_paths) or "-",
                "yes" if seeded.receipt_verified else "no",
            )
        )
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    lines = [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip() for row in rows
    ]
    lines.append(
        f"tasks {card.tasks}; cold released on attempt 1: {card.cold_released}/{card.tasks}; "
        f"seeded recalled at or above {card.min_score}: {card.seeded_recalled}/{card.tasks}; "
        f"seeded released on attempt 1: {card.seeded_released}/{card.tasks}"
    )
    if card.halted:
        lines.append(f"halted: {card.halted}")
    return "\n".join(lines)


def format_kit(kit: KitReceipt) -> str:
    lines = [f"seeded partition: {kit.approved}/{len(kit.seeds)} lessons approved"]
    for seed in kit.seeds:
        lines.append(
            f"  {seed.seed_id}: {seed.handle}, {seed.review_status}, vector synced {seed.vector_synced}; "
            f"changed paths {','.join(seed.changed_paths)}"
        )
    return "\n".join(lines)


def store_totals(store: SqliteBlockStore, *, title: str = "accelerator kit field blocks") -> dict[str, Any]:
    """Occurrences, candidates and distinct classes held by the store (no evaluated text)."""
    totals: dict[str, Any] = render_shadow_report(store, title=title).data["totals"]
    return totals
