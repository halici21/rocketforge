"""VAL-3: the rules of the F-1 and SSME comparison (``VAL3_F1_SSME_COMPARISON.md`` §4-§5).

The steps run with a burner and a fluid that have closed forms, so nothing here holds a value of the real comparison.
The last test runs the real one when both providers are installed, and asserts structure only.
"""

from __future__ import annotations

import ast
import inspect
import math
from types import SimpleNamespace

import pytest

from rocketforge.application.analysis import fluid_property_provider as fluids
from rocketforge.application.analysis import sp8107_comparison as val3
from rocketforge.application.analysis.thermochemistry_provider import availability
from rocketforge.comparison import COMPARED
from rocketforge.comparison import sp8107_1974 as sp8107
from rocketforge.core.result import Solution, Status
from rocketforge.engine.requirement import AmbientMode, CyclePreference
from rocketforge.engineering.power_cycle import LoopError
from rocketforge.physics.fluids import (
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)

PSI, LB, HP, G0 = 0.45359237 * 9.80665 / 0.0254 ** 2, 0.45359237, 745.6998715822702, 9.80665
LB_FT3 = LB / 0.3048 ** 3
requires_real = pytest.mark.skipif(not (availability().usable and fluids.availability().is_usable),
                                   reason="NASA CEA or CoolProp is not installed")


def burner(engine, ratio, pressure, gain):
    """T rises with O/F and with the pumps' work; cp and gamma are round."""
    return 300.0 + 1000.0 * ratio + gain / 10000.0, 8000.0, 1.36


def no_chamber(requirement, settings, pair):
    raise val3.ChainRefused("no chamber")


class Liquid:
    """ρ = ρ0 (1 + κ p) − b T, so density falls with T and rises with p; h = cp T + p/ρ."""

    cp, b = {"PARAHYDROGEN": 9800.0, "OXYGEN": 1700.0}, {"PARAHYDROGEN": 0.1, "OXYGEN": 5.0}
    kappa = {"PARAHYDROGEN": 2.0e-9, "OXYGEN": 1.0e-9}

    def evaluate(self, request):
        name, t, p = request.fluid.name, request.temperature, request.pressure
        base = {"PARAHYDROGEN": 72.0, "OXYGEN": 1600.0}[name]
        rho = base * (1.0 + self.kappa[name] * p) - self.b[name] * t
        values = {FluidProperty.SPECIFIC_ENTHALPY: self.cp[name] * t + p / rho, FluidProperty.DENSITY: rho,
                  FluidProperty.SPECIFIC_HEAT_CP: self.cp[name]}
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=p, phase=FluidPhase.LIQUID,
            provenance=FluidPropertyProvenance("liquid", "Test liquid", library_version="1"), values=values,
            statuses={q: PropertyStatus.AVAILABLE if q in values else PropertyStatus.NOT_REQUESTED
                      for q in FluidProperty}))


def observed(comparison):
    return {row.key: row.observed for row in comparison.rows}


# --- pumps ---------------------------------------------------------------------------------------------------------

def test_the_pump_rows_are_worked_from_the_print():
    """H = Δp/(ρ g), P = m g H/η, in printed units."""
    rows = val3._constant_density("ssme")
    first, second = sp8107.PUMPS["ssme"]["oxidiser"], sp8107.PUMPS["ssme"]["oxidiser_second_stage"]
    power = 0.0
    for name, pump in (("oxidiser", first), ("oxidiser_second_stage", second)):
        head = (pump.discharge_pressure - pump.inlet_pressure) * 144.0 / pump.density      # ft
        assert rows[f"pump_head:{name}"] == (pytest.approx(head * 0.3048, rel=1e-12), "m")
        power += head * pump.flow / pump.efficiency / 550.0 * HP
    assert rows["pump_power:oxidiser"] == (pytest.approx(power, rel=1e-12), "W")
    assert "pump_power:oxidiser_second_stage" not in rows


def test_the_inlet_temperature_gives_the_printed_density():
    pump = sp8107.PUMPS["ssme"]["fuel"]
    pressure, density = pump.inlet_pressure * PSI, pump.density * LB_FT3
    found = val3.inlet_temperature(Liquid(), "LH2", density, pressure)
    assert found == pytest.approx((72.0 * (1.0 + 2.0e-9 * pressure) - density) / 0.1, rel=1e-8)


def test_rp1_has_no_real_head_and_says_so():
    rows, refused = val3._real_propellant("f1", Liquid())
    assert set(rows) == {"pump_head:oxidiser", "pump_power:oxidiser"}
    assert refused == ["fuel pump of the real propellant: RP-1 has no fluid model"]


