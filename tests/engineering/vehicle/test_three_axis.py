"""AER-9: pitch, yaw and roll control inside the AER-6b flight.

Oracles: the AER-6b flight itself (bit for bit with no controller), AER-8's
flight of the same law when nothing leaves the launch plane, the launch turned
a quarter turn about the vertical and seen in a mirror, the linear model with
roll coupling against central differences of the flight equations, the closed
solution of a spinning body, and halved steps.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from rocketforge.engine.vehicle import (
    EXAMPLE_AUTOPILOT,
    EXAMPLE_THREE_AXIS,
    example_flight_inputs,
)
from rocketforge.engineering.vehicle import (
    AttitudeProgram,
    AutopilotInputs,
    PidGains,
    fly_controllers,
    simulate_flight_6dof,
    three_axis,
)
from rocketforge.engineering.vehicle import flight as flight_module
from rocketforge.engineering.vehicle.controlled_flight import LQR, PID, PID_SCHEDULED, _Effector
from rocketforge.engineering.vehicle.controlled_flight import LQR_SCHEDULED
from rocketforge.engineering.vehicle.flight import _prepare
from rocketforge.engineering.vehicle.flight6 import _matrix, _quat_mul
from rocketforge.engineering.vehicle.three_axis import (
    AIRFRAME,
    MODES,
    PANEL_ANGLES,
    PITCH,
    PITCH_YAW,
    THREE_AXIS,
    ThreeAxisInputs,
    check_three_axis,
    coupled_growth,
    critical_roll_rate,
    design_plane,
    fly_axes,
    mix,
    roll_loop,
    unmix,
)

from test_controlled_flight import upstream

DEG = math.pi / 180.0


def statement(key, *, law=None, roll=None, limit=None, program=None):
    e, a = EXAMPLE_THREE_AXIS[key], EXAMPLE_AUTOPILOT[key]
    pilot = AutopilotInputs(
        program or AttitudeProgram(a["turn_start"], a["turn_rate"], a["final"]),
        a["schedule_limit"], a["tracking_gain"])
    gains = roll or e["roll"]
    return ThreeAxisInputs(pilot, law or e["law"], None if gains is None else PidGains(*gains),
                           limit or e["roll_limit"])


def launch(key, vehicle, *, cant=None, **changes):
    e = EXAMPLE_THREE_AXIS[key]
    cant = e["cant"] if cant is None else cant
    aft = max(range(len(vehicle.fin_sets)),
              key=lambda i: vehicle.fin_sets[i].root_leading_edge)
    stated = dict(wind_from=e["wind_from"], roll_inertia=e["roll_inertia"],
                  fin_cant=tuple(cant if i == aft else 0.0
                                 for i in range(len(vehicle.fin_sets))))
    return dataclasses.replace(example_flight_inputs(key), **(stated | changes))


def fly(key, *, effector=None, only=None, law=None, roll=None, limit=None, program=None,
        panel_limit=None, **changes):
    vehicle, control, pitch, actuator = upstream(key, effector, panel_limit)
    axes = statement(key, law=law, roll=roll, limit=limit, program=program)
    runs = {}
    for run in fly_axes(vehicle, launch(key, vehicle, **changes), control, pitch, actuator, axes):
        runs[run.mode] = run
        if run.mode == only:
            break
    return runs


def codes(run):
    return {d.code for d in run.diagnostics}


@pytest.fixture(scope="module")
def examples():
    return {key: fly(key) for key in ("small", "large")}


# -- panels ---------------------------------------------------------------------------


def test_mixing_gives_each_command_its_own_force_and_moment():
    """Sum the four panel forces t_k = (-sin, cos) and the moments about the axis directly."""
    for command, expected in (((1.0, 0.0, 0.0), (0.0, 2.0, 0.0)),
                              ((0.0, 1.0, 0.0), (2.0, 0.0, 0.0)),
                              ((0.0, 0.0, 1.0), (0.0, 0.0, 4.0))):
        panels = mix(*command)
        fy = sum(-math.sin(phi) * d for phi, d in zip(PANEL_ANGLES, panels))
        fz = sum(math.cos(phi) * d for phi, d in zip(PANEL_ANGLES, panels))
        # r x F about x for a panel at (cos, sin) pushed along (-sin, cos)
        mx = sum(math.cos(phi) * math.cos(phi) * d + math.sin(phi) * math.sin(phi) * d
                 for phi, d in zip(PANEL_ANGLES, panels))
        assert (fy, fz, mx) == pytest.approx(expected, abs=1e-12)


def test_unmix_reads_back_what_mix_wrote():
    assert unmix(mix(0.03, -0.05, 0.02)) == pytest.approx((0.03, -0.05, 0.02, 0.0), abs=1e-15)
    assert unmix((0.01, -0.01, 0.01, -0.01)) == pytest.approx((0.0, 0.0, 0.0, 0.01), abs=1e-15)


# -- the flights it must reproduce ------------------------------------------------------


@pytest.mark.parametrize("key", ["small", "large"])
def test_the_airframe_alone_is_the_aer6b_flight_bit_for_bit(key, examples):
    vehicle = upstream(key)[0]
    alone = examples[key][AIRFRAME].flight
    flight = simulate_flight_6dof(vehicle, launch(key, vehicle)).value
    names = [f.name for f in dataclasses.fields(flight.samples[0])]
    assert len(alone.samples) == len(flight.samples)
    for a, b in zip(alone.samples, flight.samples):
        assert all(getattr(a, n) == getattr(b, n) for n in names)
    assert (alone.apogee, alone.steps) == (flight.apogee, flight.steps)


@pytest.mark.parametrize(("key", "law"), [
    ("small", PID), ("small", PID_SCHEDULED), ("small", LQR), ("large", PID_SCHEDULED)])
def test_in_the_launch_plane_every_mode_is_the_aer8_flight(key, law):
    """No cross wind and no misalignment: yaw and roll have nothing to do."""
    runs = fly(key, law=law, wind_from=None, cant=0.0)
    vehicle, control, pitch, actuator = upstream(key)
    for plane in fly_controllers(vehicle, example_flight_inputs(key), control, pitch, actuator,
                                 statement(key).autopilot):
        if plane.controller == law:
            break
    flown = [r for r in runs.values() if r.mode != AIRFRAME and r.flight is not None]
    assert len(flown) == (3 if key == "small" else 2)
    for run in flown:
        assert run.flight.apogee == pytest.approx(plane.flight.apogee, rel=1e-6)
        assert run.max_error == pytest.approx(plane.max_error, rel=1e-4)
        assert run.max_q_alpha == pytest.approx(plane.max_q_alpha, rel=1e-4)
        assert abs(run.flight.apogee_crossrange) < 1e-6
        assert run.max_roll_rate < 1e-9
        pitch_only = max(abs(unmix(s.deflections)[0]) if len(s.deflections) == 4
                         else abs(s.deflections[0]) for s in run.flight.samples)
        assert pitch_only == pytest.approx(plane.peak_deflection, rel=1e-4)


def test_yaw_is_pitch_turned_by_a_quarter():
    """From a vertical rail a wind from the side does in yaw what a head wind does in pitch."""
    vertical = AttitudeProgram(0.0, 0.0, 90.0 * DEG)
    common = dict(program=vertical, rail_elevation=90.0 * DEG, cant=0.0, only=PITCH_YAW)
    ahead = fly("small", wind_from=0.0, **common)[PITCH_YAW]
    side = fly("small", wind_from=90.0 * DEG, **common)[PITCH_YAW]
    assert side.flight.apogee == pytest.approx(ahead.flight.apogee, rel=1e-8)
    assert abs(side.flight.apogee_crossrange) == pytest.approx(
        abs(ahead.flight.apogee_downrange), rel=1e-5)
    assert abs(ahead.flight.apogee_downrange) > 5.0
    assert side.max_error == pytest.approx(ahead.max_error, rel=1e-5)
    assert side.peak_deflection == pytest.approx(ahead.peak_deflection, rel=1e-5)
    first, second = (max(abs(s.deflections[i]) for s in side.flight.samples) for i in (0, 1))
    assert first < 1e-9 < second


def test_the_mirrored_disturbances_give_the_mirrored_flight():
    a = fly("small", only=THREE_AXIS)
    b = fly("small", only=THREE_AXIS, wind_from=-90.0 * DEG, cant=-0.5 * DEG)
    for mode in MODES:
        p, q = a[mode], b[mode]
        assert p.flight.apogee == pytest.approx(q.flight.apogee, rel=1e-8)
        assert p.flight.apogee_crossrange == pytest.approx(-q.flight.apogee_crossrange, rel=1e-5)
        assert p.turned == pytest.approx(-q.turned, rel=1e-6, abs=1e-9)
        assert p.max_error == pytest.approx(q.max_error, rel=1e-5)


# -- the equations ------------------------------------------------------------------------


def axis_model(key, effector=None, law=PID_SCHEDULED, mode=THREE_AXIS, **changes):
    vehicle, control, pitch, _ = upstream(key, effector)
    inputs = launch(key, vehicle, cant=0.0, wind_speed=0.0, turbulence_intensity=0.0, **changes)
    drag, errors = _prepare(vehicle, inputs, [])
    assert not errors
    program = AttitudeProgram(0.0, 0.0, inputs.rail_elevation)
    axes = statement(key, law=law, program=program)
    model = three_axis._AxisModel(vehicle, inputs, drag,
                                  _Effector(vehicle, control, pitch.model.effector), mode,
                                  control, pitch, axes)
    return model, pitch, axes


@pytest.mark.parametrize(("key", "law", "t", "speed", "height", "p"), [
    ("small", PID_SCHEDULED, 0.9, 150.0, 80.0, 12.0),
    ("small", LQR, 0.9, 150.0, 80.0, -20.0),
    ("large", PID, 12.0, 240.0, 1500.0, 1.5)])
def test_the_coupled_linear_model_is_the_jacobian_of_a_rolling_flight(key, law, t, speed, height,
                                                                      p):
    """z' = (A - i p D) z for z = z_y + i z_z, against the nonlinear equations at roll rate p."""
    model, pitch, axes = axis_model(key, law=law, mode=PITCH_YAW)
    half = 0.5 * model.rail_angle
    count = model.count

    def state(v):
        """The 13 + effector states from the two planes' [theta, alpha, omega, delta, i]."""
        (ty, tz), (ay, az), (wy, wz), (dy, dz), (iy, iz) = np.reshape(v, (5, 2))
        # turn the nose by theta about its own axes; keep the velocity alpha behind it
        angle = math.hypot(ty, tz)
        s = math.sin(angle / 2.0) / angle if angle > 0.0 else 0.5
        tilt = (math.cos(angle / 2.0), 0.0, -s * tz, s * ty)
        quat = _quat_mul((math.cos(half), 0.0, -math.sin(half), 0.0), tilt)
        R = _matrix(*quat)
        body = np.array([1.0, -ay, -az])
        velocity = speed * np.array(R) @ (body / np.linalg.norm(body))
        panels = mix(dz, dy, 0.0) if count == 4 else (dz, dy)
        return [0.0, 0.0, height, *velocity, *quat, p, -wz, wy, *panels, iz, iy, 0.0]

    def planes(y):
        """[theta, alpha, omega, delta, i] of both planes, rebuilt from a state."""
        n = math.sqrt(sum(c * c for c in y[6:10]))
        R = np.array(_matrix(*(c / n for c in y[6:10])))
        nose0 = np.array([math.cos(model.rail_angle), 0.0, math.sin(model.rail_angle)])
        # the commanded direction seen from the body, with the sign of the error reversed
        seen = R.T @ nose0
        flow = R.T @ np.array(y[3:6])
        d = unmix(y[13:17])[:2] if count == 4 else y[13:15]
        held = y[13 + count:]
        return np.array([-seen[1], -seen[2], -flow[1] / flow[0], -flow[2] / flow[0],
                         y[12], -y[11], d[1], d[0], held[1], held[0]])

    def slope(v, h=1e-7):
        y = state(v)
        rate = model.rates(t, y, False)[0]
        ahead = [a + h * b for a, b in zip(y, rate)]
        behind = [a - h * b for a, b in zip(y, rate)]
        return (planes(ahead) - planes(behind)) / (2.0 * h)

    jac = np.zeros((10, 10))
    for j in range(10):
        e = np.zeros(10)
        e[j] = 1e-4
        jac[:, j] = (slope(e) - slope(-e)) / 2e-4
    y0 = state(np.zeros(10))
    sample = model.sample(t, y0, model.rates(t, y0, False)[1], False)
    frozen = three_axis._frozen(model, model.effector, pitch.model.effector, sample, None)
    a = three_axis._plane(frozen, model.law, pitch.lag, sample.schedule, t)
    n = a.shape[0]
    sign = math.copysign(1.0, frozen.m_delta)
    if n == 5:      # the flight's integral state carries the gain and the sign already
        scale = np.diag([1.0, 1.0, 1.0, 1.0, sample.schedule * model.law.pid.ki])
        a = scale @ a @ np.linalg.inv(scale)
    ratio = model.roll_inertia / frozen.inertia
    coupled = three_axis.coupled_matrix(a, ratio, p)
    full = np.block([[coupled.real, -coupled.imag], [coupled.imag, coupled.real]])
    order = [2 * i + k for k in (0, 1) for i in range(n)]
    got = jac[np.ix_(order, order)]
    # AER-5 leaves the axial force out of alpha' (a known term, AER-8's Jacobian test), and
    # gravity turns the path. Neither is a coupling: they sit in the alpha row.
    rows = [i for i in range(2 * n) if i % n != 1]
    size = np.abs(full).max()
    assert got[rows] == pytest.approx(full[rows], rel=2e-4, abs=1e-5 * size)
    axial = (sample.axial_force - sample.thrust) / (sample.mass * speed)
    for k in (0, 1):
        row, other = 1 + k * n, 1 + (1 - k) * n
        assert got[row, other] == pytest.approx(full[row, other], rel=2e-3)      # -/+ p
        assert got[row, row] == pytest.approx(full[row, row], abs=1.5 * abs(axial) + 0.1)


