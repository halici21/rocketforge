"""LIQ-10: the power balance of a cycle that dumps nothing, as ledger rows. Qt-free.

``closed_cycle_rows`` reads one concept basis, the stated power inputs and the
LIQ-9 rows of the same record, and returns the **Cycle and power** rows of an
expander, a staged-combustion or a full-flow staged-combustion engine. Each row
stands on its own: what can be computed is, and what cannot says which input or
upstream value is missing. Nothing has a fallback.

It runs only from the page's Record action, through
``engine_concept_service.record_concept``. A preburner's pressure is an output,
so its gas and the pressure loop are repeated until they agree; an expander
calls no equilibrium solver.

``closed_cycle_warnings`` reads a record's own rows, so a loaded record warns
the same way (``docs/engineering/design/LIQ10_CLOSED_CYCLES.md`` §5). The
turbine-inlet and condensed-gas warnings are LIQ-8's.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from rocketforge.core.errors import InputError
from rocketforge.engine.concept import (
    CLOSED_CYCLE_GATE,
    CLOSED_CYCLE_ROWS,
    EXHAUST_TO_CHAMBER,
    POWER_GATE,
    ConceptRecord,
    ConceptRow,
    RowState,
)
from rocketforge.engine.power import PowerInputs
from rocketforge.engine.requirement import CyclePreference
from rocketforge.engine.turbopump import TurbopumpInputs
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle import (
    CompressionError,
    Demand,
    ExpansionError,
    LoopError,
    LoopTurbine,
    PreburnerFlows,
    PumpStage,
    fluid_expansion,
    full_flow_split,
    mixed_enthalpy_gain,
    pump_head,
    solve_loop,
    staged_split,
)
from rocketforge.physics.fluids import FluidError

from .engine_closure_service import JacketHeat, jacket_heat, untaken_heat
from .engine_power_service import (
    GAS_ROWS,
    ConceptWarning,
    DriveGas,
    Ledger,
    bar_text,
    energy_note,
    equilibrium_gas,
)
from .engine_pump_work import PumpWork, pump_work

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis

__all__ = ["CLOSED_NOTE_ROWS", "closed_cycle_rows", "closed_cycle_warnings"]

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
_OTHER = {"oxidiser": "fuel", "fuel": "oxidiser"}
_KICK_ROWS = ("kick_pump_flow", "kick_pump_rise", "kick_pump_power")

SEE_LOOP = "the pressure loop is not closed; the preburner-pressure row says why"
SEE_FLOW = "the balance is not closed; the turbine-flow row says why"
NO_DROP = "no injector drop from LIQ-6"
NO_COOLANT = "coolant not stated in the cooling inputs"
CLOSED_EXPANDER = ("closed expander: the turbine exhaust enters the main chamber. A bleed expander "
                   "has no model here")
EXIT_NOTE = ("chamber pressure plus LIQ-6's injector drop of this branch. LIQ-6 sized those "
             "orifices for the density recorded there, while this stream arrives as a gas; the "
             "LIQ-13 rows give its density")
LOOP_NOTE = ("the lowest pressure that closes the loop; every LIQ-6 loss term is read as upstream "
             "of the turbine")

#: Rows whose notes the page shows at all times, beside LIQ-8's gas rows.
CLOSED_NOTE_ROWS = frozenset({"drive_pressure", "turbine_exit_pressure",
                              "turbine_exit_temperature"})

#: The gas and the loop agree when no preburner pressure moves by more than this.
PRESSURE_AGREEMENT = 1.0e-3
_GAS_PASSES = 8


def _joined(reasons: Iterable[str]) -> str:
    """Each reason once, in order."""
    return "; ".join(dict.fromkeys(r for r in reasons if r))


def _not_stated(*named: tuple[str, float | None]) -> list[str]:
    return [f"{name} not stated" for name, value in named if value is None]


# =============================================================================
# one branch, as LIQ-4 and LIQ-6 recorded it
# =============================================================================

@dataclass(frozen=True, slots=True)
class _Branch:
    name: str
    flow: float                           # kg/s, the whole LIQ-4 branch flow
    inlet: float | None                   # Pa, stated
    efficiency: float | None              # stated
    density: float | None                 # LIQ-6's; the kick pump keeps it
    work: PumpWork                        # the main pump's
    injector: float | None                # Pa, chamber pressure plus the injector drop
    required: float | None                # Pa, LIQ-6's required upstream pressure
    required_reason: str
    jacket: float                         # Pa, LIQ-6's cooling-jacket term; 0 without one

    @property
    def losses(self) -> float | None:
        """LIQ-6's loss terms together, L_b (§3.1)."""
        if self.required is None or self.injector is None:
            return None
        return self.required - self.injector

    def missing(self) -> list[str]:
        """What stops this pump from being balanced."""
        out = _not_stated((f"{self.name} pump inlet pressure", self.inlet),
                          (f"{self.name} pump efficiency", self.efficiency))
        if self.work.reason and not self.work.reason.startswith("pump "):       # those are above
            out.append(f"{self.name}: {self.work.reason}")
        if self.losses is None:
            out.append(f"{self.name}: {self.required_reason}")
        return out

    def stage(self, demands: tuple[Demand, ...], exits: tuple[float, ...]) -> PumpStage:
        """The main pump. ``exits`` are the turbine exit pressures, where the loop's search starts."""
        assert self.efficiency is not None and self.inlet is not None
        curve = self.work.curve(max(d.pressure(exits) for d in demands))
        return PumpStage(self.flow, None if curve else self.density, self.efficiency, self.inlet, demands,
                         curve)


