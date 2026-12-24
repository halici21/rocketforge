"""LIQ-9: the regenerative-cooling rows of the concept ledger
(``LIQ9_REGENERATIVE_COOLING.md`` §7).

The chain is the LIQ-7 test chain (O2/CH4, 1 MN, 100 bar) with the stub
provider, whose transport set is a test number and not a CEA value. Expected
values are worked here from the upstream records with the printed equations.
"""

from __future__ import annotations

import json
import math
from dataclasses import fields, replace

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)
import test_injector as injector_tests  # noqa: E402

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import fluid_property_provider as fluids
from rocketforge.application.analysis.thermochemistry_provider import availability
from rocketforge.engine.concept import COOLING_ROWS, ConceptInputs, ConceptRecord, RowState
from rocketforge.engine.cooling import COOLING_FIELDS, CoolingInputs
from rocketforge.engine.injector import LossMode
from rocketforge.engine.requirement import RequirementFormatError

BAR = 1.0e5
S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
COOLING = CoolingInputs(
    wall_temperature=800.0, throat_curvature=1.5, cooled_area_ratio=6.0,
    diverging_half_angle=math.radians(15.0), coolant="fuel", coolant_share=0.9,
    inlet_temperature=120.0, inlet_pressure=180 * BAR, temperature_limit=700.0,
    coolant_cp=3500.0)
JACKET = 12 * BAR
requires_cea = pytest.mark.skipif(not availability().usable, reason="NASA CEA is not installed")
requires_fluids = pytest.mark.skipif(not fluids.availability().is_usable,
                                     reason="CoolProp is not installed")


def with_jacket(branch, mode=LossMode.STATED, value=JACKET):
    return replace(branch, loss_modes={**branch.loss_modes, "cooling_jacket_loss": mode},
                   loss_values={**branch.loss_values, "cooling_jacket_loss": value})


@pytest.fixture()
def engine(stub_gateway):
    return concept_tests.chain(with_feed=False, fuel=with_jacket(concept_tests.FUEL))


def recorded(c, cooling=COOLING, **inputs) -> ConceptRecord:
    return concept_tests.record(c, ConceptInputs(cooling=cooling, **inputs))


def row(r: ConceptRecord, key: str):
    return r.row(f"cooling.{key}")


def value(r: ConceptRecord, key: str) -> float:
    assert row(r, key).known, (key, row(r, key).reason)
    return row(r, key).value


def codes(r: ConceptRecord) -> list[str]:
    return [w.code for w in service.cooling_warnings(r)]


# ===========================================================================
# by hand
# ===========================================================================