def test_spin_holds_up_a_top_as_the_textbook_says():
    """theta'' = c theta with spin: steady once (I_x/I p)^2 passes 4 c (the sleeping top)."""
    c, ratio = 9.0, 0.4
    a = np.array([[0.0, 0.0, 1.0], [0.0, -50.0, 0.0], [c, 0.0, 0.0]])
    for p in (0.0, 5.0, 10.0, 14.0):
        assert coupled_growth(a, ratio, p) == pytest.approx(
            math.sqrt(c - (0.5 * ratio * p) ** 2), rel=1e-9)
    assert coupled_growth(a, ratio, 16.0) == pytest.approx(0.0, abs=1e-9)


def test_coupling_leaves_a_loop_without_body_fixed_states_alone():
    """With an instant actuator of infinite authority nothing turns with the body but the rate."""
    a = np.array([[0.0, 0.0, 1.0], [0.0, -1.0, 1.0], [-25.0, 0.0, -6.0]])
    still = coupled_growth(a, 0.0, 0.0)
    for p in (1.0, 10.0, 100.0):
        assert coupled_growth(a, 0.0, p) == pytest.approx(still, abs=1e-9)
    assert critical_roll_rate(a, 0.0, 0.02) is None


def test_the_critical_rate_is_where_growth_changes_sign():
    for key in ("small", "large"):
        _, control, pitch, _ = upstream(key)
        a = design_plane(control, pitch, statement(key))
        ratio = EXAMPLE_THREE_AXIS[key]["roll_inertia"] / pitch.model.inertia
        p = critical_roll_rate(a, ratio, pitch.lag)
        assert coupled_growth(a, ratio, 0.999 * p) < 0.0 < coupled_growth(a, ratio, 1.001 * p)
        assert coupled_growth(a, ratio, -1.001 * p) == pytest.approx(
            coupled_growth(a, ratio, 1.001 * p), rel=1e-9)
        assert critical_roll_rate(-a, ratio, pitch.lag) == 0.0


