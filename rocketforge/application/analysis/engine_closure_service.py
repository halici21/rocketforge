"""LIQ-13: energy and pressure at the injector, as concept ledger rows. Qt-free.

``closure_rows`` follows the jacket heat and the shaft work of one record into
the chamber, gives the state of each stream that does not arrive as LIQ-6 took
it, runs NASA CEA's own expansion for the stored and for the heated
propellants, and gives the pressure the gas loses by burning in a chamber of
finite area. It reads the cycle and cooling rows of the same record and
changes none of them, nor LIQ-4's sizing or LIQ-6's pressures. Each row stands
on its own: what can be computed is, and what cannot says why.

It runs only from the page's Record action, through
``engine_concept_service.record_concept``
(``docs/engineering/design/LIQ13_ENERGY_CLOSURE.md``).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from rocketforge.core.constants import STANDARD_GRAVITY
from rocketforge.core.errors import InputError
from rocketforge.engine.concept import (
    CLOSURE_GATE,
    CLOSURE_ROWS,
    ConceptRow,
    RowState,
    cycle_state,
    power_balance_applies,
)
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.requirement import CyclePreference
from rocketforge.engineering.chamber_geometry import combustion_pressure_ratio
from rocketforge.engineering.heat_transfer import CoolantError, coolant_fluid, coolant_outlet
from rocketforge.engineering.injector import orifice_sizing
from rocketforge.engineering.power_cycle import chamber_enthalpy_gain
from rocketforge.physics.fluids import FluidError, FluidProperty, FluidStateRequest
from rocketforge.physics.thermochemistry import ProviderError

from .engine_agreement_service import stored_rows
from .engine_power_service import Ledger

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis

__all__ = ["CLOSURE_NOTE_ROWS", "JacketHeat", "closure_rows", "jacket_heat", "untaken_heat"]

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
_BRANCHES = ("oxidiser", "fuel")

#: Rows whose notes the page shows at all times.
CLOSURE_NOTE_ROWS = frozenset({
    "stored_density", "jacket_heat_returned", "injection_temperature", "injection_area", "injector_face_pressure",
    "stored_impulse_equilibrium", "injected_temperature", "injected_impulse"})

NO_JACKET = "no cooling jacket: LIQ-6 declares its loss not applicable on both branches"
NO_COOLANT = "coolant not stated in the cooling inputs"
NO_DROP = "no injector drop from LIQ-6"
STORED_LIQUID = "no jacket heat or turbine exhaust enters this branch, so LIQ-6's density holds"
BYPASS = "part of this branch bypasses the preburner, and the mixture has no model"
HEAT_NOTE = "all of LIQ-9's heat load, which the wall takes from the chamber and nozzle gas"
AREA_NOTE = ("the recorded flow at LIQ-6's drop and Cd, with LIQ-6's incompressible relation; "
             "LIQ-6's own area is not changed")
FACE_NOTE = ("LIQ-4 sizes the throat with the chamber pressure, so that is the nozzle total "
             "pressure; LIQ-6 and the pumps start from it and not from this pressure")
STORED_NOTE = "propellants as stored; LIQ-4 holds γ constant and is not changed"
GAS_NOTE = ("the gas that fills the chamber; what the wall takes from it on the way out is not "
            "subtracted")
LIMIT_NOTE = ("an upper limit: the returned heat is counted, and its loss to the wall is not. The "
              "value as stored is the lower limit")


def _joined(reasons: Iterable[str]) -> str:
    """Each reason once, in order."""
    return "; ".join(dict.fromkeys(r for r in reasons if r))


# =============================================================================
# the jacket heat, also read by the preburner cycles
# =============================================================================

@dataclass(frozen=True, slots=True)
class JacketHeat:
    """What the coolant takes to the injector side.

    ``branch`` is the coolant's branch, empty when none is stated. ``heat`` is
    W: ``None`` when it is not known, with the reason, and zero for an engine
    without a jacket (``absent``).
    """

    heat: float | None
    branch: str = ""
    reason: str = ""

    @property
    def absent(self) -> bool:
        return self.heat == 0.0 and not self.branch


def untaken_heat(cooling: Iterable[ConceptRow]) -> str:
    """Why LIQ-9's heat load cannot be counted as the coolant's, or an empty string.

    Heat flows from the hotter side, so a coolant that would have to leave above
    the wall temperature does not take the heat (LIQ-9 §3.4). Without the
    coolant's side of the balance nothing shows that it does.
    """
    rows = {row.key: row for row in cooling}
    heat, ceiling = rows["heat_load"], rows["coolant_heat_ceiling"]
    if ceiling.state is NA or heat.value is None:
        return ""
    if ceiling.value is None:
        return f"LIQ-9 does not show that the coolant takes its heat load ({ceiling.reason})"
    if heat.value < ceiling.value:
        return ""
    return (f"LIQ-9's heat load ({heat.value * 1.0e-3:,.4g} kW) is not below the most heat the "
            f"coolant can take ({ceiling.value * 1.0e-3:,.4g} kW)")


def jacket_heat(basis: "ConceptBasis", cooling: Iterable[ConceptRow],
                coolant: str | None) -> JacketHeat:
    """LIQ-9's heat load and the branch that carries it."""
    if coolant is None:
        declared = [line.status for b in (basis.injector.oxidiser, basis.injector.fuel)
                    for line in b.ledger if line.key == "cooling_jacket_loss"]
        if len(declared) == 2 and all(s == "not_applicable" for s in declared):
            return JacketHeat(0.0, reason=NO_JACKET)
        return JacketHeat(None, reason=NO_COOLANT)
    cooling = tuple(cooling)
    row = next(r for r in cooling if r.key == "heat_load")
    if row.value is None:
        return JacketHeat(None, coolant, f"no heat load from LIQ-9 ({row.reason})")
    refused = untaken_heat(cooling)
    return JacketHeat(None if refused else row.value, coolant, refused)


