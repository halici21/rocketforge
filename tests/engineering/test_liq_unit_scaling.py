"""V2: no engine relation depends on the units it is worked in (``V2_TEST_AUDIT.md`` §5).

The same case is stated in SI and in a system whose metre, kilogram, second and
kelvin have other sizes. Every result must change by its own dimension and by
nothing else, so a missing factor of length, a pressure taken for a density or a
hidden unit fails here without a reference value.

A head is written as energy per mass over the standard gravity, which is a
number in the code: its dimension here is therefore that of energy per mass.
"""

from __future__ import annotations

import ast
import math
from pathlib import Path

import pytest

import rocketforge.engineering as engineering
from rocketforge.core.result import Solution, Status
from rocketforge.engineering.chamber_geometry import nozzle_length, relations
from rocketforge.engineering.heat_transfer import bartz, channel, coolant, routes
from rocketforge.engineering.injector import hydraulics, pressure_budget
from rocketforge.engineering.nozzle_contour import axisymmetric, outline, wall
from rocketforge.engineering.power_cycle import (
    closed_cycle,
    compression,
    energy,
    expansion,
    gas_generator,
)
from rocketforge.engineering.turbomachinery import similarity, vapour
from rocketforge.physics.fluids import (
    METHANE,
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)

#: (metre, kilogram, second, kelvin) exponents.
ONE = (0, 0, 0, 0)
M, M2, M3 = (1, 0, 0, 0), (2, 0, 0, 0), (3, 0, 0, 0)
KELVIN = (0, 0, 0, 1)
FLOW, DENSITY, PRESSURE = (0, 1, -1, 0), (-3, 1, 0, 0), (-1, 1, -2, 0)
SPEED, ENERGY, POWER = (1, 0, -1, 0), (2, 0, -2, 0), (2, 1, -3, 0)      # ENERGY is per kilogram
CP, VISCOSITY, CONDUCTIVITY = (2, 0, -2, -1), (-1, 1, -1, 0), (1, 1, -3, -1)
FLUX, COEFFICIENT, RATE = (0, 1, -3, 0), (0, 1, -3, -1), (0, 0, -1, 0)
VOLUME_FLOW, VOLUME_PER_MASS = (3, 0, -1, 0), (3, -1, 0, 0)

SYSTEMS = [(2.0, 1.0, 1.0, 1.0), (1.0, 2.0, 1.0, 1.0), (1.0, 1.0, 2.0, 1.0), (1.0, 1.0, 1.0, 1.25),
           (1.3, 0.8, 0.9, 1.1), (1.0e-3, 1.0e-3, 1.0, 1.0), (1.0e3, 1.0e3, 1.0, 1.0)]


class Units:
    """Turns an SI number into the number the same quantity has in another system."""

    def __init__(self, sizes: tuple[float, float, float, float]) -> None:
        self.sizes = sizes

    def __call__(self, value: float, dimension: tuple[float, ...]) -> float:
        return value * math.prod(s ** e for s, e in zip(self.sizes, dimension))


SI = Units((1.0, 1.0, 1.0, 1.0))


class Fluid:
    """rho = p/(R T) with constant cp, a liquid below ``boiling``; every constant in the given units."""

    def __init__(self, u: Units, boiling: float = 0.0, stiff: bool = False) -> None:
        self.r, self.cp = u(500.0, CP), u(2500.0, CP)
        self.boiling, self.rho = u(boiling, KELVIN), u(400.0, DENSITY) if stiff else None
        self.gas_below = u(4.0e5, PRESSURE)

    def evaluate(self, request):
        t, p = request.temperature, request.pressure
        if self.rho is None:
            density, enthalpy = p / (self.r * t), self.cp * t
            phase = FluidPhase.LIQUID if t < self.boiling else FluidPhase.GAS
        else:
            density, enthalpy = self.rho, self.cp * t + p / self.rho
            phase = FluidPhase.GAS if p < self.gas_below else FluidPhase.LIQUID
        values = {FluidProperty.DENSITY: density, FluidProperty.SPECIFIC_ENTHALPY: enthalpy,
                  FluidProperty.SPECIFIC_HEAT_CP: self.cp}
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=p, phase=phase,
            provenance=FluidPropertyProvenance("stub", "Stub", library_version="1"), values=values,
            statuses={q: PropertyStatus.AVAILABLE if q in values else PropertyStatus.NOT_REQUESTED
                      for q in FluidProperty}))


def hot_gas(u):
    return bartz.HotGas(u(1.0e7, PRESSURE), u(3500.0, KELVIN), u(1800.0, SPEED), 1.2,
                        u(1.1e-4, VISCOSITY), u(2400.0, CP), 0.67)


def throat(u):
    return bartz.Throat(u(0.2, M), u(0.15, M))


