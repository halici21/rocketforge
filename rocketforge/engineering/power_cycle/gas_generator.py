"""The gas-generator cycle's power balance, closed in one step (LIQ-8 §3).

Each pump raises its branch's chamber flow and that branch's share of the
gas-generator flow::

    P_b = (mdot_c,b + x_b mdot_g) dp_b / (rho_b eta_p,b)
    x_ox = r_g / (1 + r_g),  x_f = 1 / (1 + r_g)

The turbine expands the gas-generator flow once and the exhaust is dumped::

    w_t = eta_t cp T_g [1 - T2s/T_g],  T2s/T_g at p_exit/p_g = 1/PR
    eta_m mdot_g w_t = P_ox + P_f

The balance is linear in the drive flow, so with k_b = dp_b/(rho_b eta_p,b)::

    mdot_g = sum(k_b mdot_c,b) / (eta_m w_t - sum(k_b x_b))

A denominator at or below zero has no solution: each kilogram of drive gas
costs the pumps at least what it gives the turbine. That refuses with
:class:`BalanceError`.

Assumptions: one density per pump, constant, or the mean along a real
propellant's compression (``dp`` over its isentropic work); an ideal gas with constant
cp and gamma through the turbine; the turbine inlet is the gas-generator
state (no duct loss). The isentropic temperature ratio comes from
``physics.compressible``, not from a copy here.

Design record: ``docs/engineering/design/LIQ8_POWER_BALANCE.md``; its §3.6
says which textbook citation is still to be confirmed. SI throughout.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core._scimeta import scientific_method, source
from rocketforge.core.constants import STANDARD_GRAVITY
from rocketforge.physics.compressible import PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_pressure_ratio, temperature_ratio

__all__ = [
    "BalanceError",
    "GasGeneratorBalance",
    "PumpBranch",
    "PumpDuty",
    "TurbineGas",
    "close_balance",
    "dumped_exhaust_impulse",
    "pump_head",
    "turbine_expansion",
]


class BalanceError(ValueError):
    """The stated inputs are valid but no drive flow closes the balance."""


def _positive(value: float, name: str) -> float:
    if not (math.isfinite(value) and value > 0.0):
        raise ValueError(f"{name} must be finite and above zero, got {value!r}")
    return float(value)


def _efficiency(value: float, name: str) -> float:
    if not (math.isfinite(value) and 0.0 < value <= 1.0):
        raise ValueError(f"{name} must be above 0 and at most 1, got {value!r}")
    return float(value)


def pump_head(pressure_rise: float, density: float) -> float:
    """``H = dp / (rho g0)`` [m]."""
    return _positive(pressure_rise, "pressure_rise") / (
        _positive(density, "density") * STANDARD_GRAVITY)


@dataclass(frozen=True, slots=True)
class PumpBranch:
    """One pump's duty before the drive flow is known."""

    chamber_flow: float        # kg/s
    pressure_rise: float       # Pa
    density: float             # kg/m^3, constant or the mean along the compression
    efficiency: float

    def __post_init__(self) -> None:
        _positive(self.chamber_flow, "chamber_flow")
        _positive(self.pressure_rise, "pressure_rise")
        _positive(self.density, "density")
        _efficiency(self.efficiency, "pump efficiency")

    @property
    def specific_work(self) -> float:
        """Shaft work per kilogram pumped, ``k = dp/(rho eta_p)`` [J/kg]."""
        return self.pressure_rise / (self.density * self.efficiency)


@dataclass(frozen=True, slots=True)
class TurbineGas:
    """The drive gas at the turbine inlet, and the expansion it makes."""

    temperature: float         # K
    cp: float                  # J/(kg K)
    gamma: float
    pressure: float            # Pa, at the turbine inlet
    pressure_ratio: float      # inlet over outlet
    turbine_efficiency: float

    def __post_init__(self) -> None:
        _positive(self.temperature, "gas temperature")
        _positive(self.cp, "cp")
        _positive(self.pressure, "gas pressure")
        if not (math.isfinite(self.gamma) and self.gamma > 1.0):
            raise ValueError(f"gamma must be above 1, got {self.gamma!r}")
        if not (math.isfinite(self.pressure_ratio) and self.pressure_ratio > 1.0):
            raise ValueError(f"the turbine pressure ratio must be above 1, "
                             f"got {self.pressure_ratio!r}")
        _efficiency(self.turbine_efficiency, "turbine efficiency")


