"""Pitch, yaw and roll control in the 6-DOF flight (AER-9).

The thirteen states of AER-6b gain the deflections of the effector and one
integral per axis. The moving set has four panels in '+' arrangement; panel
``k`` sits at the angle ``phi_k = 0, 90, 180, 270 deg`` from body y towards
body z, and a positive ``delta_k`` pushes it along ``t_k = (-sin phi_k,
cos phi_k)``, which rolls the body positively. Three commands share them::

    delta_k = delta_roll + cos(phi_k) delta_pitch - sin(phi_k) delta_yaw

so a pitch command moves the pair on the y axis, a yaw command the other pair
and a roll command all four. Roll is served first, up to its stated limit;
pitch and yaw get what is left of each panel's travel.

The attitude error is split (swing and twist): the angle between the nose and
the commanded direction, resolved on the two body axes, drives pitch and yaw
and does not depend on the roll angle; the remaining rotation about the body
axis is the roll error. Each of pitch and yaw runs the stated AER-5 law of
AER-8, unchanged, because the vehicle is axisymmetric. Roll runs its own PID::

    u = s (K_phi e_phi - K_w p) + i,   i' = s K_i e_phi + k_t (sat(u) - u)

Four flights of one launch: the airframe alone, pitch, pitch and yaw, and all
three axes.

A body that rolls carries its panels with it while they are still moving, so
the lag of the actuator turns part of a pitch command into yaw. With
``z = z_y + i z_z`` for every transverse vector and the AER-5 matrix ``A`` of
one plane, the two planes become ``z' = (A - i p D) z`` with ``D = diag(1, 1,
1 - I_x/I_t, 0, 0)``: attitude, angle of attack and (less the gyroscopic part)
pitch rate stay behind when the body turns, deflection and integral turn with
it. The smallest ``|p|`` at which a mode grows is the critical roll rate.

Design record: ``docs/engineering/design/AER9_THREE_AXIS_CONTROL.md``.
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
from rocketforge.physics.aerodynamics.barrowman import single_fin_cn_alpha

from .control import Actuator, ControlAnalysis
from .controlled_flight import (
    LAG_STEPS,
    LOST_RULES,
    LQR,
    PID,
    PID_SCHEDULED,
    AutopilotInputs,
    _Effector,
    _frozen,
    _Law,
    _thin,
    _window,
    check_autopilot,
)
from .fin_design import LINEAR_ANGLE_LIMIT
from .flight import (
    ESTIMATE_MACH_LIMIT,
    FREQUENCY_STEP,
    Flight,
    FlightInputs,
    FlightSample,
    _MACH_GRID,
    _integrate,
    _interp,
    _OutOfDomain,
    _prepare,
)
from .flight6 import _check6, _matrix, _Model6, _quat_mul, _Roll
from .geometry import Vehicle
from .pitch_control import PidGains, PitchAnalysis, PitchModel, closed_loop_matrix, mode_of

__all__ = [
    "AIRFRAME",
    "LAWS",
    "MODES",
    "PANEL_ANGLES",
    "PITCH",
    "PITCH_YAW",
    "THREE_AXIS",
    "AxisRun",
    "AxisSample",
    "CouplingPoint",
    "RollLoop",
    "ThreeAxisInputs",
    "check_three_axis",
    "coupled_growth",
    "critical_roll_rate",
    "design_plane",
    "fly_axes",
    "mix",
    "roll_loop",
    "roll_refusal",
    "unmix",
    "used_roll_inertia",
]

AIRFRAME = "none"
PITCH = "pitch"
PITCH_YAW = "pitch_yaw"
THREE_AXIS = "three_axis"
MODES = (AIRFRAME, PITCH, PITCH_YAW, THREE_AXIS)
#: The pitch-plane laws this page can run; AER-8's gain table belongs to its own flight.
LAWS = (PID, PID_SCHEDULED, LQR)

#: Panel positions from body y towards body z; the pitch pair is the first and the third.
PANEL_ANGLES = (0.0, math.pi / 2.0, math.pi, 1.5 * math.pi)
_COS = (1.0, 0.0, -1.0, 0.0)
_SIN = (0.0, 1.0, 0.0, -1.0)
#: T9: instants at which the critical roll rate is solved.
COUPLING_POINTS = 60
#: T9: the search for the critical roll rate ends at this many actuator corner frequencies.
SEARCH_CORNERS = 4.0
_SEARCH_STEPS = 80


def mix(pitch: float, yaw: float, roll: float) -> tuple[float, float, float, float]:
    """The four panel deflections of three commands."""
    return tuple(roll + c * pitch - s * yaw for c, s in zip(_COS, _SIN))


def unmix(panels) -> tuple[float, float, float, float]:
    """``(pitch, yaw, roll, idle)``; ``idle`` moves opposite pairs against each other.

    The idle combination gives no force and no moment in this linear model.
    """
    a, b, c, d = panels
    return (a - c) / 2.0, (d - b) / 2.0, (a + b + c + d) / 4.0, (a - b + c - d) / 4.0


@dataclass(frozen=True, slots=True)
class ThreeAxisInputs:
    autopilot: AutopilotInputs
    law: str                           # one of LAWS, for pitch and for yaw
    roll: PidGains | None = None       # on the roll angle
    roll_limit: float | None = None    # rad, the largest deflection roll may ask for


@dataclass(frozen=True, slots=True)
class RollLoop:
    """The roll equation frozen at one instant: ``p' = l_delta delta - l_p p``."""

    effectiveness: float               # l_delta, 1/s^2 per rad of all four panels
    damping: float                     # l_p, 1/s
    frequency: float | None = None     # rad/s, of the least-damped mode with actuator lag
    ratio: float | None = None         # its damping ratio
    growth: float | None = None        # 1/s, largest real part


