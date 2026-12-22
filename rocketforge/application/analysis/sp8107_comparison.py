"""VAL-3: the concept chain beside the F-1 and the 1973 SSME of NASA SP-8107. Report-only, Qt-free, never a verdict.

Five steps, kept apart (``docs/engineering/design/VAL3_F1_SSME_COMPARISON.md`` §4):

* **pumps** -- LIQ-8's constant-density pump on the printed density, pressures, flow and efficiency;
* **real pumps** -- LIQ-16's real propellant between the same pressures;
* **drive** -- the program's equilibrium gas at the printed turbine inlet, its expansion, and what it must carry:
  LIQ-8's balance for the F-1, LIQ-10's two-shaft loop for the SSME;
* **real loop** -- the SSME's loop again, each pump with the density that gives its real head;
* **record** -- LIQ-2 to LIQ-10 run as the page runs them on one set of stated inputs, and read from the record.

The print gives the drive gas's temperature and not its O/F. The O/F used is the one at which the program's own gas has
that temperature, so it is an inference and is returned as one (:attr:`EngineOutcome.drive_ratios`).

Nothing here raises for a missing provider: a step that cannot run says why in ``refused`` and gives nothing.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final, NamedTuple

from rocketforge.comparison import CaseComparison, ObservedQuantity, ReferenceCase, compare, to_canonical
from rocketforge.comparison import sp8107_1974 as sp8107
from rocketforge.core.constants import STANDARD_GRAVITY
from rocketforge.core.errors import InputError
from rocketforge.core.numerics.roots import brent
from rocketforge.engine.concept import ConceptInputs, ConceptRecord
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
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle import (
    BalanceError,
    CompressionError,
    Demand,
    LoopError,
    LoopTurbine,
    PumpBranch,
    PumpStage,
    TurbineGas,
    close_balance,
    fluid_compression,
    mixed_enthalpy_gain,
    pump_head,
    solve_loop,
    turbine_expansion,
)
from rocketforge.physics.fluids import FluidError, FluidProperty, FluidStateRequest

from .rl10_comparison import ChainRefused, chain_basis

__all__ = ["DriveGasState", "EngineOutcome", "run_f1_comparison", "run_ssme_comparison", "stated_inputs"]

#: engine -> (catalogue pair, oxidiser key, fuel key).
_PROPELLANTS: Final = {"f1": ("sutton-o2-rp1", "LOX", "RP-1"), "ssme": ("sutton-o2-h2", "LOX", "LH2")}
_CASES: Final[Mapping[str, ReferenceCase]] = {"f1": sp8107.F1_1974, "ssme": sp8107.SSME_1973}
#: LIQ-2 asks for a burn time and LIQ-5 for a chamber shape. Neither is printed, and no compared row reads them.
BURN_TIME: Final = 1.0
SHAPE: Final = {"characteristic_length": 2.0, "contraction_ratio": 3.0, "converging_half_angle_deg": 30.0}
#: Where the drive gas's O/F is searched. The temperature rises with the O/F over all of it, and the provider converges.
DRIVE_RATIOS: Final = {"f1": (0.05, 2.0), "ssme": (0.3, 2.0)}
#: Where a pump's inlet temperature is searched, K. Density falls with temperature over all of it.
_INLET_RANGE: Final = {"LOX": (60.0, 120.0), "LH2": (14.5, 30.0)}


class DriveGasState(NamedTuple):
    """The drive gas at a turbine inlet."""

    ratio: float                           # O/F by mass, inferred
    temperature: float                     # K, the printed one
    cp: float                              # J/(kg K), frozen
    gamma: float                           # frozen


@dataclass(frozen=True, slots=True)
class EngineOutcome:
    """Each step's differences, or ``None`` where the step could not run."""

    pumps: CaseComparison | None = None
    real_pumps: CaseComparison | None = None
    drive: CaseComparison | None = None
    real_loop: CaseComparison | None = None        # the SSME's alone
    record: CaseComparison | None = None
    concept: ConceptRecord | None = None
    drive_ratios: Mapping[str, float] = field(default_factory=dict)
    refused: tuple[str, ...] = ()


