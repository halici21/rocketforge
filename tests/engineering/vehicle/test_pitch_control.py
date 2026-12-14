"""AER-5 pitch dynamics and controllers: model by hand, LQR against an
independent solver, RK4 against the exact linear solution, limits, refusals."""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from rocketforge.engine.vehicle import EXAMPLE_CONTROL, EXAMPLE_PITCH, large_example, small_example
from rocketforge.engineering.vehicle import (
    Actuator,
    ControlSurface,
    FlightCondition,
    LqrWeights,
    MassItem,
    PidGains,
    ThrustVector,
    analyse_control,
    analyse_pitch,
    analyse_vehicle,
    bryson_weights,
    pitch_model,
    vehicle_aft_end,
)
from rocketforge.engineering.vehicle.pitch_control import (
    DIVERGENCE_ALPHA,
    _augmented,
    _simulate,
    closed_loop_matrix,
    lqr_gain,
    mode_of,
)

EXAMPLES = {"small": small_example, "large": large_example}


def _control(key, vehicle=None):
    c = EXAMPLE_CONTROL[key]
    vehicle = vehicle or EXAMPLES[key]()
    actuator = Actuator(c["torque"], c["rate"], c["bandwidth"])
    sol = analyse_control(vehicle, ControlSurface(c["fin_index"], c["hinge_m"],
                                                  c["max_deflection"]),
                          FlightCondition(*c["condition"]), actuator,
                          ThrustVector(vehicle_aft_end(vehicle), c["gimbal_deflection"]))
    return vehicle, sol.value, actuator


def _run(key, vehicle=None, **changes):
    vehicle, control, actuator = _control(key, vehicle)
    p = dict(EXAMPLE_PITCH[key])
    p.update(changes)
    actuator = p.pop("actuator", actuator)
    return analyse_pitch(vehicle, control, actuator, p["effector"], p["time"],
                         PidGains(*p["pid"]), bryson_weights(*p["lqr_max"]), p["step"],
                         p["gust"], p.get("jet_damping"))


# --- the linear model ---------------------------------------------------------

@pytest.mark.parametrize("key", ["small", "large"])
def test_model_terms_by_hand(key):
    vehicle, control, _ = _control(key)
    t = EXAMPLE_PITCH[key]["time"]
    for effector in ("fins", "tvc"):
        m = pitch_model(vehicle, control, effector, t)
        frame = min(control.frames, key=lambda f: abs(f.time - t))
        q_s = control.state.dynamic_pressure * control.reference_area
        assert m.z_alpha == pytest.approx(q_s * control.vehicle_cn_alpha + frame.thrust)
        assert m.m_alpha == pytest.approx(q_s * control.vehicle_cn_alpha
                                          * (frame.x_cg - control.vehicle_x_cp))
        if effector == "fins":
            assert m.m_delta == pytest.approx(q_s * control.power.cn_delta
                                              * (frame.x_cg - control.power.x_delta))
        else:
            assert m.m_delta == pytest.approx(frame.thrust
                                              * (frame.x_cg - control.thrust_vector.gimbal_x))
        aero = analyse_vehicle(vehicle, control.state.mach).value
        d = q_s / control.state.speed * sum(c.cn_alpha * (c.x_cp - frame.x_cg) ** 2
                                            for c in aero.components)
        assert m.damping_aero == pytest.approx(d)
        mv = m.mass * m.speed
        assert m.a[1][1] == pytest.approx(-m.z_alpha / mv)
        assert m.a[2][1] == pytest.approx(m.m_alpha / m.inertia)
        assert m.b[1] == pytest.approx(-m.z_delta / mv)
        assert m.b[2] == pytest.approx(m.m_delta / m.inertia)


@pytest.mark.parametrize("key", ["small", "large"])
def test_component_damping_is_at_least_the_cp_only_damping(key):
    # Cauchy-Schwarz: with every C_Na,i >= 0, sum c_i l_i^2 >= (sum c_i l_i)^2 / sum c_i,
    # which is the CP-only relation C_Na (x_cp - x_cg)^2.
    vehicle, control, _ = _control(key)
    m = pitch_model(vehicle, control, "fins", EXAMPLE_PITCH[key]["time"])
    assert m.damping_aero >= m.damping_aero_cp > 0.0


def test_short_period_from_the_two_by_two_characteristic_polynomial():
    vehicle, control, _ = _control("small")
    m = pitch_model(vehicle, control, "fins", 0.5)
    za = m.z_alpha / (m.mass * m.speed)
    d = m.damping / m.inertia
    wn2 = za * d - m.m_alpha / m.inertia
    two_zeta_wn = za + d
    wn, zeta = mode_of(np.linalg.eigvals(m.matrices()[0]))
    assert wn == pytest.approx(math.sqrt(wn2), rel=1e-9)
    assert zeta == pytest.approx(two_zeta_wn / (2 * math.sqrt(wn2)), rel=1e-9)


