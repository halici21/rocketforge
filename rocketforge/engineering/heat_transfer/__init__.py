"""First-order heat transfer from the hot gas to a cooled thrust-chamber wall (LIQ-9).

``bartz`` gives the gas-side flux by one published correlation and integrates
it over the cooled wall. ``coolant`` closes the coolant's enthalpy balance. No
jacket is designed: no channel, wall thickness, material or coolant-side film
coefficient is here.
"""

from __future__ import annotations

from .bartz import (
    HotGas,
    HeatFluxError,
    Throat,
    WallHeat,
    adiabatic_wall_temperature,
    contour_heat,
    heat_flux,
    heat_transfer_coefficient,
    property_correction,
    wall_heat,
)
from .coolant import CoolantError, CoolantOutlet, coolant_fluid, coolant_outlet

__all__ = [
    "CoolantError",
    "CoolantOutlet",
    "HeatFluxError",
    "HotGas",
    "Throat",
    "WallHeat",
    "adiabatic_wall_temperature",
    "contour_heat",
    "coolant_fluid",
    "coolant_outlet",
    "heat_flux",
    "heat_transfer_coefficient",
    "property_correction",
    "wall_heat",
]
