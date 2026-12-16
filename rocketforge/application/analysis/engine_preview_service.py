"""What-if preview of a recorded gas-generator balance. Qt-free.

LIQ-8 §3.3 closes the gas-generator cycle in one step, and every operand is a row
of the record. So a preview can call that same model with another turbine pressure
ratio or another efficiency, at once and without chemistry
(``ENGINE_CONCEPT_ANIMATION.md`` §8). The drive gas, the chamber flows, the
pressure rises and the densities stay as recorded.

Nothing here writes: a preview takes a record and returns rows to show.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

from rocketforge.engine.concept import ConceptRecord, ConceptRow, RowState
from rocketforge.engineering.power_cycle.gas_generator import (
    BalanceError,
    PumpBranch,
    TurbineGas,
    close_balance,
    dumped_exhaust_impulse,
)

from . import engine_concept_service as service
from . import engine_schematic_service as schematic

__all__ = ["Preview", "PreviewRow", "Slider", "available", "evaluate_preview", "sliders"]

PRESSURE_RATIO, TURBINE = "cycle.turbine_pressure_ratio", "cycle.turbine_efficiency"
OXIDISER_PUMP, FUEL_PUMP = "cycle.pump_efficiency.oxidiser", "cycle.pump_efficiency.fuel"
SLIDERS: Final = ((PRESSURE_RATIO, "Turbine pressure ratio"), (TURBINE, "Turbine efficiency"),
                  (OXIDISER_PUMP, "Oxidiser pump efficiency"), (FUEL_PUMP, "Fuel pump efficiency"))
RESULTS: Final = (("cycle.turbine_flow", "Drive flow"),
                  ("cycle.turbine_flow_share", "Share of engine flow"),
                  ("cycle.turbine_power", "Turbine power"),
                  ("cycle.pump_power.oxidiser", "Oxidiser pump power"),
                  ("cycle.pump_power.fuel", "Fuel pump power"),
                  ("cycle.turbine_exit_temperature", "Exhaust temperature"),
                  ("cycle.engine_impulse", "Isp with exhaust"))
_OPERANDS: Final = (
    "cycle.mechanical_efficiency", "cycle.drive_mixture_ratio", "cycle.drive_pressure",
    "cycle.turbine_gas_temperature", "cycle.turbine_gas_cp", "cycle.turbine_gas_gamma",
    *(f"{key}.{b}" for b in schematic.BRANCHES for key in (
        "cycle.pump_pressure_rise", "injector.density", "injector.required_pressure")),
    "chamber.oxidiser_mass_flow", "chamber.fuel_mass_flow", "chamber.mass_flow",
    *(key for key, _title in SLIDERS))


def _row(record: ConceptRecord, row_id: str) -> ConceptRow:
    row = record.row(row_id)
    assert row is not None, row_id
    return row


def _value(record: ConceptRecord, row_id: str) -> float:
    value = _row(record, row_id).value
    assert value is not None, row_id
    return value


def available(record: ConceptRecord | None) -> str:
    """"" when the record can be previewed, else why not."""
    if record is None or schematic.topology(record).cycle != schematic.GAS_GENERATOR:
        return "Only a recorded gas-generator engine has a preview: its balance closes in one step."
    for row_id in _OPERANDS:
        row = record.row(row_id)
        if row is None or not row.known:
            name = row_id if row is None else f"{row.label}, {row.branch}".rstrip(", ")
            return f"The record leaves open what the preview needs: {name}."
    pressure = _value(record, "cycle.drive_pressure")
    for b in schematic.BRANCHES:
        if pressure >= _value(record, f"injector.required_pressure.{b}"):
            return f"The {b} pump cannot feed the gas generator at its recorded pressure."
    return ""


@dataclass(frozen=True, slots=True)
class Slider:
    key: str
    title: str
    recorded: float
    low: float
    high: float


def sliders(record: ConceptRecord) -> tuple[Slider, ...]:
    """The ranges of §8, round the recorded values."""
    out = []
    for key, title in SLIDERS:
        at = _value(record, key)
        if key == PRESSURE_RATIO:
            # the ratio stays above one: halfway to it when half the value would not
            low, high = 0.5 * at if 0.5 * at > 1.0 else 0.5 * (1.0 + at), 2.0 * at
        else:
            low, high = 0.7 * at, min(1.0, 1.3 * at)
        out.append(Slider(key, title, at, low, high))
    return tuple(out)


def shown(row: ConceptRow, value: float | None) -> str:
    """Another value of a ledger row, in the ledger's own format and unit."""
    if value is None:
        return "—"
    other = replace(row, state=RowState.COMPUTED, value=value, reason="")
    unit = service.display_unit(other)
    return service.display_value(other) + (f" {unit}" if unit else "")


