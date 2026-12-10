"""accelerator_kit names no domain, scene or partner, reads no dotenv file and never calls the trial route."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import ramen_robotics.accelerator_kit as kit
from tests.term_scan import forbidden_in, names_with, scan_tree

ROOT = Path(kit.__file__).parent
REPO = ROOT.parents[2]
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
        "robot",
        "arm",
        "humanoid",
        "vehicle",
        "street",
        "plant",
        "packaging",
        "workcell",
        "hospital",
        "bank",
        "wire",
        "credit",
    }
)
MAX_LINES = 350
PROPRIETARY = re.compile(r"calibrat|held-?out|proprietary", re.IGNORECASE)
PUBLIC_FILES = [
    *ROOT.glob("*.py"),
    *(REPO / "demos" / "warehouse_amr_accelerator_poc").glob("*"),
    REPO / "docs" / "rfcs" / "0007-accelerator-kit.md",
    *REPO.glob("tests/*accelerator*"),
    REPO / "tests" / "kit_support.py",
    REPO / "tests" / "fakes_memory.py",
    REPO / "tests" / "fakes_planner.py",
]
MODEL_NAMES = re.compile(
    r"\b(?:gpt-[0-9a-z][0-9a-z.\-]*|gemini-[0-9][0-9a-z.\-]*|claude-[a-z0-9][a-z0-9.\-]*|o[1-9]-(?:mini|preview)|"
    r"llama-?[0-9][0-9a-z.\-]*|mistral-[a-z0-9.\-]+)\b",
    re.IGNORECASE,
)


def test_scanner_catches_planted_terms() -> None:
    assert forbidden_in("class AisleRobot: pallet_lane = 1  # Warehouse drone", FORBIDDEN) == [
        "aisle",
        "robot",
        "pallet",
        "warehouse",
        "drone",
    ]
    assert forbidden_in("frozen=True; seed, lesson, sub_tenant, recall, receipt", FORBIDDEN) == []


def test_the_module_source_names_no_domain() -> None:
    files = list(ROOT.rglob("*.py"))
    assert len(files) >= 10
    assert scan_tree(ROOT, FORBIDDEN) == {}


def test_public_names_fields_and_values_name_no_domain() -> None:
    names: list[str] = list(kit.__all__)
    for name in kit.__all__:
        item = getattr(kit, name)
        if isinstance(item, type) and dataclasses.is_dataclass(item):
            names += [field.name for field in dataclasses.fields(item)]
    assert len(names) > 60
    assert names_with(names, FORBIDDEN) == []


def test_no_public_file_uses_retired_or_proprietary_wording() -> None:
    assert len(PUBLIC_FILES) >= 15
    others = [path for path in PUBLIC_FILES if path.is_file() and path != Path(__file__)]
    hits = {path.name: PROPRIETARY.findall(path.read_text()) for path in others}
    assert {name: found for name, found in hits.items() if found} == {}


def test_every_new_file_stays_within_the_line_limit() -> None:
    for path in PUBLIC_FILES:
        if path.is_file():
            assert len(path.read_text().splitlines()) <= MAX_LINES, path.name


def test_no_dotenv_loading_and_no_trial_route_in_the_kit_or_the_demo() -> None:
    code = [*ROOT.glob("*.py"), *(REPO / "demos" / "warehouse_amr_accelerator_poc").glob("*.py")]
    text = "\n".join(path.read_text() for path in code)
    assert "load_dotenv" not in text and "python-dotenv" not in text
    assert "/paas/try" not in text and "TrialComplianceClient" not in text


def test_no_committed_file_names_a_model_version() -> None:
    tracked = [
        *REPO.glob("demos/warehouse_amr_accelerator_poc/*"),
        *REPO.glob("docs/rfcs/0007*"),
        REPO / "README.md",
    ]
    tracked += [*ROOT.glob("*.py"), *REPO.glob("tests/*accelerator*"), REPO / "tests" / "fakes_planner.py"]
    others = [path for path in tracked if path.is_file() and path != Path(__file__)]
    assert len(others) >= 20
    assert {
        path.name: MODEL_NAMES.findall(path.read_text())
        for path in others
        if MODEL_NAMES.search(path.read_text())
    } == {}
    assert MODEL_NAMES.search("use gpt-4o-mini or gemini-2.0-flash or claude-3-opus")


def test_the_library_holds_no_provider_endpoint_or_key_variable() -> None:
    text = "\n".join(path.read_text() for path in ROOT.glob("*.py"))
    assert "api.openai.com" not in text and "generativelanguage" not in text and "_API_KEY" not in text
    assert "os.environ" not in text and "getenv" not in text
