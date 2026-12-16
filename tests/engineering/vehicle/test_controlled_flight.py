"""AER-8: the AER-5 controllers inside the AER-6a flight.

Oracles: the AER-6a flight itself (bit for bit with no controller), the AER-5
linear model against central differences of the flight equations, the mirror
image of a flight in the opposite wind, halved steps, and AER-4's own hinge
moment at its stated condition.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from rocketforge.engine.vehicle import (
    EXAMPLE_AUTOPILOT,
    EXAMPLE_CONTROL,
    EXAMPLE_PITCH,
    EXAMPLE_VEHICLES,
    example_flight_inputs,
)
from rocketforge.engineering.vehicle import (
    Actuator,
    AttitudeProgram,
    AutopilotInputs,
    ControlSurface,
    FlightCondition,
    PidGains,
    ThrustVector,
    analyse_control,
    analyse_pitch,
    bryson_weights,
    check_autopilot,
    controlled_flight,
    fly_controllers,
    simulate_flight,
    vehicle_aft_end,
)
from rocketforge.engineering.vehicle import flight as flight_module
from rocketforge.engineering.vehicle.controlled_flight import (
    CONTROLLERS,
    LQR,
    LQR_SCHEDULED,
    PID,
    PID_SCHEDULED,
    UNCONTROLLED,
    GainTable,
)
from rocketforge.engineering.vehicle.flight import _prepare
from rocketforge.engineering.vehicle.pitch_control import closed_loop_matrix, lqr_gain

DEG = math.pi / 180.0


def upstream(key, effector=None, limit=None):
    """The example vehicle with its Control Surfaces and Pitch Control results."""
    vehicle = EXAMPLE_VEHICLES[key]()
    c, p = EXAMPLE_CONTROL[key], EXAMPLE_PITCH[key]
    actuator = Actuator(c["torque"], c["rate"], c["bandwidth"])
    control = analyse_control(
        vehicle, ControlSurface(c["fin_index"], c["hinge_m"], limit or c["max_deflection"]),
        FlightCondition(*c["condition"]), actuator,
        ThrustVector(vehicle_aft_end(vehicle), limit or c["gimbal_deflection"])).value
    pitch = analyse_pitch(vehicle, control, actuator, effector or p["effector"], p["time"],
                          PidGains(*p["pid"]), bryson_weights(*p["lqr_max"]), p["step"],
                          p["gust"]).value
    return vehicle, control, pitch, actuator


def autopilot(start=0.0, rate=0.0, final=85.0, limit=5.0, k_t=0.5):
    return AutopilotInputs(AttitudeProgram(start, rate * DEG, final * DEG), limit, k_t)


def fly(key, pilot, *, effector=None, limit=None, only=None, **changes):
    """``{controller: run}``; ``only`` stops after that controller."""
    vehicle, control, pitch, actuator = upstream(key, effector, limit)
    inputs = dataclasses.replace(example_flight_inputs(key), **changes)
    runs = {}
    for run in fly_controllers(vehicle, inputs, control, pitch, actuator, pilot):
        runs[run.controller] = run
        if run.controller == only:
            break
    return runs


def codes(run):
    return {d.code for d in run.diagnostics}


@pytest.fixture(scope="module")
def example_runs():
    """Both examples with their stated autopilots, every controller."""
    out = {}
    for key, e in EXAMPLE_AUTOPILOT.items():
        pilot = AutopilotInputs(AttitudeProgram(e["turn_start"], e["turn_rate"], e["final"]),
                                e["schedule_limit"], e["tracking_gain"])
        out[key] = fly(key, pilot)
    return out


# -- the equations of motion ------------------------------------------------------


@pytest.mark.parametrize("key", ["small", "large"])
def test_the_airframe_alone_is_the_aer6a_flight_bit_for_bit(key, example_runs):
    """With delta = 0 the control terms add exactly nothing."""
    alone = example_runs[key][UNCONTROLLED].flight
    flight = simulate_flight(EXAMPLE_VEHICLES[key](), example_flight_inputs(key)).value
    names = [f.name for f in dataclasses.fields(flight.samples[0])]
    assert len(alone.samples) == len(flight.samples)
    for a, b in zip(alone.samples, flight.samples):
        assert all(getattr(a, n) == getattr(b, n) for n in names)
    assert (alone.apogee, alone.steps, alone.max_q) == (flight.apogee, flight.steps, flight.max_q)


def models(key, effector, kind=PID):
    vehicle, control, pitch, _ = upstream(key, effector)
    inputs = dataclasses.replace(example_flight_inputs(key), wind_speed=0.0,
                                 turbulence_intensity=0.0)
    drag, errors = _prepare(vehicle, inputs, [])
    assert not errors
    e = controlled_flight._Effector(vehicle, control, effector)
    law = controlled_flight._Law(kind, pitch, autopilot())
    model = controlled_flight._ControlledModel(vehicle, inputs, drag, e, law, pitch,
                                               AttitudeProgram(0.0, 0.0, inputs.rail_elevation))
    return model, e, law, pitch


@pytest.mark.parametrize(("key", "effector", "kind", "t", "speed", "height"), [
    ("small", "fins", PID_SCHEDULED, 0.4, 70.0, 10.0),
    ("small", "fins", LQR, 0.9, 150.0, 80.0),
    ("large", "tvc", PID, 12.0, 260.0, 1500.0),
    ("large", "fins", LQR, 20.0, 300.0, 4000.0)])
def test_the_linear_loop_is_the_jacobian_of_the_flight_equations(key, effector, kind, t, speed,
                                                                 height):
    """Central differences of the nonlinear right-hand side, actuator and law included.

    One term differs by construction: AER-5's Z_alpha leaves out the axial
    force, whose component -q A C_A normal to the path the flight carries.
    """
    model, effector_model, law, pitch = models(key, effector, kind)
    attitude = model.rail_angle
    y0 = [0.0, height, speed * math.cos(attitude), speed * math.sin(attitude), attitude, 0.0,
          0.0, 0.0]
    dy0, aux = model.rates(t, y0, False)
    sample = model.sample(t, y0, aux, False)
    assert sample.alpha == pytest.approx(0.0, abs=1e-12)
    frozen = controlled_flight._frozen(model, effector_model, effector, sample, None)

    def slopes(y):
        dy = model.rates(t, y, False)[0]
        # the acceleration normal to the flight path turns it: gamma' = a_n / V
        normal = -dy[2] * math.sin(attitude) + dy[3] * math.cos(attitude)
        return np.array([normal / speed, dy[5], dy[6], dy[7]])

    def derivative(index, h=1e-6):
        up, down = list(y0), list(y0)
        up[index] += h
        down[index] -= h
        return (slopes(up) - slopes(down)) / (2.0 * h)

    by_theta, by_omega, by_delta, by_integral = (derivative(i) for i in (4, 5, 6, 7))
    mv = frozen.mass * speed
    axial = sample.axial_force / mv
    # The airframe: at a fixed velocity, turning theta turns alpha.
    assert by_theta[0] == pytest.approx(frozen.z_alpha / mv - axial, rel=1e-6)
    assert 0.0 < axial < 0.12 * frozen.z_alpha / mv      # the term AER-5 leaves out
    assert by_theta[1] == pytest.approx(frozen.m_alpha / frozen.inertia, rel=1e-6)
    assert by_omega[1] == pytest.approx(-frozen.damping / frozen.inertia, rel=1e-6)
    assert by_delta[0] == pytest.approx(frozen.z_delta / mv, rel=1e-6)
    assert by_delta[1] == pytest.approx(frozen.m_delta / frozen.inertia, rel=1e-6)
    # The actuator row of the closed loop: delta' by theta, omega and delta.
    if law.pid is not None:
        matrix = closed_loop_matrix(frozen, pitch.lag, pid=law.pid, scale=sample.schedule)
        assert by_theta[2] == pytest.approx(matrix[3, 0], rel=1e-6)
        # the flight's integral carries the gain already: i' = s Ki e, command = sign(mu) i
        assert by_theta[3] == pytest.approx(-sample.schedule * law.pid.ki, rel=1e-6)
        assert by_integral[2] == pytest.approx(math.copysign(1.0 / pitch.lag, frozen.m_delta),
                                               rel=1e-6)
    else:
        matrix = closed_loop_matrix(frozen, pitch.lag, k=np.array(law.lqr(t)))
        # theta moves the error and alpha together at a fixed velocity
        assert by_theta[2] == pytest.approx(matrix[3, 0] + matrix[3, 1], rel=1e-6)
    assert by_omega[2] == pytest.approx(matrix[3, 2], rel=1e-6, abs=1e-9)
    assert by_delta[2] == pytest.approx(matrix[3, 3], rel=1e-6)


@pytest.mark.parametrize(("key", "final"), [("small", 90.0), ("large", 90.0)])
def test_the_opposite_wind_gives_the_mirrored_flight(key, final):
    """From a vertical rail nothing distinguishes left from right, limits included."""
    flights = [fly(key, autopilot(final=final), rail_elevation=90.0 * DEG, only=LQR,
                   turbulence_intensity=0.0, wind_speed=w) for w in (6.0, -6.0)]
    for kind in (UNCONTROLLED, PID, PID_SCHEDULED, LQR):
        a, b = (f[kind].flight for f in flights)
        assert a.apogee == pytest.approx(b.apogee, rel=1e-9)
        assert a.apogee_downrange == pytest.approx(-b.apogee_downrange, rel=1e-6)
        assert abs(a.apogee_downrange) > 5.0
        p, q = flights[0][kind], flights[1][kind]
        assert p.peak_deflection == pytest.approx(q.peak_deflection, rel=1e-6, abs=1e-12)
        assert p.max_error == pytest.approx(q.max_error, rel=1e-6)


def test_halved_steps_do_not_move_the_flight(monkeypatch):
    pilot = autopilot(start=0.5, rate=10.0, final=90.0)
    coarse = fly("small", pilot, only=LQR)
    # The integrator divides its own FREQUENCY_STEP by the rate the model asks for, so
    # halving it there halves every step: the lag's, the loop's and the airframe's.
    monkeypatch.setattr(flight_module, "FREQUENCY_STEP", 0.5 * flight_module.FREQUENCY_STEP)
    fine = fly("small", pilot, only=LQR)
    for kind in (PID, PID_SCHEDULED, LQR):
        a, b = coarse[kind], fine[kind]
        assert b.flight.steps > 1.5 * a.flight.steps
        assert a.flight.apogee == pytest.approx(b.flight.apogee, rel=2e-5)
        assert a.max_error == pytest.approx(b.max_error, rel=5e-3)


# -- what the controllers do ------------------------------------------------------


@pytest.mark.parametrize("key", ["small", "large"])
def test_every_controller_follows_the_stated_attitude(key, example_runs):
    runs = example_runs[key]
    assert tuple(runs) == CONTROLLERS
    alone = runs[UNCONTROLLED]
    for kind in (PID, PID_SCHEDULED, LQR, LQR_SCHEDULED):
        run = runs[kind]
        assert run.flight.completed and run.lost_at is None
        assert run.max_error < 2.5 * DEG
        assert run.max_error < 0.3 * alone.max_error
        assert not any(d.severity.value == "warning" for d in run.diagnostics)
    assert alone.peak_deflection == 0.0 and alone.table is None


def test_the_measures_are_those_of_the_samples(example_runs):
    run = example_runs["small"][PID]
    s = run.flight.samples
    lo, hi = run.window
    inside = [p for p in s if lo <= p.time <= hi]
    assert run.max_error == max(abs(p.command - p.theta) for p in inside)
    assert run.max_q_alpha == max(p.dynamic_pressure * abs(p.alpha) for p in inside)
    assert run.peak_deflection == max(abs(p.deflection) for p in s)
    assert run.travel == pytest.approx(
        sum(abs(b.deflection - a.deflection) for a, b in zip(s, s[1:])))
    end = next(p for p in s if abs(p.time - run.flight.burnout_time) < 1e-9)
    assert run.burnout_error == end.command - end.theta
    assert not inside[0].on_rail and s[0].on_rail
    assert all(not p.active and p.deflection == 0.0 for p in s if p.on_rail)


def test_the_schedule_keeps_the_design_effectiveness_up_to_its_limit(example_runs):
    """s mu = mu_design wherever the stated limit allows it."""
    for key in ("small", "large"):
        limit = EXAMPLE_AUTOPILOT[key]["schedule_limit"]
        design = upstream(key)[2].model.effectiveness
        seen = set()
        for p in example_runs[key][PID_SCHEDULED].flight.samples:
            if p.active:
                assert p.schedule == pytest.approx(min(limit, design / abs(p.effectiveness)))
                seen.add(p.schedule == limit)
        assert seen == {True, False}
        assert all(p.schedule == 1.0 for p in example_runs[key][PID].flight.samples)


def test_the_gain_table_holds_the_damping_the_fixed_gain_loses(example_runs):
    for key in ("small", "large"):
        runs = example_runs[key]
        fixed, table = (min(p.damping for p in runs[k].loop) for k in (LQR, LQR_SCHEDULED))
        assert table > fixed + 0.05


def test_a_table_row_is_the_lqr_of_that_instant_and_the_ends_are_held(example_runs):
    run = example_runs["small"][LQR_SCHEDULED]
    vehicle, control, pitch, _ = upstream("small")
    inputs = example_flight_inputs("small")
    model = controlled_flight._Model(vehicle, inputs, _prepare(vehicle, inputs, [])[0])
    effector = controlled_flight._Effector(vehicle, control, "fins")
    flown = {s.time: s for s in example_runs["small"][PID_SCHEDULED].flight.samples}
    table = run.table
    assert len(table.times) >= 50
    for i in (0, len(table.times) // 2, len(table.times) - 1):
        frozen = controlled_flight._frozen(model, effector, "fins", flown[table.times[i]], None)
        assert table.gains[i] == pytest.approx(
            tuple(lqr_gain(frozen, pitch.lag, pitch.lqr_weights)), rel=1e-12)
        assert table.at(table.times[i]) == pytest.approx(table.gains[i])
    assert table.at(-1.0) == table.gains[0] and table.at(1e6) == table.gains[-1]


def test_a_gain_table_is_linear_between_its_rows():
    table = GainTable((1.0, 3.0), ((0.0, 2.0, 4.0, -1.0), (1.0, 0.0, 4.0, 1.0)))
    assert table.at(1.5) == pytest.approx((0.25, 1.5, 4.0, -0.5))


def test_anti_windup_empties_the_integral_of_a_saturated_command():
    """A turn the 3 deg limit cannot follow: the error stays, the integral must not."""
    turn = {"start": 0.5, "rate": 20.0, "final": 60.0}
    runs = {k: fly("small", autopilot(**turn, k_t=k), limit=3.0 * DEG, only=PID)[PID]
            for k in (None, 0.5)}
    stored = {k: max(abs(s.integral) for s in r.flight.samples) for k, r in runs.items()}
    assert runs[None].limited_share > 0.5
    assert stored[0.5] < 0.1 * stored[None]
    late = {k: max(abs(s.error) for s in r.flight.samples if 3.0 < s.time < 13.0)
            for k, r in runs.items()}
    assert late[0.5] < 0.9 * late[None]


def test_anti_windup_does_nothing_without_saturation():
    runs = [fly("large", autopilot(start=8.0, rate=1.0, final=88.0, k_t=k), only=PID)[PID]
            for k in (None, 0.5)]
    assert runs[0].peak_deflection < 6.0 * DEG
    assert runs[0].flight.apogee == runs[1].flight.apogee


def test_a_thrust_vector_steers_only_while_the_motor_burns(example_runs):
    run = example_runs["large"][PID]
    burn = run.flight.burnout_time
    after = [s for s in run.flight.samples if s.time >= burn]
    assert after and all(not s.active and s.control_force == 0.0 for s in after)
    lag = upstream("large")[2].lag
    assert all(abs(s.deflection) < 1e-4 for s in after if s.time > burn + 20.0 * lag)
    assert run.window[1] <= burn
    assert run.peak_hinge is None and run.peak_panel_angle is None


def test_a_turned_thrust_loses_its_part_along_the_body():
    """T cos(delta) along the body and T sin(delta) across it, at a 0.3 rad gimbal angle."""
    model, _, _, _ = models("large", "tvc")
    attitude, delta = model.rail_angle, 0.3
    y = [0.0, 1500.0, 260.0 * math.cos(attitude), 260.0 * math.sin(attitude), attitude, 0.0,
         0.0, 0.0]
    straight, aux = model.rates(12.0, y, False)
    s = model.sample(12.0, y, aux, False)
    y[6] = delta
    turned = model.rates(12.0, y, False)[0]
    ax, az = turned[2] - straight[2], turned[3] - straight[3]
    c, n = math.cos(attitude), math.sin(attitude)
    assert s.mass * (ax * c + az * n) == pytest.approx(s.thrust * (math.cos(delta) - 1.0), rel=1e-9)
    assert s.mass * (-ax * n + az * c) == pytest.approx(s.thrust * math.sin(delta), rel=1e-9)


def test_the_deflection_never_passes_its_limit():
    """A 3 deg limit the command asks to pass, driven at the actuator's full rate."""
    run = fly("small", autopilot(start=0.5, rate=10.0, final=60.0), limit=3.0 * DEG, only=PID)[PID]
    assert run.limited_share > 0.0
    assert run.peak_deflection == pytest.approx(3.0 * DEG, rel=1e-3)
    assert run.peak_deflection <= 3.0 * DEG * (1.0 + 1e-12)