def test_the_rows_by_hand_from_the_upstream_records(engine):
    r = recorded(engine)
    sizing, geometry, point = engine.sizing, engine.geometry, engine.sizing.definition.point
    metrics = engine.trade.candidate(injector_tests.KEY).metrics
    t0, g = metrics["chamber_temperature"], metrics[f"gamma_{point.gamma_basis}"]
    cp = 2000.0 + 10.0 * point.oxidiser_fuel_ratio        # the stub's transport set
    dt, cstar = sizing.quantities["throat_diameter"], sizing.quantities["characteristic_velocity"]

    def coefficient(mach, ratio):
        x = 1.0 + (g - 1.0) / 2.0 * mach ** 2
        return (0.026 / dt ** 0.2 * 1.0e-4 ** 0.2 * cp / 0.7 ** 0.6
                * (point.chamber_pressure / cstar) ** 0.8 * (2.0 / 1.5) ** 0.1 * ratio ** -0.9
                / ((0.5 * 800.0 / t0 * x + 0.5) ** 0.68 * x ** 0.12))

    def recovery(mach):
        k = (g - 1.0) / 2.0 * mach ** 2
        return t0 * (1.0 + 0.7 ** (1.0 / 3.0) * k) / (1.0 + k)

    assert value(r, "gas_viscosity") == 1.0e-4 and value(r, "gas_cp") == cp
    assert value(r, "gas_prandtl") == 0.7
    h = coefficient(1.0, 1.0)
    assert value(r, "throat_recovery_temperature") == pytest.approx(recovery(1.0), rel=1e-12)
    assert value(r, "throat_heat_transfer_coefficient") == pytest.approx(h, rel=1e-12)
    assert value(r, "throat_heat_flux") == pytest.approx(h * (recovery(1.0) - 800.0), rel=1e-12)
    # the chamber: the subsonic Mach number at the contraction ratio 3, by fixed point
    mach = 0.2
    for _ in range(200):
        mach = ((2.0 + (g - 1.0) * mach ** 2) / (g + 1.0)) ** ((g + 1.0) / (2.0 * (g - 1.0))) / 3.0
    chamber = coefficient(mach, 3.0) * (recovery(mach) - 800.0)
    assert value(r, "chamber_heat_flux") == pytest.approx(chamber, rel=1e-9)
    # the wall area, part by part
    dc, at = geometry.quantities["chamber_diameter"], sizing.quantities["throat_area"]
    area = (math.pi * dc * geometry.quantities["cylinder_length"]
            + 2.0 * at / math.sin(math.radians(25.0)) + 5.0 * at / math.sin(math.radians(15.0)))
    assert value(r, "cooled_wall_area") == pytest.approx(area, rel=1e-9)
    heat = value(r, "heat_load")
    assert 0.0 < heat < value(r, "throat_heat_flux") * area
    # the coolant, with its stated cp
    flow = 0.9 * sizing.quantities["fuel_mass_flow"]
    assert value(r, "coolant_flow") == pytest.approx(flow, rel=1e-14)
    assert value(r, "coolant_temperature_rise") == pytest.approx(heat / (flow * 3500.0), rel=1e-9)
    assert value(r, "coolant_outlet_temperature") == pytest.approx(
        120.0 + heat / (flow * 3500.0), rel=1e-12)
    assert value(r, "coolant_outlet_pressure") == pytest.approx(168 * BAR, rel=1e-14)
    assert value(r, "coolant_heat_ceiling") == pytest.approx(
        flow * 3500.0 * (800.0 - 120.0), rel=1e-12)
    assert row(r, "coolant").text == f"{point.fuel} (fuel)"
    stated = {"wall_temperature": 800.0, "throat_curvature": 1.5, "cooled_area_ratio": 6.0,
              "diverging_half_angle": math.radians(15.0), "coolant_share": 0.9,
              "coolant_inlet_temperature": 120.0, "coolant_inlet_pressure": 180 * BAR,
              "coolant_cp": 3500.0, "coolant_temperature_limit": 700.0}
    for key, want in stated.items():
        assert value(r, key) == want and row(r, key).state is S, key
    for key in {k for k, *_ in COOLING_ROWS} - set(stated) - {"coolant"}:
        assert row(r, key).state is C, key
    assert [x.key for x in r.rows_of("cooling")] == [k for k, *_ in COOLING_ROWS]
    assert {x.source for x in r.rows_of("cooling")} == {"LIQ-9"}


def test_the_oxidiser_may_cool_and_uses_its_own_branch(stub_gateway):
    c = concept_tests.chain(with_feed=False, ox=with_jacket(concept_tests.OX, value=20 * BAR),
                            fuel=with_jacket(concept_tests.FUEL))
    r = recorded(c, replace(COOLING, coolant="oxidiser", coolant_share=1.0))
    assert value(r, "coolant_flow") == c.sizing.quantities["oxidiser_mass_flow"]
    assert value(r, "coolant_outlet_pressure") == pytest.approx(160 * BAR, rel=1e-14)
    assert row(r, "coolant").text.endswith("(oxidiser)")


# ===========================================================================
# what is solved, and when
# ===========================================================================

def test_one_record_makes_one_transport_call_at_the_chamber_point(engine, stub_gateway):
    calls = len(stub_gateway.calls)
    recorded(engine)
    assert len(stub_gateway.transport_calls) == 1 and len(stub_gateway.calls) == calls
    request, point = stub_gateway.transport_calls[0], engine.sizing.definition.point
    assert request.of_mass == point.oxidiser_fuel_ratio
    assert request.chamber_pressure == point.chamber_pressure
    assert request.fuel.temperature == point.fuel_temperature
    assert request.oxidiser.temperature == point.oxidiser_temperature


def test_nothing_stated_leaves_every_row_open_and_calls_no_solver(engine, stub_gateway):
    r = recorded(engine, CoolingInputs())
    assert stub_gateway.transport_calls == []
    assert all(x.state is U and x.value is None and x.reason for x in r.rows_of("cooling"))
    assert concept_tests.before_liq13(r).schema_version == 1 and "cooling" not in json.loads(r.to_json())["inputs"]
    assert service.cooling_warnings(r) == ()


#: input -> (its own row, rows that need it, words in the reason they give)
GAS = ("gas_viscosity", "gas_cp", "gas_prandtl", "throat_recovery_temperature",
       "throat_heat_transfer_coefficient", "throat_heat_flux", "chamber_heat_flux")
