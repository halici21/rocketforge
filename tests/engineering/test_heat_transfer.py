"""LIQ-9: the Bartz correlation, the wall integral and the coolant balance
(``LIQ9_REGENERATIVE_COOLING.md`` §7). Expected values are worked here from
the printed equations; nothing is pinned against an engine.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from rocketforge.engineering.heat_transfer import (
    CoolantError,
    HeatFluxError,
    HotGas,
    Throat,
    adiabatic_wall_temperature,
    contour_heat,
    coolant_heat_ceiling,
    coolant_outlet,
    heat_flux,
    heat_transfer_coefficient,
    wall_heat,
)
from rocketforge.engineering.nozzle_contour import bell_wall, conical_wall, converging_wall
from rocketforge.physics.fluids import (
    METHANE,
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)
from rocketforge.core.result import Solution, Status

GAS = HotGas(pressure=1.0e7, temperature=3500.0, characteristic_velocity=1800.0, gamma=1.2,
             viscosity=1.1e-4, cp=2400.0, prandtl=0.67)
THROAT = Throat(diameter=0.2, curvature_radius=0.15)
WALL = 800.0
SHAPE = dict(contraction_ratio=3.0, converging_half_angle=math.radians(25.0),
             cylinder_length=0.3, cooled_area_ratio=6.0, diverging_half_angle=math.radians(15.0))


def area(mach: float, g: float = 1.2) -> float:
    return ((2.0 + (g - 1.0) * mach ** 2) / (g + 1.0)) ** ((g + 1.0) / (2.0 * (g - 1.0))) / mach


def test_the_throat_by_hand():
    x = 1.1                                               # 1 + 0.1 M^2 at M = 1
    sigma = 1.0 / ((0.5 * 800.0 / 3500.0 * x + 0.5) ** 0.68 * x ** 0.12)
    h = (0.026 / 0.2 ** 0.2 * 1.1e-4 ** 0.2 * 2400.0 / 0.67 ** 0.6 * (1.0e7 / 1800.0) ** 0.8
         * (0.2 / 0.15) ** 0.1 * sigma)
    recovery = 3500.0 * (1.0 + 0.67 ** (1.0 / 3.0) * 0.1) / 1.1
    assert heat_transfer_coefficient(1.0, GAS, THROAT, WALL) == pytest.approx(h, rel=1e-12)
    assert adiabatic_wall_temperature(1.0, GAS) == pytest.approx(recovery, rel=1e-12)
    assert 3400.0 < recovery < 3500.0
    assert heat_flux(1.0, GAS, THROAT, WALL) == pytest.approx(h * (recovery - 800.0), rel=1e-12)


@pytest.mark.parametrize("mach", [0.15, 0.6, 1.0, 2.0, 3.5])
def test_the_closed_form_equals_the_local_form_of_the_second_source(mach):
    """NASA TM-X-61900 Eq. (15): local diameter, mass flux and property ratios.

    Its last factor is printed there as mu_ref/mu with the stagnation group
    outside; with mu ~ T^0.6 it is the same equation as TR 32-387 Eq. (48).
    """
    static = 3500.0 / (1.0 + 0.1 * mach ** 2)
    film = 0.5 * (static + WALL)
    diameter = 0.2 * math.sqrt(area(mach))
    flux = 1.0e7 / 1800.0 / area(mach)                    # rho U
    local = (0.026 / diameter ** 0.2 * (0.2 / 0.15) ** 0.1 * 1.1e-4 ** 0.2 * 2400.0 / 0.67 ** 0.6
             * flux ** 0.8 * (static / film) ** 0.8 * ((film / 3500.0) ** 0.6) ** 0.2)
    assert heat_transfer_coefficient(mach, GAS, THROAT, WALL) == pytest.approx(local, rel=1e-12)


def test_scaling():
    h = heat_transfer_coefficient(1.0, GAS, THROAT, WALL)
    double = heat_transfer_coefficient(1.0, replace(GAS, pressure=2.0e7), THROAT, WALL)
    big = heat_transfer_coefficient(1.0, GAS, Throat(0.4, 0.3), WALL)
    assert double / h == pytest.approx(2.0 ** 0.8, rel=1e-12)
    assert big / h == pytest.approx(2.0 ** -0.2, rel=1e-12)
    stations = [heat_flux(m, GAS, THROAT, WALL) for m in (0.3, 0.8, 1.0, 1.3, 2.0)]
    assert max(stations) == stations[2]                   # the throat is the worst of these


def test_the_wall_integral_against_a_fine_sum_over_the_radius():
    found = wall_heat(GAS, THROAT, WALL, **SHAPE)

    def cone(end, angle, low, high):
        radii = 0.1 * np.sqrt(1.0 + (end - 1.0) * np.linspace(0.0, 1.0, 20001) ** 2)
        total, q = 0.0, []
        for r in radii:
            a, b = low, high                              # bisection, not the project's solver
            target = (r / 0.1) ** 2
            for _ in range(60):
                mid = 0.5 * (a + b)
                above = area(mid) > target
                a, b = (mid, b) if above == (low < 1.0) else (a, mid)
            q.append(heat_flux(0.5 * (a + b), GAS, THROAT, WALL))
        q = np.array(q)
        total = np.sum(0.5 * (q[1:] + q[:-1]) * math.pi * np.diff(radii ** 2))
        return total / math.sin(angle)

    assert found.converging == pytest.approx(cone(3.0, math.radians(25.0), 1e-3, 1.0), rel=1e-6)
    assert found.diverging == pytest.approx(cone(6.0, math.radians(15.0), 1.0, 10.0), rel=1e-6)
    r_t, r_c, r_e = 0.1, 0.1 * math.sqrt(3.0), 0.1 * math.sqrt(6.0)
    assert found.cylinder_area == pytest.approx(2.0 * math.pi * r_c * 0.3, rel=1e-12)
    assert found.converging_area == pytest.approx(
        math.pi * (r_c + r_t) * (r_c - r_t) / math.sin(math.radians(25.0)), rel=1e-12)
    assert found.diverging_area == pytest.approx(
        math.pi * (r_e + r_t) * (r_e - r_t) / math.sin(math.radians(15.0)), rel=1e-12)
    assert found.cylinder == pytest.approx(found.chamber_flux * found.cylinder_area, rel=1e-14)
    assert found.total == found.cylinder + found.converging + found.diverging
    assert found.area == found.cylinder_area + found.converging_area + found.diverging_area


def test_a_wall_cooled_to_the_throat_has_no_diverging_part():
    found = wall_heat(GAS, THROAT, WALL, **{**SHAPE, "cooled_area_ratio": 1.0,
                                            "diverging_half_angle": None})
    assert found.diverging == 0.0 and found.diverging_area == 0.0
    assert found.converging == wall_heat(GAS, THROAT, WALL, **SHAPE).converging


def contour(nozzle, end=6.0, wall=WALL):
    """``SHAPE``'s chamber, sharp at the throat, ahead of any nozzle wall."""
    beta = math.radians(25.0)
    cone = math.pi / 3.0 * (0.1 * math.sqrt(3.0) - 0.1) / math.tan(beta) * 0.01 * (
        3.0 + math.sqrt(3.0) + 1.0)
    ahead = converging_wall(0.1, cone + 0.03 * math.pi * 0.3, 3.0, beta, 0.0)
    return contour_heat(GAS, THROAT, wall, contraction_ratio=3.0,
                        cylinder_area=ahead.cylinder_area, converging=ahead.stations(),
                        diverging=nozzle.stations(end))


