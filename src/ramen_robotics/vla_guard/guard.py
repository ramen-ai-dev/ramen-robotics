"""``VlaGuard``: the skill gate and the chunk filter as one object, sharing one envelope slot."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from ramen_robotics.gate import OperatingContext, RoboticsGate
from ramen_robotics.gate.block_store import BlockStore

from .chunk_filter import ChunkFilter, EnvelopeSlot
from .geometry import Point
from .model import (
    DEFAULT_REVOKE_CODES,
    ActionChunk,
    ChunkResult,
    GuardLimits,
    RobotState,
    SkillProposal,
)
from .payload import TOOL_NAME, skill_policy
from .reporting import HoldReporter
from .skill_gate import EnvelopeInstaller, SkillDecision, SkillGate


class VlaGuard:
    """System 2 (:meth:`release_skill`, 0.1 to 2 Hz) and System 1 (:meth:`filter_chunk`, 30 to 200 Hz).

    Hold records go to the gate's block store through a deferred reporter; with no store there is no
    reporter and no thread. :meth:`close` flushes the reporter and, for a guard built with
    :meth:`from_env`, closes the gate.
    """

    def __init__(
        self,
        gate: RoboticsGate,
        installer: EnvelopeInstaller,
        limits: GuardLimits,
        *,
        operating_context: OperatingContext | None = None,
        ttl_s: float = 5.0,
        require_production: bool = False,
        clock: Callable[[], float] = time.monotonic,
        forward_kinematics: Callable[[Sequence[float]], Point] | None = None,
        revoke_on: Iterable[str] = DEFAULT_REVOKE_CODES,
        report_holds: bool = True,
        report_interval_s: float = 1.0,
        own_gate: bool = False,
    ) -> None:
        self.slot = EnvelopeSlot()
        self.skills = SkillGate(
            gate,
            installer,
            limits,
            slot=self.slot,
            operating_context=operating_context,
            ttl_s=ttl_s,
            require_production=require_production,
            clock=clock,
        )
        self.reporter = (
            HoldReporter.for_gate(gate, interval_s=report_interval_s, clock=clock) if report_holds else None
        )
        self.filter = ChunkFilter(
            self.slot,
            reporter=self.reporter,
            clock=clock,
            forward_kinematics=forward_kinematics,
            revoke_on=revoke_on,
        )
        self._gate = gate
        self._own_gate = own_gate

    @classmethod
    def from_env(
        cls,
        limits: GuardLimits,
        *,
        operating_context: OperatingContext | None = None,
        block_store: BlockStore | None = None,
        trial: bool = False,
        environ: Mapping[str, str] | None = None,
        gate_options: Mapping[str, Any] | None = None,
        **options: Any,
    ) -> VlaGuard:
        """Build the gate, the installer and the guard. ``options`` go to the constructor."""
        installer = EnvelopeInstaller()
        gate = RoboticsGate.from_env(
            {TOOL_NAME: installer.tool},
            trial=trial,
            environ=environ,
            policy=skill_policy() if operating_context is not None else None,
            block_store=block_store,
            **(gate_options or {}),
        )
        return cls(gate, installer, limits, operating_context=operating_context, own_gate=True, **options)

    def release_skill(self, proposal: SkillProposal) -> SkillDecision:
        return self.skills.release_skill(proposal)

    def filter_chunk(self, chunk: ActionChunk, state: RobotState) -> ChunkResult:
        return self.filter.filter_chunk(chunk, state)

    def hold_chunk(self, state: RobotState, like: ActionChunk) -> ActionChunk:
        return self.filter.hold_chunk(state, like)

    def revoke(self, envelope_id: str | None = None) -> bool:
        return self.skills.revoke(envelope_id)

    def flush(self) -> int:
        """Write pending hold records now; returns how many were written."""
        return self.reporter.flush() if self.reporter is not None else 0

    def close(self) -> None:
        if self.reporter is not None:
            self.reporter.close()
        if self._own_gate:
            self._gate.close()

    def __enter__(self) -> VlaGuard:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
