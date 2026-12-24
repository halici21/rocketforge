"""V1: the phases of one record agree with each other.

``audit`` recomputes each balance from the record's rows alone. It calls no RocketForge relation, so it
is a second opinion on how the phases are joined, not on one phase's own equation.
"""

from __future__ import annotations

import math
import pathlib
import re
from dataclasses import fields, replace

import pytest
import test_engine_closed_cycle as cycles
import test_engine_concept as concept_tests
import test_engine_power as power_tests
import test_engine_turbopump as pump_tests
import test_injector as injector_tests

from rocketforge.application.analysis import engine_agreement_service as agreement
from rocketforge.engine.concept import ConceptInputs, RowState
from rocketforge.engine.contour import ContourInputs
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.cooling_channel import ChannelInputs
from rocketforge.engine.envelope import EnvelopeInputs
from rocketforge.engine.power import PowerInputs
from rocketforge.engine.requirement import CyclePreference, FeedArchitecture
from rocketforge.engine.turbopump import TurbopumpInputs

BAR, G0 = 1.0e5, 9.80665
BRANCHES = ("oxidiser", "fuel")
GG = CyclePreference.GAS_GENERATOR
EXPANDER, STAGED, FULL = cycles.EXPANDER, cycles.STAGED, cycles.FULL
requires_real = cycles.requires_real
FUEL = cycles.with_jacket(concept_tests.FUEL)
COOLING = replace(cycles.COOLING, coolant_cp=None, inlet_pressure=130 * BAR, inlet_temperature=125.0)


def recorded(cycle=GG, ox=concept_tests.OX, fuel=FUEL, power=None, pump=None, cooling=COOLING):
    pumped = cycle is not None
    c = concept_tests.chain(replace(
        concept_tests.BASE, cycle=cycle,
        feed=FeedArchitecture.PUMP_FED if pumped else FeedArchitecture.PRESSURE_FED),
        with_feed=False, ox=ox, fuel=fuel)
    return concept_tests.record(c, ConceptInputs(
        power=power or (power_tests.POWER if pumped else PowerInputs()),
        turbopump=pump or (pump_tests.PUMP if pumped else TurbopumpInputs()), cooling=cooling))


def codes(r):
    return [w.code for w in agreement.agreement_warnings(r)]


# ===========================================================================
# 1. the balances of a whole record
# ===========================================================================

def audit(r) -> dict[str, float]:
    """Relative error of each balance whose terms are all known."""
    found = {}

    def v(key):
        row = r.row(key)
        return row.value if row is not None and row.known else None

    def check(name, fn, target, *needs):
        terms = [v(k) for k in (*needs, target)]
        if None not in terms:
            got, want = fn(*terms[:-1]), terms[-1]
            found[name] = abs(got - want) / max(abs(got), abs(want), 1e-300)

    check("chamber mass", lambda a, b: a + b, "chamber.mass_flow",
          "chamber.oxidiser_mass_flow", "chamber.fuel_mass_flow")
    check("mixture ratio", lambda a, b: a / b, "requirement.oxidiser_fuel_ratio",
          "chamber.oxidiser_mass_flow", "chamber.fuel_mass_flow")
    check("chamber pressure", lambda m, c, a: m * c / a, "requirement.chamber_pressure",
          "chamber.mass_flow", "chamber.characteristic_velocity", "chamber.throat_area")
    check("engine mass", lambda a, b: a + b, "cycle.engine_flow",
          "cycle.pump_flow.oxidiser", "cycle.pump_flow.fuel")
    for b in BRANCHES:
        closed = r.row(f"cycle.pump_discharge_pressure.{b}") is not None
        check(f"pressure {b}", lambda out, rise: out - rise, f"cycle.pump_inlet_pressure.{b}",
              f"cycle.pump_discharge_pressure.{b}" if closed else f"injector.required_pressure.{b}",
              f"cycle.pump_pressure_rise.{b}")
        check(f"pump work {b}", lambda m, h, e: m * G0 * h / e, f"cycle.pump_power.{b}",
              f"cycle.pump_flow.{b}", f"cycle.pump_head.{b}", f"cycle.pump_efficiency.{b}")
        check(f"orifice {b}", lambda c, a, d, p: c * a * math.sqrt(2.0 * d * p), f"chamber.{b}_mass_flow",
              f"injector.discharge_coefficient.{b}", f"injector.flow_area.{b}", f"injector.density.{b}",
              f"injector.pressure_drop.{b}")
        check(f"torque {b}", lambda p, n: p / n, f"turbopump.pump_torque.{b}",
              f"cycle.pump_power.{b}", f"turbopump.pump_speed.{b}")
        check(f"pump volume {b}", lambda q, d: q * d, f"cycle.pump_flow.{b}",
              f"turbopump.volume_flow.{b}", f"turbopump.inlet_density.{b}")
    kicks = sum(v(f"cycle.kick_pump_power.{b}") or 0.0 for b in BRANCHES)
    if r.row("cycle.turbine_power.fuel") is None:
        check("shaft", lambda a, b, e: (a + b + kicks) / e, "cycle.turbine_power",
              "cycle.pump_power.oxidiser", "cycle.pump_power.fuel", "cycle.mechanical_efficiency")
    else:
        for b in BRANCHES:
            check(f"shaft {b}", lambda a, e: a / e, f"cycle.turbine_power.{b}",
                  f"cycle.pump_power.{b}", "cycle.mechanical_efficiency")
    coolant = r.inputs.cooling.coolant
    if coolant is not None:
        check("jacket pressure", lambda i, loss: i - loss, "cooling.coolant_outlet_pressure",
              "cooling.coolant_inlet_pressure", f"injector.cooling_jacket_loss.{coolant}")
        check("jacket mass", lambda x, m: x * m, "cooling.coolant_flow",
              "cooling.coolant_share", f"chamber.{coolant}_mass_flow")
        check("jacket to turbine", lambda p: p, "cycle.turbine_inlet_pressure",
              "cooling.coolant_outlet_pressure")
    check("chamber energy", lambda q, w, m: (q + w) / m, "closure.enthalpy_gain",
          "closure.jacket_heat_returned", "closure.shaft_power_retained", "chamber.mass_flow")
    return found