def _si(value: float, unit: str) -> float:
    return to_canonical(value, unit)[0]


def _compared(engine: str, values: Mapping[str, tuple[float, str]]) -> CaseComparison | None:
    return None if not values else compare(_CASES[engine], {
        key: ObservedQuantity(key, value, unit) for key, (value, unit) in values.items()})


# =============================================================================
# pumps (§4.1)
# =============================================================================

def _branch(pump: sp8107.Pump, flow: float | None = None) -> PumpBranch:
    return PumpBranch(_si(pump.flow, "lb/s") if flow is None else flow,
                      _si(pump.discharge_pressure - pump.inlet_pressure, "psia"), _si(pump.density, "lb/ft^3"),
                      pump.efficiency)


def _power_key(name: str) -> str:
    """The SSME prints one power for the two oxidiser stages."""
    return "pump_power:oxidiser" if name.startswith("oxidiser") else f"pump_power:{name}"


def _pump_rows(engine: str, works: Mapping[str, tuple[float, float]]) -> dict[str, tuple[float, str]]:
    """Heads and powers from ``{pump: (head [m], shaft work [J/kg])}``."""
    out: dict[str, tuple[float, str]] = {}
    for name, (head, work) in works.items():
        out[f"pump_head:{name}"] = (head, "m")
        key = _power_key(name)
        out[key] = (out.get(key, (0.0, "W"))[0] + _si(sp8107.PUMPS[engine][name].flow, "lb/s") * work, "W")
    return out


def _constant_density(engine: str) -> dict[str, tuple[float, str]]:
    works = {}
    for name, pump in sp8107.PUMPS[engine].items():
        branch = _branch(pump)
        works[name] = (pump_head(branch.pressure_rise, branch.density), branch.specific_work)
    return _pump_rows(engine, works)


def inlet_temperature(provider: Any, propellant: str, density: float, pressure: float) -> float:
    """K at which the propellant has this density [kg/m^3]. The tables print the density alone."""
    fluid = coolant_fluid(propellant)
    assert fluid is not None

    def miss(temperature: float) -> float:
        state = provider.evaluate(FluidStateRequest(
            fluid=fluid, temperature=temperature, pressure=pressure, properties=(FluidProperty.DENSITY,))).value
        if state is None:
            raise CompressionError(f"no {propellant} density at {temperature:,.2f} K")
        return state.values[FluidProperty.DENSITY] - density

    return brent(miss, *_INLET_RANGE[propellant], xtol=1.0e-9, rtol=1.0e-12, max_iter=200)[0]


def _real_propellant(engine: str, provider: Any) -> tuple[dict[str, tuple[float, str]], list[str]]:
    _pair, *keys = _PROPELLANTS[engine]
    works, refused = {}, []
    for name, pump in sp8107.PUMPS[engine].items():
        propellant = keys[0] if name.startswith("oxidiser") else keys[1]
        fluid = coolant_fluid(propellant)
        if fluid is None:
            refused.append(f"{name} pump of the real propellant: {propellant} has no fluid model")
            continue
        inlet = _si(pump.inlet_pressure, "psia")
        try:
            found = fluid_compression(
                provider, fluid, inlet_pressure=inlet, discharge_pressure=_si(pump.discharge_pressure, "psia"),
                inlet_temperature=inlet_temperature(provider, propellant, _si(pump.density, "lb/ft^3"), inlet),
                efficiency=pump.efficiency)
        except (CompressionError, FluidError, InputError) as error:
            refused.append(f"{name} pump of the real propellant: {error}")
            continue
        works[name] = (found.isentropic_work / STANDARD_GRAVITY, found.specific_work)
    return _pump_rows(engine, works), refused


# =============================================================================
# the drive gas (§4.2)
# =============================================================================

