"""LIQ-16: the turbopump as concept ledger rows. Qt-free.

``turbopump_rows`` reads the power balance's own rows (LIQ-8, LIQ-10) and the
stated speeds, stages and head coefficients, takes each propellant from the
fluid gateway, and gives the **Turbopump** rows: the real propellant through
each pump, its suction, each stage's similarity and the turbine's velocity
ratio (``engineering.turbomachinery``, ``engineering.power_cycle.compression``).
The power balance is not changed here; for hydrogen it takes the same real head
itself (``T2_REAL_HYDROGEN_PUMP_WORK.md``). Nothing has a fallback: a missing input or
a refused state leaves the rows that need it Unresolved and says why.

It runs only from the page's Record action, through
``engine_concept_service.record_concept``. ``turbopump_warnings`` reads a
record, so a loaded record shows the same
(``docs/engineering/design/LIQ16_TURBOPUMP.md`` §6).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from typing import TYPE_CHECKING

from rocketforge.core.constants import STANDARD_GRAVITY
from rocketforge.core.errors import InputError
from rocketforge.engine.concept import (
    TURBOPUMP_GATE,
    TURBOPUMP_ROWS,
    ConceptRecord,
    ConceptRow,
    turbine_size_rows,
)
from rocketforge.engine.requirement import CyclePreference
from rocketforge.engine.turbopump import TurbopumpInputs
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle import CompressionError, fluid_compression
from rocketforge.engineering.turbomachinery import (
    FOOT,
    RPM,
    SuctionError,
    VapourError,
    impeller_diameter,
    net_positive_suction_head,
    pitch_line_velocity,
    specific_speed,
    specific_speed_si,
    speed_at_suction_limit,
    spouting_velocity,
    suction_specific_speed,
    tip_speed,
    vapour_pressure,
)
from rocketforge.physics.fluids import FluidError

from .engine_power_service import ConceptWarning, Ledger
from .engine_pump_work import REAL_HEAD_PROPELLANTS

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis

__all__ = ["TURBOPUMP_FIELD_DISPLAY", "TURBOPUMP_NOTE_ROWS", "turbopump_field_display", "turbopump_rows",
           "turbopump_warnings"]

BRANCHES = ("oxidiser", "fuel")
MM = 1.0e-3
#: NASA SP-8109 p. 7: flight-proven centrifugal pumps lie between these specific speeds (rpm, gpm, ft).
PROVEN_SPECIFIC_SPEED = (450.0, 2100.0)
#: NASA SP-8107 p. 111: do not exceed 1800 ft/s at the turbine's pitch line.
PITCH_LINE_LIMIT = 1800.0 * FOOT
#: K. A typed coolant inlet temperature is a rounded one.
COOLANT_TEMPERATURE_TOLERANCE = 1.0
#: NASA SP-8107 p. 46: the turbine types by velocity ratio.
VELOCITY_RATIO_TYPES = ((0.2, "two-row velocity-compounded"), (0.34, "two-stage pressure-compounded"),
                        (math.inf, "reaction"))

SUCTION_NOTE = ("thermodynamic suppression head not modelled: for LH2 and LOX the pump needs less than "
                "this check assumes (NASA SP-8052 p. 13)")
HEAD_NOTE = "the power balance keeps its own constant-density head (LIQ-16 §9 T2)"
REAL_HEAD_NOTE = "the power balance uses this head for liquid hydrogen (T2)"
SPECIFIC_SPEED_NOTE = "NASA SP-8109 p. 7: flight-proven pumps lie between 450 and 2100"
TURBOPUMP_NOTE_ROWS = frozenset({"suction_head", "head_ratio", "specific_speed", "velocity_ratio"})

#: (key, page label, page unit, factor to SI, step) of every LIQ-16 input. Page order.
TURBOPUMP_FIELD_DISPLAY: tuple[tuple[str, str, str, float, float], ...] = (
    *((f"{branch}_{key}", f"{title}: {label}", unit, scale, step)
      for branch, title in (("oxidiser", "Oxidiser pump"), ("fuel", "Fuel pump"))
      for key, label, unit, scale, step in (
          ("speed", "speed", "rpm", RPM, 1000.0),
          ("stages", "stages", "", 1.0, 1.0),
          ("head_coefficient", "head coeff. ψ", "", 1.0, 0.05),
          ("inlet_temperature", "inlet T", "K", 1.0, 1.0),
          ("suction_limit", "suction limit", "rpm, gpm, ft", 1.0, 1000.0))),
    ("turbine_speed", "Turbine speed", "rpm", RPM, 1000.0),
    ("turbine_diameter", "Turbine mean diameter", "mm", MM, 10.0),
    ("oxidiser_turbine_speed", "Oxidiser turbine speed", "rpm", RPM, 1000.0),
    ("oxidiser_turbine_diameter", "Oxidiser turbine mean D", "mm", MM, 10.0),
)


def turbopump_field_display(cycle: CyclePreference | None) -> tuple[tuple[str, str, str, float, float], ...]:
    """The inputs this cycle uses; none without a modelled cycle."""
    if cycle is None:
        return ()
    used = TurbopumpInputs(**{key: 1.0 for key, *_rest in TURBOPUMP_FIELD_DISPLAY}).used_by(cycle)
    return tuple(field for field in TURBOPUMP_FIELD_DISPLAY if getattr(used, field[0]) is not None)


class _Facts:
    """Values by name, or the reason each is missing."""

    def __init__(self) -> None:
        self.values: dict[str, float] = {}
        self.reasons: dict[str, str] = {}

    def put(self, name: str, value: float | None, reason: str = "") -> None:
        if value is None:
            self.reasons[name] = reason or "not known"
        else:
            self.values[name] = value

    def derive(self, name: str, fn: Callable[..., float], *needs: str) -> None:
        missing = [self.reasons[n] for n in needs if n not in self.values]
        if missing:
            self.reasons[name] = "; ".join(dict.fromkeys(missing))
            return
        try:
            self.values[name] = float(fn(*(self.values[n] for n in needs)))
        except (SuctionError, ValueError) as error:
            self.reasons[name] = str(error)

    def get(self, name: str) -> float | None:
        return self.values.get(name)

    def why(self, name: str) -> str:
        return self.reasons.get(name, "")


def _record_values(rows: Iterable[ConceptRow]) -> dict[str, float | None]:
    return {row.id: row.value if row.known else None for row in rows}


def _from_cycle(facts: _Facts, cycle: Mapping[str, float | None], name: str, key: str, branch: str,
                words: str) -> None:
    row_id = f"cycle.{key}" + (f".{branch}" if branch else "")
    facts.put(name, cycle.get(row_id), f"no {words} in the power balance")


def _stated(facts: _Facts, name: str, value: float | None, words: str) -> None:
    facts.put(name, value, f"{words} not stated")


def _real_propellant(facts: _Facts, basis: "ConceptBasis", branch: str) -> str:
    """Density, head and discharge temperature of the real propellant; returns the model's name."""
    from . import fluid_property_provider as gateway

    propellant = getattr(basis.sizing.definition.point, branch)
    fluid = coolant_fluid(propellant)
    needs = ("inlet_temperature", "inlet_pressure", "rise", "efficiency", "stages")
    missing = [facts.why(n) for n in needs if facts.get(n) is None]
    if fluid is None:
        missing.append(f"no fluid model for {propellant}")
    else:
        available = gateway.availability()
        if not available.is_usable:
            missing.append(available.detail)
    if missing:
        for name in ("inlet_density", "isentropic_work", "discharge_temperature", "vapour_pressure"):
            facts.put(name, None, "; ".join(dict.fromkeys(missing)))
        return ""
    provider = gateway.property_provider()
    t_in, p_in = facts.values["inlet_temperature"], facts.values["inlet_pressure"]
    try:
        found = fluid_compression(provider, fluid, inlet_temperature=t_in, inlet_pressure=p_in,
                                  discharge_pressure=p_in + facts.values["rise"],
                                  efficiency=facts.values["efficiency"], stages=int(facts.values["stages"]))
    except (CompressionError, FluidError, InputError, ValueError) as error:
        for name in ("inlet_density", "isentropic_work", "discharge_temperature", "vapour_pressure"):
            facts.put(name, None, str(error))
        return ""
    facts.put("inlet_density", found.inlet_density)
    facts.put("isentropic_work", found.isentropic_work)
    facts.put("discharge_temperature", found.discharge_temperature)
    try:
        facts.put("vapour_pressure", vapour_pressure(provider, fluid, t_in, p_in))
    except (VapourError, FluidError, InputError, ValueError) as error:
        facts.put("vapour_pressure", None, str(error))
    return found.model


