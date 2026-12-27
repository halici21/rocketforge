"""VAL-1: the concept chain beside NASA's model of the RL10A-3-3A. Report-only, Qt-free, never a verdict.

Four steps, kept apart (``docs/engineering/design/VAL1_RL10A33A_COMPARISON.md`` §4):

* **relations** -- each LIQ-8 to LIQ-10 and LIQ-16 relation on the report's own printed inputs, through the functions
  the program itself calls, so that no upstream error reaches a row;
* **contour** -- LIQ-9's local heat flux summed over the printed contour instead of the LIQ-14 wall;
* **channel** -- LIQ-15's cooling channel on the report's printed coolant and tubes, once with the tube heights of its
  figure and once with those heights scaled to its printed coolant volume;
* **record** -- LIQ-2 to LIQ-16 run as the page runs them on one set of stated inputs, and read from the record; then
  again with that channel.

One more row set puts LIQ-9's heat beside the five heats inferred from engine tests.

Nothing here raises for a missing provider: a step that cannot run says why in ``refused`` and gives nothing.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from rocketforge.comparison import CaseComparison, ObservedQuantity, compare, to_canonical
from rocketforge.comparison import rl10a33a_1997 as rl10
from rocketforge.core.constants import STANDARD_GRAVITY, UNIVERSAL_GAS_CONSTANT
from rocketforge.core.errors import InputError
from rocketforge.engine.concept import ConceptInputs, ConceptRecord
from rocketforge.engine.contour import ContourInputs
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.cooling_channel import ChannelInputs, ChannelRoute
from rocketforge.engine.envelope import EnvelopeInputs, NozzleShape
from rocketforge.engine.injector import LossMode
from rocketforge.engine.power import PowerInputs
from rocketforge.engine.requirement import (
    AmbientMode,
    ChamberPressureMode,
    ChamberPressurePreference,
    CyclePreference,
    DesignEnvironment,
    EngineRequirement,
    FeedArchitecture,
    MixtureRatioMode,
    MixtureRatioPreference,
    PropellantMode,
    PropellantPreference,
)
from rocketforge.engine.turbopump import TurbopumpInputs
from rocketforge.engineering.chamber_geometry import (
    combustion_pressure_ratio,
    conical_frustum_volume,
    converging_length,
)
from rocketforge.engineering.chamber_geometry.nozzle_length import bell_nozzle_length
from rocketforge.engineering.heat_transfer import (
    ChannelDepths,
    ChannelError,
    ChannelPass,
    ChannelResult,
    ChannelWall,
    CoolantError,
    FluidCoolant,
    HeatFluxError,
    HotGas,
    Throat,
    channel_passes,
    channel_width,
    coolant_equation,
    coolant_fluid,
    coolant_outlet,
    heat_flux,
    march_channel,
)
from rocketforge.engineering.heat_transfer import contour_heat as wall_heat
from rocketforge.engineering.nozzle_contour import (
    ConvergingWall,
    DivergingWall,
    bell_wall,
    converging_wall,
)
from rocketforge.engineering.power_cycle import (
    CompressionError,
    Demand,
    ExpansionError,
    LoopError,
    LoopTurbine,
    PumpBranch,
    PumpStage,
    chamber_enthalpy_gain,
    fluid_compression,
    fluid_expansion,
    solve_loop,
)
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio
from rocketforge.physics.fluids import FluidError, FluidProperty, FluidStateRequest

__all__ = ["PAIR", "ChainRefused", "Rl10Outcome", "chain_basis", "run_rl10_comparison", "stated_inputs"]

PAIR: Final = "sutton-o2-h2"
#: LIQ-2 asks for a burn time. No compared row reads it.
BURN_TIME: Final = 1.0
#: Exit wall angle of the parabola, degrees: NASA SP-8120 Fig. 5(b) (p. 15) read at area ratio 61 for a bell of
#: 74 %, to about 1 degree. Table E1's last two nodes and the exit at 46.3 in give 9 to 10.
EXIT_ANGLE: Final = 9.2
#: Mean conductivity of the tubes' type 347 steel, W/(m K). TM-107318 names the steel (p.119) and prints no value. This
#: is 347H at 400 degC as a supplier's data page prints it without a source (goodfellow.com, read 2026-12-17; 14 at 23).
STEEL_CONDUCTIVITY: Final = 20.0


def _si(value: float | None, unit: str) -> float:
    assert value is not None
    return to_canonical(value, unit)[0]


def _seen(values: Mapping[str, tuple[float, str]]) -> dict[str, ObservedQuantity]:
    return {key: ObservedQuantity(key, value, unit) for key, (value, unit) in values.items()}


@dataclass(frozen=True, slots=True)
class Rl10Outcome:
    """Each step's differences, or ``None`` where the step could not run."""

    relations: CaseComparison | None = None
    contour: CaseComparison | None = None
    record: CaseComparison | None = None
    test_heat: CaseComparison | None = None
    concept: ConceptRecord | None = None
    channel: CaseComparison | None = None          # LIQ-15, with the tube heights of Figure D1
    channel_volume: CaseComparison | None = None   # and with the printed coolant volume
    record_channel: CaseComparison | None = None
    concept_channel: ConceptRecord | None = None
    refused: tuple[str, ...] = ()


