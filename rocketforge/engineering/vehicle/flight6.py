"""6-DOF flight from the pad to apogee (AER-6b).

Thirteen states over a flat Earth: position and velocity in launch axes
(x along the launch azimuth, y to its left, z up), the unit quaternion that
turns body vectors into launch-axis vectors, and the body rates (p, q, r).
Body x points to the nose; stations are measured aft from the nose tip, so a
station x sits at ``x_cg - x`` on the body axis.

    m dv/dt = R [T - q A C_A, F_n] - m g e_z,     F_n = q A C_Na alpha_t along -v_b,perp
    I_x dp/dt = L_f - L_d
    I_t dq/dt = M_y - p r (I_x - I_t),   I_t dr/dt = M_z - p q (I_t - I_x)
    dquat/dt = 1/2 quat (x) (0, p, q, r)

with the normal force's moment about the CG, AER-5 P3's damping on (q, r),
and the roll forcing (OpenRocket Eq. 3.66) and damping (Eqs. 3.69-3.70,
C_Na0 = 2 pi / beta of Eq. 3.38) of canted fins. The loop, events, domain
and diagnostics are AER-6a's (``flight.py``).

Design record: ``docs/engineering/design/AER6B_SIX_DOF.md``.
Pure, Qt-free, SI. Angles in radians.
"""

from __future__ import annotations

import math

from rocketforge.core.result import Diagnostic, Severity, Solution, Status
from rocketforge.physics.aerodynamics.barrowman import single_fin_cn_alpha, trapezoidal_fin_mac
from rocketforge.physics.atmosphere import standard_atmosphere
from rocketforge.physics.flight import WGS84_SPHERICAL

from .fin_design import ATMOSPHERE_MODEL
from .flight import (
    ESTIMATE_MACH_LIMIT,
    FlightInputs,
    FlightSample,
    _check,
    _error,
    _finite,
    _finish,
    _integrate,
    _Model,
    _OutOfDomain,
    _prepare,
    _TINY,
)
from .geometry import Vehicle
from .mass import fin_root_section

__all__ = ["MAX_CANT", "roll_damping_moment_of_area", "simulate_flight_6dof"]

#: G4: the largest fin cant, rad (the linear range of the fin's normal force).
MAX_CANT = math.radians(10.0)


def roll_damping_moment_of_area(root_chord: float, tip_chord: float, span: float,
                                body_radius: float) -> float:
    """Eq. 3.70: the integral of c(xi) xi^2 over one trapezoidal fin, m^4."""
    r, s = body_radius, span
    return ((root_chord + tip_chord) / 2.0 * r * r * s
            + (root_chord + 2.0 * tip_chord) / 3.0 * r * s * s
            + (root_chord + 3.0 * tip_chord) / 12.0 * s ** 3)


