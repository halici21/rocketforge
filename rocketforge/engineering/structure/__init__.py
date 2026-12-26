"""First-order strength rules that give the engine's parts their thickness (HW-1).

Thin-wall and plate relations of the textbooks: enough to give a part a size that
carries its pressure, not a stress analysis. Temperature, thermal stress, fatigue,
buckling, welds and local bending are not here.
"""

from __future__ import annotations

from .joints import (
    BOLT_PITCHES,
    bolt_count,
    bolt_stress_area,
    ring_flange_thickness,
    separating_load,
)
from .walls import (
    bore_diameter,
    clamped_plate_thickness,
    cylinder_thickness,
    ellipsoidal_dome_thickness,
    ligament_efficiency,
)

__all__ = [
    "BOLT_PITCHES",
    "bolt_count",
    "bolt_stress_area",
    "bore_diameter",
    "clamped_plate_thickness",
    "cylinder_thickness",
    "ellipsoidal_dome_thickness",
    "ligament_efficiency",
    "ring_flange_thickness",
    "separating_load",
]
