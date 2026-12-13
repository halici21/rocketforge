"""The vehicle around the engine (AER-1, AER-2): geometry, mass, static stability.

Pure, Qt-free, SI. Positions are measured aft from the nose tip.
"""

from __future__ import annotations

from .geometry import (
    BodyTube,
    FinSet,
    MassItem,
    Motor,
    NoseCone,
    PlacedSection,
    Transition,
    Vehicle,
    body_outline,
    body_radius_at,
    fin_outline,
    fin_root_section,
    layout,
    validate,
)
from .mass import (
    STANDARD_GRAVITY,
    MassContributor,
    MassProperties,
    burn_time,
    contributors,
    impulse_at,
    mass_properties,
    sample_times,
    thrust_at,
    total_impulse,
)
from .stability import (
    ComponentAero,
    FinSetDetail,
    StabilityFrame,
    VehicleAnalysis,
    analyse_vehicle,
)

__all__ = [
    "STANDARD_GRAVITY",
    "BodyTube",
    "ComponentAero",
    "FinSet",
    "FinSetDetail",
    "MassContributor",
    "MassItem",
    "MassProperties",
    "Motor",
    "NoseCone",
    "PlacedSection",
    "StabilityFrame",
    "Transition",
    "Vehicle",
    "VehicleAnalysis",
    "analyse_vehicle",
    "body_outline",
    "body_radius_at",
    "burn_time",
    "contributors",
    "fin_outline",
    "fin_root_section",
    "impulse_at",
    "layout",
    "mass_properties",
    "sample_times",
    "thrust_at",
    "total_impulse",
    "validate",
]
