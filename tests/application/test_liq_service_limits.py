"""V2: where the inputs and the records of LIQ-3 to LIQ-7 end, just inside and just outside of each limit.

Each test covers a fault that no earlier test caught (``V2_TEST_AUDIT.md`` §4).
"""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)
import test_engine_cooling as cooling_tests  # noqa: E402
import test_chamber_geometry as geometry_tests  # noqa: E402
import test_injector as injector_tests  # noqa: E402
import test_chamber_sizing as sizing_tests  # noqa: E402

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import chamber_geometry_service, chamber_sizing_service, injector_service
from rocketforge.engine.chamber_sizing import AreaRatioSource, SIZING_SCHEMA_VERSION
from rocketforge.engine.concept import ConceptInputs, FeedState, MassBasis
from rocketforge.engine.injector import (
    Branch,
    BranchDefinition,
    DensitySource,
    HoleMode,
    InjectorStatus,
    LedgerLine,
    LossMode,
)
from rocketforge.engine.power import PowerInputs
from rocketforge.engine.propellant_trade import MixtureRatioSource, TRADE_SCHEMA_VERSION
from rocketforge.engine.requirement import (
    AmbientMode,
    ChamberPressureMode,
    ChamberPressurePreference,
    DesignEnvironment,
    EngineRequirement,
    validate_requirement,
)

full = concept_tests.full


def test_an_incomplete_requirement_lists_the_terms_that_are_open(stub_gateway):
    ox = injector_tests.study(injector_tests.sizing()).oxidiser
    words = ox.unresolved["required_pressure"]
    listed = words.removeprefix("Not complete: unresolved ").split(". ")[0].split(", ")
    assert listed == [line.label.lower() for line in ox.ledger if line.status == "unresolved"]
    assert len(listed) == 6 and not any("chamber pressure" in x for x in listed)


@pytest.mark.parametrize("count", [True, False, 12.5])
def test_a_hole_count_in_a_file_is_a_whole_number(stub_gateway, count):
    definition = injector_tests.study(injector_tests.sizing()).definition.oxidiser
    payload = definition.to_dict()
    assert BranchDefinition.from_dict(payload) == definition
    with pytest.raises(ValueError, match="whole number"):
        BranchDefinition.from_dict({**payload, "hole_count": count})


def test_a_partly_stated_drive_gas_points_at_its_first_field():
    for stated in ({"gas_temperature": 900.0}, {"gas_cp": 2500.0}, {"gas_cp": 2500.0, "gas_gamma": 1.3}):
        (code, field, message), = PowerInputs(**stated).issues()
        assert (code, field) == ("DRIVE_GAS_INCOMPLETE", "gas_temperature")
        assert "Missing: " in message


def test_the_words_and_the_scope_of_the_ambient_check():
    low = 5.0e4

    def issues(environment, mode=ChamberPressureMode.TARGET):
        return validate_requirement(EngineRequirement(
            thrust=1.0e6, burn_time=200.0, environment=environment,
            chamber_pressure=ChamberPressurePreference(mode, low)))

    sea = DesignEnvironment(AmbientMode.CUSTOM, 101325.0)
    for mode, word in ((ChamberPressureMode.TARGET, "target"), (ChamberPressureMode.UPPER_LIMIT, "limit")):
        assert [i.code for i in issues(sea, mode)] == ["CHAMBER_PRESSURE_NOT_ABOVE_AMBIENT"]
        assert f"The chamber-pressure {word} is not above" in issues(sea, mode)[0].message
    # an ambient that is not known yet is one fault, not two
    assert [i.code for i in issues(DesignEnvironment(AmbientMode.CUSTOM, math.inf))] == ["AMBIENT_PRESSURE_INVALID"]


@pytest.mark.parametrize("stated, accepted", [(1.0, False), (1.001, True), (float("nan"), False)])
def test_every_area_ratio_above_one_can_be_sized_at(stub_gateway, stated, accepted):
    point, _ = chamber_sizing_service.operating_point(sizing_tests.trade(), stale=False)
    definition, issues = chamber_sizing_service.build_definition(
        point, chamber_sizing_service.SizingSettings(area_ratio=stated))
    assert (definition is not None) == accepted
    assert [i.code for i in issues] == ([] if accepted else ["AREA_RATIO_INVALID"])


def test_one_hole_is_a_whole_number_of_holes(stub_gateway):
    sized = injector_tests.sizing()
    for count, found in ((1.0, []), (0.0, ["HOLE_COUNT_INVALID"]), (1.5, ["HOLE_COUNT_INVALID"])):
        ox = replace(injector_tests.OX, hole_mode=HoleMode.HOLE_COUNT, hole_count=count, hole_diameter=None)
        assert injector_tests.codes(sized, ox=ox) == found