def test_roll_settles_where_misalignment_and_damping_balance():
    """Free roll with the panels held at delta: p = l_delta delta / l_p (AER-6b's own relation)."""
    model, _, _ = axis_model("small")
    loop = roll_loop(*_loop_args("small"), None)
    speed, t = upstream("small")[2].model.speed, 0.9
    d = 1.0 * DEG
    y = [0.0, 0.0, 80.0, speed * math.cos(model.rail_angle), 0.0,
         speed * math.sin(model.rail_angle), math.cos(model.rail_angle / 2.0), 0.0,
         -math.sin(model.rail_angle / 2.0), 0.0, 0.0, 0.0, 0.0, d, d, d, d, 0.0, 0.0, 0.0]
    push = model.rates(t, y, False)[0][10]
    y[10] = 1.0
    damp = push - model.rates(t, y, False)[0][10]
    y[10] = push / damp
    assert model.rates(t, y, False)[0][10] == pytest.approx(0.0, abs=1e-6 * push)
    # the settled rate does not depend on the air density, so it is the design point's
    assert push / d / damp == pytest.approx(loop.effectiveness / loop.damping, rel=0.01)


def test_the_roll_power_is_the_cant_moment_of_aer6b():
    """The four panels at one angle are a canted fin set."""
    vehicle, control, *_ = upstream("small")
    model, _, _ = axis_model("small")
    d, q, speed, mach = 0.5 * DEG, 12000.0, 150.0, 0.44
    canted = launch("small", vehicle, cant=d)
    drag, _ = _prepare(vehicle, canted, [])
    other = three_axis._Model6(vehicle, canted, drag)
    expected = other.roll.moment(vehicle, q, speed, mach, 0.0)
    assert model.power.at(q, mach) * d == pytest.approx(expected, rel=2e-3)


