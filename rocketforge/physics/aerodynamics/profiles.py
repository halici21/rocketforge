"""Axisymmetric nose-cone profiles r(x) and their volumes.

The profiles are the standard closed forms of each family, with x measured
from the sharp tip (x = 0) to the base (x = L) and R the base radius:

* **Cone**             r = R x/L
* **Tangent ogive**    rho = (R^2 + L^2)/(2R),  r = sqrt(rho^2 - (L - x)^2) + R - rho
* **Power series**     r = R (x/L)^n,  0 < n <= 1
* **Parabolic series** r = R (2(x/L) - K'(x/L)^2)/(2 - K'),  0 <= K' <= 1
* **Haack series**     theta = arccos(1 - 2x/L),
                       r = (R/sqrt(pi)) sqrt(theta - sin(2 theta)/2 + C sin^3 theta),
                       C = 0 von Karman (LD-Haack), C = 1/3 LV-Haack

The volume is integrated numerically (composite Simpson) so that every
family, not only those with closed forms, is treated by one rule. The cone's
closed form ``pi R^2 L / 3`` checks the integrator in the tests.

Pure functions, SI (m, m^3), no Qt, no provider.
"""

from __future__ import annotations

import math
from enum import StrEnum
from functools import lru_cache

__all__ = [
    "NoseShape",
    "SIMPSON_INTERVALS",
    "nose_radius",
    "nose_volume",
    "nose_profile_points",
    "frustum_volume",
]

#: Composite-Simpson interval count for profile volumes. Even, by Simpson's rule.
SIMPSON_INTERVALS = 2000


class NoseShape(StrEnum):
    CONE = "cone"
    TANGENT_OGIVE = "tangent_ogive"
    POWER = "power"              # parameter: exponent n in (0, 1]
    PARABOLIC = "parabolic"      # parameter: K' in [0, 1]
    HAACK = "haack"              # parameter: C (0 von Karman, 1/3 LV-Haack)


def nose_radius(shape: NoseShape, length: float, base_radius: float, x: float,
                parameter: float = 0.0) -> float:
    """Radius of the nose at axial distance ``x`` from the tip."""
    if x <= 0.0:
        return 0.0
    if x >= length:
        return base_radius
    xi = x / length
    if shape is NoseShape.CONE:
        return base_radius * xi
    if shape is NoseShape.TANGENT_OGIVE:
        rho = (base_radius ** 2 + length ** 2) / (2.0 * base_radius)
        return math.sqrt(max(rho * rho - (length - x) ** 2, 0.0)) + base_radius - rho
    if shape is NoseShape.POWER:
        return base_radius * xi ** parameter
    if shape is NoseShape.PARABOLIC:
        return base_radius * (2.0 * xi - parameter * xi * xi) / (2.0 - parameter)
    if shape is NoseShape.HAACK:
        theta = math.acos(1.0 - 2.0 * xi)
        inner = theta - math.sin(2.0 * theta) / 2.0 + parameter * math.sin(theta) ** 3
        return base_radius / math.sqrt(math.pi) * math.sqrt(max(inner, 0.0))
    raise ValueError(f"unknown nose shape {shape!r}")


@lru_cache(maxsize=64)       # sizing a span asks for the same nose many times
def nose_volume(shape: NoseShape, length: float, base_radius: float,
                parameter: float = 0.0, intervals: int = SIMPSON_INTERVALS) -> float:
    """Volume of the nose, ``integral of pi r(x)^2 dx`` by composite Simpson."""
    if intervals % 2:
        intervals += 1
    h = length / intervals
    total = 0.0
    for i in range(intervals + 1):
        r = nose_radius(shape, length, base_radius, i * h, parameter)
        weight = 1.0 if i in (0, intervals) else (4.0 if i % 2 else 2.0)
        total += weight * r * r
    return math.pi * total * h / 3.0


def nose_profile_points(shape: NoseShape, length: float, base_radius: float,
                        parameter: float = 0.0, count: int = 48) -> list[tuple[float, float]]:
    """``count + 1`` points (x, r) along the profile, tip first, for drawing."""
    return [(length * i / count,
             nose_radius(shape, length, base_radius, length * i / count, parameter))
            for i in range(count + 1)]


def frustum_volume(length: float, radius_fore: float, radius_aft: float) -> float:
    """Volume of a conical frustum: ``(pi/3) L (r0^2 + r0 r1 + r1^2)``."""
    return math.pi / 3.0 * length * (radius_fore ** 2 + radius_fore * radius_aft
                                     + radius_aft ** 2)
