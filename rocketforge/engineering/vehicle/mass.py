"""Mass properties over the burn (AER-1).

At time t the vehicle is the stated mass items, the fins' own mass (when a
fin set states thickness and material density) and the propellant still
aboard::

    m      = sum m_i
    x_CG   = sum m_i x_i / m
    I_pitch = sum [I_i + m_i (x_i - x_CG)^2]          (parallel-axis theorem)

The pitch inertia is complete only when every contributor states its own
inertia ``I_i``; a fin set's own inertia is formed from its plate geometry
when its root sits on a tube (AER-5). Otherwise the point-mass part is the **minimum known**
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

from .geometry import FinSet, Motor, Vehicle, fin_root_section

__all__ = [
    "STANDARD_GRAVITY",
    "MassContributor",
    "MassProperties",
    "contributors",
    "fin_set_mass",
    "fin_set_pitch_inertia",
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


FIN_INERTIA_INTERVALS = 200


def fin_set_pitch_inertia(fins: FinSet, body_radius: float) -> float:
    """Own pitch inertia of a fin set about the lateral axis through its centroid.

    Each fin is a flat plate of areal density ``t rho``. A point of a fin at
    roll angle ``phi`` and radius ``rho`` from the body axis lies ``rho cos(phi)``
    from the pitch plane's lateral axis, and for ``N >= 3`` evenly spaced fins
    ``sum cos^2(phi_i) = N/2``, so::

        I_own = t rho_m [ N * integral (x - x_c)^2 dA + (N/2) * integral rho^2 dA ]

    integrated over one planform by Simpson's rule in the span direction.
    """
    sigma = fins.thickness * fins.material_density
    x_c = fins.root_leading_edge + trapezoidal_fin_centroid(fins.root_chord, fins.tip_chord,
                                                            fins.sweep_distance)
    n = FIN_INERTIA_INTERVALS
    h = fins.span / n
    axial = radial = 0.0
    for i in range(n + 1):
        y = i * h
        w = 1.0 if i in (0, n) else (4.0 if i % 2 else 2.0)
        chord = fins.root_chord + (fins.tip_chord - fins.root_chord) * y / fins.span
        x_le = fins.root_leading_edge + fins.sweep_distance * y / fins.span
        a, b = x_le - x_c, x_le + chord - x_c
        axial += w * (b ** 3 - a ** 3) / 3.0
        radial += w * chord * (body_radius + y) ** 2
    axial *= h / 3.0
    radial *= h / 3.0
    return sigma * (fins.count * axial + fins.count / 2.0 * radial)


def fin_set_mass(fins: FinSet, body_radius: float | None = None) -> MassContributor | None:
    """``N A_fin t rho`` at the planform centroid; None without both inputs.

    With the body radius at the root the set's own pitch inertia is formed
    (:func:`fin_set_pitch_inertia`); without it the inertia stays unstated.
    """
    if not fins.has_mass:
        return None
    mass = fins.count * fins.fin_area * fins.thickness * fins.material_density
    x = fins.root_leading_edge + trapezoidal_fin_centroid(fins.root_chord, fins.tip_chord,
                                                          fins.sweep_distance)
    inertia = None if body_radius is None else fin_set_pitch_inertia(fins, body_radius)
    return MassContributor(f"{fins.label} (fins' own mass)", mass, x, inertia, "fins")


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
        root = fin_root_section(vehicle, fins)
        contribution = fin_set_mass(fins, None if root is None else root.diameter_fore / 2.0)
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
