"""AER-6d in the controllers: Vehicle Stability's motor source and Flight's pressure term.

Without QML. The real VehicleStabilityController feeds the real
FlightController, as in the application.
"""

from __future__ import annotations

import dataclasses
import json
import pathlib

import pytest

pytest.importorskip("PySide6")

from rocketforge.application.analysis import flight_service  # noqa: E402
from rocketforge.application.analysis.flight_controller import FlightController  # noqa: E402
from rocketforge.application.analysis.vehicle_stability_controller import (  # noqa: E402
    VehicleStabilityController,
)
from rocketforge.engine.concept_motor import ThrustBasis  # noqa: E402

DATA = pathlib.Path(__file__).resolve().parents[1] / "engine" / "data"
CORRECTED = (DATA / "engine_concept_36kn_corrected.json").read_text(encoding="utf-8")
IDEAL_ONLY = (DATA / "engine_concept_36kn_ideal_only.json").read_text(encoding="utf-8")
F_D, T_B = 36000.0, 40.0


def _row(text: str, row_id: str) -> dict:
    return next(r for r in json.loads(text)["rows"]
                if f"{r['group']}.{r['key']}" == row_id and not r.get("branch"))


@pytest.fixture()
def pages():
    vehicle = VehicleStabilityController()
    return vehicle, FlightController(vehicle)


def test_a_loaded_concept_waits_for_a_basis(pages):
    v, _ = pages
    v.loadExample("large")
    example_motor = v.vehicle().motor
    before = v.evaluations
    assert v.loadConceptJson(CORRECTED)
    assert v.evaluations == before + 1
    assert v.conceptLoaded and not v.conceptInUse and v.thrustBasisIndex == 0
    assert v.vehicle().motor == example_motor
    assert v.motorSourceText.startswith("Example motor")
    assert "Choose a thrust basis" in v.conceptMessage
    assert v.motorModel.count() == 10                 # the carried rows only


def test_choosing_the_basis_flies_the_concept(pages):
    v, _ = pages
    v.loadExample("large")
    v.loadConceptJson(CORRECTED)
    before = v.evaluations
    v.setThrustBasis(1)
    assert v.evaluations == before + 1
    assert v.conceptInUse and v.thrustBasisIndex == 1
    motor = v.vehicle().motor
    assert motor.thrust_curve == ((0.0, F_D), (T_B, F_D))
    assert motor.propellant_mass == pytest.approx(
        _row(CORRECTED, "chamber.mass_flow")["value"] * T_B, rel=1e-15)
    assert v.motorSourceText.startswith("Engine concept " + json.loads(CORRECTED)["fingerprint"][:10])
    assert v.motorModel.count() == 12
    titles = [r["title"] for r in v.equationModel.rows()]
    assert "Concept motor thrust (ideal basis)" in titles
    assert "Concept motor propellant" in titles
    v.setThrustBasis(1)                               # the same choice evaluates nothing
    assert v.evaluations == before + 1


def test_the_corrected_basis_and_its_refusal(pages):
    v, _ = pages
    v.loadExample("large")
    v.loadConceptJson(CORRECTED)
    v.setThrustBasis(2)
    ratio = (_row(CORRECTED, "chamber.corrected_specific_impulse")["value"]
             / _row(CORRECTED, "chamber.specific_impulse")["value"])
    assert v.concept_motor().basis is ThrustBasis.CORRECTED
    assert v.vehicle().motor.thrust_curve[0][1] == pytest.approx(F_D * ratio, rel=1e-15)
    v.loadConceptJson(IDEAL_ONLY)                     # a new record: the basis starts over
    assert v.thrustBasisIndex == 0
    v.setThrustBasis(2)
    assert not v.conceptInUse
    assert v.conceptMessage.startswith("CONCEPT_BASIS_UNAVAILABLE")
    assert v.vehicle().motor.label == "Illustrative liquid engine"


def test_a_bad_record_is_not_loaded_and_changes_nothing(pages):
    v, _ = pages
    v.loadExample("large")
    v.loadConceptJson(CORRECTED)
    v.setThrustBasis(1)
    motor = v.vehicle().motor
    edited = CORRECTED.replace('"value": 36000.0', '"value": 36001.0', 1)
    assert edited != CORRECTED
    assert not v.loadConceptJson(edited)
    assert v.conceptMessage.startswith("Not loaded — CONCEPT_FILE_INVALID")
    assert v.conceptInUse and v.vehicle().motor == motor


