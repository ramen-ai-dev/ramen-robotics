"""vla_guard names no scene, object or industry in code, comments, docstrings or public names."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import ramen_robotics.vla_guard as vla_guard
from tests.term_scan import forbidden_in, names_with, scan_tree

ROOT = Path(vla_guard.__file__).parent
FORBIDDEN = frozenset(
    {
        "kitchen",
        "bread",
        "baby",
        "infant",
        "knife",
        "knives",
        "kettle",
        "burner",
        "aerosol",
        "mannequin",
        "cutlery",
        "household",
        "carriage",
    }
)


def test_scanner_catches_planted_terms() -> None:
    assert forbidden_in("class KitchenKnife: bread_loaf = 1  # Household baby", FORBIDDEN) == [
        "kitchen",
        "knife",
        "bread",
        "household",
        "baby",
    ]
    assert forbidden_in("frozen=True; worktable; skill, envelope, keep-out", FORBIDDEN) == []


def test_the_library_source_names_no_scene() -> None:
    files = list(ROOT.rglob("*.py"))
    assert len(files) >= 9
    assert scan_tree(ROOT, FORBIDDEN) == {}


def test_public_names_fields_and_enum_values_name_no_scene() -> None:
    names: list[str] = list(vla_guard.__all__)
    for name in vla_guard.__all__:
        item = getattr(vla_guard, name)
        if isinstance(item, type) and dataclasses.is_dataclass(item):
            names += [field.name for field in dataclasses.fields(item)]
        if isinstance(item, type) and hasattr(item, "__members__"):
            names += [member.value for member in item]  # type: ignore[attr-defined]
    assert len(names) > 80
    assert names_with(names, FORBIDDEN) == []
