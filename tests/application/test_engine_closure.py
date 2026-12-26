"""LIQ-13: the energy and pressure at the injector, as rows of the concept ledger
(``LIQ13_ENERGY_CLOSURE.md``).

The chain is LIQ-7's test chain (O2/CH4, 1 MN, 100 bar) with the stub provider,
whose gas and expansions are test numbers and not CEA values, and with the
ideal-gas coolant of LIQ-10's tests. Expected values are worked here from the
upstream records and the other groups' rows with the document's formulas.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest

import test_engine_closed_cycle as cycles  # noqa: E402  (same directory)
import test_engine_concept as concept_tests  # noqa: E402
from test_engine_closed_cycle import (  # noqa: F401  (the fixture is used by name)
    BAR,
    COOLING,
    EXPANDER,
    FULL,
    JACKET,
    PUMPS,
    RICH,
    STAGED,
    TWO,
    C,
    NA,
    S,
    U,
    ideal_coolant,
    with_jacket,
)

from rocketforge.application.analysis import engine_closure_service as closure
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import fluid_property_provider as fluids
from rocketforge.application.analysis.engine_power_service import energy_note
from rocketforge.application.analysis.thermochemistry_provider import ProviderAvailability
from rocketforge.engine.concept import (
    CLOSURE_ROWS,
    GROUPS,
    ConceptInputs,
    ConceptRecord,
)
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.power import PowerInputs
from rocketforge.engine.requirement import CyclePreference, FeedArchitecture

G0 = 9.80665
GG = CyclePreference.GAS_GENERATOR
GENERATOR = replace(PUMPS, drive_mixture_ratio=0.35, drive_pressure=60 * BAR,
                    turbine_pressure_ratio=16.0, exhaust_impulse=100.0)
NO_POWER = PowerInputs()
BRANCHES = ("oxidiser", "fuel")


def cooled(cycle, feed=FeedArchitecture.PUMP_FED):
    """The test chain with a jacket on the fuel branch."""
    requirement = replace(concept_tests.BASE, feed=feed, cycle=cycle)
    return concept_tests.chain(requirement, with_feed=False, fuel=with_jacket(concept_tests.FUEL))


def recorded(c, power=NO_POWER, cooling=COOLING) -> ConceptRecord:
    return concept_tests.record(c, ConceptInputs(power=power, cooling=cooling))


def row(r, key, group="closure"):
    return r.row(f"{group}.{key}")


def value(r, key, group="closure"):
    found = row(r, key, group)
    assert found.known, (key, found.reason)
    return found.value


def flow(c, name="mass_flow"):
    return c.sizing.quantities[name]


# ===========================================================================
# the chamber's energy, cycle by cycle (§3.1)
# ===========================================================================

def test_a_gas_generator_keeps_its_own_pumping_by_hand(stub_gateway):
    c = cooled(GG)
    r = recorded(c, GENERATOR)
    heat = value(r, "heat_load", "cooling")
    discharge = {b: getattr(c.injector, b).quantities["required_pressure"] for b in BRANCHES}
    shaft = (flow(c, "oxidiser_mass_flow") * (discharge["oxidiser"] - 4 * BAR) / (1141.0 * 0.75)
             + flow(c, "fuel_mass_flow") * (discharge["fuel"] - 3 * BAR) / (422.6 * 0.70))
    gain = (heat + shaft) / flow(c)
    assert value(r, "jacket_heat_returned") == heat > 0.0
    assert value(r, "shaft_power_retained") == pytest.approx(shaft, rel=1e-12)
    assert value(r, "enthalpy_gain") == pytest.approx(gain, rel=1e-12)
    # the drive flow's share of the pump work leaves with the dumped gas
    pumps = sum(value(r, f"pump_power.{b}", "cycle") for b in BRANCHES)
    assert shaft < pumps
    # the stub: T + gain/cp, c* + gain/10^4, Ivac + 2 gain/10^4
    point = c.sizing.definition.point
    of, back = point.oxidiser_fuel_ratio, (flow(c, "area_ratio") * point.ambient_pressure
                                           / point.chamber_pressure)
    assert value(r, "injected_temperature") == pytest.approx(
        3000.0 + 100.0 * of + gain / (2000.0 + 10.0 * of), rel=1e-12)
    cstar = 1800.0 + 1e-4 * gain
    assert value(r, "injected_cstar") == pytest.approx(cstar, rel=1e-12)
    assert value(r, "injected_impulse") == pytest.approx(
        (3500.0 + 2e-4 * gain - back * cstar) / G0, rel=1e-12)
    assert value(r, "stored_cstar") == 1800.0
    assert value(r, "stored_impulse_equilibrium") == pytest.approx(
        (3500.0 - back * 1800.0) / G0, rel=1e-12)
    assert value(r, "stored_impulse_frozen") == pytest.approx(
        (3300.0 - back * 1700.0) / G0, rel=1e-12)
    assert back > 0.0                       # the design ambient is not vacuum in this chain
    assert {x.source for x in r.rows_of("closure")} == {"LIQ-13"}


def test_an_expander_returns_the_jacket_heat_less_the_bearing_loss(stub_gateway, ideal_coolant):
    c = cooled(EXPANDER)
    r = recorded(c, PUMPS)
    pumps = sum(value(r, f"pump_power.{b}", "cycle") for b in BRANCHES)
    assert value(r, "shaft_power_retained") == pytest.approx(-(1.0 / 0.98 - 1.0) * pumps, rel=1e-9)
    assert value(r, "enthalpy_gain") == pytest.approx(
        (value(r, "heat_load", "cooling") - (1.0 / 0.98 - 1.0) * pumps) / flow(c), rel=1e-12)


@pytest.mark.parametrize("cycle, power", [(STAGED, RICH), (FULL, TWO)])
def test_a_preburner_cycle_counts_every_pump_and_every_turbine(stub_gateway, cycle, power):
    c = cooled(cycle)
    r = recorded(c, power)
    spent = [x.value for x in r.rows_of("cycle") if x.key in ("pump_power", "kick_pump_power")
             and x.state is C]
    assert len(spent) == (3 if cycle is STAGED else 2)
    assert value(r, "shaft_power_retained") == pytest.approx(
        -(1.0 / 0.98 - 1.0) * sum(spent), rel=1e-8)


def test_a_pressure_fed_engine_has_no_shaft_but_keeps_its_jacket_heat(stub_gateway):
    c = cooled(None, FeedArchitecture.PRESSURE_FED)
    r = recorded(c)
    assert row(r, "shaft_power_retained").state is NA
    assert value(r, "enthalpy_gain") == pytest.approx(
        value(r, "heat_load", "cooling") / flow(c), rel=1e-12)
    assert value(r, "injected_impulse") > value(r, "stored_impulse_equilibrium")


def test_an_engine_without_a_jacket_gains_nothing_and_both_limits_meet(stub_gateway):
    c = concept_tests.chain(replace(concept_tests.BASE, feed=FeedArchitecture.PRESSURE_FED,
                                    cycle=None), with_feed=False)
    r = recorded(c, cooling=CoolingInputs())
    heat = row(r, "jacket_heat_returned")
    assert heat.state is NA and heat.reason == closure.NO_JACKET
    assert value(r, "enthalpy_gain") == 0.0
    assert value(r, "injected_impulse") == value(r, "stored_impulse_equilibrium")
    for b in BRANCHES:
        for key in ("injection_temperature", "injection_density", "injection_area"):
            assert row(r, f"{key}.{b}").state is NA, (key, b)
    assert "LIQ-6's density holds" in row(r, "injection_density.fuel").reason


#: what is missing -> words in the reason of the energy rows
MISSING = [
    (GG, GENERATOR, {"coolant": None}, "coolant not stated"),
    (GG, GENERATOR, {"wall_temperature": None}, "no heat load from LIQ-9 (gas-side wall"),
    (GG, replace(GENERATOR, fuel_pump_efficiency=None), {}, "fuel pump: efficiency not stated"),
    (GG, replace(GENERATOR, oxidiser_inlet_pressure=None), {},
     "oxidiser pump: pump inlet pressure not stated"),
    (STAGED, replace(RICH, mechanical_efficiency=None), {}, "pressure loop is not closed"),
    (EXPANDER, replace(PUMPS, turbine_efficiency=None), {}, "balance is not closed"),
    (CyclePreference.AUTO, NO_POWER, {}, "cycle open in LIQ-2"),
]


@pytest.mark.parametrize("cycle, power, change, words", MISSING)
def test_an_unknown_term_leaves_the_gain_open_and_is_named(stub_gateway, ideal_coolant, cycle,
                                                           power, change, words):
    r = recorded(cooled(cycle), power, replace(COOLING, **change))
    for key in ("enthalpy_gain", "injected_temperature", "injected_cstar", "injected_impulse"):
        assert row(r, key).state is U and words in row(r, key).reason, key
    # what does not need the gain is still there
    for key in ("stored_cstar", "stored_impulse_equilibrium", "stored_impulse_frozen",
                "combustion_pressure_ratio", "injector_face_pressure"):
        assert value(r, key) > 0.0, key


def test_a_gas_generators_gain_does_not_wait_for_its_turbine(stub_gateway):
    """The chamber flow's own pumping is known before the drive flow is."""
    whole = recorded(cooled(GG), GENERATOR)
    open_turbine = recorded(cooled(GG), replace(GENERATOR, turbine_efficiency=None))
    assert row(open_turbine, "turbine_flow", "cycle").state is U
    assert value(open_turbine, "enthalpy_gain") == value(whole, "enthalpy_gain")


