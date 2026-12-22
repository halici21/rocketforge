"""LIQ-8: the gas-generator power balance as concept ledger rows. Qt-free.

``power_rows`` reads one concept basis and the stated power inputs, takes the
drive gas from the thermochemistry gateway (or from the designer), closes the
balance in ``engineering.power_cycle`` and returns the **Cycle and power**
rows. Each row stands on its own: what can be computed is, and what cannot
says which input or upstream value is missing. Nothing has a fallback.

It runs only from the page's Record action, through
``engine_concept_service.record_concept``. It makes one chamber-equilibrium
call when the gas-generator O/F and pressure are stated, and none otherwise.

``power_warnings`` reads a record's own rows, so a loaded record warns the
same way (``docs/engineering/design/LIQ8_POWER_BALANCE.md`` §5).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from rocketforge.engine.concept import (
    CYCLE_ROWS,
    POWER_GATE,
    ConceptRecord,
    ConceptRow,
    RowState,
)
from rocketforge.engine.power import CYCLE_FIELDS, PowerInputs
from rocketforge.engine.requirement import CyclePreference
from rocketforge.engine.turbopump import TurbopumpInputs
from rocketforge.engineering.power_cycle import (
    BalanceError,
    PumpBranch,
    TurbineGas,
    close_balance,
    dumped_exhaust_impulse,
    mixed_enthalpy_gain,
    pump_head,
    turbine_expansion,
)

from .engine_pump_work import pump_work
from .thermochemistry_service import CONDENSED_REPORTING_THRESHOLD

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis

__all__ = [
    "ConceptWarning",
    "DriveGas",
    "FIELD_DISPLAY",
    "GAS_ROWS",
    "Ledger",
    "bar_text",
    "energy_note",
    "equilibrium_gas",
    "field_display",
    "power_rows",
    "power_warnings",
]

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
BAR = 1.0e5
_BRANCHES = ("oxidiser", "fuel")
NOT_STATED = "not stated"
SEE_FLOW = "the balance is not closed; the turbine-drive flow row says why"

#: The drive-gas rows. The page shows their notes at all times: which model gave
#: the gas, and that its cp and γ are frozen (scope D7).
GAS_ROWS = ("turbine_gas_temperature", "turbine_gas_cp", "turbine_gas_gamma")

#: input field -> (page label, display unit, SI per display unit, step). Page order,
#: all cycles together; :func:`field_display` gives one cycle's.
FIELD_DISPLAY: tuple[tuple[str, str, str, float, float], ...] = (
    ("oxidiser_inlet_pressure", "Oxidiser pump inlet", "bar", BAR, 0.5),
    ("fuel_inlet_pressure", "Fuel pump inlet", "bar", BAR, 0.5),
    ("oxidiser_pump_efficiency", "Oxidiser pump efficiency", "", 1.0, 0.01),
    ("fuel_pump_efficiency", "Fuel pump efficiency", "", 1.0, 0.01),
    ("drive_mixture_ratio", "Gas-generator O/F", "", 1.0, 0.05),
    ("oxidiser_mixture_ratio", "Oxidiser-rich preburner O/F", "", 1.0, 1.0),
    ("preburner_share", "Rich branch to preburner", "%", 0.01, 5.0),
    ("preburner_drop", "Preburner injector drop", "% of p", 0.01, 1.0),
    ("drive_pressure", "Gas-generator pressure", "bar", BAR, 1.0),
    ("turbine_pressure_ratio", "Turbine pressure ratio", "", 1.0, 1.0),
    ("turbine_efficiency", "Turbine efficiency", "", 1.0, 0.01),
    ("oxidiser_turbine_efficiency", "Oxidiser turbine efficiency", "", 1.0, 0.01),
    ("mechanical_efficiency", "Mechanical efficiency", "", 1.0, 0.01),
    ("temperature_limit", "Turbine-inlet limit", "K", 1.0, 10.0),
    ("exhaust_impulse", "Exhaust Isp", "s", 1.0, 5.0),
    ("gas_temperature", "Stated gas T", "K", 1.0, 10.0),
    ("gas_cp", "Stated gas cp", "J/(kg·K)", 1.0, 10.0),
    ("gas_gamma", "Stated gas γ", "", 1.0, 0.01),
)
#: What one cycle calls a field that another names differently.
_FIELD_LABELS: dict[CyclePreference, dict[str, str]] = {
    CyclePreference.STAGED_COMBUSTION: {"drive_mixture_ratio": "Preburner O/F"},
    CyclePreference.FULL_FLOW_STAGED_COMBUSTION: {
        "drive_mixture_ratio": "Fuel-rich preburner O/F",
        "turbine_efficiency": "Fuel turbine efficiency"},
}


def field_display(cycle: CyclePreference | None) -> tuple[tuple[str, str, str, float, float], ...]:
    """The input fields this cycle uses, in page order; none for a cycle without a model."""
    if cycle not in CYCLE_FIELDS:
        return ()
    labels = _FIELD_LABELS.get(cycle, {})
    return tuple((key, labels.get(key, label), unit, scale, step)
                 for key, label, unit, scale, step in FIELD_DISPLAY
                 if key in CYCLE_FIELDS[cycle])


# =============================================================================
# the turbine-drive gas (§3.5)
# =============================================================================

@dataclass(frozen=True, slots=True)
class DriveGas:
    state: RowState
    temperature: float | None = None
    cp: float | None = None
    gamma: float | None = None
    condensed: float | None = None
    reason: str = ""
    source: str = ""                      # what gave the gas, for the provenance
    notes: tuple[str, str, str] = ("", "", "")      # for T, cp and γ; the page shows them


def energy_note(gain: float, counted: str, left_out: Iterable[str] = ()) -> str:
    """What the propellants bring to a burner beyond their stored state, in words (LIQ-13 §3.3)."""
    missing = ", ".join(left_out)
    parts = [f"the propellants bring {gain / 1.0e3:,.4g} kJ/kg of {counted}"] if gain else []
    if missing:
        parts.append(f"left out, so the real gas is hotter: {missing}")
    return "; ".join(parts)


def equilibrium_gas(basis: "ConceptBasis", ratio: float, pressure: float,
                    burner: str = "gas-generator", gain: float = 0.0,
                    gain_note: str = "") -> DriveGas:
    """The drive gas from the gateway at a gas generator's or a preburner's state.

    ``gain`` is the enthalpy the propellants bring beyond their stored state,
    J per kg of mixture, and ``gain_note`` says what is in it.
    """
    from .propellant_trade_service import provenance
    from .thermochemistry_provider import propellant_named
    from .thermochemistry_service import ChamberCase, solve_case

    oxidiser = propellant_named(basis.candidate.oxidiser)
    fuel = propellant_named(basis.candidate.fuel)
    if oxidiser is None or fuel is None:
        return DriveGas(U, reason="a reactant of this pair is not in this build's propellant "
                              "catalogue")
    point = basis.sizing.definition.point
    outcome = solve_case(ChamberCase(
        fuel=fuel.key, oxidiser=oxidiser.key, oxidiser_fuel_ratio=ratio,
        chamber_pressure=pressure, fuel_temperature=point.fuel_temperature,
        oxidiser_temperature=point.oxidiser_temperature), enthalpy_gain=gain)
    if outcome.state is None:
        return DriveGas(U, reason=f"{burner} equilibrium: {outcome.status_label}. "
                              f"{outcome.message}".strip())
    gas = outcome.state
    if gas.cp_frozen is None or gas.gamma_frozen is None:
        return DriveGas(U, reason="the provider gives no frozen cp and γ for this state")
    model = provenance().get("chamber", "") or "the equilibrium provider"
    return DriveGas(C, temperature=float(gas.temperature), cp=float(gas.cp_frozen),
                gamma=float(gas.gamma_frozen), condensed=gas.condensed_mass_fraction,
                source=f"{model}; frozen cp and γ",
                notes=("; ".join(filter(None, (
                    f"{model}, chemical equilibrium assumed; a cool, rich gas may not reach it",
                    gain_note))),
                       "frozen composition", "frozen composition"))


def _drive_gas(basis: "ConceptBasis", power: PowerInputs,
               pumps: Mapping[str, PumpBranch | None]) -> DriveGas:
    ratio, pressure = power.drive_mixture_ratio, power.drive_pressure
    found = None
    if ratio is not None and pressure is not None:
        # the generator is fed from the pump discharge, so pump work is in its gas
        work = {name: 0.0 if pump is None else pump.specific_work for name, pump in pumps.items()}
        gain = mixed_enthalpy_gain(((ratio, work["oxidiser"]), (1.0, work["fuel"])))
        found = equilibrium_gas(basis, ratio, pressure, gain=gain, gain_note=energy_note(
            gain, "pump work", [f"{name} pump work" for name, pump in pumps.items()
                                if pump is None]))
    if power.gas_stated:
        notes = ("", "", "")
        if found is not None and found.state is C:
            notes = (f"for comparison, the equilibrium model gives {found.temperature:,.1f} K",
                     f"for comparison, the equilibrium model gives {found.cp:,.1f} J/(kg·K), frozen",
                     f"for comparison, the equilibrium model gives {found.gamma:.5f}, frozen")
        return DriveGas(S, power.gas_temperature, power.gas_cp, power.gas_gamma,
                    source="stated by the designer", notes=notes)
    if found is None:
        missing = [name for name, value in (("O/F", ratio), ("pressure", pressure))
                   if value is None]
        return DriveGas(U, reason=f"gas-generator {' and '.join(missing)} not stated")
    return found


# =============================================================================
# the rows (§4)
# =============================================================================

class Ledger:
    """Collects one group's rows by key and returns them in the table's order.

    ``table`` is ``(key, label, SI unit, per branch)``.
    """

    def __init__(self, table: tuple[tuple[str, str, str, bool], ...], group: str,
                 gate: str) -> None:
        self._table, self._group, self._gate = table, group, gate
        self._rows: dict[tuple[str, str], ConceptRow] = {}

    def put(self, key: str, state: RowState, value: float | None = None, reason: str = "",
            branch: str = "", note: str = "", text: str = "") -> None:
        label, unit = next((label, unit) for k, label, unit, _b in self._table if k == key)
        self._rows[key, branch] = ConceptRow(key, label, self._group, state, value=value,
                                             text=text, unit=unit, source=self._gate,
                                             branch=branch, reason=reason, note=note)

    def stated(self, key: str, value: float | None, branch: str = "") -> None:
        if value is None:
            self.put(key, U, reason=NOT_STATED, branch=branch)
        else:
            self.put(key, S, value, branch=branch)

    def computed(self, key: str, value: float | None, reason: str, branch: str = "",
                 note: str = "") -> None:
        if value is None:
            self.put(key, U, reason=reason, branch=branch)
        else:
            self.put(key, C, value, branch=branch, note=note)

    def rows(self) -> list[ConceptRow]:
        return [self._rows[key, branch] for key, _label, _unit, branched in self._table
                for branch in (_BRANCHES if branched else ("",))]


def bar_text(value: float) -> str:
    return f"{value / BAR:.6g} bar"


def _pump(basis: "ConceptBasis", power: PowerInputs, turbopump: TurbopumpInputs, branch: str,
          ledger: Ledger, blocked: list[str], provenance: dict[str, str]
          ) -> tuple[PumpBranch | None, float | None]:
    """One pump's rows before the balance; what blocks the balance goes to ``blocked``."""
    inlet = getattr(power, f"{branch}_inlet_pressure")
    efficiency = getattr(power, f"{branch}_pump_efficiency")
    injector = next(b for b in (basis.injector.oxidiser, basis.injector.fuel)
                    if b.branch.value == branch)
    discharge, density = injector.value("required_pressure"), injector.value("density")
    ledger.stated("pump_inlet_pressure", inlet, branch)
    ledger.stated("pump_efficiency", efficiency, branch)

    why = []                    # a branch row's own reason; the column names the branch
    if inlet is None:
        why.append("pump inlet pressure not stated")
    if discharge is None:
        upstream = injector.unresolved.get("required_pressure", "") or "not recorded"
        why.append(f"no required upstream pressure from LIQ-6 ({upstream})")
    rise = None
    if inlet is not None and discharge is not None:
        rise = discharge - inlet
        if not rise > 0.0:
            why.append(f"pump inlet pressure ({bar_text(inlet)}) not below the required discharge "
                       f"({bar_text(discharge)})")
            rise = None
    ledger.computed("pump_pressure_rise", rise, "; ".join(why), branch)
    model, mean, source = pump_work(basis, power, turbopump, branch, density), None, ""
    if rise is not None:
        mean, reason, source = model.mean_density(inlet, discharge)
        why += [reason] if reason else []
    elif model.reason and model.reason not in why:
        why.append(model.reason)
    if source:
        provenance[f"LIQ-8 {branch} pump work"] = f"{source}, real propellant"
    blocked += [f"{branch} {reason}" if reason.startswith("pump") else f"{branch}: {reason}"
                for reason in why]
    ledger.computed("pump_head", None if mean is None else pump_head(rise, mean), "; ".join(why), branch,
                    "" if rise is None else model.head_note(rise, source))
    if efficiency is None:
        blocked.append(f"{branch} pump efficiency not stated")
    if rise is None or mean is None or efficiency is None:
        return None, discharge
    flow = basis.sizing.value(f"{branch}_mass_flow")
    return PumpBranch(flow, rise, mean, efficiency), discharge