def equilibrium(engine: str, ratio: float, pressure: float, gain: float) -> tuple[float, float, float]:
    """``(T [K], frozen cp, frozen gamma)`` from the gateway LIQ-8 and LIQ-10 use, with propellants as stored."""
    from .thermochemistry_provider import propellant_named
    from .thermochemistry_service import ChamberCase, solve_case

    _pair, oxidiser, fuel = _PROPELLANTS[engine]
    stored = {key: propellant_named(key) for key in (oxidiser, fuel)}
    if any(option is None for option in stored.values()):
        raise ChainRefused(f"{oxidiser} or {fuel} is not in this build's propellant catalogue")
    outcome = solve_case(ChamberCase(
        fuel=fuel, oxidiser=oxidiser, oxidiser_fuel_ratio=ratio, chamber_pressure=pressure,
        fuel_temperature=stored[fuel].reference_temperature,
        oxidiser_temperature=stored[oxidiser].reference_temperature), enthalpy_gain=gain)
    gas = outcome.state
    if gas is None or gas.cp_frozen is None or gas.gamma_frozen is None:
        raise ChainRefused(f"drive gas at O/F {ratio:.4g}: {outcome.message or outcome.status_label}")
    return float(gas.temperature), float(gas.cp_frozen), float(gas.gamma_frozen)


Burner = Callable[[str, float, float, float], tuple[float, float, float]]


def _pump_work(engine: str) -> tuple[float, float]:
    """J per kg of oxidiser and of fuel between the tank and the burner: every stage each passes."""
    pumps = sp8107.PUMPS[engine]
    return (math.fsum(_branch(p).specific_work for name, p in pumps.items() if name.startswith("oxidiser")),
            _branch(pumps["fuel"]).specific_work)


def drive_gas(engine: str, turbine: sp8107.Turbine, burner: Burner) -> DriveGasState:
    """The gas whose temperature is the printed one, pump work included."""
    target = (turbine.inlet_temperature + 459.67) / 1.8
    pressure, (oxidiser, fuel) = _si(turbine.inlet_pressure, "psia"), _pump_work(engine)

    def at(ratio: float) -> tuple[float, float, float]:
        return burner(engine, ratio, pressure, mixed_enthalpy_gain(((ratio, oxidiser), (1.0, fuel))))

    ratio, _report = brent(lambda r: at(r)[0] - target, *DRIVE_RATIOS[engine], xtol=1.0e-7, rtol=1.0e-9, max_iter=100)
    _found, cp, gamma = at(ratio)
    return DriveGasState(ratio, target, cp, gamma)


def _expanded(turbine: sp8107.Turbine, gas: DriveGasState) -> TurbineGas:
    return TurbineGas(gas.temperature, gas.cp, gas.gamma, _si(turbine.inlet_pressure, "psia"),
                      turbine.pressure_ratio, turbine.efficiency)


def _drive_split(turbine: sp8107.Turbine, gas: DriveGasState) -> tuple[float, float]:
    """kg/s of oxidiser and of fuel in the printed turbine flow."""
    flow = _si(turbine.flow, "lb/s")
    return flow * gas.ratio / (1.0 + gas.ratio), flow / (1.0 + gas.ratio)


def _f1_mechanical() -> float:
    pumps = sp8107.PUMPS["f1"]
    return (pumps["oxidiser"].power + pumps["fuel"].power) / sp8107.TURBINES["f1"]["both"].power


def _f1_drive(gases: Mapping[str, DriveGasState]) -> dict[str, tuple[float, str]]:
    """The turbine's power at the printed flow, and the flow at which LIQ-8's balance closes."""
    turbine, pumps = sp8107.TURBINES["f1"]["both"], sp8107.PUMPS["f1"]
    gas, expanded = gases["both"], _expanded(turbine, gases["both"])
    oxidiser, fuel = _drive_split(turbine, gas)
    balance = close_balance(_branch(pumps["oxidiser"], _si(pumps["oxidiser"].flow, "lb/s") - oxidiser),
                            _branch(pumps["fuel"], _si(pumps["fuel"].flow, "lb/s") - fuel),
                            gas.ratio, expanded, _f1_mechanical())
    return {"turbine_power": (_si(turbine.flow, "lb/s") * turbine_expansion(expanded)[0], "W"),
            "turbine_flow": (balance.drive_flow, "kg/s")}


