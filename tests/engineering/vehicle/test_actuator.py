"""AER-10 fin actuators: a DC servo and a hybrid stepper against the hinge load."""

from __future__ import annotations

import dataclasses
import math

import pytest

from rocketforge.core.result import Status
from rocketforge.engine.vehicle import EXAMPLE_ACTUATORS, EXAMPLE_CONTROL, EXAMPLE_VEHICLES
from rocketforge.engineering.vehicle import (
    ControlSurface,
    FlightCondition,
    ServoSpec,
    StepperSpec,
    analyse_actuators,
    analyse_control,
    panel_inertia,
    panel_load,
    servo_bandwidth,
    servo_torque,
    stepper_current,
    stepper_torque,
)
from rocketforge.engineering.vehicle import actuator as act


def _control(key="small", hinge=None, alpha=None):
    vehicle = EXAMPLE_VEHICLES[key]()
    c = EXAMPLE_CONTROL[key]
    mach, altitude, a = c["condition"]
    if alpha is not None:
        a = alpha
    surface = ControlSurface(c["fin_index"], c["hinge_m"] if hinge is None else hinge,
                             c["max_deflection"])
    control = analyse_control(vehicle, surface, FlightCondition(mach, altitude, a))
    assert control.value is not None
    return vehicle, control.value, a


def _specs(key="small"):
    e = EXAMPLE_ACTUATORS[key]
    return ServoSpec(*e["servo"]), StepperSpec(*e["stepper"]), e["step"]


# -- load ---------------------------------------------------------------------


def _rectangle(vehicle, chord=0.08, span=0.06):
    fins = dataclasses.replace(vehicle.fin_sets[0], root_chord=chord, tip_chord=chord,
                               span=span, sweep_distance=0.0)
    return dataclasses.replace(vehicle, fin_sets=(fins,))


def test_a_rectangular_panel_turns_with_the_plate_inertia_of_the_textbook():
    vehicle = _rectangle(EXAMPLE_VEHICLES["small"]())
    fins = vehicle.fin_sets[0]
    sigma = fins.thickness * fins.material_density
    c, s = fins.root_chord, fins.span
    # About its mid-chord: m c^2 / 12; about its leading edge: m c^2 / 3.
    assert panel_inertia(vehicle, 0, c / 2.0) == pytest.approx(sigma * s * c ** 3 / 12.0,
                                                               rel=1e-12)
    assert panel_inertia(vehicle, 0, 0.0) == pytest.approx(sigma * s * c ** 3 / 3.0, rel=1e-12)


def test_a_swept_panel_adds_the_parallel_axis_term_of_its_sweep():
    vehicle = EXAMPLE_VEHICLES["small"]()
    fins = vehicle.fin_sets[0]
    # Shifting the hinge by d moves the inertia by m d^2 - 2 d (first moment):
    # the three values fit one parabola in the hinge position.
    vals = [panel_inertia(vehicle, 0, h) for h in (0.0, 0.03, 0.06)]
    second = vals[0] - 2.0 * vals[1] + vals[2]
    mass = fins.thickness * fins.material_density * fins.fin_area
    assert second == pytest.approx(2.0 * mass * 0.03 ** 2, rel=1e-9)


def test_the_hinge_line_meets_the_aer4_moments_at_full_deflection():
    vehicle, control, alpha = _control()
    load = panel_load(vehicle, control, alpha)
    d = control.surface.max_deflection
    cases = dict(control.hinge.moments)
    prefix = "M 0 CP" if load.arm_case == "M 0 CP" else f"M {control.state.mach:g} CP"
    assert load.hinge_offset + load.hinge_rate * d == pytest.approx(cases[f"{prefix}, +δ_max"])
    assert load.hinge_offset - load.hinge_rate * d == pytest.approx(cases[f"{prefix}, −δ_max"])
    assert max(abs(load.hinge_offset + s * load.hinge_rate * d) for s in (1, -1)) == \
        pytest.approx(control.hinge.design_moment)


def test_a_hinge_ahead_of_the_panel_cp_makes_the_load_push_outward():
    vehicle, control, alpha = _control(hinge=0.11)
    load = panel_load(vehicle, control, alpha)
    assert load.hinge_rate < 0.0
    servo, stepper, step = _specs()
    r = analyse_actuators(vehicle, control, alpha, step, servo, stepper)
    assert "HINGE_OVERBALANCED" in [d.code for d in r.diagnostics]


