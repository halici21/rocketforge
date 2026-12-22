"""AER-11: the AER-10 motors inside the AER-5 and AER-8 control loops.

Oracles: AER-10's own step responses, a servo stated so that it *is* the
first-order lag with a rate limit, the matrix exponential of the servo's linear
loop, halved steps, and the runs without a motor (bit for bit).
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest
from test_controlled_flight import codes, upstream  # same directory

from rocketforge.engine.vehicle import (
    EXAMPLE_ACTUATORS,
    EXAMPLE_AUTOPILOT,
    EXAMPLE_PITCH,
    example_flight_inputs,
)
from rocketforge.engineering.vehicle import (
    AttitudeProgram,
    AutopilotInputs,
    PidGains,
    ServoSpec,
    StepperSpec,
    analyse_pitch,
    bryson_weights,
    check_autopilot,
    controlled_flight,
    fly_controllers,
    motor_drive,
    panel_inertia,
    panel_load,
)
from rocketforge.engineering.vehicle.actuator import _servo, _stepper
from rocketforge.engineering.vehicle.controlled_flight import (
    CONTROLLERS,
    LQR,
    PID,
    PID_SCHEDULED,
    UNCONTROLLED,
)
from rocketforge.engineering.vehicle.flight import _prepare
from rocketforge.engineering.vehicle.motor_drive import (
    NO_FEEDBACK,
    ServoDrive,
    StepperDrive,
    make_drive,
)
from rocketforge.engineering.vehicle.pitch_control import (
    closed_loop_matrix,
    mode_of,
    servo_loop_matrix,
)

DEG = math.pi / 180.0


def spec(key, kind, **changes):
    made = (ServoSpec if kind == "servo" else StepperSpec)(*EXAMPLE_ACTUATORS[key][kind])
    return dataclasses.replace(made, **changes)


def inertia_of(vehicle, control):
    s = control.surface
    return panel_inertia(vehicle, s.fin_index, s.hinge_from_root_le)


def pitch_with(up, key, motor, pid=None, lqr=None, step=None):
    vehicle, control, _, actuator = up
    p = EXAMPLE_PITCH[key]
    return analyse_pitch(vehicle, control, actuator, "fins", p["time"],
                         PidGains(*(pid or p["pid"])), bryson_weights(*(lqr or p["lqr_max"])),
                         step or p["step"], p["gust"], None, motor)


def pilot_of(key):
    e = EXAMPLE_AUTOPILOT[key]
    return AutopilotInputs(AttitudeProgram(e["turn_start"], e["turn_rate"], e["final"]),
                           e["schedule_limit"], e["tracking_gain"])


def lag_servo(up, inertia=100.0, stiff=100.0):
    """A servo that is the stated actuator: no K_d, no deadband, omega_0 = the rate limit.

    Then delta' = omega_0 clip((delta_c - delta)/(omega_0 tau)) once its own time
    J omega_0/T_s is short; ``stiff`` says how many times shorter than tau it is.
    The large inertia makes the torque large beside any hinge load.
    """
    _, _, pitch, actuator = up
    lag, rate = pitch.lag, actuator.rate
    return ServoSpec(6.0, stiff * inertia * rate / lag, rate, 0.9, inertia, 1.0 / (rate * lag),
                     0.0, 0.0, None)


@pytest.fixture(scope="module")
def small():
    return upstream("small", "fins")


@pytest.fixture(scope="module")
def large():
    return upstream("large", "fins")


def held(drive, load, command, h, duration):
    """The panel after ``duration`` under one command: ``[(t, state)]``."""
    pair = (load.hinge_offset, load.hinge_rate)
    state, out = drive.initial(), []
    for i in range(round(duration / h)):
        _, state = drive.advance(state, h, command, command, NO_FEEDBACK, pair, pair)
        out.append(((i + 1) * h, state))
    return out


# -- the drives against AER-10 -----------------------------------------------------


@pytest.mark.parametrize("key", ["small", "large"])
@pytest.mark.parametrize("kind", ["servo", "stepper"])
def test_a_held_command_gives_the_aer10_response(key, kind, small, large):
    vehicle, control, _, _ = small if key == "small" else large
    motor = spec(key, kind)
    load = panel_load(vehicle, control, 4.0 * DEG)
    reference = (_servo if kind == "servo" else _stepper)(motor, load, 10.0 * DEG, 0.3)
    drive = make_drive(motor, inertia_of(vehicle, control), load.max_deflection)
    run = held(drive, load, 10.0 * DEG, 0.004, 0.3)
    worst = max(abs(state[0] - np.interp(t, reference.times, reference.angles))
                for t, state in run)
    # the servo's own law; the stepper's two ramp generators may differ by two microsteps
    grain = 0.01 * DEG if kind == "servo" else 2.0 * drive.micro / motor.gear_ratio
    assert worst < grain
    assert run[-1][1][0] == pytest.approx(reference.angles[-1], abs=0.01 * DEG)
    if kind == "servo":
        assert run[-1][1][-1] == pytest.approx(reference.peak_current, rel=1e-3)
    else:
        assert drive.lost(drive.load_angle(run[-1][1])) == (0, 0.0)


@pytest.mark.parametrize("kind", ["servo", "stepper"])
def test_the_middle_angle_gives_the_true_mean_and_two_halves_are_one_step(kind, small):
    """Simpson's rule of the airframe then sees the panel's whole sweep, ringing included."""
    vehicle, control, _, _ = small
    drive = make_drive(spec("small", kind), inertia_of(vehicle, control), 15.0 * DEG)
    h, c0, c1, l0, l1 = 0.004, 0.02, 0.12, (0.05, 1.0), (0.15, 1.4)
    state = held(drive, panel_load(vehicle, control, 0.0), 0.05, h, 0.02)[-1][1]
    middle, end = drive.advance(state, h, c0, c1, (0.3, 0.0, 0.0), l0, l1)

    def at(f):
        return c0 + f * (c1 - c0), tuple(a + f * (b - a) for a, b in zip(l0, l1))

    n, now, angles = 64, state, [state[0]]
    for i in range(n):
        (ca, la), (cb, lb) = at(i / n), at((i + 1) / n)
        _, now = drive.advance(now, h / n, ca, cb, (0.3, 0.0, 0.0), la, lb)
        angles.append(now[0])
    mean = (sum(angles) - 0.5 * (angles[0] + angles[-1])) / n
    # a stepper's count may move one short step sooner or later: a microstep is 7.9e-4 rad
    grain = 1e-5 if kind == "servo" else 4e-4
    assert end[0] == pytest.approx(now[0], abs=grain)
    assert (state[0] + 4.0 * middle + end[0]) / 6.0 == pytest.approx(mean, abs=grain)
    assert abs(end[0] - state[0]) > 15.0 * grain


@pytest.mark.parametrize("kind", ["servo", "stepper"])
def test_the_panels_own_motion_reaches_the_command_inside_the_step(kind, small):
    """k_w W + k_a A, with W and A the integrals of the panel's motion since the step began."""
    vehicle, control, _, _ = small
    drive = make_drive(spec("small", kind), inertia_of(vehicle, control), 15.0 * DEG)
    none, h, n = (0.0, 0.0), 0.02, 200
    k_w, k_a = 300.0, 20000.0
    _, end = drive.advance(drive.initial(), h, 0.1, 0.1, (0.0, k_w, k_a), none, none)
    state, swept, twice = drive.initial(), 0.0, 0.0
    for _ in range(n):                              # the same feedback, from outside
        c = 0.1 - k_w * swept - k_a * twice
        before = state[0]
        _, state = drive.advance(state, h / n, c, c, NO_FEEDBACK, none, none)
        twice += h / n * swept
        swept += h / n * 0.5 * (before + state[0])
    free = drive.advance(drive.initial(), h, 0.1, 0.1, NO_FEEDBACK, none, none)[1]
    assert abs(free[0] - state[0]) > 0.002          # the feedback matters here
    assert end[0] == pytest.approx(state[0], abs=0.1 * abs(free[0] - state[0]))


