"""The QObject the Actuators page binds to (AER-10).

It reads the vehicle that Vehicle Stability holds (``vehicle_source``) and
the hinge load that Control Surfaces last computed (``control_source``),
both duck-typed. It holds a stated DC servo and a stated stepper motor and
computes **only** from :meth:`compute`. A change of vehicle, of the hinge
load or of an input re-announces state; a result whose question has moved is
reported stale. The stated actuator on Control Surfaces is not part of the
hinge load, so handing a motor's numbers back there (``applyServo`` /
``applyStepper``) leaves this result fresh. The step player reads stored
frames and computes nothing.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.vehicle import EXAMPLE_ACTUATORS, vehicle_fingerprint
from rocketforge.engineering.vehicle import ServoSpec, StepperSpec, check_motors

from ..rowmodel import RowListModel
from . import actuator_service as service

__all__ = ["ActuatorController"]

ROW_ROLES = ("key", "label", "rowValue", "unit", "note")

# Inputs as the page states them: degrees, s per 60°, mH and g·cm² live in
# the application layer only.
SERVO_FIELDS = ("servo_v", "servo_stall", "servo_t60", "servo_eff", "servo_inertia",
                "servo_kp", "servo_kd", "servo_deadband_deg", "servo_ilim")
SERVO_REQUIRED = SERVO_FIELDS[:-1]
STEPPER_FIELDS = ("st_steps", "st_micro", "st_hold", "st_current", "st_r", "st_l_mh", "st_v",
                  "st_inertia_gcm2", "st_gear", "st_eff", "st_damping", "st_rate", "st_accel")
FIELDS = ("step_deg",) + SERVO_FIELDS + STEPPER_FIELDS
SIXTY = math.pi / 3.0


def _number(text: str) -> tuple[bool, float | None]:
    text = str(text).strip()
    if not text:
        return True, None
    try:
        value = float(text)
    except ValueError:
        return False, None
    return math.isfinite(value), value


def _text(value: float | None) -> str:
    return "" if value is None else f"{value:.6g}"


def _seed(example: dict) -> dict[str, float | None]:
    v, ts, w0, eff, j, kp, kd, dead, ilim = example["servo"]
    (steps, micro, hold, current, r, l_h, volt, jr, gear, eff_s, damp, rate,
     accel) = example["stepper"]
    return {
        "step_deg": math.degrees(example["step"]),
        "servo_v": v, "servo_stall": ts, "servo_t60": SIXTY / w0, "servo_eff": eff,
        "servo_inertia": j, "servo_kp": kp, "servo_kd": kd,
        "servo_deadband_deg": math.degrees(dead), "servo_ilim": ilim,
        "st_steps": float(steps), "st_micro": float(micro), "st_hold": hold,
        "st_current": current, "st_r": r, "st_l_mh": 1000.0 * l_h, "st_v": volt,
        "st_inertia_gcm2": jr * 1.0e7, "st_gear": gear, "st_eff": eff_s, "st_damping": damp,
        "st_rate": rate, "st_accel": accel}


def _count(value: float) -> int | float:
    """Whole counts go through as int; anything else stays a float the model refuses."""
    return int(value) if float(value).is_integer() else value


class ActuatorController(QObject):
    """Application-side facade for the Actuators page."""

    inputsChanged = Signal()
    resultChanged = Signal()
    frameChanged = Signal()

    def __init__(self, vehicle_source, control_source, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._source = vehicle_source
        self._control = control_source
        self._values: dict[str, float | None] = dict.fromkeys(FIELDS)
        self._seeded_for: str | None = None
        self._result: service.ActuatorResult | None = None
        self._frames: list[dict] = []
        self._frame = 0
        self._torque: dict = {"servo": [], "stepper": [], "load": 0.0}
        self._response: dict = {"servo": [], "stepper": [], "command": []}
        self._message = ""
        self.computations = 0
        self._load = RowListModel(ROW_ROLES, self)
        self._servo = RowListModel(ROW_ROLES, self)
        self._stepper = RowListModel(ROW_ROLES, self)
        self._compare = RowListModel(("key", "label", "unit", "stated", "servo", "stepper"),
                                     self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._diagnostics = RowListModel(("code", "message", "tone"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        vehicle_source.resultChanged.connect(self._on_vehicle_changed)
        control_source.resultChanged.connect(self._on_upstream_changed)

    # -- inputs ----------------------------------------------------------------

    def _on_vehicle_changed(self) -> None:
        example = self._source.example()
        if example is not None and example != self._seeded_for:
            self._seeded_for = example
            e = EXAMPLE_ACTUATORS.get(example)
            # A sized rocket (AER-7) states no motors: the fields start empty.
            self._values = dict.fromkeys(FIELDS) if e is None else _seed(e)
        self._on_upstream_changed()

    def _on_upstream_changed(self) -> None:
        self.inputsChanged.emit()
        self.resultChanged.emit()

    def _vehicle(self):
        vehicle = self._source.vehicle()
        return None if vehicle is None or self._source.analysis() is None else vehicle

    def _control_result(self):
        """The Control Surfaces result, while its hinge load is still current."""
        r = self._control.result()
        if r is None or r.solution.value is None:
            return None
        if self._control.load_question() != self._control.result_load_question():
            return None
        return r

    def _servo_spec(self) -> ServoSpec | None:
        v = self._values
        if any(v[k] is None for k in SERVO_REQUIRED) or v["servo_t60"] <= 0.0:
            return None
        return ServoSpec(v["servo_v"], v["servo_stall"], SIXTY / v["servo_t60"],
                         v["servo_eff"], v["servo_inertia"], v["servo_kp"], v["servo_kd"],
                         math.radians(v["servo_deadband_deg"]), v["servo_ilim"])

    def _stepper_spec(self) -> StepperSpec | None:
        v = self._values
        if any(v[k] is None for k in STEPPER_FIELDS):
            return None
        return StepperSpec(_count(v["st_steps"]), _count(v["st_micro"]), v["st_hold"],
                           v["st_current"], v["st_r"], v["st_l_mh"] / 1000.0, v["st_v"],
                           v["st_inertia_gcm2"] * 1.0e-7, v["st_gear"], v["st_eff"],
                           v["st_damping"], v["st_rate"], v["st_accel"])

    def stated_motor(self, kind: str) -> tuple[ServoSpec | StepperSpec | None, str]:
        """``(motor, why not)`` as stated here, for the loops that fly it (AER-11).

        The motor needs no computed result: its hinge load comes from the loop.
        """
        servo = kind == "servo"
        name = "DC servo" if servo else "stepper"
        spec = self._servo_spec() if servo else self._stepper_spec()
        if spec is None:
            return None, f"State every field of the {name} on Actuators first."
        errors = check_motors(spec if servo else None, None if servo else spec)
        if errors:
            return None, "On Actuators: " + " ".join(e.message for e in errors)
        return spec, ""

    def _inputs(self) -> service.ActuatorInputs | None:
        if self._values["step_deg"] is None:
            return None
        servo, stepper = self._servo_spec(), self._stepper_spec()
        if servo is None and stepper is None:
            return None
        return service.ActuatorInputs(math.radians(self._values["step_deg"]), servo, stepper)

    def _question(self):
        vehicle, control = self._vehicle(), self._control_result()
        if vehicle is None or control is None:
            return None
        return (vehicle_fingerprint(vehicle), self._control.result_load_question(),
                tuple(self._values[k] for k in FIELDS))

    @Slot(str, str)
    def setInput(self, key: str, text: str) -> None:
        if key not in self._values:
            return
        ok, value = _number(text)
        if ok and self._values[key] != value:
            self._values[key] = value
            self.inputsChanged.emit()
            self.resultChanged.emit()

    @Slot(str, result=str)
    def inputText(self, key: str) -> str:
        return _text(self._values.get(key))

    @Property(bool, notify=inputsChanged)
    def hasVehicle(self) -> bool:
        return self._vehicle() is not None

    @Property(bool, notify=inputsChanged)
    def hasUpstream(self) -> bool:
        return self._control_result() is not None

    @Property("QVariantMap", notify=inputsChanged)
    def inputValues(self):
        return {k: _text(v) for k, v in self._values.items()}

    @Property(bool, notify=inputsChanged)
    def servoStated(self) -> bool:
        return self._servo_spec() is not None

    @Property(bool, notify=inputsChanged)
    def stepperStated(self) -> bool:
        return self._stepper_spec() is not None

    @Property(bool, notify=inputsChanged)
    def canCompute(self) -> bool:
        return self._question() is not None and self._inputs() is not None

    # -- computing -------------------------------------------------------------

    @Slot()
    def compute(self) -> None:
        """The only entry point that computes."""
        if not self.canCompute:
            if self._vehicle() is None:
                self._message = "Choose a vehicle on Vehicle Stability first."
            elif self._control_result() is None:
                self._message = "Compute Control Surfaces first: the hinge load comes from there."
            else:
                self._message = ("State the step and every field of a servo or a stepper "
                                 "(the current limit may stay empty).")
            self.resultChanged.emit()
            return
        r = self._control_result()
        a = r.solution.value
        r = service.compute(self._vehicle(), a, r.inputs.condition.angle_of_attack,
                            r.inputs.actuator, self._inputs(), self._question())
        self.computations += 1
        self._result = r
        self._message = ""
        self._load.set_rows(service.load_rows(r))
        self._servo.set_rows(service.servo_rows(r))
        self._stepper.set_rows(service.stepper_rows(r))
        self._compare.set_rows(service.compare_rows(r))
        self._equations.set_rows(service.equations(r))
        self._diagnostics.set_rows(service.diagnostics(r.solution))
        self._frames = service.frames(r)
        self._torque = service.torque_curves(r)
        self._response = service.response_curves(r)
        self._frame = len(self._frames) - 1 if self._frames else 0
        self.resultChanged.emit()
        self.frameChanged.emit()

    # -- results ---------------------------------------------------------------

    def result(self):
        return self._result

    def _analysis(self):
        return None if self._result is None else self._result.solution.value

    @Property(bool, notify=resultChanged)
    def hasResult(self) -> bool:
        return self._result is not None

    @Property(bool, notify=resultChanged)
    def hasAnalysis(self) -> bool:
        return self._analysis() is not None

    @Property(bool, notify=resultChanged)
    def resultStale(self) -> bool:
        return self._result is not None and self._question() != self._result.question

    @Property(str, notify=resultChanged)
    def statusLabel(self) -> str:
        if self._result is None:
            return "Not computed"
        if self.resultStale:
            return "Stale — compute again"
        if self._analysis() is None:
            return "Refused"
        if any(d["tone"] == "warning" for d in self._diagnostics.rows()):
            return "Computed with warnings"
        return "Computed"

    @Property(str, notify=resultChanged)
    def statusTone(self) -> str:
        return {"Not computed": "neutral", "Computed": "success",
                "Refused": "error"}.get(self.statusLabel, "warning")

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        return self._message

    @Property(QObject, constant=True)
    def loadModel(self):
        return self._load

    @Property(QObject, constant=True)
    def servoModel(self):
        return self._servo

    @Property(QObject, constant=True)
    def stepperModel(self):
        return self._stepper

    @Property(QObject, constant=True)
    def compareModel(self):
        return self._compare

    @Property(QObject, constant=True)
    def equationModel(self):
        return self._equations

    @Property(QObject, constant=True)
    def diagnosticModel(self):
        return self._diagnostics

    @Property(QObject, constant=True)
    def assumptionModel(self):
        return self._assumptions

    @Property(bool, notify=resultChanged)
    def hasServo(self) -> bool:
        a = self._analysis()
        return a is not None and a.servo is not None

    @Property(bool, notify=resultChanged)
    def hasStepper(self) -> bool:
        a = self._analysis()
        return a is not None and a.stepper is not None

    @Property("QVariantList", notify=resultChanged)
    def servoTorqueCurve(self):
        return self._torque["servo"]

    @Property("QVariantList", notify=resultChanged)
    def stepperTorqueCurve(self):
        return self._torque["stepper"]

    @Property(float, notify=resultChanged)
    def designHingeMoment(self) -> float:
        a = self._analysis()
        return 0.0 if a is None else a.load.design_moment

    @Property("QVariantList", notify=resultChanged)
    def servoResponse(self):
        return self._response["servo"]

    @Property("QVariantList", notify=resultChanged)
    def stepperResponse(self):
        return self._response["stepper"]

    @Property("QVariantList", notify=resultChanged)
    def stepperCommand(self):
        return self._response["command"]

    @Property(float, notify=resultChanged)
    def commandDeg(self) -> float:
        a = self._analysis()
        return 0.0 if a is None else math.degrees(a.step)

    @Property(float, notify=resultChanged)
    def maxDeflectionDeg(self) -> float:
        a = self._analysis()
        return 0.0 if a is None else math.degrees(a.load.max_deflection)

    @Property(int, notify=resultChanged)
    def rotorTeeth(self) -> int:
        a = self._analysis()
        return 0 if a is None or a.stepper is None else a.stepper.rotor_teeth

    # -- handing a motor back to Control Surfaces --------------------------------

    def _apply(self, which: str) -> None:
        a = self._analysis()
        if a is None or self.resultStale:
            return
        motor = getattr(a, which)
        if motor is None:
            return
        eq = motor.equivalent
        self._control.state_actuator(eq.torque, eq.rate, eq.bandwidth)

    @Slot()
    def applyServo(self) -> None:
        """State the servo's torque, rate and bandwidth on Control Surfaces."""
        self._apply("servo")

    @Slot()
    def applyStepper(self) -> None:
        """State the stepper's torque, rate and bandwidth on Control Surfaces."""
        self._apply("stepper")

    # -- the step player -------------------------------------------------------

    @Property(int, notify=resultChanged)
    def frameCount(self) -> int:
        return len(self._frames)

    @Property(int, notify=frameChanged)
    def frameIndex(self) -> int:
        return self._frame

    @Slot(int)
    def setFrame(self, index: int) -> None:
        """Choose the instant shown. Reads a stored frame; computes nothing."""
        if not self._frames:
            return
        index = max(0, min(int(index), len(self._frames) - 1))
        if index != self._frame:
            self._frame = index
            self.frameChanged.emit()

    def _frame_value(self, key: str) -> float:
        return self._frames[self._frame][key] if self._frames else 0.0

    @Property(float, notify=frameChanged)
    def frameTimeMs(self) -> float:
        return 1000.0 * self._frame_value("t")

    @Property(float, notify=frameChanged)
    def frameServoDeg(self) -> float:
        return math.degrees(self._frame_value("servo"))

    @Property(float, notify=frameChanged)
    def frameStepperDeg(self) -> float:
        return math.degrees(self._frame_value("stepper"))

    @Property(float, notify=frameChanged)
    def frameStepperCommandDeg(self) -> float:
        return math.degrees(self._frame_value("stepperCommand"))

    @Property(float, notify=frameChanged)
    def frameRotorDeg(self) -> float:
        """Stepper rotor angle at the motor, for the rotor drawing."""
        return math.degrees(self._frame_value("rotor"))

    @Property(float, notify=frameChanged)
    def frameLoadAngleDeg(self) -> float:
        """Electrical load angle N_r (θ_c − θ) of the stepper, degrees."""
        return math.degrees(self._frame_value("loadAngle"))

    @Property(float, notify=frameChanged)
    def frameServoCurrent(self) -> float:
        return self._frame_value("servoCurrent")

    @Property(str, notify=frameChanged)
    def frameLabel(self) -> str:
        if not self._frames:
            return ""
        return f"t = {1000.0 * self._frame_value('t'):.1f} ms"