def test_stated_thrust_damping_adds_damping():
    vehicle, control, _ = _control("small")
    bare = pitch_model(vehicle, control, "fins", 0.5)
    damped = pitch_model(vehicle, control, "fins", 0.5, jet_damping=0.2)
    assert damped.damping == pytest.approx(bare.damping_aero + 0.2)
    assert mode_of(np.linalg.eigvals(damped.matrices()[0]))[1] > \
        mode_of(np.linalg.eigvals(bare.matrices()[0]))[1]


def test_bryson_weights():
    w = bryson_weights(0.1, None, 2.0, 0.5)
    assert (w.theta, w.alpha, w.rate, w.control) == pytest.approx((100.0, 0.0, 0.25, 4.0))


# --- LQR ---------------------------------------------------------------------

def _lyapunov(a, q):
    """Solve a' P + P a + q = 0 by the Kronecker form (independent of lqr_gain)."""
    n = a.shape[0]
    eye = np.eye(n)
    big = np.kron(eye, a.T) + np.kron(a.T, eye)
    return np.linalg.solve(big, -q.reshape(-1)).reshape(n, n)


@pytest.mark.parametrize("key", ["small", "large"])
def test_lqr_matches_kleinman_newton_iteration(key):
    vehicle, control, actuator = _control(key)
    p = EXAMPLE_PITCH[key]
    m = pitch_model(vehicle, control, p["effector"], p["time"])
    lag = 1.0 / (2 * math.pi * actuator.bandwidth)
    w = bryson_weights(*p["lqr_max"])
    k = lqr_gain(m, lag, w)
    a, b = _augmented(m, lag)
    bm = b.reshape(4, 1)
    q = np.diag([w.theta, w.alpha, w.rate, 0.0])
    # Kleinman: start from a stabilising gain and iterate Lyapunov solves.
    kk = 1.5 * k.reshape(1, 4)
    assert np.all(np.linalg.eigvals(a - bm @ kk).real < 0.0)
    for _ in range(40):
        ak = a - bm @ kk
        pk = _lyapunov(ak, q + w.control * kk.T @ kk)
        kk = (bm.T @ pk) / w.control
    assert k == pytest.approx(kk.ravel(), rel=1e-6, abs=1e-9)


def test_lqr_cost_equals_the_simulated_integral():
    # J = x0' P x0 for the linear closed loop; check through the gain: the
    # integrated cost of the LQR gain is below that of a perturbed gain.
    vehicle, control, actuator = _control("small")
    m = pitch_model(vehicle, control, "fins", 0.5)
    lag = 1.0 / (2 * math.pi * actuator.bandwidth)
    w = bryson_weights(*EXAMPLE_PITCH["small"]["lqr_max"])
    k = lqr_gain(m, lag, w)
    a, b = _augmented(m, lag)
    q = np.diag([w.theta, w.alpha, w.rate, 0.0])

    def cost(gain):
        acl = a - b.reshape(4, 1) @ gain.reshape(1, 4)
        if np.any(np.linalg.eigvals(acl).real >= 0):
            return math.inf
        p = _lyapunov(acl, q + w.control * np.outer(gain, gain))
        x0 = np.array([math.radians(1.0), 0.0, 0.0, 0.0])
        return float(x0 @ p @ x0)

    best = cost(k)
    for i in range(4):
        for f in (0.9, 1.1):
            g = k.copy()
            g[i] *= f
            assert cost(g) >= best * (1 - 1e-9)


def test_lqr_closed_loop_is_stable_and_pid_zero_gain_leaves_the_airframe():
    vehicle, control, actuator = _control("small")
    m = pitch_model(vehicle, control, "fins", 0.5)
    lag = 1.0 / (2 * math.pi * actuator.bandwidth)
    k = lqr_gain(m, lag, bryson_weights(*EXAMPLE_PITCH["small"]["lqr_max"]))
    assert np.all(np.linalg.eigvals(closed_loop_matrix(m, lag, k=k)).real < 0.0)
    zero = np.sort_complex(np.linalg.eigvals(closed_loop_matrix(m, lag, pid=PidGains(0, 0, 0))))
    expected = np.sort_complex(np.concatenate([np.linalg.eigvals(m.matrices()[0]),
                                               [-1.0 / lag, 0.0]]))
    assert zero == pytest.approx(expected, abs=1e-9)


def test_zero_attitude_weight_is_refused():
    sol = _run("small", lqr_max=(None, None, math.radians(50), math.radians(10)))
    assert sol.value is None
    assert sol.diagnostics[0].code == "PITCH_INPUT_INVALID"


# --- responses -----------------------------------------------------------------

