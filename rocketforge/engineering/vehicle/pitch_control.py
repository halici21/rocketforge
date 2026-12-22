"""Pitch-plane dynamics and controllers (AER-5).

A linear rigid-body model about straight flight, frozen at one stated flight
condition (Mach, altitude) and one burn instant, with states
``x = [theta, alpha, omega]`` (attitude, angle of attack, pitch rate) and one
control deflection ``delta`` (all-moving fins or a gimballed thrust vector)::

    theta' = omega
    alpha' = omega - (Z_a alpha + Z_d delta) / (m V)
    omega' = (M_a alpha + M_d delta - D omega) / I

``Z_a = q A C_Na + T`` (aerodynamic normal force plus the thrust component
normal to the flight path), ``M_a = q A C_Na (x_cg - x_cp)``; for fins
``Z_d = q A C_Nd`` acting at ``x_d``; for TVC ``Z_d = T`` acting at the gimbal.
``D`` is the pitch damping: the aerodynamic part from the normal velocity a
pitch rate adds at each component's CP (the relation of Box, Bishop & Hunt
2011, Eq. 13, applied per component), ``q A sum C_Na,i (x_i - x_cg)^2 / V``,
plus a stated thrust damping coefficient ``C_da`` (their Eq. 34) when one is
stated. The actuator is a first-order lag ``delta' = (delta_c - delta)/tau``,
``tau = 1/(2 pi f_bw)``, with the stated rate and deflection limits.

Controllers, every gain stated:

* **PID** on attitude: ``u = Kp e + Ki integral(e) - Kd omega``, ``e = theta_c - theta``,
  no anti-windup;
* **gain-scheduled PID** (poles over the burn only): the gains scaled by
  ``mu(t_design) / mu(t)`` with ``mu = |M_d| / I`` (AER-8 K5);
* **LQR** on ``[theta - theta_c, alpha, omega, delta]`` (the actuator lag is in
  the design), weights by Bryson's rule from stated acceptable maxima, solved
  from the Hamiltonian's stable eigenvectors (NumPy; no SciPy).

``u`` is a nose-up command; multiplying by the sign of ``M_d`` gives the
deflection. Responses are integrated by fixed-step RK4. Gravity, changes of
Mach and q during the response, and flexible modes are not modelled.
Design record: ``docs/engineering/design/AER5_PITCH_CONTROL.md``.
Pure, Qt-free, SI, angles in radians.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from rocketforge.core.result import Diagnostic, Severity, Solution, Status

from .actuator import ServoSpec, StepperSpec, check_motors, panel_inertia
from .control import Actuator, ControlAnalysis
from .fin_design import LINEAR_ANGLE_LIMIT
from .mass import STANDARD_GRAVITY, mass_properties
from .motor_drive import MOTOR_LABELS, SERVO, MotorFacts, make_drive
from .stability import analyse_vehicle

__all__ = [
    "EFFECTORS",
    "DIVERGENCE_ALPHA",
    "LqrWeights",
    "MotorLoop",
    "PidGains",
    "PitchAnalysis",
    "PitchModel",
    "PoleFrame",
    "Response",
    "analyse_pitch",
    "bryson_weights",
    "check_motor_for",
    "closed_loop_matrix",
    "linear_model",
    "lqr_gain",
    "mode_of",
    "panel_drive",
    "pitch_model",
    "pitch_steps",
    "servo_loop_matrix",
]

EFFECTORS = ("fins", "tvc")
SAMPLES = 400                          # stored samples per response
#: Airframe steps with a motor between two pauses of :func:`pitch_steps` (some 20 ms of work).
PAUSE_STEPS = 400
#: Airframe steps per actuator lag with a motor in the loop (AER-11 M3).
MOTOR_LAG_STEPS = 5.0
DIVERGENCE_ALPHA = math.radians(30.0)  # a response stops here: the linear model is meaningless
SETTLING_BAND = 0.02                   # 2 % of the commanded step
LIGHT_DAMPING = 0.2                    # a closed-loop mode below this damping ratio is reported


@dataclass(frozen=True, slots=True)
class PidGains:
    kp: float    # rad of command per rad of attitude error
    ki: float    # 1/s
    kd: float    # s


@dataclass(frozen=True, slots=True)
class LqrWeights:
    """Diagonal LQR weights on [theta - theta_c, alpha, omega] and on the command."""

    theta: float
    alpha: float
    rate: float
    control: float


def bryson_weights(theta_max: float, alpha_max: float | None, rate_max: float | None,
                   delta_max: float) -> LqrWeights:
    """Bryson's rule: each weight is ``1 / (acceptable maximum)^2``; None gives 0."""
    def w(x):
        return 0.0 if x is None else 1.0 / (x * x)
    return LqrWeights(w(theta_max), w(alpha_max), w(rate_max), w(delta_max))