# -- DC servo -------------------------------------------------------------------


def test_the_servo_line_runs_from_stall_torque_to_no_load_speed():
    servo, _, _ = _specs()
    servo = dataclasses.replace(servo, current_limit=None)
    t0, i0 = servo_torque(servo, 1.0, 0.0)
    assert t0 == pytest.approx(servo.stall_torque)
    assert i0 == pytest.approx(servo.stall_torque * servo.no_load_speed
                               / (servo.efficiency * servo.supply_voltage))
    assert servo_torque(servo, 1.0, servo.no_load_speed)[0] == pytest.approx(0.0, abs=1e-12)
    assert servo_torque(servo, 0.5, 0.0)[0] == pytest.approx(0.5 * servo.stall_torque)
    # The output torque per ampere is eta V / omega_0 (T = eta N k_t i, N k_t = V/omega_0).
    for duty, speed in ((1.0, 2.0), (0.3, -1.0), (-0.7, 4.0)):
        t, i = servo_torque(servo, duty, speed)
        assert t == pytest.approx(servo.efficiency * servo.supply_voltage
                                  / servo.no_load_speed * i)


def test_a_current_limit_clips_the_torque():
    servo, _, _ = _specs()
    servo = dataclasses.replace(servo, current_limit=1.0)
    t, i = servo_torque(servo, 1.0, 0.0)
    assert i == pytest.approx(1.0)
    assert t == pytest.approx(servo.efficiency * servo.supply_voltage / servo.no_load_speed)


def test_the_bandwidth_is_where_the_loop_falls_three_decibels():
    k, c, j = 13.0, 0.25, 3e-3
    w = servo_bandwidth(k, c, j)

    def gain(x):
        return k / abs(complex(k - j * x * x, c * x))

    assert gain(w) == pytest.approx(1.0 / math.sqrt(2.0), rel=1e-12)
    assert gain(0.99 * w) > 1.0 / math.sqrt(2.0) > gain(1.01 * w)
    assert servo_bandwidth(-1.0, c, j) is None


def test_a_small_step_rings_like_the_second_order_loop():
    vehicle, control, _ = _control(alpha=0.0)
    servo, _, _ = _specs()
    servo = dataclasses.replace(servo, deadband=0.0, current_limit=None)
    step = math.radians(0.5)     # Kp e stays below full duty
    r = analyse_actuators(vehicle, control, 0.0, step, servo, None).value
    s = r.servo
    assert s.natural_frequency is not None and s.damping_ratio < 1.0
    z = s.damping_ratio
    expected = math.exp(-math.pi * z / math.sqrt(1.0 - z * z))
    assert s.metrics.overshoot == pytest.approx(expected, rel=0.03)
    # The air spring leaves the offset H_delta step / (T_s Kp + H_delta); the
    # last sample still rings by a few parts in 10^4 of the step.
    assert s.metrics.final_error == pytest.approx(s.steady_error, abs=5e-4 * step)
    assert s.steady_error == pytest.approx(r.load.hinge_rate * step / s.stiffness, rel=1e-9)


def test_the_example_servo_ends_at_its_small_signal_offset():
    vehicle, control, alpha = _control()
    servo, _, step = _specs()
    servo = dataclasses.replace(servo, deadband=0.0)
    s = analyse_actuators(vehicle, control, alpha, step, servo, None).value.servo
    assert s.metrics.final_error == pytest.approx(s.steady_error, rel=1e-3)
    assert s.metrics.peak_rate <= servo.no_load_speed * (1.0 + 1e-9)


def test_a_deadband_wider_than_the_offset_stops_the_panel_at_its_edge():
    vehicle, control, alpha = _control()
    servo, _, step = _specs()
    wide = dataclasses.replace(servo, deadband=math.radians(3.0))
    s = analyse_actuators(vehicle, control, alpha, step, wide, None).value.servo
    # Without the deadband the panel ends 1.5 deg short; with it, inside the band
    # the duty is zero and the air spring walks it back to the edge.
    assert s.steady_error < wide.deadband
    assert s.metrics.final_error == pytest.approx(wide.deadband, rel=0.05)