# =============================================================================
# the chamber's energy (§3.1)
# =============================================================================

def _shaft(basis: "ConceptBasis", rows: dict[str, ConceptRow]
           ) -> tuple[RowState, float | None, str]:
    """Pump work less turbine work in the chamber flow: ``(state, W, reason or note)``."""
    cycle = basis.requirement.cycle
    if not power_balance_applies(basis.requirement.feed, cycle):
        state, reason = cycle_state(basis.requirement.feed, cycle)
        return state, 0.0 if state is NA else None, reason
    if cycle is CyclePreference.GAS_GENERATOR:
        total, missing = 0.0, []
        for name in _BRANCHES:
            head, efficiency = rows[f"pump_head.{name}"], rows[f"pump_efficiency.{name}"]
            if head.value is None or efficiency.value is None:
                missing.append(f"{name} pump: "
                               f"{head.reason if head.value is None else 'efficiency not stated'}")
                continue
            total += (basis.sizing.value(f"{name}_mass_flow") * STANDARD_GRAVITY * head.value
                      / efficiency.value)
        if missing:
            return U, None, _joined(missing)
        return C, total, "pump work on the chamber flow; the turbine gas is dumped"
    pumps = [r for r in rows.values() if r.key in ("pump_power", "kick_pump_power")
             and r.state is not NA]
    turbines = [r for r in rows.values() if r.key == "turbine_power"]
    unknown = [r for r in (*turbines, *pumps) if r.value is None]
    if unknown:
        return U, None, unknown[0].reason
    return (C, sum(r.value for r in pumps) - sum(r.value for r in turbines),
            "pump work less turbine work: the turbines take theirs from the same propellants")


# =============================================================================
# the streams at the injector (§3.4)
# =============================================================================

@dataclass(frozen=True, slots=True)
class _Stream:
    """One branch as it reaches the injector; an unknown part says why."""

    state: RowState
    temperature: float | None = None
    density: float | None = None
    reason: str = ""                  # why there is no temperature, or no stream at all
    density_reason: str = ""
    note: str = ""