@dataclass(frozen=True, slots=True)
class PitchModel:
    time: float
    effector: str
    speed: float
    dynamic_pressure: float
    mass: float
    inertia: float
    inertia_complete: bool
    x_cg: float
    thrust: float
    z_alpha: float          # N/rad
    z_delta: float          # N/rad
    m_alpha: float          # N m/rad, negative when statically stable
    m_delta: float          # N m/rad
    x_delta: float          # m, where the control force acts
    damping_aero: float     # N m s/rad, component sum
    damping_aero_cp: float  # N m s/rad, the same relation at the vehicle CP only
    damping_jet: float | None
    a: tuple[tuple[float, ...], ...]
    b: tuple[float, ...]

    @property
    def damping(self) -> float:
        return self.damping_aero + (self.damping_jet or 0.0)

    @property
    def path_time_constant(self) -> float:
        """``m V / Z_a``: how fast the flight path follows the attitude."""
        return self.mass * self.speed / self.z_alpha

    @property
    def effectiveness(self) -> float:
        """``|M_delta| / I``: the pitch acceleration one radian of control gives, 1/s^2."""
        return abs(self.m_delta) / self.inertia

    def matrices(self) -> tuple[np.ndarray, np.ndarray]:
        return np.array(self.a, dtype=float), np.array(self.b, dtype=float)


@dataclass(frozen=True, slots=True)
class Response:
    """One simulated response, sampled for the page."""

    controller: str          # "open loop", "PID", "LQR", "PID, ideal actuator"
    scenario: str            # "step" or "gust"
    time: tuple[float, ...]
    theta: tuple[float, ...]
    alpha: tuple[float, ...]
    rate: tuple[float, ...]
    delta: tuple[float, ...]
    overshoot: float | None  # fraction of the command, step only
    settling_time: float | None
    peak_theta: float
    peak_alpha: float
    peak_delta: float
    peak_load_factor: float
    limited_fraction: float  # share of steps at the rate or deflection limit
    stopped_at: float | None  # |alpha| passed DIVERGENCE_ALPHA
    motor: MotorFacts | None = None  # with a motor of AER-10 in the loop (AER-11)


@dataclass(frozen=True, slots=True)
class MotorLoop:
    """The motor in the loop, and what its small-signal loop says (AER-11 M7)."""

    kind: str                        # motor_drive.SERVO or STEPPER
    spec: ServoSpec | StepperSpec
    inertia: float                   # kg m^2 at its shaft: output (servo) or motor (stepper)
    hinge_alpha: float               # N m/rad, one panel, at the stated condition
    hinge_delta: float               # N m/rad
    torque: float                    # N m at the panel, the largest
    resolution: float                # rad, deadband (servo) or one microstep (stepper)
    pid_poles: tuple[complex, ...]   # servo only
    lqr_poles: tuple[complex, ...]


@dataclass(frozen=True, slots=True)
class PoleFrame:
    time: float
    open_loop: tuple[float, float] | None     # (natural frequency rad/s, damping ratio)
    pid: tuple[float, float] | None
    scheduled: tuple[float, float] | None
    lqr: tuple[float, float] | None
    m_delta: float


@dataclass(frozen=True, slots=True)
class PitchAnalysis:
    model: PitchModel
    open_loop_poles: tuple[complex, ...]
    pid_poles: tuple[complex, ...]
    lqr_poles: tuple[complex, ...]
    pid: PidGains
    lqr_weights: LqrWeights
    lqr_gain: tuple[float, float, float, float]
    lag: float                       # actuator time constant, s
    rate_limit: float
    deflection_limit: float
    duration: float
    step: float                      # rad
    gust_alpha: float                # rad
    responses: tuple[Response, ...]   # the six of AER-5, then four with the motor
    poles: tuple[PoleFrame, ...]
    motor: MotorLoop | None = None


def _error(code: str, message: str, field: str) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, field)


def pitch_model(vehicle, control: ControlAnalysis, effector: str, t: float,
                jet_damping: float | None = None, aero=None) -> PitchModel:
    """The linear model at the burn frame nearest ``t``."""
    aero = aero or analyse_vehicle(vehicle, control.state.mach).value
    f = min(control.frames, key=lambda fr: abs(fr.time - t))
    props = mass_properties(vehicle, f.time)
    complete = props.pitch_inertia is not None
    inertia = props.pitch_inertia if complete else props.pitch_inertia_known
    q, v = control.state.dynamic_pressure, control.state.speed
    q_s = q * control.reference_area
    if effector == "fins":
        x_d = control.power.x_delta
        z_d = q_s * control.power.cn_delta
    else:
        x_d = control.thrust_vector.gimbal_x
        z_d = f.thrust
    d_aero = q_s / v * sum(c.cn_alpha * (c.x_cp - f.x_cg) ** 2 for c in aero.components)
    return linear_model(f.time, effector, v, q, control.reference_area, control.vehicle_cn_alpha,
                        control.vehicle_x_cp, d_aero, f.thrust, z_d, x_d, f.mass, f.x_cg, inertia,
                        complete, jet_damping)


