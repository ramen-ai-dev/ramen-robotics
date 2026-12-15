"""Evaluation engines behind :class:`~ramen_robotics.gate.RoboticsGate`.

* :class:`IndustrialEngine` is the original path: ramen foundry's
  ``IndustrialAutomationAgent`` with its local ``ManipulationDispatchPayload`` check.
* :class:`ToolNodeEngine` serves any other :class:`~.policy.GatePolicy` through
  ``RamenToolNode`` built directly. ``shadow_mode`` is the explicit ``False``, so
  ``RAMEN_SHADOW_MODE`` can never turn a BLOCK into a pass. The tool registry and the tool's
  validator are checked before any evaluation request is made.

Both engines return the ``Command`` that ramen foundry produces. Neither adds cryptography.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Protocol, cast

from langchain_core.tools import BaseTool
from langgraph.graph import END
from langgraph.types import Command
from ramen_ai import RamenClient
from ramen_foundry import (
    IndustrialAutomationAgent,
    RamenToolNode,
    ToolInvocation,
    manipulation_payload_problem,
)

from .policy import GatePolicy

MANIPULATION_TOOL_NAME = "dispatch_manipulation"


class Engine(Protocol):
    """What :class:`RoboticsGate` needs from an engine."""

    #: True when a local problem must stop the call before the engine runs.
    preempts_on_local_problem: bool

    @property
    def tool_names(self) -> tuple[str, ...]: ...

    def local_problem(
        self, tool_name: str, payload: Mapping[str, Any], secrets: Iterable[str]
    ) -> str | None: ...

    def execute(self, tool_name: str, payload: Mapping[str, Any], tool_call_id: str) -> Command[Any]: ...


class IndustrialEngine:
    """The default path. Unchanged behavior: the template blocks a bad manipulation payload itself."""

    preempts_on_local_problem = False

    def __init__(
        self,
        client: Any,
        tools: Mapping[str, BaseTool],
        *,
        provider_key: str | None = None,
        provider_name: str | None = None,
    ) -> None:
        self._agent = IndustrialAutomationAgent(
            client=cast(RamenClient, client),
            tools=tools,
            provider_key=provider_key,
            provider_name=provider_name,
        )

    @property
    def tool_names(self) -> tuple[str, ...]:
        names: tuple[str, ...] = self._agent.tool_names
        return names

    def local_problem(self, tool_name: str, payload: Mapping[str, Any], secrets: Iterable[str]) -> str | None:
        return manipulation_payload_problem(payload) if tool_name == MANIPULATION_TOOL_NAME else None

    def execute(self, tool_name: str, payload: Mapping[str, Any], tool_call_id: str) -> Command[Any]:
        return self._agent.execute(tool_name, payload, tool_call_id=tool_call_id)


class ToolNodeEngine:
    """A custom policy through ``RamenToolNode`` with the policy's bundles and tools."""

    preempts_on_local_problem = True

    def __init__(
        self,
        policy: GatePolicy,
        client: Any,
        tools: Mapping[str, BaseTool],
        public_keys: Mapping[str, str] | None,
        *,
        provider_key: str | None = None,
        provider_name: str | None = None,
    ) -> None:
        registered = dict(tools)
        if not registered:
            raise ValueError("a gate policy needs at least one registered tool")
        unsupported = sorted(set(registered) - set(policy.tool_names))
        if unsupported:
            raise ValueError(f"policy {policy.name!r} does not permit tool names: {', '.join(unsupported)}")
        mismatched = sorted(name for name, tool in registered.items() if tool.name != name)
        if mismatched:
            raise ValueError(f"registry keys must match BaseTool names: {', '.join(mismatched)}")
        self._policy = policy
        self._tool_names = tuple(sorted(registered))
        self._node = RamenToolNode(
            client=cast(RamenClient, client),
            tools=registered,
            llm_node=END,
            bundle_ids=list(policy.bundle_ids),
            provider_key=provider_key,
            provider_name=provider_name,
            public_keys=public_keys,
            shadow_mode=False,
        )

    @property
    def tool_names(self) -> tuple[str, ...]:
        return self._tool_names

    @property
    def shadow_mode(self) -> bool:
        """Always ``False``: a BLOCK verdict is enforced whatever ``RAMEN_SHADOW_MODE`` says."""
        enabled: bool = self._node.shadow_mode
        return enabled

    def local_problem(self, tool_name: str, payload: Mapping[str, Any], secrets: Iterable[str]) -> str | None:
        if tool_name not in self._tool_names:
            return f"tool {tool_name!r} is not registered"
        return self._policy.validator_problem(tool_name, payload, secrets)

    def execute(self, tool_name: str, payload: Mapping[str, Any], tool_call_id: str) -> Command[Any]:
        invocation = ToolInvocation(name=tool_name, arguments=dict(payload), tool_call_id=tool_call_id)
        command: Command[Any] = self._node({"tool_invocation": invocation})
        return command


def build_engine(
    policy: GatePolicy,
    client: Any,
    tools: Mapping[str, BaseTool],
    public_keys: Mapping[str, str] | None,
    *,
    provider_key: str | None = None,
    provider_name: str | None = None,
) -> Engine:
    """Pick the engine for ``policy``."""
    if policy.engine == "industrial_agent":
        return IndustrialEngine(client, tools, provider_key=provider_key, provider_name=provider_name)
    return ToolNodeEngine(
        policy, client, tools, public_keys, provider_key=provider_key, provider_name=provider_name
    )
