"""Aerodynamics of axisymmetric finned bodies (AER-2, AER-3, AER-4): component relations only.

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
    fin_cp_fraction,
    fin_fin_interference,
    fin_set_cn_alpha,
    midchord_length,
    single_fin_cn_alpha,
    trapezoidal_fin_centroid,
    trapezoidal_fin_cp,
    trapezoidal_fin_mac,
)
from .flutter import (
    FLUTTER_EPSILON,
    FLUTTER_GAMMA,
    fin_normal_force,
    flutter_constant,
    flutter_parameter_x,
    flutter_speed_index,
    panel_aspect_ratio,
)
from .interference import (
    body_carryover_alpha,
    body_carryover_deflection,
    panel_in_body_alpha,
    panel_in_body_deflection,
    radius_to_semispan,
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
    "body_carryover_alpha",
    "body_carryover_deflection",
    "fin_cp_fraction",
    "panel_in_body_alpha",
    "panel_in_body_deflection",
    "radius_to_semispan",
    "FLUTTER_EPSILON",
    "FLUTTER_GAMMA",
    "fin_normal_force",
    "flutter_constant",
    "flutter_parameter_x",
    "flutter_speed_index",
    "panel_aspect_ratio",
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
