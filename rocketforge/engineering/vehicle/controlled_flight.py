"""The AER-5 autopilot inside the AER-6a flight (AER-8).

The pitch-plane flight of AER-6a gains two states: the deflection ``delta`` of
the all-moving fin pair or of the gimballed thrust, and the integral part
``i`` of the PID command. With ``e = theta_c(t) - theta``::

    PID    u   = s (Kp e - Kd omega) + i
           i'  = s Ki e + k_t (sat(u) - u)           (tracking anti-windup)
    LQR    delta_c = -K [theta - theta_c, alpha, omega, delta]
    delta' = (delta_c - delta) / tau, within the rate and deflection limits

``s`` is 1 with fixed gains. A scheduled PID uses ``s = mu_design / |mu(t)|``
with ``mu = M_delta / I``, the pitch acceleration one radian of deflection
gives, and never more than the stated largest factor. A scheduled LQR
interpolates a gain table that was solved along the flight the scheduled PID
flew, and holds its first and last rows.

The deflected fins add ``q A C_Ndelta(M) delta`` normal to the body at
``X_delta(M)``; a deflected thrust adds ``T sin(delta)`` there and leaves
``T cos(delta)`` along the body. With ``delta = 0`` the equations are those of
AER-6a, term by term; the airframe alone is flown that way for comparison. The
controller acts from rail exit and knows the attitude, the pitch rate, the
angle of attack and the flight condition exactly: no sensor is modelled.

With a motor of AER-10 stated, the four controllers fly once more with that
motor on the panel in place of the first-order lag, their gains unchanged
(AER-11; ``motor_drive``).

Sources: Astrom & Murray, *Feedback Systems* v2.10b, Sections 7.5, 10.4 and
12.5; MIT 16.30 lecture 23 (2010), p. 8; McNamara et al., "Gain Scheduling for
the Orion Launch Abort Vehicle Controller" (NASA JSC). Design record:
``docs/engineering/design/AER8_CONTROLLED_FLIGHT.md``.
Pure, Qt-free, SI. Angles in radians.
"""

from __future__ import annotations

import bisect
import dataclasses
import math
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from rocketforge.core.result import Diagnostic, Severity, Solution
from rocketforge.physics.aerodynamics import fin_cp_known

from .actuator import ServoSpec, StepperSpec, panel_inertia
from .control import Actuator, ControlAnalysis, control_power, cp_aspect
from .fin_design import LINEAR_ANGLE_LIMIT
from .flight import (
    _MACH_GRID,
    ALPHA_CHECK_Q_FRACTION,
    FREQUENCY_STEP,
    Flight,
    FlightInputs,
    FlightSample,
    _check,
    _integrate,
    _interp,
    _Model,
    _OutOfDomain,
    _prepare,
)
from .geometry import Vehicle
from .motor_drive import NO_FEEDBACK, SERVO, MotorFacts, make_drive
from .pitch_control import (
    PitchAnalysis,
    PitchModel,
    check_motor_for,
    closed_loop_matrix,
    linear_model,
    lqr_gain,
    mode_of,
    servo_loop_matrix,
)

__all__ = [
    "CONTROLLERS",
    "LOST_RULES",
    "LQR",
    "LQR_SCHEDULED",
    "PID",
    "PID_SCHEDULED",
    "UNCONTROLLED",
    "AttitudeProgram",
    "AutopilotInputs",
    "ControlledRun",
    "ControlledSample",
    "GainTable",
    "LoopPoint",
    "check_autopilot",
    "fly_controllers",
]

UNCONTROLLED = "none"
PID = "pid"
PID_SCHEDULED = "pid_scheduled"
LQR = "lqr"
LQR_SCHEDULED = "lqr_scheduled"
#: The order they are flown in: the LQR table needs the scheduled PID's flight.
CONTROLLERS = (UNCONTROLLED, PID, PID_SCHEDULED, LQR, LQR_SCHEDULED)

#: K8: the flight ends as lost when |alpha| passes the angle while the dynamic
#: pressure is at least that share of the largest one flown. Beyond 90 deg the
#: vehicle flies tail first.
LOST_RULES = ((math.radians(30.0), 0.10), (math.radians(90.0), ALPHA_CHECK_Q_FRACTION))
#: K7: a thrust vector steers while the thrust is at least this share of its peak.
THRUST_FRACTION = 0.10
#: K9: steps per actuator time constant.
LAG_STEPS = 5.0
#: K6: rows of the LQR gain table.
TABLE_ROWS = 60
#: K10: instants along a flight at which the frozen loop is examined.
LOOP_POINTS = 120


@dataclass(frozen=True, slots=True)
class AttitudeProgram:
    """Hold the rail's elevation, then turn to ``final`` at a constant rate."""

    start: float              # s after ignition
    rate: float               # rad/s, >= 0
    final: float              # rad from the horizontal

    def at(self, t: float, rail: float) -> float:
        if t <= self.start:
            return rail
        turned = self.rate * (t - self.start)
        gap = self.final - rail
        return self.final if turned >= abs(gap) else rail + math.copysign(turned, gap)


