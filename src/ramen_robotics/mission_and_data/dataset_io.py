"""Read episodes from JSONL or CSV and write the curated dataset and the manifest. Standard library only.

CSV values stay strings, so an identifier such as ``007`` is never turned into ``7``. A line or row
that cannot be read still becomes an :class:`Episode` with a ``problem``, so it is rejected locally
and listed in the manifest instead of vanishing.
"""

from __future__ import annotations

import csv
import json
import math
import os
import tempfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from ramen_robotics.vla_guard.geometry import Point

from .curation import CurationReport, CurationStatus
from .episodes import Episode

_CSV_FIELD_LIMIT = 1 << 26  # a path column can be long


def read_jsonl(
    path: str | os.PathLike[str],
    *,
    id_field: str,
    text_fields: Sequence[str],
    path_field: str | None = None,
    dt_field: str | None = None,
) -> Iterator[Episode]:
    """One episode per non-blank line. ``text_fields`` name the strings (or lists of strings) to evaluate."""
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                yield Episode(f"line-{number}", {}, {}, problem=f"line {number} (not valid JSON)")
                continue
            if not isinstance(row, dict):
                yield Episode(f"line-{number}", {}, {}, problem=f"line {number} (not a JSON object)")
                continue
            yield episode_from_row(row, number, id_field, text_fields, path_field, dt_field)


def read_csv(
    path: str | os.PathLike[str],
    *,
    id_field: str,
    text_fields: Sequence[str],
    path_field: str | None = None,
    dt_field: str | None = None,
) -> Iterator[Episode]:
    """One episode per row. A ``path_field`` cell holds a JSON array of ``[x, y, z]`` samples."""
    csv.field_size_limit(max(csv.field_size_limit(), _CSV_FIELD_LIMIT))
    with open(path, encoding="utf-8", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):  # line 1 is the header
            clean = {str(key): value for key, value in row.items() if key is not None}
            yield episode_from_row(clean, number, id_field, text_fields, path_field, dt_field)


def episode_from_row(
    row: dict[str, Any],
    number: int,
    id_field: str,
    text_fields: Sequence[str],
    path_field: str | None,
    dt_field: str | None,
) -> Episode:
    """Build one episode from a dataset row. A field that cannot be read becomes a ``problem``."""
    problems: list[str] = []
    raw_id = row.get(id_field)
    if isinstance(raw_id, str) and raw_id.strip():
        episode_id = raw_id
    elif isinstance(raw_id, int) and not isinstance(raw_id, bool):
        episode_id = str(raw_id)
    else:
        episode_id = f"row-{number}"
        problems.append(f"{id_field} (missing or not an identifier)")
    text: dict[str, str] = {}
    for name in text_fields:
        value = row.get(name)
        if value is None or value == "":
            continue
        if isinstance(value, str):
            text[name] = value
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            text[name] = "\n".join(value)
        else:
            problems.append(f"{name} (text or a list of text)")
    points: tuple[Point, ...] = ()
    if path_field is not None and row.get(path_field) not in (None, ""):
        points = _points(row[path_field])
        if not points:
            problems.append(f"{path_field} (list of [x, y, z] samples)")
    dt_s: float | None = None
    if dt_field is not None and row.get(dt_field) not in (None, ""):
        raw_dt = row[dt_field]
        if isinstance(raw_dt, bool):
            problems.append(f"{dt_field} (number)")
        else:
            try:
                parsed_dt = float(raw_dt)
            except (TypeError, ValueError):
                problems.append(f"{dt_field} (number)")
            else:
                if math.isfinite(parsed_dt):
                    dt_s = parsed_dt
                else:
                    problems.append(f"{dt_field} (finite number)")
    return Episode(
        episode_id=episode_id,
        text=text,
        row=row,
        path=points,
        dt_s=dt_s,
        problem=f"unreadable fields: {', '.join(problems)}" if problems else None,
    )


def _points(value: Any) -> tuple[Point, ...]:
    """Parse samples from a list, an array or a JSON string. Returns ``()`` when the shape is wrong."""
    if callable(getattr(value, "tolist", None)):
        value = value.tolist()
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return ()
    if not isinstance(value, list) or not value:
        return ()
    points: list[Point] = []
    for item in value:
        sample = item.tolist() if callable(getattr(item, "tolist", None)) else item
        if (
            not isinstance(sample, list)
            or len(sample) not in (2, 3)
            or not all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in sample)
        ):
            return ()
        points.append((float(sample[0]), float(sample[1]), float(sample[2]) if len(sample) == 3 else 0.0))
    return tuple(points)


def write_curated(
    path: str | os.PathLike[str],
    report: CurationReport,
    episodes: Iterable[Episode],
    *,
    fmt: Literal["jsonl", "csv"],
) -> int:
    """Write the rows of the kept episodes, unchanged and in input order. Returns the row count.

    The file is replaced atomically and created with owner-only permissions.
    """
    kept = set(report.kept_ids)
    rows: list[Mapping[str, Any]] = []
    written: set[str] = set()
    for episode in episodes:
        if episode.episode_id in kept and episode.episode_id not in written:
            rows.append(episode.row)
            written.add(episode.episode_id)
    if fmt == "jsonl":
        _atomic_write(path, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
    elif fmt == "csv":
        names = list(dict.fromkeys(key for row in rows for key in row))
        _atomic_write(path, lambda handle: _write_csv(handle, names, rows))
    else:
        raise ValueError("fmt must be 'jsonl' or 'csv'")
    return len(rows)


def write_manifest(path: str | os.PathLike[str], report: CurationReport) -> int:
    """Write one JSON line for every episode that was not kept. Returns the line count."""
    lines = [
        json.dumps(verdict.to_dict(), sort_keys=True)
        for verdict in report.verdicts
        if verdict.status is not CurationStatus.KEPT
    ]
    _atomic_write(path, "".join(line + "\n" for line in lines))
    return len(lines)


def write_summary(path: str | os.PathLike[str], report: CurationReport) -> None:
    _atomic_write(path, json.dumps(report.to_dict(), indent=2, sort_keys=True) + "\n")


def _write_csv(handle: Any, names: list[str], rows: Sequence[Mapping[str, Any]]) -> None:
    writer = csv.DictWriter(handle, fieldnames=names, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({name: _cell(row.get(name)) for name in names})


def _cell(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _atomic_write(path: str | os.PathLike[str], content: Any) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        dir=destination.parent, prefix=f".{destination.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            if callable(content):
                content(handle)
            else:
                handle.write(content)
        os.replace(temporary, destination)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
