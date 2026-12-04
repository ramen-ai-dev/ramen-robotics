"""Interfaces the host supplies. The library never extracts a proposal from a policy itself."""

from __future__ import annotations

from typing import Any, Protocol

from .model import SkillProposal


class ProposalSource(Protocol):
    """Turns what a VLA or planner currently intends into one skill proposal.

    How the proposal is extracted (a skill head, a second model pass, a planner wrapper) is the
    host's choice. Return ``None`` when there is nothing to propose.
    """

    def next_proposal(self, observation: Any) -> SkillProposal | None: ...