def test_the_real_head_is_not_the_constant_density_one():
    rows, refused = val3._real_propellant("ssme", Liquid())
    pump = sp8107.PUMPS["ssme"]["fuel"]
    assert refused == []
    assert rows["pump_head:fuel"][0] < val3._constant_density("ssme")["pump_head:fuel"][0]
    assert rows["pump_power:fuel"][0] == pytest.approx(
        pump.flow * LB * G0 * rows["pump_head:fuel"][0] / pump.efficiency, rel=1e-9)


# --- the drive gas -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("engine, name", [("f1", "both"), ("ssme", "oxidiser"), ("ssme", "fuel")])
def test_the_drive_gas_has_the_printed_temperature_with_the_pump_work_in_it(engine, name):
    turbine, pumps = sp8107.TURBINES[engine][name], sp8107.PUMPS[engine]
    gas = val3.drive_gas(engine, turbine, burner)
    target = (turbine.inlet_temperature - 32.0) / 1.8 + 273.15
    assert gas.temperature == pytest.approx(target, rel=1e-12)

    def work(pump):
        return (pump.discharge_pressure - pump.inlet_pressure) * PSI / (pump.density * LB_FT3 * pump.efficiency)

    oxidiser = sum(work(p) for key, p in pumps.items() if key.startswith("oxidiser"))
    gain = (gas.ratio * oxidiser + work(pumps["fuel"])) / (1.0 + gas.ratio)
    assert 300.0 + 1000.0 * gas.ratio + gain / 10000.0 == pytest.approx(target, abs=1e-3)


GASES = {name: val3.DriveGasState(0.9, 1000.0, 8000.0, 1.36) for name in ("oxidiser", "fuel")}
KEROSENE = {"both": val3.DriveGasState(0.4, 1060.0, 2700.0, 1.12)}


def _work(turbine, gas):
    return turbine.efficiency * gas.cp * gas.temperature * (
        1.0 - turbine.pressure_ratio ** (-(gas.gamma - 1.0) / gas.gamma))


def test_the_f1_turbine_carries_both_pumps_at_the_computed_flow():
    turbine, pumps, gas = sp8107.TURBINES["f1"]["both"], sp8107.PUMPS["f1"], KEROSENE["both"]
    rows = val3._f1_drive(KEROSENE)
    assert rows["turbine_power"] == (pytest.approx(171.8 * LB * _work(turbine, gas), rel=1e-12), "W")
    # chamber flows are the printed ones less the printed drive flow's shares; the pumps then carry the computed flow
    drive, power = rows["turbine_flow"][0], 0.0
    for pump, share in ((pumps["oxidiser"], 0.4 / 1.4), (pumps["fuel"], 1.0 / 1.4)):
        flow = pump.flow * LB + share * (drive - 171.8 * LB)
        power += flow * (pump.discharge_pressure - pump.inlet_pressure) * PSI / (pump.density * LB_FT3 * pump.efficiency)
    assert drive * _work(turbine, gas) * 52300.0 / 52900.0 == pytest.approx(power, rel=1e-12)


def test_the_ssme_turbines_and_the_oxygen_they_burn():
    rows, turbines = val3._ssme_drive(GASES), sp8107.TURBINES["ssme"]
    for name in ("oxidiser", "fuel"):
        assert rows[f"turbine_power:{name}"][0] == pytest.approx(
            turbines[name].flow * LB * _work(turbines[name], GASES[name]), rel=1e-12)
    assert rows["turbine_power"][0] == pytest.approx(
        rows["turbine_power:oxidiser"][0] + rows["turbine_power:fuel"][0], rel=1e-12)
    assert rows["preburner_oxidiser_flow"] == (pytest.approx((63.3 + 159.0) * LB * 0.9 / 1.9, rel=1e-12), "kg/s")