#: cycle, its power inputs, and the balances that must have been checked
CASES = {
    "gas generator": (GG, power_tests.POWER, {"engine mass", "shaft", "torque fuel"}),
    "staged": (STAGED, replace(cycles.RICH, drive_mixture_ratio=0.45, preburner_share=1.0),
               {"engine mass", "shaft", "torque fuel"}),
    "full flow": (FULL, replace(cycles.TWO, drive_mixture_ratio=0.45, oxidiser_mixture_ratio=30.0),
                  {"engine mass", "shaft oxidiser", "shaft fuel"}),
}


@pytest.mark.parametrize("name", CASES)
def test_the_balances_close_with_stub_gas(stub_gateway, name):
    cycle, power, needed = CASES[name]
    power = cycles.TWO if cycle is FULL else power      # the stub gas needs another oxidiser-rich side
    found = audit(recorded(cycle, power=power, cooling=CoolingInputs()))
    assert needed | {"chamber mass", "chamber pressure", "orifice fuel"} <= set(found)
    assert max(found.values()) < 1e-9, found


@requires_real
@pytest.mark.parametrize("name", CASES)
def test_the_balances_close_with_the_real_providers(name):
    cycle, power, needed = CASES[name]
    found = audit(recorded(cycle, power=power))
    assert needed | {"pump volume oxidiser", "pump volume fuel", "jacket pressure", "jacket mass"} <= set(found)
    assert max(found.values()) < 1e-9, found


@requires_real
def test_the_balances_close_for_a_hydrogen_expander():
    sized = concept_tests.trade_and_sizing(
        replace(concept_tests.BASE, thrust=7.5e4, feed=FeedArchitecture.PUMP_FED, cycle=EXPANDER),
        replace(injector_tests.IDEAL, chamber_pressure=30 * BAR))
    trade = sized[0].with_selection("sutton-o2-h2")
    point, _ = concept_tests.sizing_service.operating_point(trade, stale=False)
    definition, _ = concept_tests.sizing_service.build_definition(
        point, concept_tests.sizing_service.SizingSettings())
    sizing = concept_tests.sizing_service.solve_sizing(definition)
    injector = injector_tests.study(sizing, concept_tests.OX, replace(FUEL, density=70.8))
    c = concept_tests.Chain(trade, sizing, concept_tests.geometry(sizing), injector, None)
    r = concept_tests.record(c, ConceptInputs(power=cycles.PUMPS, cooling=replace(
        COOLING, wall_temperature=700.0, cooled_area_ratio=20.0, inlet_temperature=32.0,
        inlet_pressure=90 * BAR)))
    found = audit(r)
    assert {"shaft", "jacket to turbine", "chamber energy", "engine mass"} <= set(found)
    assert max(found.values()) < 1e-6, found            # the loop is iterated with the real fluid
    assert codes(r) == []


