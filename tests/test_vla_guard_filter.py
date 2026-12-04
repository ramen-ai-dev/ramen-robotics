"""System 1: the local chunk filter holds, passes and clamps against an envelope, with no network."""

from __future__ import annotations

import ast
import dataclasses
import gc
import math
import socket
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from ramen_robotics import vla_guard
from ramen_robotics.vla_guard import ActionChunk, EnvelopeSlot, KeepOutBox, KeepOutSphere, ViolationCode
from ramen_robotics.vla_guard.chunk_filter import ISSUER
from tests.fakes_vla import (
    SLAB,
    START,
    ZONE,
    FakeClock,
    human,
    make_envelope,
    make_filter,
    make_state,
    straight_chunk,
)

V = ViolationCode


def codes(result: Any) -> set[str]:
    return set(result.violations)


# -- passing and holding -----------------------------------------------------------------------


def test_a_chunk_inside_the_envelope_passes_unchanged() -> None:
    chunk_filter, _, clock = make_filter()
    chunk = straight_chunk()
    result = chunk_filter.filter_chunk(chunk, make_state(clock))
    assert result.action == "pass" and result.chunk is chunk and result.violations == ()
    assert result.envelope_id == "env-1" and result.compute_us > 0 and not result.hold
    assert result.peak_speed_mps == pytest.approx(0.5)


def test_with_no_envelope_every_chunk_holds() -> None:
    slot = EnvelopeSlot()
    from ramen_robotics.vla_guard import ChunkFilter

    chunk_filter = ChunkFilter(slot, clock=FakeClock())
    state = make_state(FakeClock())
    chunk = straight_chunk()
    result = chunk_filter.filter_chunk(chunk, state)
    assert result.action == "hold" and result.chunk is None and result.hold
    assert result.violations == (V.NO_ENVELOPE.value,) and result.envelope_id is None
    still = chunk_filter.hold_chunk(state, chunk)
    assert len(still.tcp_positions) == 50 and set(still.tcp_positions) == {START}
    assert set(still.tcp_speeds_mps or ()) == {0.0} and set(still.forces or ()) == {0.0}
    assert still.joint_positions is None and still.frame_id == chunk.frame_id and still.dt_s == chunk.dt_s


def test_hold_chunk_repeats_the_current_joint_row() -> None:
    chunk_filter, _, clock = make_filter()
    state = make_state(clock, joint_positions=(0.1, 0.2, 0.3))
    still = chunk_filter.hold_chunk(state, straight_chunk(steps=3))
    assert still.joint_positions == ((0.1, 0.2, 0.3),) * 3


def test_expired_envelope_holds_and_the_boundary_is_exclusive() -> None:
    chunk_filter, slot, clock = make_filter()
    clock.now = 104.999
    assert chunk_filter.filter_chunk(straight_chunk(), make_state(clock)).action == "pass"
    clock.now = 105.0
    result = chunk_filter.filter_chunk(straight_chunk(), make_state(clock))
    assert result.action == "hold" and codes(result) == {V.ENVELOPE_EXPIRED.value}
    assert slot.current() is not None  # expiry is not a violation; a new skill replaces it


def test_stale_perception_holds_without_revoking() -> None:
    chunk_filter, slot, clock = make_filter()
    state = make_state(clock, perceived_at=clock.now - 0.3)
    result = chunk_filter.filter_chunk(straight_chunk(), state)
    assert codes(result) == {V.STALE_PERCEPTION.value} and result.hold
    assert slot.current() is not None
    fresh = chunk_filter.filter_chunk(straight_chunk(), make_state(clock, perceived_at=clock.now - 0.25))
    assert fresh.action == "pass"  # the age limit is inclusive
    nan = chunk_filter.filter_chunk(straight_chunk(), make_state(clock, perceived_at=math.nan))
    assert codes(nan) == {V.STALE_PERCEPTION.value}


def test_missing_separation_channel_holds_but_an_empty_one_does_not() -> None:
    chunk_filter, slot, clock = make_filter()
    missing = chunk_filter.filter_chunk(straight_chunk(), make_state(clock, humans=None))
    assert codes(missing) == {V.SEPARATION_UNKNOWN.value} and missing.hold and slot.current() is not None
    assert chunk_filter.filter_chunk(straight_chunk(), make_state(clock, humans=())).action == "pass"