# ===========================================================================
# the preburner (§3.3)
# ===========================================================================

@pytest.mark.parametrize("cycle, power, suffix, ratio", [
    (STAGED, RICH, "", 0.35), (STAGED, replace(RICH, drive_mixture_ratio=10.0), "", 10.0),
    (FULL, TWO, ".fuel", 0.35), (FULL, TWO, ".oxidiser", 10.0)])
def test_the_jacket_heat_enters_the_preburner_with_its_share_of_the_fuel(stub_gateway, cycle,
                                                                         power, suffix, ratio):
    c = cooled(cycle)
    hot, cold = recorded(c, power), recorded(c, power, replace(COOLING, coolant=None))
    key = f"turbine_gas_temperature{suffix}"
    gap = value(hot, key, "cycle") - value(cold, key, "cycle")
    share = 1.0 / (1.0 + ratio)                       # of fuel, in this preburner's gas
    heat = value(hot, "heat_load", "cooling") / flow(c, "fuel_mass_flow")
    cp = 2000.0 + 10.0 * ratio
    # the pumps then work a little less, so the gap is not the jacket's alone
    assert gap == pytest.approx(share * heat / cp, rel=0.03)
    note = row(hot, key, "cycle").note
    assert "kJ/kg of pump work and jacket heat" in note and "left out" not in note
    note = row(cold, key, "cycle").note
    assert "kJ/kg of pump work" in note and "hotter: jacket heat (coolant not stated" in note