def test_settling_is_the_last_exit_from_two_percent_of_the_step():
    vehicle, control, alpha = _control()
    servo, _, step = _specs()
    s = analyse_actuators(vehicle, control, alpha, step, servo, None).value.servo
    final = s.angles[-1]
    outside = [t for t, d in zip(s.times, s.angles) if abs(d - final) > 0.02 * step]
    assert s.metrics.settling_time == pytest.approx(outside[-1])
    assert abs(final - step) > 0.02 * step       # the band is about the final angle


def test_the_servo_equivalent_actuator_is_its_line_and_its_loop():
    vehicle, control, alpha = _control()
    servo, _, step = _specs()
    r = analyse_actuators(vehicle, control, alpha, step, servo, None).value
    s, load = r.servo, r.load
    assert s.equivalent.torque == pytest.approx(min(
        servo.stall_torque, servo.efficiency * servo.supply_voltage / servo.no_load_speed
        * servo.current_limit))
    assert s.equivalent.rate == pytest.approx(
        servo.no_load_speed * (1.0 - load.design_moment / servo.stall_torque))
    assert s.equivalent.bandwidth == pytest.approx(s.bandwidth)


def test_a_weak_servo_is_reported_short_and_stalls():
    vehicle, control, alpha = _control()
    servo, _, step = _specs()
    weak = dataclasses.replace(servo, stall_torque=0.3)
    r = analyse_actuators(vehicle, control, alpha, step, weak, None)
    assert "SERVO_TORQUE_SHORT" in [d.code for d in r.diagnostics]
    assert r.value.servo.rate_at_load == 0.0
    assert r.value.servo.equivalent.rate is None


def test_a_loop_weaker_than_an_overbalanced_hinge_runs_to_the_stop():
    vehicle, control, alpha = _control(hinge=0.11)
    servo, _, step = _specs()
    loose = dataclasses.replace(servo, kp=0.05, deadband=0.0)
    r = analyse_actuators(vehicle, control, alpha, step, loose, None)
    assert "SERVO_LOOP_UNSTABLE" in [d.code for d in r.diagnostics]
    s = r.value.servo
    assert s.bandwidth is None and s.natural_frequency is None
    assert max(abs(a) for a in s.angles) == pytest.approx(control.surface.max_deflection)


def test_the_current_limit_is_reported_when_it_is_reached():
    vehicle, control, alpha = _control()
    servo, _, step = _specs()
    r = analyse_actuators(vehicle, control, alpha, step,
                          dataclasses.replace(servo, current_limit=1.0), None)
    assert "SERVO_CURRENT_LIMITED" in [d.code for d in r.diagnostics]
    assert r.value.servo.peak_current == pytest.approx(1.0)


# -- stepper --------------------------------------------------------------------


def test_the_stepper_current_closes_the_phase_voltage_balance():
    _, stepper, _ = _specs()
    assert stepper_current(stepper, 0.0) == pytest.approx(
        min(stepper.drive_current, stepper.supply_voltage / stepper.phase_resistance))
    k_m = stepper.holding_torque / stepper.drive_current
    n_r = stepper.full_steps / 4
    for w in (30.0, 50.0, 70.0):
        i = stepper_current(stepper, w)
        assert 0.0 < i < stepper.drive_current
        lhs = (i * stepper.phase_resistance + k_m * w) ** 2 + (i * n_r * w
                                                                * stepper.phase_inductance) ** 2
        assert lhs == pytest.approx(stepper.supply_voltage ** 2, rel=1e-9)
        assert stepper_torque(stepper, w) == pytest.approx(k_m * i)
    speeds = [2.0 * n for n in range(50)]
    torques = [stepper_torque(stepper, w) for w in speeds]
    assert all(a >= b for a, b in zip(torques, torques[1:]))
    assert stepper_torque(stepper, stepper.supply_voltage / k_m) == 0.0


def test_a_low_supply_cannot_reach_the_drive_current():
    _, stepper, _ = _specs()
    low = dataclasses.replace(stepper, supply_voltage=2.0)
    assert stepper_current(low, 0.0) == pytest.approx(2.0 / stepper.phase_resistance)
    vehicle, control, alpha = _control()
    r = analyse_actuators(vehicle, control, alpha, math.radians(2.0), None, low)
    assert "STEPPER_VOLTAGE_LOW" in [d.code for d in r.diagnostics]