def power_rows(basis: "ConceptBasis", power: PowerInputs,
               turbopump: TurbopumpInputs = TurbopumpInputs()) -> tuple[list[ConceptRow], dict[str, str]]:
    """The gas-generator engine's cycle rows, and the provenance of its drive gas and real pumps."""
    ledger, blocked = Ledger(CYCLE_ROWS, "cycle", POWER_GATE), []
    provenance: dict[str, str] = {}
    pumps, discharges = {}, {}
    for branch in _BRANCHES:
        pumps[branch], discharges[branch] = _pump(basis, power, turbopump, branch, ledger, blocked,
                                                       provenance)

    ledger.stated("mechanical_efficiency", power.mechanical_efficiency)
    ledger.stated("drive_mixture_ratio", power.drive_mixture_ratio)
    ledger.stated("drive_pressure", power.drive_pressure)
    ledger.stated("turbine_temperature_limit", power.temperature_limit)
    ledger.stated("turbine_efficiency", power.turbine_efficiency)
    ledger.stated("turbine_pressure_ratio", power.turbine_pressure_ratio)
    ledger.stated("exhaust_impulse", power.exhaust_impulse)

    gas = _drive_gas(basis, power, pumps)
    for key, value, note in zip(GAS_ROWS, (gas.temperature, gas.cp, gas.gamma), gas.notes):
        ledger.put(key, gas.state, value, reason=gas.reason, note=note)
    if gas.state is S:
        ledger.put("turbine_gas_condensed", NA, reason="the drive gas is stated as one gas")
    elif gas.state is U:
        ledger.put("turbine_gas_condensed", U, reason=gas.reason)
    else:
        ledger.computed("turbine_gas_condensed", gas.condensed,
                        "the provider does not report it")

    # the expansion
    p_g, pr, eta_t = power.drive_pressure, power.turbine_pressure_ratio, power.turbine_efficiency
    turbine = None
    missing = []
    if gas.state is U:
        missing.append("turbine-drive gas not known")
    if p_g is None:
        missing.append("gas-generator pressure not stated")
    if pr is None:
        missing.append("turbine pressure ratio not stated")
    ledger.computed("turbine_exit_pressure", None if p_g is None or pr is None else p_g / pr,
                    "; ".join(m for m in missing if "gas not known" not in m))
    if eta_t is None:
        missing.append("turbine efficiency not stated")
    if not missing:
        assert (gas.temperature is not None and gas.cp is not None and gas.gamma is not None
                and p_g is not None and pr is not None and eta_t is not None)
        turbine = TurbineGas(gas.temperature, gas.cp, gas.gamma, p_g, pr, eta_t)
        ledger.put("turbine_exit_temperature", C, turbine_expansion(turbine)[1])
    else:
        ledger.put("turbine_exit_temperature", U, reason="; ".join(missing))
        blocked += missing

    # the balance
    for name, value in (("gas-generator O/F", power.drive_mixture_ratio),
                        ("mechanical efficiency", power.mechanical_efficiency)):
        if value is None:
            blocked.append(f"{name} not stated")
    for branch, discharge in discharges.items():
        if p_g is not None and discharge is not None and p_g >= discharge:
            blocked.append(f"the gas-generator pressure ({bar_text(p_g)}) is not below the "
                           f"{branch} pump discharge ({bar_text(discharge)}), so that pump cannot feed it")
    balance = None
    if not blocked:
        assert turbine is not None
        try:
            balance = close_balance(pumps["oxidiser"], pumps["fuel"], power.drive_mixture_ratio,
                                    turbine, power.mechanical_efficiency)
        except BalanceError as error:
            blocked.append(str(error))

    chamber_flow = basis.sizing.value("mass_flow")
    for branch in _BRANCHES:
        duty = None if balance is None else getattr(balance, branch)
        ledger.computed("pump_flow", None if duty is None else duty.flow, SEE_FLOW, branch)
        ledger.computed("pump_power", None if duty is None else duty.power, SEE_FLOW, branch)
    drive = None if balance is None else balance.drive_flow
    total = None if drive is None else chamber_flow + drive
    ledger.computed("turbine_flow", drive, "; ".join(dict.fromkeys(blocked)))
    ledger.computed("turbine_power", None if balance is None else balance.turbine_power, SEE_FLOW)
    ledger.computed("turbine_flow_share", None if total is None else drive / total, SEE_FLOW)
    ledger.computed("engine_flow", total, SEE_FLOW)

    # what dumping the flow costs (§3.4)
    ideal = basis.sizing.value("specific_impulse")
    impulse, why = None, SEE_FLOW
    if drive is not None:
        if ideal is None:
            why = "no ideal Isp from LIQ-4"
        elif power.exhaust_impulse is None:
            why = ("Isp of the dumped exhaust not stated; state 0 for an exhaust that gives no "
                   "thrust")
        else:
            impulse = dumped_exhaust_impulse(ideal, chamber_flow, power.exhaust_impulse, drive)
    ledger.computed("engine_impulse", impulse, why)
    ledger.computed("dumped_exhaust_penalty", None if impulse is None else ideal - impulse, why)

    if gas.state is not U:
        provenance["LIQ-8 turbine-drive gas"] = gas.source
    return ledger.rows(), provenance


