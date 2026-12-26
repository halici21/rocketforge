"""A bolted flange that a pressure tries to open.

The pressure inside the seal pulls the joint apart. The bolts' preload has to stay above that
load by the stated factor, so the joint does not open. The bolts sit outside the seal, and the
couple of the two forces bends the flange ring.

Design record: ``docs/engineering/design/HW1_ENGINE_HARDWARE.md`` section 3. SI units.
"""

from __future__ import annotations

import math
from types import MappingProxyType
from typing import Final

from rocketforge.core._scimeta import scientific_method, source

from .walls import _positive

__all__ = ["BOLT_PITCHES", "bolt_count", "bolt_stress_area", "ring_flange_thickness",
           "separating_load"]

#: ISO metric coarse thread: nominal diameter in mm -> pitch in mm.
BOLT_PITCHES: Final = MappingProxyType({
    4: 0.7, 5: 0.8, 6: 1.0, 8: 1.25, 10: 1.5, 12: 1.75, 16: 2.0, 20: 2.5, 24: 3.0, 30: 3.5})


@scientific_method("rocketforge.structure.bolt_stress_area", operation="bolt.stress_area")
@source("REF-SAND2008-0371", where="p. 29, Eq. (37)", review="equation_read")
def bolt_stress_area(diameter: float, pitch: float) -> float:
    """``pi/4 (d - 0.9382 P)^2``: the tensile stress area of an ISO metric thread."""
    _positive(diameter=diameter, pitch=pitch)
    if pitch >= diameter:
        raise ValueError("a thread pitch is smaller than its diameter")
    return 0.25 * math.pi * (diameter - 0.9382 * pitch) ** 2


def separating_load(pressure: float, seal_radius: float, inner_radius: float = 0.0) -> float:
    """``p pi (r^2 - r_i^2)``: the pressure works on everything inside the seal."""
    _positive(pressure=pressure, seal_radius=seal_radius)
    if not 0.0 <= inner_radius < seal_radius:
        raise ValueError("the pressure works inside the seal")
    return pressure * math.pi * (seal_radius ** 2 - inner_radius ** 2)


def bolt_count(load: float, stress_area: float, proof_stress: float, preload: float,
               factor: float) -> int:
    """The least number of bolts whose preload is ``factor`` times the load.

    ``preload`` is a share of the proof stress. Two bolts at least.
    """
    _positive(load=load, stress_area=stress_area, proof_stress=proof_stress, preload=preload,
              factor=factor)
    if preload > 1.0:
        raise ValueError("a bolt is not tightened beyond its proof stress")
    exact = factor * load / (stress_area * proof_stress * preload)
    return max(2, math.ceil(exact * (1.0 - 1.0e-12)))


@scientific_method("rocketforge.structure.ring_flange", operation="flange.thickness")
@source("REF-TIMOSHENKO-SM2-1956", where="p. 141, Eq. (129)", review="equation_read")
def ring_flange_thickness(load: float, lever: float, inner: float, outer: float,
                          stress: float) -> float:
    """A free ring between two radii that the couple ``load * lever`` tries to turn inside out.

    The couple is ``m = F e / (2 pi R)`` for each unit of the centre line. The section turns and
    keeps its shape, and the largest stress is at the inner corners:
    ``sigma = 6 m R / (t^2 r_i ln(r_o / r_i)) = 3 F e / (pi t^2 r_i ln(r_o / r_i))``. The wall that
    the flange is joined to is not counted, which is on the safe side.
    """
    _positive(load=load, lever=lever, inner=inner, outer=outer, stress=stress)
    if outer <= inner:
        raise ValueError("a ring has a width")
    return math.sqrt(3.0 * load * lever / (math.pi * inner * math.log(outer / inner) * stress))