def test_the_trapezoid_reaches_its_target_and_peaks_at_the_rate():
    position, total = act._profile(1000, 4000.0, 40000.0)
    assert position(total) == 1000 and position(total + 1.0) == 1000
    assert position(total / 2.0) == pytest.approx(500.0)
    mid = (position(total / 2.0 + 1e-4) - position(total / 2.0 - 1e-4)) / 2e-4
    assert mid == pytest.approx(4000.0, rel=1e-6)
    short, t_short = act._profile(-40, 4000.0, 40000.0)       # never reaches the rate
    assert t_short == pytest.approx(2.0 * math.sqrt(40 / 40000.0))
    assert short(t_short) == -40


def test_the_stepper_moves_in_microsteps_and_holds_with_the_load_angle():
    vehicle, control, alpha = _control()
    _, stepper, step = _specs()
    m = act._stepper(stepper, panel_load(vehicle, control, alpha), step, 1.0)   # rings out
    micro = 2.0 * math.pi / stepper.full_steps / stepper.microsteps
    assert m.commanded_steps == round(step * stepper.gear_ratio / micro)
    assert m.microstep_angle == pytest.approx(micro / stepper.gear_ratio)
    assert m.rotor_teeth == 50
    assert m.holding_torque == pytest.approx(
        stepper.efficiency * stepper.gear_ratio * stepper.holding_torque)
    assert m.lost_steps == 0
    # At rest the rotor lags until T_H sin(N_r e) carries the hinge load.
    assert m.metrics.final_error == pytest.approx(m.commands[-1] - m.angles[-1], abs=1e-12)
    assert m.commands[-1] - m.angles[-1] == pytest.approx(m.static_error, rel=1e-4)
    # The load reaches the motor through the gearbox as H / (eta N).
    load = panel_load(vehicle, control, alpha)
    e_m = m.static_error * stepper.gear_ratio
    theta = m.commands[-1] * stepper.gear_ratio - e_m
    hinge = load.hinge_offset + load.hinge_rate * theta / stepper.gear_ratio
    assert stepper_torque(stepper, 0.0) * math.sin(m.rotor_teeth * e_m) == pytest.approx(
        hinge / (stepper.efficiency * stepper.gear_ratio), rel=1e-9)


def test_the_stepper_rings_at_its_tooth_frequency():
    _, stepper, _ = _specs()
    vehicle, control, alpha = _control()
    load = panel_load(vehicle, control, alpha)
    m = act._stepper(stepper, load, math.radians(1.0), 0.05)
    j = stepper.rotor_inertia + load.panel_inertia / stepper.gear_ratio ** 2
    assert m.natural_frequency == pytest.approx(
        math.sqrt(stepper.full_steps / 4 * stepper.holding_torque / j))


def test_a_step_rate_beyond_pull_out_loses_steps_for_good():
    vehicle, control, alpha = _control()
    _, stepper, step = _specs()
    fast = dataclasses.replace(stepper, max_step_rate=20000.0, step_acceleration=4.0e6)
    r = analyse_actuators(vehicle, control, alpha, step, None, fast)
    m = r.value.stepper
    assert m.lost_steps > 0
    assert m.peak_load_angle > math.pi
    assert "STEPPER_STEPS_LOST" in [d.code for d in r.diagnostics]
    # Lost steps come in whole electrical cycles: four full steps each.
    assert m.lost_steps % 4 == 0


def test_the_stepper_equivalent_actuator_reads_the_pull_out_curve():
    vehicle, control, alpha = _control()
    _, stepper, step = _specs()
    m = analyse_actuators(vehicle, control, alpha, step, None, stepper).value.stepper
    load = control.hinge.design_moment
    w = m.rate_at_load * stepper.gear_ratio
    assert stepper.efficiency * stepper.gear_ratio * stepper_torque(stepper, w) == \
        pytest.approx(load, rel=1e-6)
    assert m.equivalent.torque == pytest.approx(m.holding_torque)
    assert m.equivalent.rate == pytest.approx(min(m.rate_at_load, m.max_rate))
    assert m.equivalent.bandwidth == pytest.approx(0.35 / m.metrics.rise_time)
    assert m.max_rate == pytest.approx(stepper.max_step_rate * 2.0 * math.pi
                                       / stepper.full_steps / stepper.gear_ratio)


