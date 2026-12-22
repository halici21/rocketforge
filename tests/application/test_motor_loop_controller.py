"""AER-11: the motor chooser of Pitch Control and Controlled Flight, without QML."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from test_controlled_flight_controller import _Vehicles  # noqa: E402  (same directory)

from rocketforge.application.analysis import controlled_flight_service as service  # noqa: E402
from rocketforge.application.analysis import pitch_control_service as pcs  # noqa: E402
from rocketforge.application.analysis.actuator_controller import ActuatorController  # noqa: E402
from rocketforge.application.analysis.control_surface_controller import (  # noqa: E402
    ControlSurfaceController,
)
from rocketforge.application.analysis.controlled_flight_controller import (  # noqa: E402
    ControlledFlightController,
)
from rocketforge.application.analysis.flight_controller import FlightController  # noqa: E402
from rocketforge.application.analysis.motor_choice import MotorChoice, motor_note  # noqa: E402
from rocketforge.application.analysis.pitch_control_controller import (  # noqa: E402
    PitchControlController,
)
from rocketforge.engine.vehicle import EXAMPLE_ACTUATORS  # noqa: E402
from rocketforge.engineering.vehicle import MotorFacts, ServoSpec, StepperSpec  # noqa: E402


class Chain:
    """The pages in the order main.py builds them."""

    def __init__(self, app):
        self.app = app
        self.vehicles = _Vehicles()
        self.flight = FlightController(self.vehicles)
        self.control = ControlSurfaceController(self.vehicles)
        self.motors = ActuatorController(self.vehicles, self.control)
        self.pitch = PitchControlController(self.vehicles, self.control, None, self.motors)
        self.page = ControlledFlightController(self.vehicles, self.flight, self.control,
                                               self.pitch, None, self.motors)

    def ready(self, key="small"):
        self.vehicles.load(key)
        self.page.computeUpstream()
        assert self.page.ready, self.page.upstreamMessage
        return self.page

    def fly(self, limit=400):
        self.page.run()
        for _ in range(limit):
            if not self.page.busy:
                return self.page
            self.app.processEvents()
        raise AssertionError("the flights did not finish")


def read(model):
    """The rows of a RowListModel as dicts."""
    names = {k: bytes(v).decode() for k, v in model.roleNames().items()}
    return [{n: model.data(model.index(i, 0), k) for k, n in names.items()}
            for i in range(model.rowCount())]


@pytest.fixture()
def chain(qt_app):
    return Chain(qt_app)


@pytest.fixture(scope="module")
def flown(qt_app):
    c = Chain(qt_app)
    c.ready()
    c.page.setMotor(2)
    c.fly()
    return c


def test_the_actuators_page_hands_over_a_valid_motor_or_a_reason(chain):
    spec, why = chain.motors.stated_motor("servo")
    assert spec is None and "every field of the DC servo" in why
    chain.vehicles.load("small")
    for kind, made in (("servo", ServoSpec), ("stepper", StepperSpec)):
        spec, why = chain.motors.stated_motor(kind)
        assert why == "" and spec == made(*EXAMPLE_ACTUATORS["small"][kind])
    chain.motors.setInput("servo_kp", "-3")
    spec, why = chain.motors.stated_motor("servo")
    assert spec is None and why.startswith("On Actuators: ")
    assert chain.motors.stated_motor("stepper")[0] is not None


def test_a_choice_without_an_actuators_page_changes_nothing():
    choice = MotorChoice(None)
    assert not choice.choose(1) and choice.spec("fins") == (None, "")
    assert motor_note(MotorFacts("stepper", peak_load_angle=1.0, lost_steps=0)) == "no step lost"
    assert motor_note(MotorFacts("stepper", lost_steps=-8)) == "8 full steps lost"
    assert motor_note(MotorFacts("servo")) == "—"


# -- Pitch Control ------------------------------------------------------------------


def test_the_stated_actuator_is_the_default_and_the_choice_makes_the_result_stale(chain):
    chain.ready()
    p = chain.pitch
    assert p.motorIndex == 0 and len(p.runNames) == 6 and p.statusLabel.startswith("Computed")
    chain.motors.setInput("servo_kp", "12")             # not chosen: nothing to do with it
    assert p.statusLabel.startswith("Computed")
    before = p.computations
    p.setMotor(1)
    assert p.motorIndex == 1 and p.statusLabel == "Stale — compute again"
    assert p.computations == before and len(p.runNames) == 6
    p.compute()
    assert p.runNames[6:] == ["Step · PID, DC servo", "Step · LQR, DC servo",
                              "Gust · PID, DC servo", "Gust · LQR, DC servo"]
    assert p.result().solution.value.motor.spec.kp == 12.0
    chain.motors.setInput("servo_kp", "10")             # chosen: its statement is the question
    assert p.statusLabel == "Stale — compute again"
    chain.motors.setInput("servo_kp", "12")
    assert p.statusLabel.startswith("Computed")


def test_the_shown_response_survives_fewer_runs(chain):
    chain.ready()
    p = chain.pitch
    p.setMotor(2)
    p.compute()
    p.setRun(8)
    assert not p.stepRun and p.frameLabel.startswith("Gust · PID, stepper")
    p.setRun(7)
    assert p.stepRun and p.frameLabel.startswith("Step · LQR, stepper")
    p.setRun(10)
    assert p.frameLabel.startswith("Step · LQR, stepper")          # there is no such run
    p.setMotor(0)
    p.compute()
    assert len(p.runNames) == 6 and p.frameLabel.startswith("Step · PID ·")


def test_pitch_control_shows_the_motor_beside_the_stated_actuator(chain):
    chain.ready()
    p = chain.pitch
    p.setMotor(1)
    p.compute()
    rows = {r["key"]: r["rowValue"] for r in read(p.controllerModel)}
    assert float(rows["motor_resolution"]) == pytest.approx(0.2)
    assert float(rows["motor_attitude"]) == pytest.approx(0.2)          # deadband / K_p, K_p = 1
    assert rows["motor_pid_mode"].endswith("ζ -0.128")
    assert any("DC servo" in r["title"] for r in read(p.equationModel))
    for scenario in ("step", "gust"):
        for curves in pcs.response_curves(p.result(), scenario).values():
            moved = [c["label"] for c in curves if c["motor"]]
            assert moved == ["PID, DC servo", "LQR, DC servo"]
    said = [r["message"] for r in read(p.diagnosticModel) if "servo's own dynamics" in r["message"]]
    assert len(said) == 2


def test_a_thrust_vector_and_a_missing_statement_say_why(chain):
    page = chain.ready("large")
    page.setMotor(1)
    assert "gimbal" in page.motorHint and "gimbal" in page.inputHint and not page.canRun
    chain.pitch.setMotor(1)
    assert "gimbal" in chain.pitch.motorHint and not chain.pitch.canCompute
    chain.pitch.setMotor(0)
    page.setMotor(0)
    assert page.canRun and page.motorHint == ""


# -- Controlled Flight ----------------------------------------------------------------


def test_nine_flights_land_and_the_page_shows_one_set(flown):
    page = flown.page
    assert page.runsPlanned == 9 and page.hasMotorFlights and page.showMotor
    assert page.motorLabel == "Stepper" and page.started == 1
    moved = read(page.comparisonModel)
    page.setShowMotor(False)
    stated = read(page.comparisonModel)
    page.setShowMotor(True)
    assert [r["runKey"] for r in moved] == [r["runKey"] for r in stated] == [
        "none", "pid", "pid_scheduled", "lqr", "lqr_scheduled"]
    assert moved[0] == stated[0] and all(a != b for a, b in zip(moved[1:], stated[1:]))
    assert page.started == 1                            # the switch flew nothing


def test_the_comparison_sets_the_motor_beside_the_stated_actuator(flown):
    rows = {r["runKey"]: r for r in read(flown.page.motorModel)}
    assert list(rows) == ["pid", "pid_scheduled", "lqr", "lqr_scheduled"]
    assert rows["pid"]["motorNote"] == "no step lost"
    assert (rows["lqr"]["statedOutcome"], rows["lqr"]["motorNote"]) == ("apogee", "no step lost")
    assert rows["lqr"]["motorOutcome"].startswith("lost control at 0.8")
    assert float(rows["pid"]["statedError"]) == pytest.approx(1.97, abs=0.01)
    assert float(rows["pid"]["motorError"]) == pytest.approx(1.82, abs=0.01)
    assert rows["lqr"]["motorError"].startswith("≥ ")       # it ended while the error grew
    assert rows["lqr"]["tone"] != rows["pid"]["tone"]


def test_the_selected_flight_shows_its_motor(flown):
    page = flown.page
    page.select("lqr")
    rows = {r["key"]: r for r in read(page.runRowModel)}
    assert 70.0 < float(rows["motor_peak"]["rowValue"]) < 90.0
    assert rows["motor_lost"]["rowValue"] == "0"
    page.setFrame(5)
    assert page.frameMotor.startswith("load angle")
    view = next(v for v in page._shown() if v.key == "lqr")
    assert service.motor_text(view, {"reading": 8.0, "counted": 0.1}) == "slipped · count 5.73°"
    page.setShowMotor(False)
    assert page.frameMotor == ""
    assert "motor_peak" not in {r["key"] for r in read(page.runRowModel)}
    page.setShowMotor(True)
    page.select("pid")
    page.setFrame(0)


def test_equations_name_the_motor_only_when_it_flies(flown):
    page = flown.page
    titles = [r["title"] for r in read(page.equationModel)]
    assert "The motor inside the flight step" in titles
    case = page._case
    assert "J θ″" in next(e for e in service.equations(case, page._views)
                          if e["title"] == "The motor inside the flight step")["equation"]


def test_a_new_motor_is_a_new_question(chain):
    page = chain.ready()
    page.setMotor(1)
    page.run()
    assert page.runsPlanned == 9 and not page.hasMotorFlights       # not until all have landed
    page.setMotor(2)
    assert page.motorIndex == 1                                     # not while flying
    chain.app.processEvents()
    page.cancel()
    page.setMotor(0)
    assert page.motorIndex == 0
    said = []
    page.inputsChanged.connect(lambda: said.append(page.inputHint))
    chain.motors.setInput("servo_kp", "12")                         # not chosen: silent
    assert said == []
    page.setMotor(1)
    said.clear()
    chain.motors.setInput("servo_kp", "")
    assert said and "every field of the DC servo" in said[-1]       # the page is told
    assert not page.canRun and "every field of the DC servo" in page.inputHint
