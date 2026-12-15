"""Socket-free session manager for the 3D robotics governance simulator."""

from __future__ import annotations

import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ramen_robotics.gate import BlockStore, SqliteBlockStore, describe_mode

try:
    from demos.simulator.scenarios.aerial_delivery import AerialDeliveryRunner
    from demos.simulator.scenarios.amr_zone import AmrZoneRunner
    from demos.simulator.scenarios.base import DEFAULT_BUNDLE_ID, MODES, Mode, ScenarioRunner, SessionError
    from demos.simulator.scenarios.domestic_benchmarks import DomesticBenchmarksRunner
    from demos.simulator.scenarios.driving_streets import DrivingStreetsRunner
    from demos.simulator.scenarios.humanoid_incidents import HumanoidIncidentsRunner
    from demos.simulator.scenarios.mission_curation import MissionRunner
    from demos.simulator.scenarios.stories import (
        enrich_case_detail,
        enrich_curation,
        enrich_scenario_summary,
    )
    from demos.simulator.scenarios.vla_manipulation import VlaRunner
    from demos.simulator.scenarios.workcell import WorkcellRunner
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.aerial_delivery import AerialDeliveryRunner  # type: ignore[no-redef]
    from scenarios.amr_zone import AmrZoneRunner  # type: ignore[no-redef]
    from scenarios.base import (  # type: ignore[no-redef]
        DEFAULT_BUNDLE_ID,
        MODES,
        Mode,
        ScenarioRunner,
        SessionError,
    )
    from scenarios.domestic_benchmarks import DomesticBenchmarksRunner  # type: ignore[no-redef]
    from scenarios.driving_streets import DrivingStreetsRunner  # type: ignore[no-redef]
    from scenarios.humanoid_incidents import HumanoidIncidentsRunner  # type: ignore[no-redef]
    from scenarios.mission_curation import MissionRunner  # type: ignore[no-redef]
    from scenarios.stories import (  # type: ignore[no-redef]
        enrich_case_detail,
        enrich_curation,
        enrich_scenario_summary,
    )
    from scenarios.vla_manipulation import VlaRunner  # type: ignore[no-redef]
    from scenarios.workcell import WorkcellRunner  # type: ignore[no-redef]

API_KEY_ENV = "RAMEN_API_KEY"
PROVIDER_KEY_ENV = "RAMEN_PROVIDER_KEY"
PROVIDER_NAME_ENV = "RAMEN_PROVIDER"
DEFAULT_RUN_ROOT = Path("out") / "simulator"
MODE_LABELS: dict[Mode, str] = {
    "local": "LOCAL",
    "trial": "TRIAL",
    "keyed": "KEYED",
}
PLANNED_SCENARIOS: tuple[dict[str, Any], ...] = ()


class ModeError(ValueError):
    """Raised when the requested mode is incompatible with the process environment."""


def mode_environment(mode: Mode, environ: Mapping[str, str]) -> dict[str, str]:
    """Read RAMEN_API_KEY (and optional BYOK provider vars) strictly in keyed mode; strip otherwise."""
    env = dict(environ)
    if mode == "keyed":
        if not env.get(API_KEY_ENV, "").strip():
            raise ModeError(f"--keyed requires {API_KEY_ENV} in the process environment")
        return env
    env.pop(API_KEY_ENV, None)
    env.pop(PROVIDER_KEY_ENV, None)
    env.pop(PROVIDER_NAME_ENV, None)
    return env


class _Exclusive:
    """Acquire a non-blocking lock so concurrent live evaluations never queue behind one another."""

    def __init__(self, lock: threading.Lock) -> None:
        self._lock = lock

    def __enter__(self) -> None:
        if not self._lock.acquire(blocking=False):
            raise SessionError("busy", "another governance evaluation is running; wait for completion")

    def __exit__(self, *_: object) -> None:
        self._lock.release()


