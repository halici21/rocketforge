"""Similarity relations of a turbopump at its design point (LIQ-16 §3.2-§3.6).

NASA SP-8109 defines the pump's specific speed (Eq. 1), head coefficient
(Eq. 7) and suction specific speed (Eq. 8) in rpm, US gallons per minute and
feet; NASA SP-8052 pp. 12-13 fix those units. NASA SP-8107 Eq. (24) gives the
turbine's velocity ratio. Everything here takes SI and returns SI, except the
two specific speeds, which return the number in those units as the sources
print it; :func:`specific_speed_si` is the same quantity without units.

Design record: ``docs/engineering/design/LIQ16_TURBOPUMP.md``.
"""

from __future__ import annotations

import math
from typing import Final

from rocketforge.core._scimeta import scientific_method, source
from rocketforge.core.constants import STANDARD_GRAVITY

__all__ = [
    "FOOT",
    "GALLON_PER_MINUTE",
    "RPM",
    "SuctionError",
    "impeller_diameter",
    "net_positive_suction_head",
    "pitch_line_velocity",
    "specific_speed",
    "specific_speed_si",
    "speed_at_suction_limit",
    "spouting_velocity",
    "suction_specific_speed",
    "tip_speed",
]

#: Exact definitions: one revolution per minute in rad/s, one US gallon (231 in³) per minute in m³/s, one foot in m.
RPM: Final = 2.0 * math.pi / 60.0
GALLON_PER_MINUTE: Final = 231.0 * 0.0254 ** 3 / 60.0
FOOT: Final = 0.3048


class SuctionError(ValueError):
    """The propellant has no positive suction head at the pump inlet."""


def _positive(value: float, name: str) -> float:
    if not (math.isfinite(value) and value > 0.0):
        raise ValueError(f"{name} must be finite and above zero, got {value!r}")
    return float(value)


@scientific_method("rocketforge.turbopump.net_positive_suction_head", operation="pump.suction_head")
@source("REF-NASA-SP-8109", where="p. 88, NPSH", review="equation_read")
def net_positive_suction_head(inlet_pressure: float, vapour_pressure: float, density: float) -> float:
    """``(p_in − p_v)/(ρ g₀)`` [m], SP-8109 p. 88. Refuses an inlet at or below its vapour pressure."""
    p, rho = _positive(inlet_pressure, "inlet pressure"), _positive(density, "density")
    if not math.isfinite(vapour_pressure) or vapour_pressure < 0.0:
        raise ValueError(f"the vapour pressure must be finite and not negative, got {vapour_pressure!r}")
    if p <= vapour_pressure:
        raise SuctionError(f"the propellant boils at the pump inlet: {p / 1.0e5:.4g} bar against a vapour "
                           f"pressure of {vapour_pressure / 1.0e5:.4g} bar")
    return (p - vapour_pressure) / (rho * STANDARD_GRAVITY)


def _us(speed: float, volume_flow: float, head: float) -> float:
    """``N Q^½ / H^¾`` with N in rpm, Q in gpm and H in ft."""
    n = _positive(speed, "speed") / RPM
    q = _positive(volume_flow, "volume flow") / GALLON_PER_MINUTE
    return n * math.sqrt(q) / (_positive(head, "head") / FOOT) ** 0.75


@scientific_method("rocketforge.turbopump.specific_speed", operation="pump.specific_speed")
@source("REF-NASA-SP-8109", where="p. 6, eq. (1)", review="equation_read")
def specific_speed(speed: float, volume_flow: float, head: float) -> float:
    """SP-8109 Eq. (1) in rpm, gpm, ft. ``speed`` rad/s, ``volume_flow`` m³/s, ``head`` m of one stage."""
    return _us(speed, volume_flow, head)


@scientific_method("rocketforge.turbopump.specific_speed_si", operation="pump.specific_speed_si")
@source("REF-SUTTON-BIBLARZ-9", where="p. 381, eq. (10-9)", review="equation_read")
def specific_speed_si(speed: float, volume_flow: float, head: float) -> float:
    """``ω Q^½ / (g₀ H)^¾``, without units."""
    return (_positive(speed, "speed") * math.sqrt(_positive(volume_flow, "volume flow"))
            / (STANDARD_GRAVITY * _positive(head, "head")) ** 0.75)


@scientific_method("rocketforge.turbopump.suction_specific_speed", operation="pump.suction_specific_speed")
@source("REF-NASA-SP-8109", where="p. 11, eq. (8)", review="equation_read")
def suction_specific_speed(speed: float, volume_flow: float, suction_head: float) -> float:
    """SP-8109 Eq. (8) in rpm, gpm, ft. ``suction_head`` is the NPSH, m."""
    return _us(speed, volume_flow, suction_head)


def speed_at_suction_limit(limit: float, volume_flow: float, suction_head: float) -> float:
    """The speed [rad/s] at which the suction specific speed equals ``limit`` (rpm, gpm, ft)."""
    q = _positive(volume_flow, "volume flow") / GALLON_PER_MINUTE
    nss = (_positive(suction_head, "suction head") / FOOT) ** 0.75
    return _positive(limit, "suction specific speed limit") * nss / math.sqrt(q) * RPM


@scientific_method("rocketforge.turbopump.tip_speed", operation="pump.tip_speed")
@source("REF-NASA-SP-8109", where="p. 8, eq. (7)", review="equation_read")
def tip_speed(head: float, head_coefficient: float) -> float:
    """``u_t2 = (g₀ H / ψ)^½`` [m/s], SP-8109 Eq. (7). ``head`` is one stage's, m."""
    return math.sqrt(STANDARD_GRAVITY * _positive(head, "head")
                     / _positive(head_coefficient, "head coefficient"))


def impeller_diameter(tip: float, speed: float) -> float:
    """``D_t2 = 2 u_t2 / ω`` [m]."""
    return 2.0 * _positive(tip, "tip speed") / _positive(speed, "speed")


def pitch_line_velocity(speed: float, mean_diameter: float) -> float:
    """``U = ω D_m / 2`` [m/s]."""
    return _positive(speed, "speed") * _positive(mean_diameter, "mean diameter") / 2.0


@scientific_method("rocketforge.turbopump.spouting_velocity", operation="turbine.spouting_velocity")
@source("REF-NASA-SP-8107", where="p. 111, eq. (24), denominator", review="equation_read")
def spouting_velocity(isentropic_drop: float) -> float:
    """``C₀ = (2 Δh_s)^½`` [m/s], the denominator of SP-8107 Eq. (24). ``isentropic_drop`` J/kg."""
    return math.sqrt(2.0 * _positive(isentropic_drop, "isentropic enthalpy drop"))