def test_a_stated_gas_takes_no_gain(stub_gateway):
    stated = replace(RICH, gas_temperature=900.0, gas_cp=3700.0, gas_gamma=1.15)
    r = recorded(cooled(STAGED), stated)
    assert value(r, "turbine_gas_temperature", "cycle") == 900.0 and stub_gateway.gains == []


def test_the_pages_own_words_say_the_same_as_the_rows():
    """The section notes said until LIQ-13 that pump work and jacket heat were left out."""
    from rocketforge.application.analysis.engine_concept_controller import POWER_SECTIONS

    for cycle in (GG, STAGED, FULL):
        words = POWER_SECTIONS[cycle][1]
        assert "leave out" not in words and "leaves out" not in words and "hotter" not in words
        assert "counts the work of the pumps" in words or "the pump work and the jacket" in words


def test_the_note_names_what_is_counted_and_what_is_not():
    assert energy_note(0.0, "pump work") == ""
    assert energy_note(44320.0, "pump work") == "the propellants bring 44.32 kJ/kg of pump work"
    assert energy_note(0.0, "pump work", ["a", "b"]) == "left out, so the real gas is hotter: a, b"
    assert energy_note(2000.0, "pump work", ["a"]) == (
        "the propellants bring 2 kJ/kg of pump work; left out, so the real gas is hotter: a")


