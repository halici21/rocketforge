"""Axial length of the diverging nozzle, throat plane to exit plane.

Lengths only: no contour, no divergence loss, no separation. A straight cone
of half-angle ``alpha`` from the throat radius to the exit radius is

    L = R_t (sqrt(eps) - 1) / tan(alpha)

and a bell is stated as a fraction of the 15 degree cone with the same area
ratio, the convention of NASA SP-8120 (1976) section 2.1.2, p. 12. The arc that
joins the throat to the cone is left out
(``docs/engineering/design/LIQ11_MASS_ENVELOPE.md`` section 3.1).

SI units; angles in radians.
"""

from __future__ import annotations

import math
from typing import Final

from rocketforge.core._scimeta import scientific_method, source

__all__ = ["REFERENCE_CONE_HALF_ANGLE", "bell_nozzle_length", "conical_nozzle_length"]

#: The cone a percent bell refers to (NASA SP-8120, p. 12).
REFERENCE_CONE_HALF_ANGLE: Final = math.radians(15.0)


def conical_nozzle_length(throat_radius: float, area_ratio: float, half_angle: float) -> float:
    """``R_t (sqrt(eps) - 1) / tan(half_angle)``, m."""
    if not (math.isfinite(throat_radius) and throat_radius > 0.0):
        raise ValueError("the throat radius must be finite and above zero")
    if not (math.isfinite(area_ratio) and area_ratio > 1.0):
        raise ValueError("the nozzle area ratio must be finite and above 1")
    if not 0.0 < half_angle < math.pi / 2.0:
        raise ValueError("the half-angle must be between 0 and 90 degrees")
    return throat_radius * (math.sqrt(area_ratio) - 1.0) / math.tan(half_angle)


@scientific_method("rocketforge.nozzle.bell_length", operation="nozzle.length")
@source("REF-NASA-SP-8120", where="p. 12, section 2.1.2", review="equation_read")
def bell_nozzle_length(throat_radius: float, area_ratio: float, fraction: float) -> float:
    """``fraction`` of the 15 degree cone with the same throat and area ratio, m."""
    if not (math.isfinite(fraction) and fraction > 0.0):
        raise ValueError("the bell length fraction must be finite and above zero")
    return fraction * conical_nozzle_length(throat_radius, area_ratio, REFERENCE_CONE_HALF_ANGLE)