def test_a_capped_schedule_names_the_cause_of_its_effector():
    """Fins lose their moment with the air, a thrust vector with the thrust."""
    for key, words in (("small", "air is too thin or too slow"), ("large", "thrust is too low")):
        run = fly(key, autopilot(limit=1.0), only=PID_SCHEDULED)[PID_SCHEDULED]
        said = next(d.message for d in run.diagnostics if d.code == "SCHEDULE_AT_LIMIT")
        assert run.capped_share > 0.0 and words in said


# -- limits of the model ------------------------------------------------------------


def test_moving_fins_end_at_mach_one_and_the_airframe_alone_does_not():
    runs = fly("large", autopilot(), effector="fins")
    assert runs[UNCONTROLLED].flight.completed
    for kind in (PID, PID_SCHEDULED, LQR, LQR_SCHEDULED):
        flight = runs[kind].flight
        assert flight.stop_reason == "control" and flight.apogee is None
        assert flight.samples[-1].mach == pytest.approx(0.999, abs=1e-4)
        stopped = next(d for d in runs[kind].diagnostics if d.code == "FLIGHT_STOPPED")
        assert "control power" in stopped.message
    assert "PANEL_ANGLE_ABOVE_LINEAR" in codes(runs[PID])


def test_the_hinge_moment_is_aer4_at_its_stated_condition():
    vehicle, control, pitch, _ = upstream("small")
    effector = controlled_flight._Effector(vehicle, control, "fins")
    state, alpha = control.state, EXAMPLE_CONTROL["small"]["condition"][2]
    cases = dict(control.hinge.moments)
    here = [v for k, v in cases.items() if not k.startswith("M 0 ")]
    for delta, expected in zip((pitch.deflection_limit, -pitch.deflection_limit), here):
        assert effector.hinge_moment(state.dynamic_pressure, state.mach, alpha, delta) == \
            pytest.approx(expected, rel=1e-9)