@dataclass(frozen=True, slots=True)
class CouplingPoint:
    """One instant of a flight whose pitch and yaw loops are both closed."""

    time: float
    roll_rate: float                   # rad/s, |p| flown
    growth: float                      # 1/s, largest real part at that roll rate
    critical: float | None             # rad/s; None: none below the search limit


@dataclass(frozen=True, slots=True)
class AxisSample(FlightSample):
    """An AER-6b sample with the state of the three-axis autopilot."""

    active: bool = False
    command: float = 0.0               # theta_c, rad
    pitch_error: float = 0.0           # rad, the nose must turn towards body z
    yaw_error: float = 0.0             # rad, towards body y
    roll_error: float = 0.0            # rad, twist about the body axis, in (-pi, pi]
    deflections: tuple[float, ...] = ()    # panels 1 to 4, or the gimbal in pitch and yaw
    wanted: tuple[float, ...] = ()         # after the limits
    schedule: float = 1.0              # s of pitch and yaw
    roll_schedule: float = 1.0
    effectiveness: float = 0.0         # mu, 1/s^2
    roll_effectiveness: float = 0.0    # l_delta, 1/s^2
    control_y: float = 0.0             # N, body axes
    control_z: float = 0.0
    control_roll: float = 0.0          # N m
    limited: bool = False              # an effector at its rate or deflection limit
    lateral_limit: float = 0.0         # rad, what roll left to pitch and yaw
    hinge_moment: float = 0.0          # N m, the largest of the panels in magnitude
    panel_angle: float = 0.0           # rad, the largest |alpha_k + delta_k|

    @property
    def error(self) -> float:
        """The angle between the nose and its commanded direction."""
        return math.hypot(self.pitch_error, self.yaw_error)


@dataclass(frozen=True, slots=True)
class AxisRun:
    """One flight and what its controllers did, over the control window of AER-8 K7."""

    mode: str
    flight: Flight | None
    lost_at: float | None = None
    max_error: float | None = None          # rad, pointing
    max_error_time: float | None = None
    burnout_error: float | None = None
    max_roll_error: float | None = None     # rad, three axes only
    max_roll_rate: float | None = None      # rad/s, |p|
    turned: float | None = None             # rad, the roll turned over the window
    max_q_alpha: float | None = None        # Pa rad, total angle of attack
    max_q_alpha_time: float | None = None
    peak_deflection: float = 0.0
    travel: float = 0.0                     # rad, summed over the effectors
    limited_share: float = 0.0
    peak_hinge: float | None = None
    peak_panel_angle: float | None = None
    window: tuple[float, float] | None = None
    coupling: tuple[CouplingPoint, ...] = ()
    roll_damping: float | None = None       # least damping ratio of the frozen roll loop
    roll_damping_time: float | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


def _error(code: str, message: str, field: str) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, field)