# ===========================================================================
# the streams at the injector (§3.4)
# ===========================================================================

def area_by_hand(c, branch, density):
    q = getattr(c.injector, branch).quantities
    return flow(c, f"{branch}_mass_flow") / (
        q["discharge_coefficient"] * math.sqrt(2.0 * density * q["pressure_drop"]))


def at_injector(c, branch):
    return 100 * BAR + getattr(c.injector, branch).quantities["pressure_drop"]


def test_the_heated_coolant_by_hand(stub_gateway, ideal_coolant):
    """The whole branch takes the heat, whatever share of it passes the jacket."""
    c = cooled(GG)
    for share in (1.0, 0.5):
        r = recorded(c, GENERATOR, replace(COOLING, coolant_cp=None, coolant_share=share))
        t = 120.0 + value(r, "heat_load", "cooling") / flow(c, "fuel_mass_flow") / 3500.0
        rho = at_injector(c, "fuel") / (2500.0 * t)
        assert value(r, "injection_temperature.fuel") == pytest.approx(t, rel=1e-9)
        assert value(r, "injection_density.fuel") == pytest.approx(rho, rel=1e-9)
        assert value(r, "injection_area.fuel") == pytest.approx(area_by_hand(c, "fuel", rho),
                                                                rel=1e-9)
        assert row(r, "injection_density.oxidiser").state is NA


def test_the_coolant_is_taken_from_its_inlet_to_the_injectors_pressure(stub_gateway, ideal_coolant,
                                                                        monkeypatch):
    """An ideal gas has the same h at any pressure, so the pressures are read off the call."""
    asked, real = [], closure.coolant_outlet
    monkeypatch.setattr(closure, "coolant_outlet",
                        lambda *a, **k: asked.append(k) or real(*a, **k))
    c = cooled(GG)
    assert value(recorded(c, GENERATOR, replace(COOLING, coolant_cp=None)),
                 "injection_temperature.fuel") > 120.0
    assert [(k["inlet_pressure"], k["outlet_pressure"]) for k in asked] == [
        (COOLING.inlet_pressure, at_injector(c, "fuel"))]


def test_an_expanders_turbine_takes_its_work_from_the_coolant(stub_gateway, ideal_coolant):
    c = cooled(EXPANDER)
    r = recorded(c, PUMPS, replace(COOLING, coolant_cp=None))
    heat = value(r, "heat_load", "cooling") - value(r, "turbine_power", "cycle")
    assert value(r, "injection_temperature.fuel") == pytest.approx(
        120.0 + heat / flow(c, "fuel_mass_flow") / 3500.0, rel=1e-9)
    assert "after the turbine" in row(r, "injection_temperature.fuel").note
    # between the turbine exit and the jacket outlet, because some coolant bypasses the turbine
    assert (value(r, "turbine_exit_temperature", "cycle")
            < value(r, "injection_temperature.fuel")
            < value(r, "coolant_outlet_temperature", "cooling"))


def test_a_stated_cp_gives_a_temperature_and_no_density(stub_gateway):
    c = cooled(GG)
    r = recorded(c, GENERATOR)
    t = 120.0 + value(r, "heat_load", "cooling") / flow(c, "fuel_mass_flow") / 3500.0
    assert value(r, "injection_temperature.fuel") == pytest.approx(t, rel=1e-12)
    for key in ("injection_density.fuel", "injection_area.fuel"):
        assert row(r, key).state is U and "gives no density" in row(r, key).reason


