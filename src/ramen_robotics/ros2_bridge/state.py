"""Zone status providers: the interface that facility, map and sensor adapters implement."""

from __future__ import annotations

import dataclasses
import threading
from typing import Protocol

from .model import ZoneSnapshot, ZoneStatus


class ZoneStateProvider(Protocol):
    """Source of zone status. Implement this for a facility system, a map server or a sensor fusion node."""

    def snapshot(self) -> ZoneSnapshot: ...


class StaticZoneStateProvider:
    """In-memory provider for tests, simulators and demos."""

    def __init__(self, snapshot: ZoneSnapshot) -> None:
        self._snapshot = snapshot
        self._lock = threading.Lock()

    def set(self, snapshot: ZoneSnapshot) -> None:
        with self._lock:
            self._snapshot = snapshot

    def update_zone(self, status: ZoneStatus) -> None:
        with self._lock:
            zones = {**self._snapshot.zones, status.zone_id: status}
            self._snapshot = dataclasses.replace(self._snapshot, zones=zones)

    def snapshot(self) -> ZoneSnapshot:
        with self._lock:
            return self._snapshot