def _loop_args(key):
    vehicle, control, pitch, _ = upstream(key)
    return vehicle, launch(key, vehicle), control, pitch


def test_the_roll_loop_poles_are_those_of_its_characteristic_polynomial():
    gains = PidGains(0.01, 0.03, 0.001)
    args = _loop_args("small")
    loop, lag = roll_loop(*args, gains), args[3].lag
    # tau s^4 + (1 + tau l_p) s^3 + (l_p + l_d K_p) s^2 + l_d K s + l_d K_i = 0
    e, d = loop.effectiveness, loop.damping
    roots = np.roots([lag, 1.0 + lag * d, d + e * gains.kd, e * gains.kp, e * gains.ki])
    assert loop.growth == pytest.approx(max(roots.real), rel=1e-6)


# -- the errors -----------------------------------------------------------------------------


def test_pointing_error_does_not_see_roll_and_roll_error_is_the_twist():
    model, _, _ = axis_model("small")
    e = model.rail_angle
    command = (math.cos(e / 2.0), 0.0, -math.sin(e / 2.0), 0.0)
    for roll in (0.0, 1.0, -2.5, 3.1):
        for pitch, yaw in ((0.02, 0.0), (0.0, 0.03), (0.4, -0.7)):
            angle = math.hypot(pitch, yaw)
            k = math.sin(angle / 2.0) / angle
            # the body turned away from the command by (pitch, yaw), then rolled
            away = _quat_mul(command, (math.cos(angle / 2.0), 0.0, k * pitch, -k * yaw))
            quat = _quat_mul(away, (math.cos(roll / 2.0), math.sin(roll / 2.0), 0.0, 0.0))
            _, up, left, twist = model.errors(0.0, quat)
            assert math.hypot(up, left) == pytest.approx(angle, rel=1e-9)
            c, s = math.cos(roll), math.sin(roll)
            assert (left, up) == pytest.approx((c * yaw + s * pitch, c * pitch - s * yaw),
                                               abs=1e-9)
            assert twist == pytest.approx(-roll, abs=1e-9)