def roll_refusal(vehicle: Vehicle, control: ControlAnalysis, effector: str) -> Diagnostic | None:
    """T3: why this effector cannot be given the roll axis, or None."""
    if effector == "tvc":
        return Diagnostic(
            "ROLL_NOT_CONTROLLABLE", Severity.INFO,
            "One gimballed engine turns its thrust in pitch and yaw. The thrust line passes "
            "through the axis, so no deflection of it rolls the vehicle.", "effector")
    moving = vehicle.fin_sets[control.surface.fin_index]
    if any(f.root_leading_edge > moving.root_leading_edge for f in vehicle.fin_sets):
        return Diagnostic(
            "ROLL_FROM_CANARDS_NOT_MODELLED", Severity.WARNING,
            f"{moving.label} have fins behind them. Their wake rolls those fins the other way "
            "and can cancel or reverse the roll command. No relation for it is available here, "
            "so roll control is not flown.", "fin_set")
    return None


def check_three_axis(vehicle: Vehicle, inputs: FlightInputs, control: ControlAnalysis,
                     pitch: PitchAnalysis, axes: ThreeAxisInputs) -> tuple[Diagnostic, ...]:
    """Every refusal, before anything flies."""
    plane = dataclasses.replace(inputs, wind_from=None, fin_cant=(), roll_inertia=None)
    errors = list(check_autopilot(vehicle, plane, control, pitch, axes.autopilot))
    errors += _check6(vehicle, inputs)
    bad = []
    if axes.law not in LAWS:
        bad.append("a controller for pitch and yaw")
    if roll_refusal(vehicle, control, pitch.model.effector) is None:
        g = axes.roll
        if g is None or not (all(math.isfinite(v) and v >= 0.0 for v in (g.kp, g.ki, g.kd))
                             and g.kp > 0.0):
            bad.append("roll gains: K_φ above zero, K_i and K_ω of zero or more")
        if axes.roll_limit is None or not (
                math.isfinite(axes.roll_limit)
                and 0.0 < axes.roll_limit < pitch.deflection_limit):
            bad.append("a roll deflection limit above 0° and below the panel's "
                       f"{math.degrees(pitch.deflection_limit):g}°")
        if inputs.roll_inertia is None and not any(f.has_mass for f in vehicle.fin_sets):
            errors.append(_error(
                "ROLL_INERTIA_MISSING", "Roll control needs a roll inertia: none is stated and "
                "the fins carry no mass to form one.", "roll_inertia"))
    if bad:
        errors.append(_error("AXIS_INPUT_INVALID", "State " + "; ".join(bad) + ".", "axes"))
    return tuple(errors)


# -- the frozen loops ---------------------------------------------------------------


def coupled_matrix(a: np.ndarray, inertia_ratio: float, p: float) -> np.ndarray:
    """``A - i p D``: both planes as one complex state in body axes that turn at ``p``.

    ``a`` is the AER-5 closed loop of one plane, ``[theta, alpha, omega, delta(, i)]``.
    """
    d = np.zeros(a.shape[0])
    d[:3] = (1.0, 1.0, 1.0 - inertia_ratio)
    return a - 1j * p * np.diag(d)


def coupled_growth(a: np.ndarray, inertia_ratio: float, p: float) -> float:
    """The largest real part of ``A - i p D`` (1/s): above zero the two planes diverge."""
    return float(np.max(np.linalg.eigvals(coupled_matrix(a, inertia_ratio, p)).real))


def critical_roll_rate(a: np.ndarray, inertia_ratio: float, lag: float) -> float | None:
    """The least ``|p|`` (rad/s) at which a mode starts to grow, or None below the search limit.

    Zero when the loop is already unstable without roll.
    """
    if coupled_growth(a, inertia_ratio, 0.0) > 0.0:
        return 0.0
    top = SEARCH_CORNERS / lag
    low = 0.0
    for i in range(1, _SEARCH_STEPS + 1):
        high = top * i / _SEARCH_STEPS
        if coupled_growth(a, inertia_ratio, high) > 0.0:
            for _ in range(40):
                mid = 0.5 * (low + high)
                if coupled_growth(a, inertia_ratio, mid) > 0.0:
                    high = mid
                else:
                    low = mid
            return high
        low = high
    return None