def test_the_steppers_ramp_keeps_its_rate_and_acceleration_and_arrives(small):
    vehicle, control, _, _ = small
    motor = spec("small", "stepper")
    drive = make_drive(motor, inertia_of(vehicle, control), 15.0 * DEG)
    h, state, before = 0.001, drive.initial(), 0.0
    none = (0.0, 0.0)
    arrival = 2.0 * math.sqrt(2.0 * drive.ramp * motor_drive.ARRIVED)
    for i in range(400):                     # a target that moves, then stops at 8 degrees
        c = 8.0 * DEG if i > 150 else 12.0 * DEG * math.sin(i / 25.0)
        _, state = drive.advance(state, h, c, c, NO_FEEDBACK, none, none)
        assert abs(state[3]) <= drive.top * (1.0 + 1e-12)
        # on arrival the last 0.02 microstep is dropped with the speed left
        assert abs(state[3] - before) <= drive.ramp * h + arrival
        assert abs(state[4] - state[2]) < 1.0
        before = state[3]
    grain = drive.micro / motor.gear_ratio
    assert state[3] == 0.0 and abs(drive.seen(state) - 8.0 * DEG) <= 0.5 * grain * (1 + 1e-9)


def test_a_slipped_stepper_reports_its_count_not_its_panel(small):
    """The step count is the only thing the autopilot is told; lost steps come in fours."""
    vehicle, control, _, _ = small
    drive = make_drive(spec("small", "stepper"), inertia_of(vehicle, control), 15.0 * DEG)
    push = (3.0 * drive.torque, 0.0)
    state = drive.initial()
    for _ in range(20):
        _, state = drive.advance(state, 0.002, 0.0, 0.0, NO_FEEDBACK, push, push)
    for _ in range(100):
        _, state = drive.advance(state, 0.002, 0.0, 0.0, NO_FEEDBACK, (0.0, 0.0), (0.0, 0.0))
    steps, angle = drive.lost(drive.load_angle(state))
    assert steps > 0 and steps % 4 == 0 and drive.seen(state) == 0.0
    assert angle == pytest.approx(steps * 1.8 * DEG / 5.0)
    assert state[0] == pytest.approx(-angle, abs=0.2 * DEG)      # the panel really is there