def _exhaust(basis: "ConceptBasis", name: str, rows: dict[str, ConceptRow]
             ) -> tuple[str, str] | None:
    """``(row suffix, reason)`` when this branch arrives as turbine exhaust, else None."""
    cycle = basis.requirement.cycle
    if not power_balance_applies(basis.requirement.feed, cycle):
        return None
    if cycle is CyclePreference.FULL_FLOW_STAGED_COMBUSTION:
        return f".{name}", ""
    if cycle is not CyclePreference.STAGED_COMBUSTION:
        return None
    kick = {b: rows[f"kick_pump_flow.{b}"] for b in _BRANCHES}
    if all(r.state is not NA for r in kick.values()):      # LIQ-10 could not tell the rich branch
        return "", kick[name].reason
    if kick[name].state is not NA:
        return None                                        # the other branch feeds the preburner
    share = rows["preburner_share"].value
    return "", BYPASS if share is not None and share != 1.0 else ""


def _exhaust_stream(rows: dict[str, ConceptRow], suffix: str, reason: str,
                    pressure: float | None) -> _Stream:
    found = [rows[f"{key}{suffix}"] for key in ("turbine_exit_temperature", "turbine_gas_cp",
                                                "turbine_gas_gamma")]
    reason = reason or next((r.reason for r in found if r.value is None), "")
    if reason:
        return _Stream(U, reason=reason)
    temperature, cp, gamma = (r.value for r in found)
    assert temperature is not None and cp is not None and gamma is not None
    note = "the turbine exhaust, as the ideal gas of LIQ-10"
    if pressure is None:
        return _Stream(C, temperature, density_reason=NO_DROP, note=note)
    return _Stream(C, temperature, pressure * gamma / (cp * (gamma - 1.0) * temperature),
                   note=note)


def _coolant_stream(basis: "ConceptBasis", cooling: CoolingInputs, jacket: JacketHeat,
                    rows: dict[str, ConceptRow], pressure: float | None) -> _Stream:
    """The coolant's whole branch after the jacket and, in an expander, after the turbine."""
    name, heat, missing = jacket.branch, jacket.heat, []
    note = "the coolant, mixed with the rest of its branch at the jacket-inlet state"
    if heat is None:
        missing.append(jacket.reason)
    elif (basis.requirement.cycle is CyclePreference.EXPANDER
          and power_balance_applies(basis.requirement.feed, basis.requirement.cycle)):
        turbine = rows["turbine_power"]
        note = "the coolant after the turbine, mixed with what bypasses it"
        if turbine.value is None:
            missing.append(turbine.reason)
        else:
            heat -= turbine.value
    if cooling.inlet_temperature is None:
        missing.append("coolant inlet temperature not stated")
    if missing:
        return _Stream(U, reason=_joined(missing))
    assert heat is not None and cooling.inlet_temperature is not None
    gain = heat / basis.sizing.value(f"{name}_mass_flow")
    if cooling.coolant_cp is not None:
        return _Stream(C, cooling.inlet_temperature + gain / cooling.coolant_cp,
                       density_reason="the coolant is stated by its mean cp, which gives no "
                                      "density",
                       note=f"{note}; stated mean cp")
    propellant = getattr(basis.sizing.definition.point, name)
    fluid = coolant_fluid(propellant)
    if fluid is None:
        return _Stream(U, reason=f"no fluid model for {propellant}: state its mean cp")
    if cooling.inlet_pressure is None or pressure is None:
        return _Stream(U, reason=NO_DROP if pressure is None
                       else "coolant inlet pressure not stated")
    from . import fluid_property_provider as gateway

    available = gateway.availability()
    if not available.is_usable:
        return _Stream(U, reason=f"no fluid model is installed. {available.detail}")
    provider = gateway.property_provider()
    try:
        found = coolant_outlet(provider, fluid, inlet_temperature=cooling.inlet_temperature,
                               inlet_pressure=cooling.inlet_pressure, outlet_pressure=pressure,
                               heat_per_mass=gain)
        solved = provider.evaluate(FluidStateRequest(
            fluid=fluid, temperature=found.temperature, pressure=pressure,
            properties=(FluidProperty.DENSITY,)))
    except (CoolantError, FluidError, InputError) as error:
        return _Stream(U, reason=str(error))
    density = None if solved.value is None else solved.value.values.get(FluidProperty.DENSITY)
    return _Stream(C, found.temperature, density,
                   density_reason="the fluid model gives no density there",
                   note=f"{note}; {found.model}")