def test_an_unstable_airframe_is_lost_alone_and_held_by_scheduled_gains():
    """The dry CG moved 0.25 m aft puts the CP ahead of the CG."""
    pilot = autopilot(start=0.5, rate=10.0, final=90.0)
    runs = fly("small", pilot, dry_cg_shift=0.25)
    alone = runs[UNCONTROLLED]
    assert alone.flight.stop_reason == "control_lost" and alone.flight.apogee is None
    assert alone.lost_at == alone.flight.samples[-1].time < 1.0
    assert abs(alone.flight.samples[-1].alpha) > 30.0 * DEG
    assert {"UNSTABLE_IN_FLIGHT", "LOOP_UNSTABLE_IN_FLIGHT"} <= codes(alone)
    for kind in (PID, LQR):                         # gains fixed at the design point
        assert runs[kind].lost_at is not None and runs[kind].flight.apogee is None
    for kind in (PID_SCHEDULED, LQR_SCHEDULED):
        assert runs[kind].lost_at is None and runs[kind].flight.completed
        assert runs[kind].max_error < 1.0 * DEG


def test_a_flight_that_turns_tail_first_ends_there():
    """Below 10 % of the peak q the 30 deg rule is silent; beyond 90 deg is not a climb."""
    run = fly("small", autopilot(start=0.5, rate=10.0, final=90.0), dry_cg_shift=0.25,
              only=PID)[PID]
    last = run.flight.samples[-1]
    assert abs(last.alpha) > 90.0 * DEG
    assert last.dynamic_pressure < 0.10 * max(s.dynamic_pressure for s in run.flight.samples)


