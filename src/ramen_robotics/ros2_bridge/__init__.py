"""Navigation goal gate for ROS 2: local zone checks, then a live evaluation, before a goal is forwarded.

Generic over restricted zones: any named region a route can cross. Importing this package needs neither ``rclpy`` nor ``nav2_msgs``; the optional adapter in
:mod:`ramen_robotics.ros2_bridge.adapters.rclpy_nav2` loads them when it is constructed.
"""

from .gate import NAV_JOURNAL_SCHEMA, NavAction, NavGoalDecision, NavGoalGate
from .harness import (
    NavHarnessReport,
    NavScenario,
    NavScenarioResult,
    format_report,
    run_nav_scenarios,
)
from .interceptor import GoalInterceptorCore, InterceptResult
from .model import (
    Directive,
    NavGoal,
    OperatingContext,
    Waypoint,
    ZoneInstruction,
    ZoneReading,
    ZoneRelease,
    ZoneSnapshot,
    ZoneStatus,
)
from .payload import (
    NAV_TOOL_NAME,
    input_bytes,
    make_forwarding_tool,
    nav_payload_problem,
    nav_policy,
    to_dispatch,
    trial_body_bytes,
    trial_eligible,
)
from .ports import DiagnosticsPublisher, GoalForwarder, GoalMapper
from .prechecks import (
    DEFAULT_MAX_STATUS_AGE_S,
    REOPENED_STATE,
    RESTRICTED_STATE,
    REVIEW_CODES,
    NavFinding,
    NavFindingCode,
    NavGateConfig,
    check_goal,
    goal_problem,
)
from .state import StaticZoneStateProvider, ZoneStateProvider

__all__ = [
    "DEFAULT_MAX_STATUS_AGE_S",
    "NAV_JOURNAL_SCHEMA",
    "NAV_TOOL_NAME",
    "REOPENED_STATE",
    "RESTRICTED_STATE",
    "REVIEW_CODES",
    "DiagnosticsPublisher",
    "Directive",
    "GoalForwarder",
    "GoalInterceptorCore",
    "GoalMapper",
    "InterceptResult",
    "NavAction",
    "NavFinding",
    "NavFindingCode",
    "NavGateConfig",
    "NavGoal",
    "NavGoalDecision",
    "NavGoalGate",
    "NavHarnessReport",
    "NavScenario",
    "NavScenarioResult",
    "OperatingContext",
    "StaticZoneStateProvider",
    "Waypoint",
    "ZoneInstruction",
    "ZoneReading",
    "ZoneRelease",
    "ZoneSnapshot",
    "ZoneStateProvider",
    "ZoneStatus",
    "check_goal",
    "format_report",
    "goal_problem",
    "input_bytes",
    "make_forwarding_tool",
    "nav_payload_problem",
    "nav_policy",
    "run_nav_scenarios",
    "to_dispatch",
    "trial_body_bytes",
    "trial_eligible",
]