def _branch(basis: "ConceptBasis", power: PowerInputs, pumps: TurbopumpInputs, name: str) -> _Branch:
    injector = next(b for b in (basis.injector.oxidiser, basis.injector.fuel)
                    if b.branch.value == name)
    drop = injector.value("pressure_drop")
    upstream = injector.unresolved.get("required_pressure", "") or "not recorded"
    jacket = next((line.value for line in injector.ledger if line.key == "cooling_jacket_loss"), None)
    return _Branch(
        name=name, flow=basis.sizing.value(f"{name}_mass_flow"),
        inlet=getattr(power, f"{name}_inlet_pressure"),
        efficiency=getattr(power, f"{name}_pump_efficiency"), density=injector.value("density"),
        work=pump_work(basis, power, pumps, name, injector.value("density")),
        injector=None if drop is None else basis.sizing.definition.point.chamber_pressure + drop,
        required=injector.value("required_pressure"),
        required_reason=f"no required upstream pressure from LIQ-6 ({upstream})",
        jacket=jacket or 0.0)


def _inlet_not_below(b: _Branch, discharge: float | None) -> str:
    """Why this pump has no work to do, or an empty string."""
    if b.inlet is None or discharge is None or b.inlet < discharge:
        return ""
    return (f"{b.name} pump inlet pressure ({bar_text(b.inlet)}) not below its discharge "
            f"({bar_text(discharge)})")


def _pump_rows(ledger: Ledger, b: _Branch, discharge: float | None, why: str,
               provenance: dict[str, str]) -> tuple[float | None, str]:
    """One main pump's rows; returns its power, or why its work is not known."""
    ledger.stated("pump_inlet_pressure", b.inlet, b.name)
    ledger.stated("pump_efficiency", b.efficiency, b.name)
    ledger.computed("pump_discharge_pressure", discharge, why, b.name)
    ledger.put("pump_flow", C, b.flow, branch=b.name)
    reasons = [] if discharge is not None else [why]
    reasons += _not_stated(("pump inlet pressure", b.inlet))
    reasons += [r for r in (_inlet_not_below(b, discharge),) if r]
    rise = None
    if not reasons:
        assert discharge is not None and b.inlet is not None
        rise = discharge - b.inlet
    ledger.computed("pump_pressure_rise", rise, _joined(reasons), b.name)
    mean, refused, model = None, b.work.reason, ""
    if rise is not None:
        mean, refused, model = b.work.mean_density(b.inlet, discharge)
    reasons.append(refused)
    if model:
        provenance[f"LIQ-10 {b.name} pump work"] = f"{model}, real propellant"
    ledger.computed("pump_head", None if mean is None else pump_head(rise, mean), _joined(reasons), b.name,
                    "" if rise is None else b.work.head_note(rise, model))
    reasons += _not_stated(("pump efficiency", b.efficiency))
    power = None if mean is None or b.efficiency is None else b.flow * rise / (mean * b.efficiency)
    ledger.computed("pump_power", power, _joined(reasons), b.name)
    return power, refused


# =============================================================================
# preburner cycles (§3.3 - §3.6)
# =============================================================================

