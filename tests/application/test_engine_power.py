"""LIQ-8: the gas-generator power balance in the concept ledger
(``LIQ8_POWER_BALANCE.md`` §8).

The chain is the LIQ-7 test chain (O2/CH4, 1 MN, 100 bar) with a gas-generator
requirement and the stub provider, whose drive gas is a test number and not a
CEA value. Expected values are worked here from the upstream records with the
design document's formulas, not read through the service.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)
import test_injector as injector_tests  # noqa: E402

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis.thermochemistry_provider import availability
from rocketforge.engine.concept import ConceptInputs, ConceptRecord, RowState
from rocketforge.engine.power import GAS_FIELDS, POWER_FIELDS, PowerInputs
from rocketforge.engine.requirement import CyclePreference, FeedArchitecture, RequirementFormatError

BAR, G0 = 1.0e5, 9.80665
GG = replace(concept_tests.BASE, feed=FeedArchitecture.PUMP_FED,
             cycle=CyclePreference.GAS_GENERATOR)
POWER = PowerInputs(
    oxidiser_inlet_pressure=4 * BAR, fuel_inlet_pressure=3 * BAR, oxidiser_pump_efficiency=0.70,
    fuel_pump_efficiency=0.65, mechanical_efficiency=0.98, turbine_efficiency=0.55,
    turbine_pressure_ratio=16.0, drive_mixture_ratio=0.35, drive_pressure=60 * BAR,
    temperature_limit=1000.0, exhaust_impulse=100.0)
requires_cea = pytest.mark.skipif(not availability().usable, reason="NASA CEA is not installed")


@pytest.fixture()
def gg(stub_gateway):
    return concept_tests.chain(GG, with_feed=False)


def recorded(c, power=POWER, **inputs) -> ConceptRecord:
    return concept_tests.record(c, ConceptInputs(power=power, **inputs))


def value(r: ConceptRecord, key: str) -> float:
    row = r.row(f"cycle.{key}")
    assert row.known, (key, row.reason)
    return row.value


def test_the_balance_by_hand_from_the_upstream_records(gg, stub_gas_constant):
    r = recorded(gg)
    sizing, injector = gg.sizing, gg.injector
    dp_ox = injector.oxidiser.quantities["required_pressure"] - 4 * BAR
    dp_f = injector.fuel.quantities["required_pressure"] - 3 * BAR
    assert dp_ox == pytest.approx(124.5 * BAR) and dp_f == pytest.approx(120.5 * BAR)
    k_ox, k_f = dp_ox / (1141.0 * 0.70), dp_f / (422.6 * 0.65)
    # the stub's drive gas at O/F 0.35, with the pump work its propellants bring (LIQ-13 §3.3)
    cp = 2000.0 + 3.5
    t = 3000.0 + 35.0 + (0.35 * k_ox + k_f) / 1.35 / cp
    gamma = cp / (cp - stub_gas_constant)
    work = 0.55 * cp * t * (1.0 - 16.0 ** (-(gamma - 1.0) / gamma))
    m_ox, m_f = sizing.quantities["oxidiser_mass_flow"], sizing.quantities["fuel_mass_flow"]
    drive = (k_ox * m_ox + k_f * m_f) / (0.98 * work - (0.35 * k_ox + k_f) / 1.35)
    m_c, isp = sizing.quantities["mass_flow"], sizing.quantities["specific_impulse"]
    engine = (isp * m_c + 100.0 * drive) / (m_c + drive)
    expected = {
        "pump_pressure_rise.oxidiser": dp_ox, "pump_head.fuel": dp_f / (422.6 * G0),
        "pump_flow.oxidiser": m_ox + drive * 0.35 / 1.35, "pump_flow.fuel": m_f + drive / 1.35,
        "pump_power.oxidiser": k_ox * (m_ox + drive * 0.35 / 1.35),
        "pump_power.fuel": k_f * (m_f + drive / 1.35),
        "turbine_gas_temperature": t, "turbine_gas_cp": cp, "turbine_gas_gamma": gamma,
        "turbine_exit_pressure": 60 * BAR / 16.0, "turbine_exit_temperature": t - work / cp,
        "turbine_power": drive * work, "turbine_flow": drive,
        "turbine_flow_share": drive / (m_c + drive), "engine_flow": m_c + drive,
        "engine_impulse": engine, "dumped_exhaust_penalty": isp - engine}
    for key, want in expected.items():
        assert value(r, key) == pytest.approx(want, rel=1e-11), key
        assert r.row(f"cycle.{key}").state is RowState.COMPUTED, key
    assert value(r, "turbine_power") * 0.98 == pytest.approx(
        value(r, "pump_power.oxidiser") + value(r, "pump_power.fuel"), rel=1e-11)
    stated = {"pump_inlet_pressure.oxidiser": 4 * BAR, "pump_efficiency.fuel": 0.65,
              "mechanical_efficiency": 0.98, "drive_mixture_ratio": 0.35,
              "drive_pressure": 60 * BAR, "turbine_efficiency": 0.55,
              "turbine_pressure_ratio": 16.0, "turbine_temperature_limit": 1000.0,
              "exhaust_impulse": 100.0}
    for key, want in stated.items():
        assert value(r, key) == want and r.row(f"cycle.{key}").state is RowState.STATED, key
    assert {row.source for row in r.rows_of("cycle")} == {"LIQ-8"}
    assert all(row.known for row in r.rows_of("cycle"))


def test_nothing_stated_leaves_every_row_open_and_calls_no_solver(gg, stub_gateway):
    calls = len(stub_gateway.calls)
    r = recorded(gg, PowerInputs())
    assert len(stub_gateway.calls) == calls
    rows = r.rows_of("cycle")
    assert all(row.state is RowState.UNRESOLVED and row.value is None and row.reason
               for row in rows)
    why = r.row("cycle.turbine_flow").reason
    for name in ("oxidiser pump inlet pressure", "fuel pump efficiency", "mechanical efficiency",
                 "turbine efficiency", "turbine pressure ratio", "gas-generator O/F",
                 "gas-generator pressure"):
        assert f"{name} not stated" in why, name
    assert concept_tests.before_liq13(r).schema_version == 1       # nothing of LIQ-8 is in it


def test_one_record_makes_one_equilibrium_call_at_the_gas_generator_state(gg, stub_gateway):
    calls = len(stub_gateway.calls)
    recorded(gg)
    assert len(stub_gateway.calls) == calls + 1
    request = stub_gateway.calls[-1]
    assert request.of_mass == 0.35 and request.chamber_pressure == 60 * BAR
    point = gg.sizing.definition.point
    assert request.fuel.temperature == point.fuel_temperature
    assert request.oxidiser.temperature == point.oxidiser_temperature


#: input -> (its own row, the name the drive-flow row gives it)
NEEDED = {"oxidiser_inlet_pressure": ("pump_inlet_pressure.oxidiser", "oxidiser pump inlet"),
          "fuel_inlet_pressure": ("pump_inlet_pressure.fuel", "fuel pump inlet"),
          "oxidiser_pump_efficiency": ("pump_efficiency.oxidiser", "oxidiser pump efficiency"),
          "fuel_pump_efficiency": ("pump_efficiency.fuel", "fuel pump efficiency"),
          "mechanical_efficiency": ("mechanical_efficiency", "mechanical efficiency"),
          "turbine_efficiency": ("turbine_efficiency", "turbine efficiency"),
          "turbine_pressure_ratio": ("turbine_pressure_ratio", "turbine pressure ratio"),
          "drive_mixture_ratio": ("drive_mixture_ratio", "gas-generator O/F"),
          "drive_pressure": ("drive_pressure", "gas-generator pressure")}


@pytest.mark.parametrize("field", NEEDED)
def test_each_missing_input_opens_its_row_and_the_balance_and_is_named(gg, field):
    own, name = NEEDED[field]
    r = recorded(gg, replace(POWER, **{field: None}))
    row = r.row(f"cycle.{own}")
    assert row.state is RowState.UNRESOLVED and row.reason == "not stated"
    assert name in r.row("cycle.turbine_flow").reason
    for key in ("pump_power.oxidiser", "pump_power.fuel", "turbine_power", "turbine_flow",
                "engine_flow", "engine_impulse", "dumped_exhaust_penalty"):
        assert r.row(f"cycle.{key}").state is RowState.UNRESOLVED, key


def test_the_optional_inputs_open_only_what_needs_them(gg):
    r = recorded(gg, replace(POWER, exhaust_impulse=None, temperature_limit=None))
    assert value(r, "turbine_flow") > 0.0
    penalty = r.row("cycle.dumped_exhaust_penalty")
    assert penalty.state is RowState.UNRESOLVED and "state 0" in penalty.reason
    assert [w.code for w in service.power_warnings(r)] == [
        "TURBINE_LIMIT_NOT_STATED"]
    zero = recorded(gg, replace(POWER, exhaust_impulse=0.0))
    m_c, isp = (gg.sizing.quantities[k] for k in ("mass_flow", "specific_impulse"))
    assert value(zero, "dumped_exhaust_penalty") == pytest.approx(
        isp * value(zero, "turbine_flow") / (m_c + value(zero, "turbine_flow")), rel=1e-11)


def test_an_unresolved_liq6_pressure_keeps_its_reason(stub_gateway):
    ox = replace(concept_tests.OX, **injector_tests.losses())
    r = recorded(concept_tests.chain(GG, with_feed=False, ox=ox))
    upstream = r.row("injector.required_pressure.oxidiser").reason
    assert upstream and upstream in r.row("cycle.pump_pressure_rise.oxidiser").reason
    assert upstream in r.row("cycle.turbine_flow").reason
    assert r.row("cycle.pump_head.fuel").known          # the other branch stands on its own


@pytest.mark.parametrize("change, words", [
    ({"oxidiser_inlet_pressure": 200 * BAR}, "not below the required discharge"),
    ({"drive_pressure": 125 * BAR}, "cannot feed it"),
    ({"turbine_pressure_ratio": 1.0001}, "no drive flow closes the balance")])
def test_a_balance_that_cannot_stand_says_why(gg, change, words):
    r = recorded(gg, replace(POWER, **change))
    row = r.row("cycle.turbine_flow")
    assert row.state is RowState.UNRESOLVED and words in row.reason


def test_a_stated_gas_drives_the_balance_and_shows_the_model_beside_it(gg, stub_gateway):
    stated = replace(POWER, gas_temperature=900.0, gas_cp=2700.0, gas_gamma=1.2)
    r = recorded(gg, stated)
    for key, want in (("turbine_gas_temperature", 900.0), ("turbine_gas_cp", 2700.0),
                      ("turbine_gas_gamma", 1.2)):
        assert value(r, key) == want
        assert r.row(f"cycle.{key}").state is RowState.STATED
    shown = {row["rowKey"]: row["rowReason"] for row in service.ledger_rows(r)}
    modelled = f"{value(recorded(gg), 'turbine_gas_temperature'):,.1f} K"
    for key, words in (("temperature", modelled), ("cp", "2,003.5 J/(kg·K), frozen"),
                       ("gamma", "frozen")):
        line = shown[f"cycle.turbine_gas_{key}"]
        assert line.startswith("for comparison, the equilibrium model gives") and words in line
    work = 0.55 * 2700.0 * 900.0 * (1.0 - 16.0 ** (-0.2 / 1.2))
    assert value(r, "turbine_power") / value(r, "turbine_flow") == pytest.approx(work, rel=1e-11)
    assert r.row("cycle.turbine_gas_condensed").state is RowState.NOT_APPLICABLE
    # without a CEA point the stated gas still needs O/F for the pump shares, and says so
    assert "O/F not stated" in recorded(
        gg, replace(stated, drive_mixture_ratio=None)).row("cycle.turbine_flow").reason


def test_the_page_always_shows_which_gas_model_and_composition(gg):
    shown = {row["rowKey"]: row for row in service.ledger_rows(recorded(gg))}
    temperature = shown["cycle.turbine_gas_temperature"]
    assert "chemical equilibrium assumed" in temperature["rowReason"]
    assert temperature["known"] and temperature["rowNote"] == ""       # not hidden in a tooltip
    for key in ("cp", "gamma"):
        assert shown[f"cycle.turbine_gas_{key}"]["rowReason"] == "frozen composition"


def test_pump_work_that_is_not_known_is_left_out_of_the_gas_and_named(gg):
    """LIQ-13 §3.3: the gas is still given, and says what it lacks."""
    def gas(power):
        r = recorded(gg, power)
        return value(r, "turbine_gas_temperature"), r.row("cycle.turbine_gas_temperature").note

    whole, words = gas(POWER)
    assert "kJ/kg of pump work" in words and "left out" not in words
    part, words = gas(replace(POWER, fuel_pump_efficiency=None))
    assert 3035.0 < part < whole and words.endswith(
        "left out, so the real gas is hotter: fuel pump work")
    none, words = gas(replace(POWER, fuel_pump_efficiency=None, oxidiser_inlet_pressure=None))
    assert none == 3035.0 and words.endswith("oxidiser pump work, fuel pump work")


def test_no_provider_leaves_the_gas_open_unless_it_is_stated(gg, gateway):
    from rocketforge.application.analysis.thermochemistry_provider import ProviderAvailability
    gateway._provider = None
    gateway._availability = ProviderAvailability(status="not_installed", usable=False)
    r = recorded(gg)
    row = r.row("cycle.turbine_gas_temperature")
    assert row.state is RowState.UNRESOLVED and "gas-generator equilibrium" in row.reason
    stated = recorded(gg, replace(POWER, gas_temperature=900.0, gas_cp=2700.0, gas_gamma=1.2))
    assert value(stated, "turbine_flow") > 0.0


def test_warnings_come_from_the_rows(gg, stub_gateway):
    r = recorded(gg)                                     # 3035 K over a 1000 K limit
    assert [w.code for w in service.power_warnings(r)] == ["TURBINE_TEMPERATURE_OVER_LIMIT"]
    low = recorded(gg, replace(POWER, temperature_limit=4000.0, turbine_pressure_ratio=100.0))
    assert [w.code for w in service.power_warnings(low)] == ["TURBINE_EXIT_BELOW_AMBIENT"]
    assert service.power_warnings(recorded(gg, replace(POWER, temperature_limit=4000.0))) == ()
    stub_gateway.condensed = "present"
    carbon = recorded(gg, replace(POWER, temperature_limit=4000.0))
    assert [w.code for w in service.power_warnings(carbon)] == ["DRIVE_GAS_CONDENSED"]
    assert service.power_warnings(ConceptRecord.from_json(carbon.to_json())) == \
        service.power_warnings(carbon)


def test_an_engine_without_a_stated_cycle_ignores_the_power_inputs(stub_gateway):
    for feed, cycle in ((FeedArchitecture.PRESSURE_FED, None),
                        (FeedArchitecture.PUMP_FED, CyclePreference.AUTO)):
        c = concept_tests.chain(replace(GG, feed=feed, cycle=cycle), with_feed=False)
        inputs = ConceptInputs(power=replace(POWER, turbine_efficiency=7.0))   # invalid, unused
        r = concept_tests.record(c, inputs)
        assert r.inputs.power.empty and concept_tests.before_liq13(r).schema_version == 1
        assert not any(row.known for row in r.rows_of("cycle"))
        basis, issues = concept_tests.resolve(c)
        assert service.stale_reasons(r, basis, issues, inputs) == []


def test_an_edited_power_input_makes_the_concept_stale(gg):
    r = recorded(gg)
    basis, issues = concept_tests.resolve(gg)
    assert service.stale_reasons(r, basis, issues, ConceptInputs(power=POWER)) == []
    edited = ConceptInputs(power=replace(POWER, turbine_efficiency=0.56))
    assert service.stale_reasons(r, basis, issues, edited) == [
        "a stated input on this page changed"]


def test_version_two_round_trips_and_its_number_must_match(gg):
    r = concept_tests.before_liq13(recorded(gg))
    payload = json.loads(r.to_json())
    assert payload["version"] == 2 and payload["inputs"]["power"]["drive_mixture_ratio"] == 0.35
    loaded = ConceptRecord.from_json(r.to_json())
    assert loaded == r and loaded.inputs.power == POWER
    assert "LIQ-8 turbine-drive gas" in r.provenance
    with pytest.raises(RequirementFormatError, match="content is version 2"):
        ConceptRecord.from_dict({**payload, "version": 1})
    unknown = json.loads(r.to_json())
    unknown["inputs"]["power"]["pump_speed"] = 1.0
    with pytest.raises(RequirementFormatError, match="unknown power inputs"):
        ConceptRecord.from_dict(unknown)


def test_input_domains_and_the_gas_set():
    good = PowerInputs(**{key: getattr(POWER, key) for key, *_ in POWER_FIELDS})
    assert good.issues() == ()
    for key, _name, accepts, _words in POWER_FIELDS:
        bad = -1.0
        assert not accepts(bad)
        codes = [(c, f) for c, f, _m in replace(good, **{key: bad}).issues()]
        assert ("POWER_INPUT_INVALID", key) in codes, key
    partial = replace(good, gas_temperature=900.0)
    assert [c for c, *_ in partial.issues()] == ["DRIVE_GAS_INCOMPLETE"]
    assert replace(partial, gas_cp=2700.0, gas_gamma=1.2).issues() == () and len(GAS_FIELDS) == 3


# ===========================================================================
# NASA CEA at gas-generator states (§3.5)
# ===========================================================================

def _cea_state(pair: str, ratio: float):
    from rocketforge.application.analysis import propellant_trade_service as trade
    from rocketforge.application.analysis.thermochemistry_provider import propellant_named
    from rocketforge.application.analysis.thermochemistry_service import ChamberCase, solve_case

    preset = trade.presets.preset_named(pair)
    ox, fuel = propellant_named(preset.oxidiser), propellant_named(preset.fuel)
    return solve_case(ChamberCase(fuel.key, ox.key, ratio, 50 * BAR, fuel.reference_temperature,
                                  ox.reference_temperature))


@requires_cea
@pytest.mark.parametrize("pair, ratio, t_low, t_high, carbon", [
    ("sutton-o2-h2", 0.9, 800.0, 950.0, False), ("sutton-o2-rp1", 0.35, 1100.0, 1250.0, True),
    ("sutton-o2-ch4", 0.4, 900.0, 1100.0, True),
    # refused until provider v1.2: R came from MW, which counts the soot's moles
    ("sutton-nto-mmh", 0.1, 1200.0, 1400.0, True)])
def test_cea_solves_the_drive_gas(pair, ratio, t_low, t_high, carbon):
    state = _cea_state(pair, ratio).state
    assert state is not None and t_low < state.temperature < t_high
    assert state.cp_frozen > 0.0 and 1.0 < state.gamma_frozen < 1.67
    # frozen cp and gamma describe one ideal gas
    assert state.cp_frozen * (1.0 - 1.0 / state.gamma_frozen) == pytest.approx(
        state.gas_constant, rel=1e-4)
    assert (state.condensed_mass_fraction > 0.01) is carbon


@requires_cea
def test_a_refused_drive_gas_keeps_the_gateways_message():
    outcome = _cea_state("sutton-o2-h2", 0.1)
    assert outcome.state is None and "did not converge" in outcome.message