def test_the_heat_over_any_wall_is_the_cones_where_the_wall_is_cones():
    """LIQ-14 §4: two quadratures, one in Mach number and one along the wall."""
    found, cones = (contour(conical_wall(0.1, 20.0, math.radians(15.0), 0.0)),
                    wall_heat(GAS, THROAT, WALL, **SHAPE))
    for part in ("chamber_flux", "cylinder", "converging", "diverging", "cylinder_area",
                 "converging_area", "diverging_area", "total", "area"):
        assert getattr(found, part) == pytest.approx(getattr(cones, part), rel=1e-9), part


def test_the_heat_over_a_wall_that_is_too_hot_is_refused():
    edge = 0.5 * (adiabatic_wall_temperature(1.0, GAS) + adiabatic_wall_temperature(3.0, GAS))
    bell = bell_wall(0.1, 20.0, 0.8, 0.4, math.radians(29.0), math.radians(9.0))
    contour(bell, end=1.01, wall=edge)
    with pytest.raises(HeatFluxError):
        contour(bell, end=19.0, wall=edge)


def test_a_wall_the_gas_does_not_heat_is_refused():
    hot = adiabatic_wall_temperature(1.0, GAS)
    with pytest.raises(HeatFluxError, match="not below the adiabatic wall"):
        heat_flux(1.0, GAS, THROAT, hot)
    assert heat_flux(1.0, GAS, THROAT, hot - 1.0) > 0.0
    # hot enough to fail only where the recovery temperature is lowest
    edge = 0.5 * (adiabatic_wall_temperature(1.0, GAS) + adiabatic_wall_temperature(3.0, GAS))
    wall_heat(GAS, THROAT, edge, **{**SHAPE, "cooled_area_ratio": 1.0})
    with pytest.raises(HeatFluxError):
        wall_heat(GAS, THROAT, edge, **SHAPE)


