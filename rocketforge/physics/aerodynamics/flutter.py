"""Fin flutter screen (NACA TN 4197) and the load on one fin.

D. J. Martin, *Summary of Flutter Experiences as a Guide to the Preliminary
Design of Lifting Surfaces on Missiles*, NACA TN 4197 (1958), appendix.
Eq. 18 (p. 14) is evaluated in the unit-free form of Eqs. 16-17::

    (V_f / a)^2 = G_E / [ (24 eps gamma / pi) p  A^3 / ((t/c)^3 (A + 2))  (lambda + 1)/2 ]

with eps = 0.25 and gamma = 1.4 as the report assumes; with p0 = 14.7 psi
the leading factor is the report's 39.3 psi. The report uses this grouping
with an empirical safe/unsafe chart; reading it as a flutter speed is the
amateur-rocketry practice. Callers must present it as a screening index.

Pure, Qt-free, SI (Pa, m/s, m).
"""

from __future__ import annotations

import math

__all__ = [
    "FLUTTER_EPSILON",
    "FLUTTER_GAMMA",
    "flutter_constant",
    "panel_aspect_ratio",
    "flutter_parameter_x",
    "flutter_speed_index",
    "fin_normal_force",
]

#: Report assumption (p. 14): section CG 0.25 chord behind the quarter chord.
FLUTTER_EPSILON = 0.25
#: Report assumption (p. 14): ratio of specific heats of air.
FLUTTER_GAMMA = 1.4


def flutter_constant() -> float:
    """``24 eps gamma / pi`` (dimensionless); times p0 = 14.7 psi it is 39.3 psi."""
    return 24.0 * FLUTTER_EPSILON * FLUTTER_GAMMA / math.pi


def panel_aspect_ratio(span: float, root_chord: float, tip_chord: float) -> float:
    """One exposed panel: ``s^2 / A_fin`` = span over mid-span chord."""
    return span * span / (span * (root_chord + tip_chord) / 2.0)


def flutter_parameter_x(aspect_ratio: float, thickness_ratio: float,
                        reference_pressure: float) -> float:
    """Eq. 19: ``X = (24 eps gamma/pi) p0 A^3 / ((t/c)^3 (A + 2))``, in the units of p0."""
    return (flutter_constant() * reference_pressure * aspect_ratio ** 3
            / (thickness_ratio ** 3 * (aspect_ratio + 2.0)))


def flutter_speed_index(shear_modulus: float, pressure: float, speed_of_sound: float,
                        aspect_ratio: float, taper_ratio: float,
                        thickness_ratio: float) -> float:
    """Eq. 18 solved for V_f: ``a sqrt(G_E / (X(p) (lambda + 1)/2))``."""
    denominator = (flutter_parameter_x(aspect_ratio, thickness_ratio, pressure)
                   * (taper_ratio + 1.0) / 2.0)
    return speed_of_sound * math.sqrt(shear_modulus / denominator)


def fin_normal_force(dynamic_pressure: float, reference_area: float,
                     single_fin_cn_alpha: float, body_interference: float,
                     angle_of_attack: float) -> float:
    """One fin in the pitch plane: ``q A_ref K_T(B) (C_Na)_1 alpha`` (alpha in rad)."""
    return (dynamic_pressure * reference_area * body_interference * single_fin_cn_alpha
            * angle_of_attack)