@dataclass(frozen=True, slots=True)
class _Loop:
    """A closed loop, or why there is none. One entry per turbine."""

    pressures: tuple[float, ...] = ()
    gases: tuple[DriveGas, ...] = ()
    turbines: tuple[LoopTurbine, ...] = ()
    reason: str = ""


def _close(flows: Sequence[float], exits: Sequence[float], efficiencies: Sequence[float],
           shafts: tuple[tuple[PumpStage, ...], ...], mechanical: float,
           gas_at: Callable[[int, tuple[float, ...]], DriveGas]) -> _Loop:
    """The loop and its gases, repeated until each gas is the one at the loop's pressures.

    ``gas_at(i, pressures)`` reads every pressure, because the pumps' work is in the gas.
    """
    pressures = tuple(exits)
    gases: tuple[DriveGas, ...] = ()
    for _ in range(_GAS_PASSES):
        try:
            gases = tuple(gas_at(i, pressures) for i in range(len(pressures)))
        except CompressionError as error:
            return _Loop(gases=gases, reason=str(error))
        unresolved = _joined(g.reason for g in gases if g.state is U)
        if unresolved:
            return _Loop(reason=unresolved)
        turbines = tuple(LoopTurbine(flow, gas.temperature, gas.cp, gas.gamma, eta, p_out)
                         for flow, gas, eta, p_out in zip(flows, gases, efficiencies, exits))
        try:
            found = solve_loop(turbines, shafts, mechanical)
        except (CompressionError, LoopError) as error:
            return _Loop(gases=gases, reason=str(error))
        moved = max(abs(a / b - 1.0) for a, b in zip(found, pressures))
        if moved <= PRESSURE_AGREEMENT or all(g.state is S for g in gases):
            return _Loop(found, gases, turbines)
        pressures = found
    return _Loop(gases=gases, reason="the preburner gas and the pressure loop did not agree")


def _gas_rows(ledger: Ledger, loop: _Loop, index: int, branch: str = "") -> None:
    """The preburner gas, also when the loop did not close: its temperature may be why."""
    if not loop.gases:
        for key in (*GAS_ROWS, "turbine_gas_condensed"):
            ledger.put(key, U, reason=SEE_LOOP, branch=branch)
        return
    gas = loop.gases[index]
    notes = list(gas.notes)
    if gas.state is C and not loop.pressures:
        notes[0] = _joined((notes[0], "at the last pressure tried"))
    for key, value, note in zip(GAS_ROWS, (gas.temperature, gas.cp, gas.gamma), notes):
        ledger.put(key, gas.state, value, note=note, branch=branch)
    if gas.state is S:
        ledger.put("turbine_gas_condensed", NA, reason="the gas is stated as one gas",
                   branch=branch)
    else:
        ledger.computed("turbine_gas_condensed", gas.condensed,
                        "the provider does not report it", branch)


def _turbine_rows(ledger: Ledger, loop: _Loop, index: int, flow: float | None, flow_reason: str,
                  exit_pressure: float | None, exit_reason: str, engine_flow: float,
                  branch: str = "") -> None:
    """The rows of one preburner turbine."""
    ledger.computed("turbine_flow", flow, flow_reason, branch)
    ledger.computed("turbine_flow_share", None if flow is None else flow / engine_flow,
                    flow_reason, branch)
    ledger.computed("turbine_exit_pressure", exit_pressure, exit_reason, branch, EXIT_NOTE)
    ratio = temperature = power = None
    if loop.pressures:
        inlet, turbine = loop.pressures[index], loop.turbines[index]
        ratio, temperature = inlet / turbine.exit_pressure, turbine.exit_temperature(inlet)
        power = turbine.power(inlet)
        ledger.put("drive_pressure", C, inlet, branch=branch, note=LOOP_NOTE)
    else:
        ledger.put("drive_pressure", U, reason=loop.reason, branch=branch)
    ledger.computed("turbine_pressure_ratio", ratio, SEE_LOOP, branch)
    ledger.computed("turbine_exit_temperature", temperature, SEE_LOOP, branch)
    ledger.computed("turbine_power", power, SEE_LOOP, branch)


def _checked(loop: _Loop, branches: Iterable[_Branch],
             discharges: dict[str, float | None]) -> _Loop:
    """A closed loop in which a pump has nothing to do is not this cycle."""
    idle = _joined(_inlet_not_below(b, discharges[b.name]) for b in branches)
    return _Loop(gases=loop.gases, reason=idle) if loop.pressures and idle else loop


