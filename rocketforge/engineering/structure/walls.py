"""Thickness of a wall, a dome and a plate under pressure, and the bore of a line.

Each function returns the thickness at which the largest stress of its relation is the
stress it is given. The caller divides the material's strength by the safety factor
first, so no factor is hidden here.

Design record: ``docs/engineering/design/HW1_ENGINE_HARDWARE.md`` section 3. SI units.
"""

from __future__ import annotations

import math
from typing import Final

from rocketforge.core._scimeta import scientific_method, source

__all__ = ["bore_diameter", "clamped_plate_thickness", "cylinder_thickness",
           "ellipsoidal_dome_thickness", "ligament_efficiency"]

#: Combined membrane and bending stress at the knuckle of a 2:1 dome over ``p a / t``, read from
#: a chart to about two digits.
DOME_KNUCKLE: Final = 1.2


def _positive(**values: float) -> None:
    for name, value in values.items():
        if not (math.isfinite(value) and value > 0.0):
            raise ValueError(f"{name.replace('_', ' ')} must be finite and above zero: {value!r}")


@scientific_method("rocketforge.structure.cylinder", operation="wall.thickness")
@source("REF-HUZEL-HUANG-1971", where="p. 339, Eq. (8-30), without the weld efficiency", review="equation_read")
def cylinder_thickness(pressure: float, radius: float, stress: float) -> float:
    """``t = p r / sigma``: the hoop stress of a thin cylinder. ``pressure`` is the difference across it."""
    _positive(pressure=pressure, radius=radius, stress=stress)
    return pressure * radius / stress


@scientific_method("rocketforge.structure.ellipsoidal_dome", operation="dome.thickness")
@source("REF-HUZEL-HUANG-1971", where="p. 338, Eq. (8-17) with K = 1.2 from Fig. 8-7 at k = 2", review="equation_read")
def ellipsoidal_dome_thickness(pressure: float, radius: float, stress: float) -> float:
    """``t = 1.2 p a / sigma`` for a 2:1 half-ellipsoid on a cylinder of radius ``a``.

    The membrane stress is ``p a / t`` at the crown, both ways, and as compression around the base.
    The cylinder holds the dome's base back and bends it, which raises the stress there by the
    knuckle factor ``DOME_KNUCKLE``.
    """
    _positive(pressure=pressure, radius=radius, stress=stress)
    return DOME_KNUCKLE * pressure * radius / stress


@scientific_method("rocketforge.structure.clamped_plate", operation="plate.thickness")
@source("REF-NASA-TM-X-73306", where="section B9, p. 18, Table B9-3, clamped edges, uniform load", review="equation_read")
def clamped_plate_thickness(pressure: float, radius: float, stress: float,
                            efficiency: float = 1.0) -> float:
    """A round plate held at its rim: ``sigma = 3/4 p r^2 / t^2``, radial, at the rim.

    ``efficiency`` is the share of the section that the holes leave. That it divides a bending
    stress is an assumption; the rule is published for the membrane stress of a shell.
    """
    _positive(pressure=pressure, radius=radius, stress=stress, efficiency=efficiency)
    if efficiency > 1.0:
        raise ValueError("holes cannot add strength")
    return radius * math.sqrt(0.75 * pressure / (efficiency * stress))


def ligament_efficiency(pitch: float, hole: float) -> float:
    """``(pitch - hole) / pitch``: what a row of holes leaves of the section."""
    _positive(pitch=pitch, hole=hole)
    if hole >= pitch:
        raise ValueError("the holes touch: there is no material between them")
    return (pitch - hole) / pitch


def bore_diameter(mass_flow: float, density: float, velocity: float) -> float:
    """The round bore that passes a flow at a velocity: ``m = rho V pi d^2 / 4``."""
    _positive(mass_flow=mass_flow, density=density, velocity=velocity)
    return math.sqrt(4.0 * mass_flow / (math.pi * density * velocity))