def test_full_deflection_that_cannot_balance_alpha_is_said():
    """Wie's condition M_delta delta_max > M_alpha alpha_max, broken at rail exit."""
    runs = fly("small", autopilot(start=0.5, rate=10.0, final=90.0), dry_cg_shift=0.3)
    run = runs[PID_SCHEDULED]
    assert run.lost_at is not None and "CONTROL_AUTHORITY_SHORT" in codes(run)
    first = run.loop[0]
    assert not first.airframe_stable and first.alpha > first.trim_alpha
    assert runs[LQR_SCHEDULED].flight is None
    assert codes(runs[LQR_SCHEDULED]) == {"GAIN_TABLE_NOT_SOLVED"}
    assert "lost control" in runs[LQR_SCHEDULED].diagnostics[0].message


def test_a_strong_wind_at_rail_exit_is_not_a_loss_of_control():
    """25 m/s across a 20 m/s exit: alpha starts far above 30 deg and falls at once."""
    runs = fly("small", autopilot(rate=10.0, final=90.0), wind_speed=25.0, only=PID)
    for run in runs.values():
        assert abs(run.flight.rail_exit_alpha) > 40.0 * DEG
        assert run.lost_at is None
        assert "ANGLE_OF_ATTACK_ABOVE_LINEAR" in codes(run)


