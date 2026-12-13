"""Mass properties over the burn (AER-1).

At time t the vehicle is the stated mass items, the fins' own mass (when a
fin set states thickness and material density) and the propellant still
aboard::

    m      = sum m_i
    x_CG   = sum m_i x_i / m
    I_pitch = sum [I_i + m_i (x_i - x_CG)^2]          (parallel-axis theorem)

The pitch inertia is complete only when every contributor states its own
inertia ``I_i``. Otherwise the point-mass part is the **minimum known**
inertia, and the contributors without one are listed: unresolved is never
zero.

Propellant depletes in proportion to the impulse delivered,
``m_p(t) = m_p [1 - I(t)/I_tot]``, with the thrust curve integrated by the
trapezoidal rule and its CG fixed. Both are stated assumptions.

Pure, Qt-free, SI.
"""

from __future__ import annotations

from dataclasses import dataclass

from rocketforge.physics.aerodynamics import trapezoidal_fin_centroid

from .geometry import FinSet, Motor, Vehicle

__all__ = [
    "STANDARD_GRAVITY",
    "MassContributor",
    "MassProperties",
    "contributors",
    "mass_properties",
    "impulse_at",
    "thrust_at",
    "total_impulse",
    "burn_time",
    "sample_times",
]

#: Standard gravity, m/s^2 (CGPM 1901), used only for thrust-to-weight.
STANDARD_GRAVITY = 9.80665


@dataclass(frozen=True, slots=True)
class MassContributor:
    label: str
    mass: float
    x_cg: float
    pitch_inertia: float | None
    kind: str          # "item", "fins", "propellant"


@dataclass(frozen=True, slots=True)
class MassProperties:
    time: float
    mass: float
    x_cg: float
    pitch_inertia_known: float          # point-mass part plus stated own inertias
    pitch_inertia: float | None         # complete only when nothing lacks an own inertia
    lacking_inertia: tuple[str, ...]
    propellant_mass: float


def fin_set_mass(fins: FinSet) -> MassContributor | None:
    """``N A_fin t rho`` at the planform centroid; None without both inputs."""
    if not fins.has_mass:
        return None
    mass = fins.count * fins.fin_area * fins.thickness * fins.material_density
    x = fins.root_leading_edge + trapezoidal_fin_centroid(fins.root_chord, fins.tip_chord,
                                                          fins.sweep_distance)
    return MassContributor(f"{fins.label} (fins' own mass)", mass, x, None, "fins")


def thrust_at(motor: Motor, t: float) -> float:
    """Thrust at ``t``, linear between curve points, zero outside the curve."""
    curve = motor.thrust_curve
    if t < curve[0][0] or t > curve[-1][0]:
        return 0.0
    for (t0, f0), (t1, f1) in zip(curve, curve[1:]):
        if t0 <= t <= t1:
            return f0 + (f1 - f0) * (t - t0) / (t1 - t0)
    return curve[-1][1]


def impulse_at(motor: Motor, t: float) -> float:
    """Trapezoidal impulse delivered from 0 to ``t`` (linear thrust between points)."""
    total = 0.0
    for (t0, f0), (t1, f1) in zip(motor.thrust_curve, motor.thrust_curve[1:]):
        if t <= t0:
            break
        end = min(t, t1)
        f_end = f0 + (f1 - f0) * (end - t0) / (t1 - t0)
        total += (end - t0) * (f0 + f_end) / 2.0
    return total


def total_impulse(motor: Motor) -> float:
    return impulse_at(motor, motor.thrust_curve[-1][0])


def burn_time(motor: Motor) -> float:
    return motor.thrust_curve[-1][0]


def contributors(vehicle: Vehicle, t: float = 0.0) -> list[MassContributor]:
    """Everything that carries mass at time ``t``."""
    out = [MassContributor(i.label, i.mass, i.x_cg, i.pitch_inertia, "item")
           for i in vehicle.mass_items]
    for fins in vehicle.fin_sets:
        contribution = fin_set_mass(fins)
        if contribution is not None:
            out.append(contribution)
    motor = vehicle.motor
    if motor is not None:
        fraction = max(0.0, 1.0 - impulse_at(motor, t) / total_impulse(motor))
        remaining = motor.propellant_mass * fraction
        if remaining > 0.0:
            inertia = (None if motor.propellant_pitch_inertia is None
                       else motor.propellant_pitch_inertia * fraction)
            out.append(MassContributor(f"{motor.label} propellant", remaining,
                                       motor.propellant_x_cg, inertia, "propellant"))
    return out


def mass_properties(vehicle: Vehicle, t: float = 0.0) -> MassProperties:
    parts = contributors(vehicle, t)
    mass = sum(p.mass for p in parts)
    x_cg = sum(p.mass * p.x_cg for p in parts) / mass
    point = sum(p.mass * (p.x_cg - x_cg) ** 2 for p in parts)
    own = sum(p.pitch_inertia for p in parts if p.pitch_inertia is not None)
    lacking = tuple(p.label for p in parts if p.pitch_inertia is None)
    propellant = sum(p.mass for p in parts if p.kind == "propellant")
    return MassProperties(t, mass, x_cg, point + own, None if lacking else point + own,
                          lacking, propellant)


def sample_times(vehicle: Vehicle, count: int = 121) -> list[float]:
    """The thrust-curve times plus ``count`` uniform samples over the burn, sorted."""
    if vehicle.motor is None:
        return [0.0]
    end = burn_time(vehicle.motor)
    times = {round(end * i / (count - 1), 12) for i in range(count)}
    times.update(t for t, _ in vehicle.motor.thrust_curve)
    return sorted(times)