def test_a_turbine_exhaust_arrives_as_its_gas(stub_gateway, stub_gas_constant):
    c = cooled(STAGED)
    r = recorded(c, replace(RICH, preburner_share=1.0))
    t = value(r, "turbine_exit_temperature", "cycle")
    rho = at_injector(c, "fuel") / (stub_gas_constant * t)
    assert value(r, "injection_temperature.fuel") == t
    assert value(r, "injection_density.fuel") == pytest.approx(rho, rel=1e-9)
    assert value(r, "injection_area.fuel") == pytest.approx(area_by_hand(c, "fuel", rho), rel=1e-9)
    assert row(r, "injection_temperature.oxidiser").state is NA     # its liquid is not heated
    # the mixture of exhaust and bypass has no model
    r = recorded(c, RICH)
    assert row(r, "injection_density.fuel").reason == closure.BYPASS
    # an oxidiser-rich preburner: the fuel goes to the injector from the jacket, not as exhaust
    r = recorded(c, replace(RICH, drive_mixture_ratio=10.0, preburner_share=1.0))
    assert value(r, "injection_temperature.oxidiser") == value(r, "turbine_exit_temperature",
                                                               "cycle")
    assert "mixed with the rest of its branch" in row(r, "injection_temperature.fuel").note


def test_both_streams_of_a_full_flow_engine_are_gas(stub_gateway, stub_gas_constant):
    c = cooled(FULL)
    r = recorded(c, TWO)
    for b in BRANCHES:
        t = value(r, f"turbine_exit_temperature.{b}", "cycle")
        assert value(r, f"injection_temperature.{b}") == t
        assert value(r, f"injection_density.{b}") == pytest.approx(
            at_injector(c, b) / (stub_gas_constant * t), rel=1e-9), b


def test_a_stream_that_is_not_known_says_why(stub_gateway, ideal_coolant, monkeypatch):
    fluid = replace(COOLING, coolant_cp=None)
    c = cooled(GG)

    def reason(cooling=fluid, power=GENERATOR, engine=c):
        found = row(recorded(engine, power, cooling), "injection_temperature.fuel")
        assert found.state is U
        return found.reason

    assert reason(replace(fluid, coolant=None)) == closure.NO_COOLANT
    assert "no heat load from LIQ-9" in reason(replace(fluid, wall_temperature=None))
    assert "coolant inlet temperature not stated" in reason(replace(fluid, inlet_temperature=None))
    assert "coolant inlet pressure not stated" in reason(replace(fluid, inlet_pressure=None))
    assert "balance is not closed" in reason(power=replace(PUMPS, turbine_efficiency=None),
                                             engine=cooled(EXPANDER))
    assert "preburner O/F not stated" in reason(
        power=replace(RICH, drive_mixture_ratio=None), engine=cooled(STAGED))
    with monkeypatch.context() as patch:
        patch.setattr(closure, "coolant_fluid", lambda _propellant: None)
        assert "no fluid model for LCH4" in reason()
    absent = fluids.FluidProviderAvailability(installed=False, label="x", library_version="",
                                              backend="", detail="Install it.")
    monkeypatch.setattr(fluids, "availability", lambda: absent)
    assert "no fluid model is installed. Install it." in reason()


# ===========================================================================
# the expansions (§4) and the pressure loss (§5)
# ===========================================================================

def test_one_record_makes_three_expansions_at_the_sized_point(stub_gateway):
    c = cooled(GG)
    r = recorded(c, GENERATOR)
    point = c.sizing.definition.point
    asked = [(ratio, frozen, gain) for _q, ratio, frozen, gain in stub_gateway.expansions]
    area = flow(c, "area_ratio")
    assert asked == [(area, False, 0.0), (area, True, 0.0),
                     (area, False, value(r, "enthalpy_gain"))]
    for request, *_rest in stub_gateway.expansions:
        assert request.of_mass == point.oxidiser_fuel_ratio
        assert request.chamber_pressure == point.chamber_pressure
        assert request.fuel.temperature == point.fuel_temperature
        assert request.oxidiser.temperature == point.oxidiser_temperature
    assert "LIQ-13 expansions" in r.provenance


def test_without_the_provider_only_the_expansions_are_open(gateway, stub_gateway):
    c = cooled(None, FeedArchitecture.PRESSURE_FED)
    gateway._provider = None
    gateway._availability = ProviderAvailability(status="not_installed", usable=False)
    r = recorded(c)
    for key in ("stored_cstar", "stored_impulse_equilibrium", "stored_impulse_frozen"):
        assert "NASA CEA expansion" in row(r, key).reason, key
    assert value(r, "combustion_pressure_ratio") < 1.0
    assert "LIQ-13 expansions" not in r.provenance