def metal(u):
    return channel.ChannelWall(u(1.0e-3, M), u(0.8e-3, M), u(300.0, CONDUCTIVITY), u(1.0e-5, M))


def film(u):
    return channel.CoolantState(u(800.0, DENSITY), u(7.5e5, ENERGY), u(2500.0, CP),
                                u(5.0e-4, VISCOSITY), u(0.12, CONDUCTIVITY))


def bell(u):
    return wall.bell_wall(u(0.1, M), 40.0, 0.8, 0.4, math.radians(31.0), math.radians(8.0))


def ahead(u):
    return wall.converging_wall(u(0.1, M), u(math.pi * 0.009, M3), 3.0, math.radians(25.0), 1.5)


def laid(u):
    return routes.channel_passes(
        ahead(u), bell(u), route=routes.ChannelRoute.FROM_NOZZLE, channels=240,
        depths=routes.ChannelDepths(u(3.0e-3, M), u(2.0e-3, M), u(5.0e-3, M)), cooled_area_ratio=6.0,
        nodes=4)


# =============================================================================
# every public function: name -> the results of one case, each with its dimension
# =============================================================================

def lengths(u):
    r = u(0.1, M)
    return [(nozzle_length.conical_nozzle_length(r, 25.0, 0.3), M),
            (nozzle_length.bell_nozzle_length(r, 25.0, 0.8), M),
            (relations.converging_length(u(0.2, M), r, 0.5), M),
            (relations.conical_frustum_volume(u(0.3, M), u(0.2, M), r), M3)]


def chamber(u):
    g = relations.cylindrical_conical_chamber(u(0.01, M2), u(1.0, M), 4.0, math.radians(30.0)).value
    return [(g.throat_radius, M), (g.chamber_volume, M3), (g.chamber_area, M2), (g.chamber_radius, M),
            (g.converging_length, M), (g.converging_volume, M3), (g.cylinder_length, M),
            (g.cylinder_volume, M3), (g.injector_to_throat_length, M)]


def gas_side(u):
    gas, neck, hot = hot_gas(u), throat(u), u(800.0, KELVIN)
    cone = bartz.wall_heat(gas, neck, hot, contraction_ratio=3.0, converging_half_angle=0.4,
                           cylinder_length=u(0.3, M), cooled_area_ratio=6.0, diverging_half_angle=0.26)
    any_wall = bartz.contour_heat(gas, neck, hot, contraction_ratio=3.0,
                                  cylinder_area=ahead(u).cylinder_area,
                                  converging=ahead(u).stations(), diverging=bell(u).stations(6.0))
    return [(bartz.property_correction(1.5, gas, hot), ONE),
            (bartz.adiabatic_wall_temperature(1.5, gas), KELVIN),
            (bartz.heat_transfer_coefficient(1.5, gas, neck, hot), COEFFICIENT),
            (bartz.heat_flux(1.5, gas, neck, hot), FLUX),
            *((value, dimension) for heat in (cone, any_wall) for value, dimension in (
                (heat.chamber_flux, FLUX), (heat.cylinder, POWER), (heat.converging, POWER),
                (heat.diverging, POWER), (heat.area, M2)))]


def coolant_side(u):
    fluid, state = Fluid(u), dict(inlet_temperature=u(110.0, KELVIN), inlet_pressure=u(2.0e7, PRESSURE),
                                  outlet_pressure=u(1.5e7, PRESSURE))
    out = coolant.coolant_outlet(fluid, METHANE, heat_per_mass=u(5.0e5, ENERGY), **state)
    heat, reached = coolant.coolant_heat_ceiling(fluid, METHANE, wall_temperature=u(500.0, KELVIN), **state)
    return [(out.temperature, KELVIN), (heat, ENERGY), (reached, KELVIN)]


class IdealCoolant:
    def __init__(self, u):
        self.r, self.cp = u(4124.0, CP), u(14500.0, CP)
        self.mu, self.k = u(9.0e-6, VISCOSITY), u(0.18, CONDUCTIVITY)

    def state(self, t, p):
        return channel.CoolantState(p / (self.r * t), self.cp * t, self.cp, self.mu, self.k)


