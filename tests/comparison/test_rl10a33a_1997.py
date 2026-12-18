"""VAL-1: NASA's 1997 model of the RL10A-3-3A, as a case. No provider is needed.

What is pinned here is the report's own printed data, how its tables check one another, and what the cases may
conclude: differences only, never a verdict. No value computed by RocketForge appears in this file.
"""

from __future__ import annotations

import ast
import inspect
import math

import pytest

from rocketforge.comparison import COMPARED, ObservedQuantity, SourceKind, compare, to_canonical
from rocketforge.comparison import rl10a33a_1997 as rl10
from rocketforge.comparison.cases import CaseOrigin

MODEL, TEST = rl10.RL10A33A_1997, rl10.RL10A33A_TEST_HEAT


# --- units ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("unit, expected, canonical", [
    ("in/s", 0.0254, "m/s"), ("Btu/lb", 2326.0, "J/kg"), ("Btu/s", 1055.05585262, "W"),
    ("lb/s", 0.45359237, "kg/s"), ("in^2", 6.4516e-4, "m^2"),
    ("lb/ft^3", 16.018463373960142, "kg/m^3"), ("lbf*in", 0.1129848290276167, "N*m"),
    ("ft", 0.3048, "m"), ("in", 0.0254, "m"), ("m", 1.0, "m"),
])
def test_the_new_units_have_their_defined_values(unit, expected, canonical):
    value, si, _dimension = to_canonical(1.0, unit)
    assert value == pytest.approx(expected, rel=1e-14) and si == canonical


def test_a_torque_is_not_an_energy_and_a_power_is_not_a_flow():
    assert len({to_canonical(1.0, u)[2] for u in ("lbf*in", "Btu/lb", "Btu/s", "lb/s", "in^2", "ft")}) == 6


# --- the print checks itself ---------------------------------------------------------------------------------------

def test_the_throat_diameter_of_table_2_5_1_is_a_radius():
    assert math.pi * 2.47 ** 2 == pytest.approx(rl10.OVERALL["throat_area_in2"], rel=2e-3)
    assert math.pi * 2.47 ** 2 / 4.0 < 0.3 * rl10.OVERALL["throat_area_in2"]


def test_the_two_prints_of_c_star_agree_only_in_feet():
    assert rl10.OVERALL["ideal_cstar_in_per_s"] / 12.0 == pytest.approx(7824.0, abs=0.5)


def test_each_pump_row_is_one_machine():
    """head x flow / efficiency is torque x speed: five printed numbers, one equation."""
    densities = {"fuel_stage_1": rl10.FUEL["pump_inlet"].density, "fuel_stage_2": rl10.FUEL["interstage"].density,
                 "oxidiser": rl10.OXIDISER["pump_inlet"].density}
    for name, pump in rl10.PUMPS.items():
        flow = pump.volume_flow * 231.0 / 1728.0 / 60.0 * densities[name]       # lb/s
        shaft = pump.torque / 12.0 * pump.speed * math.pi / 30.0                # ft lbf/s
        assert pump.head * flow / pump.efficiency == pytest.approx(shaft, rel=2e-3), name


def test_each_printed_head_is_the_pressure_rise_over_the_inlet_density():
    """LIQ-16: the printed heads are Δp/ρ at each stage's inlet, to 0.04 %: a constant-density head."""
    ends = {"fuel_stage_1": (rl10.FUEL["pump_inlet"], rl10.FUEL["interstage"]),
            "fuel_stage_2": (rl10.FUEL["interstage"], rl10.FUEL["pump_discharge"]),
            "oxidiser": (rl10.OXIDISER["pump_inlet"], rl10.OXIDISER["pump_discharge"])}
    for name, (inlet, exit_) in ends.items():
        rise = (exit_.total_pressure - inlet.total_pressure) * 144.0 / inlet.density     # ft
        assert rise == pytest.approx(rl10.PUMPS[name].head, rel=4e-4), name