def _pump(ledger: Ledger, basis: "ConceptBasis", pump: TurbopumpInputs, branch: str,
          cycle: Mapping[str, float | None], turbine: str) -> None:
    facts = _Facts()
    for name, words in (("speed", "shaft speed"), ("stages", "number of stages"),
                        ("head_coefficient", "head coefficient"), ("inlet_temperature", "pump inlet temperature"),
                        ("suction_limit", "suction specific speed limit")):
        _stated(facts, name, getattr(pump, f"{branch}_{name}"), words)
    _stated(facts, "turbine_speed", pump.turbine_speed if turbine != "oxidiser" else pump.oxidiser_turbine_speed,
            "turbine speed" if turbine != "oxidiser" else "oxidiser-side turbine speed")
    for name, key, words in (("inlet_pressure", "pump_inlet_pressure", "pump inlet pressure"),
                             ("rise", "pump_pressure_rise", "pump pressure rise"),
                             ("efficiency", "pump_efficiency", "pump efficiency"),
                             ("flow", "pump_flow", "pump flow"), ("power", "pump_power", "pump power"),
                             ("balance_head", "pump_head", "pump head")):
        _from_cycle(facts, cycle, name, key, branch, words)
    model = _real_propellant(facts, basis, branch)

    facts.derive("head", lambda w: w / STANDARD_GRAVITY, "isentropic_work")
    facts.derive("head_ratio", lambda h, b: h / b, "head", "balance_head")
    facts.derive("volume_flow", lambda m, rho: m / rho, "flow", "inlet_density")
    facts.derive("suction_head", net_positive_suction_head, "inlet_pressure", "vapour_pressure", "inlet_density")
    facts.derive("stage_head", lambda h, z: h / z, "head", "stages")
    facts.derive("specific_speed", specific_speed, "speed", "volume_flow", "stage_head")
    facts.derive("specific_speed_si", specific_speed_si, "speed", "volume_flow", "stage_head")
    facts.derive("tip_speed", tip_speed, "stage_head", "head_coefficient")
    facts.derive("impeller_diameter", impeller_diameter, "tip_speed", "speed")
    facts.derive("suction_specific_speed", suction_specific_speed, "speed", "volume_flow", "suction_head")
    facts.derive("speed_limit", speed_at_suction_limit, "suction_limit", "volume_flow", "suction_head")
    facts.derive("torque", lambda p, w: p / w, "power", "speed")
    facts.derive("gear_ratio", lambda t, w: t / w, "turbine_speed", "speed")

    for key, name in (("pump_speed", "speed"), ("pump_stages", "stages"), ("head_coefficient", "head_coefficient"),
                      ("pump_inlet_temperature", "inlet_temperature"), ("suction_limit", "suction_limit")):
        ledger.stated(key, facts.get(name), branch)
    real = getattr(basis.sizing.definition.point, branch) in REAL_HEAD_PROPELLANTS
    notes = {"suction_head": SUCTION_NOTE, "head_ratio": REAL_HEAD_NOTE if real else HEAD_NOTE, "specific_speed": SPECIFIC_SPEED_NOTE,
             "inlet_density": model, "discharge_temperature": model,
             "vapour_pressure": f"where the phase of {model} changes (LIQ-16 §3.1)" if model else ""}
    for key, name in (("inlet_density", "inlet_density"), ("vapour_pressure", "vapour_pressure"),
                      ("suction_head", "suction_head"), ("volume_flow", "volume_flow"),
                      ("isentropic_head", "head"), ("head_ratio", "head_ratio"),
                      ("discharge_temperature", "discharge_temperature"), ("stage_head", "stage_head"),
                      ("specific_speed", "specific_speed"), ("specific_speed_si", "specific_speed_si"),
                      ("tip_speed", "tip_speed"), ("impeller_diameter", "impeller_diameter"),
                      ("suction_specific_speed", "suction_specific_speed"), ("speed_limit", "speed_limit"),
                      ("pump_torque", "torque"), ("gear_ratio", "gear_ratio")):
        ledger.computed(key, facts.get(name), facts.why(name), branch, note=notes.get(key, ""))


