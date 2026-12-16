"""Drag-free vertical ascent of a constant-thrust rocket, in closed form (AER-7).

From rest, straight up, with a constant effective exhaust velocity ``c``, a
constant propellant flow and a constant ``g``:

    v_b = c ln R - g t_b                                  (speed at burnout)
    h_b = c t_b (1 - ln R / (R - 1)) - g t_b^2 / 2        (height at burnout)
    h   = h_b + v_b^2 / (2 g)                             (apogee)

with ``R = m_0 / m_f``. NASA TM X-52390 (J. C. Evvard, *Calculation of Rocket
Vertical-Flight Performance*, 1966-67), Eqs. (24) and (25) on p. 12 and the
apogee on p. 13. The report writes ``c = I_sp g`` and ``t_b = (M_i - M_f)/mdot``.

Pure, Qt-free, SI.
"""

from __future__ import annotations

import math

__all__ = ["burnout_speed", "burnout_height", "coast_height", "vertical_apogee"]


def burnout_speed(exhaust_velocity: float, mass_ratio: float, burn_time: float,
                  gravity: float) -> float:
    """``v_b`` in m/s; not above zero when gravity takes back all the thrust gives."""
    return exhaust_velocity * math.log(mass_ratio) - gravity * burn_time


def burnout_height(exhaust_velocity: float, mass_ratio: float, burn_time: float,
                   gravity: float) -> float:
    """``h_b`` in m for ``mass_ratio`` above 1."""
    x = mass_ratio - 1.0
    return (exhaust_velocity * burn_time * (1.0 - math.log1p(x) / x)
            - gravity * burn_time * burn_time / 2.0)


def coast_height(speed: float, gravity: float) -> float:
    """The height gained from ``speed`` straight up with no drag, m."""
    return speed * speed / (2.0 * gravity)


def vertical_apogee(exhaust_velocity: float, mass_ratio: float, burn_time: float,
                    gravity: float) -> float:
    """Apogee above the start, m. The caller keeps liftoff thrust above the weight."""
    return (burnout_height(exhaust_velocity, mass_ratio, burn_time, gravity)
            + coast_height(burnout_speed(exhaust_velocity, mass_ratio, burn_time, gravity),
                           gravity))