# =============================================================================
# the report's engine in SI (§5)
# =============================================================================

_F, _O = rl10.FUEL, rl10.OXIDISER


def _radius_ratio(node: float) -> float:
    """R/Rt of Table E1's node at this axial position."""
    return math.sqrt(dict(rl10.CONTOUR)[node])


def _shape() -> dict[str, float]:
    """The wall ahead of the throat, read from Table E1. Lengths in m, angles in rad."""
    throat = math.sqrt(_si(rl10.OVERALL["throat_area_in2"], "in^2") / math.pi)
    inch = 0.0254
    last, contraction = rl10.CONTOUR[0]
    converging = math.atan((_radius_ratio(-6.068) - 1.0) * throat / (6.068 * inch))
    chamber = math.sqrt(contraction) * throat
    cone = converging_length(chamber, throat, converging)
    cylinder = -last * inch - cone
    volume = math.pi * chamber ** 2 * cylinder + conical_frustum_volume(cone, chamber, throat)
    rise, run = (_radius_ratio(-2.018) - 1.0) * throat, 2.018 * inch
    return {
        "throat_radius": throat, "contraction_ratio": contraction, "converging_half_angle": converging,
        "cylinder_length": cylinder, "characteristic_length": volume / (math.pi * throat ** 2),
        "curvature_ratio": (run ** 2 + rise ** 2) / (2.0 * rise) / throat,
    }


def _efficiencies() -> tuple[float, float]:
    """The fuel pump's two stages as one, and the shaft's losses, from printed heads and torques."""
    one, two, lox = (rl10.PUMPS[k] for k in ("fuel_stage_1", "fuel_stage_2", "oxidiser"))
    fuel = (one.head + two.head) / (one.head / one.efficiency + two.head / two.efficiency)
    pumps = (one.torque + two.torque) * one.speed + lox.torque * lox.speed
    return fuel, pumps / (rl10.TURBINE["torque_lbf_in"] * rl10.TURBINE["speed_rpm"])


def head_coefficient(name: str) -> float:
    """psi = g0 H / u^2 of one impeller, at the point of Tables 2.2.1 and 2.3.1 (LIQ-16 §8)."""
    impeller = rl10.IMPELLERS[name]
    tip = impeller.speed * math.pi / 30.0 * _si(impeller.diameter, "in") / 2.0
    return STANDARD_GRAVITY * _si(impeller.head, "ft") / tip ** 2


def _turbopump() -> TurbopumpInputs:
    """Speeds and stages of Table 6.1.1, head coefficients and the turbine's diameter of section 2. No suction
    limit: the report prints none."""
    fuel = (head_coefficient("fuel_stage_1") + head_coefficient("fuel_stage_2")) / 2.0   # one diameter, two stages
    rpm = math.pi / 30.0
    return TurbopumpInputs(
        oxidiser_speed=rl10.PUMPS["oxidiser"].speed * rpm, oxidiser_stages=1.0,
        oxidiser_head_coefficient=head_coefficient("oxidiser"),
        oxidiser_inlet_temperature=_si(_O["pump_inlet"].total_temperature, "R"),
        fuel_speed=rl10.PUMPS["fuel_stage_1"].speed * rpm, fuel_stages=2.0, fuel_head_coefficient=fuel,
        fuel_inlet_temperature=_si(_F["pump_inlet"].total_temperature, "R"),
        turbine_speed=rl10.TURBINE["speed_rpm"] * rpm,
        turbine_diameter=_si(rl10.TURBINE["mean_diameter_in"], "in"))


