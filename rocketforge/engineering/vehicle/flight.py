"""3-DOF pitch-plane flight from the pad to apogee (AER-6a).

State (x, z, v_x, v_z, theta, omega) over a flat Earth, x downrange and z up
from the launch site. With the air-relative velocity ``v_a = v - (W, 0)``,
flight-path angle ``gamma = atan2(v_az, v_ax)`` and ``alpha = theta - gamma``:

    m dv/dt   = (T - q A C_A) e_b + q A C_Na alpha e_n - m g e_z
    I domega/dt = -q A C_Na alpha (X_CP - X_CG) - (D_aero + C_da) omega

with ``e_b = (cos theta, sin theta)``, ``e_n = (-sin theta, cos theta)``,
``C_A = C_D0`` and ``D_aero = (q A / V) sum C_Na,i (X_i - X_CG)^2`` (Box,
Bishop & Hunt 2011 Eqs. 4-5 and 24-36 in the plane; AER-5 P3). On the rail
the vehicle moves along it only. Classical RK4 (OpenRocket Eqs. 4.20-4.22)
with the step limited by the weathercock frequency; steps land on every
thrust-curve point and turbulence sample; rail exit, apogee and the domain
stop are found by bisection on the step length.

The aerodynamic source is the RocketForge estimate (AER-2 normal force at the
local Mach, the AER-6a drag build-up) or a stated table. Where the source
has no value the flight stops there: the partial trajectory is returned and
nothing is extrapolated.

Design record: ``docs/engineering/design/AER6_FLIGHT_SIMULATION.md``.
Pure, Qt-free, SI. Angles in radians.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass

from rocketforge.core.result import Diagnostic, Severity, Solution, Status
from rocketforge.physics.aerodynamics import FinProfile
from rocketforge.physics.atmosphere import standard_atmosphere
from rocketforge.physics.flight import WGS84_SPHERICAL, PinkNoiseWind
from rocketforge.physics.flight.turbulence import SAMPLE_RATE

from .drag import DragBreakdown, DragInputs, drag_model
from .fin_design import ATMOSPHERE_MODEL, LINEAR_ANGLE_LIMIT
from .geometry import Vehicle, layout, validate
from .mass import burn_time, contributors, impulse_at, thrust_at, total_impulse
from .stability import aero_components

__all__ = [
    "AERO_ESTIMATE",
    "AERO_TABLE",
    "AERO_SOURCES",
    "MAX_STEP",
    "FREQUENCY_STEP",
    "ESTIMATE_MACH_LIMIT",
    "ALPHA_CHECK_Q_FRACTION",
    "AeroTableRow",
    "FlightInputs",
    "FlightSample",
    "FlightEvent",
    "Flight",
    "simulate_flight",
]

AERO_ESTIMATE = "estimate"
AERO_TABLE = "table"
AERO_SOURCES = (AERO_ESTIMATE, AERO_TABLE)
#: F11: the largest step, s.
MAX_STEP = 0.02
#: F11: the step is at most this many radians of the weathercock oscillation.
FREQUENCY_STEP = 0.15
#: AER-2's normal-force relations hold on [0, 1); the estimate's grid ends here.
ESTIMATE_MACH_LIMIT = 0.999
_MACH_GRID = tuple(i / 100.0 for i in range(100)) + (ESTIMATE_MACH_LIMIT,)
#: A flight still climbing after this long is stopped, s.
TIME_LIMIT = 3600.0
_BISECTIONS = 50
_TINY = 1e-12
#: F12: the angle-of-attack check covers the flight where q is at least this
#: fraction of the maximum q; near apogee the air speed is too low for the
#: angle to carry a force.
ALPHA_CHECK_Q_FRACTION = 0.01
DRAG_CURVE_LOW_MACH = 0.05   # first Mach of the published drag curve


@dataclass(frozen=True, slots=True)
class AeroTableRow:
    mach: float
    cd0: float
    cn_alpha: float           # per rad, on the vehicle reference area
    x_cp: float               # m from the nose tip


@dataclass(frozen=True, slots=True)
class FlightInputs:
    aero_source: str
    site_altitude: float               # m, geometric
    rail_length: float                 # m travelled on the rail
    rail_elevation: float              # rad from the horizontal
    wind_speed: float                  # m/s, positive downrange
    turbulence_intensity: float        # I_u = sigma_u / U
    seed: int
    roughness: float | None = None     # m, estimate only
    fin_profile: FinProfile | None = None
    table: tuple[AeroTableRow, ...] = ()
    nozzle_exit_diameter: float | None = None      # m
    thrust_reference_pressure: float | None = None  # Pa, where the curve was measured
    jet_damping: float | None = None   # C_da, N m s
    # AER-6b (6-DOF only; the pitch-plane model refuses them)
    launch_azimuth: float = 0.0        # rad, clockwise from north
    wind_from: float | None = None     # rad, the azimuth the wind blows from; None: along x
    fin_cant: tuple[float, ...] = ()   # rad per fin set, positive rolls the body +p
    roll_inertia: float | None = None  # kg m^2 about the axis, stated
    # AER-6c dispersion (neutral by default)
    thrust_scale: float = 1.0          # the whole curve; burn time and propellant unchanged
    drag_scale: float = 1.0            # C_D0
    dry_mass_scale: float = 1.0        # every non-propellant part, at the same CG
    dry_cg_shift: float = 0.0          # m, every non-propellant part moved aft


@dataclass(frozen=True, slots=True)
class FlightSample:
    time: float
    x: float
    altitude: float           # above the site
    vx: float
    vz: float
    theta: float
    omega: float
    airspeed: float
    mach: float
    dynamic_pressure: float
    alpha: float
    flight_path: float        # gamma, air-relative
    wind: float               # along x (the launch azimuth), m/s
    thrust: float
    axial_force: float        # q A C_A, N
    normal_force: float       # q A C_Na alpha, N
    cd0: float
    mass: float
    x_cg: float
    x_cp: float
    margin: float             # calibers
    on_rail: bool
    drag: DragBreakdown | None
    # AER-6b; zero in the pitch plane
    crossrange: float = 0.0   # m, to the left of the launch azimuth
    v_cross: float = 0.0
    wind_cross: float = 0.0   # along y, m/s
    sideslip: float = 0.0     # beta = atan2(v_b, u_b)
    heading: float = 0.0      # body axis azimuth left of the launch azimuth, rad
    roll: float = 0.0
    roll_rate: float = 0.0
    quaternion: tuple[float, float, float, float] | None = None

    @property
    def total_alpha(self) -> float:
        """The total angle of attack between the body axis and the air flow."""
        if self.sideslip == 0.0:
            return abs(self.alpha)
        angle = math.atan(math.hypot(math.tan(self.alpha), math.tan(self.sideslip)))
        return angle if abs(self.alpha) <= math.pi / 2.0 else math.pi - angle   # tail first


@dataclass(frozen=True, slots=True)
class FlightEvent:
    key: str
    label: str
    time: float
    altitude: float
    speed: float


@dataclass(frozen=True, slots=True)
class Flight:
    inputs: FlightInputs
    samples: tuple[FlightSample, ...]
    events: tuple[FlightEvent, ...]
    completed: bool                   # reached apogee
    stop_reason: str | None
    steps: int
    largest_step: float
    reference_area: float
    reference_diameter: float
    length: float
    inertia_complete: bool
    mach_limit: float                 # where the aerodynamic source ends
    drag_curve: tuple[tuple[float, DragBreakdown], ...]   # estimate, site atmosphere
    liftoff_time: float
    rail_exit_time: float | None
    rail_exit_speed: float | None
    rail_exit_alpha: float | None
    burnout_time: float
    burnout_altitude: float | None
    burnout_speed: float | None
    apogee: float | None
    apogee_time: float | None
    apogee_downrange: float | None
    max_speed: float
    max_speed_time: float
    max_mach: float
    max_q: float
    max_q_time: float
    max_q_altitude: float
    max_acceleration: float           # along the body axis, m/s^2
    max_alpha: float                  # |alpha| after rail exit where q >= 1 % of max q, rad
    max_alpha_time: float
    min_margin: float | None          # after rail exit, calibers
    min_margin_time: float | None
    # AER-6b
    six_dof: bool = False
    apogee_crossrange: float | None = None
    rail_exit_sideslip: float | None = None
    max_roll_rate: float = 0.0        # |p|, rad/s
    roll_inertia: float = 0.0         # as used, kg m^2


class _OutOfDomain(Exception):
    pass


def _interp(grid: tuple[float, ...], values: tuple[float, ...], x: float) -> float:
    i = bisect.bisect_right(grid, x) - 1
    i = min(max(i, 0), len(grid) - 2)
    x0, x1 = grid[i], grid[i + 1]
    return values[i] + (values[i + 1] - values[i]) * (x - x0) / (x1 - x0)


class _Mass:
    """AER-1's mass model in closed form: the dry part once, propellant by fraction."""

    __slots__ = ("m_dry", "s_dry", "j_dry", "m_prop", "x_prop", "i_prop", "complete",
                 "motor", "impulse")

    def __init__(self, vehicle: Vehicle, scale: float = 1.0, shift: float = 0.0):
        parts = contributors(vehicle, 0.0)
        dry = [p for p in parts if p.kind != "propellant"]
        prop = [p for p in parts if p.kind == "propellant"]
        m = scale * sum(p.mass for p in dry)
        s = scale * sum(p.mass * p.x_cg for p in dry)
        j = scale * sum(p.mass * p.x_cg ** 2 + (p.pitch_inertia or 0.0) for p in dry)
        # AER-6c H1: every dry part moved aft by `shift` keeps its own inertia.
        self.m_dry = m
        self.s_dry = s + m * shift
        self.j_dry = j + 2.0 * shift * s + m * shift * shift
        self.complete = all(p.pitch_inertia is not None for p in parts)
        motor = vehicle.motor
        self.motor = motor
        self.impulse = total_impulse(motor)
        self.m_prop = motor.propellant_mass
        self.x_prop = motor.propellant_x_cg
        self.i_prop = motor.propellant_pitch_inertia or 0.0

    def at(self, t: float) -> tuple[float, float, float]:
        """``(mass, x_cg, pitch inertia about the CG)``."""
        fraction = max(0.0, 1.0 - impulse_at(self.motor, t) / self.impulse)
        mp = self.m_prop * fraction
        m = self.m_dry + mp
        x = (self.s_dry + mp * self.x_prop) / m
        inertia = self.j_dry + mp * self.x_prop ** 2 + self.i_prop * fraction - m * x * x
        return m, x, inertia


