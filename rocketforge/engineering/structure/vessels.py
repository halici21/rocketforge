"""Walls of a propellant tank and a gas bottle, and the outside pressure that crushes them.

An ellipse ratio ``k`` is radius over height of a tank end: 1 is a hemisphere, 2 the common
2:1 end. The caller divides the material's strength by its factors first.

Design record: ``docs/engineering/design/HW3_TANK_HARDWARE.md`` section 3. SI units.
"""

from __future__ import annotations

import math
from typing import Final

import numpy as np

from rocketforge.core._scimeta import scientific_method, source

from .walls import _positive

__all__ = ["END_BUCKLING", "FLATTEST", "crushing_pressure_barrel", "crushing_pressure_end", "end_membrane_factor",
           "end_stress_factor", "sphere_stress", "sphere_thickness", "tank_end_thickness", "thin_sphere_thickness"]

#: The chart of the end's stress factor stops here.
FLATTEST: Final = 2.0
#: Read from the chart to about two digits: the envelope of the combined stress, and beyond
#: k = 1.93 the compression line, which is the larger one.
_CHART: Final = ((1.0, 0.67), (1.25, 0.745), (1.395, 0.80), (1.5, 0.84), (1.63, 0.90), (1.75, 0.953), (1.84, 1.0),
                 (1.93, 1.05), (2.0, 1.20))
#: The low end of the source's 0.05 to 0.10.
END_BUCKLING: Final = 0.05


@scientific_method("rocketforge.structure.tank_end_factor", operation="dome.stress_factor")
@source("REF-HUZEL-HUANG-1971", where="p. 338, Fig. 8-7, combined stress", review="equation_read")
def end_stress_factor(ratio: float) -> float:
    """``K``: the largest combined stress of a tank end over ``p a / t``."""
    if not 1.0 <= ratio <= FLATTEST:
        raise ValueError(f"the chart covers an ellipse ratio from 1 to {FLATTEST:g}: {ratio!r}")
    k, factor = zip(*_CHART)
    return float(np.interp(ratio, k, factor))


@scientific_method("rocketforge.structure.tank_end", operation="dome.thickness")
@source("REF-HUZEL-HUANG-1971", where="p. 338, Eq. (8-17), with K from Fig. 8-7", review="equation_read")
def tank_end_thickness(pressure: float, radius: float, ratio: float, stress: float) -> float:
    """``t = K p a / sigma``, the knuckle's thickness. The crown needs ``k/2`` instead of ``K``, which is less."""
    _positive(pressure=pressure, radius=radius, stress=stress)
    return end_stress_factor(ratio) * pressure * radius / stress


@scientific_method("rocketforge.structure.thin_sphere", operation="sphere.thickness")
@source("REF-HUZEL-HUANG-1971", where="p. 337, Eq. (8-11)", review="equation_read")
def thin_sphere_thickness(pressure: float, radius: float, stress: float) -> float:
    """``t = p a / (2 sigma)``."""
    _positive(pressure=pressure, radius=radius, stress=stress)
    return pressure * radius / (2.0 * stress)


def sphere_stress(pressure: float, inside: float, wall: float) -> float:
    """Hoop stress at the inner face of a sphere of any thickness.

    Lame's solution: ``u = A r + B / r^2`` with ``p`` inside and nothing outside gives
    ``sigma = p (Ro^3 + 2 Ri^3) / (2 (Ro^3 - Ri^3))``, the largest stress of the wall.
    """
    _positive(pressure=pressure, inside=inside, wall=wall)
    low, high = inside ** 3, (inside + wall) ** 3
    return pressure * (high + 2.0 * low) / (2.0 * (high - low))


def sphere_thickness(pressure: float, inside: float, stress: float) -> float:
    """The wall at which :func:`sphere_stress` is ``stress``. The thin rule gives slightly less."""
    _positive(pressure=pressure, inside=inside, stress=stress)
    if pressure >= 2.0 * stress:
        raise ValueError("no wall holds this pressure: it is above twice the allowed stress")
    return inside * (math.cbrt(2.0 * (stress + pressure) / (2.0 * stress - pressure)) - 1.0)


def end_membrane_factor(ratio: float, height: np.ndarray) -> np.ndarray:
    """Largest membrane stress of an ellipsoidal end over ``p a / t``, by its share of the end's height.

    0 is the rim, 1 the crown. From the two radii of curvature of the ellipsoid,
    ``s1 = p R2 / 2t`` and ``s2 = p (R2 - R2^2 / 2 R1) / t``. Bending at the rim is not in it.
    """
    s = np.clip(np.asarray(height, float), 0.0, 1.0)
    across = np.sqrt((ratio * s) ** 2 + (1.0 - s * s))           # R2 / a
    along = across ** 3 / ratio ** 2                             # R1 / a
    return np.maximum(0.5 * across, np.abs(across - across ** 2 / (2.0 * along)))


@scientific_method("rocketforge.structure.end_crushing", operation="dome.critical_pressure")
@source("REF-HUZEL-HUANG-1971", where="p. 339, Eq. (8-27)", review="equation_read")
def crushing_pressure_end(modulus: float, radius: float, ratio: float, wall: float,
                          coefficient: float = END_BUCKLING) -> float:
    """Outside pressure over inside pressure that buckles an end: ``2 C E t^2 / (k a)^2``."""
    _positive(modulus=modulus, radius=radius, ratio=ratio, wall=wall, coefficient=coefficient)
    return 2.0 * coefficient * modulus * (wall / (ratio * radius)) ** 2


@scientific_method("rocketforge.structure.barrel_crushing", operation="wall.critical_pressure")
@source("REF-HUZEL-HUANG-1971", where="p. 339, Eqs. (8-33), (8-34)", review="equation_read")
def crushing_pressure_barrel(modulus: float, poisson: float, radius: float, length: float, wall: float) -> float:
    """Outside pressure over inside pressure that buckles a barrel between its ends."""
    _positive(modulus=modulus, radius=radius, length=length, wall=wall)
    stiff = 1.0 - poisson ** 2
    if length < 4.9 * radius * math.sqrt(radius / wall):
        return 0.807 * modulus * wall ** 2 / (length * radius) * (stiff ** -3 * (wall / radius) ** 2) ** 0.25
    return 0.25 * modulus / stiff * (wall / radius) ** 3