# =============================================================================
# warnings (§5), from a record's own rows
# =============================================================================

@dataclass(frozen=True, slots=True)
class ConceptWarning:
    code: str
    message: str


def power_warnings(record: ConceptRecord) -> tuple[ConceptWarning, ...]:
    """What the designer should look at. Nothing here stops a record."""
    def value(key: str) -> float | None:
        row = record.row(key)
        return row.value if row is not None and row.known else None

    # a full-flow engine has a turbine per branch; every other one has a single turbine
    turbines = [(branch, words) for branch, words in (
        ("", "the drive gas"), (".oxidiser", "the oxidiser-rich drive gas"),
        (".fuel", "the fuel-rich drive gas"))
        if record.row(f"cycle.turbine_gas_temperature{branch}") is not None]
    out = []
    limit = value("cycle.turbine_temperature_limit")
    for branch, words in turbines:
        temperature = value(f"cycle.turbine_gas_temperature{branch}")
        if temperature is not None and limit is not None and temperature > limit:
            out.append(ConceptWarning("TURBINE_TEMPERATURE_OVER_LIMIT",
                                      f"T{words[1:]} is at {temperature:,.0f} K, above the "
                                      f"stated turbine-inlet limit of {limit:,.0f} K."))
    if limit is None and any(value(f"cycle.turbine_power{branch}") is not None
                             for branch, _words in turbines):
        out.append(ConceptWarning("TURBINE_LIMIT_NOT_STATED",
                                "No turbine-inlet temperature limit is stated, so the drive-gas "
                                "temperature is not checked."))
    exit_pressure = value("cycle.turbine_exit_pressure")
    ambient = value("requirement.design_ambient_pressure")
    if exit_pressure is not None and ambient is not None and exit_pressure < ambient:
        out.append(ConceptWarning("TURBINE_EXIT_BELOW_AMBIENT",
                                f"The turbine exit pressure ({bar_text(exit_pressure)}) is below "
                                f"the design ambient ({bar_text(ambient)}): the exhaust cannot "
                                "leave the engine there. Lower the turbine pressure ratio."))
    for branch, words in turbines:
        condensed = value(f"cycle.turbine_gas_condensed{branch}")
        if condensed is not None and condensed > CONDENSED_REPORTING_THRESHOLD:
            out.append(ConceptWarning("DRIVE_GAS_CONDENSED",
                                      f"{condensed * 100.0:.3g} % of {words} by mass is condensed "
                                      "(such as carbon). The turbine model treats the mixture as "
                                      "one ideal gas."))
    return tuple(out)