def stated_inputs() -> tuple[EngineRequirement, dict[str, Any], ConceptInputs]:
    """Everything step C states: the requirement, the sizing-to-injector settings, the concept inputs (§5)."""
    from .chamber_geometry_service import GeometrySettings
    from .injector_service import BranchSettings
    from .propellant_trade_service import TradeSettings
    from rocketforge.engine.propellant_trade import PerformanceBasis

    top, shape = rl10.OVERALL, _shape()
    fuel_efficiency, mechanical = _efficiencies()
    psi = _si(1.0, "psia")
    chamber = top["chamber_pressure_psia"]
    requirement = EngineRequirement(
        thrust=_si(top["thrust_lbf"], "lb/s") * STANDARD_GRAVITY, burn_time=BURN_TIME,
        environment=DesignEnvironment(mode=AmbientMode.VACUUM),
        propellant=PropellantPreference(PropellantMode.EXPLICIT, PAIR),
        chamber_pressure=ChamberPressurePreference(ChamberPressureMode.TARGET, chamber * psi),
        mixture_ratio=MixtureRatioPreference(MixtureRatioMode.EXPLICIT, top["oxidiser_fuel_ratio"]),
        feed=FeedArchitecture.PUMP_FED, cycle=CyclePreference.EXPANDER)

    def branch(drop: float, density: float, line: float, jacket: float | None) -> BranchSettings:
        settings = BranchSettings(pressure_drop=drop * psi, discharge_coefficient=1.0,
                                  density=_si(density, "lb/ft^3"))
        for key in settings.loss_modes:
            settings.loss_modes[key] = LossMode.NOT_APPLICABLE
        for key, value in (("feed_line_loss", line), ("cooling_jacket_loss", jacket)):
            if value is not None:
                settings.loss_modes[key], settings.loss_values[key] = LossMode.STATED, value * psi
        return settings

    jacket_in, turbine_in = _F["jacket_inlet"], _F["turbine_inlet"]
    settings = {
        "trade": TradeSettings(performance_basis=PerformanceBasis.IDEAL_AREA_RATIO,
                               area_ratio=top["area_ratio"]),
        "geometry": GeometrySettings(
            characteristic_length=shape["characteristic_length"],
            contraction_ratio=shape["contraction_ratio"],
            converging_half_angle_deg=math.degrees(shape["converging_half_angle"])),
        "fuel": branch(rl10.TURBINE["exit_static_pressure_psia"] - chamber, _F["pump_inlet"].density,
                       _F["pump_discharge"].total_pressure - jacket_in.total_pressure,
                       jacket_in.total_pressure - turbine_in.total_pressure),
        "oxidiser": branch(_O["injector_plenum"].total_pressure - chamber, _O["pump_inlet"].density,
                           _O["pump_discharge"].total_pressure - _O["injector_plenum"].total_pressure,
                           None),
    }
    inputs = ConceptInputs(
        power=PowerInputs(
            oxidiser_inlet_pressure=_O["pump_inlet"].total_pressure * psi,
            fuel_inlet_pressure=_F["pump_inlet"].total_pressure * psi,
            oxidiser_pump_efficiency=rl10.PUMPS["oxidiser"].efficiency,
            fuel_pump_efficiency=fuel_efficiency, mechanical_efficiency=mechanical,
            turbine_efficiency=rl10.TURBINE["efficiency"]),
        cooling=CoolingInputs(
            wall_temperature=_si(rl10.JACKET["maximum_metal_temperature_r"], "R"),
            throat_curvature=shape["curvature_ratio"], cooled_area_ratio=top["area_ratio"],
            coolant="fuel", coolant_share=1.0,
            inlet_temperature=_si(jacket_in.total_temperature, "R"),
            inlet_pressure=jacket_in.total_pressure * psi),
        envelope=EnvelopeInputs(shape=NozzleShape.BELL, bell_fraction=(
            rl10.NOZZLE["length_in"] * 0.0254
            / bell_nozzle_length(shape["throat_radius"], top["area_ratio"], 1.0))),
        contour=ContourInputs(
            upstream_radius=shape["curvature_ratio"], downstream_radius=0.0,
            initial_angle=math.radians(rl10.NOZZLE["initial_angle_deg"]),
            exit_angle=math.radians(EXIT_ANGLE)),
        turbopump=_turbopump())
    return requirement, settings, inputs


