"""Standing operating context that travels with every evaluated call.

A host that ranks authorities or has standing rules states them once. A module that builds its
own payload (``ros2_bridge``, ``vla_guard``) sends them with every call, so the live layer reads
the rule instead of guessing it. Only custom gate policies can carry it: the default industrial
payload has exactly nine keys.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OperatingContext:
    """Standing facts about how a site ranks authorities and what its standing rules mean.

    The same context applies to every call the module decides. ``authority_precedence`` names
    the order in which sources bind (highest first). ``standing_rule`` states, in plain words,
    what the site's standing restriction or permission means for a call.
    """

    authority_precedence: str
    standing_rule: str

    def __post_init__(self) -> None:
        for name in ("authority_precedence", "standing_rule"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-blank string")

    def to_dict(self) -> dict[str, str]:
        return {"authority_precedence": self.authority_precedence, "standing_rule": self.standing_rule}
