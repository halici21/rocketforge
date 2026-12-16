"""LIQ-11: length, envelope and thrust-to-weight rows of the concept ledger
(``LIQ11_MASS_ENVELOPE.md`` §8).

The chain is the LIQ-7 test chain with the stub provider. Expected values are
worked here from the upstream records with the design document's formulas.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis.engine_envelope_service import (
    ENVELOPE_FIELD_DISPLAY,
    envelope_field_display,
)
from rocketforge.engine.concept import ENVELOPE_ROWS, ConceptInputs, ConceptRecord, RowState
from rocketforge.engine.concept_motor import read_concept
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.envelope import ENVELOPE_FIELDS, EnvelopeInputs, NozzleShape
from rocketforge.engine.requirement import RequirementFormatError

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
BELL = EnvelopeInputs(shape=NozzleShape.BELL, bell_fraction=0.8, forward_length=0.35,
                      radial_allowance=0.12)
CONE = EnvelopeInputs(shape=NozzleShape.CONICAL, nozzle_half_angle=math.radians(18.0),
                      forward_length=0.35, radial_allowance=0.12)


@pytest.fixture()
def engine(stub_gateway):
    return concept_tests.chain(with_feed=False)


def recorded(c, envelope=BELL, **inputs) -> ConceptRecord:
    return concept_tests.record(c, replace(concept_tests.INPUTS, envelope=envelope, **inputs))


def row(r, key):
    found = r.row(f"mass.{key}")
    assert found is not None, key
    return found


# ===========================================================================
# by hand
# ===========================================================================

def test_a_bell_engine_by_hand_from_the_upstream_records(engine):
    r = recorded(engine)
    dt, eps = engine.sizing.quantities["throat_diameter"], engine.sizing.quantities["area_ratio"]
    face = engine.geometry.quantities["injector_to_throat_length"]
    de, dc = (engine.sizing.quantities["exit_diameter"],
              engine.geometry.quantities["chamber_diameter"])
    assert de > dc
    nozzle = 0.8 * dt / 2.0 * (math.sqrt(eps) - 1.0) / math.tan(math.radians(15.0))
    thrust = concept_tests.BASE.thrust
    want = {"nozzle_length": nozzle, "thrust_chamber_length": face + nozzle,
            "engine_length": 0.35 + face + nozzle, "hot_gas_diameter": de,
            "envelope_diameter": de + 0.24, "thrust_to_weight": thrust / (850.0 * 9.80665)}
    for key, value in want.items():
        assert row(r, key).state is C and row(r, key).value == pytest.approx(value, rel=1e-12), key
    for key, value in (("bell_fraction", 0.8), ("forward_length", 0.35),
                       ("radial_allowance", 0.12)):
        assert row(r, key).state is S and row(r, key).value == value
    assert row(r, "nozzle_shape").text == "bell" and row(r, "nozzle_shape").state is S
    assert row(r, "nozzle_half_angle").state is NA
    assert row(r, "nozzle_half_angle").reason == "bell nozzle"
    assert row(r, "hot_gas_diameter").note.startswith("nozzle exit")
    assert "dry mass" in row(r, "thrust_to_weight").note
    rows = r.rows_of("mass")
    assert [x.key for x in rows] == ["engine_mass"] + [k for k, *_ in ENVELOPE_ROWS]
    assert rows[0].source == "LIQ-7" and {x.source for x in rows[1:]} == {"LIQ-11"}
    assert all(x.unit == u for x, (_k, _l, u) in zip(rows[1:], ENVELOPE_ROWS, strict=True))


def test_a_conical_engine_by_hand(engine):
    r = recorded(engine, CONE)
    dt, eps = engine.sizing.quantities["throat_diameter"], engine.sizing.quantities["area_ratio"]
    assert row(r, "nozzle_length").value == pytest.approx(
        dt / 2.0 * (math.sqrt(eps) - 1.0) / math.tan(math.radians(18.0)), rel=1e-12)
    assert row(r, "nozzle_half_angle").value == math.radians(18.0)
    assert row(r, "bell_fraction").state is NA
    assert row(r, "bell_fraction").reason == "conical nozzle"


def test_the_chamber_is_the_envelope_when_it_is_the_wider(engine):
    """A small area ratio: the exit is narrower than the chamber."""
    wide = replace(engine.geometry, quantities={**engine.geometry.quantities,
                                                "chamber_diameter": 9.0})
    r = recorded(replace(engine, geometry=wide))
    assert row(r, "hot_gas_diameter").value == 9.0
    assert row(r, "hot_gas_diameter").note.startswith("chamber")
    assert row(r, "envelope_diameter").value == pytest.approx(9.24, rel=1e-14)


def test_zero_is_a_statement_not_a_missing_value(engine):
    r = recorded(engine, replace(BELL, forward_length=0.0, radial_allowance=0.0))
    assert row(r, "engine_length").value == row(r, "thrust_chamber_length").value
    assert row(r, "envelope_diameter").value == row(r, "hot_gas_diameter").value
    assert row(r, "forward_length").state is S and row(r, "forward_length").value == 0.0


# ===========================================================================
# what is missing is named, and nothing is zero
# ===========================================================================

@pytest.mark.parametrize("change, open_rows", [
    ({"shape": None}, {"nozzle_shape": "not stated", "nozzle_half_angle": "nozzle shape not stated",
                       "bell_fraction": "nozzle shape not stated",
                       "nozzle_length": "nozzle shape not stated",
                       "thrust_chamber_length": "nozzle shape not stated",
                       "engine_length": "nozzle shape not stated"}),
    ({"bell_fraction": None}, {"bell_fraction": "not stated",
                               "nozzle_length": "bell length not stated",
                               "thrust_chamber_length": "bell length not stated",
                               "engine_length": "bell length not stated"}),
    ({"shape": NozzleShape.CONICAL}, {"nozzle_half_angle": "not stated",
                                      "nozzle_length": "nozzle half-angle not stated",
                                      "thrust_chamber_length": "nozzle half-angle not stated",
                                      "engine_length": "nozzle half-angle not stated"}),
    ({"forward_length": None}, {"forward_length": "not stated", "engine_length":
                                "length ahead of the injector face not stated"}),
    ({"radial_allowance": None}, {"radial_allowance": "not stated",
                                  "envelope_diameter": "radial allowance not stated"}),
    ({"bell_fraction": None, "forward_length": None},
     {"bell_fraction": "not stated", "nozzle_length": "bell length not stated",
      "thrust_chamber_length": "bell length not stated", "forward_length": "not stated",
      "engine_length": "bell length not stated; length ahead of the injector face not stated"}),
])
def test_each_missing_input_opens_its_rows_and_is_named(engine, change, open_rows):
    r = recorded(engine, replace(BELL, **change))
    found = {x.key: x.reason for x in r.rows_of("mass") if x.state is U}
    assert found == open_rows
    assert all(x.value is None for x in r.rows_of("mass") if x.state is U)


def test_thrust_to_weight_needs_a_stated_mass_and_estimates_none(engine):
    r = recorded(engine, engine_mass=None, mass_basis=None)
    assert row(r, "engine_mass").state is U and row(r, "engine_mass").reason == "no mass stated"
    assert row(r, "thrust_to_weight").state is U
    assert row(r, "thrust_to_weight").reason == "no mass stated"
    assert row(r, "engine_length").state is C


def test_an_upstream_value_that_is_missing_is_named(engine):
    bare = replace(engine.geometry, quantities={
        k: v for k, v in engine.geometry.quantities.items()
        if k not in ("injector_to_throat_length", "chamber_diameter")})
    r = recorded(replace(engine, geometry=bare))
    assert row(r, "nozzle_length").state is C
    assert row(r, "engine_length").reason == "no injector-face-to-throat length from LIQ-5"
    for key in ("hot_gas_diameter", "envelope_diameter"):
        assert row(r, key).state is U and "no chamber diameter from LIQ-5" in row(r, key).reason


# ===========================================================================
# inputs, warning, record
# ===========================================================================

@pytest.mark.parametrize("key, value", [
    ("nozzle_half_angle", 0.0), ("nozzle_half_angle", math.pi / 2.0), ("bell_fraction", 0.0),
    ("forward_length", -1.0e-9), ("radial_allowance", -0.1), ("radial_allowance", math.inf),
    ("forward_length", math.nan)])
def test_an_input_outside_its_domain_is_refused(engine, key, value):
    base = CONE if key == "nozzle_half_angle" else BELL
    inputs = ConceptInputs(envelope=replace(base, **{key: value}))
    words = next(w for k, _n, _d, w in ENVELOPE_FIELDS if k == key)
    issues = service.input_issues(inputs)
    assert [(i.code, i.field) for i in issues] == [("ENVELOPE_INPUT_INVALID", key)]
    assert issues[0].message.endswith(f"must be {words}.")
    with pytest.raises(ValueError):
        concept_tests.record(engine, inputs)


def test_the_other_shape_s_input_is_kept_on_the_page_and_out_of_the_record(engine):
    """Even an invalid one: it does not apply to this engine."""
    r = recorded(engine, replace(BELL, nozzle_half_angle=-1.0))
    assert r.inputs.envelope == BELL
    assert r == recorded(engine)
    basis, issues = concept_tests.resolve(engine)
    typed = replace(concept_tests.INPUTS, envelope=replace(BELL, nozzle_half_angle=0.3))
    assert service.stale_reasons(r, basis, issues, typed) == []
    typed = replace(typed, envelope=replace(BELL, bell_fraction=0.7))
    assert service.stale_reasons(r, basis, issues, typed) == [
        "a stated input on this page changed"]


def test_without_an_envelope_input_the_record_is_what_liq7_wrote(engine):
    # a length input typed without a shape is not used by anything
    for envelope in (EnvelopeInputs(), EnvelopeInputs(bell_fraction=0.8)):
        r = recorded(engine, envelope)
        assert [(x.key, x.source) for x in r.rows_of("mass")] == [
            ("engine_mass", "LIQ-7"), ("engine_length", "LIQ-7"), ("envelope_diameter", "LIQ-7")]
        assert concept_tests.before_liq13(r).schema_version == 1 and "envelope" not in json.loads(r.to_json())["inputs"]
        assert row(r, "engine_length").reason == (
            "nozzle shape not stated; length ahead of the injector face not stated")
        assert row(r, "envelope_diameter").reason == "radial allowance not stated"


@pytest.mark.parametrize("envelope", [BELL, CONE, EnvelopeInputs(radial_allowance=0.0)])
def test_version_five_round_trips_and_a_hand_edit_is_refused(engine, envelope):
    assert recorded(engine, envelope).schema_version == 6
    r = concept_tests.before_liq13(recorded(engine, envelope))
    assert r.schema_version == 5
    payload = json.loads(r.to_json())
    assert payload["version"] == 5
    assert ConceptRecord.from_json(r.to_json()) == r
    with pytest.raises(RequirementFormatError, match="content is version 5, not 4"):
        ConceptRecord.from_dict(dict(payload, version=4))
    payload["inputs"]["envelope"]["radial_allowance"] = 0.5
    with pytest.raises(RequirementFormatError, match="fingerprint"):
        ConceptRecord.from_dict(payload)
    payload["inputs"]["envelope"]["width"] = 1.0
    with pytest.raises(RequirementFormatError, match="unknown envelope inputs"):
        ConceptRecord.from_dict(payload)


def test_the_vehicle_side_reads_a_version_five_and_a_version_six_record(engine):
    concept = read_concept(recorded(engine).to_dict())
    assert concept.engine_mass == 850.0
    older = read_concept(concept_tests.before_liq13(recorded(engine)).to_dict())
    assert replace(older, fingerprint=concept.fingerprint) == concept
    assert concept == replace(read_concept(recorded(engine, EnvelopeInputs()).to_dict()),
                              fingerprint=concept.fingerprint)


def test_two_cones_for_one_nozzle_are_named(engine):
    def codes(envelope, angle):
        cooling = CoolingInputs(cooled_area_ratio=6.0, diverging_half_angle=angle)
        return service.envelope_warnings(recorded(engine, envelope, cooling=cooling))

    warned = codes(CONE, math.radians(15.0))
    assert [w.code for w in warned] == ["NOZZLE_CONE_DIFFERS_FROM_COOLING"]
    assert "half-angle of 18° and the cooling estimate 15°" in warned[0].message
    assert codes(CONE, math.radians(18.0)) == ()
    assert codes(CONE, None) == () and codes(BELL, math.radians(15.0)) == ()


# ===========================================================================
# presentation
# ===========================================================================

def test_the_page_shows_the_length_input_of_the_stated_shape_only():
    def keys(shape):
        return [k for k, *_ in envelope_field_display(shape)]

    assert keys(None) == ["forward_length", "radial_allowance"]
    assert keys(NozzleShape.CONICAL) == ["nozzle_half_angle", "forward_length", "radial_allowance"]
    assert keys(NozzleShape.BELL) == ["bell_fraction", "forward_length", "radial_allowance"]
    assert [k for k, *_ in ENVELOPE_FIELD_DISPLAY] == [k for k, *_ in ENVELOPE_FIELDS]


def test_the_ledger_shows_the_values_with_their_caveats(engine):
    rows = {x["rowKey"]: x for x in service.ledger_rows(recorded(engine))}
    shape, bell = rows["mass.nozzle_shape"], rows["mass.bell_fraction"]
    assert shape["rowValue"] == "Bell" and (bell["rowValue"], bell["rowUnit"]) == ("80", "%")
    length = rows["mass.engine_length"]
    value = row(recorded(engine), "engine_length").value
    assert (length["rowValue"], length["rowUnit"]) == (format(value * 1e3, ",.1f"), "mm")
    assert "η_CF" in rows["mass.nozzle_length"]["rowReason"]
    assert "inside the wall" in rows["mass.hot_gas_diameter"]["rowReason"]
    assert "no gimbal travel" in rows["mass.envelope_diameter"]["rowReason"]
    assert rows["mass.nozzle_half_angle"]["rowState"] == "Not applicable"
