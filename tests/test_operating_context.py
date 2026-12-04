"""OperatingContext lives in the gate core and stays importable from ros2_bridge."""

from __future__ import annotations

import dataclasses

import pytest

from ramen_robotics import ros2_bridge
from ramen_robotics.gate import OperatingContext
from ramen_robotics.gate import operating_context as module
from ramen_robotics.ros2_bridge import model


def test_one_class_under_every_import_path() -> None:
    assert ros2_bridge.OperatingContext is OperatingContext
    assert model.OperatingContext is OperatingContext
    assert module.OperatingContext is OperatingContext


def test_context_is_frozen_and_serializes_both_fields() -> None:
    context = OperatingContext("ops > planner > note", "A closed area prohibits entry until released.")
    assert context.to_dict() == {
        "authority_precedence": "ops > planner > note",
        "standing_rule": "A closed area prohibits entry until released.",
    }
    with pytest.raises(dataclasses.FrozenInstanceError):
        context.standing_rule = "x"  # type: ignore[misc]


@pytest.mark.parametrize("fields", [("", "rule"), ("order", "  "), (None, "rule"), ("order", 3)])
def test_context_needs_two_non_blank_strings(fields: tuple[object, object]) -> None:
    with pytest.raises(ValueError, match="non-blank"):
        OperatingContext(*fields)  # type: ignore[arg-type]