def _walls(inputs: ConceptInputs) -> tuple[ConvergingWall, DivergingWall]:
    """The LIQ-14 wall of step C's inputs on the printed throat."""
    shape, contour = _shape(), inputs.contour
    throat, contraction = shape["throat_radius"], shape["contraction_ratio"]
    ahead = converging_wall(throat, shape["characteristic_length"] * math.pi * throat ** 2, contraction,
                            shape["converging_half_angle"], contour.upstream_radius)
    return ahead, bell_wall(throat, rl10.OVERALL["area_ratio"], inputs.envelope.bell_fraction,
                            contour.downstream_radius, contour.initial_angle, contour.exit_angle)


def tube_channel(scale: float = 1.0) -> ChannelInputs:
    """The jacket's tubes as a LIQ-15 channel; ``scale`` multiplies every height (LIQ-15 §8).

    A tube has the width its neighbours leave it, so two tube walls make one rib.
    """
    inch, tubes = 0.0254, rl10.TUBES
    _ahead, behind = _walls(stated_inputs()[2])

    def depth(name: str) -> float:
        return scale * (tubes[f"{name}_height_in"] - 2.0 * tubes["wall_in"]) * inch

    return ChannelInputs(
        route=ChannelRoute.PASS_AND_A_HALF,
        inlet_area_ratio=(behind.radius(tubes["inlet_in"] * inch) / behind.throat_radius) ** 2,
        channels=float(tubes["around_throat"]), rib=2.0 * tubes["wall_in"] * inch,
        chamber_depth=depth("chamber"), throat_depth=depth("throat"), end_depth=depth("exit"),
        wall_thickness=tubes["wall_in"] * inch, wall_conductivity=STEEL_CONDUCTIVITY,
        roughness=tubes["roughness_in"] * inch)


def _laid(channel: ChannelInputs, inputs: ConceptInputs) -> tuple[tuple[ChannelPass, ...], ChannelWall]:
    ahead, behind = _walls(inputs)
    return (channel_passes(
        ahead, behind, route=channel.route, channels=int(channel.channels),
        depths=ChannelDepths(channel.chamber_depth, channel.throat_depth, channel.end_depth),
        cooled_area_ratio=inputs.cooling.cooled_area_ratio, inlet_area_ratio=channel.inlet_area_ratio),
        ChannelWall(channel.rib, channel.wall_thickness, channel.wall_conductivity, channel.roughness))


def coolant_volume(channel: ChannelInputs, inputs: ConceptInputs) -> float:
    """m^3 inside every channel, over the wall's length."""
    passes, wall = _laid(channel, inputs)
    throat, total = _shape()["throat_radius"], 0.0
    for passage in passes:
        for cell in passage.cells:
            radius = throat * math.sqrt(cell.area_ratio)
            length = cell.area / (2.0 * math.pi * radius)
            total += (passage.channels * length * cell.depth
                      * channel_width(radius, cell.channels_around, wall))
    return total


# =============================================================================
# A. each relation on the report's own inputs
# =============================================================================

def _torque(power: float, rpm: float) -> float:
    return power / (rpm * math.pi / 30.0)


def _pump_torques() -> dict[str, tuple[float, str]]:
    """LIQ-8's pump work, at the density and flow of each pump's own inlet."""
    ends = {"fuel_stage_1": (_F["pump_inlet"], _F["interstage"]),
            "fuel_stage_2": (_F["interstage"], _F["pump_discharge"]),
            "oxidiser": (_O["pump_inlet"], _O["pump_discharge"])}
    out = {}
    for name, (inlet, exit_) in ends.items():
        pump = PumpBranch(_si(inlet.flow, "lb/s"),
                          _si(exit_.total_pressure, "psia") - _si(inlet.total_pressure, "psia"),
                          _si(inlet.density, "lb/ft^3"), rl10.PUMPS[name].efficiency)
        out[f"pump_torque:{name}"] = (
            _torque(pump.chamber_flow * pump.specific_work, rl10.PUMPS[name].speed), "N*m")
    return out


