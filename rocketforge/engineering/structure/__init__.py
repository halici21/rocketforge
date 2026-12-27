"""First-order strength rules that give the engine's and the vehicle's parts their thickness (HW-1).

Thin-wall and plate relations of the textbooks: enough to give a part a size that
carries its pressure, the buckling of a thin body (HW-2), and tanks and gas bottles (HW-3). No stress analysis:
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
from .vessels import (
    END_BUCKLING,
    FLATTEST,
    crushing_pressure_barrel,
    crushing_pressure_end,
    end_membrane_factor,
    end_stress_factor,
    sphere_stress,
    sphere_thickness,
    tank_end_thickness,
    thin_sphere_thickness,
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
    "END_BUCKLING",
    "FLATTEST",
    "SLENDEREST",
    "body_wall_thickness",
    "bolt_count",
    "bolt_stress_area",
    "bore_diameter",
    "buckling_correlation",
    "buckling_stress",
    "clamped_plate_thickness",
    "crushing_pressure_barrel",
    "crushing_pressure_end",
    "cylinder_thickness",
    "ellipsoidal_dome_thickness",
    "end_membrane_factor",
    "end_stress_factor",
    "ligament_efficiency",
    "ring_flange_thickness",
    "separating_load",
    "sphere_stress",
    "sphere_thickness",
    "tank_end_thickness",
    "thin_sphere_thickness",
]