def _ssme_drive(gases: Mapping[str, DriveGasState]) -> dict[str, tuple[float, str]]:
    turbines = sp8107.TURBINES["ssme"]
    powers = {name: _si(t.flow, "lb/s") * turbine_expansion(_expanded(t, gases[name]))[0]
              for name, t in turbines.items()}
    burnt = math.fsum(_drive_split(t, gases[name])[0] for name, t in turbines.items())
    return {**{f"turbine_power:{name}": (power, "W") for name, power in powers.items()},
            "turbine_power": (math.fsum(powers.values()), "W"), "preburner_oxidiser_flow": (burnt, "kg/s")}


def _ssme_loop(gases: Mapping[str, DriveGasState], heads: Mapping[str, float] | None = None
               ) -> dict[str, tuple[float, str]]:
    """LIQ-10's loop with both shafts (§4.3).

    ``heads`` [m] are the real propellant's between the printed pressures; each pump then has the constant density
    that gives its head, Δp/(g0 H), in place of the printed one.
    """
    turbines, pumps = sp8107.TURBINES["ssme"], sp8107.PUMPS["ssme"]
    order = ("fuel", "oxidiser")

    def feeds(pump: sp8107.Pump) -> tuple[Demand, ...]:
        """Each preburner's pressure plus the printed loss from this pump to it."""
        return tuple(Demand(_si(pump.discharge_pressure - turbines[name].inlet_pressure, "psia"), 1.0, i)
                     for i, name in enumerate(order))

    def stage(name: str, demands: tuple[Demand, ...]) -> PumpStage:
        pump = pumps[name]
        density = _si(pump.density, "lb/ft^3") if heads is None else (
            _branch(pump).pressure_rise / (STANDARD_GRAVITY * heads[name]))
        return PumpStage(_si(pump.flow, "lb/s"), density, pump.efficiency,
                         _si(pump.inlet_pressure, "psia"), demands)

    machines = tuple(LoopTurbine(
        _si(turbines[name].flow, "lb/s"), gases[name].temperature, gases[name].cp, gases[name].gamma,
        turbines[name].efficiency, _si(turbines[name].inlet_pressure / turbines[name].pressure_ratio, "psia"))
        for name in order)
    fuel = stage("fuel", feeds(pumps["fuel"]))
    first = stage("oxidiser", (Demand(_si(pumps["oxidiser"].discharge_pressure, "psia")),))
    second = stage("oxidiser_second_stage", feeds(pumps["oxidiser_second_stage"]))
    closed = solve_loop(machines, ((fuel,), (first, second)), 1.0)
    return {**{f"turbine_inlet_pressure:{name}": (closed[i], "Pa") for i, name in enumerate(order)},
            "pump_discharge_pressure:fuel": (fuel.discharge(closed), "Pa"),
            "pump_discharge_pressure:oxidiser_second_stage": (second.discharge(closed), "Pa")}


# =============================================================================
# the record (§4.4, §5)
# =============================================================================

