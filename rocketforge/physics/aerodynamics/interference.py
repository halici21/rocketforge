"""Slender-body wing-body interference factors (NACA Report 1307).

W. C. Pitts, J. N. Nielsen and G. E. Kaattari, *Lift and Center of Pressure
of Wing-Body-Tail Combinations at Subsonic, Transonic, and Supersonic
Speeds*, NACA Report 1307 (1957), pp. 569-576. Each factor is the lift of a
part of the combination divided by the lift of the panels alone (the two
exposed panels joined):

* ``K_W(B)`` -- panels in the presence of the body, angle of attack (Eq. 14);
* ``K_B(W)`` -- body lift carried over from the panels, angle of attack (Eq. 21);
* ``k_W(B)`` -- panels in the presence of the body, panel deflection (Eq. 19);
* ``k_B(W)`` -- body carry-over for panel deflection, ``K_W(B) - k_W(B)`` (Eq. 33).

``x = r/s``: body radius over the semispan measured from the body axis to the
panel tip, ``0 <= x < 1``. Pure functions, no units beyond the ratio.
"""

from __future__ import annotations

import math

__all__ = [
    "body_carryover_alpha",
    "body_carryover_deflection",
    "panel_in_body_alpha",
    "panel_in_body_deflection",
    "radius_to_semispan",
]


def radius_to_semispan(body_radius: float, panel_span: float) -> float:
    """``r/s`` with ``s = r + exposed span``."""
    return body_radius / (body_radius + panel_span)


def _check(x: float) -> None:
    if not (0.0 <= x < 1.0):
        raise ValueError(f"r/s must be in [0, 1); got {x!r}")


def _brace(x: float) -> float:
    a = 1.0 / x - x
    return ((1.0 + x ** 4) * (0.5 * math.atan(0.5 * a) + math.pi / 4.0)
            - x * x * (a + 2.0 * math.atan(x)))


def panel_in_body_alpha(x: float) -> float:
    """Eq. 14: ``K_W(B)``; 1 at ``x = 0``, 2 as ``x -> 1``."""
    _check(x)
    if x == 0.0:
        return 1.0
    return (2.0 / math.pi) * _brace(x) / (1.0 - x) ** 2


def body_carryover_alpha(x: float) -> float:
    """Eq. 21: ``K_B(W)``; 0 at ``x = 0``. ``K_W(B) + K_B(W) = (1 + x)^2``."""
    _check(x)
    if x == 0.0:
        return 0.0
    return ((1.0 - x * x) ** 2 - (2.0 / math.pi) * _brace(x)) / (1.0 - x) ** 2


def panel_in_body_deflection(x: float) -> float:
    """Eq. 19: ``k_W(B)`` in terms of ``tau = s/r``; 1 at ``x = 0``."""
    _check(x)
    if x == 0.0:
        return 1.0
    t = 1.0 / x
    s = math.asin((t * t - 1.0) / (t * t + 1.0))
    c = (t * t + 1.0) ** 2 / (t * t * (t - 1.0) ** 2)
    d = (t + 1.0) / (t * (t - 1.0))
    value = ((math.pi ** 2 / 4.0) * (t + 1.0) ** 2 / (t * t)
             + math.pi * c * s
             - 2.0 * math.pi * d
             + c * s * s
             - 4.0 * d * s
             + 8.0 / (t - 1.0) ** 2 * math.log((t * t + 1.0) / (2.0 * t)))
    return value / math.pi ** 2


def body_carryover_deflection(x: float) -> float:
    """Eq. 33: ``k_B(W) = K_W(B) - k_W(B)`` (slender-body reciprocity)."""
    return panel_in_body_alpha(x) - panel_in_body_deflection(x)