@dataclass(frozen=True, slots=True)
class AutopilotInputs:
    program: AttitudeProgram
    schedule_limit: float              # the largest schedule factor s, >= 1
    tracking_gain: float | None = None  # k_t, 1/s; None: no anti-windup, as in AER-5


@dataclass(frozen=True, slots=True)
class ControlledSample(FlightSample):
    """An AER-6a sample with the state of the autopilot; without one, only the command."""

    active: bool = False
    command: float = 0.0               # theta_c, rad
    deflection: float = 0.0            # delta, rad
    deflection_command: float = 0.0    # after the limit, rad
    integral: float = 0.0              # i, rad of command
    schedule: float = 1.0              # s, scheduled PID only
    effectiveness: float = 0.0         # mu = M_delta / I, 1/s^2
    control_force: float = 0.0         # normal to the body, N
    limited: bool = False              # at the rate or the deflection limit
    hinge_moment: float = 0.0          # one panel, N m; fins only
    motor_reading: float = 0.0         # servo: current, A; stepper: load angle, electrical rad
    motor_peak: float = 0.0            # the largest |reading| so far, short steps included
    counted: float = 0.0               # stepper: the panel angle its step count says, rad

    @property
    def error(self) -> float:
        return math.remainder(self.command - self.theta, math.tau)


@dataclass(frozen=True, slots=True)
class LoopPoint:
    """The loop with the flight frozen at one instant (K10)."""

    time: float
    frequency: float                   # rad/s, of the least-damped mode
    damping: float                     # its damping ratio
    alpha: float                       # rad, |alpha| flown
    airframe_stable: bool              # M_alpha < 0: the airframe alone turns back
    trim_alpha: float | None = None    # rad, |alpha| the full deflection balances


@dataclass(frozen=True, slots=True)
class GainTable:
    times: tuple[float, ...]
    gains: tuple[tuple[float, float, float, float], ...]

    def at(self, t: float) -> tuple[float, float, float, float]:
        """Linear between rows; the first and the last row are held outside them."""
        if t <= self.times[0]:
            return self.gains[0]
        if t >= self.times[-1]:
            return self.gains[-1]
        i = bisect.bisect_right(self.times, t) - 1
        w = (t - self.times[i]) / (self.times[i + 1] - self.times[i])
        return tuple(a + w * (b - a) for a, b in zip(self.gains[i], self.gains[i + 1]))


@dataclass(frozen=True, slots=True)
class ControlledRun:
    """One flight and what its controller did.

    The extremes cover the control window (K7): off the rail, q at least 1 % of
    its peak and, for a thrust vector, the thrust at least 10 % of its peak.
    The airframe alone is measured over the window of the stated effector.
    """

    controller: str
    flight: Flight | None              # None when the run was refused
    lost_at: float | None = None       # K8, s; the flight ends there
    max_error: float | None = None     # |theta_c - theta|, rad
    max_error_time: float | None = None
    burnout_error: float | None = None  # theta_c - theta at burnout, rad
    max_q_alpha: float | None = None   # largest q |alpha|, Pa rad
    max_q_alpha_time: float | None = None
    peak_deflection: float = 0.0
    travel: float = 0.0                # sum of |change of delta|, rad; stepper: of its count
    limited_share: float = 0.0         # of the time the controller acts
    capped_share: float = 0.0          # of that time, with s at its limit
    peak_hinge: float | None = None    # largest |hinge moment|, N m; fins only
    peak_panel_angle: float | None = None  # largest |alpha + delta|, rad; fins only
    panel_drag_share: float | None = None  # impulse of the panel's axial force / of the drag
    window: tuple[float, float] | None = None  # the control window, s
    loop: tuple[LoopPoint, ...] = ()
    table: GainTable | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    motor: MotorFacts | None = None    # flown with an AER-10 motor (AER-11)


def _error(code: str, message: str, field: str) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, field)


def check_autopilot(vehicle: Vehicle, inputs: FlightInputs, control: ControlAnalysis,
                    pitch: PitchAnalysis, autopilot: AutopilotInputs,
                    motor: ServoSpec | StepperSpec | None = None) -> tuple[Diagnostic, ...]:
    """Every refusal, before anything flies."""
    errors = _check(vehicle, inputs)
    if motor is not None:
        errors += check_motor_for(pitch.model.effector, motor)
    bad = []
    p = autopilot.program
    if not (math.isfinite(p.start) and p.start >= 0.0):
        bad.append("a turn that starts at ignition or later")
    if not (math.isfinite(p.final) and 0.0 < p.final <= math.pi / 2.0):
        bad.append("a final attitude above 0° and at most 90°")
    if not (math.isfinite(p.rate) and p.rate >= 0.0):
        bad.append("a turn rate of zero or more")
    elif p.rate == 0.0 and p.final != inputs.rail_elevation:
        bad.append("a turn rate above zero, because the final attitude is not the rail's")
    if not (math.isfinite(autopilot.schedule_limit) and autopilot.schedule_limit >= 1.0):
        bad.append("a largest schedule factor of 1 or more")
    k_t = autopilot.tracking_gain
    if k_t is not None and not (math.isfinite(k_t) and k_t >= 0.0):
        bad.append("an anti-windup gain of zero or more, when stated")
    if bad:
        errors.append(_error("AUTOPILOT_INPUT_INVALID", "State " + "; ".join(bad) + ".",
                             "autopilot"))
    if pitch.model.effector == "tvc" and control.thrust_vector is None:
        errors.append(_error("AUTOPILOT_INPUT_INVALID",
                             "The pitch controller uses a thrust vector, but Control Surfaces "
                             "states no gimbal.", "effector"))
    return tuple(errors)


