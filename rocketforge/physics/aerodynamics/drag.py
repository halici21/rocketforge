"""Zero-angle drag relations (AER-6a).

Each function is one relation of the OpenRocket technical documentation
13.05 (S. Niskanen, 2009), §3.4 (book pp. 41-53) and Appendix B
(pp. 108-112). A coefficient written ``C_D•`` is on its component's own
reference area; conversion to the vehicle's reference area is Eq. 3.75,
done by the caller.

Choices the source leaves open are stated where they are made:

* the a M^b fit (3.87) is anchored at M = 1, the lower bound of the conical
  transonic relations (B.5-B.6);
* the conical bridge on 1 <= M <= 1.3 is the cubic Hermite polynomial with the
  value (B.6) and slope (B.5) at M = 1 and the value and slope of B.4 at
  M = 1.3 -- the source names these boundary conditions, not the polynomial;
* the boattail term (3.88) is read as a fraction of the base drag of the step
  the boattail replaces, ``pi (r_fore^2 - r_aft^2)``: at zero length it equals
  that step's base drag, as the source says.

Design record: ``docs/engineering/design/AER6_FLIGHT_SIMULATION.md`` §3 F5.
Pure, Qt-free, SI. Angles in radians.
"""

from __future__ import annotations

import math
from enum import StrEnum

__all__ = [
    "AIR_GAMMA",
    "CONICAL_SUPERSONIC_MACH",
    "REYNOLDS_FLOOR",
    "FinProfile",
    "turbulent_skin_friction",
    "roughness_critical_reynolds",
    "roughness_skin_friction",
    "skin_friction_coefficient",
    "friction_drag_coefficient",
    "stagnation_pressure_ratio",
    "blunt_body_drag",
    "base_drag",
    "fin_leading_edge_drag",
    "fin_pressure_drag",
    "boattail_pressure_drag",
    "subsonic_pressure_drag",
    "conical_pressure_drag",
    "conical_transonic_anchor",
    "interpolated_pressure_drag",
]

#: B.5: the specific heat ratio of air the source uses.
AIR_GAMMA = 1.4
#: B.4 is "at supersonic speeds (M >~ 1.3)"; below it the bridge applies.
CONICAL_SUPERSONIC_MACH = 1.3
#: Eq. 3.81: below R = 1e4 the coefficient is held at its R = 1e4 value.
REYNOLDS_FLOOR = 1.0e4


class FinProfile(StrEnum):
    """§3.4.4: the three fin cross-sections the source treats."""

    SQUARE = "square"        # rectangular: blunt leading and trailing edges
    ROUNDED = "rounded"      # rounded leading and trailing edges
    AIRFOIL = "airfoil"      # rounded leading edge, tapering trailing edge


# ---------------------------------------------------------------- friction

def turbulent_skin_friction(reynolds: float) -> float:
    """Eq. 3.78 with the 3.81 floor: ``1 / (1.50 ln R - 5.6)^2``."""
    r = max(reynolds, REYNOLDS_FLOOR)
    return 1.0 / (1.50 * math.log(r) - 5.6) ** 2


def roughness_critical_reynolds(roughness: float, length: float) -> float:
    """Eq. 3.79: ``51 (R_s / L)^-1.039``."""
    return 51.0 * (roughness / length) ** -1.039


def roughness_skin_friction(roughness: float, length: float) -> float:
    """Eq. 3.80: ``0.032 (R_s / L)^0.2``, independent of the Reynolds number."""
    return 0.032 * (roughness / length) ** 0.2


def skin_friction_coefficient(reynolds: float, mach: float, roughness: float,
                              length: float) -> float:
    """Eq. 3.81 with the compressibility corrections 3.82-3.84.

    Subsonic, both branches take ``(1 - 0.1 M^2)``. Supersonic, the turbulent
    value is divided by ``(1 + 0.15 M^2)^0.58`` and the roughness value by
    ``1 + 0.18 M^2``; above ``R_crit`` the corrected roughness value is used
    only where it is not below the corrected turbulent one (p. 45).
    """
    turbulent = turbulent_skin_friction(reynolds)
    rough = None
    if reynolds > roughness_critical_reynolds(roughness, length):
        rough = roughness_skin_friction(roughness, length)
    if mach < 1.0:
        factor = 1.0 - 0.1 * mach * mach
        turbulent *= factor
        rough = None if rough is None else rough * factor
    else:
        turbulent /= (1.0 + 0.15 * mach * mach) ** 0.58
        rough = None if rough is None else rough / (1.0 + 0.18 * mach * mach)
    return turbulent if rough is None else max(rough, turbulent)


def friction_drag_coefficient(skin_friction: float, fineness: float, body_wetted_area: float,
                              fins: tuple[tuple[float, float, float], ...],
                              reference_area: float) -> float:
    """Eq. 3.85 on the vehicle reference area.

    ``fins`` holds ``(thickness, mac_length, wetted_area)`` per fin set, the
    wetted area counting both sides of every fin.
    """
    body = (1.0 + 1.0 / (2.0 * fineness)) * body_wetted_area
    fin = sum((1.0 + 2.0 * t / c) * a for t, c, a in fins)
    return skin_friction * (body + fin) / reference_area


# ------------------------------------------------------ blunt and base terms