def _velocity_ratio_note(ratio: float) -> str:
    kind = next(name for bound, name in VELOCITY_RATIO_TYPES if ratio < bound)
    return f"NASA SP-8107 p. 46 uses a {kind} turbine at this ratio"


def _turbine(ledger: Ledger, pump: TurbopumpInputs, turbine: str, cycle: Mapping[str, float | None]) -> None:
    second = turbine == "oxidiser"
    facts = _Facts()
    _stated(facts, "speed", pump.oxidiser_turbine_speed if second else pump.turbine_speed,
            "oxidiser-side turbine speed" if second else "turbine speed")
    _stated(facts, "diameter", pump.oxidiser_turbine_diameter if second else pump.turbine_diameter,
            "oxidiser-side turbine mean diameter" if second else "turbine mean diameter")
    for name, key, words in (("power", "turbine_power", "turbine power"), ("flow", "turbine_flow", "turbine flow"),
                             ("efficiency", "turbine_efficiency", "turbine efficiency")):
        _from_cycle(facts, cycle, name, key, turbine, words)
    facts.derive("pitch_line", pitch_line_velocity, "speed", "diameter")
    facts.derive("spouting", lambda p, m, eta: spouting_velocity(p / (m * eta)), "power", "flow", "efficiency")
    facts.derive("ratio", lambda u, c: u / c, "pitch_line", "spouting")
    facts.derive("torque", lambda p, w: p / w, "power", "speed")
    ledger.stated("turbine_speed", facts.get("speed"), turbine)
    ledger.stated("turbine_diameter", facts.get("diameter"), turbine)
    ratio = facts.get("ratio")
    for key, name in (("pitch_line_velocity", "pitch_line"), ("spouting_velocity", "spouting"),
                      ("velocity_ratio", "ratio"), ("turbine_torque", "torque")):
        note = _velocity_ratio_note(ratio) if key == "velocity_ratio" and ratio is not None else ""
        ledger.computed(key, facts.get(name), facts.why(name), turbine, note=note)