def test_a_weak_actuator_is_reported():
    vehicle, control, pitch, _ = upstream("small")
    pilot = autopilot(start=0.5, rate=10.0, final=90.0)
    weak = Actuator(0.01, 300.0 * DEG, 8.0)
    runs = fly_controllers(vehicle, example_flight_inputs("small"), control, pitch, weak, pilot)
    next(runs)
    assert "ACTUATOR_TORQUE_SHORT" in codes(next(runs))


# -- the attitude program and the refusals -------------------------------------------


def test_the_attitude_program_turns_at_its_rate_and_stays():
    p = AttitudeProgram(2.0, 10.0 * DEG, 60.0 * DEG)
    rail = 85.0 * DEG
    assert p.at(0.0, rail) == p.at(2.0, rail) == rail
    assert p.at(3.0, rail) == pytest.approx(75.0 * DEG)
    assert p.at(4.6, rail) == p.at(50.0, rail) == 60.0 * DEG
    up = AttitudeProgram(0.0, 10.0 * DEG, 90.0 * DEG)
    assert up.at(0.25, rail) == pytest.approx(87.5 * DEG)
    assert up.at(1.0, rail) == 90.0 * DEG


@pytest.mark.parametrize(("change", "words"), [
    ({"start": -1.0}, "starts at ignition"),
    ({"start": math.nan}, "starts at ignition"),
    ({"rate": -1.0}, "turn rate of zero or more"),
    ({"rate": 0.0, "final": 80.0}, "turn rate above zero"),
    ({"rate": 1.0, "final": 0.0}, "final attitude"),
    ({"rate": 1.0, "final": 91.0}, "final attitude"),
    ({"limit": 0.9}, "schedule factor"),
    ({"limit": math.inf}, "schedule factor"),
    ({"k_t": -0.1}, "anti-windup")])
def test_invalid_statements_are_refused_before_any_flight(change, words):
    vehicle, control, pitch, actuator = upstream("small")
    inputs = example_flight_inputs("small")
    pilot = autopilot(**change)
    errors = check_autopilot(vehicle, inputs, control, pitch, pilot)
    assert [e.code for e in errors] == ["AUTOPILOT_INPUT_INVALID"]
    assert words in errors[0].message
    with pytest.raises(ValueError, match="State"):
        next(fly_controllers(vehicle, inputs, control, pitch, actuator, pilot))


def test_a_thrust_vector_needs_a_stated_gimbal():
    vehicle, control, pitch, _ = upstream("large")
    bare = dataclasses.replace(control, thrust_vector=None)
    errors = check_autopilot(vehicle, example_flight_inputs("large"), bare, pitch, autopilot())
    assert "gimbal" in errors[0].message


def test_the_launch_statements_are_checked_too():
    vehicle, control, pitch, _ = upstream("small")
    inputs = dataclasses.replace(example_flight_inputs("small"), rail_length=0.0)
    errors = check_autopilot(vehicle, inputs, control, pitch, autopilot())
    assert [e.code for e in errors] == ["FLIGHT_INPUT_INVALID"]