def stagnation_pressure_ratio(mach: float) -> float:
    """Eq. B.1: ``q_stag / q``."""
    if mach < 1.0:
        return 1.0 + mach ** 2 / 4.0 + mach ** 4 / 40.0
    return 1.84 - 0.76 / mach ** 2 + 0.166 / mach ** 4 + 0.035 / mach ** 6


def blunt_body_drag(mach: float) -> float:
    """Eq. B.2: a blunt cylinder's front, ``0.85 q_stag / q``, on its frontal area."""
    return 0.85 * stagnation_pressure_ratio(mach)


def base_drag(mach: float) -> float:
    """Eq. 3.94 on the base area: ``0.12 + 0.13 M^2`` below M 1, ``0.25 / M`` above."""
    if mach < 1.0:
        return 0.12 + 0.13 * mach * mach
    return 0.25 / mach


# ---------------------------------------------------------------- fins

def fin_leading_edge_drag(mach: float, profile: FinProfile, sweep: float) -> float:
    """Eqs. 3.89-3.91: the leading edge on the fin frontal area.

    A rounded (and airfoil) edge is Barrowman's 3.89; a square edge is the
    stagnation drag B.2 (3.90). Sweep ``Gamma_L`` enters as ``cos^2`` (3.91).
    """
    if profile is FinProfile.SQUARE:
        normal = blunt_body_drag(mach)
    elif mach < 0.9:
        normal = (1.0 - mach * mach) ** -0.417 - 1.0
    elif mach < 1.0:
        normal = 1.0 - 1.785 * (mach - 0.9)
    else:
        normal = 1.214 - 0.502 / mach ** 2 + 0.1095 / mach ** 4
    return normal * math.cos(sweep) ** 2


def fin_pressure_drag(mach: float, profile: FinProfile, sweep: float) -> float:
    """Eq. 3.93 on the fin frontal area ``N t s``: leading plus trailing edge.

    Trailing edge (3.92): square, the base drag; rounded, half of it;
    airfoil (tapering), none.
    """
    trailing = {FinProfile.SQUARE: 1.0, FinProfile.ROUNDED: 0.5,
                FinProfile.AIRFOIL: 0.0}[profile] * base_drag(mach)
    return fin_leading_edge_drag(mach, profile, sweep) + trailing


def boattail_pressure_drag(mach: float, length: float, diameter_fore: float,
                           diameter_aft: float) -> float:
    """Eq. 3.88 as a fraction of the base drag of the step it replaces.

    Returns the coefficient on the step area ``pi (r_fore^2 - r_aft^2)``:
    ``C_D,base`` times 1 for ``gamma = l / (d_fore - d_aft) < 1``,
    ``(3 - gamma)/2`` for ``1 < gamma < 3`` and 0 above.
    """
    ratio = length / (diameter_fore - diameter_aft)
    if ratio < 1.0:
        share = 1.0
    elif ratio < 3.0:
        share = (3.0 - ratio) / 2.0
    else:
        share = 0.0
    return base_drag(mach) * share


# ------------------------------------------------------ nose pressure drag

def subsonic_pressure_drag(joint_angle: float) -> float:
    """Eq. 3.86: ``0.8 sin^2 phi`` at low subsonic speed, on the frontal area."""
    return 0.8 * math.sin(joint_angle) ** 2


def _b4(mach: float, half_angle: float) -> tuple[float, float]:
    """Eq. B.4 in the half-apex angle and its Mach derivative."""
    s = math.sin(half_angle)
    root = math.sqrt(mach * mach - 1.0)
    value = 2.1 * s * s + 0.5 * s / root
    slope = -0.5 * s * mach / root ** 3
    return value, slope


def conical_transonic_anchor(half_angle: float) -> tuple[float, float]:
    """Eqs. B.6 and B.5 at M = 1: ``(1.0 sin eps, 4/(gamma+1) (1 - 0.5 C_D,M=1))``."""
    value = math.sin(half_angle)
    return value, 4.0 / (AIR_GAMMA + 1.0) * (1.0 - 0.5 * value)


def conical_pressure_drag(mach: float, half_angle: float) -> float:
    """A cone's pressure drag at M >= 1: the Hermite bridge, then B.4 above M 1.3."""
    if mach >= CONICAL_SUPERSONIC_MACH:
        return _b4(mach, half_angle)[0]
    v0, s0 = conical_transonic_anchor(half_angle)
    v1, s1 = _b4(CONICAL_SUPERSONIC_MACH, half_angle)
    h = CONICAL_SUPERSONIC_MACH - 1.0
    u = (mach - 1.0) / h
    h00 = 2 * u ** 3 - 3 * u ** 2 + 1
    h10 = u ** 3 - 2 * u ** 2 + u
    h01 = -2 * u ** 3 + 3 * u ** 2
    h11 = u ** 3 - u ** 2
    return h00 * v0 + h10 * h * s0 + h01 * v1 + h11 * h * s1


def interpolated_pressure_drag(mach: float, low_speed: float, anchor_value: float,
                               anchor_slope: float) -> float:
    """Eq. 3.87 below M 1: ``a M^b + C_D,M=0`` matched to value and slope at M = 1."""
    a = anchor_value - low_speed
    if a <= 0.0:
        return low_speed
    b = anchor_slope / a
    return a * mach ** b + low_speed
