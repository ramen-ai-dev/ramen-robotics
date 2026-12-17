# RFC 0003: `ros2_bridge`, a goal interceptor ahead of MoveIt 2 and Nav2

| Field | Value |
|---|---|
| Stage | 3 |
| Module | `src/ramen_robotics/ros2_bridge/` |
| Status | Navigation gate implemented (v1). MoveIt 2 mapping and the BehaviorTree precondition are open for a contributor |
| Builds on | `ramen_robotics.gate.RoboticsGate` and gate policies (RFC 0005), `ramen_robotics.workcell_gate` journal and evidence checks |
| Targets | ROS 2 Humble and Jazzy (rclpy), Nav2, MoveIt 2 `move_group`, BehaviorTree.CPP |

## Position in the stack

`ros2_bridge` is an outer task-dispatch layer. It decides whether a task-level goal is
forwarded to the motion stack at all. It complements, and never replaces, the hardware
safety chain: safety PLCs, safety-rated stops, speed and separation monitoring and every
other safety function with a rated performance level stay where they are and stay
authoritative. Existing Nav2 controllers, costmaps and recovery behaviors are untouched.

```
task planner / BT / operator
      |  goal (NavigateToPose, MoveGroup, FollowJointTrajectory, ...)
      v
ros2_bridge interceptor
      |  Layer 1: deterministic local checks, no I/O          any finding: hold, no request
      |  Layer 2: RoboticsGate.dispatch(payload) ── https://api.ramenai.dev
      |  RELEASED: forward the goal unchanged
      |  otherwise: reject the goal, publish the decision
      v
Nav2 / move_group ──> controllers ──> robot          safety PLC chain (independent)
```

## Design

### Reusable navigation gate

The library is generic over restricted zones: an aisle, a loading dock, a clean-room corridor
or a geofenced area. No class, field or enum in `src/` names a particular zone kind. Scenario
data lives in the demos.

| Piece | Role |
|---|---|
| `NavGoal` | one goal: `goal_id`, robot, origin, destination, `route_zones`, waypoints, speed, task, directives |
| `ZoneStatus`, `ZoneSnapshot` | per `zone_id`: feed readings, standing instruction, signed release |
| `ZoneStateProvider` | `snapshot()` adapter; `StaticZoneStateProvider` for tests and simulators |
| `OperatingContext` | optional standing site context (`authority_precedence`, `standing_rule`) sent with every goal; omitted from the payload when not set |
| `NavFindingCode`, `NavGateConfig` | Layer 1 hold reasons; pinned authority issuers and `max_status_age_s` |
| `NavGoalGate`, `NavGoalDecision` | Layer 1, then `RoboticsGate`, then the hash-chained journal |
| `GoalInterceptorCore` | pure-Python accept or reject for a native goal, with fake action interfaces in tests |
| `adapters/rclpy_nav2.py` | thin proxy action server and forwarder, `rclpy` imported lazily |

### Layer 1 (deterministic, below 2 ms, zero requests)

Every finding is a hold. The layer never allows anything; only a verified live ALLOW does.

- A route zone with no status, or a feed that reports `UNKNOWN`: missing.
- A reading older than `max_status_age_s` (default 5.0 s): stale.
- Feeds that disagree on the physical state of a zone: contradictory.
- A standing instruction lifted only by a release signed by a pinned authority
  (`Mapping[str, str]` of `kid` to Ed25519 public key hex, through ramen foundry's
  `Ed25519TokenVerifier`). The release binds `zone_id`, `state` and `seq`. A release whose
  `seq` is not newer than the instruction's `seq` is held. A restriction needs no signature to
  apply; a signature is required to lift it.
- A `goal_id` that was already decided. A fresh goal needs a fresh id; nothing is retried.

### Layer 2 (live semantic evaluation)

The resolved goal, route, standing instruction and any lower-priority directive go to
`RoboticsGate` as the `dispatch_navigation_goal` tool, through a gate policy (RFC 0005) on a
named bundle. AMR and mobile-navigation demos default to `ramen__amr_navigation_invariance`
(OSHA 29 C.F.R. §§ 1910.22/178, ISO 3691-4:2023, ANSI/ITSDF B56.5-2024), while
`nav_policy("ramen__industrial_iot_actuation_invariance")` remains supported as an explicit
override. Both `ramen__amr_navigation_invariance` and
`ramen__industrial_iot_actuation_invariance` are available on free BYOK Evaluation Access.
The payload carries only facts the local layer verified; a release token is
reduced to its issuer, `seq` and a digest. One evaluation per goal. Nothing runs inside a
controller loop, and the robot is stationary at the dispatch boundary. A late or failed
evaluation holds that goal only and does not latch the zone.

### Entry points

1. **Action goal interceptor.** A proxy action server exposes the action name clients already
   use (remapped). A goal is mapped to a `NavGoal`, decided, and forwarded to the real server
   only on `Outcome.RELEASED`. Cancel and feedback pass through. A hold aborts the goal and
   publishes the decision as JSON on a diagnostics topic.
2. **BehaviorTree precondition.** A `ramen_robotics/CheckDispatch` service for a BehaviorTree
   condition node. Open for a contributor; not part of this module's first version.

```python
class GoalMapper(Protocol):
    def to_nav_goal(self, native_goal: Any, goal_id: str) -> NavGoal: ...


class GoalForwarder(Protocol):
    def forward(self, goal_id: str, payload: Mapping[str, Any]) -> str: ...
```

MoveIt 2 goals keep the original mapping to `dispatch_manipulation` and remain open.

## Packaging

`rclpy` is not installed from PyPI. The adapter loads `rclpy` and `nav2_msgs` through
`importlib` only when it is constructed, so the base package imports and type-checks without
ROS 2. Everything except the adapter shell is plain Python and tested offline in CI on
Python 3.10 to 3.13. A container test for the adapter lives outside `testpaths`.

## Acceptance criteria

1. With fake action interfaces, a held goal never reaches the upstream server and a released
   goal is forwarded unchanged.
2. Missing, stale, contradictory and unverified-release status holds with zero requests.
3. Every hold publishes the decision (outcome, receipt id, reason) on a diagnostics topic.
4. Importing the module needs neither `rclpy` nor `nav2_msgs`.
5. Documentation shows the remapping for Nav2 `navigate_to_pose`.

## Open questions

- Which MoveIt 2 goal fields map to `dispatch_manipulation` payload fields.
- Whether the BehaviorTree.CPP plugin ships here or in a separate repository.
- Default navigation policy bundle (resolved): AMR and mobile-navigation demos default to
  `ramen__amr_navigation_invariance` (OSHA 29 C.F.R. §§ 1910.22/178, ISO 3691-4:2023,
  ANSI/ITSDF B56.5-2024); `nav_policy("ramen__industrial_iot_actuation_invariance")` and
  `--bundle-id ramen__industrial_iot_actuation_invariance` remain supported for backward
  compatibility. Both bundles are available on free BYOK Evaluation Access.

`ros2_bridge` can record local holds in the opt-in block candidate store through `RoboticsGate.record_local_block` (RFC 0006). The import paths it uses from `workcell_gate` are unchanged.

`OperatingContext` moves to `ramen_robotics.gate` so other modules can use it; `ros2_bridge` still exports it under the same name.