def test_an_expansion_that_does_not_converge_gives_no_number(stub_gateway, monkeypatch):
    c = cooled(None, FeedArchitecture.PRESSURE_FED)
    monkeypatch.setattr(stub_gateway, "rocket_expansion", lambda *_a, **_k: None, raising=False)
    r = recorded(c)
    for key in ("stored_cstar", "stored_impulse_frozen", "injected_cstar", "injected_impulse"):
        assert row(r, key).state is U and "did not converge" in row(r, key).reason, key


def test_the_injector_face_is_above_the_nozzles_total_pressure(stub_gateway):
    from rocketforge.engineering.chamber_geometry import combustion_pressure_ratio

    c = cooled(GG)
    r = recorded(c, GENERATOR)
    point = c.sizing.definition.point
    gamma = c.trade.candidate(point.pair_key).metrics[f"gamma_{point.gamma_basis}"]
    want = combustion_pressure_ratio(gamma, 3.0)
    assert value(r, "combustion_pressure_ratio") == want < 1.0
    assert value(r, "injector_face_pressure") == pytest.approx(100 * BAR / want, rel=1e-15)


# ===========================================================================
# what does not move, the record and the page
# ===========================================================================

def test_the_group_is_whole_and_changes_no_upstream_row(stub_gateway):
    c = cooled(GG)
    plain = recorded(c, GENERATOR, replace(COOLING, coolant=None))
    r = recorded(c, GENERATOR)
    want = [f"closure.{key}" + (f".{b}" if b else "") for key, _l, _u, branched in CLOSURE_ROWS
            for b in (BRANCHES if branched else ("",))]
    assert [x.id for x in r.rows_of("closure")] == want
    assert list(dict.fromkeys(x.group for x in r.rows)) == [
        key for key, _title in GROUPS                    # LIQ-14's, LIQ-15's and LIQ-16's, when stated
        if key not in ("contour", "channel", "turbopump")]
    for group in ("requirement", "chamber", "injector", "cycle", "mass"):
        assert r.rows_of(group) == plain.rows_of(group), group
    # a gas generator is fed ahead of the jacket, so its gas does not know the coolant
    assert value(r, "turbine_gas_temperature", "cycle") == value(
        plain, "turbine_gas_temperature", "cycle")


def test_version_six_round_trips_and_its_number_must_match(stub_gateway):
    r = recorded(cooled(GG), GENERATOR)
    payload = json.loads(r.to_json())
    assert payload["version"] == r.schema_version == 6
    assert ConceptRecord.from_json(r.to_json()) == r
    with pytest.raises(cycles.RequirementFormatError, match="content is version 6, not 5"):
        ConceptRecord.from_dict({**payload, "version": 5})


def test_the_page_says_what_each_number_is(stub_gateway):
    r = recorded(cooled(GG), GENERATOR)
    shown = {x["rowKey"]: x for x in service.ledger_rows(r)}
    first = shown["closure.stored_vapour_pressure"]
    assert first["firstInGroup"] and first["groupTitle"] == "Energy and pressure at the injector"
    heat = shown["closure.jacket_heat_returned"]
    assert heat["rowUnit"] == "MW" and heat["rowValue"] == format(
        value(r, "jacket_heat_returned") * 1e-6, ",.4g")
    gain = shown["closure.enthalpy_gain"]
    assert (gain["rowUnit"], gain["rowValue"]) == ("kJ/kg", format(
        value(r, "enthalpy_gain") * 1e-3, ",.1f"))
    assert "upper limit" in shown["closure.injected_impulse"]["rowReason"]
    assert "is not changed" in shown["closure.stored_impulse_equilibrium"]["rowReason"]
    assert "not from this pressure" in shown["closure.injector_face_pressure"]["rowReason"]
    streams = shown["closure.injection_temperature"]
    assert streams["branched"] and streams["oxState"] == "Not applicable"
    assert streams["fuelState"] == "Computed"
    # one branch has a reason and the other a note: both are on the page, each by its name
    assert streams["rowReason"] == (
        f"Oxidiser: {closure.STORED_LIQUID} · Fuel: {row(r, 'injection_temperature.fuel').note}")
    assert "stated mean cp" in streams["rowReason"] and streams["rowNote"] == ""