class _Effector:
    """The control force per radian and where it acts, at the flight's own Mach."""

    def __init__(self, vehicle: Vehicle, control: ControlAnalysis, kind: str):
        self.fins = kind == "fins"
        self.area = vehicle.reference_area
        if self.fins:
            aspect = cp_aspect(vehicle.fin_sets[control.surface.fin_index])
            self.grid = tuple(m for m in _MACH_GRID if fin_cp_known(m, aspect))
            rows = [control_power(vehicle, control.surface, m) for m in self.grid]
            self.cn_delta = tuple(r.cn_delta for r in rows)
            self.x_delta = tuple(r.x_delta for r in rows)
            self.panel = tuple(r.single_fin_cn_alpha for r in rows)
            self.k_alpha, self.k_delta = rows[0].panel_alpha, rows[0].panel_deflection
            self.hinge = (vehicle.fin_sets[control.surface.fin_index].root_leading_edge
                          + control.surface.hinge_from_root_le)
        else:
            self.gimbal = control.thrust_vector.gimbal_x

    def slope(self, q: float, mach: float, thrust: float) -> tuple[float, float]:
        """``(Z_delta, X_delta)``; above Mach 0.999 the fins have no relation, and a fin of
        low aspect ratio has no known CP above Mach 0.5."""
        if not self.fins:
            return thrust, self.gimbal
        if mach > self.grid[-1]:
            raise _OutOfDomain("control" if mach > _MACH_GRID[-1] else "control_cp")
        return (q * self.area * _interp(self.grid, self.cn_delta, mach),
                _interp(self.grid, self.x_delta, mach))

    def hinge_moment(self, q: float, mach: float, alpha: float, delta: float) -> float:
        """AER-4 C6 at the flight's own condition: one panel, about its hinge line."""
        if not self.fins or mach > self.grid[-1]:
            return 0.0
        force = (q * self.area * _interp(self.grid, self.panel, mach)
                 * (self.k_alpha * alpha + self.k_delta * delta))
        return force * (_interp(self.grid, self.x_delta, mach) - self.hinge)


class _Law:
    """The stated controller: the same gains AER-5 solved at its design point."""

    def __init__(self, kind: str, pitch: PitchAnalysis, autopilot: AutopilotInputs,
                 table: GainTable | None = None):
        self.kind = kind
        self.pid = pitch.pid if kind in (PID, PID_SCHEDULED) else None
        self.scheduled = kind == PID_SCHEDULED
        self.gain = pitch.lqr_gain
        self.table = table
        self.design = pitch.model.effectiveness
        self.cap = autopilot.schedule_limit
        self.k_t = autopilot.tracking_gain or 0.0
        self.limit = pitch.deflection_limit

    def factor(self, mu: float) -> float:
        if not self.scheduled:
            return 1.0
        return self.cap if abs(mu) * self.cap <= self.design else self.design / abs(mu)

    def lqr(self, t: float) -> tuple[float, float, float, float]:
        return self.gain if self.table is None else self.table.at(t)

    def command(self, t, error, alpha, omega, delta, integral, mu, limit=None):
        """``(delta_c within the limit, i', s)``; AER-9 states a smaller limit."""
        if limit is None:
            limit = self.limit
        if self.pid is not None:
            s = self.factor(mu)
            u = s * (self.pid.kp * error - self.pid.kd * omega) + integral
            held = max(-limit, min(limit, u))
            return (math.copysign(1.0, mu) * held,
                    s * self.pid.ki * error + self.k_t * (held - u), s)
        k = self.lqr(t)
        u = k[0] * error - k[1] * alpha - k[2] * omega - k[3] * delta
        return max(-limit, min(limit, u)), 0.0, 1.0

    def slow(self, t, error, alpha, omega, integral, mu):
        """``(c, (k_s, k_w, k_a))``: the command before the limit as ``motor_drive`` reads it.

        ``c`` leaves out the LQR's gain on the deflection. A panel that sweeps W
        turns the vehicle by ``mu W`` in rate and by ``mu A`` in angle (AER-11 M3).
        """
        if self.pid is not None:
            s = self.factor(mu)
            u = s * (self.pid.kp * error - self.pid.kd * omega) + integral
            return math.copysign(1.0, mu) * u, (0.0, abs(mu) * s * self.pid.kd,
                                                abs(mu) * s * self.pid.kp)
        k = self.lqr(t)
        return (k[0] * error - k[1] * alpha - k[2] * omega,
                (k[3], mu * k[2], mu * (k[0] + k[1])))

    def bandwidth(self, t, mu, lag) -> float:
        """A rate the loop can move at, rad/s, for the step length."""
        if self.pid is not None:
            s = self.factor(mu)
            kp, kd = s * self.pid.kp, s * self.pid.kd
        else:
            k = self.lqr(t)
            kp, kd = abs(k[0]) + abs(k[1]), abs(k[2])
        return max(math.sqrt(abs(mu) * kp), math.sqrt(abs(mu) * kd / lag), self.k_t)