#: Each pump stage's inlet and exit station, and its propellant.
_STAGES: Final = {"fuel_stage_1": ("pump_inlet", "interstage", "LH2"),
                  "fuel_stage_2": ("interstage", "pump_discharge", "LH2"),
                  "oxidiser": ("pump_inlet", "pump_discharge", "LOX")}


def _pump_rows(provider: Any) -> dict[str, tuple[float, str]]:
    """LIQ-16's real propellant through each stage, from that stage's printed inlet to its printed exit pressure."""
    out = {}
    for name, (inlet, exit_, propellant) in _STAGES.items():
        stations = _F if propellant == "LH2" else _O
        start, end = stations[inlet], stations[exit_]
        found = fluid_compression(
            provider, coolant_fluid(propellant), inlet_temperature=_si(start.total_temperature, "R"),
            inlet_pressure=_si(start.total_pressure, "psia"), discharge_pressure=_si(end.total_pressure, "psia"),
            efficiency=rl10.PUMPS[name].efficiency)
        out[f"pump_head:{name}"] = (found.isentropic_work / STANDARD_GRAVITY, "m")
        out[f"pump_work:{name}"] = (found.specific_work, "J/kg")
        out[f"pump_exit_temperature:{name}"] = (found.discharge_temperature, "K")
    return out


def _fluid_rows(provider: Any, hydrogen: Any) -> dict[str, tuple[float, str]]:
    """The turbine, the jacket and the loop: everything that needs hydrogen properties."""
    jacket_in, jacket_out, turbine_in = _F["jacket_inlet"], _F["jacket_exit"], _F["turbine_inlet"]
    temperature, pressure = _si(turbine_in.total_temperature, "R"), _si(turbine_in.total_pressure, "psia")
    exit_pressure = _si(rl10.TURBINE["exit_static_pressure_psia"], "psia")
    flow, efficiency = _si(turbine_in.flow, "lb/s"), rl10.TURBINE["efficiency"]
    gas = fluid_expansion(provider, hydrogen, inlet_temperature=temperature, inlet_pressure=pressure,
                          exit_pressure=exit_pressure, efficiency=efficiency)
    outlet = coolant_outlet(provider, hydrogen,
                            inlet_temperature=_si(jacket_in.total_temperature, "R"),
                            inlet_pressure=_si(jacket_in.total_pressure, "psia"),
                            outlet_pressure=_si(jacket_out.total_pressure, "psia"),
                            heat_per_mass=_si(rl10.JACKET["heat_btu_per_s"], "Btu/s")
                            / _si(jacket_in.flow, "lb/s"))
    state = provider.evaluate(FluidStateRequest(
        fluid=hydrogen, temperature=temperature, pressure=pressure,
        properties=(FluidProperty.SPECIFIC_HEAT_CP,))).value
    cp = state.values[FluidProperty.SPECIFIC_HEAT_CP]
    gamma = cp / (cp - UNIVERSAL_GAS_CONSTANT / hydrogen.molar_mass)

    # the loop: the fuel pump reaches the turbine inlet plus the printed losses between them
    fuel_efficiency, mechanical = _efficiencies()
    losses = _si(_F["pump_discharge"].total_pressure, "psia") - pressure
    fuel = PumpStage(_si(_F["pump_inlet"].flow, "lb/s"), _si(_F["pump_inlet"].density, "lb/ft^3"),
                     fuel_efficiency, _si(_F["pump_inlet"].total_pressure, "psia"),
                     (Demand(losses, 1.0),))
    oxidiser = PumpStage(_si(_O["pump_inlet"].flow, "lb/s"), _si(_O["pump_inlet"].density, "lb/ft^3"),
                         rl10.PUMPS["oxidiser"].efficiency, _si(_O["pump_inlet"].total_pressure, "psia"),
                         (Demand(_si(_O["pump_discharge"].total_pressure, "psia")),))
    closed = solve_loop((LoopTurbine(flow, temperature, cp, gamma, efficiency, exit_pressure),),
                        ((fuel, oxidiser),), mechanical)
    return {
        "turbine_specific_work": (gas.specific_work, "J/kg"),
        "turbine_exit_temperature": (gas.exit_temperature, "K"),
        "turbine_torque": (_torque(flow * gas.specific_work, rl10.TURBINE["speed_rpm"]), "N*m"),
        "jacket_exit_temperature": (outlet.temperature, "K"),
        "turbine_inlet_pressure": (closed[0], "Pa"),
        "pump_discharge_pressure:fuel": (fuel.discharge(closed), "Pa"),
    }