@dataclass(frozen=True, slots=True)
class PreviewRow:
    row_id: str
    title: str
    recorded: str
    preview: str
    change: str                 # "+3.1 %", "" when nothing changed or nothing was recorded


@dataclass(frozen=True, slots=True)
class Preview:
    rows: tuple[PreviewRow, ...]
    refusal: str = ""           # why no drive flow closes the balance


def evaluate_preview(record: ConceptRecord, changes: dict[str, float]) -> Preview:
    """The recorded balance with the changed operands, beside the recorded rows.

    ``changes`` maps slider keys to values; a key that is absent keeps the recorded value.
    """
    why = available(record)
    if why or not set(changes) <= {key for key, _title in SLIDERS}:
        raise ValueError(why or f"not a slider: {sorted(changes)}")

    def v(row_id: str) -> float:
        return changes.get(row_id, _value(record, row_id))

    values: dict[str, float] = {}
    refusal = ""
    try:
        balance = close_balance(
            *(PumpBranch(v(f"chamber.{b}_mass_flow"), v(f"cycle.pump_pressure_rise.{b}"),
                         v(f"injector.density.{b}"), v(f"cycle.pump_efficiency.{b}"))
              for b in schematic.BRANCHES), v("cycle.drive_mixture_ratio"),
            TurbineGas(v("cycle.turbine_gas_temperature"), v("cycle.turbine_gas_cp"),
                       v("cycle.turbine_gas_gamma"), v("cycle.drive_pressure"),
                       v(PRESSURE_RATIO), v(TURBINE)), v("cycle.mechanical_efficiency"))
    except BalanceError as error:
        refusal = f"The cycle does not close: {error}."
    else:
        chamber = v("chamber.mass_flow")
        values = {"cycle.turbine_flow": balance.drive_flow,
                  "cycle.turbine_flow_share": balance.drive_flow / (chamber + balance.drive_flow),
                  "cycle.turbine_power": balance.turbine_power,
                  "cycle.pump_power.oxidiser": balance.oxidiser.power,
                  "cycle.pump_power.fuel": balance.fuel.power,
                  "cycle.turbine_exit_temperature": balance.exit_temperature}
        ideal, exhaust = (record.row(k) for k in ("chamber.specific_impulse",
                                                  "cycle.exhaust_impulse"))
        if ideal is not None and ideal.known and exhaust is not None and exhaust.known:
            values["cycle.engine_impulse"] = dumped_exhaust_impulse(
                ideal.value, chamber, exhaust.value, balance.drive_flow)

    rows = []
    for row_id, title in RESULTS:
        row = _row(record, row_id)
        new = values.get(row_id)
        change = ""
        if new is not None and row.known and row.value:
            share = 100.0 * (new / row.value - 1.0)
            change = "" if abs(share) < 0.005 else f"{share:+.2f} %"
        recorded = shown(row, row.value) if row.known else service.state_word(row)
        rows.append(PreviewRow(row_id, title, recorded, shown(row, new), change))
    return Preview(tuple(rows), refusal)
