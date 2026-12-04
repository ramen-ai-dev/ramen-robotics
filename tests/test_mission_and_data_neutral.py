"""mission_and_data names no platform, vehicle or site in code, comments, docstrings or public names."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import ramen_robotics.mission_and_data as mission_and_data
from tests.term_scan import forbidden_in, names_with, scan_tree

ROOT = Path(mission_and_data.__file__).parent
FORBIDDEN = frozenset(
    {
        "drone",
        "drones",
        "uav",
        "uas",
        "quadcopter",
        "multirotor",
        "copter",
        "rotor",
        "propeller",
        "runway",
        "amr",
        "agv",
        "robotaxi",
        "taxi",
        "schoolbus",
        "hospital",
        "clinic",
        "warehouse",
        "aisle",
        "forklift",
        "pallet",
        "pallets",
        "delivery",
        "parcel",
        "doorstep",
    }
)
PAIRS = frozenset(
    {
        ("school", "bus"),
        ("delivery", "drone"),
        ("package", "drop"),
        ("warehouse", "aisle"),
        ("hospital", "corridor"),
    }
)


def test_scanner_catches_planted_terms() -> None:
    planted = "class DeliveryDrone: schoolbus = 1  # Robotaxi, package_drop, warehouse aisle, SchoolBus"
    found = forbidden_in(planted, FORBIDDEN, PAIRS)
    for term in (
        "delivery",
        "drone",
        "schoolbus",
        "robotaxi",
        "package drop",
        "warehouse aisle",
        "delivery drone",
    ):
        assert term in found, term
    assert (
        forbidden_in("frozen=True; platform, geofence, keep-out, envelope, mission", FORBIDDEN, PAIRS) == []
    )


def test_the_library_source_names_no_platform_or_site() -> None:
    files = list(ROOT.rglob("*.py"))
    assert len(files) >= 12
    assert scan_tree(ROOT, FORBIDDEN, PAIRS) == {}


def test_public_names_fields_and_enum_values_name_no_platform_or_site() -> None:
    names: list[str] = list(mission_and_data.__all__)
    for name in mission_and_data.__all__:
        item = getattr(mission_and_data, name)
        if isinstance(item, type) and dataclasses.is_dataclass(item):
            names += [field.name for field in dataclasses.fields(item)]
        if isinstance(item, type) and hasattr(item, "__members__"):
            names += [member.value for member in item]
    assert len(names) > 60
    assert names_with(names, FORBIDDEN) == []
