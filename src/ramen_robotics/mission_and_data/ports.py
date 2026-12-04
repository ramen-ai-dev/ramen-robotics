"""The host's side of a mission gate: where telemetry comes from and where a released plan goes."""

from __future__ import annotations

import threading
from collections.abc import Mapping
from typing import Any, Protocol

from .model import PlatformSnapshot


class PlatformStateProvider(Protocol):
    """Telemetry source (fleet service, ground station, simulator). Raising is a hold."""

    def snapshot(self, platform_id: str) -> PlatformSnapshot: ...


class PlanUploader(Protocol):
    """Hands a released plan to the platform. Called only after a verified ALLOW."""

    def upload(self, mission_id: str, payload: Mapping[str, Any]) -> str: ...


class StaticPlatformStateProvider:
    """In-memory telemetry for tests, simulators and demos. ``set`` replaces one platform's snapshot."""

    def __init__(self, *snapshots: PlatformSnapshot) -> None:
        self._lock = threading.Lock()
        self._snapshots = {snapshot.platform_id: snapshot for snapshot in snapshots}

    def set(self, snapshot: PlatformSnapshot) -> None:
        with self._lock:
            self._snapshots[snapshot.platform_id] = snapshot

    def snapshot(self, platform_id: str) -> PlatformSnapshot:
        with self._lock:
            return self._snapshots[platform_id]