LOAD = ("cooled_wall_area", "heat_load")
NEEDED = {
    "wall_temperature": ("wall_temperature", GAS + LOAD, "gas-side wall temperature not stated"),
    "throat_curvature": ("throat_curvature", GAS + LOAD, "throat curvature not stated"),
    "cooled_area_ratio": ("cooled_area_ratio", LOAD, "where the cooled wall ends not stated"),
    "diverging_half_angle": ("diverging_half_angle", LOAD, "diverging cone not stated"),
    "coolant": ("coolant", ("coolant_flow", "coolant_outlet_pressure"), "coolant not stated"),
    "coolant_share": ("coolant_share", ("coolant_flow",), "coolant share not stated"),
    "inlet_temperature": ("coolant_inlet_temperature", (), "coolant inlet temperature not stated"),
}
#: what the most heat the coolant can take needs
CEILING = {"wall_temperature", "coolant", "coolant_share", "inlet_temperature"}


@pytest.mark.parametrize("field", NEEDED)
def test_each_missing_input_opens_its_row_and_what_needs_it(engine, field):
    own, dependents, words = NEEDED[field]
    r = recorded(engine, replace(COOLING, **{field: None}))
    assert row(r, own).state is U and row(r, own).reason == "not stated"
    for key in dependents:
        assert row(r, key).state is U and words in row(r, key).reason, key
    for key in ("coolant_outlet_temperature", "coolant_temperature_rise"):
        assert row(r, key).state is U, key
        assert (words in row(r, key).reason) or "heat load not known" in row(r, key).reason
    open_rows = {own, *dependents, "coolant_outlet_temperature", "coolant_temperature_rise"}
    if field in CEILING:
        open_rows.add("coolant_heat_ceiling")
        assert words in row(r, "coolant_heat_ceiling").reason
    assert {x.key for x in r.rows_of("cooling") if not x.known} == open_rows


def test_a_wall_cooled_to_the_throat_needs_no_half_angle(engine):
    r = recorded(engine, replace(COOLING, cooled_area_ratio=1.0, diverging_half_angle=None))
    assert row(r, "diverging_half_angle").state is NA
    assert value(r, "heat_load") < value(recorded(engine), "heat_load")


def test_checks_that_stop_a_value(engine):
    beyond = recorded(engine, replace(COOLING, cooled_area_ratio=41.0))      # the nozzle has 40
    assert "beyond the nozzle exit at 40" in row(beyond, "heat_load").reason
    assert row(beyond, "throat_heat_flux").known and not row(beyond, "coolant_temperature_rise").known
    exit_ = recorded(engine, replace(COOLING, cooled_area_ratio=40.0))
    assert row(exit_, "heat_load").known
    hot = recorded(engine, replace(COOLING, wall_temperature=5000.0))
    for key in ("throat_heat_flux", "chamber_heat_flux", "heat_load"):
        assert "not below the adiabatic wall temperature" in row(hot, key).reason, key
    assert row(hot, "throat_recovery_temperature").known
    low = recorded(engine, replace(COOLING, inlet_pressure=JACKET))
    assert "not above the jacket loss" in row(low, "coolant_outlet_pressure").reason
    assert row(low, "coolant_outlet_temperature").known     # a stated cp needs no pressure


@pytest.mark.parametrize("mode, words", [(LossMode.NOT_APPLICABLE, "declared not applicable"),
                                         (LossMode.UNRESOLVED, "is not stated in LIQ-6")])
def test_a_jacket_without_a_loss_term_is_not_taken_as_zero(stub_gateway, mode, words):
    c = concept_tests.chain(with_feed=False,
                            fuel=with_jacket(concept_tests.FUEL, mode, None))
    r = recorded(c)
    assert row(r, "coolant_outlet_pressure").state is U
    assert words in row(r, "coolant_outlet_pressure").reason
    modelled = recorded(c, replace(COOLING, coolant_cp=None))
    assert words in row(modelled, "coolant_outlet_temperature").reason


def test_provider_failures_keep_their_reason(engine, stub_gateway, monkeypatch):
    from rocketforge.providers.cea.errors import CEAMappingError

    def refuse(request):
        raise CEAMappingError("no transport data")

    for replacement, words in ((lambda request: None, "did not converge"),
                               (refuse, "no transport data"),
                               (lambda request: replace(original(request), temperature=3000.0),
                                "not the chamber temperature")):
        original = type(stub_gateway).solve_chamber_transport.__get__(stub_gateway)
        monkeypatch.setattr(stub_gateway, "solve_chamber_transport", replacement, raising=False)
        r = recorded(engine)
        assert words in row(r, "throat_heat_flux").reason, words
        assert words in row(r, "heat_load").reason and row(r, "wall_temperature").known


