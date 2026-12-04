"""Food-packaging rules for the Stage 2 demo, supplied to ``workcell_gate`` as a plugin.

``ramen_robotics.workcell_gate`` names no single industry. The allergen matrix lives in the
cell profile's ``extensions`` section, the cleaning clearance is a named evidence role, and
the allergen changeover rule is a pre-check passed to ``WorkcellGate(extra_prechecks=...)``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum

from ramen_robotics.workcell_gate import (
    BatchStart,
    CellProfile,
    CellSnapshot,
    ClearanceRecord,
    Finding,
    Precheck,
    WorkcellRequest,
)

EXTENSION = "packaging"
SANITATION_ROLE = "sanitation"


class PackagingFindingCode(str, Enum):
    """Hold reasons owned by the packaging rules."""

    ALLERGEN_CONFLICT = "ALLERGEN_CONFLICT"
    SANITATION_UNVERIFIED = "SANITATION_UNVERIFIED"


@dataclass(frozen=True)
class PackagingRules:
    """Allergens declared for each recipe (a recipe is a process id of the cell)."""

    allergens: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def to_extension(self) -> dict[str, dict[str, list[str]]]:
        return {"allergen_matrix": {k: sorted(v) for k, v in sorted(self.allergens.items())}}

    @classmethod
    def from_profile(cls, profile: CellProfile) -> PackagingRules:
        section = profile.extensions.get(EXTENSION) or {}
        matrix = section.get("allergen_matrix") or {}
        return cls({recipe: frozenset(items) for recipe, items in matrix.items()})


class AllergenChangeoverCheck:
    """Hold a batch start when the recipe is undeclared or an allergen carries over uncleaned.

    A cleaning clearance is required whenever the previous recipe declared an allergen the
    next recipe does not. It must come from a pinned sanitation issuer and bind the cell, both
    recipe ids and ``result == "PASS"`` (a passed swab).
    """

    name = "changeover"

    def applies_to(self, request: WorkcellRequest) -> bool:
        return isinstance(request, BatchStart)

    def check(
        self, request: WorkcellRequest, snapshot: CellSnapshot, profile: CellProfile
    ) -> Sequence[Finding]:
        assert isinstance(request, BatchStart)
        matrix = PackagingRules.from_profile(profile).allergens
        findings: list[Finding] = []
        recipe = request.process_id
        if recipe not in matrix:
            findings.append(
                Finding(
                    PackagingFindingCode.ALLERGEN_CONFLICT,
                    self.name,
                    "recipe is not declared in the allergen matrix",
                )
            )
        previous = snapshot.previous_process_id
        if previous is None or previous == recipe or recipe not in matrix:
            return tuple(findings)
        if previous not in matrix:
            findings.append(
                Finding(
                    PackagingFindingCode.ALLERGEN_CONFLICT,
                    self.name,
                    "previous recipe is not declared in the allergen matrix",
                )
            )
            return tuple(findings)
        carried = matrix[previous] - matrix[recipe]
        if carried:
            clearance = ClearanceRecord(profile.cell_id, previous, recipe)
            valid, reason = clearance.verify(
                snapshot.evidence.get(SANITATION_ROLE), profile.issuer_keys(SANITATION_ROLE)
            )
            if not valid:
                findings.append(
                    Finding(
                        PackagingFindingCode.SANITATION_UNVERIFIED,
                        self.name,
                        f"allergen changeover ({', '.join(sorted(carried))}) without verified "
                        f"cleaning clearance: {reason}",
                    )
                )
        return tuple(findings)


def packaging_prechecks() -> tuple[Precheck, ...]:
    """The plugin checks to pass as ``extra_prechecks``."""
    return (AllergenChangeoverCheck(),)