def test_a_light_engine_has_a_mass(full):
    for mass, codes in ((0.02, []), (0.0, ["ENGINE_MASS_INVALID"])):
        inputs = replace(concept_tests.INPUTS, engine_mass=mass, mass_basis=MassBasis.DRY)
        assert [i.code for i in service.input_issues(inputs)] == codes


def test_a_refusal_other_than_the_volume_keeps_its_own_words(stub_gateway):
    from rocketforge.engineering.chamber_geometry import cylindrical_conical_chamber

    refused = cylindrical_conical_chamber(-1.0, 1.0, 3.0, 0.5)
    error, = refused.diagnostics
    assert chamber_geometry_service._refusal_text(replace(error, detail={"throat_area": -1.0})) == error.message
    assert geometry_tests.geometry(geometry_tests.sizing(), replace(
        geometry_tests.STATED, characteristic_length=0.2)).message.startswith("The converging section alone")


@pytest.mark.parametrize("key, code, inside, outside", [
    ("discharge_coefficient", "DISCHARGE_COEFFICIENT", (0.01, 1.0), (0.0, 1.001)),
    ("pressure_drop", "PRESSURE_DROP", (0.01,), (0.0,)),
    ("density", "DENSITY", (0.01,), (0.0,)),
])
def test_the_injectors_inputs_end_where_the_page_says(stub_gateway, key, code, inside, outside):
    sized = injector_tests.sizing()
    for values, found in ((inside, []), (outside, [f"{code}_INVALID"])):
        for value in values:
            assert injector_tests.codes(sized, ox=replace(injector_tests.OX, **{key: value})) == found, value


def test_a_loss_may_be_zero_or_small_and_not_negative(stub_gateway):
    sized = injector_tests.sizing()
    for value, found in ((0.0, []), (0.01, []), (-0.01, ["TERM_INVALID"])):
        ox = cooling_tests.with_jacket(injector_tests.OX, LossMode.STATED, value)
        assert injector_tests.codes(sized, ox=ox) == found, value
    for value in (0.0, 0.01):
        assert LedgerLine("line", "Line", "resolved", value, "stated", "").value == value
    for value in (-0.01, float("inf"), float("nan")):
        with pytest.raises(ValueError, match="at or above zero"):
            LedgerLine("line", "Line", "resolved", value, "stated", "")


def test_the_records_take_every_area_ratio_above_one(stub_gateway):
    sized = injector_tests.sizing()
    trade = sizing_tests.trade().definition
    basis = geometry_tests.geometry(sized).definition.basis
    point = replace(sized.definition.point, trade_area_ratio=None)
    cases = {
        "trade": lambda e: replace(trade, area_ratio=e),
        "point": lambda e: replace(point, trade_area_ratio=e),
        "sizing": lambda e: replace(sized.definition, point=replace(point, trade_area_ratio=e), area_ratio=e),
        "throat": lambda e: replace(basis, area_ratio=e),
    }
    for name, make in cases.items():
        assert make(1.001) is not None
        for bad in (1.0, float("nan"), float("inf")):
            with pytest.raises(ValueError, match="above 1"):
                make(bad)


def test_the_records_take_every_positive_number(stub_gateway):
    sized = injector_tests.sizing()
    basis = geometry_tests.geometry(sized).definition.basis
    for record, key in ((sized.definition.point, "thrust"), (basis, "thrust"), (basis, "throat_area")):
        assert getattr(replace(record, **{key: 0.001}), key) == 0.001
        for bad in (0.0, float("nan"), float("inf")):
            with pytest.raises(ValueError, match=key):
                replace(record, **{key: bad})


def test_an_injector_record_keeps_each_branch_in_its_place(stub_gateway):
    result = injector_tests.study(injector_tests.sizing())
    for record in (result.definition, result):
        for wrong in ({"oxidiser": record.fuel}, {"fuel": record.oxidiser}):
            with pytest.raises(ValueError, match="in their own place"):
                replace(record, **wrong)
    assert result.definition.branch(Branch.FUEL) is result.definition.fuel
    assert result.definition.branch(Branch.OXIDISER) is result.definition.oxidiser
    basis = result.definition.basis
    assert replace(basis, thrust=0.001).thrust == 0.001
    for bad in (0.0, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="thrust"):
            replace(basis, thrust=bad)