def _stream(basis: "ConceptBasis", cooling: CoolingInputs, jacket: JacketHeat, name: str,
            rows: dict[str, ConceptRow], pressure: float | None) -> _Stream:
    exhaust = _exhaust(basis, name, rows)
    if exhaust is not None:
        return _exhaust_stream(rows, *exhaust, pressure)
    if jacket.branch == name:
        return _coolant_stream(basis, cooling, jacket, rows, pressure)
    if not jacket.branch and not jacket.absent:
        return _Stream(U, reason=jacket.reason)
    return _Stream(NA, reason=STORED_LIQUID)


def _injection_rows(basis: "ConceptBasis", cooling: CoolingInputs, jacket: JacketHeat,
                    rows: dict[str, ConceptRow], ledger: Ledger) -> None:
    for name in _BRANCHES:
        injector = next(b for b in (basis.injector.oxidiser, basis.injector.fuel)
                        if b.branch.value == name)
        drop, coefficient = injector.value("pressure_drop"), injector.value("discharge_coefficient")
        pressure = (None if drop is None
                    else basis.sizing.definition.point.chamber_pressure + drop)
        stream = _stream(basis, cooling, jacket, name, rows, pressure)
        if stream.state is NA:
            for key in ("injection_temperature", "injection_density", "injection_area"):
                ledger.put(key, NA, reason=stream.reason, branch=name)
            continue
        why = stream.reason or stream.density_reason
        ledger.computed("injection_temperature", stream.temperature, stream.reason, name,
                        stream.note)
        ledger.computed("injection_density", stream.density, why, name, stream.note)
        area = None
        if stream.density is not None:
            if drop is None or coefficient is None:
                why = NO_DROP if drop is None else "no discharge coefficient from LIQ-6"
            else:
                found = orifice_sizing(basis.sizing.value(f"{name}_mass_flow"), stream.density,
                                       drop, coefficient)
                area = None if found.value is None else found.value.flow_area
                why = "; ".join(d.message for d in found.diagnostics)
        ledger.computed("injection_area", area, why, name, AREA_NOTE)


# =============================================================================
# the two expansions (§4) and the pressure loss (§5)
# =============================================================================

