"""VAL-3: NASA SP-8107's F-1 and SSME rows, as cases. No provider is needed.

What is pinned here is the printed data, how the three tables check one another, and what the cases may conclude. No
value computed by RocketForge appears in this file.
"""

from __future__ import annotations

import ast
import inspect

import pytest

from rocketforge.comparison import COMPARED, ObservedQuantity, SourceKind, compare, to_canonical
from rocketforge.comparison import sp8107_1974 as sp8107

F1, SSME = sp8107.PUMPS["f1"], sp8107.PUMPS["ssme"]
CASES = (sp8107.F1_1974, sp8107.SSME_1973)
ROWS = [(engine, name) for engine, pumps in sp8107.PUMPS.items() for name in pumps]


def test_a_horsepower_is_550_foot_pounds_force_a_second():
    value, unit, dimension = to_canonical(1.0, "hp")
    assert (unit, dimension) == ("W", "power")
    assert value == pytest.approx(745.6998715822702, rel=1e-15)


def _flow(pump):
    """lb/s, from the volume flow and the density."""
    return pump.volume_flow * 231.0 / 1728.0 / 60.0 * pump.density


@pytest.mark.parametrize("engine, name", [r for r in ROWS if r[1] != "oxidiser_second_stage"])
def test_the_two_flows_of_a_pump_are_one(engine, name):
    pump = sp8107.PUMPS[engine][name]
    assert _flow(pump) == pytest.approx(pump.flow, rel=0.016)


def test_the_two_flows_of_the_second_stage_are_not():
    """120 lb/s is printed beside 633 gpm, which is 99 lb/s; the printed power fits 99 better."""
    first, second = SSME["oxidiser"], SSME["oxidiser_second_stage"]
    assert _flow(second) == pytest.approx(99.3, abs=0.1) and second.flow == 120.0

    def power(flow):
        return (first.head * first.flow / first.efficiency + second.head * flow / second.efficiency) / 550.0

    assert power(99.3) == pytest.approx(27400.0, rel=2e-3) and power(120.0) > 27700.0


@pytest.mark.parametrize("engine, name", [r for r in ROWS if r != ("ssme", "fuel")])
def test_a_printed_head_is_the_pressure_rise_over_the_printed_density(engine, name):
    pump = sp8107.PUMPS[engine][name]
    head = (pump.discharge_pressure - pump.inlet_pressure) * 144.0 / pump.density
    assert head == pytest.approx(pump.head, rel=0.025)


def test_the_hydrogen_head_of_the_ssme_is_not():
    """The one pump whose print allows for compression: 15 % below the constant-density head."""
    pump = SSME["fuel"]
    head = (pump.discharge_pressure - pump.inlet_pressure) * 144.0 / pump.density
    assert head / pump.head == pytest.approx(1.152, abs=1e-3)


def test_each_printed_power_is_head_times_flow_over_efficiency():
    def power(pump):
        return pump.head * pump.flow / pump.efficiency / 550.0

    for pump in (F1["oxidiser"], F1["fuel"], SSME["fuel"]):
        assert power(pump) == pytest.approx(pump.power, rel=0.02)
    assert power(SSME["oxidiser"]) + power(SSME["oxidiser_second_stage"]) == pytest.approx(27400.0, rel=0.02)


def test_the_efficiencies_are_the_printed_ones():
    """The powers above fit to 2 % only, so a digit of an efficiency could change unseen."""
    assert [p.efficiency for p in (*F1.values(), *SSME.values())] == [0.746, 0.726, 0.781, 0.696, 0.741]
    turbines = sp8107.TURBINES
    assert [t.efficiency for t in (*turbines["f1"].values(), *turbines["ssme"].values())] == [0.605, 0.729, 0.790]


def test_pumps_and_turbines_share_shafts():
    turbines = sp8107.TURBINES
    assert {p.speed for p in F1.values()} == {turbines["f1"]["both"].speed}
    assert SSME["oxidiser"].speed == SSME["oxidiser_second_stage"].speed == turbines["ssme"]["oxidiser"].speed
    assert SSME["fuel"].speed == turbines["ssme"]["fuel"].speed
    assert turbines["ssme"]["fuel"].power == SSME["fuel"].power
    assert F1["oxidiser"].power + F1["fuel"].power < turbines["f1"]["both"].power


def test_the_oxidiser_pump_of_the_ssme_passes_more_than_the_chamber_takes():
    assert SSME["oxidiser"].flow / SSME["fuel"].flow > 7.0 > sp8107.SSME_OXIDISER_FUEL_RATIO
    assert any("7.1 times" in text for text in sp8107.SSME_1973.missing)
    assert "pump_flow:oxidiser" not in {q.key for q in sp8107.SSME_1973.quantities}


def test_every_case_value_is_a_printed_one():
    printed = {v for table in (sp8107.PUMPS, sp8107.TURBINES) for rows in table.values()
               for row in rows.values() for v in row}
    for case in CASES:
        for quantity in case.quantities:
            assert quantity.value in printed or quantity.key in ("turbine_power", "pump_power:oxidiser"), quantity.key
    ssme = {q.key: q.value for q in sp8107.SSME_1973.quantities}
    assert ssme["turbine_power"] == 27400.0 + 76400.0 and ssme["pump_power:oxidiser"] == 27400.0


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_a_case_can_never_give_a_verdict(case):
    assert case.source_kind is SourceKind.INDEPENDENT_CODE and case.code.startswith("not stated")
    twice = {q.key: ObservedQuantity(q.key, 2.0 * q.value, q.unit) for q in case.quantities}
    result = compare(case, twice)
    assert {row.verdict for row in result.rows} == {COMPARED} and result.not_observed == ()


def test_the_module_reaches_no_solver():
    tree = ast.parse(inspect.getsource(sp8107))
    modules = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert modules == {"__future__", "types", "typing", "cases"}
