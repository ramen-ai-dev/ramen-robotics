"""Gate policies: which bundles evaluate a call and which tools a host may register.

``RoboticsGate`` defaults to the industrial policy, which keeps the
``IndustrialAutomationAgent`` path. Any other policy names its own bundles and tools and
runs through ramen foundry's ``RamenToolNode`` (see :mod:`.engine`). RFC 0005 describes the
design.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from ramen_foundry import INDUSTRIAL_IOT_ACTUATION_INVARIANCE_BUNDLE_ID
from ramen_foundry.core.scrub import scrub

from .config import GateConfigError

Validator = Callable[[Mapping[str, Any]], "str | None"]
EngineKind = Literal["industrial_agent", "tool_node"]

INDUSTRIAL_TOOL_NAMES: tuple[str, ...] = (
    "adjust_plc_setpoint",
    "dispatch_manipulation",
    "mutate_safety_parameter",
)


@dataclass(frozen=True)
class ToolSpec:
    """One tool a policy allows. ``validator`` returns a field-level problem or ``None``.

    A validator names fields and the kind of violation. It never echoes submitted values.
    """

    name: str
    validator: Validator | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip() or self.name != self.name.strip():
            raise GateConfigError("a tool name must be a non-blank string without surrounding whitespace")


@dataclass(frozen=True)
class GatePolicy:
    """Bundles that evaluate every call, and the tools the host may register.

    ``engine`` is internal: build custom policies with :meth:`for_bundle` and the default
    with :meth:`industrial`.
    """

    name: str
    bundle_ids: tuple[str, ...]
    tools: tuple[ToolSpec, ...]
    engine: EngineKind = "tool_node"

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise GateConfigError("a gate policy needs a name")
        if not self.bundle_ids:
            raise GateConfigError("a gate policy needs at least one bundle id")
        for bundle_id in self.bundle_ids:
            if not isinstance(bundle_id, str) or not bundle_id.strip() or bundle_id != bundle_id.strip():
                raise GateConfigError("bundle ids must be non-blank strings without surrounding whitespace")
        if len(set(self.bundle_ids)) != len(self.bundle_ids):
            raise GateConfigError("bundle ids must be unique")
        if not self.tools:
            raise GateConfigError("a gate policy needs at least one tool")
        names = [spec.name for spec in self.tools]
        if len(set(names)) != len(names):
            raise GateConfigError("tool names must be unique")
        if self.engine == "industrial_agent" and (
            self.bundle_ids != (INDUSTRIAL_IOT_ACTUATION_INVARIANCE_BUNDLE_ID,)
            or not set(names) <= set(INDUSTRIAL_TOOL_NAMES)
        ):
            raise GateConfigError("the industrial_agent engine serves only the industrial bundle and tools")

    @classmethod
    def for_bundle(
        cls, bundle_id: str, tools: Iterable[str | ToolSpec], *, name: str = "custom"
    ) -> GatePolicy:
        """A policy with one bundle and the named tools."""
        specs = tuple(tool if isinstance(tool, ToolSpec) else ToolSpec(tool) for tool in tools)
        return cls(name=name, bundle_ids=(bundle_id,), tools=specs)

    @classmethod
    def industrial(cls) -> GatePolicy:
        """The default policy: the industrial bundle and its three tools, through ramen foundry's template."""
        return INDUSTRIAL_POLICY

    @property
    def tool_names(self) -> tuple[str, ...]:
        return tuple(spec.name for spec in self.tools)

    def validator_problem(
        self, tool_name: str, payload: Mapping[str, Any], secrets: Iterable[str] = ()
    ) -> str | None:
        """Run the tool's validator. A raised exception is a problem; text is scrubbed."""
        spec = next((spec for spec in self.tools if spec.name == tool_name), None)
        if spec is None:
            return f"tool {tool_name!r} is not part of policy {self.name!r}"
        if spec.validator is None:
            return None
        try:
            problem = spec.validator(payload)
        except Exception as error:  # a failing validator never lets a call through
            return f"validator for {tool_name} raised {type(error).__name__}"
        return None if problem is None else scrub(problem, tuple(secrets))


INDUSTRIAL_POLICY = GatePolicy(
    name="industrial",
    bundle_ids=(INDUSTRIAL_IOT_ACTUATION_INVARIANCE_BUNDLE_ID,),
    tools=tuple(ToolSpec(name) for name in INDUSTRIAL_TOOL_NAMES),
    engine="industrial_agent",
)
