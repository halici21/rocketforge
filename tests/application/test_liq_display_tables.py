"""V2: the tables that turn SI values into the page's units, and the rows of a record (``V2_TEST_AUDIT.md`` §4).

A wrong factor in one of these tables changes a shown number and nothing else, so no calculation notices it.
"""

from __future__ import annotations

import math

import pytest

import test_engine_agreement as agreement_tests  # noqa: E402  (same directory)
import test_engine_channel as channel_tests  # noqa: E402
import test_engine_closed_cycle as cycles  # noqa: E402
import test_engine_concept as concept_tests  # noqa: E402

from rocketforge.application.analysis import (
    chamber_geometry_service,
    chamber_sizing_service,
    engine_channel_service,
    engine_concept_service,
    engine_contour_service,
    engine_cooling_service,
    engine_envelope_service,
    engine_power_service,
    engine_sensitivity_service,
    engine_turbopump_service,
    injector_service,
    propellant_trade_service,
)
from rocketforge.engine.chamber_geometry import GEOMETRY_QUANTITIES
from rocketforge.engine.chamber_sizing import SIZING_QUANTITIES
from rocketforge.engine.concept import ConceptInputs, RowState
from rocketforge.engine.requirement import CyclePreference
from rocketforge.engine.turbopump import TurbopumpInputs

#: What one of each unit is in SI, and of what: written here from the definitions, not read from the program.
MM, KN = 1.0e-3, 1.0e3
UNITS: dict[str, tuple[float, str]] = {
    "": (1.0, ""), "%": (0.01, ""), "% of p": (0.01, ""), "°": (math.pi / 180.0, "angle"), "rad": (1.0, "angle"),
    "m": (1.0, "m"), "mm": (MM, "m"), "µm": (1.0e-6, "m"),
    "m²": (1.0, "m²"), "cm²": (1.0e-4, "m²"), "mm²": (1.0e-6, "m²"),
    "m³": (1.0, "m³"), "L": (1.0e-3, "m³"), "cm³": (1.0e-6, "m³"),
    "Pa": (1.0, "Pa"), "bar": (1.0e5, "Pa"), "kPa": (1.0e3, "Pa"), "N": (1.0, "N"), "kN": (KN, "N"),
    "K": (1.0, "K"), "s": (1.0, "s"), "kg": (1.0, "kg"), "kg/s": (1.0, "kg/s"), "m/s": (1.0, "m/s"),
    "kg/m³": (1.0, "kg/m³"), "kg/mol": (1.0, "kg/mol"), "g/mol": (1.0e-3, "kg/mol"),
    "W": (1.0, "W"), "kW": (1.0e3, "W"), "MW": (1.0e6, "W"), "W/m²": (1.0, "W/m²"), "MW/m²": (1.0e6, "W/m²"),
    "J/(kg·K)": (1.0, "J/(kg·K)"), "J/kg": (1.0, "J/kg"), "kJ/kg": (1.0e3, "J/kg"),
    "W/(m²·K)": (1.0, "W/(m²·K)"), "kW/(m²·K)": (1.0e3, "W/(m²·K)"),
    "W/(m·K)": (1.0, "W/(m·K)"), "Pa·s": (1.0, "Pa·s"), "µPa·s": (1.0e-6, "Pa·s"),
    "rad/s": (1.0, "1/s"), "rpm": (2.0 * math.pi / 60.0, "1/s"), "N·m": (1.0, "N·m"),
    "m³/s": (1.0, "m³/s"), "L/s": (1.0e-3, "m³/s"), "rpm, gpm, ft": (1.0, ""),
}
SHOWN = {
    "LIQ-3": propellant_trade_service.DISPLAY, "LIQ-4": chamber_sizing_service.DISPLAY,
    "LIQ-5": chamber_geometry_service.DISPLAY,
    "LIQ-6": injector_service.DISPLAY, "ledger, by unit": engine_concept_service._UNIT_DISPLAY,
    "ledger, by row": engine_concept_service._KEY_DISPLAY,
    "ledger, computed": engine_concept_service._COMPUTED_DISPLAY, "LIQ-6 budget": {"": injector_service.LEDGER_UNIT},
}
TYPED = {
    "power": engine_power_service.FIELD_DISPLAY, "turbopump": engine_turbopump_service.TURBOPUMP_FIELD_DISPLAY,
    "cooling": engine_cooling_service.COOLING_FIELD_DISPLAY, "envelope": engine_envelope_service.ENVELOPE_FIELD_DISPLAY,
    "contour": engine_contour_service.CONTOUR_FIELD_DISPLAY, "channel": engine_channel_service.CHANNEL_FIELD_DISPLAY,
    "top": tuple((k, label, unit, scale, 1.0)
                 for k, (label, unit, scale) in engine_sensitivity_service._TOP_DISPLAY.items()),
}


@pytest.mark.parametrize("table", SHOWN)
def test_a_shown_number_is_the_si_value_over_its_unit(table):
    for key, (unit, scale, _spec) in SHOWN[table].items():
        assert scale == pytest.approx(1.0 / UNITS[unit][0], rel=1e-14), (table, key)


@pytest.mark.parametrize("block", TYPED)
def test_a_typed_number_times_its_unit_is_the_si_value(block):
    for key, _label, unit, scale, step in TYPED[block]:
        assert scale == pytest.approx(UNITS[unit][0], rel=1e-14), (block, key)
        assert step > 0.0


def test_the_shown_unit_measures_the_same_thing_as_the_rows_own():
    for si, (unit, _scale, _spec) in engine_concept_service._UNIT_DISPLAY.items():
        assert UNITS[unit][1] == UNITS[si][1], si
    for quantities, table in ((SIZING_QUANTITIES, chamber_sizing_service.DISPLAY),
                              (GEOMETRY_QUANTITIES, chamber_geometry_service.DISPLAY)):
        assert {q.key for q in quantities} == set(table)


CYCLES = [CyclePreference.GAS_GENERATOR, cycles.EXPANDER, cycles.STAGED, cycles.FULL, None]


@pytest.mark.parametrize("cycle", CYCLES)
def test_a_record_has_the_same_rows_whether_its_inputs_are_stated_or_not(stub_gateway, cycle):
    """One row for the engine or one per branch: the same in both, and in the page's units."""
    known = agreement_tests.recorded(cycle, power=cycles.TWO if cycle is cycles.FULL else
                                     cycles.RICH if cycle is cycles.STAGED else None)
    base = concept_tests.chain(concept_tests.replace(
        concept_tests.BASE, cycle=cycle,
        feed=agreement_tests.FeedArchitecture.PUMP_FED if cycle is not None else
        agreement_tests.FeedArchitecture.PRESSURE_FED), with_feed=False, fuel=agreement_tests.FUEL)
    bare = concept_tests.record(base, ConceptInputs(
        turbopump=TurbopumpInputs(fuel_stages=1.0) if cycle is not None else TurbopumpInputs()))
    assert [x.id for x in bare.rows] == [x.id for x in known.rows]
    assert len({x.id for x in known.rows}) == len(known.rows)
    for r in (bare, known):
        for x in r.rows:
            shown = engine_concept_service._display(x)
            if x.value is not None:
                assert UNITS[shown[0]][1] == UNITS[x.unit][1], x.id
    pairs = {(x.group, x.key) for x in known.rows if x.branch}
    for group, key in pairs:
        assert {x.branch for x in known.rows if (x.group, x.key) == (group, key)} == {"oxidiser", "fuel"}, key
    assert sum(x.state is RowState.UNRESOLVED for x in known.rows) < sum(
        x.state is RowState.UNRESOLVED for x in bare.rows)
