"""Barrowman's subsonic normal-force slopes and centres of pressure.

The relations are those of S. Niskanen, *OpenRocket technical documentation*
(OpenRocket 13.05, 2013-05-10), chapter 3, which restates J. S. Barrowman's
method with equation numbers. Each function names its equation.

Assumptions of the method (section 3.2, p. 21): angle of attack very close to
zero; steady, irrotational flow; a rigid body; a sharp nose tip; flat-plate
fins; an axially symmetric body. Body lift at angle of attack (Eq. 3.26) is
not included.

Lengths in m, areas in m^2, slopes per radian, positions measured aft from
the reference station the caller chooses. Pure, no Qt, no provider.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = [
    "fin_cp_fraction",
    "fin_cp_known",
    "FIN_FIN_INTERFERENCE",
    "FIN_CP_MACH_ADVISORY",
    "ComponentNormalForce",
    "body_component",
    "combine",
    "fin_body_interference",
    "fin_fin_interference",
    "midchord_length",
    "single_fin_cn_alpha",
    "fin_set_cn_alpha",
    "trapezoidal_fin_cp",
    "trapezoidal_fin_mac",
    "trapezoidal_fin_centroid",
    "classic_barrowman_fin_cn_alpha",
]

#: Eq. 3.54 (p. 34): fin-fin interference factor by the total number of fins.
#: 1-4 fins: Barrowman's own domain; 5-8: the documentation's values from its
#: reference [24], p. 5-24 (six and eight fins measured, five and seven
#: interpolated).
FIN_FIN_INTERFERENCE: dict[int, float] = {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0,
                                          5: 0.948, 6: 0.913, 7: 0.854, 8: 0.810}

#: p. 27: "the position [of the fin CP] starts moving rearward above
#: approximately Mach 0.5"; Barrowman keeps it at 25 % MAC.
FIN_CP_MACH_ADVISORY = 0.5


@dataclass(frozen=True, slots=True)
class ComponentNormalForce:
    """One component's normal-force slope (per rad, on A_ref) and CP position."""

    cn_alpha: float
    x_cp: float


def body_component(length: float, area_fore: float, area_aft: float, volume: float,
                   reference_area: float, x_front: float = 0.0) -> ComponentNormalForce:
    """An axisymmetric body component (nose, tube, shoulder, boattail).

    Eq. 3.19: ``C_Na = (2 / A_ref) [A(l) - A(0)]`` (sin a / a -> 1).
    Eq. 3.28: ``X_B = [l A(l) - V] / [A(l) - A(0)]`` from the component front.

    A component of constant area (a tube) has zero slope; its CP is undefined
    and is reported at its mid-length with zero weight, which leaves the
    moment sum (3.29) unchanged.
    """
    delta = area_aft - area_fore
    cn_alpha = 2.0 / reference_area * delta
    if abs(delta) <= 1e-15 * max(area_aft, area_fore, 1e-30):
        return ComponentNormalForce(0.0, x_front + length / 2.0)
    return ComponentNormalForce(cn_alpha, x_front + (length * area_aft - volume) / delta)


def combine(components: list[ComponentNormalForce]) -> ComponentNormalForce:
    """Eq. 3.29: ``X = sum X_i (C_Na)_i / sum (C_Na)_i``."""
    total = sum(c.cn_alpha for c in components)
    if total == 0.0:
        raise ZeroDivisionError("the vehicle has no normal-force slope")
    return ComponentNormalForce(total, sum(c.x_cp * c.cn_alpha for c in components) / total)


def midchord_length(root_chord: float, tip_chord: float, span: float,
                    sweep_distance: float) -> float:
    """Length of the line joining the root and tip mid-chords."""
    dx = sweep_distance + tip_chord / 2.0 - root_chord / 2.0
    return math.hypot(span, dx)


