"""AER-6d: a vehicle motor from an engine concept record (M1-M5, M7).

The two records in ``data/`` were written by the LIQ-7 code (branch
``design/engine-concept-scope``) with the test stub thermochemistry
provider, so their numbers are a test chain's, not NASA CEA values: a 36 kN,
40 s O2/CH4 gas-generator concept sized at 5 MPa with an area ratio of 8.
``corrected`` states both efficiencies (0.96, 0.97); ``ideal_only`` states
none. The tests read each expected value from the record by its row id,
never through the code under test.
"""

from __future__ import annotations

import copy
import json
import math
import pathlib

import pytest

from rocketforge.engine.concept_motor import (
    MOTOR_ROWS,
    ConceptMotorError,
    ThrustBasis,
    concept_motor,
    read_concept,
    read_concept_json,
)
from rocketforge.engine.propulsion_system.records import fingerprint
from rocketforge.engine.vehicle import example_flight_inputs, large_example
from rocketforge.engineering.vehicle import simulate_flight
from rocketforge.engineering.vehicle.fin_design import ATMOSPHERE_MODEL
from rocketforge.engineering.vehicle.mass import burn_time, impulse_at, total_impulse
from rocketforge.physics.atmosphere import standard_atmosphere

DATA = pathlib.Path(__file__).parent / "data"


def payload(name: str = "corrected") -> dict:
    return json.loads((DATA / f"engine_concept_36kn_{name}.json").read_text(encoding="utf-8"))


def row(p: dict, row_id: str) -> dict:
    return next(r for r in p["rows"] if f"{r['group']}.{r['key']}" == row_id
                and not r.get("branch"))


def resealed(p: dict) -> dict:
    """The payload with its fingerprint recomputed, as if recorded that way."""
    body = {k: v for k, v in p.items() if k not in ("schema", "version", "fingerprint")}
    return dict(p, fingerprint=fingerprint(body))


# -- M1, M2: reading -----------------------------------------------------------

def test_the_reader_carries_the_rows_by_hand():
    p = payload()
    c = read_concept(p)
    assert c.fingerprint == p["fingerprint"]
    assert c.thrust == row(p, "requirement.target_thrust")["value"] == 36000.0
    assert c.burn_time == row(p, "requirement.burn_time")["value"] == 40.0
    assert c.design_ambient == row(p, "requirement.design_ambient_pressure")["value"]
    assert c.mass_flow == row(p, "chamber.mass_flow")["value"]
    assert c.exit_diameter == row(p, "chamber.exit_diameter")["value"]
    assert c.exit_pressure == row(p, "chamber.exit_pressure")["value"]
    assert c.isp_ideal == row(p, "chamber.specific_impulse")["value"]
    assert c.isp_corrected == row(p, "chamber.corrected_specific_impulse")["value"]
    assert c.engine_mass == row(p, "mass.engine_mass")["value"] == 95.0
    assert c.pair == row(p, "requirement.propellant_pair")["text"]
    assert [u[0] for u in c.upstream] == ["LIQ-2", "LIQ-3", "LIQ-4", "LIQ-5", "LIQ-6"]


def test_an_unstated_correction_is_carried_with_its_reason():
    p = payload("ideal_only")
    c = read_concept(p)
    assert c.isp_corrected is None and c.engine_mass is None
    assert c.corrected_reason == row(p, "chamber.corrected_specific_impulse")["reason"]
    assert "not stated" in c.corrected_reason


@pytest.mark.parametrize("change, words", [
    (lambda p: dict(p, schema="rocketforge.vehicle-definition"), "Not an engine concept"),
    (lambda p: dict(p, version=10), "version 10"),
    (lambda p: dict(p, version=9), "content is version 1"),
    (lambda p: dict(p, version=8), "content is version 1"),
    (lambda p: dict(p, version=7), "content is version 1"),
    (lambda p: dict(p, version=6), "content is version 1"),
    (lambda p: dict(p, version=2), "content is version 1"),
    (lambda p: dict(p, rows=[dict(r, value=r["value"] * 1.01)
                             if r["key"] == "target_thrust" else r for r in p["rows"]]),
     "fingerprint"),
])
def test_a_wrong_or_edited_file_is_refused(change, words):
    with pytest.raises(ConceptMotorError) as caught:
        read_concept(change(payload()))
    assert caught.value.code == "CONCEPT_FILE_INVALID" and words in str(caught.value)


def test_text_that_is_not_json_is_refused():
    with pytest.raises(ConceptMotorError) as caught:
        read_concept_json("{not json")
    assert caught.value.code == "CONCEPT_FILE_INVALID"


@pytest.mark.parametrize("row_id", [r for r, _ in MOTOR_ROWS])
def test_each_needed_row_unresolved_is_refused_with_its_reason(row_id):
    p = copy.deepcopy(payload())
    target = row(p, row_id)
    target.update(state="unresolved", value=None, text="", reason="made open for the test")
    with pytest.raises(ConceptMotorError) as caught:
        read_concept(resealed(p))
    assert caught.value.code == "CONCEPT_ROW_UNRESOLVED" and caught.value.row == row_id
    assert "made open for the test" in str(caught.value)


def test_a_missing_needed_row_is_refused():
    p = copy.deepcopy(payload())
    p["rows"] = [r for r in p["rows"] if r["key"] != "exit_diameter"]
    with pytest.raises(ConceptMotorError) as caught:
        read_concept(resealed(p))
    assert caught.value.row == "chamber.exit_diameter" and "no such row" in str(caught.value)