def linear_model(time: float, effector: str, v: float, q: float, area: float, cn_alpha: float,
                 x_cp: float, d_aero: float, thrust: float, z_d: float, x_d: float, mass: float,
                 x_cg: float, inertia: float, complete: bool,
                 jet_damping: float | None) -> PitchModel:
    """P1-P4 at one flight condition: stated (AER-5) or an instant of a flight (AER-8)."""
    q_s = q * area
    z_a = q_s * cn_alpha + thrust
    m_a = q_s * cn_alpha * (x_cg - x_cp)
    m_d = z_d * (x_cg - x_d)
    d_cp = q_s / v * cn_alpha * (x_cp - x_cg) ** 2
    damping = d_aero + (jet_damping or 0.0)
    mv = mass * v
    a = ((0.0, 0.0, 1.0),
         (0.0, -z_a / mv, 1.0),
         (0.0, m_a / inertia, -damping / inertia))
    b = (0.0, -z_d / mv, m_d / inertia)
    return PitchModel(time, effector, v, q, mass, inertia, complete, x_cg, thrust,
                      z_a, z_d, m_a, m_d, x_d, d_aero, d_cp, jet_damping, a, b)


def mode_of(eigenvalues) -> tuple[float, float] | None:
    """(natural frequency rad/s, damping ratio) of the least-damped non-zero pole."""
    best = None
    for lam in eigenvalues:
        wn = abs(lam)
        if wn < 1e-9:
            continue
        zeta = -lam.real / wn
        if best is None or zeta < best[1] - 1e-12:
            best = (float(wn), float(zeta))
    return best


def _augmented(model: PitchModel, lag: float) -> tuple[np.ndarray, np.ndarray]:
    """[theta, alpha, omega, delta] with the actuator lag; input delta_c."""
    a, b = model.matrices()
    aa = np.zeros((4, 4))
    aa[:3, :3] = a
    aa[:3, 3] = b
    aa[3, 3] = -1.0 / lag
    bb = np.array([0.0, 0.0, 0.0, 1.0 / lag])
    return aa, bb


def lqr_gain(model: PitchModel, lag: float, weights: LqrWeights) -> np.ndarray | None:
    """``delta_c = -K [theta - theta_c, alpha, omega, delta]`` minimising the stated cost.

    Solves ``A'P + PA - P B R^-1 B' P + Q = 0`` from the stable invariant
    subspace of the Hamiltonian ``[[A, -B R^-1 B'], [-Q, -A']]``; the residual
    is checked. None when there is no stabilising solution.
    """
    a, b = _augmented(model, lag)
    n = 4
    bm = b.reshape(n, 1)
    qm = np.diag([weights.theta, weights.alpha, weights.rate, 0.0])
    r_inv = 1.0 / weights.control
    h = np.block([[a, -r_inv * bm @ bm.T], [-qm, -a.T]])
    values, vectors = np.linalg.eig(h)
    stable = vectors[:, values.real < -1e-12]
    if stable.shape[1] != n:
        return None
    try:
        p = np.real(stable[n:, :] @ np.linalg.inv(stable[:n, :]))
    except np.linalg.LinAlgError:
        return None
    p = 0.5 * (p + p.T)
    if not np.all(np.isfinite(p)):
        return None
    residual = a.T @ p + p @ a - r_inv * p @ bm @ bm.T @ p + qm
    if np.max(np.abs(residual)) > 1e-6 * max(1.0, float(np.max(np.abs(p)))):
        return None
    k = (r_inv * bm.T @ p).ravel()
    if np.any(np.linalg.eigvals(a - bm @ k.reshape(1, n)).real >= 0.0):
        return None
    return k


def closed_loop_matrix(model: PitchModel, lag: float, pid: PidGains | None = None,
                       k: np.ndarray | None = None, scale: float = 1.0) -> np.ndarray:
    """Linear closed loop, actuator lag included, no limits.

    PID: states [theta, alpha, omega, delta, integral e]; LQR: the first four.
    """
    aa, _ = _augmented(model, lag)
    if pid is not None:
        g = math.copysign(1.0, model.m_delta) * scale / lag
        m = np.zeros((5, 5))
        m[:4, :4] = aa
        m[3, 0] -= g * pid.kp
        m[3, 2] -= g * pid.kd
        m[3, 4] += g * pid.ki
        m[4, 0] = -1.0
        return m
    m = aa.copy()
    m[3, :] -= k / lag
    return m