# =============================================================================
# the program's own chain, and the jacket heat on the printed throat
# =============================================================================

def chain_basis(requirement: EngineRequirement, settings: Mapping[str, Any], pair: str = PAIR) -> Any:
    """LIQ-2 to LIQ-6, as the pages run them. Raises ``ChainRefused`` with the first reason."""
    from . import chamber_geometry_service as geometry
    from . import chamber_sizing_service as sizing
    from . import engine_concept_service as concept
    from . import injector_service as injector
    from . import propellant_trade_service as trade

    def need(value: Any, issues: Any) -> Any:
        if value is None:
            raise ChainRefused("; ".join(i.message for i in issues) or "no result")
        return value

    definition = need(*trade.build_definition(requirement, settings["trade"]))
    candidate = trade.evaluate_candidate(definition, pair)
    if not candidate.metrics:
        raise ChainRefused(candidate.message or "the chamber has no solution")
    traded = trade.assemble_result(definition, (candidate,)).with_selection(pair)
    point = need(*sizing.operating_point(traded, stale=False))
    sized = sizing.solve_sizing(need(*sizing.build_definition(point, sizing.SizingSettings())))
    if not sized.ok:
        raise ChainRefused(sized.message)
    shaped = geometry.solve_geometry(need(*geometry.build_definition(
        need(*geometry.throat_basis(sized, False)), settings["geometry"])))
    injected = injector.solve_injector(need(*injector.build_definition(
        need(*injector.flow_basis(sized, False)), settings["oxidiser"], settings["fuel"])))
    return need(*concept.resolve_basis(traded, sized, False, shaped, False, injected, False, None, False))


class ChainRefused(ValueError):
    """The chain stopped before a record."""


def printed_enthalpy_gain() -> float:
    """J per kg of chamber flow, storage to injector, from the report's own heat and torques (LIQ-13 §3.1)."""
    def power(torque: float, rpm: float) -> float:
        return _si(torque, "lbf*in") * rpm * math.pi / 30.0

    shaft = (sum(power(pump.torque, pump.speed) for pump in rl10.PUMPS.values())
             - power(rl10.TURBINE["torque_lbf_in"], rl10.TURBINE["speed_rpm"]))
    flow = _F["injector_plenum"].flow + _O["injector_plenum"].flow
    return chamber_enthalpy_gain(_si(rl10.JACKET["heat_btu_per_s"], "Btu/s"), shaft, _si(flow, "lb/s"))


def _injected_rows(basis: Any, gas: HotGas) -> dict[str, tuple[float, str]]:
    """LIQ-13's chamber with the printed energy, and its pressure loss from the printed injector face."""
    from .thermochemistry_provider import chamber_provider
    from .thermochemistry_service import ChamberCase, build_request

    point = basis.sizing.definition.point
    heated = chamber_provider().rocket_expansion(
        build_request(ChamberCase(
            fuel=point.fuel, oxidiser=point.oxidiser, oxidiser_fuel_ratio=point.oxidiser_fuel_ratio,
            chamber_pressure=point.chamber_pressure, fuel_temperature=point.fuel_temperature,
            oxidiser_temperature=point.oxidiser_temperature)),
        area_ratio=rl10.OVERALL["area_ratio"], frozen=False, enthalpy_gain=printed_enthalpy_gain())
    if heated is None:
        raise ChainRefused("the heated chamber has no solution")
    face = _si(rl10.OVERALL["chamber_pressure_psia"], "psia")
    return {
        "chamber_temperature": (heated.chamber_temperature, "K"),
        "characteristic_velocity": (heated.characteristic_velocity, "m/s"),
        "nozzle_stagnation_pressure": (
            face * combustion_pressure_ratio(gas.gamma, _shape()["contraction_ratio"]), "Pa"),
    }