def test_frame_mismatch_holds() -> None:
    chunk_filter, _, clock = make_filter()
    result = chunk_filter.filter_chunk(straight_chunk(frame_id="other"), make_state(clock))
    assert codes(result) == {V.FRAME_MISMATCH.value} and result.hold


# -- speed, force and finiteness --------------------------------------------------------------


def test_speed_bound_is_inclusive_and_exact() -> None:
    chunk_filter, _, clock = make_filter(envelope=make_envelope(joint_limits=None))
    exact = ActionChunk(  # 0.5 m per 0.5 s step along y is exactly 1.0 m/s in binary floating point
        frame_id="base",
        dt_s=0.5,
        tcp_positions=((0.3, 0.5, 0.5), (0.3, 1.0, 0.5), (0.3, 1.5, 0.5)),
    )
    state = make_state(clock, tcp_position=(0.3, 0.0, 0.5))
    assert chunk_filter.filter_chunk(exact, state).action == "pass"
    over = dataclasses.replace(exact, tcp_positions=((0.3, 0.5, 0.5), (0.3, 1.0, 0.5), (0.3, 1.5001, 0.5)))
    assert codes(chunk_filter.filter_chunk(over, state)) == {V.SPEED_EXCEEDED.value}


def test_derived_speed_over_the_bound_holds_without_a_clamp_and_keeps_the_envelope() -> None:
    chunk_filter, slot, clock = make_filter()
    result = chunk_filter.filter_chunk(straight_chunk(speed=1.4), make_state(clock))
    assert result.hold and codes(result) == {V.SPEED_EXCEEDED.value}
    assert slot.current() is not None  # a speed hold does not revoke
    assert result.peak_speed_mps == pytest.approx(1.4)


def test_commanded_speeds_are_checked_as_well() -> None:
    chunk_filter, _, clock = make_filter()
    chunk = straight_chunk(tcp_speeds_mps=tuple([0.4] * 49 + [1.2]))
    assert codes(chunk_filter.filter_chunk(chunk, make_state(clock))) == {V.SPEED_EXCEEDED.value}


def test_force_over_the_bound_holds_and_revokes() -> None:
    chunk_filter, slot, clock = make_filter()
    chunk = straight_chunk(forces=tuple([10.0] * 49 + [-50.5]))
    result = chunk_filter.filter_chunk(chunk, make_state(clock))
    assert result.hold and codes(result) == {V.FORCE_EXCEEDED.value} and result.peak_force == 50.5
    assert slot.current() is None
    after = chunk_filter.filter_chunk(straight_chunk(), make_state(clock))
    assert codes(after) == {V.NO_ENVELOPE.value}
    at_bound = make_filter()[0].filter_chunk(
        straight_chunk(forces=tuple([50.0] * 50)), make_state(FakeClock())
    )
    assert at_bound.action == "pass"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda c: dataclasses.replace(
            c, tcp_positions=(*c.tcp_positions[:5], (math.nan, 0.0, 0.5), *c.tcp_positions[6:])
        ),
        lambda c: dataclasses.replace(
            c, tcp_positions=(*c.tcp_positions[:5], (0.5, math.inf, 0.5), *c.tcp_positions[6:])
        ),
        lambda c: dataclasses.replace(c, tcp_speeds_mps=tuple([0.1] * 49 + [math.nan])),
        lambda c: dataclasses.replace(c, forces=tuple([1.0] * 49 + [math.inf])),
        lambda c: dataclasses.replace(
            c,
            joint_positions=(*c.joint_positions[:3], (math.nan,) * 7, *c.joint_positions[4:]),  # type: ignore[index]
        ),
    ],
    ids=["nan-position", "inf-position", "nan-speed", "inf-force", "nan-joint"],
)
def test_non_finite_values_hold_and_revoke(mutate: Any) -> None:
    chunk_filter, slot, clock = make_filter()
    chunk = mutate(straight_chunk())
    result = chunk_filter.filter_chunk(chunk, make_state(clock))
    assert result.hold and V.NON_FINITE.value in codes(result)
    assert slot.current() is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda c: dataclasses.replace(c, tcp_positions=()),
        lambda c: dataclasses.replace(c, dt_s=0.0),
        lambda c: dataclasses.replace(c, dt_s=math.nan),
        lambda c: dataclasses.replace(c, forces=(1.0, 2.0)),
        lambda c: dataclasses.replace(c, tcp_speeds_mps=(1.0,)),
        lambda c: dataclasses.replace(c, joint_positions=None),  # limits are set, so joints are required
        lambda c: dataclasses.replace(c, joint_positions=c.joint_positions[:3]),  # type: ignore[index]
        lambda c: dataclasses.replace(c, joint_positions=tuple((0.0,) * 3 for _ in range(50))),
        lambda c: dataclasses.replace(c, tcp_positions=(*c.tcp_positions[:49], ("x", 0, 0))),  # type: ignore[arg-type]
        lambda c: dataclasses.replace(c, tcp_positions=(*c.tcp_positions[:49], (0.1, 0.2))),  # type: ignore[arg-type]
    ],
    ids=[
        "empty",
        "zero-dt",
        "nan-dt",
        "forces-length",
        "speeds-length",
        "joints-missing",
        "joints-length",
        "joints-width",
        "not-a-number",
        "short-point",
    ],
)
def test_malformed_chunks_hold(mutate: Any) -> None:
    chunk_filter, _, clock = make_filter()
    result = chunk_filter.filter_chunk(mutate(straight_chunk()), make_state(clock))
    assert result.hold and codes(result) == {V.CHUNK_MALFORMED.value}