def test_the_impellers_belong_to_the_other_point():
    """Tables 2.2.1 and 2.3.1 are at O/F 5.26: heads and speeds near, not equal to, Table 6.1.1's."""
    for name, impeller in rl10.IMPELLERS.items():
        pump = rl10.PUMPS[name]
        assert impeller.head != pump.head or impeller.speed != pump.speed
        assert impeller.head == pytest.approx(pump.head, rel=0.01) and impeller.speed == pytest.approx(
            pump.speed, rel=0.002)
    assert rl10.IMPELLERS["fuel_stage_1"].diameter == rl10.IMPELLERS["fuel_stage_2"].diameter == 7.07


def test_the_jacket_row_is_the_enthalpy_rise_of_its_stations():
    inlet, outlet = rl10.FUEL["jacket_inlet"], rl10.FUEL["jacket_exit"]
    assert (outlet.total_enthalpy - inlet.total_enthalpy) * inlet.flow == pytest.approx(
        rl10.JACKET["heat_btu_per_s"], rel=1e-4)
    assert outlet.total_temperature - inlet.total_temperature == pytest.approx(
        rl10.JACKET["temperature_rise_r"], abs=0.1)
    assert inlet.total_pressure - outlet.total_pressure == pytest.approx(rl10.JACKET["pressure_drop_psi"], abs=0.05)


def test_the_turbine_row_is_its_stations():
    inlet = rl10.FUEL["turbine_inlet"]
    turbine = rl10.TURBINE
    assert inlet.total_pressure / turbine["exit_static_pressure_psia"] == pytest.approx(turbine["pressure_ratio"],
                                                                                        rel=5e-4)
    shaft = turbine["torque_lbf_in"] / 12.0 * turbine["speed_rpm"] * math.pi / 30.0 / 778.169       # Btu/s
    assert turbine["enthalpy_drop_btu_per_lb"] * inlet.flow == pytest.approx(shaft, rel=5e-3)
    assert rl10.FUEL["jacket_exit"].flow - inlet.flow == pytest.approx(turbine["bypass_lb_per_s"], abs=1e-3)


def test_the_impulse_is_thrust_over_chamber_flow_and_the_flows_give_the_mixture_ratio():
    fuel, lox = rl10.FUEL["injector_plenum"].flow, rl10.OXIDISER["injector_plenum"].flow
    assert rl10.OVERALL["thrust_lbf"] / (fuel + lox) == pytest.approx(rl10.OVERALL["specific_impulse_s"], rel=3e-4)
    assert lox / fuel == pytest.approx(rl10.OVERALL["oxidiser_fuel_ratio"], rel=3e-4)


def test_the_contour_runs_from_the_injector_to_the_exit_and_narrows_to_the_throat():
    x = [node for node, _ratio in rl10.CONTOUR]
    assert x == sorted(x) and len(x) == 16
    ahead = [ratio for node, ratio in rl10.CONTOUR if node < 0.0]
    behind = [ratio for node, ratio in rl10.CONTOUR if node > 0.0]
    assert ahead == sorted(ahead, reverse=True) and behind == sorted(behind)
    assert all(1.0 < ratio < rl10.OVERALL["area_ratio"] for _node, ratio in rl10.CONTOUR)


# --- the cases -----------------------------------------------------------------------------------------------------

def test_the_model_is_an_independent_code_and_the_figure_is_an_experiment():
    assert MODEL.source_kind is SourceKind.INDEPENDENT_CODE and TEST.source_kind is SourceKind.EXPERIMENT
    for case in (MODEL, TEST):
        assert case.origin is CaseOrigin.IMPORTED and not case.allows_verdict and case.tolerance_rel is None
        assert "19970010379" in case.source and "TM-107318" in case.source and case.missing