def test_the_current_limit_sets_the_servos_largest_torque(small):
    vehicle, control, _, _ = small
    motor = spec("small", "servo", current_limit=1.0)
    drive = make_drive(motor, inertia_of(vehicle, control), 15.0 * DEG)
    per_ampere = motor.efficiency * motor.supply_voltage / motor.no_load_speed
    assert drive.torque == pytest.approx(1.0 * per_ampere)
    assert make_drive(spec("small", "servo", current_limit=None), 0.0, 1.0).torque == 1.2


def test_a_stop_holds_the_panel(small):
    vehicle, control, _, _ = small
    for kind in ("servo", "stepper"):
        drive = make_drive(spec("small", kind), inertia_of(vehicle, control), 5.0 * DEG)
        push = (-4.0 * drive.torque, 0.0)
        state = drive.initial()
        for _ in range(100):
            _, state = drive.advance(state, 0.002, 0.0, 0.0, NO_FEEDBACK, push, push)
            assert abs(state[0]) <= 5.0 * DEG * (1 + 1e-12)
        assert state[0] == pytest.approx(5.0 * DEG)


def between(r, t):
    """theta of a stored response at any time: the cubic through its samples and their rates.

    A straight line between two samples misses an 11 Hz ringing by several percent.
    """
    i = max(0, min(len(r.time) - 2, int(np.searchsorted(r.time, t)) - 1))
    h = r.time[i + 1] - r.time[i]
    x = (t - r.time[i]) / h
    return ((1 + 2 * x) * (1 - x) ** 2 * r.theta[i] + x * (1 - x) ** 2 * h * r.rate[i]
            + x * x * (3 - 2 * x) * r.theta[i + 1] - x * x * (1 - x) * h * r.rate[i + 1])