def test_the_audit_sees_a_broken_record(stub_gateway):
    """The control: a check that cannot fail proves nothing."""
    r = recorded(cooling=CoolingInputs())
    rows = tuple(replace(x, value=x.value * 1.001) if x.key == "pump_power" and x.branch == "fuel" else x
                 for x in r.rows)
    found = audit(replace(r, rows=rows))
    assert {k for k, e in found.items() if e > 1e-6} == {"pump work fuel", "torque fuel", "shaft"}


# ===========================================================================
# 2. the propellant as stored
# ===========================================================================

@requires_real
def test_the_stored_propellant_is_at_its_boiling_point():
    """CEA's liquid oxygen and methane are at their normal boiling points: 1.01325 bar, by definition."""
    r = recorded()
    for branch, density in (("oxidiser", 1141.0), ("fuel", 422.6)):     # the LIQ-6 numbers of the test chain
        assert r.row(f"closure.stored_vapour_pressure.{branch}").value == pytest.approx(101325.0, rel=0.01)
        assert r.row(f"closure.stored_density.{branch}").value == pytest.approx(density, rel=0.005)
        assert "pump inlet pressure" in r.row(f"closure.stored_density.{branch}").note


@requires_real
def test_the_stored_density_of_a_pressure_fed_branch_is_at_the_required_pressure():
    r = recorded(None, cooling=CoolingInputs())
    row = r.row("closure.stored_density.fuel")
    assert "LIQ-6's required pressure" in row.note
    assert row.value > 430.0                            # compressed to 124 bar; 422.5 at 1 bar


def test_without_a_fluid_model_the_rows_say_so_and_nothing_is_claimed(stub_gateway, monkeypatch):
    monkeypatch.setattr(agreement, "coolant_fluid", lambda _propellant: None)
    r = recorded(fuel=replace(FUEL, density=900.0), pump=TurbopumpInputs(), cooling=CoolingInputs())
    for key in ("stored_density", "stored_vapour_pressure"):
        row = r.row(f"closure.{key}.fuel")
        assert row.state is RowState.UNRESOLVED and "no fluid model" in row.reason
    assert codes(r) == []


# ===========================================================================
# 3. one contradiction at a time
# ===========================================================================

POWER, PUMP = power_tests.POWER, pump_tests.PUMP


@requires_real
def test_a_record_that_agrees_has_no_warning():
    assert codes(recorded()) == []
    assert codes(recorded(None, cooling=replace(COOLING, inlet_pressure=110 * BAR))) == []


@requires_real
@pytest.mark.parametrize("change, code", [
    (dict(ox=replace(concept_tests.OX, density=700.0)), "DENSITY_DIFFERS_FROM_FLUID_MODEL"),
    (dict(fuel=replace(FUEL, density=900.0)), "DENSITY_DIFFERS_FROM_FLUID_MODEL"),
    (dict(fuel=replace(FUEL, density=900.0), pump=TurbopumpInputs()), "DENSITY_DIFFERS_FROM_FLUID_MODEL"),
    (dict(cycle=None, fuel=replace(concept_tests.FUEL, density=900.0), cooling=CoolingInputs()),
     "DENSITY_DIFFERS_FROM_FLUID_MODEL"),
    (dict(pump=replace(PUMP, fuel_inlet_temperature=105.0)), "PUMP_INLET_BELOW_STORAGE_TEMPERATURE"),
    (dict(power=replace(POWER, fuel_inlet_pressure=0.2 * BAR)), "PUMP_INLET_NOT_LIQUID"),
    (dict(power=replace(POWER, oxidiser_inlet_pressure=0.9 * BAR), pump=TurbopumpInputs()),
     "PUMP_INLET_NOT_LIQUID"),
    # warmer than the storage: a gas at 3 bar, although the stored propellant is a liquid there
    (dict(pump=replace(PUMP, fuel_inlet_temperature=140.0)), "PUMP_INLET_NOT_LIQUID"),
    # colder than the storage: a liquid at 0.7 bar, where the stored propellant would boil
    (dict(power=replace(POWER, fuel_inlet_pressure=0.7 * BAR), pump=replace(PUMP, fuel_inlet_temperature=100.0)),
     "PUMP_INLET_BELOW_STORAGE_TEMPERATURE"),
    (dict(pump=TurbopumpInputs(), cooling=replace(COOLING, inlet_temperature=100.0)),
     "COOLANT_INLET_BELOW_STORAGE_TEMPERATURE"),
    (dict(cycle=None, cooling=replace(COOLING, inlet_pressure=400 * BAR)), "COOLANT_INLET_ABOVE_SUPPLY"),
    (dict(power=replace(POWER, exhaust_impulse=500.0)), "EXHAUST_IMPULSE_ABOVE_ENERGY_LIMIT"),
])
def test_each_contradiction_gives_its_one_warning(change, code):
    assert codes(recorded(**change)) == [code]


