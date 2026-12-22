"""AER-12: loop margins, the gain map and the design rule.

Oracles: the return-difference identity against the closed-loop matrices of
AER-5 and AER-11, a worked example of *Feedback Systems*, stability read from
eigenvalues at the margins found, the Kalman inequality of an LQR, a second
order loop with a known overshoot, AER-5's own step response, and a random
search that must not beat the rule.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest
from test_controlled_flight import codes, upstream  # same directory
from test_motor_loop import spec

from rocketforge.core.result import Status
from rocketforge.engine.vehicle import EXAMPLE_PITCH
from rocketforge.engineering.vehicle import (
    Actuator,
    PidGains,
    analyse_pitch,
    bryson_weights,
    design_pitch_pid,
    evaluate_pid,
)
from rocketforge.engineering.vehicle import pid_design as design
from rocketforge.engineering.vehicle.pitch_control import closed_loop_matrix, servo_loop_matrix

CASES = {"small": ("small", "fins", None), "small servo": ("small", "fins", "servo"),
         "large tvc": ("large", "tvc", None), "large servo": ("large", "fins", "servo")}


def solve(name, integral_time=2.0, limit=2.0, stated=True, **changes):
    key, effector, kind = CASES[name]
    vehicle, control, _, actuator = upstream(key, effector)
    p = EXAMPLE_PITCH[key]
    return design_pitch_pid(
        vehicle, control, changes.get("actuator", actuator), changes.get("effector", effector),
        p["time"], changes.get("step", p["step"]), integral_time, limit,
        PidGains(*p["pid"]) if stated else None, bryson_weights(*p["lqr_max"]), None,
        changes.get("motor", spec(key, kind) if kind else None))


@pytest.fixture(scope="module")
def solved():
    return {name: solve(name) for name in CASES}


@pytest.fixture(scope="module", params=CASES)
def case(request, solved):
    return solved[request.param].value


def scaled(plant, factor):
    return dataclasses.replace(plant, b=plant.b * factor)


def growth(plant, gains):
    return float(np.linalg.eigvals(design._pid_matrix(plant, *gains)).real.max())


def triple(g):
    return g.kp, g.ki, g.kd


# -- the loop ----------------------------------------------------------------------------------


def test_the_loop_is_the_return_difference_of_the_accepted_closed_loops(solved):
    """1 + L(s) = det(sI - A_closed)/det(sI - A_open), with the matrices of AER-5 and AER-11."""
    points = 1j * np.array([0.3, 2.0, 17.0, 71.0, 400.0])
    gains = PidGains(0.7, 0.4, 0.05)
    k = np.array([1.3, -0.2, 0.09, 0.4])
    for name, solution in solved.items():
        d = solution.value
        key, effector, kind = CASES[name]
        if kind:
            vehicle, control, _, _ = upstream(key, effector)
            drive, load = design.panel_drive(vehicle, control, spec(key, kind))
            pid = servo_loop_matrix(d.model, spec(key, kind), drive.inertia, load, pid=gains)
            lqr = servo_loop_matrix(d.model, spec(key, kind), drive.inertia, load, k=k)
        else:
            pid = closed_loop_matrix(d.model, d.lag, pid=gains)
            lqr = closed_loop_matrix(d.model, d.lag, k=k)
        plant = d.design.plant
        report = evaluate_pid(plant, gains, 0.1)
        assert np.sort_complex(np.array(report.poles)) == pytest.approx(
            np.sort_complex(np.linalg.eigvals(pid)), rel=1e-6)
        fed = design.evaluate_state_feedback(plant, k, 0.1)
        assert np.sort_complex(np.array(fed.poles)) == pytest.approx(
            np.sort_complex(np.linalg.eigvals(lqr)), rel=1e-6)
        loop = design._pid_loop(plant, gains)
        for s in points:
            def det(m, s=s):
                return np.linalg.det(s * np.eye(len(m)) - m)
            expected = det(pid) / (s * det(plant.a))
            assert 1.0 + loop(np.array([s.imag]))[0] == pytest.approx(expected, rel=1e-6)


def test_the_worked_example_of_feedback_systems():
    """Example 9.8: stability margin 0.27, phase margin 70 degrees."""
    def loop(w):
        s = 1j * np.asarray(w)
        return 0.38 * (s * s + 0.1 * s + 0.55) / (s * (s + 1.0) * (s * s + 0.06 * s + 0.5))

    m = design.margins_of(loop, True, np.roots([1.0, 1.06, 0.56, 0.5, 0.0]))
    assert 1.0 / m.sensitivity == pytest.approx(0.27, abs=0.005)
    assert math.degrees(m.phase) == pytest.approx(70.0, abs=0.5)
    # the phase only tends to -180 degrees, so no gain makes this loop oscillate
    assert m.gain_up == math.inf


def test_a_second_order_loop_overshoots_as_the_textbook_says():
    """K/(s(s + 2 zeta wn)) closed: exp(-pi zeta/sqrt(1 - zeta^2)) and the 2 % time."""
    zeta, wn = 0.5, 3.0
    a = np.zeros((4, 4))
    a[0, 2], a[2, 2] = 1.0, -2.0 * zeta * wn
    a[1, 1] = a[3, 3] = -50.0                  # two idle states
    plant = design.Plant(a, np.array([0.0, 0.0, wn * wn, 0.0]), 1.0)
    r = evaluate_pid(plant, PidGains(1.0, 0.0, 0.0), 6.0)
    assert r.margins.stable
    assert r.overshoot == pytest.approx(math.exp(-math.pi * zeta / math.sqrt(1 - zeta ** 2)),
                                        abs=1e-4)
    wd, t = wn * math.sqrt(1 - zeta ** 2), np.linspace(0.0, 6.0, 200001)
    y = 1.0 - np.exp(-zeta * wn * t) * (np.cos(wd * t) + zeta * wn / wd * np.sin(wd * t))
    assert r.settling_time == pytest.approx(t[np.flatnonzero(np.abs(y - 1) > 0.02)[-1]], abs=0.02)
    # crossover and phase margin of the same loop, closed form
    size = math.sqrt(math.sqrt(1 + 4 * zeta ** 4) - 2 * zeta ** 2)
    assert r.margins.crossovers == pytest.approx((wn * size,), rel=1e-9)
    assert r.margins.phase == pytest.approx(math.atan2(2 * zeta, size), rel=1e-6)
    assert r.margins.delay == pytest.approx(r.margins.phase / (wn * size), rel=1e-9)


# -- margins against the closed loop ------------------------------------------------------------


def test_the_gain_margin_is_where_the_poles_cross(case):
    for report in (case.designed, case.nichols):
        up, plant, g = report.margins.gain_up, case.design.plant, triple(report.gains)
        assert growth(plant, g) < 0.0
        if math.isinf(up):
            assert growth(scaled(plant, 1e4), g) < 1e-9 * 1e4
            continue
        assert growth(scaled(plant, up * 0.999), g) < 0.0 < growth(scaled(plant, up * 1.001), g)


def test_the_delay_margin_brings_the_curve_onto_minus_one(case):
    m = case.designed.margins
    loop = design._pid_loop(case.design.plant, case.designed.gains)
    w = np.array(m.crossovers)
    moved = np.abs(1.0 + loop(w) * np.exp(-1j * w * m.delay))
    assert moved.min() == pytest.approx(0.0, abs=1e-6)
    turned = np.abs(1.0 + loop(w) * np.exp(-1j * m.phase))
    assert turned.min() == pytest.approx(0.0, abs=1e-6)
    # and no smaller delay does
    wide = np.geomspace(w.min() / 50, w.max() * 50, 20000)
    for part in (0.25, 0.5, 0.75, 0.95):
        assert np.abs(1.0 + loop(wide) * np.exp(-1j * wide * part * m.delay)).min() > 0.01


def test_the_sensitivity_limit_guarantees_its_two_margins(case):
    for report in (case.designed, case.nichols):
        m = report.margins
        assert m.phase >= 2.0 * math.asin(0.5 / m.sensitivity) - 1e-9
        assert m.gain_up >= m.sensitivity / (m.sensitivity - 1.0) - 1e-9


def test_a_critical_gain_oscillates_with_its_period(case):
    k_c, t_c = case.critical
    poles = np.linalg.eigvals(design._pid_matrix(case.design.plant, k_c, 0.0, 0.0))
    ringing = poles[np.argmin(abs(poles - 1j * math.tau / t_c))]
    assert ringing == pytest.approx(1j * math.tau / t_c, rel=1e-6, abs=1e-6)
    g = case.nichols.gains
    assert triple(g) == pytest.approx((0.6 * k_c, 1.2 * k_c / t_c, 0.075 * k_c * t_c))


def test_an_lqr_never_comes_closer_than_one(solved):
    """Kalman: |1 + L| >= 1 behind the plant it was solved for; not behind another one."""
    for name in ("small", "large tvc"):
        assert solved[name].value.lqr.margins.sensitivity <= 1.0 + 1e-6
    assert not solved["small servo"].value.lqr.margins.stable
    assert solved["large servo"].value.lqr.margins.sensitivity > 1.005


def test_an_unstable_loop_states_no_margin(solved):
    m = solved["small servo"].value.stated.margins
    assert not m.stable
    assert (m.gain_up, m.gain_down, m.phase, m.delay) == (None,) * 4
    r = solved["small servo"].value.stated
    assert r.overshoot is None and r.settling_time is None
    assert abs(r.theta[-1]) > design.RUNAWAY > max(abs(v) for v in r.theta[:-1])


# -- the step response --------------------------------------------------------------------------


def test_the_step_response_is_the_one_of_pitch_control():
    """AER-5 integrates the same loop with limits; none is reached with these gains."""
    vehicle, control, _, actuator = upstream("small", "fins")
    p = EXAMPLE_PITCH["small"]
    gains = PidGains(0.54, 0.27, 0.033)
    pitch = analyse_pitch(vehicle, control, actuator, "fins", p["time"], gains,
                          bryson_weights(*p["lqr_max"]), p["step"], p["gust"]).value
    theirs = next(r for r in pitch.responses if r.controller == "PID" and r.scenario == "step")
    assert theirs.limited_fraction == 0.0
    mine = evaluate_pid(design.plant_with_lag(pitch.model, pitch.lag), gains, 4.0)
    at = [t for t in theirs.time if t < 4.0]
    here = np.interp(at, mine.time, mine.theta) * p["step"]
    assert here == pytest.approx(np.array(theirs.theta[:len(at)]), abs=2e-3 * p["step"])
    moved = np.interp(at, mine.time, mine.delta) * p["step"]
    assert moved == pytest.approx(np.array(theirs.delta[:len(at)]), abs=5e-3 * p["step"])


def test_peak_values_and_the_first_command(case):
    r = case.designed
    assert r.theta[0] == r.delta[0] == 0.0
    assert r.peak_delta == max(abs(v) for v in r.delta)
    slope = np.gradient(np.array(r.delta), np.array(r.time))
    assert r.peak_rate >= np.abs(slope).max() * 0.98
    if case.motor == "":                       # the lag starts at command/tau
        assert r.peak_rate == pytest.approx(r.gains.kp / case.lag, rel=1e-9)


# -- the map and the rule -----------------------------------------------------------------------


def test_the_map_holds_the_distance_and_its_sign(case):
    m = case.design.map
    rng = np.random.default_rng(12)
    for _ in range(12):
        i, j = int(rng.integers(1, len(m.kp))), int(rng.integers(0, len(m.kd)))
        gains = PidGains(m.kp[i], m.kp[i] / case.design.integral_time, m.kd[j])
        r = evaluate_pid(case.design.plant, gains, 0.1)
        sign = 1.0 if growth(case.design.plant, triple(gains)) < 0.0 else -1.0
        assert m.distance[i][j] == pytest.approx(sign / r.margins.sensitivity, abs=0.01)


def test_the_design_meets_its_limits(case):
    d, g = case.design, case.design.gains
    assert g.ki == pytest.approx(g.kp / d.integral_time)
    assert 0.0 <= g.kd <= 0.25 * d.integral_time * g.kp * (1 + 1e-12)
    assert case.designed.margins.stable
    assert case.designed.margins.sensitivity <= d.sensitivity_limit * 1.001
    assert g.kp * case.step <= case.deflection_limit * (1 + 1e-12)
    if d.limited_by == "sensitivity":
        assert case.designed.margins.sensitivity == pytest.approx(d.sensitivity_limit, rel=2e-3)
    else:
        assert g.kp * case.step == pytest.approx(case.deflection_limit, rel=1e-12)


def test_the_two_examples_are_held_by_different_limits(solved):
    assert solved["small"].value.design.limited_by == "sensitivity"
    assert solved["small servo"].value.design.limited_by == "sensitivity"
    assert solved["large tvc"].value.design.limited_by == "deflection"
    assert solved["large servo"].value.design.limited_by == "deflection"


@pytest.mark.parametrize("name", ["small", "small servo"])
def test_no_random_gains_beat_the_rule(name, solved):
    d = solved[name].value.design
    rng = np.random.default_rng(7)
    kp = d.gains.kp * np.exp(rng.uniform(math.log(1.01), math.log(d.kp_limit / d.gains.kp), 3000))
    td = 0.25 * d.integral_time * np.exp(rng.uniform(math.log(1e-4), 0.0, 3000))
    kp[:1000] = d.gains.kp * rng.uniform(1.005, 1.1, 1000)
    td[:1000] = d.gains.kd / d.gains.kp * rng.uniform(0.3, 3.0, 1000)
    for part in range(0, 3000, 500):
        s = slice(part, part + 500)
        distance = design._distances(d.plant, kp[s], kp[s] * td[s], d.integral_time, 3000)
        assert distance.max() < 1.0 / d.sensitivity_limit


def test_at_the_deflection_limit_the_derivative_is_the_calmest(solved):
    d = solved["large tvc"].value.design
    kds = np.linspace(0.0, 0.25 * d.integral_time * d.gains.kp, 4000)
    row = design.gain_map(d.plant, [d.gains.kp], kds, d.integral_time, 2000)[0]
    assert kds[int(np.argmax(row))] == pytest.approx(d.gains.kd, rel=0.02)
    assert row.max() <= 1.0 / solved["large tvc"].value.designed.margins.sensitivity + 1e-4


def test_the_stated_gains_do_not_change_the_design(solved):
    for name in ("small", "small servo"):
        alone = solve(name, stated=False).value
        assert alone.design.gains == solved[name].value.design.gains
        assert alone.stated is None and alone.designed is not None


def test_a_tighter_limit_gives_a_slower_loop():
    loose, tight = solve("small", limit=2.0).value, solve("small", limit=1.4).value
    assert tight.design.gains.kp < 0.5 * loose.design.gains.kp
    assert tight.designed.margins.sensitivity == pytest.approx(1.4, rel=2e-3)
    assert tight.designed.margins.phase > loose.designed.margins.phase


def test_a_shorter_integral_time_shortens_the_tail(solved):
    short = solve("small servo", integral_time=0.1)
    long = solved["small servo"]
    assert short.value.design.gains.kp == pytest.approx(long.value.design.gains.kp, rel=0.01)
    assert short.value.designed.settling_time < 0.3 * long.value.designed.settling_time
    assert "INTEGRAL_TAIL" in codes(long)


def test_the_servo_takes_most_of_the_stable_region_away(solved):
    d = solved["small servo"].value
    own = np.array(d.design.map.distance) > 0.0
    lagged = np.array(d.stated_map.distance) > 0.0
    assert own.sum() < 0.45 * lagged.sum()
    assert solved["small"].value.stated_map is None
    assert d.design.gains.kp < 0.5 * solved["small"].value.design.gains.kp


def test_the_axes_show_the_stated_and_the_designed_point(case):
    m = case.design.map
    for g in (case.stated.gains, case.design.gains):
        assert m.kp[0] == m.kd[0] == 0.0
        assert g.kp < m.kp[-1] and g.kd < m.kd[-1]


def test_the_walk_climbs_to_the_edge_with_the_calmest_derivative(case):
    d = case.design
    kp = [g.kp for g in d.ridge]
    assert kp == sorted(kp) and kp[-1] == pytest.approx(d.map.kp[-1])
    assert all(g.ki == pytest.approx(g.kp / d.integral_time) for g in d.ridge)
    g = d.ridge[20]
    others = design.gain_map(d.plant, [g.kp], np.linspace(0.0, d.map.kd[-1], 40)[
        np.linspace(0.0, d.map.kd[-1], 40) <= 0.25 * d.integral_time * g.kp], d.integral_time)
    here = design.gain_map(d.plant, [g.kp], [g.kd], d.integral_time)[0, 0]
    assert here >= others.max() - 0.01 or here < 0.0


# -- the vehicle, notes and refusals ------------------------------------------------------------


def test_a_stepper_is_designed_on_the_stated_actuator(solved):
    s = solve("small", motor=spec("small", "stepper"))
    assert s.value.motor == "stepper" and s.value.stated_map is None
    assert s.value.design.gains == solved["small"].value.design.gains
    assert "STEPPER_HAS_NO_LINEAR_LOOP" in codes(s)


def test_the_notes_say_what_the_numbers_do_not(solved):
    assert solved["small"].status is Status.OK
    assert {"STATED_GAINS_PAST_LIMIT", "SEVERAL_CROSSOVERS"} <= codes(solved["small"])
    assert solved["small servo"].status is Status.OK_WITH_WARNINGS
    assert {"STATED_GAINS_UNSTABLE", "LQR_UNSTABLE_BEHIND_SERVO"} <= codes(solved["small servo"])
    assert {"DESIGN_HELD_BY_DEFLECTION", "DESIGN_RATE_DEMAND"} <= codes(solved["large tvc"])
    assert "STATED_GAINS_PAST_LIMIT" not in codes(solved["large tvc"])


def test_the_rate_limit_is_the_one_of_what_moves_the_panel(solved):
    small, servo = solved["small"].value, solved["small servo"].value
    assert small.rate_limit == upstream("small", "fins")[3].rate
    assert servo.rate_limit == spec("small", "servo").no_load_speed != small.rate_limit


def test_restating_changes_only_the_stated_loop(solved):
    before = solved["small servo"]
    after = design.restate(before.value, before.value.design.gains)
    assert after.value.design is before.value.design
    assert after.value.stated.margins == before.value.designed.margins
    assert "STATED_GAINS_UNSTABLE" not in codes(after)


def test_no_gains_keep_an_impossible_limit():
    s = solve("small", limit=1.0 + 1e-6)
    assert s.value.design.gains is None and s.value.designed is None
    assert s.value.design.limited_by == "" and "NO_GAINS_KEEP_LIMIT" in codes(s)
    assert s.value.stated is not None


@pytest.mark.parametrize("name, changes, code", [
    ("small", {"integral_time": 0.0}, "DESIGN_INPUT_INVALID"),
    ("small", {"integral_time": math.nan}, "DESIGN_INPUT_INVALID"),
    ("small", {"limit": 1.0}, "DESIGN_INPUT_INVALID"),
    ("small", {"limit": math.inf}, "DESIGN_INPUT_INVALID"),
    ("small", {"step": 0.0}, "DESIGN_INPUT_INVALID"),
    ("small", {"effector": "flaps"}, "DESIGN_INPUT_INVALID"),
    ("small", {"actuator": Actuator(1.0, None, 1.0)}, "ACTUATOR_NOT_STATED"),
    ("large tvc", {"motor": spec("large", "servo")}, "MOTOR_NEEDS_FINS"),
])
def test_refusals(name, changes, code):
    s = solve(name, **changes)
    assert s.value is None and s.status is Status.NO_SOLUTION and code in codes(s)


def test_a_thrust_vector_needs_its_gimbal():
    vehicle, control, _, actuator = upstream("large", "tvc")
    bare = dataclasses.replace(control, thrust_vector=None)
    s = design_pitch_pid(vehicle, bare, actuator, "tvc", 20.0, 0.03, 2.0, 2.0)
    assert s.value is None and "DESIGN_INPUT_INVALID" in codes(s)
    burnt = design_pitch_pid(vehicle, control, actuator, "tvc", 1e4, 0.03, 2.0, 2.0)
    assert burnt.value is None and "NO_CONTROL_MOMENT" in codes(burnt)