def cooling_channel(u):
    result = channel.march_channel(
        hot_gas(u), throat(u), laid(u), metal(u), IdealCoolant(u), coolant_flow=u(4.0, FLOW),
        inlet_temperature=u(60.0, KELVIN), inlet_pressure=u(1.5e7, PRESSURE))
    middle = result.stations[len(result.stations) // 2]
    return [(channel.channel_width(u(0.1, M), 240, metal(u)), M),
            (channel.fin_efficiency(u(4.0e4, COEFFICIENT), u(4.0e-3, M), metal(u)), ONE),
            (channel.colburn_coefficient(film(u), u(3.0e4, (-2, 1, -1, 0)), u(1.7e-3, M)), COEFFICIENT),
            (channel.heated_tube_coefficient(film(u), u(3.0e4, (-2, 1, -1, 0)), u(1.7e-3, M), 4.0, 30.0), COEFFICIENT),
            (channel.sound_speed(IdealCoolant(u), u(300.0, KELVIN), u(1.0e7, PRESSURE)), SPEED),
            (result.heat, POWER), (result.enthalpy_rise, ENERGY), (result.pressure_loss, PRESSURE),
            (result.area, M2), (middle.x, M), (middle.gas_wall, KELVIN), (middle.velocity, SPEED),
            (middle.reynolds, ONE), (middle.heat_flux, FLUX), (middle.coefficient, COEFFICIENT)]


def injector_side(u):
    flow, density = u(200.0, FLOW), u(1141.0, DENSITY)
    s = hydraulics.orifice_sizing(flow, density, u(2.0e6, PRESSURE), 0.8).value
    by_count = hydraulics.holes_from_count(s, 300).value
    by_size = hydraulics.holes_from_diameter(s, u(1.7e-3, M)).value
    head = hydraulics.dynamic_head(flow, density, u(0.15, M)).value
    resolved = pressure_budget.TermStatus.RESOLVED
    budget = pressure_budget.branch_budget([
        pressure_budget.BudgetTerm("a", "a", resolved, u(1.0e7, PRESSURE)),
        pressure_budget.BudgetTerm("b", "b", resolved, u(2.0e6, PRESSURE))])
    return [(s.flow_area, M2), (s.effective_area, M2), (s.volumetric_flow, VOLUME_FLOW),
            (s.injection_velocity, SPEED), (by_count.hole_diameter, M), (by_size.hole_count, ONE),
            (by_size.whole_hole_pressure_drop, PRESSURE), (head.line_velocity, SPEED),
            (head.dynamic_head, PRESSURE), (budget.required_pressure, PRESSURE)]


def contour(u):
    segments = outline.wall_segments(ahead(u), bell(u))
    points = outline.wall_points(segments, u(0.1, M))
    cone = wall.conical_wall(u(0.1, M), 25.0, 0.3, 0.4)
    middle = points[len(points) // 2]
    return [(bell(u).length, M), (bell(u).wall_area(), M2), (bell(u).radius(u(0.3, M)), M),
            (bell(u).slope(u(0.3, M)), ONE), (bell(u).position(9.0), M), (cone.length, M),
            (cone.wall_area(), M2), (ahead(u).length, M), (ahead(u).wall_area, M2),
            (float(len(points)), ONE), (middle.x, M), (middle.r, M), (middle.slope, ONE)]


def pumps_and_turbines(u):
    ox = gas_generator.PumpBranch(u(200.0, FLOW), u(80e5, PRESSURE), u(1141.0, DENSITY), 0.7)
    fuel = gas_generator.PumpBranch(u(80.0, FLOW), u(90e5, PRESSURE), u(810.0, DENSITY), 0.65)
    gas = gas_generator.TurbineGas(u(900.0, KELVIN), u(2700.0, CP), 1.2, u(50e5, PRESSURE), 20.0, 0.6)
    work, exit_temperature, exit_pressure = gas_generator.turbine_expansion(gas)
    closed = gas_generator.close_balance(ox, fuel, 0.4, gas, 0.98)
    turbine = closed_cycle.LoopTurbine(u(100.0, FLOW), u(800.0, KELVIN), u(3000.0, CP), 1.3, 0.7,
                                       u(1.0e7, PRESSURE))
    pump = closed_cycle.PumpStage(u(150.0, FLOW), u(400.0, DENSITY), 0.7, u(3.0e5, PRESSURE),
                                  (closed_cycle.Demand(u(2.0e6, PRESSURE), 1.15),))
    inlet, = closed_cycle.solve_loop((turbine,), ((pump,),), 0.98)
    _side, staged = closed_cycle.staged_split(u(300.0, FLOW), u(100.0, FLOW), 0.5, 0.8)
    rich, lean = closed_cycle.full_flow_split(u(300.0, FLOW), u(100.0, FLOW), 0.5, 40.0)
    return [(gas_generator.pump_head(u(80e5, PRESSURE), u(1141.0, DENSITY)), ENERGY),
            (work, ENERGY), (exit_temperature, KELVIN), (exit_pressure, PRESSURE),
            (closed.drive_flow, FLOW), (closed.turbine_power, POWER), (closed.oxidiser.head, ENERGY),
            (closed.fuel.power, POWER), (inlet, PRESSURE), (turbine.power(inlet), POWER),
            (pump.power((inlet,)), POWER), (staged.fuel, FLOW), (rich.oxidiser, FLOW), (lean.fuel, FLOW),
            (gas_generator.dumped_exhaust_impulse(u(3000.0, SPEED), u(280.0, FLOW), u(1000.0, SPEED),
                                                  u(6.0, FLOW)), SPEED),
            (energy.chamber_enthalpy_gain(u(8.0e6, POWER), u(1.0e6, POWER), u(16.0, FLOW)), ENERGY),
            (energy.mixed_enthalpy_gain([(u(3.0, FLOW), u(100.0, ENERGY)),
                                         (u(1.0, FLOW), u(900.0, ENERGY))]), ENERGY)]


def real_fluids(u):
    gas = expansion.fluid_expansion(
        Fluid(u), METHANE, inlet_temperature=u(400.0, KELVIN), inlet_pressure=u(2.0e7, PRESSURE),
        exit_pressure=u(8.0e6, PRESSURE), efficiency=0.7)
    liquid = Fluid(u, stiff=True)
    pumped = compression.fluid_compression(
        liquid, METHANE, inlet_temperature=u(112.0, KELVIN), inlet_pressure=u(5.0e5, PRESSURE),
        discharge_pressure=u(2.0e7, PRESSURE), efficiency=0.7, stages=2)
    curve = compression.PumpCurve(compression.RealPump(
        liquid, METHANE, u(112.0, KELVIN), u(5.0e5, PRESSURE), 0.7), u(2.0e7, PRESSURE))
    return [(gas.specific_work, ENERGY), (gas.exit_temperature, KELVIN), (pumped.isentropic_work, ENERGY),
            (pumped.specific_work, ENERGY), (pumped.discharge_temperature, KELVIN),
            (pumped.inlet_density, DENSITY), (curve.work(u(1.7e7, PRESSURE)), ENERGY),
            (curve.slope(u(1.7e7, PRESSURE)), VOLUME_PER_MASS),
            (vapour.vapour_pressure(liquid, METHANE, u(112.0, KELVIN), u(5.0e6, PRESSURE)), PRESSURE)]


def similarity_numbers(u):
    speed, flow, head = u(3000.0, RATE), u(0.04, VOLUME_FLOW), u(5000.0, ENERGY)
    # N Q^1/2 / H^3/4 has no dimension once H is energy per mass
    return [(similarity.specific_speed(speed, flow, head), ONE),
            (similarity.specific_speed_si(speed, flow, head), ONE),
            (similarity.suction_specific_speed(speed, flow, head), ONE),
            (similarity.speed_at_suction_limit(20000.0, flow, head), RATE),
            (similarity.net_positive_suction_head(u(3e5, PRESSURE), u(1e5, PRESSURE), u(70.0, DENSITY)),
             ENERGY),
            (similarity.tip_speed(head, 0.5), SPEED), (similarity.impeller_diameter(u(300.0, SPEED), speed), M),
            (similarity.pitch_line_velocity(speed, u(0.15, M)), SPEED),
            (similarity.spouting_velocity(u(2.9e5, ENERGY)), SPEED)]


CASES = [lengths, chamber, gas_side, coolant_side, cooling_channel, injector_side, contour,
         pumps_and_turbines, real_fluids, similarity_numbers]

#: Public functions whose inputs and result have no dimension, or that work in throat radii.
WITHOUT_UNITS = {"combustion_pressure_ratio", "march_nozzle", "nozzle_field", "coolant_fluid", "coolant_equation"}


@pytest.mark.parametrize("sizes", SYSTEMS, ids=("metre", "kilogram", "second", "kelvin", "all", "small numbers", "large numbers"))
@pytest.mark.parametrize("case", CASES, ids=lambda f: f.__name__)
def test_a_result_changes_with_the_units_by_its_own_dimension(case, sizes):
    other = Units(sizes)
    for index, ((si, dimension), (found, _same)) in enumerate(zip(case(SI), case(other), strict=True)):
        assert found == pytest.approx(other(si, dimension), rel=1e-6), f"result {index} of {case.__name__}"


def test_no_public_function_is_left_out():
    """A new relation has to be added to a case above, or named as having no units."""
    here = Path(__file__).read_text(encoding="utf-8")
    called = {n.func.attr for n in ast.walk(ast.parse(here))
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    root = Path(engineering.__file__).parent
    public = {d.name for package in ("chamber_geometry", "heat_transfer", "injector", "nozzle_contour",
                                     "power_cycle", "turbomachinery")
              for file in (root / package).glob("*.py")
              for d in ast.parse(file.read_text(encoding="utf-8")).body
              if isinstance(d, ast.FunctionDef) and not d.name.startswith("_")}
    assert len(public) > 50
    assert public - called == WITHOUT_UNITS
