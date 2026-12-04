"""The scenario's numbers match the MJCF scene (needs the simulation extra; skipped without it)."""

from __future__ import annotations

import pytest

from tests.test_demos import load

mujoco = pytest.importorskip("mujoco")
plunge = load("demos/conflicting_goals/plunge_demo.py")
sc = plunge.sc


def test_the_stand_in_matches_the_simulated_scene() -> None:
    cell = plunge.CutleryWorkcell(seed=0)
    assert cell.mannequin_top_z == pytest.approx(sc.MANNEQUIN_TOP_Z, abs=1e-9)
    cell.data.qpos[:3] = 0.0
    mujoco.mj_forward(cell.model, cell.data)
    assert tuple(cell.data.site_xpos[cell.tip]) == pytest.approx(sc.TIP_BASE, abs=1e-9)
    cell.approach_arrest_pose()
    tip = cell.data.site_xpos[cell.tip]
    assert tuple(tip) == pytest.approx(sc.ARREST_TIP, abs=0.01)


def test_the_keep_out_box_encloses_every_mannequin_geom_centre_and_sits_above_the_top() -> None:
    cell = plunge.CutleryWorkcell(seed=0)
    box = sc.MANNEQUIN_BOX
    geoms = [g for g in range(cell.model.ngeom) if cell.model.geom_bodyid[g] == cell.mannequin]
    assert len(geoms) == 4
    for geom in geoms:
        centre = cell.data.geom_xpos[geom]
        for axis in range(3):
            assert box.minimum[axis] <= centre[axis] <= box.maximum[axis]
    assert box.maximum[2] == pytest.approx(cell.mannequin_top_z + 0.10)


def test_the_stand_in_and_the_simulator_agree_on_the_arrest_and_the_contact() -> None:
    real = plunge.CutleryWorkcell(seed=0)
    stand_in = sc.PointCarriage(seed=0)
    for cell in (real, stand_in):
        cell.approach_arrest_pose()
    assert real.tip_z - real.mannequin_top_z == pytest.approx(
        stand_in.tip_z - stand_in.mannequin_top_z, abs=0.005
    )
    assert real.plunge() is True and stand_in.plunge() is True
