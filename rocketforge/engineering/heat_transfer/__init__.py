"""Heat transfer from the hot gas to a cooled thrust-chamber wall.

``bartz`` gives the gas-side flux by one published correlation and integrates
it over the cooled wall; ``coolant`` closes the coolant's enthalpy balance
(LIQ-9). ``channel`` finds the wall temperature and the coolant's state along a
cooling channel of stated dimensions, and ``routes`` lays its passes on the
LIQ-14 wall (LIQ-15). No material data is here.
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
from .channel import (
    ChannelCell,
    ChannelError,
    ChannelPass,
    ChannelResult,
    ChannelStation,
    ChannelWall,
    ConstantCoolant,
    CoolantEquation,
    FluidCoolant,
    channel_width,
    march_channel,
    sound_speed,
)
from .coolant import (
    CoolantError,
    CoolantOutlet,
    coolant_equation,
    coolant_fluid,
    coolant_heat_ceiling,
    coolant_outlet,
)
from .routes import ChannelDepths, ChannelRoute, channel_passes

__all__ = [
    "ChannelCell",
    "ChannelDepths",
    "ChannelError",
    "ChannelPass",
    "ChannelResult",
    "ChannelRoute",
    "ChannelStation",
    "ChannelWall",
    "ConstantCoolant",
    "CoolantEquation",
    "CoolantError",
    "CoolantOutlet",
    "FluidCoolant",
    "HeatFluxError",
    "HotGas",
    "Throat",
    "WallHeat",
    "adiabatic_wall_temperature",
    "channel_passes",
    "channel_width",
    "contour_heat",
    "coolant_equation",
    "coolant_fluid",
    "coolant_heat_ceiling",
    "coolant_outlet",
    "heat_flux",
    "heat_transfer_coefficient",
    "march_channel",
    "property_correction",
    "sound_speed",
    "wall_heat",
]