def _jacket_heat(gas: HotGas, inputs: ConceptInputs) -> float:
    """LIQ-9's heat over the LIQ-14 wall, on the printed throat."""
    cooling, (ahead, behind) = inputs.cooling, _walls(inputs)
    assert cooling.wall_temperature and cooling.throat_curvature
    radius = ahead.throat_radius
    return wall_heat(gas, Throat(2.0 * radius, cooling.throat_curvature * radius), cooling.wall_temperature,
                     contraction_ratio=ahead.contraction_ratio, cylinder_area=ahead.cylinder_area,
                     converging=ahead.stations(), diverging=behind.stations(cooling.cooled_area_ratio)).total


def _channel_run(provider: Any, hydrogen: Any, gas: HotGas, inputs: ConceptInputs, channel: ChannelInputs
                 ) -> ChannelResult:
    """LIQ-15 on the printed coolant, the printed throat and LIQ-3's gas."""
    passes, wall = _laid(channel, inputs)
    inlet, radius = _F["jacket_inlet"], _shape()["throat_radius"]
    assert inputs.cooling.throat_curvature is not None
    return march_channel(
        gas, Throat(2.0 * radius, inputs.cooling.throat_curvature * radius), passes, wall,
        FluidCoolant(provider, hydrogen), coolant_flow=_si(inlet.flow, "lb/s"),
        inlet_temperature=_si(inlet.total_temperature, "R"), inlet_pressure=_si(inlet.total_pressure, "psia"),
        equation=coolant_equation("LH2"))


def _channel_rows(found: ChannelResult) -> dict[str, tuple[float, str]]:
    return {"jacket_heat": (found.heat, "W"), "jacket_pressure_drop": (found.pressure_loss, "Pa"),
            "maximum_wall_temperature": (max(s.gas_wall for s in found.stations), "K")}


def contour_heat(gas: HotGas, throat: Throat, wall_temperature: float,
                 nodes: tuple[tuple[float, float], ...]) -> float:
    """The same local flux over frustums between ``(x [m], A/At)`` nodes, each flux the mean of its ends."""
    perfect, radius = PerfectGas(gas.gamma), throat.diameter / 2.0

    def flux(x: float, ratio: float) -> float:
        mach = 1.0 if ratio == 1.0 else mach_from_area_ratio(
            ratio, perfect, FlowBranch.SUBSONIC if x < 0.0 else FlowBranch.SUPERSONIC).value
        return heat_flux(mach, gas, throat, wall_temperature)

    total = 0.0
    for (x_a, ratio_a), (x_b, ratio_b) in zip(nodes, nodes[1:]):
        r_a, r_b = radius * math.sqrt(ratio_a), radius * math.sqrt(ratio_b)
        area = math.pi * (r_a + r_b) * math.hypot(x_b - x_a, r_b - r_a)
        total += area * 0.5 * (flux(x_a, ratio_a) + flux(x_b, ratio_b))
    return total


def _printed_nodes() -> tuple[tuple[float, float], ...]:
    """Table E1 in m, with the throat added. The jacket beyond its last node, A/At 56.1 to 61, is left out."""
    return tuple(sorted([(x * 0.0254, ratio) for x, ratio in rl10.CONTOUR] + [(0.0, 1.0)]))


def _recorded(record: ConceptRecord) -> dict[str, ObservedQuantity]:
    """Step C's values: whatever the record knows, under the report's keys."""
    rows = {"chamber_temperature": "requirement.chamber_temperature",
            "characteristic_velocity": "chamber.characteristic_velocity",
            "vacuum_specific_impulse": "chamber.effective_exhaust_velocity",
            "fuel_flow": "chamber.fuel_mass_flow", "oxidiser_flow": "chamber.oxidiser_mass_flow",
            "throat_area": "chamber.throat_area", "jacket_heat": "cooling.heat_load",
            "jacket_exit_temperature": "cooling.coolant_outlet_temperature",
            "turbine_exit_temperature": "cycle.turbine_exit_temperature",
            "turbine_flow": "cycle.turbine_flow",
            "jacket_pressure_drop": "channel.pressure_loss",
            "maximum_wall_temperature": "channel.highest_gas_wall",
            "pump_head:oxidiser": "turbopump.isentropic_head.oxidiser",
            "pump_exit_temperature:oxidiser": "turbopump.discharge_temperature.oxidiser",
            "pump_exit_temperature:fuel_stage_2": "turbopump.discharge_temperature.fuel",
            "pump_torque:oxidiser": "turbopump.pump_torque.oxidiser",
            "turbine_torque": "turbopump.turbine_torque"}
    units = {"m²": "m^2", "N·m": "N*m"}
    found = {}
    for key, row_id in rows.items():
        row = record.row(row_id)
        if row is not None and row.value is not None:
            found[key] = (row.value, units.get(row.unit, row.unit))
    power, flow = record.row("cycle.turbine_power"), record.row("cycle.turbine_flow")
    if power is not None and flow is not None and power.value and flow.value:
        found["turbine_specific_work"] = (power.value / flow.value, "J/kg")
    return _seen(found)


