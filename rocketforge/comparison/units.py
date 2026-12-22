"""Unit conversion for reference values, to the units RocketForge reports.

References arrive in whatever units their source printed -- NASA's shipped
examples print c* in ft/s for one case and m/s for another, pressure in atm
or bar, energy in cal/g. Every factor here is **exact by definition**, not
measured, so a conversion can never be the source of a difference a
comparison reports.

Deliberately absent: any conversion between a mole basis and a mass basis.
That needs a composition, and doing it silently inside a comparison would let
a mole fraction be compared with a mass fraction. Basis is part of a
quantity's key instead (``mole_fraction:H2`` is a different quantity from
``mass_fraction:H2``).
"""

from __future__ import annotations

from rocketforge.core.errors import InputError

__all__ = ["CANONICAL_UNIT", "to_canonical", "UnitError"]


class UnitError(InputError):
    """A unit this module does not know, or one for the wrong dimension."""


#: dimension -> the unit RocketForge reports it in.
CANONICAL_UNIT = {
    "temperature": "K",
    "pressure": "Pa",
    "velocity": "m/s",
    "molar_mass": "kg/kmol",
    "specific_energy": "J/kg",
    "specific_entropy": "J/(kg*K)",
    "density": "kg/m^3",
    "power": "W",
    "torque": "N*m",
    "mass_flow": "kg/s",
    "area": "m^2",
    "length": "m",
    "heat_flux": "W/m^2",
    "heat_transfer_coefficient": "W/(m^2*K)",
    "dimensionless": "1",
}

_LB = 0.45359237                         # kg, the avoirdupois pound
_BTU = 2326.0 * _LB                      # J, the International Table one

#: unit -> (dimension, factor to the canonical unit). Sources of the exact
#: values: the international foot (0.3048 m, 1959); the standard atmosphere
#: (101325 Pa); the avoirdupois pound and standard gravity defining psi; the
#: thermochemical calorie (4.184 J), which is the one NASA CEA uses; the
#: rankine (5/9 K, both scales absolute, so no offset); and the pound-force
#: (one pound-mass times standard gravity, 9.80665 m/s^2), which makes a
#: specific impulse printed in lbf*s/lbm worth exactly 9.80665 m/s per unit. The
#: British thermal unit is the International Table one, 2326 J/kg per Btu/lb
#: exactly; the thermochemical one is 0.07 % smaller.
_FACTORS: dict[str, tuple[str, float]] = {
    "K": ("temperature", 1.0),
    "R": ("temperature", 5.0 / 9.0),     # degrees Rankine, absolute
    "lbf*s/lbm": ("velocity", 9.80665),  # specific impulse as an English-unit program prints it
    "Pa": ("pressure", 1.0),
    "kPa": ("pressure", 1.0e3),
    "MPa": ("pressure", 1.0e6),
    "bar": ("pressure", 1.0e5),
    "atm": ("pressure", 101325.0),
    "psia": ("pressure", 0.45359237 * 9.80665 / 0.0254 ** 2),
    "m/s": ("velocity", 1.0),
    "ft/s": ("velocity", 0.3048),
    "in/s": ("velocity", 0.0254),
    "N*s/kg": ("velocity", 1.0),         # specific impulse as a report prints it
    "kg/kmol": ("molar_mass", 1.0),
    "g/mol": ("molar_mass", 1.0),
    "kg/mol": ("molar_mass", 1.0e3),
    "J/kg": ("specific_energy", 1.0),
    "kJ/kg": ("specific_energy", 1.0e3),
    "cal/g": ("specific_energy", 4184.0),
    "Btu/lb": ("specific_energy", 2326.0),
    "J/(kg*K)": ("specific_entropy", 1.0),
    "kJ/(kg*K)": ("specific_entropy", 1.0e3),
    "cal/(g*K)": ("specific_entropy", 4184.0),
    "kg/m^3": ("density", 1.0),
    "g/cm^3": ("density", 1.0e3),
    "lb/ft^3": ("density", _LB / 0.3048 ** 3),
    "W": ("power", 1.0),
    "Btu/s": ("power", _BTU),
    "hp": ("power", 550.0 * 0.3048 * _LB * 9.80665),   # mechanical, 550 ft lbf/s
    "N*m": ("torque", 1.0),
    "lbf*in": ("torque", _LB * 9.80665 * 0.0254),
    "kg/s": ("mass_flow", 1.0),
    "lb/s": ("mass_flow", _LB),
    "m": ("length", 1.0),
    "ft": ("length", 0.3048),            # a pump head, as an English-unit report prints it
    "in": ("length", 0.0254),
    "m^2": ("area", 1.0),
    "in^2": ("area", 0.0254 ** 2),
    "W/m^2": ("heat_flux", 1.0),
    "MW/m^2": ("heat_flux", 1.0e6),
    "Btu/(s*in^2)": ("heat_flux", _BTU / 0.0254 ** 2),
    "W/(m^2*K)": ("heat_transfer_coefficient", 1.0),
    "kW/(m^2*K)": ("heat_transfer_coefficient", 1.0e3),
    "Btu/(s*in^2*R)": ("heat_transfer_coefficient", _BTU / 0.0254 ** 2 / (5.0 / 9.0)),
    "1": ("dimensionless", 1.0),
}


def to_canonical(value: float, unit: str) -> tuple[float, str, str]:
    """``(value in the canonical unit, canonical unit, dimension)``."""
    try:
        dimension, factor = _FACTORS[unit]
    except KeyError:
        raise UnitError(
            f"unknown unit {unit!r}; known units are {sorted(_FACTORS)}. "
            "Refused rather than guessed.") from None
    return float(value) * factor, CANONICAL_UNIT[dimension], dimension