def test_an_injector_branch_that_contradicts_itself_is_refused(stub_gateway):
    result = injector_tests.study(injector_tests.sizing())
    stated, branch = result.definition.oxidiser, result.oxidiser
    for wrong in ({"density": None}, {"density_pressure": 1.0e6}, {"density_source": DensitySource.FLUID_MODEL}):
        with pytest.raises(ValueError, match="a stated density carries its value"):
            replace(stated, **wrong)
    everything = dict.fromkeys((*branch.quantities, *branch.unresolved), "refused")
    empty = dict(status=InjectorStatus.REFUSED, unresolved=everything, quantities={}, ledger=())
    assert replace(branch, **empty).status is InjectorStatus.REFUSED
    for wrong in ({"ledger": branch.ledger}, {"quantities": branch.quantities, "unresolved": {}}):
        with pytest.raises(ValueError, match="carries no quantities and no ledger"):
            replace(branch, **{**empty, **wrong})


def test_the_trades_question_takes_every_positive_pressure_and_mixture(stub_gateway):
    definition = replace(sizing_tests.trade().definition, mixture_ratio=3.0,
                         mixture_ratio_source=MixtureRatioSource.STUDY)
    for key in ("chamber_pressure", "mixture_ratio"):
        assert getattr(replace(definition, **{key: 0.001}), key) == 0.001
        for bad in (0.0, float("nan"), float("inf")):
            with pytest.raises(ValueError, match="finite and positive"):
                replace(definition, **{key: bad})


def test_an_efficiency_of_a_few_per_cent_is_an_efficiency():
    for key in ("eta_cstar", "eta_cf"):
        for value, refused in ((0.01, False), (1.0, False), (0.0, True), (1.001, True)):
            assert (key in [f for _c, f, _m in ConceptInputs(**{key: value}).issues()]) == refused, (key, value)


def test_a_very_small_engine_that_burns_very_shortly_is_a_requirement():
    for key in ("thrust", "burn_time"):
        for value, refused in ((0.01, False), (0.0, True), (float("inf"), True)):
            found = validate_requirement(concept_tests.BASE.replace(**{key: value}))
            assert (key in [i.field for i in found]) == refused, (key, value)


def test_a_sizing_needs_an_area_ratio_above_one(stub_gateway):
    definition = sizing_tests.sized(sizing_tests.trade()).definition
    assert replace(definition, area_ratio=1.001, area_ratio_source=AreaRatioSource.SIZING).area_ratio == 1.001
    with pytest.raises(ValueError, match="above 1"):
        replace(definition, area_ratio=1.0, area_ratio_source=AreaRatioSource.SIZING)


def test_a_sixth_identity_is_the_feed_networks_or_nothing(stub_gateway):
    r = concept_tests.record(concept_tests.chain(with_feed=False))
    assert r.feed_state is not FeedState.CURRENT
    with pytest.raises(ValueError, match="the upstream identities are"):
        replace(r, upstream=(*r.upstream, r.upstream[-1]))


def test_a_part_of_a_stated_gas_names_what_is_missing():
    def missing(**stated):
        return [m.rsplit("Missing: ", 1)[1] for c, _f, m in PowerInputs(**stated).issues()
                if c == "DRIVE_GAS_INCOMPLETE"]

    one, = missing(gas_temperature=900.0)
    assert "cp" in one and "γ" in one and "temperature" not in one
    two, = missing(gas_temperature=900.0, gas_gamma=1.3)
    assert "cp" in two and "γ" not in two and " and " not in two
    assert missing() == missing(gas_temperature=900.0, gas_cp=2500.0, gas_gamma=1.3) == []


def test_an_unstated_injector_input_is_asked_of_its_own_branch(stub_gateway):
    from rocketforge.application.analysis import injector_service

    basis, issues = injector_service.flow_basis(injector_tests.sizing(), stale=False)
    assert basis is not None, issues
    for branch, own, other in ((injector_service.Branch.OXIDISER, "oxidiser", "fuel"),
                               (injector_service.Branch.FUEL, "fuel", "oxidiser")):
        _none, found = injector_service._branch_definition(branch, basis, injector_service.BranchSettings())
        said = " ".join(i.message for i in found if i.field.endswith(("pressure_drop", "discharge_coefficient")))
        assert f"the {own} " in said and other not in said


def test_the_numbers_of_the_two_file_formats_are_the_ones_that_files_carry():
    """A new number needs a new reader; it does not change alone."""
    assert (SIZING_SCHEMA_VERSION, TRADE_SCHEMA_VERSION) == (1, 1)