def single_fin_cn_alpha(root_chord: float, tip_chord: float, span: float,
                        sweep_distance: float, reference_area: float,
                        mach: float = 0.0) -> float:
    """Eq. 3.40: one trapezoidal fin, subsonic, compressibility through beta.

    ``(C_Na)_1 = 2 pi (s^2/A_ref) / [1 + sqrt(1 + (beta s^2 / (A_fin cos G_c))^2)]``
    with ``beta = sqrt(1 - M^2)``, ``A_fin = s (C_r + C_t)/2`` and
    ``cos G_c = s / l_m``.
    """
    if not 0.0 <= mach < 1.0:
        raise ValueError("the subsonic fin relation needs 0 <= M < 1")
    beta = math.sqrt(1.0 - mach * mach)
    fin_area = span * (root_chord + tip_chord) / 2.0
    cos_gamma = span / midchord_length(root_chord, tip_chord, span, sweep_distance)
    ratio = beta * span * span / (fin_area * cos_gamma)
    return 2.0 * math.pi * span * span / reference_area / (1.0 + math.sqrt(1.0 + ratio * ratio))


def fin_fin_interference(count: int) -> float:
    """Eq. 3.54 factor for ``count`` fins (1 to 8)."""
    if count not in FIN_FIN_INTERFERENCE:
        raise ValueError("the fin-fin interference table covers 1 to 8 fins")
    return FIN_FIN_INTERFERENCE[count]


def fin_body_interference(span: float, body_radius: float) -> float:
    """Eq. 3.56: ``K_T(B) = 1 + r_t / (s + r_t)``."""
    return 1.0 + body_radius / (span + body_radius)


def fin_set_cn_alpha(count: int, root_chord: float, tip_chord: float, span: float,
                     sweep_distance: float, body_radius: float, reference_area: float,
                     mach: float = 0.0) -> float:
    """A set of ``count >= 3`` equally spaced fins in the presence of the body.

    ``(C_Na)_1`` (3.40) times ``N/2`` (3.53) times the fin-fin factor (3.54)
    times ``K_T(B)`` (3.55, 3.56).
    """
    if count < 3:
        raise ValueError("the N/2 sum (Eq. 3.53) holds for three or more equally spaced fins")
    single = single_fin_cn_alpha(root_chord, tip_chord, span, sweep_distance,
                                 reference_area, mach)
    return (single * count / 2.0 * fin_fin_interference(count)
            * fin_body_interference(span, body_radius))


def trapezoidal_fin_cp(root_chord: float, tip_chord: float, sweep_distance: float) -> float:
    """Eq. 3.34: fin CP aft of the root leading edge (25 % of the MAC).

    ``X_f = (X_t/3)(C_r + 2C_t)/(C_r + C_t) + (1/6)(C_r^2 + C_t^2 + C_r C_t)/(C_r + C_t)``
    """
    total = root_chord + tip_chord
    return (sweep_distance / 3.0 * (root_chord + 2.0 * tip_chord) / total
            + (root_chord ** 2 + tip_chord ** 2 + root_chord * tip_chord) / (6.0 * total))


def _supersonic_cp_fraction(mach: float, aspect: float) -> tuple[float, float]:
    """Eq. 3.35 and its Mach derivative, for ``M > 1``."""
    beta = math.sqrt(mach * mach - 1.0)
    g = aspect * beta
    value = (g - 0.67) / (2.0 * g - 1.0)
    slope = 0.34 / (2.0 * g - 1.0) ** 2 * aspect * mach / beta
    return value, slope


def fin_cp_known(mach: float, aspect: float) -> bool:
    """Whether Eqs. 3.34-3.36 give a CP for this fin at this Mach number.

    Eq. 3.35 is the linear theory of a rectangular wing, ``(AR beta - 2/3) /
    (2 AR beta - 1)``. It holds while the Mach line from one tip meets the
    trailing edge before the other tip, ``AR beta >= 1``; below that it falls
    without limit and has a pole at 1/2. Eq. 3.36 is fitted to it at M 2, so
    between M 0.5 and 2 the condition is the one at M 2, ``AR >= 1/sqrt(3)``.
    """
    return mach <= 0.5 or aspect * math.sqrt(max(mach, 2.0) ** 2 - 1.0) >= 1.0