def test_the_fixtures_are_records_liq7_reads_and_writes_unchanged():
    """The contract after the merge (M1): one owner of the format."""
    from rocketforge.engine.concept import ConceptRecord

    for name in ("corrected", "ideal_only"):
        text = (DATA / f"engine_concept_36kn_{name}.json").read_text(encoding="utf-8")
        assert ConceptRecord.from_json(text).to_json() + "\n" == text


# -- M3, M4: the motor -----------------------------------------------------------

VEHICLE_MOTOR = large_example().motor


def test_the_ideal_motor_is_the_design_point():
    p = payload()
    cm = concept_motor(read_concept(p), ThrustBasis.IDEAL, VEHICLE_MOTOR)
    f, tb = 36000.0, 40.0
    mdot = row(p, "chamber.mass_flow")["value"]
    assert cm.motor.thrust_curve == ((0.0, f), (tb, f))
    assert cm.thrust == f and burn_time(cm.motor) == tb
    assert cm.propellant_mass == pytest.approx(mdot * tb, rel=1e-15)
    assert total_impulse(cm.motor) == pytest.approx(f * tb, rel=1e-15)
    assert impulse_at(cm.motor, tb / 4) == pytest.approx(f * tb / 4, rel=1e-15)
    d = row(p, "chamber.exit_diameter")["value"]
    assert cm.exit_area == pytest.approx(math.pi * d * d / 4.0, rel=1e-15)
    assert cm.reference_pressure == row(p, "requirement.design_ambient_pressure")["value"]


def test_the_corrected_motor_scales_by_the_isp_ratio_at_the_same_flow():
    p = payload()
    ideal = concept_motor(read_concept(p), ThrustBasis.IDEAL, VEHICLE_MOTOR)
    corrected = concept_motor(read_concept(p), ThrustBasis.CORRECTED, VEHICLE_MOTOR)
    ratio = (row(p, "chamber.corrected_specific_impulse")["value"]
             / row(p, "chamber.specific_impulse")["value"])
    assert ratio == pytest.approx(0.96 * 0.97, rel=1e-12)
    assert corrected.thrust == pytest.approx(36000.0 * ratio, rel=1e-15)
    assert corrected.propellant_mass == ideal.propellant_mass      # the flow is not re-sized


def test_the_corrected_basis_needs_both_factors():
    with pytest.raises(ConceptMotorError) as caught:
        concept_motor(read_concept(payload("ideal_only")), ThrustBasis.CORRECTED, VEHICLE_MOTOR)
    assert caught.value.code == "CONCEPT_BASIS_UNAVAILABLE"
    assert "not stated" in str(caught.value)


def test_the_propellant_sits_where_the_vehicle_keeps_it():
    cm = concept_motor(read_concept(payload()), ThrustBasis.IDEAL, VEHICLE_MOTOR)
    assert cm.motor.propellant_x_cg == VEHICLE_MOTOR.propellant_x_cg
    assert cm.motor.propellant_pitch_inertia == pytest.approx(
        VEHICLE_MOTOR.propellant_pitch_inertia * cm.propellant_mass
        / VEHICLE_MOTOR.propellant_mass, rel=1e-15)


def test_no_vehicle_motor_means_no_propellant_place():
    with pytest.raises(ConceptMotorError) as caught:
        concept_motor(read_concept(payload()), ThrustBasis.IDEAL, None)
    assert caught.value.code == "CONCEPT_NO_PROPELLANT_PLACE"


@pytest.mark.parametrize("state, value, counted", [
    ("computed", 0.5, 0.5), ("not_applicable", None, 0.0), ("unresolved", None, 0.0)])
def test_the_turbine_drive_flow_counts_in_the_propellant_when_known(state, value, counted):
    """LIQ-8 §7: a gas-generator engine burns (mdot_c + mdot_g) t_b."""
    p = copy.deepcopy(payload())
    row(p, "cycle.turbine_flow").update(state=state, value=value,
                                        reason="" if value else "made so for the test")
    c = read_concept(resealed(p))
    cm = concept_motor(c, ThrustBasis.IDEAL, VEHICLE_MOTOR)
    mdot = row(p, "chamber.mass_flow")["value"]
    assert cm.propellant_mass == pytest.approx((mdot + counted) * 40.0, rel=1e-15)
    assert c.drive_flow == value and cm.thrust == 36000.0      # the thrust is the chamber's
    assert c.drive_flow_reason == ("made so for the test" if state == "unresolved" else "")


# -- M5: the pressure term in flight ----------------------------------------------

def test_the_flight_thrust_follows_the_pressure_term():
    """F(h) = F + (p_d - p_a(h)) A_e at every thrusting sample (AER-6a F9)."""
    import dataclasses

    cm = concept_motor(read_concept(payload()), ThrustBasis.IDEAL, VEHICLE_MOTOR)
    vehicle = dataclasses.replace(large_example(), motor=cm.motor)
    inputs = dataclasses.replace(example_flight_inputs("large"),
                                 nozzle_exit_diameter=cm.exit_diameter,
                                 thrust_reference_pressure=cm.reference_pressure)
    flight = simulate_flight(vehicle, inputs).value
    thrusting = [s for s in flight.samples if 0.0 < s.time < 40.0]
    assert len(thrusting) > 10
    for s in thrusting:
        p_a = standard_atmosphere(ATMOSPHERE_MODEL,
                                  inputs.site_altitude + s.altitude).value.pressure
        assert s.thrust == pytest.approx(cm.thrust + (cm.reference_pressure - p_a) * cm.exit_area,
                                         rel=1e-12)
    # At the design ambient (sea level, on the pad) the thrust is F itself.
    pad = flight.samples[0]
    assert pad.altitude == 0.0 and pad.thrust == pytest.approx(cm.thrust, rel=1e-12)