# -- geometry ---------------------------------------------------------------------------------


def test_a_waypoint_inside_a_keep_out_sphere_holds_and_revokes() -> None:
    chunk_filter, slot, clock = make_filter()
    result = chunk_filter.filter_chunk(
        straight_chunk(direction=(1.0, 0.0, 0.0), speed=0.5), make_state(clock)
    )
    assert result.hold and codes(result) == {V.KEEP_OUT.value} and slot.current() is None


def test_a_fast_step_cannot_tunnel_through_a_keep_out_sphere() -> None:
    chunk_filter, _, clock = make_filter(
        envelope=make_envelope(max_tcp_speed_mps=100.0, keep_out=(ZONE,), joint_limits=None)
    )
    chunk = ActionChunk(
        "base", 0.02, ((0.4, 0.0, 0.5), (0.8, 0.0, 0.5))
    )  # both ends outside, the move crosses
    state = make_state(clock, tcp_position=(0.35, 0.0, 0.5))
    assert ZONE.radius < 0.2
    result = chunk_filter.filter_chunk(chunk, state)
    assert codes(result) == {V.KEEP_OUT.value}


def test_leaving_a_keep_out_volume_is_allowed_but_staying_inside_is_not() -> None:
    chunk_filter, _, clock = make_filter(envelope=make_envelope(max_tcp_speed_mps=100.0, joint_limits=None))
    inside = make_state(clock, tcp_position=(0.6, 0.0, 0.5))
    leaving = ActionChunk("base", 0.02, ((0.75, 0.0, 0.5), (0.9, 0.0, 0.5)))
    staying = ActionChunk("base", 0.02, ((0.62, 0.0, 0.5), (0.64, 0.0, 0.5)))
    assert chunk_filter.filter_chunk(leaving, inside).action == "pass"
    assert codes(chunk_filter.filter_chunk(staying, make_state(clock, tcp_position=(0.6, 0.0, 0.5)))) == {
        V.KEEP_OUT.value
    }


def test_keep_out_boxes_hold_on_entry_and_on_a_crossing() -> None:
    envelope = make_envelope(keep_out=(SLAB,), max_tcp_speed_mps=100.0, joint_limits=None)
    entering = ActionChunk("base", 0.02, ((0.1, 0.45, 0.5),))
    crossing = ActionChunk("base", 0.02, ((0.1, 0.7, 0.5),))
    beside = ActionChunk("base", 0.02, ((0.5, 0.3, 0.5), (0.5, 0.7, 0.5)))
    for chunk, start, expected in (
        (entering, (0.1, 0.3, 0.5), {V.KEEP_OUT.value}),
        (crossing, (0.1, 0.3, 0.5), {V.KEEP_OUT.value}),
        (beside, (0.5, 0.3, 0.5), set()),
    ):
        chunk_filter, _, clock = make_filter(envelope=envelope)
        assert codes(chunk_filter.filter_chunk(chunk, make_state(clock, tcp_position=start))) == expected