class _RollPower:
    """The roll moment of the moving set per radian (the relation of AER-6b G4, Eq. 3.66)."""

    def __init__(self, vehicle: Vehicle, fin_index: int, model: _Model6):
        fins, _, arm, _ = model.roll.sets[fin_index]
        self.area = vehicle.reference_area
        self.slope = tuple(fins.count * arm * single_fin_cn_alpha(
            fins.root_chord, fins.tip_chord, fins.span, fins.sweep_distance, self.area, m)
            for m in _MACH_GRID)

    def at(self, q: float, mach: float) -> float:
        if mach > _MACH_GRID[-1]:
            raise _OutOfDomain("control")
        return q * self.area * _interp(_MACH_GRID, self.slope, mach)


def _roll_damping(model: _Model6, q: float, speed: float, mach: float) -> float:
    """``-dL/dp``, N m s: the damping of every fin set (Eqs. 3.69 and 3.70)."""
    beta = math.sqrt(1.0 - min(mach, ESTIMATE_MACH_LIMIT) ** 2)
    return sum(q * f.count * 2.0 * math.pi / beta * area / speed
               for f, _, _, area in model.roll.sets)


def _roll_matrix(l_delta: float, l_p: float, gains: PidGains, scale: float,
                 lag: float) -> np.ndarray:
    """[phi, p, delta, i] with the actuator lag; without an integral gain the first three."""
    m = np.zeros((4, 4))
    m[0, 1] = 1.0
    m[1, 1], m[1, 2] = -l_p, l_delta
    m[2] = (-scale * gains.kp / lag, -scale * gains.kd / lag, -1.0 / lag, 1.0 / lag)
    m[3, 0] = -scale * gains.ki
    return m if gains.ki > 0.0 else m[:3, :3]


def _roll_point(l_delta, l_p, gains, scale, lag) -> RollLoop:
    if gains is None:
        return RollLoop(l_delta, l_p)
    poles = np.linalg.eigvals(_roll_matrix(l_delta, l_p, gains, scale, lag))
    mode = mode_of(poles)
    return RollLoop(l_delta, l_p, *(mode or (None, None)), float(np.max(poles.real)))


def used_roll_inertia(vehicle: Vehicle, inputs: FlightInputs) -> float:
    """The stated roll inertia, else the fins' own (T8), kg m^2."""
    if inputs.roll_inertia is not None:
        return inputs.roll_inertia
    return _Roll(vehicle, inputs.fin_cant).inertia_fins


def roll_loop(vehicle: Vehicle, inputs: FlightInputs, control: ControlAnalysis,
              pitch: PitchAnalysis, gains: PidGains | None) -> RollLoop | None:
    """The roll loop at the design point of Pitch Control, where the schedule factor is 1."""
    if roll_refusal(vehicle, control, pitch.model.effector) is not None:
        return None
    drag, errors = _prepare(vehicle, inputs, [])
    if errors:
        return None
    model = _Model6(vehicle, inputs, drag)
    if model.roll_inertia <= 0.0:
        return None
    q, v = pitch.model.dynamic_pressure, pitch.model.speed
    mach = control.state.mach
    power = _RollPower(vehicle, control.surface.fin_index, model)
    return _roll_point(power.at(q, mach) / model.roll_inertia,
                       _roll_damping(model, q, v, mach) / model.roll_inertia,
                       gains, 1.0, pitch.lag)


# -- the flight ---------------------------------------------------------------------


