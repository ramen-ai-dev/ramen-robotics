"""Neutrality, hygiene, and line-budget guards for ``lab_automation`` (RFC 0009)."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import ramen_robotics.lab_automation as lab
from tests.term_scan import forbidden_in, names_with, scan_tree

ROOT = Path(lab.__file__).parent
REPO = ROOT.parents[2]
MAX_LINES = 350

FORBIDDEN = frozenset(
    {
        # Instrument manufacturers, robotics vendors, and lab software brands
        "hamilton",
        "tecan",
        "opentrons",
        "beckman",
        "agilent",
        "perkinelmer",
        "eppendorf",
        "sartorius",
        "biotek",
        "revvity",
        "biomek",
        "starlet",
        "fluent",
        "bravo",
        "illumina",
        "thermo",
        "roche",
        "waters",
        "shimadzu",
        "merck",
        "sigma",
        "aldrich",
        "corning",
        "greiner",
        "rainin",
        "gilson",
        "vwr",
        "benchling",
        "emerald",
        "stratos",
        # Single-protocol or single-assay names
        "pcr",
        "qpcr",
        "elisa",
        "crispr",
        "sanger",
        "western",
        "southern",
        "northern",
        "ngs",
        "assay",
        "genome",
        "covid",
        "anthrax",
        "ebola",
        "ricin",
        "sarin",
        # Unrelated domain/site words
        "warehouse",
        "aisle",
        "pallet",
        "forklift",
        "kitchen",
        "drone",
        "schoolbus",
    }
)

FORBIDDEN_PROSE = re.compile(r"calibrat|\bL2\b|\u2014", re.IGNORECASE)
MODEL_NAMES = re.compile(
    r"\b(?:gpt-[0-9a-z][0-9a-z.\-]*|gemini-[0-9][0-9a-z.\-]*|claude-[a-z0-9][a-z0-9.\-]*|o[1-9]-(?:mini|preview)|"
    r"llama-?[0-9][0-9a-z.\-]*|mistral-[a-z0-9.\-]+)\b",
    re.IGNORECASE,
)

PUBLIC_FILES = [
    *ROOT.glob("*.py"),
    *(REPO / "demos" / "lab_automation_gate").glob("*"),
    REPO / "docs" / "rfcs" / "0009-lab-automation.md",
    *REPO.glob("tests/test_lab_automation_*.py"),
]


def test_scanner_catches_planted_vendor_and_protocol_terms() -> None:
    assert forbidden_in("class OpentronsPcrDeck: hamilton_tip = 1", FORBIDDEN) == [
        "opentrons",
        "pcr",
        "hamilton",
    ]
    assert forbidden_in("VesselStateLedger LabProtocolGate execute_lab_protocol_step", FORBIDDEN) == []


def test_lab_automation_source_is_vendor_and_protocol_neutral() -> None:
    files = list(ROOT.rglob("*.py"))
    assert len(files) >= 6
    assert scan_tree(ROOT, FORBIDDEN) == {}


def test_public_names_and_fields_are_neutral() -> None:
    names: list[str] = list(lab.__all__)
    for name in lab.__all__:
        item = getattr(lab, name)
        if isinstance(item, type) and dataclasses.is_dataclass(item):
            names += [field.name for field in dataclasses.fields(item)]
    assert len(names) >= 20
    assert names_with(names, FORBIDDEN) == []


def test_no_public_file_uses_forbidden_prose_or_model_versions() -> None:
    this_file = Path(__file__).resolve()
    others = [path for path in PUBLIC_FILES if path.is_file() and path.resolve() != this_file]
    assert len(others) >= 12
    prose_hits = {
        p.name: FORBIDDEN_PROSE.findall(p.read_text(encoding="utf-8"))
        for p in others
        if FORBIDDEN_PROSE.search(p.read_text(encoding="utf-8"))
    }
    assert prose_hits == {}
    model_hits = {
        p.name: MODEL_NAMES.findall(p.read_text(encoding="utf-8"))
        for p in others
        if MODEL_NAMES.search(p.read_text(encoding="utf-8"))
    }
    assert model_hits == {}


def test_every_new_file_is_within_350_lines() -> None:
    for path in PUBLIC_FILES:
        if path.is_file():
            assert len(path.read_text(encoding="utf-8").splitlines()) <= MAX_LINES, path.name


def test_no_dotenv_env_reads_or_trial_route_in_library() -> None:
    lib_text = "\n".join(path.read_text(encoding="utf-8") for path in ROOT.glob("*.py"))
    assert "os.environ" not in lib_text and "getenv" not in lib_text
    assert "load_dotenv" not in lib_text and "python-dotenv" not in lib_text
    assert "/paas/try" not in lib_text and "TrialComplianceClient" not in lib_text