def _burner_gas(basis: "ConceptBasis", ratio: float, pressures: tuple[float, ...], index: int,
                burner: str, feeds: Iterable[tuple[_Branch, float, tuple[PumpStage, ...]]],
                jacket: JacketHeat) -> DriveGas:
    """A preburner's gas, from propellants that bring their pump work and jacket heat (LIQ-13 §3.3).

    ``feeds`` gives, per branch, the flow into this preburner and the pumps it
    passed. The coolant is taken as mixed with the rest of its branch.
    """
    streams = []
    for branch, flow, pumps in feeds:
        gain = sum(pump.power(pressures) / pump.flow for pump in pumps)
        if branch.name == jacket.branch and jacket.heat is not None:
            gain += jacket.heat / branch.flow
        streams.append((flow, gain))
    gain = mixed_enthalpy_gain(streams)
    heated = jacket.heat is not None and not jacket.absent
    return equilibrium_gas(
        basis, ratio, pressures[index], burner, gain,
        energy_note(gain, "pump work and jacket heat" if heated else "pump work",
                    [] if jacket.heat is not None else [f"jacket heat ({jacket.reason})"]))


def _staged(basis: "ConceptBasis", power: PowerInputs, pumps: TurbopumpInputs, jacket: JacketHeat,
            ledger: Ledger) -> dict[str, str]:
    provenance: dict[str, str] = {}
    branches = {name: _branch(basis, power, pumps, name) for name in ("oxidiser", "fuel")}
    ratio, share, phi = power.drive_mixture_ratio, power.preburner_share, power.preburner_drop
    ledger.stated("drive_mixture_ratio", ratio)
    ledger.stated("preburner_share", share)
    ledger.stated("preburner_drop", phi)
    ledger.stated("turbine_efficiency", power.turbine_efficiency)

    # which branch is the rich one, and what enters the preburner
    ox, fuel = branches["oxidiser"].flow, branches["fuel"].flow
    flows: PreburnerFlows | None = None
    drive, side_reason = "", _joined(_not_stated(("preburner O/F", ratio)))
    if ratio is not None:
        try:
            drive, found = staged_split(ox, fuel, ratio, 1.0 if share is None else share)
            flows = None if share is None else found
        except LoopError as error:
            side_reason = str(error)
    share_missing = _not_stated(("share of the rich branch through the preburner", share))
    flow_reason = _joined((side_reason, *share_missing))

    blocked = [side_reason, *share_missing]
    blocked += _not_stated(("preburner injector drop", phi),
                           ("turbine efficiency", power.turbine_efficiency),
                           ("mechanical efficiency", power.mechanical_efficiency))
    for b in branches.values():
        blocked += b.missing()
    loop = _Loop(reason=_joined(blocked))
    kick: PumpStage | None = None
    # the minor branch's main pump stays at LIQ-6's pressure, whatever the loop does
    discharges = {name: b.required if drive and name != drive else None
                  for name, b in branches.items()}
    if not loop.reason:
        d, m = branches[drive], branches[_OTHER[drive]]
        assert (flows is not None and phi is not None and ratio is not None
                and d.losses is not None and m.losses is not None and m.required is not None
                and d.injector is not None and m.density is not None
                and m.efficiency is not None and power.turbine_efficiency is not None
                and power.mechanical_efficiency is not None)
        exits = (d.injector,)
        main = d.stage((Demand(d.losses, 1.0 + phi),), exits)
        kick = PumpStage(getattr(flows, m.name), m.density, m.efficiency, m.required,
                         (Demand(m.losses, 1.0 + phi),))
        minor = m.stage((Demand(m.required),), exits)
        rich, feeds = ratio, ((d, getattr(flows, d.name), (main,)),
                              (m, kick.flow, (minor, kick)))

        def gas_at(index: int, pressures: tuple[float, ...]) -> DriveGas:
            if power.gas_stated:
                return DriveGas(S, power.gas_temperature, power.gas_cp, power.gas_gamma,
                                source="stated by the designer")
            return _burner_gas(basis, rich, pressures, index, "preburner", feeds, jacket)

        loop = _close((flows.total,), exits, (power.turbine_efficiency,),
                      ((main, minor, kick),), power.mechanical_efficiency, gas_at)
        if loop.pressures:
            discharges[drive] = main.discharge(loop.pressures)
            loop = _checked(loop, branches.values(), discharges)

    for name, b in branches.items():
        if not drive:
            why = side_reason
        else:
            why = SEE_LOOP if name == drive else b.required_reason
        _pump_rows(ledger, b, discharges[name], why, provenance)
        if name == drive:
            for key in _KICK_ROWS:
                ledger.put(key, NA, reason="its main pump feeds the preburner", branch=name)
            continue
        if not drive:
            for key in _KICK_ROWS:
                ledger.put(key, U, reason=side_reason, branch=name)
            continue
        at = loop.pressures if kick is not None else ()
        ledger.computed("kick_pump_flow", None if flows is None else getattr(flows, name),
                        flow_reason, name)
        ledger.computed("kick_pump_rise", kick.rise(at) if at else None, SEE_LOOP, name)
        ledger.computed("kick_pump_power", kick.power(at) if at else None, SEE_LOOP, name)
    _gas_rows(ledger, loop, 0)
    _turbine_rows(ledger, loop, 0, None if flows is None else flows.total, flow_reason,
                  branches[drive].injector if drive else None, side_reason or NO_DROP, ox + fuel)
    if loop.gases:
        provenance["LIQ-10 preburner gas"] = loop.gases[0].source
    return provenance