class _AxisModel(_Model6):
    """AER-6b's right-hand side with the effectors, their lag and the laws of the open axes."""

    def __init__(self, vehicle: Vehicle, inputs: FlightInputs, drag, effector: _Effector,
                 mode: str, control: ControlAnalysis, pitch: PitchAnalysis,
                 axes: ThreeAxisInputs):
        super().__init__(vehicle, inputs, drag)
        fin_index = control.surface.fin_index
        self.effector = effector
        self.law = None if mode == AIRFRAME else _Law(axes.law, pitch, axes.autopilot)
        self.yaws = mode in (PITCH_YAW, THREE_AXIS)
        self.rolls = mode == THREE_AXIS
        self.program = axes.autopilot.program
        self.lag, self.rate_limit = pitch.lag, pitch.rate_limit
        self.limit = pitch.deflection_limit
        self.count = 4 if effector.fins else 2
        self.gains, self.roll_limit = axes.roll, axes.roll_limit
        self.cap = axes.autopilot.schedule_limit
        self.k_t = axes.autopilot.tracking_gain or 0.0
        self.power = _RollPower(vehicle, fin_index, self) if self.rolls else None
        self.roll_design = None
        if self.rolls and axes.law == PID_SCHEDULED:
            self.roll_design = (self.power.at(pitch.model.dynamic_pressure, control.state.mach)
                                / self.roll_inertia)
        # a stated cant of the moving set is part of its panels' angle
        self.cant = self.roll.sets[fin_index][1] if effector.fins else 0.0
        self.top_q, self.leaving = 0.0, None

    # -- the integrator's questions ---------------------------------------------

    def initial(self) -> list[float]:
        return super().initial() + [0.0] * (self.count + 3)

    def release(self, y) -> None:
        super().release(y)
        y[13:] = [0.0] * (self.count + 3)

    def stop(self, s: FlightSample) -> str | None:
        """AER-8 K8 on the total angle of attack."""
        self.top_q = max(self.top_q, s.dynamic_pressure)
        if s.on_rail:
            return None
        angle = s.total_alpha
        if self.leaving is None:
            self.leaving = angle
        lost = any(angle > max(limit, self.leaving) and s.dynamic_pressure >= share * self.top_q
                   for limit, share in LOST_RULES)
        return "control_lost" if lost else None

    # -- errors -------------------------------------------------------------------

    def errors(self, t: float, quat) -> tuple[float, float, float, float]:
        """``(theta_c, pitch error, yaw error, roll error)`` in body axes."""
        theta_c = self.program.at(t, self.rail_angle)
        R = _matrix(*quat)
        nx, nz = math.cos(theta_c), math.sin(theta_c)
        ahead = R[0][0] * nx + R[2][0] * nz
        left = R[0][1] * nx + R[2][1] * nz
        up = R[0][2] * nx + R[2][2] * nz
        across = math.hypot(left, up)
        angle = math.atan2(across, ahead)
        scale = angle / across if across > 1e-12 else 1.0
        w, x, y, z = quat
        e = _quat_mul((w, -x, -y, -z), (math.cos(theta_c / 2.0), 0.0, -math.sin(theta_c / 2.0), 0.0))
        twist = math.remainder(2.0 * math.atan2(e[1], e[0]), math.tau)
        return theta_c, scale * up, scale * left, twist

    # -- the right-hand side --------------------------------------------------------

    def rates(self, t: float, y: list[float], on_rail: bool, after: bool = False):
        dy, aux = super().rates(t, y[:13], on_rail, after)
        n = math.sqrt(sum(c * c for c in y[6:10]))
        quat = tuple(c / n for c in y[6:10])
        theta_c, e_pitch, e_yaw, e_roll = self.errors(t, quat)
        speed, mach, q, alpha, _, _, thrust = aux[:7]
        m, x_cg, beta = aux[10], aux[11], aux[14]
        inertia = self.mass.at(t)[2]
        z_d, x_d = (0.0, x_cg) if self.law is None else self.effector.slope(q, mach, thrust)
        mu = z_d * (x_cg - x_d) / inertia
        count = self.count
        panels, held = y[13:13 + count], y[13 + count:]
        if on_rail:
            idle = (0.0,) * count
            state = (False, theta_c, 0.0, 0.0, 0.0, idle, idle, 1.0, 1.0, mu, 0.0, 0.0, 0.0, 0.0,
                     False, self.limit, 0.0, 0.0)
            return dy + (0.0,) * (count + 3), aux[:-1] + (state, aux[-1])
        active = mu != 0.0
        p, omega_pitch, omega_yaw = y[10], -y[11], y[12]
        if self.effector.fins:
            d_pitch, d_yaw, d_roll, _ = unmix(panels)
        else:
            (d_pitch, d_yaw), d_roll = panels, 0.0
        # Roll first (T6): pitch and yaw share what it leaves of each panel's travel.
        l_delta = u_roll = i_roll = 0.0
        s_roll, limit = 1.0, self.limit
        if self.rolls and active:
            l_delta = self.power.at(q, mach) / self.roll_inertia
            if self.roll_design is not None:
                s_roll = (self.cap if l_delta * self.cap <= self.roll_design
                          else self.roll_design / l_delta)
            u = s_roll * (self.gains.kp * e_roll - self.gains.kd * p) + held[2]
            u_roll = max(-self.roll_limit, min(self.roll_limit, u))
            i_roll = s_roll * self.gains.ki * e_roll + self.k_t * (u_roll - u)
            limit = self.limit - abs(u_roll)
        # The laws read the angle of attack as a vector, like the pointing error: its size is the
        # angle between axis and flow, so it does not jump when the flow comes from behind.
        ahead = 1.0 if abs(alpha) <= math.pi / 2.0 else -1.0
        across = math.hypot(math.tan(alpha), math.tan(beta))
        scale = ahead * math.atan2(across, ahead) / across if across > 1e-12 else 1.0
        flow_pitch, flow_yaw = scale * math.tan(alpha), -scale * math.tan(beta)
        u_pitch = u_yaw = i_pitch = i_yaw = 0.0
        s = 1.0
        if active:
            u_pitch, i_pitch, s = self.law.command(t, e_pitch, flow_pitch, omega_pitch, d_pitch,
                                                   held[0], mu, limit)
            if self.yaws:
                u_yaw, i_yaw, s = self.law.command(t, e_yaw, flow_yaw, omega_yaw, d_yaw, held[1],
                                                   mu, limit)
        wanted = mix(u_pitch, u_yaw, u_roll) if self.effector.fins else (u_pitch, u_yaw)
        moves, limited = [], False
        for now, goal in zip(panels, wanted):
            rate = (goal - now) / self.lag
            if abs(rate) > self.rate_limit:
                rate, limited = math.copysign(self.rate_limit, rate), True
            if abs(now) >= self.limit - 1e-12 and now * rate >= 0.0 and active:
                rate, limited = 0.0, True
            moves.append(rate)
        # Forces and moments in body axes.
        roll_moment = 0.0
        if self.law is None:
            fx = fy = fz = 0.0
        elif self.effector.fins:
            fx, fy, fz = 0.0, z_d * d_yaw, z_d * d_pitch
            if self.rolls:
                roll_moment = l_delta * self.roll_inertia * d_roll
        else:
            fx = thrust * (math.cos(d_pitch) * math.cos(d_yaw) - 1.0)
            fy = thrust * math.cos(d_pitch) * math.sin(d_yaw)
            fz = thrust * math.sin(d_pitch)
        R = _matrix(*quat)
        arm = x_cg - x_d
        dy = list(dy)
        for i in range(3):
            dy[3 + i] += (R[i][0] * fx + R[i][1] * fy + R[i][2] * fz) / m
        if roll_moment != 0.0:
            dy[10] += roll_moment / self.roll_inertia
        dy[11] -= arm * fz / inertia
        dy[12] += arm * fy / inertia
        freq = max(aux[-1], abs(p))
        if active or any(abs(d) > 1e-9 for d in panels):
            freq = max(freq, FREQUENCY_STEP * LAG_STEPS / self.lag,
                       self.law.bandwidth(t, mu, self.lag) if active else 0.0)
        if l_delta > 0.0:
            freq = max(freq, math.sqrt(l_delta * s_roll * self.gains.kp),
                       math.sqrt(l_delta * s_roll * self.gains.kd / self.lag))
        hinge = angle = 0.0
        if self.law is not None and self.effector.fins:
            for c, sn, d in zip(_COS, _SIN, panels):
                local = c * alpha + sn * beta      # the flow angle that pushes along t_k
                moment = self.effector.hinge_moment(q, mach, local, d + self.cant)
                hinge = moment if abs(moment) > abs(hinge) else hinge
                angle = max(angle, abs(local + d + self.cant))
        state = (active, theta_c, e_pitch, e_yaw, e_roll, tuple(panels), tuple(wanted), s, s_roll,
                 mu, l_delta, fy, fz, roll_moment, limited, limit, hinge, angle)
        return tuple(dy) + tuple(moves) + (i_pitch, i_yaw, i_roll), aux[:-1] + (state, freq)

    def sample(self, t: float, y: list[float], aux, on_rail: bool) -> AxisSample:
        state = aux[-2]
        base = super().sample(t, y[:13], aux[:-2] + (aux[-1],), on_rail)
        fields = {f.name: getattr(base, f.name) for f in dataclasses.fields(FlightSample)}
        (active, command, e_pitch, e_yaw, e_roll, panels, wanted, s, s_roll, mu, l_delta, fy, fz,
         roll_moment, limited, limit, hinge, angle) = state
        return AxisSample(
            **fields, active=active, command=command, pitch_error=e_pitch, yaw_error=e_yaw,
            roll_error=e_roll, deflections=panels, wanted=wanted, schedule=s,
            roll_schedule=s_roll, effectiveness=mu, roll_effectiveness=l_delta, control_y=fy,
            control_z=fz, control_roll=roll_moment, limited=limited, lateral_limit=limit,
            hinge_moment=hinge, panel_angle=angle)


