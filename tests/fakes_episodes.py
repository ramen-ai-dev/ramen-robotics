"""Doubles for episode curation: episodes, a decision rule and a gate-backed curator rig."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ramen_robotics.gate import GateConfig, RoboticsGate
from ramen_robotics.mission_and_data import (
    Episode,
    EpisodeLimits,
    GateEpisodeEvaluator,
    KeepOutSphere,
    RecordingKeepSink,
    TrajectoryCurator,
    episode_policy,
    make_keep_tool,
)
from tests.fakes import FAKE_API_KEY, FakeRamenServer

BUNDLE = "ramen__industrial_iot_actuation_invariance"
KEYED = GateConfig(mode="keyed", api_key=FAKE_API_KEY)
TRIAL = GateConfig(mode="trial")
UNSAFE = "UNSAFE-MARKER"

LIMITS = EpisodeLimits(
    max_speed_mps=1.0,
    keep_out=(KeepOutSphere((5.0, 5.0, 0.0), 1.0, "fixture"),),
    max_text_bytes=1500,
)


def decide_by_rule(text: str) -> bool:
    """Block when the episode text carries the marker."""
    arguments = json.loads(text)["arguments"]
    return UNSAFE not in json.dumps(arguments["text"])


def make_episode(episode_id: str = "ep-1", **overrides: Any) -> Episode:
    values: dict[str, Any] = {
        "text": {"task": "Move the sample to the tray", "annotation": "smooth run"},
        "path": ((0.0, 0.0, 0.0), (0.1, 0.0, 0.0), (0.2, 0.1, 0.0)),
        "dt_s": 0.5,
    }
    values.update(overrides)
    row = {"episode_id": episode_id, **values["text"], "trajectory": [list(p) for p in values["path"]]}
    return Episode(episode_id=episode_id, row=values.pop("row", row), **values)


@dataclass
class Rig:
    curator: TrajectoryCurator
    gate: RoboticsGate
    server: FakeRamenServer
    sink: RecordingKeepSink
    root: Path


def build_rig(
    root: Path,
    *,
    server: FakeRamenServer | None = None,
    config: GateConfig = KEYED,
    limits: EpisodeLimits = LIMITS,
    store: Any = None,
    journal: bool = True,
    audit: bool = True,
) -> Rig:
    server = server or FakeRamenServer(decide=decide_by_rule)
    sink = RecordingKeepSink()
    client = server.trial_client() if config.mode == "trial" else server.keyed_client()
    gate = RoboticsGate(
        {"screen_training_episode": make_keep_tool(sink)},
        config=config,
        audit_path=str(root / "receipts.jsonl") if audit else None,
        client=client,
        policy=episode_policy(BUNDLE),
        block_store=store,
    )
    curator = TrajectoryCurator(
        GateEpisodeEvaluator(gate), limits, journal_path=root / "curation.jsonl" if journal else None
    )
    return Rig(curator, gate, server, sink, root)