def _full_flow(basis: "ConceptBasis", power: PowerInputs, pumps: TurbopumpInputs, jacket: JacketHeat,
               ledger: Ledger) -> dict[str, str]:
    """Turbine 0 is the fuel-rich one on the fuel pump, 1 the oxidiser-rich one."""
    order = ("fuel", "oxidiser")
    branches = {name: _branch(basis, power, pumps, name) for name in order}
    ratios = {"fuel": power.drive_mixture_ratio, "oxidiser": power.oxidiser_mixture_ratio}
    efficiencies = {"fuel": power.turbine_efficiency,
                    "oxidiser": power.oxidiser_turbine_efficiency}
    phi = power.preburner_drop
    ledger.stated("preburner_drop", phi)
    for name in order:
        ledger.stated("drive_mixture_ratio", ratios[name], name)
        ledger.stated("turbine_efficiency", efficiencies[name], name)

    ox, fuel = branches["oxidiser"].flow, branches["fuel"].flow
    flows: dict[str, float] = {}
    splits: dict[str, PreburnerFlows] = {}
    split_reason = _joined(_not_stated(("fuel-rich preburner O/F", ratios["fuel"]),
                                       ("oxidiser-rich preburner O/F", ratios["oxidiser"])))
    if not split_reason:
        assert ratios["fuel"] is not None and ratios["oxidiser"] is not None
        try:
            rich_fuel, rich_ox = full_flow_split(ox, fuel, ratios["fuel"], ratios["oxidiser"])
            splits = {"fuel": rich_fuel, "oxidiser": rich_ox}
            flows = {name: split.total for name, split in splits.items()}
        except LoopError as error:
            split_reason = str(error)

    blocked = [split_reason]
    blocked += _not_stated(("preburner injector drop", phi),
                           ("fuel-side turbine efficiency", efficiencies["fuel"]),
                           ("oxidiser-side turbine efficiency", efficiencies["oxidiser"]),
                           ("mechanical efficiency", power.mechanical_efficiency))
    for b in branches.values():
        blocked += b.missing()
    loop = _Loop(reason=_joined(blocked))
    discharges: dict[str, float | None] = dict.fromkeys(order)
    if not loop.reason:
        assert phi is not None and power.mechanical_efficiency is not None
        # each pump feeds both preburners, so it must reach the higher of the two
        exits = tuple(branches[n].injector for n in order)
        stages = {name: branches[name].stage(tuple(
            Demand(branches[name].losses, 1.0 + phi, i) for i in (0, 1)), exits) for name in order}
        loop = _close(tuple(flows[n] for n in order), exits,
                      tuple(efficiencies[n] for n in order),
                      tuple((stages[n],) for n in order), power.mechanical_efficiency,
                      lambda i, p: _burner_gas(
                          basis, ratios[order[i]], p, i, f"{order[i]}-rich preburner",
                          [(branches[n], getattr(splits[order[i]], n), (stages[n],))
                           for n in order], jacket))
        if loop.pressures:
            discharges = {n: stages[n].discharge(loop.pressures) for n in order}
            loop = _checked(loop, branches.values(), discharges)
    provenance: dict[str, str] = {}
    for i, name in enumerate(order):
        b = branches[name]
        _pump_rows(ledger, b, discharges[name], SEE_LOOP, provenance)
        _gas_rows(ledger, loop, i, name)
        _turbine_rows(ledger, loop, i, flows.get(name), split_reason, b.injector, NO_DROP,
                      ox + fuel, name)
        if loop.gases:
            provenance[f"LIQ-10 {name}-rich preburner gas"] = loop.gases[i].source
    return provenance