def _quat_mul(a, b):
    """Eq. 4.11."""
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def _matrix(w, x, y, z):
    """The rotation of the unit quaternion (w, x, y, z): body -> launch axes, rows."""
    return ((1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
            (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
            (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)))


class _Roll:
    """Per fin set: the forcing slope at Mach and the damping integral."""

    __slots__ = ("sets", "excited", "inertia_fins")

    def __init__(self, vehicle: Vehicle, cants: tuple[float, ...]):
        self.sets = []
        inertia = 0.0
        for fins, cant in zip(vehicle.fin_sets, cants or (0.0,) * len(vehicle.fin_sets)):
            radius = fin_root_section(vehicle, fins).diameter_fore / 2.0
            _, y_mac, _ = trapezoidal_fin_mac(fins.root_chord, fins.tip_chord, fins.span,
                                              fins.sweep_distance)
            area = roll_damping_moment_of_area(fins.root_chord, fins.tip_chord, fins.span, radius)
            self.sets.append((fins, cant, y_mac + radius, area))
            if fins.has_mass:
                # A thin plate: rho t times the same integral (G5).
                inertia += fins.count * fins.thickness * fins.material_density * area
        self.excited = any(c != 0.0 for c in cants)
        self.inertia_fins = inertia

    def moment(self, vehicle: Vehicle, q: float, speed: float, mach: float, p: float) -> float:
        """Roll forcing minus roll damping, N m (Eqs. 3.66 and 3.69)."""
        if not self.excited and p == 0.0:
            return 0.0
        if mach > ESTIMATE_MACH_LIMIT:
            raise _OutOfDomain("roll aerodynamics")
        beta = math.sqrt(1.0 - mach * mach)
        a_ref = vehicle.reference_area
        total = 0.0
        for fins, cant, arm, area in self.sets:
            if cant != 0.0:
                cn1 = single_fin_cn_alpha(fins.root_chord, fins.tip_chord, fins.span,
                                          fins.sweep_distance, a_ref, mach)
                total += q * a_ref * fins.count * arm * cn1 * cant
            if p != 0.0 and speed > _TINY:
                total -= q * fins.count * (2.0 * math.pi / beta) * p * area / speed
        return total


class _Model6(_Model):
    """AER-6a's model with the attitude as a quaternion and three body rates."""

    six_dof = True

    def __init__(self, vehicle: Vehicle, inputs: FlightInputs, drag):
        _Model.__init__(self, vehicle, inputs, drag)
        self.vehicle = vehicle
        e = inputs.rail_elevation
        self.launch = (math.cos(e / 2.0), 0.0, -math.sin(e / 2.0), 0.0)
        if inputs.wind_from is None:
            self.wind_dir = (1.0, 0.0)
        else:
            towards = inputs.wind_from + math.pi - inputs.launch_azimuth
            self.wind_dir = (math.cos(towards), -math.sin(towards))
        self.roll = _Roll(vehicle, inputs.fin_cant)
        self.roll_inertia = (inputs.roll_inertia if inputs.roll_inertia is not None
                             else self.roll.inertia_fins)

    # -- the integrator's questions ---------------------------------------------

    def initial(self) -> list[float]:
        return [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, *self.launch, 0.0, 0.0, 0.0]

    def moving(self, dy) -> bool:
        return dy[3] != 0.0 or dy[5] != 0.0

    def rail_speed(self, y) -> float:
        return y[3] * self.cos_r + y[5] * self.sin_r

    def rail_distance(self, y) -> float:
        return y[0] * self.cos_r + y[2] * self.sin_r

    def release(self, y) -> None:
        y[6:10] = self.launch
        y[10:13] = (0.0, 0.0, 0.0)

    def climb(self, y) -> float:
        return y[5]

    def altitude(self, y) -> float:
        return y[2]

    def tidy(self, y) -> None:
        n = math.sqrt(sum(c * c for c in y[6:10]))
        y[6:10] = [c / n for c in y[6:10]]

    # -- the right-hand side --------------------------------------------------------

    def rates(self, t: float, y: list[float], on_rail: bool, after: bool = False):
        _, _, z, vx, vy, vz, qw, qx, qy, qz, p, qr, rr = y
        n = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
        qw, qx, qy, qz = qw / n, qx / n, qy / n, qz / n
        h = self.site + z
        air = standard_atmosphere(ATMOSPHERE_MODEL, h).value
        if air is None or air.speed_of_sound is None or air.density is None:
            raise _OutOfDomain("atmosphere")
        rho = air.density
        g = WGS84_SPHERICAL.acceleration(h)
        wind = self.wind.at(t)
        wx, wy = wind * self.wind_dir[0], wind * self.wind_dir[1]
        va = (vx - wx, vy - wy, vz)
        speed = math.sqrt(va[0] ** 2 + va[1] ** 2 + va[2] ** 2)
        mach = speed / air.speed_of_sound
        reynolds = speed * self.length * rho / air.dynamic_viscosity
        thrust = self.thrust(t, air.pressure, after)
        cd0, s0, s1, s2, breakdown = self.aero.at(mach, reynolds, thrust > 0.0)
        q = 0.5 * rho * speed * speed
        m, x_cg, inertia = self.mass.at(t)
        axial = q * self.area * cd0
        x_cp = s1 / s0
        R = _matrix(qw, qx, qy, qz)
        # air-relative velocity in body axes, R^T va
        u = R[0][0] * va[0] + R[1][0] * va[1] + R[2][0] * va[2]
        v = R[0][1] * va[0] + R[1][1] * va[1] + R[2][1] * va[2]
        w = R[0][2] * va[0] + R[1][2] * va[1] + R[2][2] * va[2]
        gamma = math.atan2(va[2], math.hypot(va[0], va[1])) if speed > _TINY else 0.0
        if on_rail:
            accel = (thrust - axial - m * g * self.sin_r) / m
            if self.rail_speed(y) <= 0.0 and accel < 0.0:
                accel = 0.0
            dy = (vx, vy, vz, accel * self.cos_r, 0.0, accel * self.sin_r,
                  0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
            alpha = beta = normal = roll_moment = 0.0
            freq = 0.0
        else:
            cross = math.hypot(v, w)
            alpha_t = math.atan2(cross, u)
            normal = q * self.area * s0 * alpha_t
            fy = -normal * v / cross if cross > _TINY else 0.0
            fz = -normal * w / cross if cross > _TINY else 0.0
            fb = (thrust - axial, fy, fz)
            ax = (R[0][0] * fb[0] + R[0][1] * fb[1] + R[0][2] * fb[2]) / m
            ay = (R[1][0] * fb[0] + R[1][1] * fb[1] + R[1][2] * fb[2]) / m
            az = (R[2][0] * fb[0] + R[2][1] * fb[1] + R[2][2] * fb[2]) / m - g
            arm = x_cg - x_cp
            damping = (0.5 * rho * speed * self.area * (s2 - 2.0 * x_cg * s1 + x_cg * x_cg * s0)
                       + self.jet)
            my = -arm * fz - damping * qr
            mz = arm * fy - damping * rr
            roll_moment = self.roll.moment(self.vehicle, q, speed, mach, p)
            ix = self.roll_inertia
            dp = roll_moment / ix if ix > 0.0 else 0.0
            dq = (my - p * rr * (ix - inertia)) / inertia
            dr = (mz - p * qr * (inertia - ix)) / inertia
            dquat = _quat_mul((qw, qx, qy, qz), (0.0, p, qr, rr))
            dy = (vx, vy, vz, ax, ay, az, 0.5 * dquat[0], 0.5 * dquat[1], 0.5 * dquat[2],
                  0.5 * dquat[3], dp, dq, dr)
            alpha = math.atan2(-w, u)
            beta = math.atan2(v, u)
            freq = math.sqrt(q * self.area * s0 * abs(x_cp - x_cg) / inertia)
            if ix > 0.0 and speed > _TINY and (self.roll.excited or p != 0.0):
                roll_rate_constant = sum(
                    q * f.count * (2.0 * math.pi / math.sqrt(max(1.0 - mach * mach, 1e-6)))
                    * area / speed for f, _, _, area in self.roll.sets) / ix
                freq = max(freq, roll_rate_constant)
        aux = (speed, mach, q, alpha, gamma, wind, thrust, axial, normal, cd0, m, x_cg, x_cp,
               breakdown, beta, roll_moment, (wx, wy), freq)
        return dy, aux

    def sample(self, t: float, y: list[float], aux, on_rail: bool) -> FlightSample:
        (speed, mach, q, alpha, gamma, wind, thrust, axial, normal, cd0, m, x_cg, x_cp,
         breakdown, beta, _moment, (wx, wy), _freq) = aux
        R = _matrix(*y[6:10])
        theta = math.asin(max(-1.0, min(1.0, R[2][0])))
        heading = math.atan2(R[1][0], R[0][0])
        roll = math.atan2(R[2][1], R[2][2])
        return FlightSample(
            t, y[0], y[2], y[3], y[5], theta, -y[11], speed, mach, q, alpha, gamma, wx,
            thrust, axial, normal, cd0, m, x_cg, x_cp, (x_cp - x_cg) / self.d_ref, on_rail,
            breakdown, crossrange=y[1], v_cross=y[4], wind_cross=wy, sideslip=beta, heading=heading,
            roll=roll, roll_rate=y[10], quaternion=tuple(y[6:10]))


def _check6(vehicle: Vehicle, inputs: FlightInputs) -> list[Diagnostic]:
    errors = []
    bad = []
    if not _finite(inputs.launch_azimuth):
        bad.append("a finite launch azimuth")
    if inputs.wind_from is not None:
        if not _finite(inputs.wind_from):
            bad.append("a finite wind direction")
        if _finite(inputs.wind_speed) and inputs.wind_speed < 0.0:
            bad.append("a wind speed of zero or more with a wind direction")
    if inputs.fin_cant and len(inputs.fin_cant) != len(vehicle.fin_sets):
        bad.append("one cant per fin set")
    if not all(_finite(c) and abs(c) <= MAX_CANT for c in inputs.fin_cant):
        bad.append("fin cants within ±10°")
    if inputs.roll_inertia is not None and not (_finite(inputs.roll_inertia)
                                                and inputs.roll_inertia > 0.0):
        bad.append("a roll inertia above zero, when stated")
    if bad:
        errors.append(_error("FLIGHT_INPUT_INVALID", "State " + "; ".join(bad) + ".", "inputs"))
    return errors


def simulate_flight_6dof(vehicle: Vehicle, inputs: FlightInputs) -> Solution:
    """Fly the vehicle in six degrees of freedom from the pad to apogee."""
    errors = _check(vehicle, inputs, six_dof=True)
    if not errors:
        errors += _check6(vehicle, inputs)
    drag, errors = _prepare(vehicle, inputs, errors)
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    model = _Model6(vehicle, inputs, drag)
    if model.roll.excited and model.roll_inertia <= 0.0:
        return Solution(None, Status.NO_SOLUTION, (_error(
            "ROLL_INERTIA_MISSING", "Canted fins roll the vehicle, but no roll inertia is "
            "stated and the fins carry no mass to form one.", "roll_inertia"),))
    result = _integrate(vehicle, inputs, model, drag)
    if result.value is not None and model.roll.excited and inputs.roll_inertia is None:
        note = Diagnostic(
            "ROLL_INERTIA_LOWER_BOUND", Severity.INFO,
            f"No roll inertia is stated; the fins' own {model.roll_inertia:.3g} kg·m² is used. "
            "The body, motor and payload add to it, so the roll here starts and stops faster "
            "than the vehicle's.", "roll_inertia")
        result = Solution(result.value, result.status, result.diagnostics + (note,))
    return result