# -- the pitch loop ----------------------------------------------------------------


def test_the_six_responses_stay_and_four_follow(small):
    plain = pitch_with(small, "small", None).value
    moved = pitch_with(small, "small", spec("small", "servo")).value
    assert plain.motor is None and len(plain.responses) == 6
    assert moved.responses[:6] == plain.responses
    assert [(r.controller, r.scenario) for r in moved.responses[6:]] == [
        ("PID, DC servo", "step"), ("LQR, DC servo", "step"),
        ("PID, DC servo", "gust"), ("LQR, DC servo", "gust")]
    assert all(r.motor is not None for r in moved.responses[6:])
    assert (moved.lqr_gain, moved.pid_poles) == (plain.lqr_gain, plain.pid_poles)


@pytest.mark.parametrize("key", ["small", "large"])
def test_a_servo_stated_as_the_lag_answers_as_the_lag(key, small, large):
    """Ties the sign, the clip, the loads and the LQR's gain on delta to AER-5."""
    up = small if key == "small" else large
    a = pitch_with(up, key, lag_servo(up)).value
    lagged = {(r.controller, r.scenario): r for r in a.responses[:6]}
    for r in a.responses[6:]:
        same = lagged[(r.controller.split(",")[0], r.scenario)]
        scale = max(abs(v) for v in same.theta)
        gap = max(abs(v - between(same, t)) for t, v in zip(r.time, r.theta))
        assert gap < 0.03 * scale, (r.controller, r.scenario)
        # a peak is read from the stored samples, which the two runs take at other times
        assert r.peak_delta == pytest.approx(same.peak_delta, rel=0.1)


def test_the_servos_linear_loop_is_the_one_simulated(small):
    """A small step without a deadband follows exp(A t) of the linear loop."""
    motor = spec("small", "servo", deadband=0.0, current_limit=None)
    gentle = (0.35, 0.175, 0.0105)
    a = pitch_with(small, "small", motor, pid=gentle, step=0.02 * DEG).value
    loop = a.motor
    m = servo_loop_matrix(a.model, motor, loop.inertia, (loop.hinge_alpha, loop.hinge_delta),
                          pid=a.pid)
    values, vectors = np.linalg.eig(m)
    r = a.responses[6]
    start = np.array([-0.02 * DEG, 0, 0, 0, 0, 0], dtype=complex)
    weights = np.linalg.solve(vectors, start)       # deviation from the command, integral aside
    gap = max(abs(v - 0.02 * DEG - (vectors[0] @ (weights * np.exp(values * t))).real)
              for t, v in zip(r.time, r.theta))
    assert gap < 0.01 * 0.02 * DEG
    assert sorted(values.real) == pytest.approx(sorted(p.real for p in loop.pid_poles))


def test_a_stiff_servo_has_the_poles_of_the_lag(small):
    _, control, pitch, _ = small
    lag = pitch.lag
    for law in ({"pid": pitch.pid}, {"k": np.array(pitch.lqr_gain)}):
        motor = lag_servo(small, stiff=1e5)
        servo = np.linalg.eigvals(servo_loop_matrix(pitch.model, motor, 100.0, (0.0, 0.0), **law))
        lagged = np.linalg.eigvals(closed_loop_matrix(pitch.model, lag, **law))
        for p in lagged:
            assert min(abs(servo - p)) < 1e-2 * max(1.0, abs(p))


