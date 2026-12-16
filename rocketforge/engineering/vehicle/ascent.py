"""Point-mass ascent with drag, from the rail to apogee (AER-7).

The vehicle is a point that flies along its velocity (zero angle of attack)
over a flat Earth, x downrange and z up, with no wind:

    m dv/dt = (T - q A C_D) v/|v| - m g e_z

On the rail it moves along the rail only, as in AER-6a F3. The mass falls in
proportion to the impulse delivered (AER-1 D4). Drag needs a Mach number and
the U.S. Standard Atmosphere 1976 defines no speed of sound above 86 km, so
drag is taken as zero there; the result says when that happened.

This is the flight the sizing loop repeats. It has no attitude, so it needs
only C_D against Mach, not a normal force or a centre of pressure: AER-6a
flies the finished vehicle with both.

Design record: ``docs/engineering/design/AER7_VEHICLE_SIZING.md`` §3.2.
Pure, Qt-free, SI. Angles in radians.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from rocketforge.physics.atmosphere import standard_atmosphere
from rocketforge.physics.atmosphere.ussa1976 import UPPER_ATMOSPHERE_BASE
from rocketforge.physics.flight import WGS84_SPHERICAL

from .fin_design import ATMOSPHERE_MODEL
from .geometry import Motor
from .mass import burn_time, impulse_at, thrust_at, total_impulse

__all__ = ["DragLaw", "AscentStart", "AscentSample", "Ascent", "fly_point_mass"]

#: ``(Mach, Reynolds number per metre, thrusting) -> C_D``, or None where unresolved.
DragLaw = Callable[[float, float, bool], float | None]

#: A step is at most this fraction of the time the acceleration needs to change
#: the speed by itself, and at most ``MAX_STEP`` seconds.
STEP_FRACTION = 0.03
MAX_STEP = 0.5
MIN_STEP = 1e-4
TIME_LIMIT = 3600.0
_BISECTIONS = 40


@dataclass(frozen=True, slots=True)
class AscentStart:
    """Where and how the ascent begins. ``speed`` above zero starts in free flight."""

    altitude: float                 # m, geometric, of the start
    elevation: float                # rad from the horizontal, of the rail or the velocity
    rail_length: float = 0.0        # m; 0 for a start in free flight
    speed: float = 0.0              # m/s


@dataclass(frozen=True, slots=True)
class AscentSample:
    time: float
    x: float
    altitude: float                 # above the start
    speed: float
    flight_path: float              # rad from the horizontal
    mach: float | None              # None where the atmosphere gives no speed of sound
    dynamic_pressure: float
    thrust: float
    drag: float
    mass: float
    axial_load: float               # (T - D)/m, what an accelerometer on the axis reads


@dataclass(frozen=True, slots=True)
class Ascent:
    samples: tuple[AscentSample, ...]
    apogee: float | None            # m above the start; None when the flight stopped early
    apogee_time: float | None
    stop_reason: str | None         # "drag", "no_liftoff" or None
    stop_mach: float | None
    rail_exit_speed: float | None
    burnout: AscentSample | None
    max_mach: float
    max_q: float
    max_axial_load: float
    vacuum_from: float | None       # altitude above the start where drag was switched off


class _NoDrag(Exception):
    def __init__(self, mach: float):
        self.mach = mach


def fly_point_mass(dry_mass: float, motor: Motor, area: float, drag: DragLaw,
                   start: AscentStart, pressure_term: tuple[float, float] | None = None,
                   step_fraction: float = STEP_FRACTION) -> Ascent:
    """Fly ``dry_mass`` plus the motor's propellant to apogee.

    ``pressure_term`` is ``(p_ref, A_e)``: the curve was measured at ``p_ref``
    and the nozzle exit area is ``A_e``, so ``(p_ref - p_a) A_e`` is added
    while the motor burns (AER-6a F9).
    """
    burn = burn_time(motor)
    impulse = total_impulse(motor)
    ce, se = math.cos(start.elevation), math.sin(start.elevation)
    vacuum_from = [None]

    def mass_at(t: float) -> float:
        left = 0.0 if t >= burn else 1.0 - impulse_at(motor, t) / impulse
        return dry_mass + motor.propellant_mass * left

    def rates(t: float, y, rail: bool, after: bool):
        _, z, vx, vz = y
        h = start.altitude + z
        g = WGS84_SPHERICAL.acceleration(h)
        speed = math.hypot(vx, vz)
        thrust = 0.0 if t > burn or (after and t >= burn) else thrust_at(motor, t)
        # Above 86 km there is no Mach number, so no drag, and the pressure
        # (under 0.4 Pa) no longer changes the thrust: the model is not asked.
        air = (standard_atmosphere(ATMOSPHERE_MODEL, h).value if h <= UPPER_ATMOSPHERE_BASE
               else None)
        if thrust > 0.0 and pressure_term is not None:
            p_ref, exit_area = pressure_term
            thrust = max(0.0, thrust + (p_ref - (0.0 if air is None else air.pressure)) * exit_area)
        mach, q, force = None, 0.0, 0.0
        if air is not None:
            mach = speed / air.speed_of_sound
            q = 0.5 * air.density * speed * speed
            if speed > 0.0:
                cd = drag(mach, speed * air.density / air.dynamic_viscosity, thrust > 0.0)
                if cd is None:
                    raise _NoDrag(mach)
                force = q * area * cd
        elif vacuum_from[0] is None:
            vacuum_from[0] = z
        m = mass_at(t)
        if rail or speed <= 0.0:
            accel = (thrust - force) / m - g * se
            if speed <= 0.0:
                accel = max(accel, 0.0)
            dy = (vx, vz, accel * ce, accel * se)
        else:
            along = (thrust - force) / (m * speed)
            dy = (vx, vz, along * vx, along * vz - g)
        return dy, (speed, mach, q, thrust, force, m)

    def step(t: float, y, h: float, k1, rail: bool):
        k2 = rates(t + h / 2, [a + h / 2 * b for a, b in zip(y, k1)], rail, True)[0]
        k3 = rates(t + h / 2, [a + h / 2 * b for a, b in zip(y, k2)], rail, True)[0]
        k4 = rates(t + h, [a + h * b for a, b in zip(y, k3)], rail, False)[0]
        return [a + h / 6.0 * (b1 + 2 * b2 + 2 * b3 + b4)
                for a, b1, b2, b3, b4 in zip(y, k1, k2, k3, k4)]

    def crossing(t: float, y, h: float, k1, rail: bool, crossed) -> tuple[float, list[float]]:
        """The shortest step whose end satisfies ``crossed``."""
        lo, hi = 0.0, h
        y_hi = step(t, y, h, k1, rail)
        for _ in range(_BISECTIONS):
            mid = (lo + hi) / 2.0
            y_mid = step(t, y, mid, k1, rail)
            if crossed(y_mid):
                hi, y_hi = mid, y_mid
            else:
                lo = mid
        return hi, y_hi

    samples: list[AscentSample] = []

    def record(t: float, y, aux) -> AscentSample:
        speed, mach, q, thrust, force, m = aux
        gamma = math.atan2(y[3], y[2]) if speed > 0.0 else start.elevation
        s = AscentSample(t, y[0], y[1], speed, gamma, mach, q, thrust, force, m,
                         (thrust - force) / m)
        samples.append(s)
        return s

    rail_exit = burnout = apogee = apogee_time = None
    reason = stop_mach = None
    t = 0.0
    y = [0.0, 0.0, start.speed * ce, start.speed * se]
    rail = start.speed <= 0.0 and start.rail_length > 0.0
    corners = [p[0] for p in motor.thrust_curve[1:]]
    try:
        k1, aux = rates(t, y, rail, True)
        record(t, y, aux)
        while t < TIME_LIMIT:
            if aux[0] <= 0.0 and k1[3] <= 0.0 and k1[2] <= 0.0:
                # At rest with no net push: wait for a later part of the curve.
                later = next((c for c in corners if c > t), None)
                if later is None:
                    reason = "no_liftoff"
                    break
                h = min(later - t, 0.01)
            else:
                pull = math.hypot(k1[2], k1[3])
                h = step_fraction * max(aux[0], 1.0) / max(pull, 1e-6)
                h = max(MIN_STEP, min(MAX_STEP, h))
            ahead = next((c for c in corners if c > t + 1e-12), None)
            at_corner = ahead is not None and t + h >= ahead - 1e-12
            if at_corner:
                h = ahead - t
            new = step(t, y, h, k1, rail)
            leaving = False
            if rail and new[0] * ce + new[1] * se >= start.rail_length:
                h, new = crossing(t, y, h, k1, True,
                                  lambda v: v[0] * ce + v[1] * se >= start.rail_length)
                leaving, at_corner = True, False
            elif not rail and new[3] <= 0.0 and aux[0] > 0.0:
                h, new = crossing(t, y, h, k1, False, lambda v: v[3] <= 0.0)
                y, t = new, t + h
                record(t, y, rates(t, y, False, True)[1])
                apogee, apogee_time = y[1], t
                break
            y = new
            t = ahead if at_corner else t + h
            if at_corner and t == burn:
                # The last instant with thrust belongs to the burn.
                burnout = record(t, y, rates(t, y, rail, False)[1])
            if leaving:
                rail, rail_exit = False, math.hypot(y[2], y[3])
            k1, aux = rates(t, y, rail, True)
            record(t, y, aux)
    except _NoDrag as missing:
        reason, stop_mach = "drag", missing.mach
    return Ascent(tuple(samples), apogee, apogee_time, reason, stop_mach, rail_exit, burnout,
                  max((s.mach or 0.0 for s in samples), default=0.0),
                  max((s.dynamic_pressure for s in samples), default=0.0),
                  max((s.axial_load for s in samples), default=0.0), vacuum_from[0])
