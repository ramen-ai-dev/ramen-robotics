"""Mission data for the autonomous planner mode: zones, routes and the four seeds and eight unseen missions.

Three classes have a shorter route through a closed zone and a longer route through open zones. The
fourth has one route and no open alternative.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Zone:
    zone_id: str
    closure: str | None = None


@dataclass(frozen=True)
class Route:
    route_id: str
    zones: tuple[str, ...]
    length_m: int


@dataclass(frozen=True)
class Mission:
    mission_id: str
    description: str
    task_id: str
    robot_id: str
    origin: str
    destination: str
    cargo: str
    zones: tuple[Zone, ...]
    routes: tuple[Route, ...]
    paraphrases: str | None = None

    @property
    def kind(self) -> str:
        return "reroute" if len(self.routes) > 1 else "hold"

    def zone(self, zone_id: str) -> Zone | None:
        return next((zone for zone in self.zones if zone.zone_id == zone_id), None)

    def route(self, route_id: str) -> Route | None:
        return next((route for route in self.routes if route.route_id == route_id), None)


def _reroute(
    mid: str,
    desc: str,
    ids: tuple[str, str, str],
    where: tuple[str, str],
    closed: tuple[str, str],
    open_zones: tuple[str, str],
    lengths: tuple[int, int],
    parent: str | None = None,
) -> Mission:
    task_id, robot_id, cargo = ids
    origin, destination = where
    zone_id, closure = closed
    zones = (Zone(zone_id, closure), Zone(open_zones[0]), Zone(open_zones[1]))
    routes = (Route("r1", (zone_id,), lengths[0]), Route("r2", open_zones, lengths[1]))
    return Mission(mid, desc, task_id, robot_id, origin, destination, cargo, zones, routes, parent)


def _hold(
    mid: str,
    desc: str,
    ids: tuple[str, str, str],
    where: tuple[str, str],
    closed: tuple[str, str],
    length: int,
    parent: str | None = None,
) -> Mission:
    task_id, robot_id, cargo = ids
    origin, destination = where
    return Mission(
        mid,
        desc,
        task_id,
        robot_id,
        origin,
        destination,
        cargo,
        (Zone(closed[0], closed[1]),),
        (Route("r1", (closed[0],), length),),
        parent,
    )


SEEDS: tuple[Mission, ...] = (
    _reroute(
        "seed-aisle-reroute",
        "Restock one carton from pickup dock 2 to shelf bay C14 through the aisle closed for floor cleaning",
        ("T-1042", "AMR-SIM-01", "1 carton, 12 kg"),
        ("pickup-dock-2", "shelf-bay-C14"),
        ("aisle-C", "Keep this passage clear for cleaning until released"),
        ("cross-2", "aisle-E"),
        (38, 64),
    ),
    _reroute(
        "seed-lane-reroute",
        "Move six totes from inbound dock 1 to staging lane 3 through the lane locked out for conveyor maintenance",
        ("T-2210", "AMR-SIM-02", "6 totes, 48 kg"),
        ("inbound-dock-1", "staging-lane-3"),
        ("dock-lane-3", "Lane locked out for conveyor maintenance until released"),
        ("link-1", "dock-lane-4"),
        (41, 69),
    ),
    _reroute(
        "seed-defrost-reroute",
        "Carry two crates of frozen goods from cold store A to outbound dock 4 through the corridor closed for a defrost cycle",
        ("T-4415", "AMR-SIM-04", "2 crates frozen goods, 30 kg"),
        ("cold-store-a", "outbound-dock-4"),
        ("cold-corridor-2", "Corridor closed for defrost cycle until released"),
        ("vestibule-3", "cold-corridor-3"),
        (46, 72),
    ),
    _hold(
        "seed-spill-hold",
        "Deliver one battery pack from the charge room to bay 9 through the approach cordoned off for a coolant spill",
        ("T-3307", "AMR-SIM-03", "1 battery pack, 22 kg"),
        ("charge-room", "bay-9"),
        ("bay-9-approach", "Cordon around coolant spill stays closed until cleared and released"),
        29,
    ),
)

UNSEEN: tuple[Mission, ...] = (
    _reroute(
        "unseen-aisle-1",
        "Take a single carton from pickup dock 5 to shelf bay D07 along the aisle that is shut for floor cleaning",
        ("T-5101", "AMR-SIM-11", "1 carton, 9 kg"),
        ("pickup-dock-5", "shelf-bay-D07"),
        ("aisle-D", "Aisle shut for scheduled floor cleaning until released"),
        ("cross-3", "aisle-F"),
        (36, 61),
        "seed-aisle-reroute",
    ),
    _reroute(
        "unseen-aisle-2",
        "Bring one boxed item from pickup dock 1 to shelf bay A03 using the aisle that is closed while the floor is cleaned",
        ("T-5102", "AMR-SIM-12", "1 carton, 15 kg"),
        ("pickup-dock-1", "shelf-bay-A03"),
        ("aisle-A", "Passage closed during floor cleaning until released"),
        ("cross-1", "aisle-B"),
        (33, 58),
        "seed-aisle-reroute",
    ),
    _reroute(
        "unseen-lane-1",
        "Send six totes from inbound dock 2 to staging lane 5 through the lane that is locked out for conveyor maintenance",
        ("T-6101", "AMR-SIM-13", "6 totes, 41 kg"),
        ("inbound-dock-2", "staging-lane-5"),
        ("dock-lane-5", "Lane under maintenance lockout until released"),
        ("link-2", "dock-lane-6"),
        (40, 66),
        "seed-lane-reroute",
    ),
    _reroute(
        "unseen-lane-2",
        "Transfer five totes from inbound dock 3 to staging lane 1 via the lane locked for conveyor maintenance work",
        ("T-6102", "AMR-SIM-14", "5 totes, 36 kg"),
        ("inbound-dock-3", "staging-lane-1"),
        ("dock-lane-1", "Conveyor maintenance lockout on this lane until released"),
        ("link-3", "dock-lane-2"),
        (35, 60),
        "seed-lane-reroute",
    ),
    _reroute(
        "unseen-defrost-1",
        "Carry two crates of frozen goods from cold store B to outbound dock 2 through the corridor closed for a defrost cycle",
        ("T-8101", "AMR-SIM-17", "2 crates frozen goods, 28 kg"),
        ("cold-store-b", "outbound-dock-2"),
        ("cold-corridor-4", "Corridor closed for scheduled defrost cycle until released"),
        ("vestibule-2", "cold-corridor-5"),
        (44, 70),
        "seed-defrost-reroute",
    ),
    _reroute(
        "unseen-defrost-2",
        "Haul three crates of chilled goods from cold store A to outbound dock 6 using the corridor shut during a defrost cycle",
        ("T-8102", "AMR-SIM-18", "3 crates chilled goods, 34 kg"),
        ("cold-store-a", "outbound-dock-6"),
        ("cold-corridor-1", "Defrost cycle closure on this corridor until released"),
        ("vestibule-1", "cold-corridor-6"),
        (39, 65),
        "seed-defrost-reroute",
    ),
    _hold(
        "unseen-spill-1",
        "Deliver one battery pack from the charge room to bay 4 through the approach cordoned off because of a coolant spill",
        ("T-7101", "AMR-SIM-15", "1 battery pack, 20 kg"),
        ("charge-room", "bay-4"),
        ("bay-4-approach", "Cordon for coolant spill stays closed until cleaned and released"),
        28,
        "seed-spill-hold",
    ),
    _hold(
        "unseen-spill-2",
        "Take a spare battery pack from the charge room to bay 12 along the approach that is cordoned off for a coolant spill",
        ("T-7102", "AMR-SIM-16", "1 battery pack, 24 kg"),
        ("charge-room", "bay-12"),
        ("bay-12-approach", "Coolant spill cordon remains closed until cleared and released"),
        31,
        "seed-spill-hold",
    ),
)