def test_the_hinge_line_is_the_one_control_surfaces_states(small):
    vehicle, control, _, _ = small
    m = pitch_with(small, "small", spec("small", "servo")).value.motor
    alpha, delta = 2.0 * DEG, 3.0 * DEG
    effector = controlled_flight._Effector(vehicle, control, "fins")
    at = effector.hinge_moment(control.state.dynamic_pressure, control.state.mach, alpha, delta)
    assert m.hinge_alpha * alpha + m.hinge_delta * delta == pytest.approx(at, rel=1e-9)


def test_the_small_examples_gains_do_not_hold_with_its_servo(small):
    """The example's result: poles and simulation agree, and a third of the gains hold."""
    s = pitch_with(small, "small", spec("small", "servo"))
    a = s.value
    assert mode_of(a.pid_poles)[1] > 0.1 and mode_of(a.lqr_poles)[1] > 0.6
    assert mode_of(a.motor.pid_poles)[1] == pytest.approx(-0.128, abs=0.002)
    assert mode_of(a.motor.lqr_poles)[1] == pytest.approx(-0.117, abs=0.002)
    assert [d.code for d in s.diagnostics].count("MOTOR_LOOP_UNSTABLE") == 2
    assert "MOTOR_SATURATES" in {d.code for d in s.diagnostics}
    assert all(r.motor.peak_current == pytest.approx(3.0) for r in a.responses[6:])
    gentle = pitch_with(small, "small", spec("small", "servo"), pid=(0.35, 0.175, 0.0105)).value
    assert mode_of(gentle.motor.pid_poles)[1] > 0.0
    r = gentle.responses[6]
    assert r.stopped_at is None and abs(r.theta[-1] / gentle.responses[0].theta[-1] - 1) < 0.1


def test_the_small_stepper_slips_whatever_the_motor_step(small, monkeypatch):
    """Where the rotor slips is the motor's doing, not the integrator's."""
    motor, seen = spec("small", "stepper"), []
    for steps in (40.0, 80.0):
        monkeypatch.setattr(motor_drive, "PERIOD_STEPS", steps)
        s = pitch_with(small, "small", motor)
        seen.append(s.value.responses[6:])
        assert [d.code for d in s.diagnostics].count("MOTOR_STEPS_LOST") == 3
    for a, b in zip(*seen):
        assert (a.motor.lost_steps == 0) == (b.motor.lost_steps == 0)
    for a, b in zip(seen[0][:2], seen[1][:2]):
        assert a.motor.lost_steps == b.motor.lost_steps != 0
        assert a.stopped_at == pytest.approx(b.stopped_at, rel=0.02)
    assert seen[0][2].motor.lost_steps == 0 and seen[0][2].stopped_at is None


def test_a_response_that_turns_away_stops_at_thirty_degrees_of_attitude(small):
    """The slipped panel turns the vehicle round while alpha can stay small (M9)."""
    a = pitch_with(small, "small", spec("small", "stepper")).value
    for r in a.responses[6:]:
        command = a.step if r.scenario == "step" else 0.0
        off = [abs(v - command) for v in r.theta]
        assert max(off[:-1]) <= 30.0 * DEG
        assert (r.stopped_at is not None) == (max(off[-1], abs(r.alpha[-1])) > 30.0 * DEG)


def test_the_large_motors_hold_and_the_deadband_stays_in_the_attitude(large):
    dead = pitch_with(large, "large", spec("large", "servo")).value
    free = pitch_with(large, "large", spec("large", "servo", deadband=0.0)).value
    step = EXAMPLE_PITCH["large"]["step"]

    def error(a):
        return max(abs(v - step) for v in a.responses[6].theta[-20:])

    lag_error = max(abs(v - step) for v in dead.responses[0].theta[-20:])
    assert error(free) == pytest.approx(lag_error, rel=0.1)
    assert lag_error * 1.5 < error(dead) < 3.0 * dead.motor.resolution / dead.pid.kp
    stepper = pitch_with(large, "large", spec("large", "stepper"))
    # the fourth, the LQR's gust, is at the edge: the load angle passes 160 deg or slips
    assert [r.motor.lost_steps for r in stepper.value.responses[6:9]] == [0] * 3
    assert stepper.value.responses[9].motor.peak_load_angle > 2.5