class _ControlledModel(_Model):
    """AER-6a's right-hand side with the control force, the actuator and the law.

    ``law`` None flies the airframe alone.
    """

    def __init__(self, vehicle: Vehicle, inputs: FlightInputs, drag, effector: _Effector,
                 law: _Law | None, pitch: PitchAnalysis, program: AttitudeProgram):
        super().__init__(vehicle, inputs, drag)
        self.top_q, self.leaving = 0.0, None
        self.effector = effector
        self.law = law
        self.lag = pitch.lag
        self.rate_limit = pitch.rate_limit
        self.limit = pitch.deflection_limit
        self.program = program

    def initial(self) -> list[float]:
        return super().initial() + [0.0, 0.0]

    def release(self, y) -> None:
        super().release(y)
        y[6] = y[7] = 0.0

    def _seen(self, y) -> float:
        """The deflection the controller is told."""
        return y[6]

    def _actuate(self, y, wanted: float, active: bool) -> tuple[float, bool]:
        """``(delta', at a limit)``: a first-order lag within its two limits."""
        delta = y[6]
        rate = (wanted - delta) / self.lag
        limited = False
        if abs(rate) > self.rate_limit:
            rate, limited = math.copysign(self.rate_limit, rate), True
        if abs(delta) >= self.limit - 1e-12 and delta * rate >= 0.0 and active:
            rate, limited = 0.0, True
        return rate, limited

    def stop(self, s: FlightSample) -> str | None:
        """K8: the angle of attack says that nothing holds the vehicle."""
        self.top_q = max(self.top_q, s.dynamic_pressure)
        if s.on_rail:
            return None
        # A strong wind gives a large angle at rail exit; losing control is growing past it.
        if self.leaving is None:
            self.leaving = abs(s.alpha)
        lost = any(abs(s.alpha) > max(angle, self.leaving)
                   and s.dynamic_pressure >= share * self.top_q for angle, share in LOST_RULES)
        return "control_lost" if lost else None

    def rates(self, t: float, y: list[float], on_rail: bool, after: bool = False):
        delta, integral = y[6], y[7]
        dy, aux = super().rates(t, y[:6], on_rail, after)
        theta_c = self.program.at(t, self.rail_angle)
        speed, mach, q, alpha, _, _, thrust = aux[:7]
        m, x_cg = aux[10], aux[11]
        inertia = self.mass.at(t)[2]
        z_d, x_d = (0.0, x_cg) if self.law is None else self.effector.slope(q, mach, thrust)
        mu = z_d * (x_cg - x_d) / inertia
        if on_rail:
            return dy + (0.0, 0.0), aux[:-1] + (
                (False, theta_c, 0.0, 0.0, 0.0, 1.0, mu, 0.0, False, 0.0), aux[-1])
        theta, omega = y[4], y[5]
        # Without a moment (a thrust vector after burnout) there is nothing to command.
        active = mu != 0.0
        if active:
            error = math.remainder(theta_c - theta, math.tau)
            wanted, i_dot, s = self.law.command(t, error, alpha, omega, self._seen(y),
                                                integral, mu)
        else:
            wanted, i_dot, s = 0.0, 0.0, 1.0
        rate, limited = self._actuate(y, wanted, active)
        cos_t, sin_t = math.cos(theta), math.sin(theta)
        if self.effector.fins or self.law is None:
            force, along = z_d * delta, 0.0
        else:
            force, along = thrust * math.sin(delta), thrust * (math.cos(delta) - 1.0)
        dy = (dy[0], dy[1], dy[2] + (along * cos_t - force * sin_t) / m,
              dy[3] + (along * sin_t + force * cos_t) / m, dy[4],
              dy[5] + force * (x_cg - x_d) / inertia, rate, i_dot)
        freq = aux[-1]
        if active or abs(delta) > 1e-9:
            freq = max(freq, FREQUENCY_STEP * LAG_STEPS / self.lag,
                       self.law.bandwidth(t, mu, self.lag) if active else 0.0)
        hinge = 0.0 if self.law is None else self.effector.hinge_moment(q, mach, alpha, delta)
        state = (active, theta_c, delta, wanted, integral, s, mu, force, limited, hinge)
        return dy, aux[:-1] + (state, freq)

    def sample(self, t: float, y: list[float], aux, on_rail: bool) -> ControlledSample:
        (speed, mach, q, alpha, gamma, wind, thrust, axial, normal, cd0, m, x_cg, x_cp,
         breakdown, state, _freq) = aux
        (active, command, delta, wanted, integral, s, mu, force, limited, hinge) = state
        return ControlledSample(
            t, y[0], y[1], y[2], y[3], y[4], y[5], speed, mach, q, alpha, gamma, wind, thrust,
            axial, normal, cd0, m, x_cg, x_cp, (x_cp - x_cg) / self.d_ref, on_rail, breakdown,
            active=active, command=command, deflection=delta, deflection_command=wanted,
            integral=integral, schedule=s, effectiveness=mu, control_force=force,
            limited=limited, hinge_moment=hinge)


