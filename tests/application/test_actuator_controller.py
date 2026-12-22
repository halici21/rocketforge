"""AER-10 Actuators controller and presentation, without QML."""

from __future__ import annotations

import math

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Signal  # noqa: E402

from rocketforge.application.analysis import actuator_service as service  # noqa: E402
from rocketforge.application.analysis.actuator_controller import (  # noqa: E402
    ActuatorController,
)
from rocketforge.application.analysis.control_surface_controller import (  # noqa: E402
    ControlSurfaceController,
)
from rocketforge.engine.vehicle import EXAMPLE_ACTUATORS, EXAMPLE_VEHICLES  # noqa: E402
from rocketforge.engineering.vehicle import (  # noqa: E402
    ServoSpec,
    StepperSpec,
    analyse_actuators,
    analyse_vehicle,
)


class _Vehicles(QObject):
    resultChanged = Signal()

    def __init__(self):
        QObject.__init__(self)
        self._vehicle = self._key = self._analysis = None

    def load(self, key, vehicle=None):
        self._key, self._vehicle = key, vehicle or EXAMPLE_VEHICLES[key]()
        self._analysis = analyse_vehicle(self._vehicle).value
        self.resultChanged.emit()

    def vehicle(self):
        return self._vehicle

    def analysis(self):
        return self._analysis

    def example(self):
        return self._key


class Chain:
    def __init__(self):
        self.vehicles = _Vehicles()
        self.control = ControlSurfaceController(self.vehicles)
        self.page = ActuatorController(self.vehicles, self.control)

    def ready(self, key="small"):
        self.vehicles.load(key)
        self.control.compute()
        assert self.page.hasUpstream
        return self.page


@pytest.fixture
def chain(qt_app):
    return Chain()


def test_nothing_is_computed_before_compute(chain):
    page = chain.ready()
    assert page.canCompute and not page.hasResult and page.computations == 0
    assert page.statusLabel == "Not computed"


def test_the_page_waits_for_the_hinge_load(chain):
    chain.vehicles.load("small")
    page = chain.page
    assert page.hasVehicle and not page.hasUpstream and not page.canCompute
    page.compute()
    assert page.computations == 0
    assert "Control Surfaces" in page.message


def test_the_example_seeds_both_motors(chain):
    page = chain.ready()
    e = EXAMPLE_ACTUATORS["small"]
    assert page.servoStated and page.stepperStated
    assert float(page.inputValues["servo_t60"]) == pytest.approx(
        (math.pi / 3.0) / e["servo"][2], rel=1e-5)
    assert float(page.inputValues["st_l_mh"]) == pytest.approx(1000.0 * e["stepper"][5])
    assert float(page.inputValues["st_inertia_gcm2"]) == pytest.approx(e["stepper"][7] * 1e7)


def test_compute_matches_the_engineering_model(chain):
    page = chain.ready()
    page.compute()
    assert page.hasAnalysis and page.computations == 1
    e = EXAMPLE_ACTUATORS["small"]
    control = chain.control.result()
    direct = analyse_actuators(chain.vehicles.vehicle(), control.solution.value,
                               control.inputs.condition.angle_of_attack, e["step"],
                               ServoSpec(*e["servo"]), StepperSpec(*e["stepper"])).value
    a = page.result().solution.value
    assert a.servo.metrics.final_error == pytest.approx(direct.servo.metrics.final_error,
                                                        rel=1e-12)
    assert a.stepper.lost_steps == direct.stepper.lost_steps
    rows = {r["key"]: r for r in page.loadModel.rows()}
    assert float(rows["design"]["rowValue"]) == pytest.approx(
        control.solution.value.hinge.design_moment, rel=1e-3)
    assert page.frameCount == service.FRAME_COUNT
    assert page.frameIndex == page.frameCount - 1
    assert page.commandDeg == pytest.approx(10.0)
    assert page.rotorTeeth == 50
    assert len(page.servoResponse) == len(a.servo.times)
    assert page.stepperCommand[-1]["y"] == pytest.approx(math.degrees(a.stepper.commands[-1]))
    assert page.designHingeMoment == pytest.approx(a.load.design_moment)