class _Aero:
    """C_D0, C_Na and the damping moments of area at (M, Re)."""

    __slots__ = ("grid", "s0", "s1", "s2", "cd", "drag", "limit", "reference_area", "scale")

    def __init__(self, vehicle: Vehicle, inputs: FlightInputs, drag):
        self.reference_area = vehicle.reference_area
        self.drag = drag
        self.scale = inputs.drag_scale
        if inputs.aero_source == AERO_ESTIMATE:
            self.grid = _MACH_GRID
            s0, s1, s2 = [], [], []
            for mach in _MACH_GRID:
                comps = aero_components(vehicle, mach)
                s0.append(sum(c.cn_alpha for c in comps))
                s1.append(sum(c.cn_alpha * c.x_cp for c in comps))
                s2.append(sum(c.cn_alpha * c.x_cp ** 2 for c in comps))
            self.s0, self.s1, self.s2 = tuple(s0), tuple(s1), tuple(s2)
            self.cd = None
            self.limit = min(ESTIMATE_MACH_LIMIT, drag.mach_limit)
        else:
            rows = inputs.table
            self.grid = tuple(r.mach for r in rows)
            self.s0 = tuple(r.cn_alpha for r in rows)
            self.s1 = tuple(r.cn_alpha * r.x_cp for r in rows)
            self.s2 = tuple(r.cn_alpha * r.x_cp ** 2 for r in rows)
            self.cd = tuple(r.cd0 for r in rows)
            self.limit = rows[-1].mach

    def normal(self, mach: float) -> tuple[float, float, float]:
        """``sum C_Na,i X_i^k`` for k = 0, 1, 2."""
        if mach > self.limit:
            raise _OutOfDomain("aerodynamics")
        return (_interp(self.grid, self.s0, mach), _interp(self.grid, self.s1, mach),
                _interp(self.grid, self.s2, mach))

    def at(self, mach: float, reynolds: float, thrusting: bool):
        s0, s1, s2 = self.normal(mach)
        if self.cd is None:
            breakdown = self.drag.coefficient(mach, reynolds, thrusting)
            if breakdown is None:
                raise _OutOfDomain("aerodynamics")
            return self.scale * breakdown.total, s0, s1, s2, breakdown
        return self.scale * _interp(self.grid, self.cd, mach), s0, s1, s2, None