def test_the_case_holds_the_numbers_of_the_tables():
    """One transcription: each quantity is the same number as the table it came from."""
    printed = {q.key: q.value for q in MODEL.quantities}
    assert {name: printed[f"pump_torque:{name}"] for name in rl10.PUMPS} == {
        name: pump.torque for name, pump in rl10.PUMPS.items()}
    assert printed["pump_discharge_pressure:fuel"] == rl10.FUEL["pump_discharge"].total_pressure
    assert printed["turbine_inlet_pressure"] == rl10.FUEL["turbine_inlet"].total_pressure
    assert printed["turbine_flow"] == rl10.FUEL["turbine_inlet"].flow
    assert printed["turbine_specific_work"] == rl10.TURBINE["enthalpy_drop_btu_per_lb"]
    assert printed["turbine_exit_temperature"] == rl10.TURBINE["exit_temperature_r"]
    assert printed["turbine_torque"] == rl10.TURBINE["torque_lbf_in"]
    assert printed["jacket_exit_temperature"] == rl10.FUEL["jacket_exit"].total_temperature
    assert printed["jacket_heat"] == rl10.JACKET["heat_btu_per_s"]
    assert printed["jacket_pressure_drop"] == rl10.JACKET["pressure_drop_psi"]
    assert printed["maximum_wall_temperature"] == rl10.JACKET["maximum_metal_temperature_r"]
    assert printed["chamber_temperature"] == rl10.OVERALL["combustion_temperature_r"]
    assert printed["characteristic_velocity"] == rl10.OVERALL["ideal_cstar_in_per_s"]
    assert printed["vacuum_specific_impulse"] == rl10.OVERALL["specific_impulse_s"]
    assert printed["fuel_flow"] == rl10.FUEL["injector_plenum"].flow
    assert printed["oxidiser_flow"] == rl10.OXIDISER["injector_plenum"].flow
    assert printed["throat_area"] == rl10.OVERALL["throat_area_in2"]
    assert {name: printed[f"pump_head:{name}"] for name in rl10.PUMPS} == {
        name: pump.head for name, pump in rl10.PUMPS.items()}
    stations = {"fuel_stage_1": (rl10.FUEL["pump_inlet"], rl10.FUEL["interstage"]),
                "fuel_stage_2": (rl10.FUEL["interstage"], rl10.FUEL["pump_discharge"]),
                "oxidiser": (rl10.OXIDISER["pump_inlet"], rl10.OXIDISER["pump_discharge"])}
    for name, (inlet, exit_) in stations.items():
        assert printed[f"pump_exit_temperature:{name}"] == exit_.total_temperature
        assert printed[f"pump_work:{name}"] == pytest.approx(exit_.total_enthalpy - inlet.total_enthalpy, abs=1e-9)


def test_the_test_heats_rise_with_mixture_ratio_as_the_text_says():
    """Page 123: the total heat pick-up increased by 6.4 % over the test range of 4.7 to 5.7."""
    heats = [q.value for q in TEST.quantities]
    assert [q.key for q in TEST.quantities] == [rl10.heat_key(r) for r in rl10.TEST_MIXTURE_RATIOS]
    assert heats == sorted(heats)
    assert heats[-1] / heats[0] - 1.0 == pytest.approx(0.064, abs=0.006)
    assert all(q.uncertainty == 40.0 for q in TEST.quantities)


@pytest.mark.parametrize("case", [MODEL, TEST], ids=["model", "test"])
@pytest.mark.parametrize("scale", [1.0, 1.5, 0.1])
def test_no_difference_is_judged_whatever_its_size(case, scale):
    found = compare(case, {q.key: ObservedQuantity(q.key, q.value * scale, q.unit) for q in case.quantities})
    assert found.verdict == COMPARED and {row.verdict for row in found.rows} == {COMPARED}
    assert all(row.bound is None and row.rel_diff == pytest.approx(scale - 1.0) for row in found.rows)


def test_the_case_module_reaches_no_solver():
    tree = ast.parse(inspect.getsource(rl10))
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {"__future__", "types", "typing", "cases"}