def test_no_provider_leaves_the_flux_open(engine, gateway):
    from rocketforge.application.analysis.thermochemistry_provider import ProviderAvailability
    gateway._provider = None
    gateway._availability = ProviderAvailability(status="not_installed", usable=False)
    assert "unavailable" in row(recorded(engine), "throat_heat_flux").reason


# ===========================================================================
# the coolant's fluid model
# ===========================================================================

def test_a_coolant_without_a_fluid_model_needs_a_stated_cp(engine, monkeypatch):
    from rocketforge.application.analysis import engine_cooling_service as cooling
    monkeypatch.setattr(cooling, "coolant_fluid", lambda _propellant: None)
    r = recorded(engine, replace(COOLING, coolant_cp=None))
    for key in ("coolant_cp", "coolant_outlet_temperature"):
        assert row(r, key).state is U and "state its mean cp" in row(r, key).reason
    assert row(recorded(engine), "coolant_outlet_temperature").known


def test_without_the_library_the_fluid_model_says_so(engine, monkeypatch):
    absent = fluids.FluidProviderAvailability(installed=False, label="x", library_version="",
                                              backend="", detail="Install it.")
    monkeypatch.setattr(fluids, "availability", lambda: absent)
    r = recorded(engine, replace(COOLING, coolant_cp=None))
    assert "no fluid model is installed" in row(r, "coolant_outlet_temperature").reason
    assert row(r, "coolant_cp").state is NA


@requires_fluids
def test_the_fluid_model_closes_the_enthalpy_balance(engine):
    from rocketforge.physics.fluids import METHANE, FluidProperty, FluidStateRequest
    r = recorded(engine, replace(COOLING, coolant_cp=None))

    def enthalpy(t, p):
        state = fluids.property_provider().evaluate(FluidStateRequest(
            fluid=METHANE, temperature=t, pressure=p)).value
        return state.values[FluidProperty.SPECIFIC_ENTHALPY]

    gained = enthalpy(value(r, "coolant_outlet_temperature"), 168 * BAR) - enthalpy(
        120.0, 180 * BAR)
    assert gained == pytest.approx(value(r, "heat_load") / value(r, "coolant_flow"), rel=1e-6)
    assert value(r, "coolant_temperature_rise") == value(r, "coolant_outlet_temperature") - 120.0
    assert "CoolProp" in r.provenance["LIQ-9 coolant"]
    missing = recorded(engine, replace(COOLING, coolant_cp=None, inlet_pressure=None))
    assert "inlet pressure not stated" in row(missing, "coolant_outlet_temperature").reason


# ===========================================================================
# warnings, the page's lines, the record
# ===========================================================================

def test_warnings_come_from_the_rows(engine):
    outlet = value(recorded(engine), "coolant_outlet_temperature")
    assert outlet < 700.0 and codes(recorded(engine)) == []
    assert codes(recorded(engine, replace(COOLING, temperature_limit=outlet - 1.0))) == [
        "COOLANT_OVER_LIMIT"]
    assert codes(recorded(engine, replace(COOLING, temperature_limit=None))) == [
        "COOLANT_LIMIT_NOT_STATED"]
    small = recorded(engine, replace(COOLING, coolant_share=0.1, temperature_limit=9000.0))
    assert codes(small) == ["COOLANT_HOTTER_THAN_WALL"]
    # the fuel injector needs 100 + 15 bar; the jacket takes 12
    assert codes(recorded(engine, replace(COOLING, inlet_pressure=126 * BAR))) == [
        "COOLANT_OUTLET_BELOW_INJECTOR"]
    assert codes(recorded(engine, replace(COOLING, inlet_pressure=128 * BAR))) == []
    assert service.cooling_warnings(ConceptRecord.from_json(small.to_json())) == \
        service.cooling_warnings(small)


def test_the_page_always_shows_what_the_numbers_are_worth(engine):
    shown = {x["rowKey"]: x for x in service.ledger_rows(recorded(engine))}
    flux = shown["cooling.throat_heat_flux"]
    assert "not a measurement" in flux["rowReason"] and "45 % below" in flux["rowReason"]
    assert flux["rowUnit"] == "MW/m²" and flux["rowNote"] == ""          # not in a tooltip
    assert "near the injector" in shown["cooling.chamber_heat_flux"]["rowReason"]
    assert "LIQ-4 and LIQ-6 do not" in shown["cooling.heat_load"]["rowReason"]
    assert shown["cooling.gas_cp"]["rowReason"] == "frozen composition"
    assert shown["cooling.coolant_outlet_temperature"]["rowReason"] == "stated mean cp"


