"""The energy a propellant gains on its way to a burner (LIQ-13 §3).

The first law for steady flow: shaft work and jacket heat raise the enthalpy of
what enters the burner, and a turbine in the same stream lowers it. Kinetic
energy is neglected. No fluid property enters. SI.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

__all__ = ["chamber_enthalpy_gain", "mixed_enthalpy_gain"]


def chamber_enthalpy_gain(jacket_heat: float, shaft_power: float, flow: float) -> float:
    """J per kg of chamber flow. ``shaft_power`` is pump work less turbine work, either sign."""
    if not (math.isfinite(flow) and flow > 0.0):
        raise ValueError(f"the chamber flow must be finite and above zero, got {flow!r}")
    if not (math.isfinite(jacket_heat) and jacket_heat >= 0.0 and math.isfinite(shaft_power)):
        raise ValueError("the jacket heat must be finite and not negative, and the shaft power "
                         "finite")
    return (jacket_heat + shaft_power) / flow


def mixed_enthalpy_gain(streams: Iterable[tuple[float, float]]) -> float:
    """J/kg of the mixture of ``(flow [kg/s], gain [J/kg])`` streams that meet in a burner."""
    pairs = tuple(streams)
    if not pairs or any(not (math.isfinite(m) and m > 0.0 and math.isfinite(e))
                        for m, e in pairs):
        raise ValueError("every stream into a burner has a flow above zero and a finite gain")
    return math.fsum(m * e for m, e in pairs) / math.fsum(m for m, _e in pairs)