def _coupling(model: _AxisModel, pitch: PitchAnalysis, samples,
              jet: float | None) -> tuple[CouplingPoint, ...]:
    """T9: the two closed planes with the flown roll rate, and the rate they would bear."""
    out = []
    kind = pitch.model.effector
    for s in _thin(samples, COUPLING_POINTS):
        frozen = _frozen(model, model.effector, kind, s, jet)
        if frozen is None or frozen.m_delta == 0.0:
            continue
        a = _plane(frozen, model.law, pitch.lag, s.schedule, s.time)
        ratio = model.roll_inertia / frozen.inertia
        out.append(CouplingPoint(s.time, abs(s.roll_rate), coupled_growth(a, ratio, s.roll_rate),
                                 critical_roll_rate(a, ratio, pitch.lag)))
    return tuple(out)


def _plane(frozen: PitchModel, law: _Law, lag: float, scale: float, t: float) -> np.ndarray:
    """One plane's closed loop. Without an integral gain its idle state is left out."""
    if law.pid is None:
        return closed_loop_matrix(frozen, lag, k=np.array(law.lqr(t)))
    a = closed_loop_matrix(frozen, lag, pid=law.pid, scale=scale)
    return a if law.pid.ki > 0.0 else a[:4, :4]


def design_plane(control: ControlAnalysis, pitch: PitchAnalysis,
                 axes: ThreeAxisInputs) -> np.ndarray:
    """The closed loop of one plane at the design point of Pitch Control."""
    return _plane(pitch.model, _Law(axes.law, pitch, axes.autopilot), pitch.lag, 1.0, 0.0)