@pytest.mark.parametrize("change", [
    {"contraction_ratio": 1.0}, {"cooled_area_ratio": 0.9}, {"cylinder_length": -0.1},
    {"converging_half_angle": 0.0}, {"diverging_half_angle": None},
    {"diverging_half_angle": math.pi / 2.0}])
def test_shape_domains(change):
    with pytest.raises(ValueError):
        wall_heat(GAS, THROAT, WALL, **{**SHAPE, **change})


# ===========================================================================
# the coolant
# ===========================================================================

class LinearFluid:
    """Liquid to 150 K, gas to 600 K: cp 3000 and 2000 J/(kg K), a latent heat of 4e5 J/kg.

    Its enthalpy falls by 1 J/kg per 1e4 Pa, so the outlet pressure matters.
    """

    def __init__(self, latent: float = 4.0e5) -> None:
        self.latent = latent

    def evaluate(self, request):
        t = request.temperature
        if t > 600.0:
            return Solution(value=None, status=Status.NO_SOLUTION)
        h = -request.pressure * 1e-4 + (3000.0 * t if t < 150.0 else
                                        3000.0 * 150.0 + self.latent + 2000.0 * (t - 150.0))
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=request.pressure,
            phase=FluidPhase.LIQUID if t < 150.0 else FluidPhase.GAS,
            provenance=FluidPropertyProvenance("linear", "Linear fluid", library_version="1"),
            values={FluidProperty.SPECIFIC_ENTHALPY: h},
            statuses={p: PropertyStatus.AVAILABLE if p is FluidProperty.SPECIFIC_ENTHALPY
                      else PropertyStatus.NOT_REQUESTED for p in FluidProperty}))


def outlet(heat, fluid=None, **change):
    return coolant_outlet(fluid or LinearFluid(), METHANE, **{
        "inlet_temperature": 110.0, "inlet_pressure": 2.0e7, "outlet_pressure": 1.5e7,
        "heat_per_mass": heat, **change})


def test_the_coolant_balance_by_hand():
    liquid = outlet(60000.0)
    # at the lower pressure this fluid holds 500 J/kg more, so it ends 1/6 K cooler
    assert liquid.temperature == pytest.approx(110.0 + (60000.0 - 500.0) / 3000.0, abs=1e-7)
    assert (liquid.inlet_phase, liquid.phase, liquid.model) == ("liquid", "liquid",
                                                                "Linear fluid 1")
    gas = outlet(1.0e6)
    assert gas.temperature == pytest.approx(
        150.0 + (1.0e6 - 500.0 - 3000.0 * 40.0 - 4.0e5) / 2000.0, abs=1e-7)
    assert gas.phase == "gas" and gas.enthalpy_rise == 1.0e6


def test_two_phase_out_of_range_and_unknown_inlets_are_refused():
    with pytest.raises(CoolantError, match="two-phase region, near 150.0 K at 150 bar"):
        outlet(3.0e5)
    with pytest.raises(CoolantError, match="beyond the range"):
        outlet(5.0e6)
    with pytest.raises(CoolantError, match="at the inlet"):
        outlet(1.0e5, inlet_temperature=700.0)
    with pytest.raises(CoolantError, match="pressure loss alone"):
        outlet(400.0, inlet_pressure=1.5e7, outlet_pressure=1.0e7)
    for bad in (0.0, -1.0, math.inf):
        with pytest.raises(ValueError):
            outlet(bad)


def ceiling(wall, **change):
    return coolant_heat_ceiling(LinearFluid(), METHANE, **{
        "inlet_temperature": 110.0, "inlet_pressure": 2.0e7, "outlet_pressure": 1.5e7,
        "wall_temperature": wall, **change})


def test_the_most_heat_a_wall_gives_by_hand():
    # 40 K of liquid, the latent heat, 350 K of gas, and 500 J/kg for the lower pressure
    heat, reached = ceiling(500.0)
    assert reached == 500.0
    assert heat == pytest.approx(3000.0 * 40.0 + 4.0e5 + 2000.0 * 350.0 + 500.0, rel=1e-12)
    # it is the heat that makes the coolant leave at the wall temperature
    assert outlet(heat).temperature == pytest.approx(500.0, abs=1e-6)
    assert ceiling(130.0)[0] == pytest.approx(3000.0 * 20.0 + 500.0, rel=1e-12)
    # a wall no hotter than the coolant gives nothing
    assert ceiling(100.0) == (0.0, 100.0)


def test_the_most_heat_stops_where_the_fluid_model_ends():
    heat, reached = ceiling(900.0)
    assert 599.9 <= reached <= 600.0
    assert heat == ceiling(reached)[0] <= ceiling(600.0)[0]
    with pytest.raises(CoolantError, match="at the inlet"):
        ceiling(900.0, inlet_temperature=700.0)