class _Model:
    """The right-hand side and everything it needs."""

    six_dof = False

    def __init__(self, vehicle: Vehicle, inputs: FlightInputs, drag):
        self.mass = _Mass(vehicle, inputs.dry_mass_scale, inputs.dry_cg_shift)
        self.aero = _Aero(vehicle, inputs, drag)
        self.thrust_scale = inputs.thrust_scale
        self.motor = vehicle.motor
        self.burn = burn_time(vehicle.motor)
        self.area = vehicle.reference_area
        self.d_ref = vehicle.reference_diameter
        self.length = layout(vehicle)[-1].x_aft
        self.site = inputs.site_altitude
        self.rail_angle = inputs.rail_elevation
        self.cos_r = math.cos(inputs.rail_elevation)
        self.sin_r = math.sin(inputs.rail_elevation)
        self.wind = PinkNoiseWind(inputs.wind_speed, inputs.turbulence_intensity, inputs.seed)
        self.turbulent = self.wind.sigma > 0.0
        self.jet = inputs.jet_damping or 0.0
        self.pressure_term = None
        if inputs.nozzle_exit_diameter is not None and inputs.thrust_reference_pressure is not None:
            self.pressure_term = (inputs.thrust_reference_pressure,
                                  math.pi * inputs.nozzle_exit_diameter ** 2 / 4.0)

    def thrust(self, t: float, pressure: float, after: bool = False) -> float:
        """The curve plus the pressure term; ``after`` takes the right-hand limit.

        A curve may end on a non-zero thrust. A step that starts there must
        not carry it, and a step that ends there must; the caller says which.
        """
        if after and t >= self.burn:
            return 0.0
        f = self.thrust_scale * thrust_at(self.motor, t)
        if f > 0.0 and self.pressure_term is not None:
            p_ref, area = self.pressure_term
            f += (p_ref - pressure) * area
        return max(f, 0.0)

    # -- the integrator's questions (the 6-DOF model answers them too) --------

    def initial(self) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0, self.rail_angle, 0.0]

    def moving(self, dy) -> bool:
        return dy[2] != 0.0 or dy[3] != 0.0

    def rail_speed(self, y) -> float:
        return y[2] * self.cos_r + y[3] * self.sin_r

    def rail_distance(self, y) -> float:
        return y[0] * self.cos_r + y[1] * self.sin_r

    def release(self, y) -> None:
        y[4], y[5] = self.rail_angle, 0.0

    def climb(self, y) -> float:
        return y[3]

    def altitude(self, y) -> float:
        return y[1]

    def tidy(self, y) -> None:
        pass

    def step(self, t: float, y: list[float], h: float, k1, on_rail: bool) -> list[float]:
        """The state one step later; AER-11 moves its motor in shorter steps of its own."""
        return _rk4(self, t, y, h, k1, on_rail)

    def stop(self, s: FlightSample) -> str | None:
        """A reason to end the flight at this sample (AER-8 K8); AER-6 has none."""
        return None

    def sample(self, t: float, y: list[float], aux, on_rail: bool) -> FlightSample:
        (speed, mach, q, alpha, gamma, wind, thrust, axial, normal, cd0, m, x_cg, x_cp,
         breakdown, _freq) = aux
        return FlightSample(t, y[0], y[1], y[2], y[3], y[4], y[5], speed, mach, q, alpha,
                            gamma, wind, thrust, axial, normal, cd0, m, x_cg, x_cp,
                            (x_cp - x_cg) / self.d_ref, on_rail, breakdown)

    def rates(self, t: float, y: list[float], on_rail: bool, after: bool = False):
        x, z, vx, vz, theta, omega = y
        h = self.site + z
        air = standard_atmosphere(ATMOSPHERE_MODEL, h).value
        if air is None or air.speed_of_sound is None or air.density is None:
            raise _OutOfDomain("atmosphere")
        rho = air.density
        g = WGS84_SPHERICAL.acceleration(h)
        wind = self.wind.at(t)
        vax, vaz = vx - wind, vz
        speed = math.hypot(vax, vaz)
        mach = speed / air.speed_of_sound
        reynolds = speed * self.length * rho / air.dynamic_viscosity
        thrust = self.thrust(t, air.pressure, after)
        cd0, s0, s1, s2, breakdown = self.aero.at(mach, reynolds, thrust > 0.0)
        q = 0.5 * rho * speed * speed
        m, x_cg, inertia = self.mass.at(t)
        axial = q * self.area * cd0
        x_cp = s1 / s0
        if on_rail:
            accel = (thrust - axial - m * g * self.sin_r) / m
            if self.rail_speed(y) <= 0.0 and accel < 0.0:
                accel = 0.0
            gamma = math.atan2(vaz, vax) if speed > _TINY else self.rail_angle
            alpha = 0.0
            normal = 0.0
            dy = (vx, vz, accel * self.cos_r, accel * self.sin_r, 0.0, 0.0)
            freq = 0.0
        else:
            gamma = math.atan2(vaz, vax) if speed > _TINY else theta
            alpha = math.remainder(theta - gamma, math.tau)
            normal = q * self.area * s0 * alpha
            cos_t, sin_t = math.cos(theta), math.sin(theta)
            along = thrust - axial
            ax = (along * cos_t - normal * sin_t) / m
            az = (along * sin_t + normal * cos_t) / m - g
            damping = (0.5 * rho * speed * self.area * (s2 - 2.0 * x_cg * s1 + x_cg * x_cg * s0)
                       + self.jet)
            moment = -normal * (x_cp - x_cg) - damping * omega
            dy = (vx, vz, ax, az, omega, moment / inertia)
            stiffness = q * self.area * s0 * abs(x_cp - x_cg) / inertia
            freq = math.sqrt(stiffness)
        aux = (speed, mach, q, alpha, gamma, wind, thrust, axial, normal, cd0, m, x_cg, x_cp,
               breakdown, freq)
        return dy, aux