# =============================================================================
# the closed expander (§3.7)
# =============================================================================

def _expander(basis: "ConceptBasis", power: PowerInputs, pumps: TurbopumpInputs,
              cooling: Iterable[ConceptRow], drive: str | None, ledger: Ledger) -> dict[str, str]:
    """``drive`` is the branch whose propellant cools the jacket, None when not stated."""
    liq9 = {row.key: row for row in cooling}

    def carried(key: str, label: str) -> tuple[float | None, str]:
        row = liq9[key]
        return row.value, "" if row.known else f"no {label} from LIQ-9 ({row.reason})"

    inlet, inlet_why = carried("coolant_outlet_pressure", "coolant outlet pressure")
    temperature, temperature_why = carried("coolant_outlet_temperature",
                                           "coolant outlet temperature")
    refused = untaken_heat(liq9.values()) if temperature is not None else ""
    if refused:                            # no wall heats the coolant to that temperature
        temperature, temperature_why = None, refused
    coolant_flow, flow_why = carried("coolant_flow", "coolant flow")
    jacket_inlet = liq9["coolant_inlet_pressure"].value
    ledger.computed("turbine_inlet_pressure", inlet, inlet_why)
    ledger.computed("turbine_gas_temperature", temperature, temperature_why)
    ledger.stated("turbine_efficiency", power.turbine_efficiency)

    blocked = []
    if not drive:                          # one reason instead of everything that follows from it
        blocked = [NO_COOLANT]
        inlet_why = temperature_why = flow_why = ""
    powers: list[float | None] = []
    provenance: dict[str, str] = {}
    branches = {name: _branch(basis, power, pumps, name) for name in ("oxidiser", "fuel")}
    for name, b in branches.items():
        discharge, why = b.required, b.required_reason
        if not drive:
            discharge, why = None, NO_COOLANT
        elif name == drive:
            discharge, why = None, inlet_why or b.required_reason
            if inlet is not None and jacket_inlet is not None and b.losses is not None:
                # LIQ-6's terms other than the jacket lie between the pump and the jacket
                discharge = jacket_inlet + b.losses - b.jacket
        found, refused = _pump_rows(ledger, b, discharge, why, provenance)
        powers.append(found)
        blocked += [*b.missing(), _inlet_not_below(b, discharge)]
        if refused and not b.work.reason:       # a real pump refused at this discharge
            blocked.append(f"{name}: {refused}")

    exit_pressure = branches[drive].injector if drive else None
    ledger.computed("turbine_exit_pressure", exit_pressure, NO_DROP if drive else NO_COOLANT,
                    note=EXIT_NOTE)
    ratio = None
    ratio_why = _joined((inlet_why, "" if exit_pressure is not None
                         else NO_DROP if drive else NO_COOLANT))
    if inlet is not None and exit_pressure is not None:
        if inlet > exit_pressure:
            ratio = inlet / exit_pressure
        else:
            ratio_why = (f"the jacket outlet ({bar_text(inlet)}) is not above the main injector "
                         f"inlet ({bar_text(exit_pressure)}), so no pressure is left for a "
                         "turbine")
    ledger.computed("turbine_pressure_ratio", ratio, ratio_why)

    # the expansion of the coolant itself
    work = None
    reason = _joined((ratio_why if ratio is None else "", temperature_why,
                      *_not_stated(("turbine efficiency", power.turbine_efficiency))))
    if not reason:
        assert (drive and temperature is not None and inlet is not None
                and exit_pressure is not None and power.turbine_efficiency is not None)
        propellant = getattr(basis.sizing.definition.point, drive)
        from . import fluid_property_provider as gateway

        available = gateway.availability()
        fluid = coolant_fluid(propellant)
        if fluid is None:
            reason = f"no fluid model for {propellant}, so its expansion is not known"
        elif not available.is_usable:
            reason = f"no fluid model is installed. {available.detail}"
        else:
            try:
                found = fluid_expansion(
                    gateway.property_provider(), fluid,
                    inlet_temperature=temperature, inlet_pressure=inlet,
                    exit_pressure=exit_pressure, efficiency=power.turbine_efficiency)
            except (ExpansionError, FluidError, InputError) as error:
                reason = str(error)
            else:
                work = found.specific_work
                provenance["LIQ-10 turbine expansion"] = f"{found.model}, real gas"
                ledger.put("turbine_exit_temperature", C, found.exit_temperature,
                           note=f"{found.model}, real gas; {found.exit_phase} at the exit")
    if work is None:
        ledger.put("turbine_exit_temperature", U, reason=reason)

    # the balance
    why = _joined((*blocked, reason, flow_why,
                   *_not_stated(("mechanical efficiency", power.mechanical_efficiency))))
    flow = None
    if not why:
        assert (work is not None and coolant_flow is not None and None not in powers
                and power.mechanical_efficiency is not None)
        flow = sum(powers) / (power.mechanical_efficiency * work)
        if flow > coolant_flow:
            why = (f"the turbine needs {flow:,.4g} kg/s of coolant and the jacket gives "
                   f"{coolant_flow:,.4g} kg/s, so the cycle does not close at this coolant inlet "
                   "pressure")
            flow = None
    total = sum(b.flow for b in branches.values())
    ledger.computed("turbine_flow", flow, why)
    ledger.computed("turbine_flow_share", None if flow is None else flow / total, SEE_FLOW)
    ledger.computed("turbine_power", None if flow is None else flow * work, SEE_FLOW)
    ledger.computed("turbine_bypass", None if flow is None else 1.0 - flow / coolant_flow,
                    SEE_FLOW)
    return provenance