def servo_loop_matrix(model: PitchModel, spec: ServoSpec, inertia: float, load,
                      pid: PidGains | None = None, k=None, scale: float = 1.0) -> np.ndarray:
    """The linear closed loop with the servo's own dynamics, no limits, no deadband (M7).

    States ``[theta, alpha, omega, delta, delta', integral e]``; an LQR has no
    integral. ``load`` is ``(H_alpha, H_delta)``, the hinge moment per radian::

        J delta'' = T_s [Kp (delta_c - delta) - (Kd + 1/omega_0) delta']
                    - H_alpha alpha - H_delta delta
    """
    a, b = model.matrices()
    n = 6 if pid is not None else 5
    m = np.zeros((n, n))
    m[:3, :3] = a
    m[:3, 3] = b
    m[3, 4] = 1.0
    gain = spec.stall_torque * spec.kp / inertia
    m[4, 1] = -load[0] / inertia
    m[4, 3] = -gain - load[1] / inertia
    m[4, 4] = -spec.stall_torque * (spec.kd + 1.0 / spec.no_load_speed) / inertia
    if pid is not None:
        g = math.copysign(gain, model.m_delta) * scale
        m[4, 0] -= g * pid.kp
        m[4, 2] -= g * pid.kd
        m[4, 5] += g * pid.ki
        m[5, 0] = -1.0
    else:
        m[4, :4] -= gain * np.asarray(k, dtype=float)
    return m