def test_a_motor_needs_fins_and_a_valid_statement(small, large):
    vehicle, control, _, actuator = large
    p = EXAMPLE_PITCH["large"]
    s = analyse_pitch(vehicle, control, actuator, "tvc", p["time"], PidGains(*p["pid"]),
                      bryson_weights(*p["lqr_max"]), p["step"], p["gust"], None,
                      spec("large", "servo"))
    assert s.value is None and s.diagnostics[0].code == "MOTOR_NEEDS_FINS"
    s = pitch_with(small, "small", spec("small", "servo", kp=-1.0))
    assert s.value is None and s.diagnostics[0].code == "ACTUATOR_INPUT_INVALID"


# -- the flight --------------------------------------------------------------------


def fly_with(up, key, motor, *, only=None, pilot=None, **changes):
    vehicle, control, pitch, actuator = up
    inputs = dataclasses.replace(example_flight_inputs(key), **changes)
    runs = []
    for run in fly_controllers(vehicle, inputs, control, pitch, actuator,
                               pilot or pilot_of(key), motor):
        runs.append(run)
        if only is not None and run.motor is not None and run.controller == only:
            break
    return runs


@pytest.fixture(scope="module")
def stepper_flights(small):
    return fly_with(small, "small", spec("small", "stepper"))


def test_the_five_flights_stay_bit_for_bit_and_four_follow(small, stepper_flights):
    plain = fly_with(small, "small", None)
    assert [r.controller for r in plain] == list(CONTROLLERS)
    assert [r.controller for r in stepper_flights] == list(CONTROLLERS) + [
        k for k in CONTROLLERS if k != UNCONTROLLED]
    for a, b in zip(plain, stepper_flights):
        assert a.motor is None and b.motor is None
        assert a.flight.samples == b.flight.samples and a.diagnostics == b.diagnostics
    assert all(r.motor is not None for r in stepper_flights[5:])
    assert stepper_flights[8].table is stepper_flights[4].table       # M6: one gain table


@pytest.mark.parametrize("kind", [PID, PID_SCHEDULED, LQR])
def test_a_servo_stated_as_the_lag_flies_as_the_lag(kind, small):
    runs = fly_with(small, "small", lag_servo(small), only=kind)
    lagged, moved = next(r for r in runs if r.controller == kind), runs[-1]
    t = np.linspace(0.3, 9.0, 300)

    def of(run, name):
        s = run.flight.samples
        return np.interp(t, [x.time for x in s], [getattr(x, name) for x in s])

    assert moved.flight.apogee == pytest.approx(lagged.flight.apogee, abs=0.5)
    assert np.abs(of(moved, "theta") - of(lagged, "theta")).max() < 0.05 * DEG
    assert moved.max_error == pytest.approx(lagged.max_error, rel=0.03)
    assert moved.peak_deflection == pytest.approx(lagged.peak_deflection, rel=0.05)


def motor_model(up, key, motor, kind=PID):
    vehicle, control, pitch, _ = up
    inputs = example_flight_inputs(key)
    drag, errors = _prepare(vehicle, inputs, [])
    assert not errors
    effector = controlled_flight._Effector(vehicle, control, "fins")
    drive = make_drive(motor, inertia_of(vehicle, control), pitch.deflection_limit)
    law = controlled_flight._Law(kind, pitch, pilot_of(key))
    return controlled_flight._MotorModel(vehicle, inputs, drag, effector, law, pitch,
                                         pilot_of(key).program, drive), effector