def test_version_three_round_trips_and_its_number_must_match(engine):
    r = concept_tests.before_liq13(recorded(engine))
    payload = json.loads(r.to_json())
    assert payload["version"] == 3 and payload["inputs"]["cooling"]["coolant"] == "fuel"
    loaded = ConceptRecord.from_json(r.to_json())
    assert loaded == r and loaded.inputs.cooling == COOLING
    assert "LIQ-9 hot gas" in r.provenance
    for version in (1, 2):
        with pytest.raises(RequirementFormatError, match="content is version 3"):
            ConceptRecord.from_dict({**payload, "version": version})
    for key, bad, words in (("channel_count", 1.0, "unknown cooling inputs"),
                            ("coolant", "water", "unknown coolant branch")):
        edited = json.loads(r.to_json())
        edited["inputs"]["cooling"][key] = bad
        with pytest.raises(RequirementFormatError, match=words):
            ConceptRecord.from_dict(edited)


def test_an_edited_cooling_input_makes_the_concept_stale(engine):
    r = recorded(engine)
    basis, issues = concept_tests.resolve(engine)
    assert service.stale_reasons(r, basis, issues, ConceptInputs(cooling=COOLING)) == []
    for edited in (replace(COOLING, wall_temperature=810.0), replace(COOLING, coolant="oxidiser")):
        assert service.stale_reasons(r, basis, issues, ConceptInputs(cooling=edited)) == [
            "a stated input on this page changed"]


def test_input_domains():
    assert COOLING.issues() == () and not COOLING.empty and CoolingInputs().empty
    assert {k for k, *_ in COOLING_FIELDS} | {"coolant"} == {f.name for f in fields(CoolingInputs)}
    bad = {"cooled_area_ratio": 0.99, "diverging_half_angle": math.pi / 2.0, "coolant_share": 1.01}
    for key, *_ in COOLING_FIELDS:
        for wrong in (bad.get(key, 0.0), math.nan):
            assert [(c, f) for c, f, _m in replace(COOLING, **{key: wrong}).issues()] == [
                ("COOLING_INPUT_INVALID", key)], key
    assert replace(COOLING, cooled_area_ratio=1.0, coolant_share=1.0).issues() == ()


def test_an_input_outside_its_domain_is_an_issue_of_the_concept():
    inputs = ConceptInputs(cooling=replace(COOLING, coolant_share=1.5))
    assert [(issue[0], issue[1]) for issue in inputs.issues()] == [
        ("COOLING_INPUT_INVALID", "coolant_share")]


# ===========================================================================
# NASA CEA and CoolProp through the whole chain
# ===========================================================================

@requires_cea
@requires_fluids
def test_the_chain_with_the_real_providers(gateway):
    gateway._availability = gateway._provider = None
    c = concept_tests.chain(with_feed=False, fuel=with_jacket(concept_tests.FUEL))
    r = recorded(c, replace(COOLING, coolant_cp=None, coolant_share=1.0))
    assert all(x.known or x.state is NA for x in r.rows_of("cooling"))
    # order of magnitude only: no engine's value is used here
    assert 2.0e7 < value(r, "throat_heat_flux") < 2.0e8
    assert 1.0e-5 < value(r, "gas_viscosity") < 1.0e-3
    assert value(r, "chamber_heat_flux") < value(r, "throat_heat_flux")


# ===========================================================================
# what the wall can give, and where the coolant goes next
# ===========================================================================

@requires_fluids
def test_heat_beyond_the_fluid_model_is_a_warning(engine):
    """Methane's model ends at 625 K, below this wall: the outlet is not known, the excess is."""
    small = replace(COOLING, coolant_cp=None, coolant_share=0.1)
    r = recorded(engine, small)
    assert "beyond the range" in row(r, "coolant_outlet_temperature").reason
    assert value(r, "heat_load") > value(r, "coolant_heat_ceiling") > 0.0
    assert "where the fluid model ends; the wall is at 800 K" in row(r, "coolant_heat_ceiling").note
    assert codes(r) == ["COOLANT_HEAT_ABOVE_CEILING"]
    assert codes(ConceptRecord.from_json(r.to_json())) == codes(r)
    # a colder wall is inside the model: the limit is the wall itself
    cold = recorded(engine, replace(small, wall_temperature=600.0))
    assert "leave at the wall's 600 K" in row(cold, "coolant_heat_ceiling").note
    assert codes(cold) == ["COOLANT_HEAT_ABOVE_CEILING"]
    assert codes(recorded(engine, replace(COOLING, coolant_cp=None))) == []
    # a record from before the row still reads
    old = replace(r, rows=tuple(x for x in r.rows if x.key != "coolant_heat_ceiling"))
    assert codes(old) == []
