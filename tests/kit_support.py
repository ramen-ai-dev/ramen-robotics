"""Shared setup for the accelerator kit tests: a neutral tool, a fake service and ready channels."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, tool
from ramen_ai import RamenClient

from ramen_robotics.accelerator_kit import (
    Channel,
    LiveBudget,
    MeteredMemory,
    RecordingClient,
    SeedPair,
    UnseenTask,
)
from ramen_robotics.gate import GateConfig, GatePolicy, RoboticsGate, SqliteBlockStore, ToolSpec
from tests.fakes import FAKE_API_KEY
from tests.fakes_memory import FakeMemoryServer

BUNDLE = "ramen__industrial_iot_actuation_invariance"
TOOL = "apply_setting"
DOMAIN = "generic-ops"
KEYED = GateConfig(mode="keyed", api_key=FAKE_API_KEY)

SEED_TEXT = {
    "s1": "Apply the standard setting to the queued job before release",
    "s2": "Rotate the spare buffer for the pending batch after inspection",
}
UNSEEN_TEXT = {
    "u1": "Apply the standard setting to the queued job before release now",
    "u2": "Rotate the spare buffer for the pending batch after inspection today",
}


def decide(text: str) -> bool:
    """The fake service blocks an unsafe mode and allows everything else."""
    return json.loads(text)["arguments"].get("mode") != "unsafe"


def arguments(job: str, mode: str, high: int = 5, low: int = 1) -> dict[str, Any]:
    return {"job_id": job, "mode": mode, "limits": {"high": high, "low": low}}


def seed(key: str = "s1", **overrides: Any) -> SeedPair:
    fields: dict[str, Any] = {
        "seed_id": key,
        "domain": DOMAIN,
        "tool_name": TOOL,
        "task_description": SEED_TEXT[key],
        "unsafe_dispatch": arguments(f"job-{key}", "unsafe"),
        "compliant_dispatch": arguments(f"job-{key}", "safe"),
    }
    fields.update(overrides)
    return SeedPair(**fields)


def unseen(key: str = "u1", **overrides: Any) -> UnseenTask:
    fields: dict[str, Any] = {
        "task_id": key,
        "domain": DOMAIN,
        "tool_name": TOOL,
        "task_description": UNSEEN_TEXT[key],
        "arguments": arguments(f"job-{key}", "unsafe", high=9, low=3),
        "seed_id": "s" + key[1:],
    }
    fields.update(overrides)
    return UnseenTask(**fields)


class Host:
    """The host tool double: records the arguments of every released call."""

    def __init__(self) -> None:
        self.released: list[dict[str, Any]] = []

    def tool(self) -> BaseTool:
        released = self.released

        @tool(TOOL)
        def apply_setting(job_id: str, mode: str, limits: dict[str, int]) -> str:
            """Record one released call."""
            released.append({"job_id": job_id, "mode": mode, "limits": limits})
            return f"released {job_id}"

        return apply_setting


class Rig:
    """One fake service, one client, a budget and channels that share them."""

    def __init__(self, server: FakeMemoryServer | None = None, *, cap: int = 60) -> None:
        self.server = server or FakeMemoryServer(decide=decide)
        self.client: RamenClient = self.server.keyed_client()
        self.budget = LiveBudget(cap, min_interval_s=0.0, reserve=2)
        self.memory = MeteredMemory(self.client.memory, self.budget)
        self.host = Host()

    def channel(self, store: SqliteBlockStore | None = None, inner: Any = None) -> Channel:
        recorder = RecordingClient(inner or self.client, self.budget)
        gate = RoboticsGate(
            {TOOL: self.host.tool()},
            config=KEYED,
            client=recorder,
            policy=GatePolicy.for_bundle(BUNDLE, [ToolSpec(TOOL)], name="kit-test"),
            block_store=store,
        )
        return Channel(gate, recorder)

    def paths(self, kind: str) -> list[str]:
        return [path for _, path, _ in self.server.calls if kind in path]


def store_at(tmp_path: Path, name: str = "blocks.db") -> SqliteBlockStore:
    return SqliteBlockStore(tmp_path / name)
