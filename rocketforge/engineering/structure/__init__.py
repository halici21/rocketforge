"""First-order strength rules that give the engine's and the vehicle's parts their thickness (HW-1).

Thin-wall and plate relations of the textbooks: enough to give a part a size that
carries its pressure, and the buckling of a thin body (HW-2). No stress analysis:
temperature, thermal stress, fatigue, welds and local bending are not here.
"""

from __future__ import annotations

from .joints import (
    BOLT_PITCHES,
    bolt_count,
    bolt_stress_area,
    ring_flange_thickness,
    separating_load,
)
from .shells import SLENDEREST, body_wall_thickness, buckling_correlation, buckling_stress
from .walls import (
    bore_diameter,
    clamped_plate_thickness,
    cylinder_thickness,
    ellipsoidal_dome_thickness,
    ligament_efficiency,
)

__all__ = [
    "BOLT_PITCHES",
    "SLENDEREST",
    "body_wall_thickness",
    "bolt_count",
    "bolt_stress_area",
    "bore_diameter",
    "buckling_correlation",
    "buckling_stress",
    "clamped_plate_thickness",
    "cylinder_thickness",
    "ellipsoidal_dome_thickness",
    "ligament_efficiency",
    "ring_flange_thickness",
    "separating_load",
]