# -- what each axis adds ------------------------------------------------------------------------


def test_each_axis_takes_its_own_error_away(examples):
    small = examples["small"]
    assert tuple(small) == MODES
    assert small[AIRFRAME].max_error > small[PITCH].max_error > small[PITCH_YAW].max_error
    # without roll control the misaligned fins spin the vehicle, with it they do not
    assert abs(small[PITCH_YAW].turned) > 5.0 * math.tau
    assert abs(small[THREE_AXIS].turned) < 10.0 * DEG
    assert small[THREE_AXIS].max_roll_error < 15.0 * DEG
    assert small[THREE_AXIS].max_error < small[PITCH_YAW].max_error
    assert not any(d.severity.value == "warning"
                   for m in (PITCH_YAW, THREE_AXIS) for d in small[m].diagnostics)
    large = examples["large"]
    assert large[PITCH_YAW].max_error < 1.0 * DEG < 20.0 * DEG < large[PITCH].max_error
    assert large[THREE_AXIS].flight is None
    assert codes(large[THREE_AXIS]) == {"ROLL_NOT_CONTROLLABLE"}


def test_canard_roll_control_in_front_of_fins_is_refused():
    vehicle, control, _, _ = upstream("large", "fins")
    d = three_axis.roll_refusal(vehicle, control, "fins")
    assert d.code == "ROLL_FROM_CANARDS_NOT_MODELLED"