@pytest.mark.parametrize("cp, higher", [(12000.0, "fuel"), (6000.0, "oxidiser")])
def test_the_loop_balances_each_shaft_and_keeps_the_printed_losses(cp, higher):
    """Either preburner can be the one that sets the pumps' discharge."""
    gases = GASES | {"oxidiser": GASES["oxidiser"]._replace(cp=cp)}
    turbines, pumps = sp8107.TURBINES["ssme"], sp8107.PUMPS["ssme"]
    heads = {name: 0.8 * p.head * 0.3048 for name, p in pumps.items()}
    rows = {key: value for key, (value, _unit) in val3._ssme_loop(gases, heads).items()}
    inlet = {name: rows[f"turbine_inlet_pressure:{name}"] for name in turbines}
    assert max(inlet, key=inlet.get) == higher
    assert rows["pump_discharge_pressure:fuel"] == pytest.approx(
        max(inlet["fuel"] + (6981.0 - 5820.0) * PSI, inlet["oxidiser"] + (6981.0 - 5880.0) * PSI), rel=1e-12)
    assert rows["pump_discharge_pressure:oxidiser_second_stage"] == pytest.approx(
        max(inlet["fuel"] + (8491.0 - 5820.0) * PSI, inlet["oxidiser"] + (8491.0 - 5880.0) * PSI), rel=1e-12)
    discharge = {"oxidiser": 5174.0 * PSI, "fuel": rows["pump_discharge_pressure:fuel"],
                 "oxidiser_second_stage": rows["pump_discharge_pressure:oxidiser_second_stage"]}
    for shaft, names in (("fuel", ("fuel",)), ("oxidiser", ("oxidiser", "oxidiser_second_stage"))):
        turbine, needed = turbines[shaft], 0.0
        for name in names:
            pump = pumps[name]
            per_pascal = G0 * heads[name] / ((pump.discharge_pressure - pump.inlet_pressure) * PSI)
            needed += pump.flow * LB / pump.efficiency * per_pascal * (discharge[name] - pump.inlet_pressure * PSI)
        ratio = inlet[shaft] / (turbine.inlet_pressure / turbine.pressure_ratio * PSI)
        given = _work(turbine._replace(pressure_ratio=ratio), gases[shaft]) * turbine.flow * LB
        assert given == pytest.approx(needed, rel=1e-9), shaft


# --- the record's inputs -------------------------------------------------------------------------------------------

def test_the_f1_states_what_the_tables_print():
    requirement, settings, inputs = val3.stated_inputs("f1", KEROSENE)
    power = inputs.power
    assert requirement.cycle is CyclePreference.GAS_GENERATOR
    assert requirement.environment.mode is AmbientMode.SEA_LEVEL
    assert requirement.thrust == pytest.approx(1_522_000.0 * LB * G0, rel=1e-12)
    drive = 171.8
    assert requirement.mixture_ratio.value == pytest.approx(
        (4070.0 - drive * 0.4 / 1.4) / (1715.0 - drive / 1.4), rel=1e-12)
    assert power.drive_mixture_ratio == pytest.approx(0.4, rel=1e-12)
    assert power.mechanical_efficiency == pytest.approx(52300.0 / 52900.0, rel=1e-12)
    assert (power.turbine_efficiency, power.turbine_pressure_ratio) == (0.605, 16.4)
    assert power.drive_pressure == pytest.approx(920.0 * PSI, rel=1e-12)
    assert settings["fuel"].pressure_drop == pytest.approx((1856.0 - 1122.0) * PSI, rel=1e-12)
    assert settings["oxidiser"].pressure_drop == pytest.approx((1600.0 - 1122.0) * PSI, rel=1e-12)
    assert power.issues() == ()


def test_the_ssme_states_one_mean_machine():
    requirement, settings, inputs = val3.stated_inputs("ssme", GASES)
    power = inputs.power
    assert requirement.cycle is CyclePreference.STAGED_COMBUSTION
    assert requirement.environment.mode is AmbientMode.VACUUM
    assert requirement.mixture_ratio.value == 6.0
    # total work over total ideal work
    assert power.turbine_efficiency == pytest.approx(103800.0 / (27400.0 / 0.729 + 76400.0 / 0.790), rel=1e-12)
    assert power.preburner_share == pytest.approx((63.3 + 159.0) / 1.9 / 160.5, rel=1e-12)
    assert power.preburner_drop == pytest.approx((6981.0 - 5820.0) / 5820.0, rel=1e-12)
    assert settings["fuel"].pressure_drop == pytest.approx((5820.0 / 1.56 - 3237.0) * PSI, rel=1e-12)
    assert power.mechanical_efficiency == 1.0 and power.issues() == ()


class NamedRows:
    """A record whose every row holds its own name as the unit."""

    def row(self, row_id):
        return SimpleNamespace(value=1.0, unit=row_id)


def test_each_row_is_read_from_its_own_place_in_the_record():
    read = {engine: {key: unit for key, (_value, unit) in val3.recorded(engine, NamedRows()).items()}
            for engine in ("f1", "ssme")}
    branches = {f"{row}:{branch}": f"cycle.{row}.{branch}" for row in ("pump_head", "pump_power", "pump_flow")
                for branch in ("oxidiser", "fuel")}
    assert read["f1"] == branches | {"turbine_power": "cycle.turbine_power", "turbine_flow": "cycle.turbine_flow"}
    # the staged cycle's "drive pressure" is the pressure at its one turbine's inlet
    assert read["ssme"] == {
        "pump_flow:fuel": "cycle.pump_flow.fuel", "pump_power:fuel": "cycle.pump_power.fuel",
        "turbine_power": "cycle.turbine_power", "turbine_inlet_pressure:fuel": "cycle.drive_pressure",
        "pump_discharge_pressure:fuel": "cycle.pump_discharge_pressure.fuel",
        "preburner_oxidiser_flow": "cycle.kick_pump_flow.oxidiser"}