def test_an_empty_field_leaves_that_motor_out(chain):
    page = chain.ready()
    page.setInput("st_rate", "")
    assert not page.stepperStated and page.canCompute
    page.compute()
    assert page.hasServo and not page.hasStepper
    assert page.stepperModel.rows() == []
    page.setInput("servo_kp", "")
    assert not page.canCompute


def test_a_changed_input_or_hinge_load_makes_the_result_stale(chain):
    page = chain.ready()
    page.compute()
    page.setInput("servo_kp", "20")
    assert page.resultStale and page.statusLabel.startswith("Stale")
    page.setInput("servo_kp", "10")
    assert not page.resultStale
    chain.control.setInput("alpha_deg", "6")
    assert not page.hasUpstream and page.resultStale
    chain.control.compute()
    assert page.resultStale        # a new hinge load: compute again
    page.compute()
    assert not page.resultStale


def test_handing_a_motor_back_leaves_this_result_fresh(chain):
    page = chain.ready()
    page.compute()
    a = page.result().solution.value
    page.applyServo()
    values = chain.control.inputValues
    assert float(values["torque"]) == pytest.approx(a.servo.equivalent.torque, rel=1e-5)
    assert float(values["rate_deg"]) == pytest.approx(math.degrees(a.servo.equivalent.rate),
                                                      rel=1e-5)
    assert float(values["bandwidth"]) == pytest.approx(a.servo.equivalent.bandwidth, rel=1e-5)
    assert chain.control.resultStale      # Control Surfaces must compute again
    assert page.hasUpstream and not page.resultStale
    chain.control.compute()               # the same hinge load, another stated actuator
    assert not chain.control.resultStale and not page.resultStale
    page.applyStepper()
    assert float(chain.control.inputValues["torque"]) == pytest.approx(
        a.stepper.equivalent.torque, rel=1e-5)
    rows = {r["key"]: r for r in page.compareModel.rows()}
    assert rows["torque"]["servo"] == f"{a.servo.equivalent.torque:.4g}"
    assert rows["torque"]["stated"] == f"{1.0:.4g}"   # the result's own stated actuator


def test_a_refusal_shows_its_reason(chain):
    page = chain.ready()
    page.setInput("step_deg", "40")
    page.compute()
    assert page.hasResult and not page.hasAnalysis and page.statusLabel == "Refused"
    codes = [d["code"] for d in page.diagnosticModel.rows()]
    assert "ACTUATOR_INPUT_INVALID" in codes


def test_the_player_reads_stored_frames(chain):
    page = chain.ready()
    page.compute()
    n = page.computations
    page.setFrame(0)
    assert page.frameServoDeg == 0.0 and page.frameTimeMs == 0.0
    page.setFrame(60)
    assert page.frameTimeMs > 0.0 and page.frameServoDeg > 0.0
    assert page.frameRotorDeg == pytest.approx(
        page.frameStepperDeg * EXAMPLE_ACTUATORS["small"]["stepper"][8])
    page.setFrame(10 ** 6)
    assert page.frameIndex == page.frameCount - 1
    assert page.computations == n


def test_a_sized_rocket_starts_with_empty_motors(chain):
    chain.vehicles.load("small")
    chain.vehicles._key = "sized-1"
    chain.vehicles.resultChanged.emit()
    assert not chain.page.servoStated and not chain.page.stepperStated


def test_the_large_rocket_runs_both_motors(chain):
    page = chain.ready("large")
    page.compute()
    assert page.hasServo and page.hasStepper
    eqs = [e["title"] for e in page.equationModel.rows()]
    assert "Stepper torque against rotor angle" in eqs and "Position loop, small signal" in eqs