def test_no_panel_passes_its_limit_and_roll_is_served_first():
    """5 deg panels, a strong side wind and a large misalignment: the limits bind."""
    run = fly("small", panel_limit=5.0 * DEG, limit=2.0 * DEG, wind_speed=12.0,
              cant=1.5 * DEG)[THREE_AXIS]
    limit = 5.0 * DEG
    samples = [s for s in run.flight.samples if s.active]
    assert run.limited_share > 0.0
    for s in samples:
        pitch, yaw, roll, idle = unmix(s.wanted)
        assert all(abs(d) <= limit + 1e-9 for d in s.wanted)
        assert all(abs(d) <= limit + 1e-6 for d in s.deflections)
        assert abs(roll) <= 2.0 * DEG + 1e-12 and abs(idle) < 1e-12
        assert s.lateral_limit == pytest.approx(limit - abs(roll), abs=1e-12)
        assert max(abs(pitch), abs(yaw)) <= s.lateral_limit + 1e-12


def _side_state(model, speed=150.0, beta=0.0, panels=(0.0,) * 4, held=(0.0,) * 3):
    """The nose on its command, the vehicle moving to the left of its nose by beta."""
    half = 0.5 * model.rail_angle
    forward = speed * math.cos(beta)
    return [0.0, 0.0, 80.0, forward * math.cos(2 * half), speed * math.sin(beta),
            forward * math.sin(2 * half), math.cos(half), 0.0, -math.sin(half), 0.0,
            0.0, 0.0, 0.0, *panels, *held]


def test_the_roll_integral_runs_back_while_roll_is_at_its_limit():
    model, _, axes = axis_model("small")
    tracking, limit = axes.autopilot.tracking_gain, axes.roll_limit
    assert tracking > 0.0
    for held, back in ((0.5 * limit, 0.0), (limit + 0.02, -0.02 * tracking),
                       (-limit - 0.02, 0.02 * tracking)):
        y = _side_state(model, held=(0.0, 0.0, held))
        assert model.rates(0.9, y, False)[0][-1] == pytest.approx(back, abs=1e-12)