def closed_cycle_rows(basis: "ConceptBasis", power: PowerInputs, cooling: Iterable[ConceptRow],
                      coolant: str | None, turbopump: TurbopumpInputs = TurbopumpInputs()
                      ) -> tuple[list[ConceptRow], dict[str, str]]:
    """The cycle rows of an engine that dumps nothing, and the provenance of its gas and real pumps.

    ``cooling`` and ``coolant`` are LIQ-9's rows and stated branch: an expander's
    turbine runs on that coolant, and a preburner burns it.
    """
    cycle = basis.requirement.cycle
    assert cycle is not None
    ledger = Ledger(CLOSED_CYCLE_ROWS[cycle], "cycle", CLOSED_CYCLE_GATE)
    ledger.stated("mechanical_efficiency", power.mechanical_efficiency)
    ledger.stated("turbine_temperature_limit", power.temperature_limit)
    ledger.put("engine_flow", C, basis.sizing.value("mass_flow"))
    expander = cycle is CyclePreference.EXPANDER
    ledger.put("dumped_exhaust_penalty", NA,
               reason=CLOSED_EXPANDER if expander else EXHAUST_TO_CHAMBER)
    if expander:
        provenance = _expander(basis, power, turbopump, cooling, coolant, ledger)
    elif cycle is CyclePreference.STAGED_COMBUSTION:
        provenance = _staged(basis, power, turbopump, jacket_heat(basis, cooling, coolant), ledger)
    else:
        provenance = _full_flow(basis, power, turbopump, jacket_heat(basis, cooling, coolant), ledger)
    return ledger.rows(), provenance


# =============================================================================
# the warning of §5, from a record's own rows; a gas generator has it too
# =============================================================================

def closed_cycle_warnings(record: ConceptRecord) -> tuple[ConceptWarning, ...]:
    """What the designer should look at. Nothing here stops a record."""
    coolant = record.inputs.cooling.coolant
    discharge = record.row(f"cycle.pump_discharge_pressure.{coolant}")
    pump = record.row(f"cycle.pump_inlet_pressure.{coolant}")
    if pump is not None and pump.source == POWER_GATE:
        # a gas generator's pump delivers LIQ-6's required pressure (LIQ-8 §3.1)
        discharge = record.row(f"injector.required_pressure.{coolant}")
    inlet = record.row("cooling.coolant_inlet_pressure")
    if (discharge is None or inlet is None or discharge.value is None or inlet.value is None
            or inlet.value <= discharge.value):
        return ()
    return (ConceptWarning(
        "COOLANT_INLET_ABOVE_DISCHARGE",
        f"The cooling inputs put the coolant in the jacket at {bar_text(inlet.value)}, above the "
        f"{coolant} pump's discharge ({bar_text(discharge.value)}). Lower the coolant inlet "
        "pressure."),)