def fin_cp_fraction(mach: float, aspect: float) -> float:
    """Fin CP aft of the MAC leading edge, as a fraction of the MAC (techdoc p. 27).

    * ``M <= 0.5``: 0.25 (Eq. 3.34, Barrowman).
    * ``M >= 2``: Eq. 3.35, ``(AR beta - 0.67)/(2 AR beta - 1)``, ``beta = sqrt(M^2 - 1)``,
      ``AR = 2 s^2 / A_fin``.
    * between: the fifth-order polynomial of Eq. 3.36 with ``p(0.5) = 0.25``,
      ``p'(0.5) = 0`` and value, slope, second and third derivative matched
      to Eq. 3.35 at M 2 (the last two set to zero).

    Raises ``ValueError`` where :func:`fin_cp_known` is false.
    """
    if mach < 0.0 or aspect <= 0.0:
        raise ValueError("Mach must be >= 0 and the aspect ratio > 0")
    if mach <= 0.5:
        return 0.25
    if not fin_cp_known(mach, aspect):
        raise ValueError("Eq. 3.35 needs AR*beta >= 1, at M 2 for a Mach number below 2")
    if mach >= 2.0:
        return _supersonic_cp_fraction(mach, aspect)[0]
    f2, df2 = _supersonic_cp_fraction(2.0, aspect)
    # With u = M - 2: p(u) = f2 + df2 u + c4 u^4 + c5 u^5, so the second and
    # third derivatives vanish at u = 0. Solve p(-1.5) = 0.25, dp/du(-1.5) = 0.
    h = -1.5
    r1 = 0.25 - f2 - df2 * h
    r2 = -df2
    a11, a12, a21, a22 = h ** 4, h ** 5, 4.0 * h ** 3, 5.0 * h ** 4
    det = a11 * a22 - a12 * a21
    c4 = (r1 * a22 - a12 * r2) / det
    c5 = (a11 * r2 - a21 * r1) / det
    u = mach - 2.0
    return f2 + df2 * u + c4 * u ** 4 + c5 * u ** 5


def trapezoidal_fin_mac(root_chord: float, tip_chord: float, span: float,
                        sweep_distance: float) -> tuple[float, float, float]:
    """Eqs. 3.30-3.33 in closed form for a trapezoid: ``(c_bar, y_mac, x_mac_le)``."""
    total = root_chord + tip_chord
    c_bar = 2.0 / 3.0 * (root_chord ** 2 + root_chord * tip_chord + tip_chord ** 2) / total
    y_mac = span / 3.0 * (root_chord + 2.0 * tip_chord) / total
    x_mac_le = sweep_distance / 3.0 * (root_chord + 2.0 * tip_chord) / total
    return c_bar, y_mac, x_mac_le


def trapezoidal_fin_centroid(root_chord: float, tip_chord: float,
                             sweep_distance: float) -> float:
    """Planform area centroid aft of the root leading edge.

    ``x_bar = [X_t (C_r + 2C_t) + C_r^2 + C_r C_t + C_t^2] / [3 (C_r + C_t)]``,
    the integral of ``c(y) (x_LE(y) + c(y)/2)`` over the area. It is the
    MAC's half chord; the CP (3.34) is its quarter chord.
    """
    return ((sweep_distance * (root_chord + 2.0 * tip_chord)
             + root_chord ** 2 + root_chord * tip_chord + tip_chord ** 2)
            / (3.0 * (root_chord + tip_chord)))


def classic_barrowman_fin_cn_alpha(count: int, root_chord: float, tip_chord: float,
                                   span: float, sweep_distance: float,
                                   reference_diameter: float) -> float:
    """The classic incompressible form, without body interference:
    ``4 N (s/d)^2 / [1 + sqrt(1 + (2 l_m / (C_r + C_t))^2)]``.

    Kept as an independent statement of the M = 0 limit of 3.40 x N/2.
    """
    l_m = midchord_length(root_chord, tip_chord, span, sweep_distance)
    return (4.0 * count * (span / reference_diameter) ** 2
            / (1.0 + math.sqrt(1.0 + (2.0 * l_m / (root_chord + tip_chord)) ** 2)))