def test_the_roll_schedule_keeps_the_design_loop_gain(examples):
    """s l_delta stays at its design value wherever the stated cap lets it."""
    design = roll_loop(*_loop_args("small"), None).effectiveness
    cap = statement("small").autopilot.schedule_limit
    samples = [s for s in examples["small"][THREE_AXIS].flight.samples if s.active]
    free = [s for s in samples if design / s.roll_effectiveness < cap]
    assert len(free) > 100 and max(s.roll_schedule for s in free) > 1.5 * min(
        s.roll_schedule for s in free)
    for s in free:
        assert s.roll_schedule * s.roll_effectiveness == pytest.approx(design, rel=1e-9)
    assert all(s.roll_schedule == cap for s in samples if design / s.roll_effectiveness > cap)
    fixed, _, _ = axis_model("small", law=PID)
    assert fixed.roll_design is None


def test_the_angle_of_a_panel_adds_the_flow_that_pushes_it_the_same_way():
    """Moving to its left, the vehicle feels air that pushes to the right: so does panel 2."""
    model, _, _ = axis_model("small")
    beta, d = 3.0 * DEG, 2.0 * DEG
    for panels in ((0.0, d, 0.0, 0.0), (0.0, 0.0, 0.0, -d)):
        y = _side_state(model, beta=beta, panels=panels)
        s = model.sample(0.9, y, model.rates(0.9, y, False)[1], False)
        assert s.panel_angle == pytest.approx(beta + d, rel=1e-9)
        assert abs(s.hinge_moment) == pytest.approx(
            abs(model.effector.hinge_moment(s.dynamic_pressure, s.mach, beta, d)), rel=1e-9)


def test_a_vehicle_that_spins_above_its_critical_rate_is_reported():
    """The slow loop of the large rocket with a gimbal: stated spin, no roll control."""
    vehicle, control, pitch, actuator = upstream("large")
    axes = statement("large")
    a = design_plane(control, pitch, axes)
    ratio = EXAMPLE_THREE_AXIS["large"]["roll_inertia"] / pitch.model.inertia
    critical = critical_roll_rate(a, ratio, pitch.lag)
    run = fly("large", only=PITCH_YAW)[PITCH_YAW]
    flown = max(run.coupling, key=lambda c: c.roll_rate)
    assert flown.roll_rate < critical and "ROLL_COUPLING_UNSTABLE" not in codes(run)
    worst = three_axis.CouplingPoint(10.0, 2.0 * critical, 0.5, critical)
    solution = flight_module.Solution(value=run.flight, status=run_status())
    out = three_axis._diagnose(dataclasses.replace(run, coupling=(worst,)), solution, actuator,
                               launch("large", vehicle))
    assert "ROLL_COUPLING_UNSTABLE" in {d.code for d in out}


def run_status():
    from rocketforge.core.result import Status
    return Status.OK


@pytest.mark.parametrize("p_over_critical", [0.7, 1.4])
def test_a_spinning_flight_grows_only_above_the_critical_rate(p_over_critical):
    """Integrate the flight equations at a held roll rate and watch the pointing error."""
    model, pitch, axes = axis_model("large", law=PID, mode=PITCH_YAW)
    t, speed, height = 12.0, 240.0, 1500.0
    half = 0.5 * model.rail_angle
    y = [0.0, 0.0, height, speed * math.cos(2 * half), 0.0, speed * math.sin(2 * half),
         math.cos(half), 0.0, -math.sin(half), 0.0, 0.0, 0.0, 0.0] + [0.0] * (model.count + 3)
    sample = model.sample(t, y, model.rates(t, y, False)[1], False)
    frozen = three_axis._frozen(model, model.effector, "tvc", sample, None)
    a = three_axis._plane(frozen, model.law, pitch.lag, sample.schedule, t)
    ratio = model.roll_inertia / frozen.inertia
    p = p_over_critical * critical_roll_rate(a, ratio, pitch.lag)
    # a linear march of the same right-hand side about the trimmed state, roll rate held
    base = np.array(y)
    base[10] = p
    f0 = np.array(model.rates(t, list(base), False)[0])
    d = np.zeros(len(y))
    d[12] = 1e-3
    size, h = [], 2e-3
    held = [0, 1, 2, 6, 10]
    for k in range(int(40.0 / h)):
        rate = (np.array(model.rates(t, list(base + 1e-3 * d), False)[0]) - f0) / 1e-3
        rate[held] = 0.0
        mid = (np.array(model.rates(t, list(base + 1e-3 * (d + 0.5 * h * rate)), False)[0])
               - f0) / 1e-3
        mid[held] = 0.0
        d = d + h * mid
        if k % 500 == 0:
            size.append(float(np.linalg.norm(d[11:13])))
    late, early = max(size[-5:]), max(size[5:10])
    assert (late > early) == (p_over_critical > 1.0)