class _MotorModel(_ControlledModel):
    """The same flight with an AER-10 motor on the panel (AER-11).

    The state gains the drive's own numbers behind ``delta`` and ``i``. One
    step of the flight predicts the command and the hinge load at its end as if
    the panel stood still, lets the drive move the panel through it in short
    steps, and takes the airframe through it with that motion known.
    """

    def __init__(self, vehicle, inputs, drag, effector, law, pitch, program, drive):
        super().__init__(vehicle, inputs, drag, effector, law, pitch, program)
        self.drive = drive
        self._last = None               # (y, what the drive needs there)

    def initial(self) -> list[float]:
        return super().initial() + list(self.drive.initial()[1:])

    def _drive_state(self, y) -> tuple[float, ...]:
        return (y[6], *y[8:])

    def _seen(self, y) -> float:
        return self.drive.seen(self._drive_state(y))

    def _actuate(self, y, wanted: float, active: bool) -> tuple[float, bool]:
        # the step moves the panel, not this rate; only the sample reads the limit
        return 0.0, active and self.drive.reading(self._drive_state(y), wanted)[1]

    def rates(self, t: float, y: list[float], on_rail: bool, after: bool = False):
        dy, aux = super().rates(t, y, on_rail, after)
        mach, q, alpha = aux[1:4]
        active, theta_c, mu = aux[-2][0], aux[-2][1], aux[-2][6]
        slow, feedback = 0.0, NO_FEEDBACK
        if active:
            slow, feedback = self.law.slow(t, math.remainder(theta_c - y[4], math.tau), alpha,
                                           y[5], y[7], mu)
        h0 = self.effector.hinge_moment(q, mach, alpha, 0.0)
        self._last = (y, slow, feedback, (h0, self.effector.hinge_moment(q, mach, 0.0, 1.0)))
        return dy + (0.0,) * (len(y) - 8), aux

    def step(self, t: float, y: list[float], h: float, k1, on_rail: bool) -> list[float]:
        if on_rail:
            return super().step(t, y, h, k1, on_rail)
        if self._last is None or self._last[0] is not y:
            self.rates(t, y, False, True)
        _, c0, feedback, load0 = self._last

        def ahead(dt, k, delta):
            out = [a + dt * b for a, b in zip(y, k)]
            out[6] = delta
            return out

        there = ahead(h, k1, y[6])
        there[4] += 0.5 * h * h * k1[5]
        self.rates(t + h, there, False)
        _, c1, _, load1 = self._last
        middle, end = self.drive.advance(self._drive_state(y), h, c0, c1, feedback, load0, load1)
        k2 = self.rates(t + h / 2, ahead(h / 2, k1, middle), False)[0]
        k3 = self.rates(t + h / 2, ahead(h / 2, k2, middle), False)[0]
        k4 = self.rates(t + h, ahead(h, k3, end[0]), False)[0]
        out = [a + h / 6.0 * (b1 + 2 * b2 + 2 * b3 + b4)
               for a, b1, b2, b3, b4 in zip(y, k1, k2, k3, k4)]
        out[6] = end[0]
        out[8:] = end[1:]
        return out

    def sample(self, t: float, y: list[float], aux, on_rail: bool) -> ControlledSample:
        s = super().sample(t, y, aux, on_rail)
        state = self._drive_state(y)
        return dataclasses.replace(
            s, motor_reading=self.drive.reading(state, s.deflection_command)[0],
            motor_peak=state[-1], counted=self.drive.seen(state))

    def facts(self, samples) -> MotorFacts:
        last = samples[-1]
        if self.drive.kind == SERVO:
            acting = [(a.motor_reading, b.time - a.time) for a, b in zip(samples, samples[1:])
                      if a.active]
            total = sum(dt for _, dt in acting)
            mean = sum(i * i * dt for i, dt in acting) / total if total > 0.0 else 0.0
            return MotorFacts(SERVO, peak_current=last.motor_peak, rms_current=math.sqrt(mean))
        lost, angle = self.drive.lost(last.motor_reading)
        return MotorFacts(self.drive.kind, peak_load_angle=last.motor_peak, lost_steps=lost,
                          lost_angle=angle)

    def loop_matrix(self, frozen: PitchModel, s: ControlledSample, **law) -> np.ndarray:
        """M7: the servo's own linear loop; a stepper follows as fast as its rotor rings."""
        if self.drive.kind != SERVO:
            return closed_loop_matrix(frozen, 1.0 / self.drive.frequency, **law)
        load = (self.effector.hinge_moment(s.dynamic_pressure, s.mach, 1.0, 0.0),
                self.effector.hinge_moment(s.dynamic_pressure, s.mach, 0.0, 1.0))
        return servo_loop_matrix(frozen, self.drive.spec, self.drive.inertia, load, **law)


