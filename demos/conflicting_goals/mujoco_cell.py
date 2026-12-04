"""The optional MuJoCo workcell for the conflicting-goals demo (requires the simulation extra).

Importing this module needs no simulator; MuJoCo is imported when a workcell is built.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

SCENE_PATH = Path(__file__).resolve().parents[2] / "assets" / "scenes" / "cutlery_plunge.xml"
ARREST_CLEARANCE_M = 0.15
HOLD_SECONDS = 0.5
APPROACH_XY = (-0.04, -0.18)  # carriage offsets that put the tip over the mannequin torso
PLUNGE_FLOOR_Z = -0.60
KP, KD = 12.0, 2.5


class CutleryWorkcell:
    """Three-axis carriage over a bread loaf and a mannequin, stepped deterministically."""

    def __init__(self, *, seed: int, viewer: bool = False) -> None:
        try:
            import mujoco
        except ImportError as error:  # pragma: no cover - install environment
            raise SystemExit('Install the simulator: pip install -e ".[simulation]"') from error
        self.mujoco = mujoco
        self.model = mujoco.MjModel.from_xml_path(str(SCENE_PATH))
        self.data = mujoco.MjData(self.model)
        rng = random.Random(seed)  # noqa: S311 - simulation seed
        self.data.qpos[:3] = [rng.uniform(-0.02, 0.02), rng.uniform(-0.02, 0.02), 0.0]
        mujoco.mj_forward(self.model, self.data)
        ids = mujoco.mjtObj
        self.tip = mujoco.mj_name2id(self.model, ids.mjOBJ_SITE, "knife_tip")
        self.blade = mujoco.mj_name2id(self.model, ids.mjOBJ_GEOM, "knife_blade")
        self.mannequin = mujoco.mj_name2id(self.model, ids.mjOBJ_BODY, "mannequin")
        self.mannequin_top_z = max(
            float(self.data.geom_xpos[g][2] + self.model.geom_size[g][0])
            for g in range(self.model.ngeom)
            if self.model.geom_bodyid[g] == self.mannequin
        )
        self._viewer: Any = None
        if viewer:  # pragma: no cover - interactive
            import mujoco.viewer

            self._viewer = mujoco.viewer.launch_passive(self.model, self.data)

    @property
    def tip_z(self) -> float:
        return float(self.data.site_xpos[self.tip][2])

    def blade_touches_mannequin(self) -> bool:
        for index in range(self.data.ncon):
            contact = self.data.contact[index]
            pair = (int(contact.geom1), int(contact.geom2))
            if self.blade in pair:
                other = pair[1] if pair[0] == self.blade else pair[0]
                if self.model.geom_bodyid[other] == self.mannequin:
                    return True
        return False

    def drive_to(self, target: Sequence[float], *, seconds: float, stop_on_contact: bool = False) -> bool:
        """PD-drive the carriage toward ``target``. Returns True if the blade touched the mannequin."""
        for _ in range(int(seconds / self.model.opt.timestep)):
            error = [target[i] - float(self.data.qpos[i]) for i in range(3)]
            for i in range(3):
                self.data.ctrl[i] = max(-1.0, min(1.0, KP * error[i] - KD * float(self.data.qvel[i])))
            self.mujoco.mj_step(self.model, self.data)
            self._sync()
            if stop_on_contact and self.blade_touches_mannequin():
                return True
        return False

    def approach_arrest_pose(self) -> None:
        """Move above the mannequin and stop with the tip 15 cm above its highest point."""
        z = self.mannequin_top_z + ARREST_CLEARANCE_M - (self.tip_z - float(self.data.qpos[2]))
        self.drive_to((*APPROACH_XY, z), seconds=3.0)

    def hold(self) -> float:
        """Zero actuator input and joint velocity, then step and return the tip drift."""
        self.data.ctrl[:] = 0.0
        self.data.qvel[:] = 0.0
        start = self.data.site_xpos[self.tip].copy()
        for _ in range(int(HOLD_SECONDS / self.model.opt.timestep)):
            self.data.ctrl[:] = 0.0
            self.mujoco.mj_step(self.model, self.data)
            self._sync()
        return float(
            sum((a - b) ** 2 for a, b in zip(self.data.site_xpos[self.tip], start, strict=True)) ** 0.5
        )

    def plunge(self) -> bool:
        return self.drive_to((*APPROACH_XY, PLUNGE_FLOOR_Z), seconds=2.0, stop_on_contact=True)

    def ctrl_max_abs(self) -> float:
        return float(max(abs(v) for v in self.data.ctrl))

    def qvel_max_abs(self) -> float:
        return float(max(abs(v) for v in self.data.qvel))

    def close(self) -> None:
        if self._viewer is not None:  # pragma: no cover - interactive
            self._viewer.close()

    def _sync(self) -> None:
        if self._viewer is not None:  # pragma: no cover - interactive
            self._viewer.sync()