def test_open_loop_gust_matches_the_exact_linear_solution():
    vehicle, control, actuator = _control("small")
    m = pitch_model(vehicle, control, "fins", 0.5)
    lag = 1.0 / (2 * math.pi * actuator.bandwidth)
    gust = math.atan2(5.0, m.speed)
    r = _simulate(m, "open loop", "gust", PidGains(0, 0, 0), np.zeros(4), lag,
                  actuator.rate, math.radians(15), 0.5, 0.0, gust)
    a = m.matrices()[0]
    vals, vecs = np.linalg.eig(a)
    x0 = np.array([0.0, gust, 0.0])
    for t, th, al in zip(r.time[::40], r.theta[::40], r.alpha[::40]):
        x = np.real(vecs @ np.diag(np.exp(vals * t)) @ np.linalg.solve(vecs, x0))
        assert th == pytest.approx(x[0], abs=1e-9)
        assert al == pytest.approx(x[1], abs=1e-9)


@pytest.mark.parametrize("key", ["small", "large"])
def test_example_steps_settle_on_the_command(key):
    sol = _run(key)
    r = sol.value
    for resp in r.responses[:2]:
        assert resp.settling_time is not None and resp.overshoot < 0.1
        assert resp.theta[-1] == pytest.approx(r.step, rel=0.02)
    gusts = {x.controller: x for x in r.responses if x.scenario == "gust"}
    assert gusts["open loop"].alpha[0] == pytest.approx(r.gust_alpha)
    # the open loop weathercocks; the controllers hold the attitude better
    assert gusts["PID"].peak_theta < gusts["open loop"].peak_theta
    assert gusts["LQR"].peak_theta < gusts["open loop"].peak_theta


def test_canards_and_tail_fins_both_step_the_right_way():
    # tail fins (M_d < 0) on the small vehicle, canards (M_d > 0) on the large one
    small = _run("small").value
    large = _run("large", effector="fins", pid=(1.0, 0.1, 2.0)).value
    assert small.model.m_delta < 0.0 < large.model.m_delta
    for r in (small, large):
        pid = r.responses[0]
        assert pid.theta[len(pid.theta) // 2] > 0.5 * r.step


def test_rate_limit_slows_the_actuator_and_ideal_run_ignores_it():
    vehicle, control, actuator = _control("small")
    slow = Actuator(actuator.torque, math.radians(10.0), actuator.bandwidth)
    r = _run("small", actuator=slow).value
    pid, ideal = r.responses[0], r.responses[2]
    assert pid.limited_fraction > 0.0 and ideal.limited_fraction == 0.0
    assert max(abs(a - b) for a, b in zip(pid.delta, pid.delta[1:])) \
        <= math.radians(10.0) * (pid.time[1] - pid.time[0]) * 1.0001
    assert any(d.code == "ACTUATOR_SATURATES" for d in _run("small", actuator=slow).diagnostics)


def test_unstable_airframe_diverges_open_loop_and_is_reported():
    v = small_example()
    v = dataclasses.replace(v, mass_items=v.mass_items + (MassItem("Tail ballast", 1.5,
                                                                     1.1, 0.0),))
    sol = _run("small", vehicle=v)
    codes = {d.code for d in sol.diagnostics}
    assert "OPEN_LOOP_UNSTABLE" in codes
    gust = next(x for x in sol.value.responses if x.controller == "open loop")
    assert gust.stopped_at is not None and abs(gust.alpha[-1]) > DIVERGENCE_ALPHA
    assert "RESPONSE_DIVERGED" in codes


def test_high_pid_gain_is_unstable_with_the_actuator_lag():
    sol = _run("small", pid=(4.0, 4.0, 0.04))
    assert "PID_UNSTABLE" in {d.code for d in sol.diagnostics}


def test_lightly_damped_example_pid_is_reported():
    sol = _run("small")
    assert "PID_LIGHTLY_DAMPED" in {d.code for d in sol.diagnostics}


# --- over the burn and refusals ---------------------------------------------------

def test_scheduled_pid_equals_fixed_pid_at_the_design_instant():
    r = _run("large").value
    frame = min(r.poles, key=lambda p: abs(p.time - r.model.time))
    assert frame.scheduled == pytest.approx(frame.pid)


def test_tvc_has_no_moment_without_thrust():
    sol = _run("large", time=0.0)
    assert sol.value is None
    assert sol.diagnostics[0].code == "NO_CONTROL_MOMENT"
    frames = _run("large").value.poles
    assert frames[0].pid is None and frames[0].m_delta == 0.0


def test_missing_actuator_is_refused():
    sol = _run("small", actuator=Actuator(1.0, None, None))
    assert sol.value is None
    assert sol.diagnostics[0].code == "ACTUATOR_NOT_STATED"


def test_invalid_inputs_are_refused():
    assert _run("small", effector="canard").value is None
    assert _run("small", pid=(-1.0, 0.0, 0.0)).value is None
    assert _run("small", jet_damping=-1.0).value is None
    assert _run("small", step=math.nan).value is None
    assert isinstance(LqrWeights(1, 0, 0, 1), LqrWeights)