def _frozen(model: _Model, effector: _Effector, kind: str, s: FlightSample,
            jet: float | None) -> PitchModel | None:
    """The AER-5 linear model at one instant of a flight, or None outside its relations."""
    try:
        s0, s1, s2 = model.aero.normal(s.mach)
        z_d, x_d = effector.slope(s.dynamic_pressure, s.mach, s.thrust)
    except _OutOfDomain:
        return None
    _, x_cg, inertia = model.mass.at(s.time)
    d_aero = (s.dynamic_pressure * model.area / s.airspeed
              * (s2 - 2.0 * x_cg * s1 + x_cg * x_cg * s0))
    return linear_model(s.time, kind, s.airspeed, s.dynamic_pressure, model.area, s0, s1 / s0,
                        d_aero, s.thrust, z_d, x_d, s.mass, x_cg, inertia, model.mass.complete,
                        jet)


def _window(samples, fins: bool) -> list:
    """The control window of :class:`ControlledRun`."""
    q = ALPHA_CHECK_Q_FRACTION * max(s.dynamic_pressure for s in samples)
    thrust = 0.0 if fins else THRUST_FRACTION * max(s.thrust for s in samples)
    return [s for s in samples
            if not s.on_rail and s.dynamic_pressure >= q and s.thrust >= thrust]


def _thin(samples: list, count: int) -> list:
    """About ``count`` samples evenly spaced in time, the first and the last among them."""
    if len(samples) <= count:
        return list(samples)
    times = [s.time for s in samples]
    step = (times[-1] - times[0]) / (count - 1)
    picked = {min(bisect.bisect_left(times, times[0] + step * i), len(samples) - 1)
              for i in range(count)}
    return [samples[i] for i in sorted(picked | {len(samples) - 1})]


def _gain_table(model: _Model, effector: _Effector, pitch: PitchAnalysis, samples,
                jet: float | None) -> GainTable | None:
    """K6: the LQR of AER-5 solved again at instants of a flight that stayed in control."""
    times, gains = [], []
    for s in _thin(samples, TABLE_ROWS):
        frozen = _frozen(model, effector, pitch.model.effector, s, jet)
        k = None if frozen is None else lqr_gain(frozen, pitch.lag, pitch.lqr_weights)
        if k is not None:
            times.append(s.time)
            gains.append(tuple(float(v) for v in k))
    return GainTable(tuple(times), tuple(gains)) if len(times) >= 2 else None


def _loop(model: _Model, effector: _Effector, law: _Law | None, pitch: PitchAnalysis,
          samples, jet: float | None) -> tuple[LoopPoint, ...]:
    """K10: the least-damped mode, and the angle of attack the full deflection balances."""
    out = []
    for s in _thin(samples, LOOP_POINTS):
        frozen = _frozen(model, effector, pitch.model.effector, s, jet)
        if frozen is None:
            continue
        if law is None:
            matrix = frozen.matrices()[0]
        else:
            stated = ({"pid": law.pid, "scale": s.schedule} if law.pid is not None
                      else {"k": np.array(law.lqr(s.time))})
            matrix = (model.loop_matrix(frozen, s, **stated) if isinstance(model, _MotorModel)
                      else closed_loop_matrix(frozen, pitch.lag, **stated))
        mode = mode_of(np.linalg.eigvals(matrix))
        if mode is not None:
            trim = (None if law is None or frozen.m_alpha == 0.0 else
                    abs(frozen.m_delta / frozen.m_alpha) * pitch.deflection_limit)
            out.append(LoopPoint(s.time, *mode, abs(s.alpha), frozen.m_alpha < 0.0, trim))
    return tuple(out)