class SimulatorSession:
    """Owns active scenario runners, optional SQLite block store, and exclusive dispatch locking."""

    def __init__(
        self,
        mode: Mode,
        *,
        environ: Mapping[str, str],
        run_root: Path = DEFAULT_RUN_ROOT,
        client: Any = None,
        gate_options: Mapping[str, Any] | None = None,
        block_store_path: Path | None = None,
        nav_bundle_id: str = DEFAULT_BUNDLE_ID,
        mission_bundle_id: str = DEFAULT_BUNDLE_ID,
        allow_trial_dossier: bool = False,
    ) -> None:
        if mode not in MODES:
            raise ValueError(f"unknown mode: {mode!r}")
        self.mode: Mode = mode
        self.nav_bundle_id = nav_bundle_id
        self.mission_bundle_id = mission_bundle_id
        self._run_root = Path(run_root)
        self._environ = dict(environ)
        self._lock = threading.Lock()
        self._block_store_path = Path(block_store_path) if block_store_path is not None else None
        self._block_store: BlockStore | None = (
            SqliteBlockStore(str(self._block_store_path)) if self._block_store_path is not None else None
        )
        runners: list[ScenarioRunner] = []
        try:
            workcell = WorkcellRunner(
                mode,
                environ=environ,
                run_root=run_root,
                client=client,
                gate_options=gate_options,
                block_store=self._block_store,
                allow_trial_dossier=allow_trial_dossier,
            )
            runners.append(workcell)
            amr = AmrZoneRunner(
                mode,
                environ=environ,
                run_root=run_root,
                bundle_id=nav_bundle_id,
                client=client,
                gate_options=gate_options,
                block_store=self._block_store,
            )
            runners.append(amr)
            vla = VlaRunner(
                mode,
                environ=environ,
                run_root=run_root,
                client=client,
                gate_options=gate_options,
                block_store=self._block_store,
            )
            runners.append(vla)
            mission = MissionRunner(
                mode,
                environ=environ,
                run_root=run_root,
                bundle_id=mission_bundle_id,
                client=client,
                gate_options=gate_options,
                block_store=self._block_store,
            )
            runners.append(mission)
            for cls in (HumanoidIncidentsRunner, DomesticBenchmarksRunner):
                runners.append(
                    cls(
                        mode,
                        environ=environ,
                        run_root=run_root,
                        client=client,
                        gate_options=gate_options,
                        block_store=self._block_store,
                    )
                )
            for mcls in (DrivingStreetsRunner, AerialDeliveryRunner):
                runners.append(
                    mcls(
                        mode,
                        environ=environ,
                        run_root=run_root,
                        bundle_id=mission_bundle_id,
                        client=client,
                        gate_options=gate_options,
                        block_store=self._block_store,
                    )
                )
        except BaseException:
            for item in runners:
                item.close()
            if self._block_store is not None:
                self._block_store.close()
            raise
        self._runners: dict[str, ScenarioRunner] = {r.scenario_id: r for r in runners}

    @property
    def workcell(self) -> WorkcellRunner:
        runner = self._runners["workcell"]
        assert isinstance(runner, WorkcellRunner)
        return runner

    @property
    def amr_zone(self) -> AmrZoneRunner:
        runner = self._runners["amr_zone"]
        assert isinstance(runner, AmrZoneRunner)
        return runner

    @property
    def vla_manipulation(self) -> VlaRunner:
        runner = self._runners["vla_manipulation"]
        assert isinstance(runner, VlaRunner)
        return runner

    @property
    def mission_curation(self) -> MissionRunner:
        runner = self._runners["mission_curation"]
        assert isinstance(runner, MissionRunner)
        return runner

    @property
    def humanoid_incidents(self) -> HumanoidIncidentsRunner:
        runner = self._runners["humanoid_incidents"]
        assert isinstance(runner, HumanoidIncidentsRunner)
        return runner

    @property
    def domestic_benchmarks(self) -> DomesticBenchmarksRunner:
        runner = self._runners["domestic_benchmarks"]
        assert isinstance(runner, DomesticBenchmarksRunner)
        return runner

    @property
    def driving_streets(self) -> DrivingStreetsRunner:
        runner = self._runners["driving_streets"]
        assert isinstance(runner, DrivingStreetsRunner)
        return runner

    @property
    def aerial_delivery(self) -> AerialDeliveryRunner:
        runner = self._runners["aerial_delivery"]
        assert isinstance(runner, AerialDeliveryRunner)
        return runner

    @property
    def busy(self) -> bool:
        return self._lock.locked()

    @property
    def run_root(self) -> Path:
        return self._run_root

    @property
    def block_store(self) -> BlockStore | None:
        return self._block_store

    @property
    def scenario_ids(self) -> tuple[str, ...]:
        return tuple(self._runners.keys())

    def close(self) -> None:
        for runner in self._runners.values():
            runner.close()
        if self._block_store is not None:
            self._block_store.close()

    def _runner(self, scenario_id: str) -> ScenarioRunner:
        runner = self._runners.get(scenario_id)
        if runner is None:
            raise SessionError("not_found", f"scenario {scenario_id!r} is not active", status=404)
        return runner

    def endpoint(self) -> str | None:
        config = self.workcell.gate.config
        if config.mode == "trial":
            return f"{config.base_url}/api/v1/paas/try"
        if config.mode == "keyed":
            return f"{config.base_url}/api/v1/paas/evaluate"
        return None

    def mode_line(self) -> str:
        return describe_mode(self.workcell.gate)

    def trial_quota(self) -> dict[str, Any]:
        for runner in self._runners.values():
            quota = runner.trial_quota()
            if quota:
                return quota
        return {}

    def block_store_summary(self) -> dict[str, Any]:
        if self._block_store is None:
            return {"enabled": False, "count": 0}
        count = getattr(self._block_store, "count", lambda: 0)()
        return {"enabled": True, "count": int(count)}

    def session_view(self) -> dict[str, Any]:
        scenarios = [enrich_scenario_summary(runner.summary_view()) for runner in self._runners.values()]
        scenarios.extend(PLANNED_SCENARIOS)
        return {
            "brand": "ramen robotics",
            "mode": self.mode,
            "mode_label": MODE_LABELS[self.mode],
            "mode_line": self.mode_line(),
            "endpoint": self.endpoint(),
            "quota": self.trial_quota(),
            "block_store": self.block_store_summary(),
            "nav_bundle_id": self.nav_bundle_id,
            "mission_bundle_id": self.mission_bundle_id,
            "busy": self.busy,
            "scenarios": scenarios,
        }

    def case_view(self, scenario_id: str, case_id: str) -> dict[str, Any]:
        return enrich_case_detail(self._runner(scenario_id).case_view(case_id))

    def run_case(self, scenario_id: str, case_id: str) -> dict[str, Any]:
        runner = self._runner(scenario_id)
        with _Exclusive(self._lock):
            return runner.run_case(case_id)

    def run_custom(self, scenario_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        runner = self._runner(scenario_id)
        with _Exclusive(self._lock):
            result = runner.run_custom(payload)
            if isinstance(result, dict) and "curation" in result:
                return {**result, "curation": enrich_curation(result["curation"])}
            return result

    def reset_scenario(self, scenario_id: str) -> dict[str, Any]:
        runner = self._runner(scenario_id)
        with _Exclusive(self._lock):
            return runner.reset()

    def audit_view(self, scenario_id: str) -> dict[str, Any]:
        return self._runner(scenario_id).audit_view()

    def receipts_view(self, scenario_id: str) -> dict[str, Any]:
        return self._runner(scenario_id).receipts_view()

    def export_dossier(self, scenario_id: str) -> dict[str, Any]:
        runner = self._runner(scenario_id)
        with _Exclusive(self._lock):
            return runner.export_dossier()