# --- the run -------------------------------------------------------------------------------------------------------

def test_a_step_that_cannot_run_says_why_and_stops_no_other():
    def no_gas(*_args):
        raise val3.ChainRefused("no burner")

    out = val3.run_f1_comparison(fluids=Liquid(), burner=no_gas, basis_for=no_chamber)
    assert out.pumps is not None and out.real_pumps is not None
    assert out.drive is out.record is out.real_loop is out.concept is None and out.drive_ratios == {}
    assert any("no burner" in reason for reason in out.refused)

    out = val3.run_ssme_comparison(fluids=Liquid(), burner=burner, basis_for=no_chamber)
    assert out.drive is not None and set(out.drive_ratios) == {"oxidiser", "fuel"} and out.record is None
    assert "record: no chamber" in out.refused


def test_a_loop_that_does_not_close_leaves_the_turbines(monkeypatch):
    def open_loop(gases, heads=None):
        raise LoopError("does not close")

    monkeypatch.setattr(val3, "_ssme_loop", open_loop)
    out = val3.run_ssme_comparison(fluids=Liquid(), burner=burner, basis_for=no_chamber)
    assert "turbine_power" in observed(out.drive) and out.real_loop is None
    assert {"loop: does not close", "loop of the real propellant: does not close"} <= set(out.refused)


def test_the_real_loop_uses_the_real_heads(monkeypatch):
    seen = []
    monkeypatch.setattr(val3, "_ssme_loop", lambda gases, heads=None: seen.append(heads) or {})
    val3.run_ssme_comparison(fluids=Liquid(), burner=burner, basis_for=no_chamber)
    real, _refused = val3._real_propellant("ssme", Liquid())
    assert seen == [None, {name: real[f"pump_head:{name}"][0] for name in sp8107.PUMPS["ssme"]}]


def test_the_ssme_record_states_the_hydrogen_inlet_and_no_stages(monkeypatch):
    """T2: the record's hydrogen pump is the real one, at the temperature of the printed density."""
    seen, original = [], val3.stated_inputs
    monkeypatch.setattr(val3, "stated_inputs", lambda *args: seen.append(original(*args)[2].turbopump) or original(*args))
    for run in (val3.run_ssme_comparison, val3.run_f1_comparison):
        run(fluids=Liquid(), burner=burner, basis_for=no_chamber)
    pump = sp8107.PUMPS["ssme"]["fuel"]
    inlet = val3.inlet_temperature(Liquid(), "LH2", val3._si(pump.density, "lb/ft^3"),
                                   val3._si(pump.inlet_pressure, "psia"))
    assert seen == [val3.TurbopumpInputs(fuel_inlet_temperature=inlet), val3.TurbopumpInputs()]


def test_the_service_holds_no_verdict_and_no_result():
    """Printed values live in the case module; this one holds inputs and searches only."""
    numbers = {node.value for node in ast.walk(ast.parse(inspect.getsource(val3)))
               if isinstance(node, ast.Constant) and isinstance(node.value, float)}
    printed = {v for table in (sp8107.PUMPS, sp8107.TURBINES) for rows in table.values()
               for row in rows.values() for v in row if v is not None and v > 1.0}
    searched = {end for span in val3._INLET_RANGE.values() for end in span}        # K; 120 is also a flow
    assert not (numbers - searched) & printed


@requires_real
@pytest.mark.parametrize("engine", ["f1", "ssme"])
def test_the_real_comparison_reports_and_never_judges(engine, monkeypatch):
    run = {"f1": val3.run_f1_comparison, "ssme": val3.run_ssme_comparison}[engine]
    out = run()
    steps = [out.pumps, out.real_pumps, out.drive, out.record] + ([out.real_loop] if engine == "ssme" else [])
    for step in steps:
        assert step is not None and step.rows
        assert {row.verdict for row in step.rows} == {COMPARED}
        assert all(math.isfinite(row.observed) and row.observed > 0.0 for row in step.rows)
    # the record reaches the gas the drive step inferred: the printed temperature, at the F-1's stated state
    real = "one compression at the pump's efficiency" in out.concept.row("cycle.pump_head.fuel").note
    assert real is (engine == "ssme")
    if engine == "f1":
        assert out.concept.row("cycle.turbine_gas_temperature").value == pytest.approx(
            (1450.0 + 459.67) / 1.8, rel=1e-6)
        # no compared row reads the stated chamber shape
        monkeypatch.setattr(val3, "SHAPE", val3.SHAPE | {"characteristic_length": 3.0, "contraction_ratio": 2.0,
                                                          "converging_half_angle_deg": 40.0})
        assert observed(run().record) == observed(out.record)