def test_the_example_motor_comes_back(pages):
    v, _ = pages
    v.loadExample("large")
    v.loadConceptJson(CORRECTED)
    v.setThrustBasis(1)
    v.useExampleMotor()
    assert not v.conceptLoaded and not v.conceptInUse and v.motorModel.count() == 0
    assert v.vehicle().motor.label == "Illustrative liquid engine"


def test_the_concept_survives_a_change_of_example(pages):
    v, _ = pages
    v.loadExample("large")
    v.loadConceptJson(CORRECTED)
    v.setThrustBasis(1)
    v.loadExample("small")
    assert v.conceptInUse
    assert v.vehicle().motor.propellant_x_cg == pytest.approx(
        v.concept_motor().motor.propellant_x_cg)
    codes = [r["code"] for r in v.diagnosticModel.rows()]
    assert "CONCEPT_NOZZLE_WIDER" in codes            # 216 mm on a 54 mm rocket
    v.loadExample("large")
    codes = [r["code"] for r in v.diagnosticModel.rows()]
    assert "CONCEPT_NOZZLE_WIDER" not in codes
    # the fixture is a gas-generator concept recorded before LIQ-8: its drive flow is open
    assert "CONCEPT_DRIVE_FLOW_MISSING" in codes


def test_flight_takes_the_pressure_term_from_the_concept(pages):
    v, f = pages
    v.loadExample("large")
    f.setInput("nozzle_exit_mm", "100")
    f.setInput("thrust_reference_kpa", "50")
    assert f._inputs().nozzle_exit_diameter == pytest.approx(0.1)
    v.loadConceptJson(CORRECTED)
    v.setThrustBasis(1)
    assert f.conceptInUse
    inputs = f._inputs()
    assert inputs.nozzle_exit_diameter == _row(CORRECTED, "chamber.exit_diameter")["value"]
    assert inputs.thrust_reference_pressure == _row(
        CORRECTED, "requirement.design_ambient_pressure")["value"]
    assert f.inputValues["nozzle_exit_mm"] == f"{inputs.nozzle_exit_diameter * 1e3:.6g}"
    v.useExampleMotor()
    assert not f.conceptInUse and f._inputs().nozzle_exit_diameter == pytest.approx(0.1)


def test_a_new_basis_makes_the_flight_stale_and_computes_nothing(pages):
    v, f = pages
    v.loadExample("large")
    v.loadConceptJson(CORRECTED)
    v.setThrustBasis(1)
    f.compute()
    assert f.computations == 1 and not f.resultStale
    v.setThrustBasis(2)
    assert f.resultStale and f.computations == 1


def test_over_expansion_at_the_site_is_a_warning(pages):
    v, f = pages
    v.loadExample("large")                            # sea-level site, 101.3 kPa
    v.loadConceptJson(CORRECTED)                      # exit pressure 90.4 kPa
    v.setThrustBasis(1)
    f.compute()
    codes = [r["code"] for r in f.diagnosticModel.rows()]
    assert "CONCEPT_OVEREXPANDED" in codes
    cm = v.concept_motor()
    high = dataclasses.replace(f._inputs(), site_altitude=2000.0)
    assert flight_service.concept_warnings(cm, high) == []    # 79.5 kPa there
    assert flight_service.concept_warnings(None, f._inputs()) == []


def test_a_record_with_another_nozzle_makes_the_flight_stale(pages):
    """Same thrust, flow and burn time, another exit: only the pressure term moved."""
    from rocketforge.engine.propulsion_system.records import fingerprint

    v, f = pages
    v.loadExample("large")
    v.loadConceptJson(CORRECTED)
    v.setThrustBasis(1)
    f.compute()
    motor = v.vehicle().motor
    p = json.loads(CORRECTED)
    for r in p["rows"]:
        if r["key"] == "exit_diameter" and r["group"] == "chamber":
            r["value"] = r["value"] * 1.2
    body = {k: val for k, val in p.items() if k not in ("schema", "version", "fingerprint")}
    p["fingerprint"] = fingerprint(body)
    assert v.loadConceptJson(json.dumps(p))
    v.setThrustBasis(1)
    assert v.vehicle().motor.thrust_curve == motor.thrust_curve
    assert v.vehicle().motor.propellant_mass == motor.propellant_mass
    assert f.resultStale and f.computations == 1