@requires_real
def test_the_limits_sit_where_the_document_puts_them():
    real = recorded().row("turbopump.inlet_density.fuel").value
    for factor, want in ((0.951, []), (1.049, []), (0.949, ["DENSITY_DIFFERS_FROM_FLUID_MODEL"]),
                         (1.051, ["DENSITY_DIFFERS_FROM_FLUID_MODEL"])):
        assert codes(recorded(fuel=replace(FUEL, density=real * factor))) == want
    stored = recorded().row("requirement.fuel_temperature").value
    for shift, want in ((-0.9, []), (-1.1, ["PUMP_INLET_BELOW_STORAGE_TEMPERATURE"]), (3.0, [])):
        assert codes(recorded(pump=replace(PUMP, fuel_inlet_temperature=stored + shift))) == want
    needs = recorded(None).row("injector.required_pressure.fuel").value
    for factor, want in ((1.0, []), (1.001, ["COOLANT_INLET_ABOVE_SUPPLY"])):
        assert codes(recorded(None, cooling=replace(COOLING, inlet_pressure=needs * factor))) == want


def test_the_exhaust_limit_by_hand(stub_gateway):
    r = recorded(cooling=CoolingInputs(), pump=TurbopumpInputs())
    cp, left = r.row("cycle.turbine_gas_cp").value, r.row("cycle.turbine_exit_temperature").value
    most = (2.0 * cp * left) ** 0.5 / G0
    for factor, want in ((0.999, []), (1.001, ["EXHAUST_IMPULSE_ABOVE_ENERGY_LIMIT"])):
        power = replace(POWER, exhaust_impulse=most * factor)
        got = codes(recorded(power=power, cooling=CoolingInputs(), pump=TurbopumpInputs()))
        assert [c for c in got if c.startswith("EXHAUST")] == want


@requires_real
def test_a_pressure_fed_coolant_may_be_stated_as_it_is_injected():
    """The orifice of a cooled branch sees the heated propellant, so that density is a correct input."""
    heated = recorded(None, cooling=replace(COOLING, inlet_pressure=110 * BAR))
    injected = heated.row("closure.injection_density.fuel").value
    assert injected < 0.9 * heated.row("closure.stored_density.fuel").value
    fuel = replace(FUEL, density=injected)
    assert codes(recorded(None, fuel=fuel, cooling=replace(COOLING, inlet_pressure=110 * BAR))) == []
    # with no jacket heat nobody knows the density at the orifice, so nothing is said of it
    unknown = recorded(None, fuel=fuel, cooling=CoolingInputs(coolant="fuel"))
    assert not unknown.row("closure.injection_density.fuel").known and codes(unknown) == []
    # the pump of a pump-fed engine never sees it
    assert codes(recorded(fuel=fuel)) == ["DENSITY_DIFFERS_FROM_FLUID_MODEL"]


def test_the_page_lists_these_warnings_with_the_others(stub_gateway):
    from types import SimpleNamespace

    from rocketforge.application.analysis.engine_concept_controller import EngineConceptController

    r = recorded(power=replace(POWER, exhaust_impulse=5000.0), cooling=CoolingInputs(), pump=TurbopumpInputs())
    shown = [w.code for w in EngineConceptController._warnings(SimpleNamespace(_record=r))]
    assert "EXHAUST_IMPULSE_ABOVE_ENERGY_LIMIT" in shown


# ===========================================================================
# 4. nothing stated is left out of the register
# ===========================================================================

def test_every_stated_input_has_a_class_in_the_register():
    text = (pathlib.Path(__file__).resolve().parents[2]
            / "docs/engineering/design/V1_PHASE_AGREEMENT.md").read_text(encoding="utf-8")
    register = text.split("## 3.")[1].split("## 4.")[0]
    listed = set(re.findall(r"`([a-z_]+\.[a-z_]+)`", register))
    stated = {f"{name}.{f.name}" for name, cls in (
        ("power", PowerInputs), ("turbopump", TurbopumpInputs), ("cooling", CoolingInputs),
        ("channel", ChannelInputs), ("contour", ContourInputs), ("envelope", EnvelopeInputs))
        for f in fields(cls)}
    assert stated == listed
