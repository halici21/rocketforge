"""When the thin wall of a cylinder buckles under compression and bending.

A rocket's skin is thin against its radius, so it usually folds long before the metal yields.
Classical theory gives the stress at which a perfect cylinder folds; tests of real ones fold
earlier, and the correlation factor is a lower bound of those tests.

Design record: ``docs/engineering/design/HW2_VEHICLE_HARDWARE.md`` section 3. SI units.
"""

from __future__ import annotations

import math
from typing import Final

from rocketforge.core._scimeta import scientific_method, source
from rocketforge.core.numerics import brent

from .walls import _positive

__all__ = ["SLENDEREST", "body_wall_thickness", "buckling_correlation", "buckling_stress"]

#: No test of the source has a larger radius over thickness.
SLENDEREST: Final = 1500.0


@scientific_method("rocketforge.structure.buckling_correlation", operation="shell.correlation")
@source("REF-NASA-SP-8007-1968", where="p. 5, Eqs. (5), (6); p. 7, Eqs. (9), (10)", review="equation_read")
def buckling_correlation(slenderness: float, *, bending: bool) -> float:
    """``1 - 0.901 (1 - e^-phi)`` in compression, 0.731 in bending; ``phi = sqrt(r/t) / 16``."""
    _positive(slenderness=slenderness)
    return 1.0 - (0.731 if bending else 0.901) * (1.0 - math.exp(-math.sqrt(slenderness) / 16.0))


@scientific_method("rocketforge.structure.buckling_stress", operation="shell.buckling_stress")
@source("REF-NASA-SP-8007-1968", where="p. 4, Eq. (4)", review="equation_read")
def buckling_stress(modulus: float, poisson: float, radius: float, thickness: float, *,
                    bending: bool) -> float:
    """``gamma E t / (r sqrt(3 (1 - nu^2)))`` of a moderately long, unstiffened, unpressurised cylinder."""
    _positive(modulus=modulus, radius=radius, thickness=thickness)
    if not 0.0 <= poisson < 0.5:
        raise ValueError(f"Poisson's ratio must be from 0 to below 0.5: {poisson!r}")
    gamma = buckling_correlation(radius / thickness, bending=bending)
    return gamma * modulus * thickness / (radius * math.sqrt(3.0 * (1.0 - poisson ** 2)))


@scientific_method("rocketforge.structure.body_wall", operation="wall.thickness")
@source("REF-NASA-SP-8007-1968", where="p. 13, Eq. (30): the load ratios add up to one", review="equation_read")
def body_wall_thickness(compression: float, moment: float, radius: float, *, modulus: float,
                        poisson: float, stress: float) -> tuple[float, float]:
    """``(for buckling, for strength)``: the thinnest wall for each. The loads carry the safety factor.

    Thin wall: the stresses are ``N / (2 pi r t)`` and ``M / (pi r^2 t)``. ``stress`` is the
    strength that their sum may reach.
    """
    _positive(radius=radius, modulus=modulus, stress=stress)
    if not (compression >= 0.0 and moment >= 0.0 and math.isfinite(compression + moment)):
        raise ValueError("the loads must be finite and not negative")
    if compression == moment == 0.0:
        return 0.0, 0.0
    axial, bent = compression / (2.0 * math.pi * radius), moment / (math.pi * radius ** 2)

    def over(t: float) -> float:
        def share(load: float, bending: bool) -> float:
            return load / t / buckling_stress(modulus, poisson, radius, t, bending=bending)
        return math.log(share(axial, False) + share(bent, True))

    low = 1.0e-7 * radius
    high = radius
    if over(high) > 0.0:
        raise ValueError("no thin wall of this radius carries the load")
    if over(low) < 0.0:
        return low, (axial + bent) / stress
    found, _report = brent(over, low, high, xtol=1.0e-9 * radius, rtol=1.0e-12, max_iter=200)
    return found, (axial + bent) / stress