def turbopump_rows(basis: "ConceptBasis", pump: TurbopumpInputs, cycle_choice: CyclePreference | None,
                   cycle: Iterable[ConceptRow]) -> list[ConceptRow]:
    """The **Turbopump** rows; none without a stated input or a modelled cycle."""
    pump = pump.used_by(cycle_choice)
    if pump.empty:
        return []
    full = cycle_choice is CyclePreference.FULL_FLOW_STAGED_COMBUSTION
    ledger = Ledger(TURBOPUMP_ROWS + turbine_size_rows(full), "turbopump", TURBOPUMP_GATE)
    values = _record_values(cycle)
    for branch in BRANCHES:
        _pump(ledger, basis, pump, branch, values, branch if full else "")
    for turbine in (BRANCHES if full else ("",)):
        _turbine(ledger, pump, turbine, values)
    return ledger.rows()


def turbopump_warnings(record: ConceptRecord) -> tuple[ConceptWarning, ...]:
    """What the designer should look at, at the values the sources print. Nothing here stops a record."""
    def value(row_id: str) -> float | None:
        row = record.row(row_id)
        return row.value if row is not None and row.known else None

    out = []
    for branch in BRANCHES:
        suction, limit = (value(f"turbopump.suction_specific_speed.{branch}"),
                          value(f"turbopump.suction_limit.{branch}"))
        if suction is not None and limit is not None and suction > limit:
            out.append(ConceptWarning("PUMP_SUCTION_ABOVE_LIMIT",
                                      f"The {branch} pump runs at a suction specific speed of {suction:,.0f}, above "
                                      f"the stated limit of {limit:,.0f}."))
        ns = value(f"turbopump.specific_speed.{branch}")
        low, high = PROVEN_SPECIFIC_SPEED
        if ns is not None and not low <= ns <= high:
            out.append(ConceptWarning("PUMP_SPECIFIC_SPEED_UNPROVEN",
                                      f"Each stage of the {branch} pump has a specific speed of {ns:,.0f}, outside "
                                      f"the {low:,.0f} to {high:,.0f} of flight-proven pumps (NASA SP-8109 p. 7)."))
    coolant = record.inputs.cooling.coolant
    enters, delivered = (value("cooling.coolant_inlet_temperature"),
                         value(f"turbopump.discharge_temperature.{coolant}"))
    if enters is not None and delivered is not None and enters < delivered - COOLANT_TEMPERATURE_TOLERANCE:
        out.append(ConceptWarning("COOLANT_INLET_BELOW_PUMP_DISCHARGE",
                                  f"The cooling inputs put the coolant in the jacket at {enters:,.1f} K, and the "
                                  f"{coolant} pump delivers it at {delivered:,.1f} K. Nothing cools it on the way: "
                                  "raise the coolant inlet temperature."))
    for suffix in ("", ".oxidiser", ".fuel"):
        speed = value(f"turbopump.pitch_line_velocity{suffix}")
        if speed is not None and speed > PITCH_LINE_LIMIT:
            out.append(ConceptWarning("TURBINE_PITCH_LINE_ABOVE_LIMIT",
                                      f"The turbine's pitch line moves at {speed:,.0f} m/s, above the "
                                      f"{PITCH_LINE_LIMIT:,.0f} m/s (1800 ft/s) of NASA SP-8107 p. 111."))
    return tuple(out)

