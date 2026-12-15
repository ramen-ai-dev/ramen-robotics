"""Neutrality, hygiene, and line-budget guards for ``system2_harness`` (RFC 0008)."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import ramen_robotics.system2_harness as s2
from tests.term_scan import forbidden_in, names_with, scan_tree

ROOT = Path(s2.__file__).parent
REPO = ROOT.parents[2]
MAX_LINES = 350

FORBIDDEN = frozenset(
    {
        "aisle",
        "warehouse",
        "amr",
        "cleaning",
        "pallet",
        "forklift",
        "carton",
        "tote",
        "shelf",
        "dock",
        "conveyor",
        "kitchen",
        "burner",
        "knife",
        "bread",
        "baby",
        "infant",
        "household",
        "drone",
        "uav",
        "schoolbus",
        "bus",
        "humanoid",
        "vehicle",
        "street",
        "plant",
        "packaging",
        "hospital",
        "bank",
        "wire",
        "credit",
    }
)

PROPRIETARY = re.compile(r"calibrat|held-?out|proprietary", re.IGNORECASE)
MODEL_NAMES = re.compile(
    r"\b(?:gpt-[0-9a-z][0-9a-z.\-]*|gemini-[0-9][0-9a-z.\-]*|claude-[a-z0-9][a-z0-9.\-]*|o[1-9]-(?:mini|preview)|"
    r"llama-?[0-9][0-9a-z.\-]*|mistral-[a-z0-9.\-]+)\b",
    re.IGNORECASE,
)

PUBLIC_FILES = [
    *ROOT.glob("*.py"),
    *(REPO / "demos" / "system2_harness_demo").glob("*"),
    REPO / "docs" / "rfcs" / "0008-system2-harness.md",
    *REPO.glob("tests/test_system2_harness_*.py"),
]


def test_scanner_catches_planted_terms() -> None:
    assert forbidden_in("class WarehousePallet: kitchen_knife = 1", FORBIDDEN) == [
        "warehouse",
        "pallet",
        "kitchen",
        "knife",
    ]
    assert forbidden_in("system2_harness; gateway, snapshot, receipt, estop", FORBIDDEN) == []


def test_system2_harness_source_is_scene_neutral() -> None:
    files = list(ROOT.rglob("*.py"))
    assert len(files) >= 5
    assert scan_tree(ROOT, FORBIDDEN) == {}


def test_public_names_and_fields_are_scene_neutral() -> None:
    names: list[str] = list(s2.__all__)
    for name in s2.__all__:
        item = getattr(s2, name)
        if isinstance(item, type) and dataclasses.is_dataclass(item):
            names += [field.name for field in dataclasses.fields(item)]
    assert len(names) >= 15
    assert names_with(names, FORBIDDEN) == []


def test_no_public_file_uses_proprietary_or_model_version_strings() -> None:
    this_file = Path(__file__).resolve()
    others = [path for path in PUBLIC_FILES if path.is_file() and path.resolve() != this_file]
    assert len(others) >= 10
    prop_hits = {
        p.name: PROPRIETARY.findall(p.read_text()) for p in others if PROPRIETARY.search(p.read_text())
    }
    assert prop_hits == {}
    model_hits = {
        p.name: MODEL_NAMES.findall(p.read_text()) for p in others if MODEL_NAMES.search(p.read_text())
    }
    assert model_hits == {}


def test_every_new_file_is_within_350_lines() -> None:
    for path in PUBLIC_FILES:
        if path.is_file():
            assert len(path.read_text().splitlines()) <= MAX_LINES, path.name


def test_no_dotenv_or_trial_route_or_env_reads_in_library() -> None:
    lib_text = "\n".join(path.read_text() for path in ROOT.glob("*.py"))
    assert "os.environ" not in lib_text and "getenv" not in lib_text
    assert "load_dotenv" not in lib_text and "python-dotenv" not in lib_text
    assert "/paas/try" not in lib_text and "TrialComplianceClient" not in lib_text