def _rk4(model: _Model, t: float, y: list[float], h: float, k1, on_rail: bool) -> list[float]:
    k2 = model.rates(t + h / 2, [a + h / 2 * b for a, b in zip(y, k1)], on_rail)[0]
    k3 = model.rates(t + h / 2, [a + h / 2 * b for a, b in zip(y, k2)], on_rail)[0]
    k4 = model.rates(t + h, [a + h * b for a, b in zip(y, k3)], on_rail)[0]
    return [a + h / 6.0 * (b1 + 2 * b2 + 2 * b3 + b4)
            for a, b1, b2, b3, b4 in zip(y, k1, k2, k3, k4)]


def _error(code: str, message: str, field: str) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, field)


def _finite(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _check(vehicle: Vehicle, inputs: FlightInputs, six_dof: bool = False) -> list[Diagnostic]:
    errors = list(validate(vehicle))
    if vehicle.motor is None:
        errors.append(_error("NO_MOTOR", "The vehicle has no motor to fly on.", "motor"))
    bad = []
    if not (_finite(inputs.site_altitude) and -5000.0 <= inputs.site_altitude <= 50000.0):
        bad.append("a site altitude between -5 km and 50 km")
    if not (_finite(inputs.rail_length) and inputs.rail_length > 0.0):
        bad.append("a rail length above zero")
    if not (_finite(inputs.rail_elevation) and 0.0 < inputs.rail_elevation <= math.pi / 2):
        bad.append("a rail elevation above 0° and at most 90°")
    if not _finite(inputs.wind_speed):
        bad.append("a finite wind speed")
    if not (_finite(inputs.turbulence_intensity) and inputs.turbulence_intensity >= 0.0):
        bad.append("a turbulence intensity of zero or more")
    if not isinstance(inputs.seed, int) or isinstance(inputs.seed, bool):
        bad.append("an integer random seed")
    if inputs.jet_damping is not None and not (_finite(inputs.jet_damping)
                                               and inputs.jet_damping >= 0.0):
        bad.append("a thrust damping C_da of zero or more, when stated")
    if inputs.thrust_reference_pressure is not None and not (
            _finite(inputs.thrust_reference_pressure) and inputs.thrust_reference_pressure > 0.0):
        bad.append("a curve reference pressure above zero, when stated")
    if inputs.aero_source not in AERO_SOURCES:
        bad.append("an aerodynamic source: estimate or table")
    for name in ("thrust_scale", "drag_scale", "dry_mass_scale"):
        value = getattr(inputs, name)
        if not (_finite(value) and value > 0.0):
            bad.append(f"a {name.replace('_', ' ')} above zero")
    if not _finite(inputs.dry_cg_shift):
        bad.append("a finite dry CG shift")
    if not six_dof and (inputs.wind_from is not None or any(inputs.fin_cant)):
        bad.append("no wind direction and no fin cant: the pitch-plane model takes the wind "
                   "along the launch plane and no roll (use the 6-DOF model)")
    if bad:
        errors.append(_error("FLIGHT_INPUT_INVALID", "State " + "; ".join(bad) + ".", "inputs"))
    if inputs.aero_source == AERO_TABLE:
        rows = inputs.table
        ok = len(rows) >= 2 and rows[0].mach == 0.0
        ok = ok and all(_finite(r.mach) and _finite(r.cd0) and _finite(r.cn_alpha)
                        and _finite(r.x_cp) and r.cd0 >= 0.0 and r.cn_alpha > 0.0
                        and r.x_cp > 0.0 for r in rows)
        ok = ok and all(b.mach > a.mach for a, b in zip(rows, rows[1:]))
        if not ok:
            errors.append(_error(
                "AERO_TABLE_INVALID",
                "State at least two rows (M, C_D0, C_Na, X_CP) starting at M = 0, with Mach "
                "strictly increasing, C_D0 >= 0, C_Na > 0 and X_CP > 0.", "table"))
    return errors


def _no_liftoff() -> Solution[Flight]:
    return Solution(None, Status.NO_SOLUTION, (_error(
        "NO_LIFTOFF", "The thrust never carries the vehicle off the rail: it does not exceed "
        "the weight component along the rail for long enough.", "motor"),))


def _peak(samples: list[FlightSample], key) -> tuple[float, float, int]:
    """The largest value of ``key`` and its time, polished by a parabola through three samples."""
    i = max(range(len(samples)), key=lambda k: key(samples[k]))
    value, time = key(samples[i]), samples[i].time
    if 0 < i < len(samples) - 1:
        (t0, y0), (t1, y1), (t2, y2) = ((samples[k].time, key(samples[k])) for k in (i - 1, i, i + 1))
        d0, d1 = (y1 - y0) / (t1 - t0), (y2 - y1) / (t2 - t1)
        curvature = (d1 - d0) / (t2 - t0)
        if curvature < 0.0:
            # Vertex of the quadratic through the three points.
            tv = (t0 + t1) / 2.0 - d0 / (2.0 * curvature)
            if t0 <= tv <= t2:
                yv = y1 + d0 * (tv - t1) + curvature * (tv - t0) * (tv - t1)
                if yv >= value:
                    value, time = yv, tv
    return value, time, i


def _prepare(vehicle: Vehicle, inputs: FlightInputs, errors: list) -> tuple:
    """The drag model the estimate needs, and any further refusals."""
    drag = None
    if not errors and inputs.aero_source == AERO_ESTIMATE:
        made = drag_model(vehicle, DragInputs(inputs.roughness, inputs.fin_profile,
                                              inputs.nozzle_exit_diameter))
        errors = errors + (list(made.diagnostics) if made.value is None else [])
        drag = made.value
    elif not errors and inputs.nozzle_exit_diameter is not None and not (
            _finite(inputs.nozzle_exit_diameter) and inputs.nozzle_exit_diameter > 0.0):
        errors = errors + [_error("FLIGHT_INPUT_INVALID",
                                  "The nozzle exit diameter, when stated, must be above zero.",
                                  "nozzle_exit_diameter")]
    return drag, errors


def simulate_flight(vehicle: Vehicle, inputs: FlightInputs) -> Solution[Flight]:
    """Fly the vehicle from the pad to apogee, or as far as the aerodynamic source reaches."""
    drag, errors = _prepare(vehicle, inputs, _check(vehicle, inputs))
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    return _integrate(vehicle, inputs, _Model(vehicle, inputs, drag), drag)


def _integrate(vehicle: Vehicle, inputs: FlightInputs, model, drag) -> Solution[Flight]:
    """AER-6a F11's loop over either model: rail, liftoff, events, domain stop."""
    burn = model.burn
    curve_times = sorted({t for t, _ in vehicle.motor.thrust_curve if t > 0.0})

    def next_break(t: float) -> float:
        out = math.inf
        i = bisect.bisect_right(curve_times, t + 1e-12)
        if i < len(curve_times):
            out = curve_times[i]
        if model.turbulent:
            out = min(out, (math.floor(t * SAMPLE_RATE + 1e-9) + 1) / SAMPLE_RATE)
        return out

    sample = model.sample
    t = 0.0
    y = model.initial()
    on_rail = True
    samples: list[FlightSample] = []
    events: list[FlightEvent] = [FlightEvent("ignition", "Ignition", 0.0, 0.0, 0.0)]
    steps = 0
    largest = 0.0
    stop_reason = None
    completed = False
    liftoff = None
    rail_exit = None
    burnout_sample = None

    def event(key: str, label: str, s: FlightSample) -> None:
        events.append(FlightEvent(key, label, s.time, s.altitude, s.airspeed))

    def attempt(h: float, k1, rail: bool):
        """``(state, None)`` after a step of ``h``, or ``(None, reason)`` out of domain."""
        try:
            return model.step(t, y, h, k1, rail), None
        except _OutOfDomain as stop:
            return None, stop.args[0]

    def first_crossing(h: float, k1, rail: bool, crossed) -> float:
        """The step length in (0, h] at which ``crossed(state)`` first holds."""
        lo, hi = 0.0, h
        for _ in range(_BISECTIONS):
            mid = (lo + hi) / 2.0
            trial, _ = attempt(mid, k1, rail)
            if trial is None or crossed(trial):
                hi = mid
            else:
                lo = mid
        return hi

    def last_inside(h: float, k1, rail: bool) -> float:
        """The longest step in [0, h) that stays inside the aerodynamic source."""
        lo, hi = 0.0, h
        for _ in range(_BISECTIONS):
            mid = (lo + hi) / 2.0
            if attempt(mid, k1, rail)[0] is None:
                hi = mid
            else:
                lo = mid
        return lo

    def advance(h: float, y_new: list[float], landing: float) -> None:
        nonlocal t, y, steps, largest
        t = landing if abs(t + h - landing) < 1e-9 else t + h
        y = y_new
        model.tidy(y)
        steps += 1
        largest = max(largest, h)

    def held(time: float) -> bool:
        return not model.moving(model.rates(time, y, True)[0])

    rail_distance = model.rail_distance

    while True:
        try:
            k1, aux = model.rates(t, y, on_rail, after=True)
        except _OutOfDomain as stop:
            stop_reason = stop.args[0]
            break
        current = sample(t, y, aux, on_rail)
        samples.append(current)
        if on_rail and liftoff is None:
            if t >= burn and not model.moving(k1):
                return _no_liftoff()
            if model.moving(k1):
                liftoff = t
                event("liftoff", "Liftoff", current)
            else:
                # Held on the pad: the state does not change until the thrust
                # exceeds the weight along the rail. Find that instant.
                landing = min(next_break(t), t + MAX_STEP, burn)
                if landing <= t:
                    landing = next_break(t)
                lo, hi = t, landing
                if held(hi):
                    t = landing
                    continue
                for _ in range(_BISECTIONS):
                    mid = (lo + hi) / 2.0
                    if held(mid):
                        lo = mid
                    else:
                        hi = mid
                t = hi
                continue
        if abs(t - burn) < 1e-9 and burnout_sample is None:
            burnout_sample = current
            event("burnout", "Burnout", current)
        if on_rail and t >= burn and model.rail_speed(y) <= 0.0:
            return _no_liftoff()
        stop_reason = "time" if t >= TIME_LIMIT else model.stop(current)
        if stop_reason is not None:
            break
        freq = aux[-1]
        h = MAX_STEP if freq <= 0.0 else min(MAX_STEP, FREQUENCY_STEP / freq)
        landing = next_break(t)
        h = min(h, landing - t)
        y_new, reason = attempt(h, k1, on_rail)
        if y_new is None:
            h = last_inside(h, k1, on_rail)
            if h > 0.0:
                advance(h, attempt(h, k1, on_rail)[0], landing)
                try:
                    samples.append(sample(t, y, model.rates(t, y, on_rail, True)[1], on_rail))
                except _OutOfDomain:
                    pass
            stop_reason = reason
            break
        if on_rail and rail_distance(y_new) >= inputs.rail_length:
            h = first_crossing(h, k1, True, lambda tr: rail_distance(tr) >= inputs.rail_length)
            advance(h, attempt(h, k1, True)[0], landing)
            on_rail = False
            model.release(y)
            rail_exit = sample(t, y, model.rates(t, y, False, True)[1], False)
            event("rail_exit", "Rail exit", rail_exit)
            continue
        if not on_rail and model.climb(y) > 0.0 and model.climb(y_new) <= 0.0:
            h = first_crossing(h, k1, False, lambda tr: model.climb(tr) <= 0.0)
            advance(h, attempt(h, k1, False)[0], landing)
            top = sample(t, y, model.rates(t, y, False, True)[1], False)
            samples.append(top)
            event("apogee", "Apogee", top)
            completed = True
            break
        advance(h, y_new, landing)
        if not on_rail and model.altitude(y) < 0.0:
            stop_reason = "ground"
            break

    return _finish(vehicle, inputs, model, drag, samples, events, completed, stop_reason, steps,
                   largest, liftoff or 0.0, rail_exit, burnout_sample)


def _drag_curve(model: _Model, drag, inputs: FlightInputs) -> tuple:
    if drag is None:
        return ()
    air = standard_atmosphere(ATMOSPHERE_MODEL, inputs.site_altitude).value
    nu = air.dynamic_viscosity / air.density
    out = []
    # From M 0.05: below it the Reynolds number falls to the floor of Eq. 3.78
    # and the curve only shows low-speed friction, which no flight spends time in.
    limit = min(model.aero.limit, 3.0)
    low, count = DRAG_CURVE_LOW_MACH, 60
    for i in range(count + 1):
        mach = low + (limit - low) * i / count
        b = drag.coefficient(mach, mach * air.speed_of_sound * model.length / nu, False)
        if b is not None:
            out.append((mach, b))
    return tuple(out)


def _finish(vehicle, inputs, model, drag, samples, events, completed, stop_reason, steps,
            largest, liftoff, rail_exit, burnout_sample) -> Solution[Flight]:
    free = [s for s in samples if not s.on_rail]
    speed, speed_t, _ = _peak(samples, lambda s: s.airspeed)
    q, q_t, qi = _peak(samples, lambda s: s.dynamic_pressure)
    accel = max(((s.thrust - s.axial_force) / s.mass for s in samples), default=0.0)
    loaded = [s for s in free if s.dynamic_pressure >= ALPHA_CHECK_Q_FRACTION * q]
    if loaded:
        worst_alpha = max(loaded, key=lambda s: s.total_alpha)
    if free:
        worst_margin = min(free, key=lambda s: s.margin)
    top = samples[-1] if completed else None
    max_q_event = FlightEvent("max_q", "Maximum q", q_t, samples[qi].altitude, samples[qi].airspeed)
    events = sorted(events + [max_q_event], key=lambda e: e.time)

    rail_alpha = None if rail_exit is None else rail_exit.alpha
    six = model.six_dof
    flight = Flight(
        inputs=inputs, samples=tuple(samples), events=tuple(events), completed=completed,
        stop_reason=stop_reason, steps=steps, largest_step=largest,
        reference_area=model.area, reference_diameter=model.d_ref, length=model.length,
        inertia_complete=model.mass.complete, mach_limit=model.aero.limit,
        drag_curve=_drag_curve(model, drag, inputs), liftoff_time=liftoff,
        rail_exit_time=None if rail_exit is None else rail_exit.time,
        rail_exit_speed=None if rail_exit is None else rail_exit.airspeed,
        rail_exit_alpha=rail_alpha, burnout_time=model.burn,
        burnout_altitude=None if burnout_sample is None else burnout_sample.altitude,
        burnout_speed=None if burnout_sample is None else burnout_sample.airspeed,
        apogee=None if top is None else top.altitude,
        apogee_time=None if top is None else top.time,
        apogee_downrange=None if top is None else top.x,
        max_speed=speed, max_speed_time=speed_t, max_mach=max(s.mach for s in samples),
        max_q=q, max_q_time=q_t, max_q_altitude=samples[qi].altitude,
        max_acceleration=accel,
        max_alpha=worst_alpha.total_alpha if loaded else 0.0,
        max_alpha_time=worst_alpha.time if loaded else 0.0,
        min_margin=worst_margin.margin if free else None,
        min_margin_time=worst_margin.time if free else None,
        six_dof=six,
        apogee_crossrange=None if top is None else top.crossrange,
        rail_exit_sideslip=None if rail_exit is None else rail_exit.sideslip,
        max_roll_rate=max((abs(s.roll_rate) for s in samples), default=0.0),
        roll_inertia=getattr(model, "roll_inertia", 0.0))
    return Solution(flight, *_diagnose(vehicle, inputs, flight))


def _diagnose(vehicle, inputs, flight: Flight) -> tuple[Status, tuple[Diagnostic, ...]]:
    out: list[Diagnostic] = []

    def add(code: str, severity: Severity, message: str, field: str) -> None:
        out.append(Diagnostic(code, severity, message, field))

    last = flight.samples[-1]
    if not flight.completed:
        why = {
            "aerodynamics": (f"The aerodynamic source ends at M {flight.mach_limit:.3g}; the "
                             f"flight reaches it at t = {last.time:.3g} s, {last.altitude:.4g} m "
                             "above the site. Nothing beyond it is extrapolated."),
            "atmosphere": "The atmosphere model gives no speed of sound at this altitude.",
            "control": ("The control power of all-moving fins is a subsonic relation and ends "
                        f"at M 1; the flight reaches it at t = {last.time:.3g} s, "
                        f"{last.altitude:.4g} m above the site."),
            "control_cp": ("The CP of all-moving fins with an aspect ratio 2s²/A below "
                           f"{1.0 / math.sqrt(3.0):.3f} is known only up to M 0.5; the flight "
                           f"passes it at t = {last.time:.3g} s, {last.altitude:.4g} m above the "
                           "site."),
            "control_lost": (f"|α| has grown to {math.degrees(last.total_alpha):.3g}° at t = "
                             f"{last.time:.3g} s with the air still carrying load: nothing holds "
                             "the vehicle any more."),
            "roll aerodynamics": ("The roll moments of the fins are subsonic relations and end "
                                  f"at M 1; the rolling flight reaches it at t = {last.time:.3g} s, "
                                  f"{last.altitude:.4g} m above the site."),
            "ground": "The vehicle descends below the site altitude before an apogee.",
            "time": "The flight was still climbing at the time limit.",
        }.get(flight.stop_reason, "The flight stopped.")
        add("FLIGHT_STOPPED", Severity.WARNING,
            why + " Apogee and the maxima are not reported for a partial flight.", "aero_source")
    if flight.min_margin is not None and flight.min_margin < 0.0:
        add("UNSTABLE_IN_FLIGHT", Severity.WARNING,
            f"The static margin is {flight.min_margin:.3g} cal at t = {flight.min_margin_time:.3g}"
            " s: the CP is ahead of the CG there.", "margin")
    if flight.max_alpha > LINEAR_ANGLE_LIMIT:
        add("ANGLE_OF_ATTACK_ABOVE_LINEAR", Severity.WARNING,
            f"|α| reaches {math.degrees(flight.max_alpha):.3g}° at t = {flight.max_alpha_time:.3g}"
            " s, above the 10° linear range of the normal-force model; the trajectory there is "
            "outside its domain.", "alpha")
    exit_angle = (None if flight.rail_exit_alpha is None else math.atan(math.hypot(
        math.tan(flight.rail_exit_alpha), math.tan(flight.rail_exit_sideslip or 0.0))))
    if exit_angle is not None and exit_angle > LINEAR_ANGLE_LIMIT:
        add("RAIL_EXIT_ANGLE_ABOVE_LINEAR", Severity.WARNING,
            f"The angle of attack at rail exit is {math.degrees(exit_angle):.3g}°: "
            "the exit speed is low for this wind.", "rail_length")
    if inputs.aero_source == AERO_ESTIMATE:
        if flight.max_mach >= 0.5:
            add("MACH_ABOVE_FIN_CP_ADVISORY", Severity.INFO,
                f"The flight reaches M {flight.max_mach:.3g}. Above about M 0.5 the fin CP moves "
                "aft of Barrowman's 25 % MAC (OpenRocket techdoc p. 27); the estimate keeps it "
                "there.", "aero_source")
        if vehicle.nose.shape.value not in ("cone", "tangent_ogive"):
            add("NOSE_DRAG_LOWER_BOUND", Severity.INFO,
                "This nose shape's pressure drag is 0.8 sin²φ only (Eq. 3.86); the source's "
                "high-subsonic interpolation, which needs data it does not print, can only raise "
                "it. The estimate ends at M 0.8.", "aero_source")
        if inputs.nozzle_exit_diameter is None:
            add("BASE_DRAG_UPPER_BOUND", Severity.INFO,
                "No nozzle exit diameter is stated, so the base drag while thrusting counts the "
                "whole base: an upper bound.", "nozzle_exit_diameter")
    else:
        add("TABLE_DAMPING_CP_ONLY", Severity.INFO,
            "The stated table has no component split, so the pitch damping uses the vehicle CP "
            "only: a lower bound (AER-5 P3).", "table")
    if inputs.nozzle_exit_diameter is None or inputs.thrust_reference_pressure is None:
        add("THRUST_AS_STATED", Severity.INFO,
            "The thrust curve is used as stated at every altitude: no nozzle exit diameter and "
            "curve reference pressure for the pressure term.", "thrust_reference_pressure")
    if inputs.jet_damping is None:
        add("THRUST_DAMPING_NOT_STATED", Severity.INFO,
            "No thrust damping coefficient C_da is stated; only aerodynamic damping acts.",
            "jet_damping")
    if not flight.inertia_complete:
        add("PITCH_INERTIA_INCOMPLETE", Severity.INFO,
            "The pitch inertia is a minimum: some mass carries no stated own inertia.",
            "mass_items")
    warn = any(d.severity is Severity.WARNING for d in out)
    return (Status.OK_WITH_WARNINGS if warn else Status.OK), tuple(out)