def _expansion_rows(basis: "ConceptBasis", gain: float | None, gain_why: str,
                    ledger: Ledger) -> dict[str, str]:
    from .propellant_trade_service import provenance as trade_provenance
    from .thermochemistry_provider import availability, chamber_provider
    from .thermochemistry_service import ChamberCase, build_request

    point, ratio = basis.sizing.definition.point, basis.sizing.value("area_ratio")
    provider = chamber_provider()

    def solve(frozen: bool, enthalpy_gain: float) -> tuple[Any, str]:
        if provider is None:
            return None, f"NASA CEA expansion: {availability().headline}"
        if ratio is None:
            return None, "no area ratio from LIQ-4"
        try:
            found = provider.rocket_expansion(build_request(ChamberCase(
                fuel=point.fuel, oxidiser=point.oxidiser,
                oxidiser_fuel_ratio=point.oxidiser_fuel_ratio,
                chamber_pressure=point.chamber_pressure,
                fuel_temperature=point.fuel_temperature,
                oxidiser_temperature=point.oxidiser_temperature)),
                area_ratio=ratio, frozen=frozen, enthalpy_gain=enthalpy_gain)
        except (ProviderError, InputError, LookupError) as error:
            return None, f"NASA CEA expansion: {error}"
        return found, "" if found is not None else "NASA CEA expansion: it did not converge"

    def impulse(found: Any) -> float | None:
        """s, at the design ambient: the vacuum value less the ambient on the exit area."""
        if found is None or ratio is None:
            return None
        back = ratio * point.ambient_pressure / point.chamber_pressure
        return (found.impulse_vacuum - back * found.characteristic_velocity) / STANDARD_GRAVITY

    model = trade_provenance().get("chamber", "") or "the equilibrium provider"
    stored, why = solve(False, 0.0)
    ledger.computed("stored_cstar", None if stored is None else stored.characteristic_velocity,
                    why, note=f"{model}, equilibrium to the throat")
    ledger.computed("stored_impulse_equilibrium", impulse(stored), why,
                    note=f"{model}; {STORED_NOTE}")
    frozen, frozen_why = solve(True, 0.0)
    ledger.computed("stored_impulse_frozen", impulse(frozen), frozen_why,
                    note=f"{model}, composition frozen at the chamber")
    heated, why = (None, gain_why) if gain is None else solve(False, gain)
    ledger.computed("injected_temperature",
                    None if heated is None else heated.chamber_temperature, why, note=GAS_NOTE)
    ledger.computed("injected_cstar", None if heated is None else heated.characteristic_velocity,
                    why, note=GAS_NOTE)
    ledger.computed("injected_impulse", impulse(heated), why, note=LIMIT_NOTE)
    if stored is None and frozen is None and heated is None:
        return {}
    return {"LIQ-13 expansions": f"{model}; its rocket problem, infinite-area chamber"}


def _pressure_rows(basis: "ConceptBasis", ledger: Ledger) -> None:
    point = basis.sizing.definition.point
    gamma = basis.candidate.metrics.get(f"gamma_{point.gamma_basis}")
    contraction = basis.geometry.value("contraction_ratio")
    ratio = None
    if gamma is not None and contraction is not None:
        ratio = combustion_pressure_ratio(gamma, contraction)
    why = "no chamber γ from LIQ-3" if gamma is None else "no contraction ratio from LIQ-5"
    ledger.computed("combustion_pressure_ratio", ratio, why,
                    note="perfect gas burning in a constant-area chamber (NASA TM-100785, Eq. 4)")
    ledger.computed("injector_face_pressure",
                    None if ratio is None else point.chamber_pressure / ratio, why,
                    note=FACE_NOTE)


def closure_rows(basis: "ConceptBasis", cooling: CoolingInputs,
                 cooling_group: Iterable[ConceptRow], cycle_group: Iterable[ConceptRow]
                 ) -> tuple[list[ConceptRow], dict[str, str]]:
    """The group's rows, and the provenance of the expansions."""
    ledger = Ledger(CLOSURE_ROWS, "closure", CLOSURE_GATE)
    rows = {f"{r.key}.{r.branch}" if r.branch else r.key: r for r in cycle_group}
    stored_rows(basis, rows, ledger)
    jacket = jacket_heat(basis, cooling_group, cooling.coolant)
    if jacket.absent:
        ledger.put("jacket_heat_returned", NA, reason=jacket.reason)
    else:
        ledger.computed("jacket_heat_returned", jacket.heat, jacket.reason, note=HEAT_NOTE)

    state, shaft, words = _shaft(basis, rows)
    if state is C:
        ledger.put("shaft_power_retained", C, shaft, note=words)
    else:
        ledger.put("shaft_power_retained", state, reason=words)

    gain, why = None, _joined(("" if jacket.heat is not None else jacket.reason,
                               "" if shaft is not None else words))
    if jacket.heat is not None and shaft is not None:
        gain = chamber_enthalpy_gain(jacket.heat, shaft, basis.sizing.value("mass_flow"))
    ledger.computed("enthalpy_gain", gain, why, note="per kilogram of chamber flow")

    _injection_rows(basis, cooling, jacket, rows, ledger)
    _pressure_rows(basis, ledger)
    provenance = _expansion_rows(basis, gain, why, ledger)
    return ledger.rows(), provenance