def stated_inputs(engine: str, gases: Mapping[str, DriveGasState], hydrogen_inlet: float | None = None
                  ) -> tuple[EngineRequirement, dict[str, Any], ConceptInputs]:
    """Everything the record's step states: the requirement, the sizing-to-injector settings, the power inputs.

    ``hydrogen_inlet`` [K] makes the SSME's hydrogen pump the real propellant's (T2). Its stages are not stated: the
    printed efficiency is the whole pump's.
    """
    from .chamber_geometry_service import GeometrySettings
    from .injector_service import BranchSettings
    from .propellant_trade_service import TradeSettings
    from rocketforge.engine.propellant_trade import PerformanceBasis

    chamber, pumps, turbines = sp8107.CHAMBER[engine], sp8107.PUMPS[engine], sp8107.TURBINES[engine]
    psi = _si(1.0, "psia")
    splits = [_drive_split(turbine, gases[name]) for name, turbine in turbines.items()]
    burnt, fuel = math.fsum(s[0] for s in splits), math.fsum(s[1] for s in splits)
    drops = {name: pumps[name].discharge_pressure - chamber.pressure for name in ("oxidiser", "fuel")}
    common = {
        "oxidiser_inlet_pressure": pumps["oxidiser"].inlet_pressure * psi,
        "fuel_inlet_pressure": pumps["fuel"].inlet_pressure * psi,
        "oxidiser_pump_efficiency": pumps["oxidiser"].efficiency, "fuel_pump_efficiency": pumps["fuel"].efficiency,
        "drive_mixture_ratio": burnt / fuel}
    if engine == "f1":
        turbine = turbines["both"]
        ratio = (_si(pumps["oxidiser"].flow, "lb/s") - burnt) / (_si(pumps["fuel"].flow, "lb/s") - fuel)
        cycle, ambient = CyclePreference.GAS_GENERATOR, AmbientMode.SEA_LEVEL
        power = PowerInputs(**common, mechanical_efficiency=_f1_mechanical(), turbine_efficiency=turbine.efficiency,
                            turbine_pressure_ratio=turbine.pressure_ratio, drive_pressure=turbine.inlet_pressure * psi)
    else:
        turbine = turbines["fuel"]
        ratio = sp8107.SSME_OXIDISER_FUEL_RATIO
        cycle, ambient = CyclePreference.STAGED_COMBUSTION, AmbientMode.VACUUM
        drops["fuel"] = turbine.inlet_pressure / turbine.pressure_ratio - chamber.pressure
        total = math.fsum(t.power for t in turbines.values())
        power = PowerInputs(
            **common, mechanical_efficiency=1.0,
            turbine_efficiency=total / math.fsum(t.power / t.efficiency for t in turbines.values()),
            preburner_share=fuel / _si(pumps["fuel"].flow, "lb/s"),
            preburner_drop=(pumps["fuel"].discharge_pressure - turbine.inlet_pressure) / turbine.inlet_pressure)

    def branch(name: str) -> BranchSettings:
        settings = BranchSettings(pressure_drop=drops[name] * psi, discharge_coefficient=1.0,
                                  density=_si(pumps[name].density, "lb/ft^3"))
        for key in settings.loss_modes:
            settings.loss_modes[key] = LossMode.NOT_APPLICABLE
        return settings

    requirement = EngineRequirement(
        thrust=_si(chamber.thrust, "lb/s") * STANDARD_GRAVITY, burn_time=BURN_TIME,
        environment=DesignEnvironment(mode=ambient),
        propellant=PropellantPreference(PropellantMode.EXPLICIT, _PROPELLANTS[engine][0]),
        chamber_pressure=ChamberPressurePreference(ChamberPressureMode.TARGET, chamber.pressure * psi),
        mixture_ratio=MixtureRatioPreference(MixtureRatioMode.EXPLICIT, ratio),
        feed=FeedArchitecture.PUMP_FED, cycle=cycle)
    settings = {"trade": TradeSettings(performance_basis=PerformanceBasis.IDEAL_AREA_RATIO,
                                       area_ratio=sp8107.AREA_RATIO[engine]),
                "geometry": GeometrySettings(**SHAPE), "oxidiser": branch("oxidiser"), "fuel": branch("fuel")}
    return requirement, settings, ConceptInputs(
        power=power, turbopump=TurbopumpInputs(fuel_inlet_temperature=hydrogen_inlet))


#: compared key -> the record's row.
_ROWS: Final[Mapping[str, Mapping[str, str]]] = {
    "f1": {"pump_head:oxidiser": "cycle.pump_head.oxidiser", "pump_head:fuel": "cycle.pump_head.fuel",
           "pump_power:oxidiser": "cycle.pump_power.oxidiser", "pump_power:fuel": "cycle.pump_power.fuel",
           "pump_flow:oxidiser": "cycle.pump_flow.oxidiser", "pump_flow:fuel": "cycle.pump_flow.fuel",
           "turbine_power": "cycle.turbine_power", "turbine_flow": "cycle.turbine_flow"},
    "ssme": {"pump_flow:fuel": "cycle.pump_flow.fuel", "pump_power:fuel": "cycle.pump_power.fuel",
             "turbine_power": "cycle.turbine_power", "turbine_inlet_pressure:fuel": "cycle.drive_pressure",
             "pump_discharge_pressure:fuel": "cycle.pump_discharge_pressure.fuel",
             "preburner_oxidiser_flow": "cycle.kick_pump_flow.oxidiser"},
}