def _measure(mode: str, flight: Flight, model: _AxisModel, pitch: PitchAnalysis,
             jet: float | None) -> AxisRun:
    samples = flight.samples
    window = _window(samples, model.effector.fins)
    worst = max(window, key=lambda s: s.error, default=None)
    stressed = max(window, key=lambda s: s.dynamic_pressure * s.total_alpha, default=None)
    burnout = next((s for s in samples if abs(s.time - flight.burnout_time) < 1e-9), None)
    run = AxisRun(
        mode, flight,
        lost_at=samples[-1].time if flight.stop_reason == "control_lost" else None,
        max_error=None if worst is None else worst.error,
        max_error_time=None if worst is None else worst.time,
        burnout_error=None if burnout is None else burnout.error,
        max_roll_rate=max((abs(s.roll_rate) for s in window), default=None),
        turned=(sum(a.roll_rate * (b.time - a.time) for a, b in zip(window, window[1:]))
                if window else None),
        max_q_alpha=None if stressed is None else stressed.dynamic_pressure * stressed.total_alpha,
        max_q_alpha_time=None if stressed is None else stressed.time,
        window=(window[0].time, window[-1].time) if window else None)
    if mode == AIRFRAME:
        return run
    acting = [(a, b.time - a.time) for a, b in zip(samples, samples[1:]) if a.active]
    total = sum(dt for _, dt in acting)
    more = {}
    if model.effector.fins:
        more = dict(peak_hinge=max(abs(s.hinge_moment) for s in samples),
                    peak_panel_angle=max((s.panel_angle for s in window), default=0.0))
    if mode in (PITCH_YAW, THREE_AXIS):
        more["coupling"] = _coupling(model, pitch, window, jet)
    if mode == THREE_AXIS:
        more["max_roll_error"] = max((abs(s.roll_error) for s in window), default=None)
        points = [(_roll_point(s.roll_effectiveness, _roll_damping(
            model, s.dynamic_pressure, s.airspeed, s.mach) / model.roll_inertia,
            model.gains, s.roll_schedule, pitch.lag).ratio, s.time)
            for s in _thin([s for s in window if s.active], COUPLING_POINTS)]
        points = [v for v in points if v[0] is not None]
        if points:
            more["roll_damping"], more["roll_damping_time"] = min(points)
    return dataclasses.replace(
        run, peak_deflection=max(abs(d) for s in samples for d in s.deflections),
        travel=sum(abs(v - u) for a, b in zip(samples, samples[1:])
                   for u, v in zip(a.deflections, b.deflections)),
        limited_share=(sum(dt for s, dt in acting if s.limited) / total if total > 0.0 else 0.0),
        **more)