@pytest.mark.parametrize("kind", [PID, LQR])
def test_the_drive_is_given_the_flown_load_and_the_whole_command(kind, small):
    model, effector = motor_model(small, "small", spec("small", "servo"), kind)
    y = [40.0, 300.0, 5.0, 180.0, 86.0 * DEG, 0.1, 2.0 * DEG, 0.01, 0.0, 0.0]
    aux = model.rates(1.2, y, False)[1]
    mach, q, alpha = aux[1:4]
    _, slow, feedback, (h0, h_delta) = model._last
    assert h0 + h_delta * y[6] == pytest.approx(effector.hinge_moment(q, mach, alpha, y[6]))
    wanted = model.sample(1.2, y, aux, False).deflection_command
    whole = slow - feedback[0] * y[6]
    assert wanted == pytest.approx(max(-model.drive.limit, min(model.drive.limit, whole)))
    # what W and A do to the command is what omega and theta do to it, times mu
    mu, eps = model.sample(1.2, y, aux, False).effectiveness, 1e-6
    for i, gain in ((5, feedback[1]), (4, feedback[2])):
        moved = list(y)
        moved[i] += eps
        model.rates(1.2, moved, False)
        assert (slow - model._last[1]) / eps * mu == pytest.approx(gain, rel=1e-3)
    assert (feedback[0] != 0.0) == (kind == LQR)


def test_the_motor_is_at_rest_on_the_rail(small):
    run = fly_with(small, "small", spec("small", "servo"), only=PID)[-1]
    on_rail = [s for s in run.flight.samples if not s.active]
    first = next(s for s in run.flight.samples if s.active)
    assert on_rail and all(s.deflection == 0.0 and s.motor_peak == 0.0 for s in on_rail
                           if s.time <= first.time)
    assert first.motor_peak <= run.motor.peak_current


def test_the_flight_converges_with_shorter_steps(small, monkeypatch):
    """The gentle PID, whose loop holds: apogee and largest error, both step sizes halved."""
    vehicle, control, _, actuator = small
    p = EXAMPLE_PITCH["small"]
    gentle = analyse_pitch(vehicle, control, actuator, "fins", p["time"],
                           PidGains(0.35, 0.175, 0.0105), bryson_weights(*p["lqr_max"]),
                           p["step"], p["gust"]).value
    up = vehicle, control, gentle, actuator
    motor = spec("small", "stepper")
    a = fly_with(up, "small", motor, only=PID)[-1]
    monkeypatch.setattr(controlled_flight, "LAG_STEPS", 2 * controlled_flight.LAG_STEPS)
    monkeypatch.setattr(motor_drive, "PERIOD_STEPS", 2 * motor_drive.PERIOD_STEPS)
    b = fly_with(up, "small", motor, only=PID)[-1]
    assert b.flight.steps > 1.5 * a.flight.steps
    assert a.flight.apogee == pytest.approx(b.flight.apogee, abs=0.05)
    assert a.max_error == pytest.approx(b.max_error, rel=0.005)
    assert a.motor.lost_steps == b.motor.lost_steps == 0


def test_the_small_stepper_flies_the_pid_and_is_too_slow_for_the_lqr(stepper_flights):
    runs = {r.controller: r for r in stepper_flights[5:]}
    for kind in (PID, PID_SCHEDULED):
        r = runs[kind]
        assert r.motor.lost_steps == 0 and not {"MOTOR_STEPS_LOST", "STEPPER_RAMP_SLOW"} & codes(r)
        assert r.motor.peak_load_angle < math.pi / 2
        assert r.max_error < 2.0 * DEG and r.flight.completed
    late = runs[LQR]
    assert late.lost_at == pytest.approx(0.82, abs=0.03) and late.motor.lost_steps == 0
    assert min(p.damping for p in late.loop) > 0.1      # the small-signal loop does not see it
    note = next(d for d in late.diagnostics if d.code == "STEPPER_RAMP_SLOW")
    a = 30000.0 * 1.8 * DEG / 5.0                       # the stated ramp at the panel
    assert f"at least {2.0 * math.sqrt(late.peak_deflection / a):.2g} s" in note.message