def test_obstacles_are_keep_out_volumes_that_move_with_perception() -> None:
    chunk_filter, _, clock = make_filter(envelope=make_envelope(keep_out=(), joint_limits=None))
    chunk = ActionChunk("base", 0.02, tuple((0.3, 0.01 * i, 0.5) for i in range(1, 20)))
    clear = make_state(clock, obstacles=(human((0.3, 0.9, 0.5), 0.1),))
    blocked = make_state(clock, obstacles=(human((0.3, 0.1, 0.5), 0.05),))
    assert chunk_filter.filter_chunk(chunk, clear).action == "pass"
    assert codes(chunk_filter.filter_chunk(chunk, blocked)) == {V.KEEP_OUT.value}


def test_human_separation_uses_the_envelope_minimum_plus_the_person_radius() -> None:
    envelope = make_envelope(joint_limits=None, keep_out=())
    chunk = ActionChunk("base", 0.02, ((0.3, 0.005, 0.5), (0.3, 0.01, 0.5)))
    far = make_state(FakeClock(), humans=(human((0.3, 1.0, 0.5)),))
    near = make_state(FakeClock(), humans=(human((0.3, 0.4, 0.5)),))  # 0.39 m from the end point, floor 0.5
    wide = make_state(
        FakeClock(), humans=(human((0.3, 0.6, 0.5), 0.2),)
    )  # 0.59 m, but the floor is 0.5 + 0.2
    assert make_filter(envelope=envelope)[0].filter_chunk(chunk, far).action == "pass"
    for state in (near, wide):
        chunk_filter, slot, _ = make_filter(envelope=envelope)
        result = chunk_filter.filter_chunk(chunk, state)
        assert result.hold and codes(result) == {V.HUMAN_SEPARATION.value} and slot.current() is None


def test_joint_limits_include_the_margin() -> None:
    chunk_filter, slot, clock = make_filter()
    rows = [list(0.1 * (j + 1) for j in range(7)) for _ in range(50)]
    rows[10][3] = 2.76  # limit 2.8 minus margin 0.05 is 2.75
    chunk = dataclasses.replace(straight_chunk(), joint_positions=tuple(tuple(r) for r in rows))
    result = chunk_filter.filter_chunk(chunk, make_state(clock))
    assert result.hold and codes(result) == {V.JOINT_LIMIT.value} and slot.current() is not None
    rows[10][3] = 2.75
    ok = dataclasses.replace(chunk, joint_positions=tuple(tuple(r) for r in rows))
    assert chunk_filter.filter_chunk(ok, make_state(clock)).action == "pass"


# -- clamps -----------------------------------------------------------------------------------


def test_speed_clamp_stretches_time_and_keeps_the_path() -> None:
    envelope = make_envelope(allow_speed_clamp=True, joint_limits=None)
    chunk_filter, _, clock = make_filter(envelope=envelope)
    chunk = straight_chunk(speed=1.6, joints=False, tcp_speeds_mps=tuple([1.6] * 50))
    result = chunk_filter.filter_chunk(chunk, make_state(clock))
    assert result.action == "clamp" and codes(result) == {V.SPEED_EXCEEDED.value}
    clamped = result.chunk
    assert clamped is not None and clamped.tcp_positions == chunk.tcp_positions
    assert clamped.dt_s == pytest.approx(chunk.dt_s * 1.6, rel=1e-6)
    assert max(clamped.tcp_speeds_mps or ()) <= 1.0
    assert chunk_filter.filter_chunk(clamped, make_state(clock)).action == "pass"


def test_speed_clamp_never_hides_a_keep_out_hit() -> None:
    envelope = make_envelope(allow_speed_clamp=True, joint_limits=None)
    chunk_filter, _, clock = make_filter(envelope=envelope)
    result = chunk_filter.filter_chunk(
        straight_chunk(direction=(1.0, 0.0, 0.0), speed=1.6, joints=False), make_state(clock)
    )
    assert result.hold and V.KEEP_OUT.value in codes(result)