def recorded(engine: str, record: ConceptRecord) -> dict[str, tuple[float, str]]:
    """Whatever the record knows, under the table's keys."""
    found = {}
    for key, row_id in _ROWS[engine].items():
        row = record.row(row_id)
        if row is not None and row.value is not None:
            found[key] = (row.value, row.unit)
    return found


# =============================================================================
# the run
# =============================================================================

def _run(engine: str, fluids: Any, burner: Burner | None, basis_for: Callable[..., Any] | None) -> EngineOutcome:
    from . import engine_concept_service as concept
    from . import fluid_property_provider as gateway

    refused: list[str] = []
    real: dict[str, tuple[float, str]] = {}
    if fluids is None and gateway.availability().is_usable:
        fluids = gateway.property_provider()
    if fluids is None:
        refused.append(f"pumps of the real propellant: {gateway.availability().detail}")
    else:
        real, reasons = _real_propellant(engine, fluids)
        refused += reasons

    gases: dict[str, DriveGasState] = {}
    drive: dict[str, tuple[float, str]] = {}
    real_loop: dict[str, tuple[float, str]] = {}
    record = None
    try:
        for name, turbine in sp8107.TURBINES[engine].items():
            gases[name] = drive_gas(engine, turbine, burner or equilibrium)
    except (ChainRefused, InputError, ValueError) as error:
        refused.append(f"drive gas, and the record that needs it: {error}")
    else:
        steps = (("balance", _f1_drive),) if engine == "f1" else (("turbines", _ssme_drive), ("loop", _ssme_loop))
        for label, step in steps:
            try:
                drive |= step(gases)
            except (BalanceError, LoopError) as error:
                refused.append(f"{label}: {error}")
        heads = {name: real[f"pump_head:{name}"][0] for name in sp8107.PUMPS[engine] if f"pump_head:{name}" in real}
        if engine == "ssme" and len(heads) == len(sp8107.PUMPS[engine]):
            try:
                real_loop = _ssme_loop(gases, heads)
            except LoopError as error:
                refused.append(f"loop of the real propellant: {error}")
        inlet = None
        if engine == "ssme" and "pump_head:fuel" in real:        # its inlet temperature was found there
            pump = sp8107.PUMPS[engine]["fuel"]
            inlet = inlet_temperature(fluids, "LH2", _si(pump.density, "lb/ft^3"), _si(pump.inlet_pressure, "psia"))
        requirement, settings, inputs = stated_inputs(engine, gases, inlet)
        try:
            basis = (basis_for or chain_basis)(requirement, settings, _PROPELLANTS[engine][0])
            record = concept.record_concept(basis, inputs)
        except ChainRefused as error:
            refused.append(f"record: {error}")
    return EngineOutcome(
        pumps=_compared(engine, _constant_density(engine)), real_pumps=_compared(engine, real),
        drive=_compared(engine, drive), real_loop=_compared(engine, real_loop),
        record=None if record is None else _compared(engine, recorded(engine, record)),
        concept=record, drive_ratios={name: gas.ratio for name, gas in gases.items()}, refused=tuple(refused))


def run_f1_comparison(*, fluids: Any = None, burner: Burner | None = None,
                      basis_for: Callable[..., Any] | None = None) -> EngineOutcome:
    """Every step of the F-1 that can run. The providers can be injected for tests."""
    return _run("f1", fluids, burner, basis_for)


def run_ssme_comparison(*, fluids: Any = None, burner: Burner | None = None,
                        basis_for: Callable[..., Any] | None = None) -> EngineOutcome:
    """Every step of the 1973 SSME that can run. The providers can be injected for tests."""
    return _run("ssme", fluids, burner, basis_for)