def fly_axes(vehicle: Vehicle, inputs: FlightInputs, control: ControlAnalysis,
             pitch: PitchAnalysis, actuator: Actuator,
             axes: ThreeAxisInputs) -> Iterator[AxisRun]:
    """Fly the four modes in order; a caller may draw between two flights.

    Raises ``ValueError`` when :func:`check_three_axis` refuses the inputs.
    """
    drag, errors = _prepare(vehicle, inputs,
                            list(check_three_axis(vehicle, inputs, control, pitch, axes)))
    if errors:
        raise ValueError("; ".join(d.message for d in errors))
    effector = _Effector(vehicle, control, pitch.model.effector)
    refusal = roll_refusal(vehicle, control, pitch.model.effector)
    for mode in MODES:
        if mode == THREE_AXIS and refusal is not None:
            yield AxisRun(mode, None, diagnostics=(refusal,))
            continue
        model = _AxisModel(vehicle, inputs, drag, effector, mode, control, pitch, axes)
        solution = _integrate(vehicle, inputs, model, drag)
        if solution.value is None:
            yield AxisRun(mode, None, diagnostics=solution.diagnostics)
            continue
        run = _measure(mode, solution.value, model, pitch, inputs.jet_damping)
        yield dataclasses.replace(run, diagnostics=_diagnose(run, solution, actuator, inputs))


def _diagnose(run: AxisRun, solution: Solution[Flight], actuator: Actuator,
              inputs: FlightInputs) -> tuple[Diagnostic, ...]:
    """What the flight says, then what the controllers say."""
    out = [d for d in solution.diagnostics if d.severity is Severity.WARNING
           or d.code == "FLIGHT_STOPPED"]

    def add(code, severity, message, field):
        out.append(Diagnostic(code, severity, message, field))

    growing = [p for p in run.coupling if p.growth > 1e-6]
    if growing:
        worst = max(growing, key=lambda p: p.growth)
        still = worst.critical == 0.0
        add("LOOP_UNSTABLE_IN_FLIGHT" if still else "ROLL_COUPLING_UNSTABLE", Severity.WARNING,
            f"At {len(growing)} of the {len(run.coupling)} instants examined the pitch and yaw "
            f"loops are unstable. At t = {worst.time:.3g} s a disturbance grows by a factor e in "
            f"{1.0 / worst.growth:.3g} s. " + (
                "They are unstable there even without roll." if still else
                f"The vehicle rolls at {math.degrees(worst.roll_rate):.3g}°/s there"
                + ("." if worst.critical is None else
                   f"; the loops bear {math.degrees(worst.critical):.3g}°/s.")), "roll")
    if run.roll_damping is not None and run.roll_damping < 0.0:
        add("ROLL_LOOP_UNSTABLE", Severity.WARNING,
            f"The roll loop itself is unstable at t = {run.roll_damping_time:.3g} s: its gains "
            "are too high for this actuator.", "roll")
    if run.limited_share > 0.0:
        add("ACTUATOR_SATURATES", Severity.INFO,
            f"At least one actuator is at its rate or deflection limit for "
            f"{100.0 * run.limited_share:.2g} % of the time the controllers act.", "actuator")
    if run.peak_hinge is not None:
        if actuator.torque is not None and run.peak_hinge > actuator.torque:
            add("ACTUATOR_TORQUE_SHORT", Severity.WARNING,
                f"The hinge moment reaches {run.peak_hinge:.3g} N·m, above the stated actuator "
                f"torque {actuator.torque:.3g} N·m. The flight assumes the actuator still moves.",
                "actuator.torque")
        if run.peak_panel_angle is not None and run.peak_panel_angle > LINEAR_ANGLE_LIMIT:
            add("PANEL_ANGLE_ABOVE_LINEAR", Severity.WARNING,
                f"|α + δ| on a panel reaches {math.degrees(run.peak_panel_angle):.3g}°, above "
                "the 10° linear range of the control power.", "effector")
        add("PANEL_DRAG_NOT_MODELLED", Severity.INFO,
            "The drag a deflected panel adds is not modelled, so this apogee is an upper bound.",
            "effector")
    if inputs.roll_inertia is None and run.max_roll_rate:
        add("ROLL_INERTIA_LOWER_BOUND", Severity.INFO,
            "No roll inertia is stated; the fins' own is used. The body, motor and payload add "
            "to it, so the roll here starts and stops faster than the vehicle's.", "roll_inertia")
    return tuple(out)
