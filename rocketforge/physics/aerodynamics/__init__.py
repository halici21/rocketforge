"""Aerodynamics of axisymmetric finned bodies (AER-2): component relations only.

Nose profiles and Barrowman's subsonic normal-force slopes and centres of
pressure, as restated in the OpenRocket technical documentation (13.05).
Nothing here knows a vehicle, a mass or a trajectory.

Pure, Qt-free, SI.
"""

from __future__ import annotations

from .barrowman import (
    FIN_CP_MACH_ADVISORY,
    FIN_FIN_INTERFERENCE,
    ComponentNormalForce,
    body_component,
    classic_barrowman_fin_cn_alpha,
    combine,
    fin_body_interference,
    fin_fin_interference,
    fin_set_cn_alpha,
    midchord_length,
    single_fin_cn_alpha,
    trapezoidal_fin_centroid,
    trapezoidal_fin_cp,
    trapezoidal_fin_mac,
)
from .profiles import (
    SIMPSON_INTERVALS,
    NoseShape,
    frustum_volume,
    nose_profile_points,
    nose_radius,
    nose_volume,
)

__all__ = [
    "FIN_CP_MACH_ADVISORY",
    "FIN_FIN_INTERFERENCE",
    "SIMPSON_INTERVALS",
    "ComponentNormalForce",
    "NoseShape",
    "body_component",
    "classic_barrowman_fin_cn_alpha",
    "combine",
    "fin_body_interference",
    "fin_fin_interference",
    "fin_set_cn_alpha",
    "frustum_volume",
    "midchord_length",
    "nose_profile_points",
    "nose_radius",
    "nose_volume",
    "single_fin_cn_alpha",
    "trapezoidal_fin_centroid",
    "trapezoidal_fin_cp",
    "trapezoidal_fin_mac",
]
