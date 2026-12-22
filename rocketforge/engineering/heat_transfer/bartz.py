"""Gas-side heat flux by Bartz's closed-form correlation (LIQ-9 §3).

JPL TR 32-387 (D. R. Bartz, 1963), Eqs. (49) and (50), in SI::

    h_g = [0.026/Dt^0.2 (mu0^0.2 cp/Pr^0.6) (p0/c*)^0.8 (Dt/rc)^0.1] (At/A)^0.9 sigma
    sigma = 1/{[(Tw/T0) X/2 + 1/2]^(0.8 - m/5) X^(m/5)},  X = 1 + (gamma-1)/2 M^2

with viscosity ~ T^m and m = 0.6, the exponent given with the constant 0.026.
The driving temperature is the adiabatic wall temperature with the turbulent
recovery factor Pr^(1/3) (Eq. 65)::

    Taw = T0 [1 + R (gamma-1)/2 M^2]/X,   q = h_g (Taw - Tw)

A correlation, not a measurement: published comparisons with rocket throats
range from 80 % above to 45 % below the data (the design record, §3.1). No
radiation, recombination, film cooling or combustion oscillation.

Design record: ``docs/engineering/design/LIQ9_REGENERATIVE_COOLING.md``. SI.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Final

import numpy as np

from rocketforge.core._scimeta import scientific_method, source
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import area_ratio, mach_from_area_ratio

__all__ = [
    "BARTZ_CONSTANT",
    "HeatFluxError",
    "HotGas",
    "Throat",
    "VISCOSITY_EXPONENT",
    "WallHeat",
    "adiabatic_wall_temperature",
    "contour_heat",
    "heat_flux",
    "heat_transfer_coefficient",
    "property_correction",
    "wall_heat",
]

BARTZ_CONSTANT: Final = 0.026
VISCOSITY_EXPONENT: Final = 0.6
#: Gauss-Legendre points per cone. The integrand is smooth in Mach number.
_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(48)


class HeatFluxError(ValueError):
    """The stated inputs are valid but the gas does not heat this wall."""


def _check(record: object, *names: str) -> None:
    for name in names:
        value = getattr(record, name)
        if not (math.isfinite(value) and value > 0.0):
            raise ValueError(f"{name} must be finite and above zero, got {value!r}")


@dataclass(frozen=True, slots=True)
class HotGas:
    """The chamber gas. ``viscosity``, ``cp`` and ``prandtl`` are at the chamber state."""

    pressure: float                      # Pa, p0
    temperature: float                   # K, T0
    characteristic_velocity: float       # m/s
    gamma: float
    viscosity: float                     # Pa s
    cp: float                            # J/(kg K)
    prandtl: float

    def __post_init__(self) -> None:
        _check(self, "pressure", "temperature", "characteristic_velocity", "viscosity", "cp",
               "prandtl")
        PerfectGas(self.gamma)           # refuses a gamma outside the project's domain


@dataclass(frozen=True, slots=True)
class Throat:
    diameter: float                      # m
    curvature_radius: float              # m, of the wall in the axial plane

    def __post_init__(self) -> None:
        _check(self, "diameter", "curvature_radius")

    @property
    def area(self) -> float:
        return math.pi * self.diameter ** 2 / 4.0


def _x(mach: float, gamma: float) -> float:
    return 1.0 + 0.5 * (gamma - 1.0) * mach * mach


@scientific_method("rocketforge.heat_transfer.bartz_sigma", operation="gas_side.property_correction")
@source("REF-JPL-TR-32-387", where="p. 30, eq. (49)", review="equation_read")
def property_correction(mach: float, gas: HotGas, wall_temperature: float) -> float:
    """sigma, Eq. (49): the properties at the mean of wall and free-stream temperature."""
    x = _x(mach, gas.gamma)
    mean = 0.5 * (wall_temperature / gas.temperature) * x + 0.5
    m = VISCOSITY_EXPONENT
    return mean ** -(0.8 - m / 5.0) * x ** -(m / 5.0)


@scientific_method("rocketforge.heat_transfer.adiabatic_wall_temperature", operation="gas_side.recovery_temperature")
@source("REF-JPL-TR-32-387", where="p. 39, eq. (65)", review="equation_read")
def adiabatic_wall_temperature(mach: float, gas: HotGas) -> float:
    """The temperature an insulated wall would take, K."""
    recovery = gas.prandtl ** (1.0 / 3.0)
    return gas.temperature * _x(mach, 1.0 + recovery * (gas.gamma - 1.0)) / _x(mach, gas.gamma)


def _throat_coefficient(gas: HotGas, throat: Throat) -> float:
    """The bracket of Eq. (50)."""
    return (BARTZ_CONSTANT / throat.diameter ** 0.2
            * gas.viscosity ** 0.2 * gas.cp / gas.prandtl ** 0.6
            * (gas.pressure / gas.characteristic_velocity) ** 0.8
            * (throat.diameter / throat.curvature_radius) ** 0.1)


@scientific_method("rocketforge.heat_transfer.bartz_coefficient", operation="gas_side.heat_transfer_coefficient")
@source("REF-JPL-TR-32-387", where="p. 30, eq. (50)", review="equation_read")
def heat_transfer_coefficient(mach: float, gas: HotGas, throat: Throat,
                              wall_temperature: float) -> float:
    """h_g at the station with this Mach number, W/(m^2 K)."""
    ratio = float(area_ratio(mach, PerfectGas(gas.gamma)))
    return (_throat_coefficient(gas, throat) * ratio ** -0.9
            * property_correction(mach, gas, wall_temperature))


def heat_flux(mach: float, gas: HotGas, throat: Throat, wall_temperature: float) -> float:
    """q into the wall, W/m^2. Refuses a wall the gas does not heat."""
    if not (math.isfinite(wall_temperature) and wall_temperature > 0.0):
        raise ValueError("the wall temperature must be finite and above zero")
    recovery = adiabatic_wall_temperature(mach, gas)
    if wall_temperature >= recovery:
        raise HeatFluxError(
            f"the gas-side wall temperature ({wall_temperature:,.0f} K) is not below the "
            f"adiabatic wall temperature ({recovery:,.0f} K at Mach {mach:.3g}), so the gas does "
            "not heat the wall")
    return (heat_transfer_coefficient(mach, gas, throat, wall_temperature)
            * (recovery - wall_temperature))


@dataclass(frozen=True, slots=True)
class WallHeat:
    """Heat into the cooled wall, W, and the wall area, m^2, per part."""

    chamber_flux: float                  # W/m^2, uniform over the cylinder
    cylinder: float
    converging: float
    diverging: float
    cylinder_area: float
    converging_area: float
    diverging_area: float

    @property
    def total(self) -> float:
        return self.cylinder + self.converging + self.diverging

    @property
    def area(self) -> float:
        return self.cylinder_area + self.converging_area + self.diverging_area


def _area_ratio_integral(flux: Callable[[float], float], mach_end: float,
                         gas: PerfectGas) -> float:
    """The integral of q over A/At from the throat to the section at ``mach_end``.

    Taken over Mach number: dA/dM is smooth at the throat, dM/dA is not.
    """
    half = 0.5 * (mach_end - 1.0)
    total = 0.0
    for node, weight in zip(_NODES, _WEIGHTS):
        mach = 1.0 + half * (float(node) + 1.0)
        slope = (float(area_ratio(mach, gas)) * (mach * mach - 1.0)
                 / (mach * _x(mach, gas.gamma)))
        total += float(weight) * flux(mach) * slope
    return half * total


def wall_heat(gas: HotGas, throat: Throat, wall_temperature: float, *, contraction_ratio: float,
              converging_half_angle: float, cylinder_length: float, cooled_area_ratio: float,
              diverging_half_angle: float | None) -> WallHeat:
    """Heat into the wall from the injector face to ``cooled_area_ratio`` (§3.3).

    A cylinder, the converging cone and a diverging cone. ``cooled_area_ratio``
    1 ends the cooled wall at the throat, and needs no diverging half-angle.
    """
    if not (math.isfinite(contraction_ratio) and contraction_ratio > 1.0):
        raise ValueError("the contraction ratio must be above 1")
    if not (math.isfinite(cooled_area_ratio) and cooled_area_ratio >= 1.0):
        raise ValueError("the cooled area ratio must be 1 or above")
    if not (math.isfinite(cylinder_length) and cylinder_length >= 0.0):
        raise ValueError("the cylinder length must be zero or above")
    perfect = PerfectGas(gas.gamma)

    def flux(mach: float) -> float:
        return heat_flux(mach, gas, throat, wall_temperature)

    def cone(end: float, branch: FlowBranch, half_angle: float | None) -> tuple[float, float]:
        if half_angle is None or not 0.0 < half_angle < math.pi / 2.0:
            raise ValueError("a cone half-angle must be between 0 and 90 degrees")
        solution = mach_from_area_ratio(end, perfect, branch)
        scale = throat.area / math.sin(half_angle)
        return (scale * _area_ratio_integral(flux, float(solution.value), perfect),
                scale * (end - 1.0))

    converging, converging_area = cone(contraction_ratio, FlowBranch.SUBSONIC,
                                       converging_half_angle)
    diverging = diverging_area = 0.0
    if cooled_area_ratio > 1.0:
        diverging, diverging_area = cone(cooled_area_ratio, FlowBranch.SUPERSONIC,
                                         diverging_half_angle)
    chamber = float(mach_from_area_ratio(contraction_ratio, perfect, FlowBranch.SUBSONIC).value)
    chamber_flux = flux(chamber)
    cylinder_area = math.pi * throat.diameter * math.sqrt(contraction_ratio) * cylinder_length
    return WallHeat(chamber_flux, chamber_flux * cylinder_area, converging, diverging,
                    cylinder_area, converging_area, diverging_area)


def contour_heat(gas: HotGas, throat: Throat, wall_temperature: float, *,
                 contraction_ratio: float, cylinder_area: float,
                 converging: Iterable[tuple[float, float]],
                 diverging: Iterable[tuple[float, float]]) -> WallHeat:
    """The same flux over any wall (LIQ-14 §4).

    ``converging`` and ``diverging`` are quadrature stations of that wall,
    ``(A/At, wall area in m^2)``, ahead of the throat and behind it. The cylinder
    is at ``contraction_ratio``.
    """
    perfect = PerfectGas(gas.gamma)

    def flux(ratio: float, branch: FlowBranch) -> float:
        mach = mach_from_area_ratio(ratio, perfect, branch).value
        return heat_flux(float(mach), gas, throat, wall_temperature)

    def section(stations: Iterable[tuple[float, float]], branch: FlowBranch
                ) -> tuple[float, float]:
        heat = [(flux(ratio, branch) * area, area) for ratio, area in stations]
        return math.fsum(q for q, _a in heat), math.fsum(a for _q, a in heat)

    chamber_flux = flux(contraction_ratio, FlowBranch.SUBSONIC)
    (upstream, upstream_area), (downstream, downstream_area) = (
        section(converging, FlowBranch.SUBSONIC), section(diverging, FlowBranch.SUPERSONIC))
    return WallHeat(chamber_flux, chamber_flux * cylinder_area, upstream, downstream,
                    cylinder_area, upstream_area, downstream_area)