def test_halved_steps_do_not_move_the_flight(monkeypatch, examples):
    coarse = examples["small"]
    monkeypatch.setattr(flight_module, "FREQUENCY_STEP", 0.5 * flight_module.FREQUENCY_STEP)
    monkeypatch.setattr(three_axis, "LAG_STEPS", 2 * three_axis.LAG_STEPS)
    fine = fly("small")
    for mode in (PITCH_YAW, THREE_AXIS):
        a, b = coarse[mode], fine[mode]
        assert b.flight.steps > 1.5 * a.flight.steps
        assert a.flight.apogee == pytest.approx(b.flight.apogee, rel=2e-5)
        assert a.max_error == pytest.approx(b.max_error, rel=5e-3)
    assert coarse[THREE_AXIS].max_roll_error == pytest.approx(fine[THREE_AXIS].max_roll_error,
                                                              rel=1e-2)


def test_the_measures_are_those_of_the_samples(examples):
    run = examples["small"][THREE_AXIS]
    start, end = run.window
    inside = [s for s in run.flight.samples if start <= s.time <= end and not s.on_rail]
    assert run.max_error == max(math.hypot(s.pitch_error, s.yaw_error) for s in inside)
    assert run.max_roll_error == max(abs(s.roll_error) for s in inside)
    assert run.peak_deflection == max(abs(d) for s in run.flight.samples for d in s.deflections)
    assert run.max_q_alpha == max(s.dynamic_pressure * s.total_alpha for s in inside)


def test_total_angle_of_attack_is_not_folded_when_flying_tail_first():
    sample = fly("small", only=AIRFRAME)[AIRFRAME].flight.samples[-1]
    tail = dataclasses.replace(sample, alpha=math.radians(170.0), sideslip=math.radians(175.0))
    assert math.radians(165.0) < tail.total_alpha < math.radians(175.0)


# -- refusals --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("change", "words"), [
    (dict(law=LQR_SCHEDULED), "controller"),
    (dict(roll=PidGains(0.0, 0.0, 0.0)), "roll gains"),
    (dict(roll=PidGains(0.01, -1.0, 0.0)), "roll gains"),
    (dict(roll=None), "roll gains"),
    (dict(roll_limit=None), "roll deflection limit"),
    (dict(roll_limit=15.0 * DEG), "roll deflection limit")])
def test_invalid_statements_are_refused_before_any_flight(change, words):
    vehicle, control, pitch, actuator = upstream("small")
    axes = dataclasses.replace(statement("small"), **change)
    inputs = launch("small", vehicle)
    errors = check_three_axis(vehicle, inputs, control, pitch, axes)
    assert [d.code for d in errors] == ["AXIS_INPUT_INVALID"] and words in errors[0].message
    with pytest.raises(ValueError):
        next(fly_axes(vehicle, inputs, control, pitch, actuator, axes))


def test_the_launch_statements_are_checked_too():
    vehicle, control, pitch, _ = upstream("small")
    bad = launch("small", vehicle, cant=20.0 * DEG)
    assert check_three_axis(vehicle, bad, control, pitch, statement("small"))
    assert not check_three_axis(vehicle, launch("small", vehicle), control, pitch,
                                statement("small"))