def test_a_stepper_too_weak_to_hold_is_reported():
    vehicle, control, alpha = _control()
    _, stepper, step = _specs()
    weak = dataclasses.replace(stepper, holding_torque=0.05)
    r = analyse_actuators(vehicle, control, alpha, step, None, weak)
    assert "STEPPER_HOLD_SHORT" in [d.code for d in r.diagnostics]
    assert r.value.stepper.rate_at_load == 0.0


# -- the whole ------------------------------------------------------------------


@pytest.mark.parametrize("key", ["small", "large"])
def test_the_examples_settle_without_losing_steps(key):
    vehicle, control, alpha = _control(key)
    servo, stepper, step = _specs(key)
    r = analyse_actuators(vehicle, control, alpha, step, servo, stepper)
    assert r.status in (Status.OK, Status.OK_WITH_WARNINGS)
    a = r.value
    assert a.servo.metrics.settling_time is not None
    assert a.stepper.metrics.settling_time is not None
    assert a.stepper.lost_steps == 0
    assert a.servo.max_torque > a.load.design_moment
    assert a.stepper.holding_torque > a.load.design_moment
    assert len(a.servo.times) <= act.RESPONSE_SAMPLES + 2
    assert a.servo.times[-1] == pytest.approx(a.duration)
    assert a.stepper.times[-1] == pytest.approx(a.duration)


@pytest.mark.parametrize("change, code", [
    (dict(step=0.0), "ACTUATOR_INPUT_INVALID"),
    (dict(step=math.radians(40.0)), "ACTUATOR_INPUT_INVALID"),
    (dict(servo=None, stepper=None), "ACTUATOR_NONE_STATED"),
    (dict(servo_field=("stall_torque", 0.0)), "ACTUATOR_INPUT_INVALID"),
    (dict(servo_field=("efficiency", 1.5)), "ACTUATOR_INPUT_INVALID"),
    (dict(servo_field=("kd", -0.1)), "ACTUATOR_INPUT_INVALID"),
    (dict(servo_field=("current_limit", -1.0)), "ACTUATOR_INPUT_INVALID"),
    (dict(stepper_field=("full_steps", 202)), "ACTUATOR_INPUT_INVALID"),
    (dict(stepper_field=("microsteps", 0)), "ACTUATOR_INPUT_INVALID"),
    (dict(stepper_field=("phase_inductance", 0.0)), "ACTUATOR_INPUT_INVALID"),
    (dict(stepper_field=("efficiency", 0.0)), "ACTUATOR_INPUT_INVALID"),
    (dict(stepper_field=("damping", -1.0)), "ACTUATOR_INPUT_INVALID"),
])
def test_refusals_name_the_field(change, code):
    vehicle, control, alpha = _control()
    servo, stepper, step = _specs()
    step = change.get("step", step)
    if "servo_field" in change:
        name, value = change["servo_field"]
        servo = dataclasses.replace(servo, **{name: value})
    if "stepper_field" in change:
        name, value = change["stepper_field"]
        stepper = dataclasses.replace(stepper, **{name: value})
    if "servo" in change:
        servo, stepper = change["servo"], change["stepper"]
    r = analyse_actuators(vehicle, control, alpha, step, servo, stepper)
    assert r.value is None and r.status is Status.NO_SOLUTION
    assert code in [d.code for d in r.diagnostics]


@pytest.mark.parametrize("degrees, steps", [
    (0.0, 0), (52.1, 0), (89.0, 0), (179.0, 0), (181.0, 4), (360.0, 4), (-52.1, 0), (-360.0, -4),
    (720.0 + 60.0, 8)])
def test_only_whole_electrical_cycles_are_lost(degrees, steps):
    assert act.lost_full_steps(math.radians(degrees)) == steps


def test_a_rotor_that_only_lags_under_its_load_has_lost_nothing():
    # A weak motor rests near 60 electrical degrees: more than half a full step
    # (45 degrees) behind, but inside the stable half cycle.
    vehicle, control, alpha = _control()
    _, stepper, _ = _specs()
    weak = dataclasses.replace(stepper, holding_torque=0.113)
    r = analyse_actuators(vehicle, control, alpha, math.radians(12.0), None, weak)
    m = r.value.stepper
    assert math.radians(45.0) < m.load_angles[-1] < math.radians(90.0)
    assert m.lost_steps == 0
    assert "STEPPER_STEPS_LOST" not in [d.code for d in r.diagnostics]