# =============================================================================
# the run
# =============================================================================

def run_rl10_comparison(*, fluids: Any = None,
                        basis_for: Callable[[EngineRequirement, Mapping[str, Any]], Any] | None = None
                        ) -> Rl10Outcome:
    """Every step that can run. ``fluids`` (a property provider) and ``basis_for`` can be injected for tests."""
    from dataclasses import replace

    from . import engine_concept_service as concept
    from . import fluid_property_provider as gateway
    from .engine_cooling_service import hot_gas

    refused: list[str] = []
    relations = _pump_torques()
    if fluids is None and gateway.availability().is_usable:
        fluids = gateway.property_provider()
    if fluids is None:
        refused.append(f"turbine, jacket and loop: {gateway.availability().detail}")
    else:
        try:
            relations |= _fluid_rows(fluids, coolant_fluid("LH2"))
        except (ExpansionError, CoolantError, LoopError, FluidError, InputError) as error:
            refused.append(f"turbine, jacket and loop: {error}")
        try:
            relations |= _pump_rows(fluids)
        except (CompressionError, FluidError, InputError) as error:
            refused.append(f"pumps of the real propellant: {error}")

    requirement, settings, inputs = stated_inputs()
    solve = basis_for or chain_basis
    record = contour = heated = None
    channels: list[CaseComparison | None] = [None, None]
    heats: dict[str, tuple[float, str]] = {}
    try:
        basis = solve(requirement, settings)
        gas, why = hot_gas(basis)
        if gas is None:
            raise ChainRefused(why)
        relations["jacket_heat"] = (_jacket_heat(gas, inputs), "W")
        relations |= _injected_rows(basis, gas)
        radius = _shape()["throat_radius"]
        contour = compare(rl10.RL10A33A_1997, _seen({"jacket_heat": (contour_heat(
            gas, Throat(2.0 * radius, inputs.cooling.throat_curvature * radius),
            inputs.cooling.wall_temperature, _printed_nodes()), "W")}))
        record = concept.record_concept(basis, inputs)
        tubes = tube_channel()
        heated = concept.record_concept(basis, replace(inputs, channel=tubes))
        if fluids is not None:
            printed = rl10.TUBES["coolant_volume_in3"] * 0.0254 ** 3
            for i, scale in enumerate((1.0, printed / coolant_volume(tubes, inputs))):
                try:
                    channels[i] = compare(rl10.RL10A33A_1997, _seen(_channel_rows(_channel_run(
                        fluids, coolant_fluid("LH2"), gas, inputs, tube_channel(scale)))))
                except (ChannelError, FluidError, InputError) as error:
                    refused.append(f"cooling channel, heights times {scale:.3g}: {error}")
        for ratio in rl10.TEST_MIXTURE_RATIOS:
            point = replace(requirement, mixture_ratio=MixtureRatioPreference(MixtureRatioMode.EXPLICIT, ratio))
            gas, why = hot_gas(solve(point, settings))
            if gas is None:
                raise ChainRefused(why)
            heats[rl10.heat_key(ratio)] = (_jacket_heat(gas, inputs), "W")
    except (ChainRefused, HeatFluxError) as error:
        refused.append(f"chamber chain: {error}")
    return Rl10Outcome(
        relations=compare(rl10.RL10A33A_1997, _seen(relations)), contour=contour,
        record=None if record is None else compare(rl10.RL10A33A_1997, _recorded(record)),
        test_heat=compare(rl10.RL10A33A_TEST_HEAT, _seen(heats)) if heats else None,
        concept=record, channel=channels[0], channel_volume=channels[1],
        record_channel=None if heated is None else compare(rl10.RL10A33A_1997, _recorded(heated)),
        concept_channel=heated, refused=tuple(refused))