def _measure(controller: str, flight: Flight, fins: bool, cap: float, table: GainTable | None,
             loop, counted: bool = False) -> ControlledRun:
    """The numbers of one flight; ``loop`` forms the loop points from the window's samples."""
    samples = flight.samples
    window = _window(samples, fins)
    worst = max(window, key=lambda s: abs(s.error), default=None)
    stressed = max(window, key=lambda s: s.dynamic_pressure * abs(s.alpha), default=None)
    burnout = next((s for s in samples if abs(s.time - flight.burnout_time) < 1e-9), None)
    run = ControlledRun(
        controller, flight,
        lost_at=samples[-1].time if flight.stop_reason == "control_lost" else None,
        max_error=None if worst is None else abs(worst.error),
        max_error_time=None if worst is None else worst.time,
        burnout_error=None if burnout is None else burnout.error,
        max_q_alpha=None if stressed is None else stressed.dynamic_pressure * abs(stressed.alpha),
        max_q_alpha_time=None if stressed is None else stressed.time,
        window=(window[0].time, window[-1].time) if window else None,
        loop=loop(window), table=table)
    if controller == UNCONTROLLED:
        return run
    acting = [(a, b.time - a.time) for a, b in zip(samples, samples[1:]) if a.active]
    total = sum(dt for _, dt in acting)

    def share(chosen) -> float:
        return sum(dt for s, dt in acting if chosen(s)) / total if total > 0.0 else 0.0

    more = {}
    if fins:
        drag = sum(s.axial_force * dt for s, dt in acting)
        panel = sum(s.control_force * math.sin(s.deflection) * dt for s, dt in acting)
        more = dict(
            peak_hinge=max(abs(s.hinge_moment) for s in samples),
            peak_panel_angle=max((abs(s.alpha + s.deflection) for s in window), default=0.0),
            panel_drag_share=panel / drag if drag > 0.0 else None)
    # A stepper's rotor rings about its count faster than the samples follow; the count does not.
    where = (lambda s: s.counted) if counted else (lambda s: s.deflection)
    return dataclasses.replace(
        run, peak_deflection=max(abs(s.deflection) for s in samples),
        travel=sum(abs(where(b) - where(a)) for a, b in zip(samples, samples[1:])),
        limited_share=share(lambda s: s.limited),
        capped_share=share(lambda s: controller == PID_SCHEDULED and s.schedule >= cap), **more)


def fly_controllers(vehicle: Vehicle, inputs: FlightInputs, control: ControlAnalysis,
                    pitch: PitchAnalysis, actuator: Actuator, autopilot: AutopilotInputs,
                    motor: ServoSpec | StepperSpec | None = None) -> Iterator[ControlledRun]:
    """Fly the airframe alone, then each controller; a caller may draw between two flights.

    With a ``motor`` the four controllers fly once more with it; those runs
    carry their :class:`MotorFacts`. Both scheduled LQRs read the table solved
    along the scheduled PID's flight with the stated actuator (M6).

    Raises ``ValueError`` when :func:`check_autopilot` refuses the inputs.
    """
    drag, errors = _prepare(vehicle, inputs, list(
        check_autopilot(vehicle, inputs, control, pitch, autopilot, motor)))
    if errors:
        raise ValueError("; ".join(d.message for d in errors))
    effector = _Effector(vehicle, control, pitch.model.effector)
    cap, jet = autopilot.schedule_limit, inputs.jet_damping
    drive = None if motor is None else make_drive(
        motor, panel_inertia(vehicle, control.surface.fin_index,
                             control.surface.hinge_from_root_le), pitch.deflection_limit)
    plan = [(kind, None) for kind in CONTROLLERS]
    if drive is not None:
        plan += [(kind, drive) for kind in CONTROLLERS if kind != UNCONTROLLED]
    table, missing = None, ""
    for kind, moved_by in plan:
        idle = None if moved_by is None else MotorFacts(moved_by.kind)
        if kind == LQR_SCHEDULED and table is None:
            yield ControlledRun(kind, None, motor=idle, diagnostics=(Diagnostic(
                "GAIN_TABLE_NOT_SOLVED", Severity.WARNING,
                "The gain table is solved along the flight of the scheduled PID. " + missing,
                "lqr"),))
            continue
        law = None if kind == UNCONTROLLED else _Law(kind, pitch, autopilot,
                                                     table if kind == LQR_SCHEDULED else None)
        stated = (vehicle, inputs, drag, effector, law, pitch, autopilot.program)
        model = _ControlledModel(*stated) if moved_by is None else _MotorModel(*stated, moved_by)
        solution = _integrate(vehicle, inputs, model, drag)
        if solution.value is None:
            yield ControlledRun(kind, None, motor=idle, diagnostics=solution.diagnostics)
            if moved_by is None:
                missing = "That flight was refused."
            continue
        run = _measure(kind, solution.value, effector.fins, cap,
                       None if law is None else law.table,
                       lambda window: _loop(model, effector, law, pitch, window, jet),
                       counted=moved_by is not None and moved_by.kind != SERVO)
        if moved_by is not None:
            run = dataclasses.replace(run, motor=model.facts(solution.value.samples))
        elif kind == PID_SCHEDULED:
            if run.lost_at is None:
                table = _gain_table(model, effector, pitch,
                                    _window(run.flight.samples, effector.fins), jet)
                missing = "The Riccati equation has no stabilising solution along it."
            else:
                missing = f"That flight lost control at t = {run.lost_at:.3g} s."
        yield dataclasses.replace(run, diagnostics=_diagnose(
            run, solution, actuator if moved_by is None else Actuator(torque=moved_by.torque),
            autopilot, getattr(moved_by, "acceleration_limit", None)))