@cycles.requires_real
def test_the_rows_with_the_real_providers(gateway):
    """Order only: no engine's value is used here."""
    gateway._availability = gateway._provider = None
    r = recorded(cooled(GG), replace(GENERATOR, drive_mixture_ratio=0.3),
                 replace(COOLING, coolant_cp=None))
    assert (value(r, "stored_impulse_frozen") < value(r, "stored_impulse_equilibrium")
            < value(r, "injected_impulse"))
    assert value(r, "stored_cstar") < value(r, "injected_cstar")
    assert value(r, "injected_temperature") > value(r, "chamber_temperature", "requirement")
    assert value(r, "injection_density.fuel") < value(r, "density.fuel", "injector")
    assert value(r, "injection_area.fuel") > value(r, "flow_area.fuel", "injector")
    assert "NASA CEA" in r.provenance["LIQ-13 expansions"]
    assert row(r, "density.fuel", "injector").state is S and JACKET > 0.0


# ===========================================================================
# heat the wall cannot give (LIQ-9 §3.4)
# ===========================================================================

def cp_for_outlet(c, temperature):
    """The stated cp at which the test jacket's coolant leaves at ``temperature``."""
    heat = value(recorded(c), "heat_load", "cooling")
    return heat / (flow(c, "fuel_mass_flow") * (temperature - COOLING.inlet_temperature))


def test_heat_that_would_take_the_coolant_past_the_wall_is_not_returned(stub_gateway):
    c = cooled(GG)
    below = recorded(c, GENERATOR, replace(COOLING, coolant_cp=cp_for_outlet(c, 799.9)))
    above = recorded(c, GENERATOR, replace(COOLING, coolant_cp=cp_for_outlet(c, 800.1)))
    assert value(below, "jacket_heat_returned") == value(below, "heat_load", "cooling")
    assert row(below, "injected_impulse").known
    assert value(above, "heat_load", "cooling") == value(below, "heat_load", "cooling")
    for key in ("jacket_heat_returned", "enthalpy_gain", "injected_impulse", "injected_cstar",
                "injected_temperature", "injection_temperature.fuel"):
        assert row(above, key).state is U and "not below the most heat" in row(above, key).reason, key
    # what does not depend on that heat stays
    for key in ("shaft_power_retained", "stored_impulse_equilibrium", "injector_face_pressure"):
        assert value(above, key) == value(below, key), key


def test_heat_that_nothing_shows_the_coolant_to_take_is_not_returned(stub_gateway):
    r = recorded(cooled(GG), GENERATOR, replace(COOLING, inlet_temperature=None))
    assert row(r, "heat_load", "cooling").known
    assert row(r, "jacket_heat_returned").reason == (
        "LIQ-9 does not show that the coolant takes its heat load "
        "(coolant inlet temperature not stated)")
    assert row(r, "injected_impulse").state is U


def test_an_expander_does_not_run_on_a_coolant_hotter_than_its_wall(stub_gateway, ideal_coolant):
    c = cooled(EXPANDER)
    good = recorded(c, PUMPS, replace(COOLING, coolant_cp=cp_for_outlet(c, 799.9)))
    bad = recorded(c, PUMPS, replace(COOLING, coolant_cp=cp_for_outlet(c, 800.1)))
    assert row(good, "turbine_flow", "cycle").known
    for key in ("turbine_gas_temperature", "turbine_flow", "turbine_power"):
        assert not row(bad, key, "cycle").known, key
    assert "not below the most heat" in row(bad, "turbine_gas_temperature", "cycle").reason


def test_a_preburner_leaves_out_heat_the_coolant_cannot_take(stub_gateway):
    c = cooled(STAGED)
    r = recorded(c, RICH, replace(COOLING, coolant_cp=cp_for_outlet(c, 800.1)))
    assert "jacket heat (LIQ-9's heat load" in row(r, "turbine_gas_temperature", "cycle").note