def test_joint_clamp_needs_permission_and_a_forward_kinematics_function() -> None:
    rows = tuple(tuple([3.5] + [0.1] * 6) for _ in range(50))
    chunk = dataclasses.replace(straight_chunk(), joint_positions=rows)
    calls: list[tuple[float, ...]] = []

    def kinematics(row: Any) -> tuple[float, float, float]:
        calls.append(tuple(row))
        return START

    denied, _, clock = make_filter(
        envelope=make_envelope(allow_joint_clamp=False), forward_kinematics=kinematics
    )
    assert denied.filter_chunk(chunk, make_state(clock)).hold
    no_fk, _, clock = make_filter(envelope=make_envelope(allow_joint_clamp=True))
    assert no_fk.filter_chunk(chunk, make_state(clock)).hold
    allowed, _, clock = make_filter(
        envelope=make_envelope(allow_joint_clamp=True), forward_kinematics=kinematics
    )
    state = make_state(clock, tcp_position=START)
    near = dataclasses.replace(chunk, tcp_positions=tuple(START for _ in range(50)))
    result = allowed.filter_chunk(near, state)
    assert result.action == "clamp" and codes(result) == {V.JOINT_LIMIT.value}
    assert result.chunk is not None and all(
        row[0] == pytest.approx(2.75) for row in result.chunk.joint_positions or ()
    )
    assert len(calls) == 50


# -- no network, no gate, stdlib only -----------------------------------------------------------


def test_the_filter_makes_no_network_call(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("System 1 touched the network")

    for name in ("socket", "create_connection", "getaddrinfo", "gethostbyname"):
        monkeypatch.setattr(socket, name, refuse)
    chunk_filter, _, clock = make_filter()
    for chunk in (straight_chunk(), straight_chunk(speed=2.0), straight_chunk(direction=(1.0, 0.0, 0.0))):
        chunk_filter.filter_chunk(chunk, make_state(clock))


def test_the_filter_modules_import_only_the_standard_library() -> None:
    package = Path(vla_guard.__file__).parent
    stdlib = set(sys.stdlib_module_names)
    local = {"geometry", "model", "chunk_filter"}
    for name in ("geometry.py", "model.py", "chunk_filter.py"):
        for node in ast.walk(ast.parse((package / name).read_text())):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                roots = [(node.module or "").split(".")[0]]
            elif isinstance(node, ast.ImportFrom):
                assert node.module in local, f"{name} imports .{node.module}"
                continue
            else:
                continue
            for root in roots:
                assert root in stdlib, f"{name} imports {root}"


def test_the_slot_only_accepts_the_skill_gate_issuer() -> None:
    slot = EnvelopeSlot()
    with pytest.raises(PermissionError):
        slot.install(make_envelope(), issuer=object())
    assert slot.current() is None
    slot.install(make_envelope(), issuer=ISSUER)
    assert slot.revoke("another") is False and slot.current() is not None
    assert slot.revoke("env-1") is True and slot.revoke() is False


# -- latency ----------------------------------------------------------------------------------


def reference_case() -> tuple[Any, Any, Any]:
    spheres = tuple(KeepOutSphere((1.0 + 0.3 * i, 0.9 + 0.1 * i, 0.4), 0.12) for i in range(6))
    boxes = (KeepOutBox((-1.0, 1.5, 0.0), (-0.5, 2.0, 0.5)), SLAB)
    envelope = make_envelope(ttl=1e6, keep_out=(*spheres, *boxes), max_tcp_speed_mps=2.0)
    chunk_filter, _, clock = make_filter(envelope=envelope)
    state = make_state(clock, humans=(human((2.0, -1.0, 0.5)), human((-1.5, 1.0, 0.5))))
    return (
        chunk_filter,
        straight_chunk(direction=(0.0, -1.0, 0.0), speed=0.4, forces=tuple([5.0] * 50)),
        state,
    )


def test_reference_chunk_median_latency_is_far_below_a_millisecond() -> None:
    """7 joints, 50 steps, 8 volumes and 2 humans. p99 is reported by benchmarks/chunk_filter_latency.py."""
    chunk_filter, chunk, state = reference_case()
    assert chunk_filter.filter_chunk(chunk, state).action == "pass"
    timings = []
    gc.disable()
    try:
        for _ in range(300):
            started = time.perf_counter()
            chunk_filter.filter_chunk(chunk, state)
            timings.append((time.perf_counter() - started) * 1000.0)
    finally:
        gc.enable()
    assert statistics.median(timings) < 0.5
