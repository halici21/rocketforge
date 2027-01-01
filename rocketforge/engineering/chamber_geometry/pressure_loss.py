"""The total pressure a gas loses by burning in a chamber of finite area (LIQ-13 §5).

NASA TM-100785 (Gordon and McBride, 1988), Eq. 4, for a negligible velocity at
the injector face::

    p_inj = (p + rho u^2) at the end of the chamber

The nozzle then expands isentropically from a total pressure p_inf. For a
perfect gas, with M the subsonic Mach number at the contraction ratio::

    p_inf/p_inj = [1 + (gamma-1)/2 M^2]^(gamma/(gamma-1)) / (1 + gamma M^2)

The report's Eq. 6 is a first estimate fitted to three points of a curve and
does not tend to 1 for a large chamber; it is not used.
"""

from __future__ import annotations

import math

from rocketforge.core._scimeta import scientific_method, source
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio

__all__ = ["combustion_pressure_ratio"]


@scientific_method("rocketforge.chamber.combustion_pressure_ratio", operation="chamber.pressure_loss")
@source("REF-NASA-TM-100785", where="p. 3, eq. (4)", review="equation_read")
def combustion_pressure_ratio(gamma: float, contraction_ratio: float) -> float:
    """Nozzle total pressure over injector-face pressure, in a constant-area chamber."""
    if not (math.isfinite(contraction_ratio) and contraction_ratio >= 1.0):
        raise ValueError(f"the contraction ratio must be 1 or above, got {contraction_ratio!r}")
    gas = PerfectGas(gamma)
    mach = (1.0 if contraction_ratio == 1.0 else
            mach_from_area_ratio(contraction_ratio, gas, FlowBranch.SUBSONIC).value)
    isentropic = (1.0 + 0.5 * (gamma - 1.0) * mach * mach) ** (gamma / (gamma - 1.0))
    return isentropic / (1.0 + gamma * mach * mach)
