"""Deferred host sink and receipt-verified ExecutionGateway for System 2 BrainHarness."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from typing import Any

from ramen_foundry.harness import (
    AuthorizationReceipt,
    BrainHarness,
    DomainModule,
    ExecutionResult,
    LlmAdapter,
    MemoryPort,
    ProposedAction,
    SqliteCheckpointStore,
)

HostExecutor = Callable[[ProposedAction, AuthorizationReceipt], str]

DEFAULT_SYSTEM2_PROMPT = (
    "You are a System 2 robotics task planner operating at 0.1 to 2 Hz. "
    "Inspect verified state, obey policy steering directives on any blocked tool call, "
    "and adjust routes or motion limits to stay within authorized bounds."
)


class DeferredHostSink:
    """Thread-safe staging sink used by wrapped gates during ``DomainModule.authorize()``.

    Registering a sink callback as the host tool inside an existing gate lets ``RoboticsGate``
    perform full Layer 1 and Layer 2 verification without actuating hardware until ``BrainHarness``
    re-checks ``state_hash`` and invokes :class:`RoboticsExecutionGateway`.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._staged: dict[str, Any] = {}

    def stage(self, key: str, payload: Any) -> None:
        with self._lock:
            self._staged[key] = payload

    def forward(self, goal_id: str, payload: Mapping[str, Any]) -> str:
        """``GoalForwarder``-compatible staging hook for ``ros2_bridge.make_forwarding_tool``."""
        self.stage(goal_id, dict(payload))
        return f"staged {goal_id}"

    def consume(self, key: str) -> Any | None:
        with self._lock:
            return self._staged.pop(key, None)

    def peek(self, key: str) -> Any | None:
        with self._lock:
            return self._staged.get(key)

    def clear(self) -> None:
        with self._lock:
            self._staged.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._staged)


class RoboticsExecutionGateway:
    """``ExecutionGateway`` enforcing verified receipts, state-hash binding, and action-hash binding."""

    def __init__(
        self,
        executors: Mapping[str, HostExecutor],
        *,
        fallback: HostExecutor | None = None,
    ) -> None:
        self._executors: dict[str, HostExecutor] = dict(executors)
        self._fallback = fallback

    def execute(
        self,
        action: ProposedAction,
        receipt: AuthorizationReceipt,
        expected_state_hash: str,
    ) -> ExecutionResult:
        if not receipt.verified or not receipt.receipt_id.strip():
            return ExecutionResult(
                executed=False,
                output="HOLD: receipt is missing or unverified.",
                error="UNVERIFIED_RECEIPT",
                receipt_id=receipt.receipt_id or None,
            )
        if (
            not isinstance(expected_state_hash, str)
            or not expected_state_hash.strip()
            or not isinstance(receipt.state_hash, str)
            or not receipt.state_hash.strip()
            or receipt.state_hash != expected_state_hash
        ):
            return ExecutionResult(
                executed=False,
                output="HOLD: receipt state_hash is missing or does not match verified state.",
                error="STATE_HASH_MISMATCH",
                receipt_id=receipt.receipt_id,
            )
        if (
            not isinstance(action.action_hash, str)
            or not action.action_hash.strip()
            or not isinstance(receipt.action_hash, str)
            or not receipt.action_hash.strip()
            or receipt.action_hash != action.action_hash
        ):
            return ExecutionResult(
                executed=False,
                output="HOLD: receipt action_hash is missing or does not match proposed action.",
                error="ACTION_HASH_MISMATCH",
                receipt_id=receipt.receipt_id,
            )
        executor = self._executors.get(action.action_type, self._fallback)
        if executor is None:
            return ExecutionResult(
                executed=False,
                output=f"HOLD: no host executor registered for {action.action_type}.",
                error="EXECUTOR_NOT_REGISTERED",
                receipt_id=receipt.receipt_id,
            )
        output = executor(action, receipt)
        return ExecutionResult(
            executed=True,
            output=output,
            receipt_id=receipt.receipt_id,
        )


def build_system2_harness(
    *,
    llm: LlmAdapter,
    module: DomainModule,
    gateway: RoboticsExecutionGateway,
    memory: MemoryPort | None = None,
    checkpoints: SqliteCheckpointStore | None = None,
    system_prompt: str = DEFAULT_SYSTEM2_PROMPT,
    max_turns: int = 8,
    max_repair_loops: int = 2,
) -> BrainHarness:
    """Build a ``BrainHarness`` for System 2 planning with opt-in memory and checkpoints."""
    return BrainHarness(
        llm=llm,
        module=module,
        gateway=gateway,
        memory=memory,
        checkpoints=checkpoints,
        system_prompt=system_prompt,
        max_turns=max_turns,
        max_repair_loops=max_repair_loops,
    )


__all__ = [
    "DEFAULT_SYSTEM2_PROMPT",
    "DeferredHostSink",
    "HostExecutor",
    "RoboticsExecutionGateway",
    "build_system2_harness",
]