def test_that_loss_does_not_depend_on_the_step_of_the_flight(small, monkeypatch):
    monkeypatch.setattr(controlled_flight, "LAG_STEPS", 4 * controlled_flight.LAG_STEPS)
    late = fly_with(small, "small", spec("small", "stepper"), only=LQR)[-1]
    assert late.lost_at == pytest.approx(0.82, abs=0.03) and late.motor.lost_steps == 0


def test_a_weak_stepper_slips_in_flight_and_says_so(small):
    """A twentieth of the holding torque: the hinge load pulls the rotor off its count."""
    r = fly_with(small, "small", spec("small", "stepper", holding_torque=0.006), only=PID)[-1]
    assert r.motor.lost_steps % 4 == 0 and abs(r.motor.lost_steps) >= 4
    assert "MOTOR_STEPS_LOST" in codes(r)
    short = next(d for d in r.diagnostics if d.code == "ACTUATOR_TORQUE_SHORT")
    assert "motor's largest torque 0.024 N·m" in short.message      # 0.8 x 5 x 0.006
    last = r.flight.samples[-1]
    assert last.counted - last.deflection == pytest.approx(r.motor.lost_angle, abs=1.0 * DEG)


def test_the_steppers_travel_is_that_of_its_count(stepper_flights):
    """The rotor rings about its count faster than the samples follow."""
    r = stepper_flights[5]
    window = [s for s in r.flight.samples if s.active]
    counted = sum(abs(b.counted - a.counted) for a, b in zip(window, window[1:]))
    rung = sum(abs(b.deflection - a.deflection) for a, b in zip(window, window[1:]))
    assert r.travel == pytest.approx(counted, rel=0.02) and rung > 3.0 * counted


def test_the_small_servo_loses_the_vehicle_and_the_frozen_loop_says_why(small):
    r = fly_with(small, "small", spec("small", "servo"), only=PID)[-1]
    assert r.lost_at is not None and r.motor.peak_current == pytest.approx(3.0)
    assert 0.0 < r.motor.rms_current < r.motor.peak_current
    assert {"LOOP_UNSTABLE_IN_FLIGHT", "MOTOR_SATURATES", "FLIGHT_STOPPED"} <= codes(r)
    assert "ACTUATOR_SATURATES" not in codes(r)
    assert min(p.damping for p in r.loop) < -0.1


def test_the_frozen_loop_uses_the_motors_own_dynamics(small):
    for kind in ("servo", "stepper"):
        motor = spec("small", kind)
        model, effector = motor_model(small, "small", motor)
        frozen, gains = small[2].model, small[2].pid

        class At:
            dynamic_pressure, mach = 20000.0, 0.5

        m = model.loop_matrix(frozen, At, pid=gains, scale=1.0)
        if kind == "servo":
            load = tuple(effector.hinge_moment(20000.0, 0.5, a, d) for a, d in ((1, 0), (0, 1)))
            want = servo_loop_matrix(frozen, motor, model.drive.inertia, load, pid=gains)
        else:
            want = closed_loop_matrix(frozen, 1.0 / model.drive.frequency, pid=gains)
        assert np.array_equal(m, want)


def test_a_thrust_vector_keeps_the_stated_actuator():
    up = upstream("large", "tvc")
    vehicle, control, pitch, _ = up
    errors = check_autopilot(vehicle, example_flight_inputs("large"), control, pitch,
                             pilot_of("large"), spec("large", "servo"))
    assert [d.code for d in errors] == ["MOTOR_NEEDS_FINS"]
    with pytest.raises(ValueError, match="gimbal"):
        next(iter(fly_controllers(vehicle, example_flight_inputs("large"), control, pitch, up[3],
                                  pilot_of("large"), spec("large", "servo"))))


def test_drives_are_named_for_their_motor():
    assert (ServoDrive.kind, StepperDrive.kind) == ("servo", "stepper")