@scientific_method("rocketforge.power_cycle.turbine_expansion", operation="turbine.specific_work")
@source("REF-SUTTON-BIBLARZ-9", where="p. 389, eq. (10-18)", review="equation_read")
def turbine_expansion(gas: TurbineGas) -> tuple[float, float, float]:
    """``(specific work [J/kg], exit temperature [K], exit pressure [Pa])``."""
    perfect = PerfectGas(gas.gamma)
    mach = mach_from_pressure_ratio(1.0 / gas.pressure_ratio, perfect)
    ideal = gas.cp * gas.temperature * (1.0 - float(temperature_ratio(mach, perfect)))
    work = gas.turbine_efficiency * ideal
    return work, gas.temperature - work / gas.cp, gas.pressure / gas.pressure_ratio


@dataclass(frozen=True, slots=True)
class PumpDuty:
    """One pump, at the closed balance."""

    head: float                # m
    flow: float                # kg/s, chamber plus drive share
    power: float               # W at the pump shaft


@dataclass(frozen=True, slots=True)
class GasGeneratorBalance:
    """The closed cycle."""

    oxidiser: PumpDuty
    fuel: PumpDuty
    drive_flow: float          # kg/s through the gas generator and the turbine
    turbine_power: float       # W at the turbine shaft, before the mechanical loss
    specific_work: float       # J/kg
    exit_temperature: float    # K
    exit_pressure: float       # Pa


def close_balance(oxidiser: PumpBranch, fuel: PumpBranch, drive_mixture_ratio: float,
                  gas: TurbineGas, mechanical_efficiency: float) -> GasGeneratorBalance:
    """The drive flow at which the turbine carries both pumps.

    Raises:
        ValueError: an input is outside its domain.
        BalanceError: no positive drive flow closes the balance.
    """
    ratio = _positive(drive_mixture_ratio, "drive mixture ratio")
    eta_m = _efficiency(mechanical_efficiency, "mechanical efficiency")
    work, exit_temperature, exit_pressure = turbine_expansion(gas)
    share_ox, share_fuel = ratio / (1.0 + ratio), 1.0 / (1.0 + ratio)
    k_ox, k_fuel = oxidiser.specific_work, fuel.specific_work
    chamber_power = k_ox * oxidiser.chamber_flow + k_fuel * fuel.chamber_flow
    own_cost = k_ox * share_ox + k_fuel * share_fuel
    net = eta_m * work - own_cost
    if not net > 0.0:
        raise BalanceError(
            f"each kilogram of drive gas gives the pumps {eta_m * work:.6g} J and costs them "
            f"{own_cost:.6g} J to pump, so no drive flow closes the balance")
    drive = chamber_power / net
    flow_ox = oxidiser.chamber_flow + share_ox * drive
    flow_fuel = fuel.chamber_flow + share_fuel * drive
    return GasGeneratorBalance(
        oxidiser=PumpDuty(pump_head(oxidiser.pressure_rise, oxidiser.density), flow_ox,
                          k_ox * flow_ox),
        fuel=PumpDuty(pump_head(fuel.pressure_rise, fuel.density), flow_fuel,
                      k_fuel * flow_fuel),
        drive_flow=drive, turbine_power=drive * work, specific_work=work,
        exit_temperature=exit_temperature, exit_pressure=exit_pressure)


def dumped_exhaust_impulse(chamber_impulse: float, chamber_flow: float, exhaust_impulse: float,
                           drive_flow: float) -> float:
    """Specific impulse of chamber and dumped exhaust together [s], mass-weighted.

    ``exhaust_impulse`` may be zero: an exhaust that gives no thrust.
    """
    _positive(chamber_impulse, "chamber_impulse")
    _positive(chamber_flow, "chamber_flow")
    for value, name in ((exhaust_impulse, "exhaust_impulse"), (drive_flow, "drive_flow")):
        if not (math.isfinite(value) and value >= 0.0):
            raise ValueError(f"{name} must be finite and at or above zero, got {value!r}")
    return ((chamber_impulse * chamber_flow + exhaust_impulse * drive_flow)
            / (chamber_flow + drive_flow))