def _simulate(model: PitchModel, controller: str, scenario: str, pid: PidGains,
              k: np.ndarray, lag: float, rate_limit: float, limit: float,
              duration: float, step: float, gust_alpha: float,
              limited: bool = True) -> Response:
    """Fixed-step RK4 with the actuator limits; plain floats for speed."""
    a21, a22 = model.a[1][1], model.a[2][1]
    a33 = model.a[2][2]
    b2, b3 = model.b[1], model.b[2]
    sign = math.copysign(1.0, model.m_delta)
    k0, k1, k2, k3 = (float(v) for v in k)
    kind = "pid" if controller.startswith("PID") else ("lqr" if controller == "LQR" else "open")
    command = step if scenario == "step" else 0.0

    def deriv(th, al, om, de, ie):
        if kind == "pid":
            dc = sign * (pid.kp * (command - th) + pid.ki * ie - pid.kd * om)
        elif kind == "lqr":
            dc = -(k0 * (th - command) + k1 * al + k2 * om + k3 * de)
        else:
            dc = 0.0
        hit = False
        if limited:
            dc = max(-limit, min(limit, dc))
        rate = (dc - de) / lag
        if limited:
            if abs(rate) > rate_limit:
                rate = math.copysign(rate_limit, rate)
                hit = True
            if abs(de) >= limit - 1e-12 and rate * de > 0.0:
                rate = 0.0
                hit = True
        return (om, a21 * al + om + b2 * de, a22 * al + a33 * om + b3 * de, rate,
                command - th, hit)

    dt_target = min(duration / 2000.0, lag / 5.0)
    steps = max(1, int(math.ceil(duration / dt_target)))
    dt = duration / steps
    every = max(1, steps // SAMPLES)
    x = [0.0, gust_alpha if scenario == "gust" else 0.0, 0.0, 0.0, 0.0]
    ts, th_s, al_s, om_s, de_s = [0.0], [x[0]], [x[1]], [x[2]], [x[3]]
    hits = 0
    stopped = None
    i = 0
    for i in range(1, steps + 1):
        d1 = deriv(*x)
        x2 = [x[j] + 0.5 * dt * d1[j] for j in range(5)]
        d2 = deriv(*x2)
        x3 = [x[j] + 0.5 * dt * d2[j] for j in range(5)]
        d3 = deriv(*x3)
        x4 = [x[j] + dt * d3[j] for j in range(5)]
        d4 = deriv(*x4)
        x = [x[j] + dt / 6.0 * (d1[j] + 2.0 * d2[j] + 2.0 * d3[j] + d4[j]) for j in range(5)]
        if limited:
            x[3] = max(-limit, min(limit, x[3]))
        hits += d1[5]
        diverged = abs(x[1]) > DIVERGENCE_ALPHA
        if i % every == 0 or i == steps or diverged:
            ts.append(i * dt)
            th_s.append(x[0])
            al_s.append(x[1])
            om_s.append(x[2])
            de_s.append(x[3])
        if diverged:
            stopped = i * dt
            break

    return _response(model, controller, scenario, step, ts, th_s, al_s, om_s, de_s,
                     hits / max(1, i), stopped)


def _response(model: PitchModel, controller: str, scenario: str, step: float, ts, th_s, al_s,
              om_s, de_s, limited: float, stopped: float | None,
              motor: MotorFacts | None = None) -> Response:
    overshoot = settling = None
    if scenario == "step" and step != 0.0 and stopped is None:
        overshoot = max(0.0, max(v / step for v in th_s) - 1.0)
        band = SETTLING_BAND * abs(step)
        if abs(th_s[-1] - step) <= band:
            settling = 0.0
            for t_i, v in zip(reversed(ts), reversed(th_s)):
                if abs(v - step) > band:
                    settling = t_i
                    break
    loads = [abs(model.z_alpha * al + model.z_delta * de) / (model.mass * STANDARD_GRAVITY)
             for al, de in zip(al_s, de_s)]
    return Response(controller, scenario, tuple(ts), tuple(th_s), tuple(al_s), tuple(om_s),
                    tuple(de_s), overshoot, settling, max(abs(v) for v in th_s),
                    max(abs(v) for v in al_s), max(abs(v) for v in de_s), max(loads),
                    limited, stopped, motor)


def _simulate_motor(model: PitchModel, controller: str, scenario: str, pid: PidGains | None,
                    k, drive, hinge, duration: float, step: float, gust_alpha: float,
                    dt_target: float) -> Iterator[None]:
    """The same loop with an AER-10 motor moving the panel (AER-11 M3).

    One step of the airframe: the command and the hinge load are predicted at
    its end as if the panel stood still, the drive moves the panel through it
    and adds what that motion does to the command, and RK4 takes the airframe
    through it with that motion known. A generator that pauses now and then and
    returns the :class:`Response`.
    """
    a21, a22 = model.a[1][1], model.a[2][1]
    a33 = model.a[2][2]
    b2, b3 = model.b[1], model.b[2]
    sign = math.copysign(1.0, model.m_delta)
    command = step if scenario == "step" else 0.0
    h_alpha, h_delta = hinge
    limit = drive.limit
    if pid is None:
        k0, k1, k2, k3 = (float(v) for v in k)
        feedback = (k3, b3 * k2, b3 * (k0 + k1))

        def slow(x):
            return -(k0 * (x[0] - command) + k1 * x[1] + k2 * x[2])
    else:
        feedback = (0.0, sign * b3 * pid.kd, sign * b3 * pid.kp)

        def slow(x):
            return sign * (pid.kp * (command - x[0]) + pid.ki * x[3] - pid.kd * x[2])

    def deriv(x, de):
        th, al, om, _ = x
        return (om, a21 * al + om + b2 * de, a22 * al + a33 * om + b3 * de, command - th)

    steps = max(1, math.ceil(duration / dt_target))
    dt = duration / steps
    every = max(1, steps // SAMPLES)
    x = [0.0, gust_alpha if scenario == "gust" else 0.0, 0.0, 0.0]
    state = drive.initial()
    ts, th_s, al_s, om_s, de_s = [0.0], [x[0]], [x[1]], [x[2]], [0.0]
    hits, squares, stopped, i = 0, 0.0, None, 0
    for i in range(1, steps + 1):
        if i % PAUSE_STEPS == 0:
            yield
        c0 = slow(x)
        wanted = max(-limit, min(limit, c0 - feedback[0] * drive.seen(state)))
        reading, hit = drive.reading(state, wanted)
        hits += hit
        squares += reading * reading
        d1 = deriv(x, state[0])
        ahead = [v + dt * r for v, r in zip(x, d1)]
        ahead[0] += 0.5 * dt * dt * d1[2]
        middle, end = drive.advance(state, dt, c0, slow(ahead), feedback,
                                  (h_alpha * x[1], h_delta), (h_alpha * ahead[1], h_delta))
        d2 = deriv([v + 0.5 * dt * r for v, r in zip(x, d1)], middle)
        d3 = deriv([v + 0.5 * dt * r for v, r in zip(x, d2)], middle)
        d4 = deriv([v + dt * r for v, r in zip(x, d3)], end[0])
        x = [v + dt / 6.0 * (r1 + 2.0 * r2 + 2.0 * r3 + r4)
             for v, r1, r2, r3, r4 in zip(x, d1, d2, d3, d4)]
        state = end
        # a panel held at a wrong angle can turn the vehicle on with a small alpha
        diverged = max(abs(x[1]), abs(x[0] - command)) > DIVERGENCE_ALPHA
        if i % every == 0 or i == steps or diverged:
            ts.append(i * dt)
            th_s.append(x[0])
            al_s.append(x[1])
            om_s.append(x[2])
            de_s.append(state[0])
        if diverged:
            stopped = i * dt
            break
    if drive.kind == SERVO:
        facts = MotorFacts(SERVO, peak_current=state[-1], rms_current=math.sqrt(squares / i))
    else:
        lost, angle = drive.lost(drive.load_angle(state))
        facts = MotorFacts(drive.kind, peak_load_angle=state[-1], lost_steps=lost,
                           lost_angle=angle)
    return _response(model, controller, scenario, step, ts, th_s, al_s, om_s, de_s, hits / i,
                     stopped, facts)


def _duration(model: PitchModel, open_poles, closed_poles) -> float:
    """Long enough for six flight-path time constants, six open-loop periods and
    five time constants of the slowest stable closed-loop pole; 2 s to 40 s."""
    longest = 6.0 * model.path_time_constant
    for lam in open_poles:
        if abs(lam.imag) > 1e-9:
            longest = max(longest, 6.0 * 2.0 * math.pi / abs(lam.imag))
    for lam in closed_poles:
        if lam.real < -1e-9:
            longest = max(longest, 5.0 / -lam.real)
    return min(40.0, max(2.0, longest))


def panel_drive(vehicle, control: ControlAnalysis, spec: ServoSpec | StepperSpec):
    """The drive of one panel and its hinge load ``(H_alpha, H_delta)`` at the stated condition.

    The hinge arm is the one at the stated Mach, where the control force of the
    pitch model acts; AER-10 sizes the motor to the larger of two arms (M4).
    """
    surface, power = control.surface, control.power
    drive = make_drive(spec, panel_inertia(vehicle, surface.fin_index,
                                           surface.hinge_from_root_le), surface.max_deflection)
    per_radian = (control.state.dynamic_pressure * control.reference_area
                  * power.single_fin_cn_alpha * control.hinge.arm)
    return drive, (per_radian * power.panel_alpha, per_radian * power.panel_deflection)


def _motor_loop(vehicle, control: ControlAnalysis, model: PitchModel, spec, pid: PidGains, k):
    """One panel's drive and its loop at the stated condition: ``(MotorLoop, drive)``."""
    drive, load = panel_drive(vehicle, control, spec)
    pid_poles = lqr_poles = ()
    if drive.kind == SERVO:
        pid_poles, lqr_poles = (
            tuple(complex(v) for v in np.linalg.eigvals(
                servo_loop_matrix(model, spec, drive.inertia, load, **law)))
            for law in ({"pid": pid}, {"k": k}))
        resolution = spec.deadband
    else:
        resolution = drive.micro / spec.gear_ratio
    return MotorLoop(drive.kind, spec, drive.inertia, *load, drive.torque, resolution,
                     pid_poles, lqr_poles), drive


def _motor_notes(loop: MotorLoop, runs) -> list[Diagnostic]:
    """What the motor adds to the advisories (AER-11 section 4)."""
    notes = []
    for law, poles in (("PID", loop.pid_poles), ("LQR", loop.lqr_poles)):
        if any(p.real > 1e-9 for p in poles):
            notes.append(Diagnostic(
                "MOTOR_LOOP_UNSTABLE", Severity.WARNING,
                f"With the servo's own dynamics the {law} loop is unstable (linear poles, before "
                "any limit), although its gains were chosen with the stated actuator.", "motor"))
    for r in runs:
        if r.motor.lost_steps:
            notes.append(Diagnostic(
                "MOTOR_STEPS_LOST", Severity.WARNING,
                f"{r.controller}, {r.scenario}: the rotor lost {abs(r.motor.lost_steps)} full "
                f"steps, {math.degrees(abs(r.motor.lost_angle)):.3g}° at the panel. The step "
                "count does not show it; only the attitude error does.", "motor"))
        if r.limited_fraction > 0.0:
            what = ("the servo's duty or current is at its limit" if loop.kind == SERVO
                    else "the stepper runs at its largest step rate, or against its stop,")
            notes.append(Diagnostic(
                "MOTOR_SATURATES", Severity.INFO,
                f"{r.controller}, {r.scenario}: {what} for "
                f"{100 * r.limited_fraction:.2g} % of the run.", "motor"))
    return notes


def check_motor_for(effector: str, motor: ServoSpec | StepperSpec) -> list[Diagnostic]:
    """Why this motor cannot be put in the loop, or nothing (AER-11 M2)."""
    if effector == "tvc":
        return [_error("MOTOR_NEEDS_FINS",
                       "The motors of the Actuators page turn a fin panel. The load of a gimbal "
                       "is not modelled, so a thrust vector keeps the stated actuator.",
                       "effector")]
    servo = isinstance(motor, ServoSpec)
    return check_motors(motor if servo else None, None if servo else motor)


def analyse_pitch(vehicle, control: ControlAnalysis, actuator: Actuator, effector: str,
                  t: float, pid: PidGains, weights: LqrWeights, step: float,
                  gust_speed: float, jet_damping: float | None = None,
                  motor: ServoSpec | StepperSpec | None = None) -> Solution[PitchAnalysis]:
    """Open-loop model, PID / scheduled PID / LQR, and their step and gust responses.

    ``motor`` adds the four closed-loop responses again with that AER-10 motor
    on the panel in place of the stated lag; the gains stay (AER-11).
    """
    steps = pitch_steps(vehicle, control, actuator, effector, t, pid, weights, step,
                        gust_speed, jet_damping, motor)
    while True:
        try:
            next(steps)
        except StopIteration as end:
            return end.value


def pitch_steps(vehicle, control: ControlAnalysis, actuator: Actuator, effector: str,
                t: float, pid: PidGains, weights: LqrWeights, step: float,
                gust_speed: float, jet_damping: float | None = None,
                motor: ServoSpec | StepperSpec | None = None) -> Iterator[None]:
    """:func:`analyse_pitch` as a generator that pauses while a motor's responses are
    integrated, so that a caller can redraw; its return value is the solution."""
    errors = []
    if effector not in EFFECTORS:
        errors.append(_error("PITCH_INPUT_INVALID", "Choose fins or thrust-vector control.",
                             "effector"))
    if effector == "tvc" and control.thrust_vector is None:
        errors.append(_error("PITCH_INPUT_INVALID",
                             "State the gimbal angle on Control Surfaces for TVC.", "effector"))
    if actuator.bandwidth is None or actuator.rate is None or not (
            actuator.bandwidth > 0.0 and actuator.rate > 0.0):
        errors.append(_error("ACTUATOR_NOT_STATED",
                             "State the actuator bandwidth and rate on Control Surfaces; the "
                             "responses need the actuator model.", "actuator"))
    if not all(math.isfinite(g) and g >= 0.0 for g in (pid.kp, pid.ki, pid.kd)):
        errors.append(_error("PITCH_INPUT_INVALID", "PID gains are finite and >= 0.", "pid"))
    if not (math.isfinite(weights.theta) and weights.theta > 0.0):
        errors.append(_error("PITCH_INPUT_INVALID",
                             "State an acceptable attitude error: attitude is the integral of "
                             "pitch rate, so a cost without it cannot hold the attitude.",
                             "lqr"))
    if not all(math.isfinite(w) and w >= 0.0 for w in (weights.alpha, weights.rate)) or not (
            math.isfinite(weights.control) and weights.control > 0.0):
        errors.append(_error("PITCH_INPUT_INVALID",
                             "LQR maxima are positive; the deflection maximum is required.",
                             "lqr"))
    if not (math.isfinite(step) and math.isfinite(gust_speed) and math.isfinite(t)):
        errors.append(_error("PITCH_INPUT_INVALID", "State the time, the step and the gust.",
                             "scenario"))
    if jet_damping is not None and not (math.isfinite(jet_damping) and jet_damping >= 0.0):
        errors.append(_error("PITCH_INPUT_INVALID", "A thrust damping coefficient is >= 0.",
                             "jet_damping"))
    if motor is not None:
        errors += check_motor_for(effector, motor)
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))

    aero = analyse_vehicle(vehicle, control.state.mach).value
    model = pitch_model(vehicle, control, effector, t, jet_damping, aero)
    if model.m_delta == 0.0:
        return Solution(None, Status.NO_SOLUTION, (_error(
            "NO_CONTROL_MOMENT",
            "The chosen effector gives no pitching moment at this instant (no thrust for "
            "TVC, or the control force acts at the CG).", "effector"),))
    lag = 1.0 / (2.0 * math.pi * actuator.bandwidth)
    k = lqr_gain(model, lag, weights)
    if k is None:
        return Solution(None, Status.NO_SOLUTION, (_error(
            "LQR_NOT_SOLVED", "The Riccati equation has no stabilising solution for these "
            "weights.", "lqr"),))
    notes: list[Diagnostic] = []
    a, _ = model.matrices()
    open_poles = tuple(complex(v) for v in np.linalg.eigvals(a))
    pid_poles = tuple(complex(v) for v in np.linalg.eigvals(
        closed_loop_matrix(model, lag, pid=pid)))
    lqr_poles = tuple(complex(v) for v in np.linalg.eigvals(
        closed_loop_matrix(model, lag, k=k)))
    if any(p.real > 1e-9 for p in open_poles):
        notes.append(Diagnostic("OPEN_LOOP_UNSTABLE", Severity.WARNING,
                                "The airframe alone is unstable at this instant (CP ahead of "
                                "the CG); only the controllers hold it.", "model"))
    if any(p.real > 1e-9 for p in pid_poles):
        notes.append(Diagnostic("PID_UNSTABLE", Severity.WARNING,
                                "With these gains and this actuator the PID loop is unstable "
                                "(linear poles, before any limit).", "pid"))
    pid_mode = mode_of(pid_poles)
    if pid_mode is not None and 0.0 <= pid_mode[1] < LIGHT_DAMPING:
        notes.append(Diagnostic(
            "PID_LIGHTLY_DAMPED", Severity.INFO,
            f"The PID loop's least-damped mode has damping ratio {pid_mode[1]:.2f} at "
            f"{pid_mode[0] / (2 * math.pi):.3g} Hz; it rings after a disturbance.", "pid"))
    if not model.inertia_complete:
        notes.append(Diagnostic("PITCH_INERTIA_INCOMPLETE", Severity.WARNING,
                                "Part of the pitch inertia is unstated; the model uses the "
                                "known part, so it responds faster than the vehicle would.",
                                "mass_items"))
    limit = control.surface.max_deflection if effector == "fins" \
        else control.thrust_vector.max_deflection
    duration = _duration(model, open_poles, pid_poles + lqr_poles)
    gust_alpha = math.atan2(gust_speed, model.speed)

    def run(controller, scenario, limited=True):
        return _simulate(model, controller, scenario, pid, k, lag, actuator.rate, limit,
                         duration, step, gust_alpha, limited)

    runs = (run("PID", "step"), run("LQR", "step"), run("PID, ideal actuator", "step", False),
            run("open loop", "gust"), run("PID", "gust"), run("LQR", "gust"))
    loop = None
    if motor is not None:
        loop, drive = _motor_loop(vehicle, control, model, motor, pid, k)
        name = MOTOR_LABELS[loop.kind]
        dt = min(duration / 2000.0, lag / MOTOR_LAG_STEPS)
        for scenario in ("step", "gust"):
            for law in ("PID", "LQR"):
                yield
                runs += ((yield from _simulate_motor(
                    model, f"{law}, {name}", scenario, pid if law == "PID" else None, k,
                    drive, (loop.hinge_alpha, loop.hinge_delta), duration, step,
                    gust_alpha, dt)),)
        notes += _motor_notes(loop, runs[6:])
    for r in runs:
        if r.stopped_at is not None:
            notes.append(Diagnostic(
                "RESPONSE_DIVERGED", Severity.WARNING,
                f"{r.controller}, {r.scenario}: |alpha| "
                + ("" if r.motor is None else "or the attitude error ")
                + f"passes 30 deg at {r.stopped_at:.3g} s; "
                "the run stops there.", "responses"))
        elif r.peak_alpha + (r.peak_delta if effector == "fins" else 0.0) > LINEAR_ANGLE_LIMIT:
            notes.append(Diagnostic(
                "RESPONSE_ABOVE_LINEAR", Severity.INFO,
                f"{r.controller}, {r.scenario}: the angles pass the 10 deg linear range; the "
                "coefficients are not valid there.", "responses"))
        if (r.limited_fraction > 0.0 and r.motor is None
                and r.controller != "PID, ideal actuator"):
            notes.append(Diagnostic(
                "ACTUATOR_SATURATES", Severity.INFO,
                f"{r.controller}, {r.scenario}: the actuator is at its rate or deflection "
                f"limit for {100 * r.limited_fraction:.1f} % of the run.", "actuator"))
    for r in runs[:2] + runs[6:8]:
        if r.stopped_at is None and r.settling_time is None:
            notes.append(Diagnostic(
                "STEP_NOT_SETTLED", Severity.WARNING,
                f"{r.controller}: the attitude is not within 2 % of the command at "
                f"{duration:.3g} s.", "responses"))

    poles = []
    mu_design = model.effectiveness
    for f in control.frames:
        m = pitch_model(vehicle, control, effector, f.time, jet_damping, aero)
        ol = mode_of(np.linalg.eigvals(m.matrices()[0]))
        if m.m_delta == 0.0:
            poles.append(PoleFrame(f.time, ol, None, None, None, 0.0))
            continue
        poles.append(PoleFrame(
            f.time, ol,
            mode_of(np.linalg.eigvals(closed_loop_matrix(m, lag, pid=pid))),
            mode_of(np.linalg.eigvals(closed_loop_matrix(m, lag, pid=pid,
                                                         scale=mu_design / m.effectiveness))),
            mode_of(np.linalg.eigvals(closed_loop_matrix(m, lag, k=k))),
            m.m_delta))
    if any(p.pid is not None and p.pid[1] < 0.0 for p in poles):
        notes.append(Diagnostic("PID_UNSTABLE_IN_BURN", Severity.WARNING,
                                "With fixed gains the PID loop is unstable at some burn "
                                "instants.", "pid"))
    if jet_damping is None:
        notes.append(Diagnostic(
            "THRUST_DAMPING_NOT_STATED", Severity.INFO,
            "No thrust damping coefficient C_da is stated: the damping is aerodynamic only.",
            "jet_damping"))

    result = PitchAnalysis(model, open_poles, pid_poles, lqr_poles, pid, weights,
                           tuple(float(v) for v in k), lag, actuator.rate, limit, duration,
                           step, gust_alpha, runs, tuple(poles), loop)
    status = Status.OK_WITH_WARNINGS if any(n.severity is Severity.WARNING for n in notes) \
        else Status.OK
    return Solution(result, status, tuple(notes))