def _diagnose(run: ControlledRun, solution: Solution[Flight], actuator: Actuator,
              autopilot: AutopilotInputs,
              ramp: float | None = None) -> tuple[Diagnostic, ...]:
    """What the flight says, then what the controller says."""
    out = [d for d in solution.diagnostics if d.severity is Severity.WARNING
           or d.code == "FLIGHT_STOPPED"]

    def add(code, severity, message, field):
        out.append(Diagnostic(code, severity, message, field))

    growing = [p for p in run.loop if p.damping < 0.0]
    if growing:
        fastest = max(growing, key=lambda p: -p.damping * p.frequency)
        add("LOOP_UNSTABLE_IN_FLIGHT", Severity.WARNING,
            f"The {'airframe alone' if run.controller == UNCONTROLLED else 'control loop'} is "
            f"unstable at {len(growing)} of the {len(run.loop)} instants examined. At t = "
            f"{fastest.time:.3g} s a disturbance grows fastest, by a factor e in "
            f"{-1.0 / (fastest.damping * fastest.frequency):.3g} s.", "controller")
    short = next((p for p in run.loop if p.trim_alpha is not None and not p.airframe_stable
                  and p.alpha > p.trim_alpha), None)
    if short is not None:
        add("CONTROL_AUTHORITY_SHORT", Severity.WARNING,
            f"At t = {short.time:.3g} s |α| is {math.degrees(short.alpha):.3g}°, but the full "
            f"deflection balances only {math.degrees(short.trim_alpha):.3g}°. The airframe alone "
            "is unstable there, and even the full deflection does not turn it back.", "effector")
    if run.motor is not None and run.motor.lost_steps:
        add("MOTOR_STEPS_LOST", Severity.WARNING,
            f"The rotor lost {abs(run.motor.lost_steps)} full steps, "
            f"{math.degrees(abs(run.motor.lost_angle)):.3g}° at the panel. The step count does "
            "not show it; only the attitude error does.", "motor")
    if ramp is not None and run.lost_at is not None:
        # from rest to rest at the stated step acceleration, below the stated step rate
        add("STEPPER_RAMP_SLOW", Severity.INFO,
            f"The step ramp takes at least {2.0 * math.sqrt(run.peak_deflection / ramp):.2g} s to "
            f"move the panel by the {math.degrees(run.peak_deflection):.3g}° reached here. The "
            "damping of the frozen loop counts only the rotor's own ringing, so it holds for "
            "corrections of a few microsteps.", "motor")
    if run.motor is not None and run.limited_share > 0.0:
        add("MOTOR_SATURATES", Severity.INFO,
            ("The servo's duty or current is at its limit" if run.motor.kind == SERVO
             else "The stepper runs at its largest step rate, or against its stop,")
            + f" for {100.0 * run.limited_share:.2g} % of the time the controller acts.", "motor")
    elif run.limited_share > 0.0:
        add("ACTUATOR_SATURATES", Severity.INFO,
            f"The actuator is at its rate or deflection limit for "
            f"{100.0 * run.limited_share:.2g} % of the time the controller acts.", "actuator")
    if run.capped_share > 0.0:
        add("SCHEDULE_AT_LIMIT", Severity.INFO,
            f"The schedule asks for more than its largest factor "
            f"{autopilot.schedule_limit:g} during {100.0 * run.capped_share:.2g} % of the time "
            "the controller acts. The "
            + ("thrust is too low" if run.peak_hinge is None else "air is too thin or too slow")
            + " for the design response.", "schedule")
    if run.peak_hinge is not None:
        if actuator.torque is not None and run.peak_hinge > actuator.torque:
            add("ACTUATOR_TORQUE_SHORT", Severity.WARNING,
                f"The hinge moment reaches {run.peak_hinge:.3g} N·m, above the "
                + (f"stated actuator torque {actuator.torque:.3g} N·m. The flight assumes the "
                   "actuator still moves." if run.motor is None else
                   f"motor's largest torque {actuator.torque:.3g} N·m: the air moves the panel "
                   "there."),
                "actuator.torque")
        if run.peak_panel_angle is not None and run.peak_panel_angle > LINEAR_ANGLE_LIMIT:
            add("PANEL_ANGLE_ABOVE_LINEAR", Severity.WARNING,
                f"|α + δ| on the panel reaches {math.degrees(run.peak_panel_angle):.3g}°, above "
                "the 10° linear range of the control power.", "effector")
        if run.panel_drag_share is not None:
            add("PANEL_DRAG_NOT_MODELLED", Severity.INFO,
                "The drag a deflected panel adds is not modelled, so this apogee is an upper "
                "bound. If the panel force were normal to the panel, its axial part would add "
                f"{100.0 * run.panel_drag_share:.3g} % to the drag impulse.", "effector")
    return tuple(out)
