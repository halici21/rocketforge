"""The QObject the Pitch Control page binds to (AER-5).

It reads the vehicle that Vehicle Stability holds (``vehicle_source``) and
the control analysis and actuator that Control Surfaces last computed
(``control_source``), both duck-typed. It holds the stated controller inputs
and computes **only** from :meth:`compute`, or in short turns of the event
loop from :meth:`start`. A change of vehicle, of the
Control Surfaces result or of an input re-announces state; a result whose
question has moved is reported stale. The response player reads stored
frames and computes nothing.

A motor that Actuators states can take the place of the stated actuator in
four more responses (AER-11); ``actuator_source`` is that page's controller.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from rocketforge.engine.vehicle import EXAMPLE_PITCH, vehicle_fingerprint
from rocketforge.engineering.vehicle import PidGains

from ..rowmodel import RowListModel
from . import pitch_control_service as service
from .motor_choice import MOTOR_NAMES, MotorChoice

__all__ = ["PitchControlController"]

ROW_ROLES = ("key", "label", "rowValue", "unit", "note")
EFFECTORS = ("fins", "tvc")

# Inputs as the page states them (degrees in the application layer only).
FIELDS = ("time", "kp", "ki", "kd", "theta_max_deg", "alpha_max_deg", "rate_max_deg",
          "delta_max_deg", "step_deg", "gust", "jet_damping")
REQUIRED = ("time", "kp", "ki", "kd", "theta_max_deg", "delta_max_deg", "step_deg", "gust")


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


def _rad(value: float | None) -> float | None:
    return None if value is None else math.radians(value)


class PitchControlController(QObject):
    """Application-side facade for the Pitch Control page."""

    inputsChanged = Signal()
    resultChanged = Signal()
    frameChanged = Signal()

    def __init__(self, vehicle_source, control_source, parent: QObject | None = None,
                 actuator_source=None) -> None:
        QObject.__init__(self, parent)
        self._source = vehicle_source
        self._control = control_source
        self._motor = MotorChoice(actuator_source)
        self._effector = "fins"
        self._values: dict[str, float | None] = dict.fromkeys(FIELDS)
        self._seeded_for: str | None = None
        self._result: service.PitchResult | None = None
        self._run = 0
        self._frames: list[dict] = []
        self._frame = 0
        self._drawing: dict = {}
        self._curves = {"step": {"theta": [], "delta": []}, "gust": {"theta": [], "delta": []}}
        self._burn: list = []
        self._message = ""
        self.computations = 0
        self._steps = None
        self._pending = None
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._advance)
        self._model_rows = RowListModel(ROW_ROLES, self)
        self._controller_rows = RowListModel(ROW_ROLES, self)
        self._response_rows = RowListModel(ROW_ROLES, self)
        self._poles = RowListModel(("kind", "re", "im"), self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._diagnostics = RowListModel(("code", "message", "tone"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        vehicle_source.resultChanged.connect(self._on_vehicle_changed)
        control_source.resultChanged.connect(self._on_upstream_changed)
        if actuator_source is not None:
            actuator_source.inputsChanged.connect(self._on_motor_stated)

    # -- inputs ----------------------------------------------------------------

    def _on_vehicle_changed(self) -> None:
        example = self._source.example()
        if example is not None and example != self._seeded_for and example not in EXAMPLE_PITCH:
            # A sized rocket (AER-7) states no controller: the fields start empty.
            self._seeded_for = example
            self._values = dict.fromkeys(self._values)
        elif example is not None and example != self._seeded_for:
            self._seeded_for = example
            p = EXAMPLE_PITCH[example]
            theta_max, alpha_max, rate_max, delta_max = p["lqr_max"]

            def deg(v):
                return None if v is None else math.degrees(v)

            self._effector = p["effector"]
            self._values = {
                "time": p["time"], "kp": p["pid"][0], "ki": p["pid"][1], "kd": p["pid"][2],
                "theta_max_deg": deg(theta_max), "alpha_max_deg": deg(alpha_max),
                "rate_max_deg": deg(rate_max), "delta_max_deg": deg(delta_max),
                "step_deg": deg(p["step"]), "gust": p["gust"], "jet_damping": None}
        self._on_upstream_changed()

    def _on_motor_stated(self) -> None:
        if self._motor.wanted:
            self._on_upstream_changed()

    def _on_upstream_changed(self) -> None:
        self.inputsChanged.emit()
        self.resultChanged.emit()

    def _vehicle(self):
        vehicle = self._source.vehicle()
        return None if vehicle is None or self._source.analysis() is None else vehicle

    def _control_result(self):
        r = self._control.result()
        if r is None or r.solution.value is None or self._control.resultStale:
            return None
        return r

    def _inputs(self) -> service.PitchInputs | None:
        v = self._values
        if any(v[k] is None for k in REQUIRED):
            return None
        return service.PitchInputs(
            self._effector, v["time"], PidGains(v["kp"], v["ki"], v["kd"]),
            _rad(v["theta_max_deg"]), _rad(v["alpha_max_deg"]), _rad(v["rate_max_deg"]),
            _rad(v["delta_max_deg"]), _rad(v["step_deg"]), v["gust"], v["jet_damping"],
            self._motor.spec(self._effector)[0])

    def _question(self):
        vehicle, control = self._vehicle(), self._control_result()
        if vehicle is None or control is None:
            return None
        return (vehicle_fingerprint(vehicle), control.question, self._effector,
                tuple(self._values[k] for k in FIELDS), self._motor.kind,
                self._motor.spec(self._effector)[0])

    @Slot(int)
    def setMotor(self, index: int) -> None:
        """Choose what moves the panel: 0 the stated actuator, 1 the servo, 2 the stepper."""
        if self._motor.choose(index):
            self.inputsChanged.emit()
            self.resultChanged.emit()

    @Property("QVariantList", constant=True)
    def motorNames(self):
        return list(MOTOR_NAMES)

    @Property(int, notify=inputsChanged)
    def motorIndex(self) -> int:
        return self._motor.index

    @Property(str, notify=inputsChanged)
    def motorHint(self) -> str:
        """Why the chosen motor cannot take part; empty when it can."""
        return self._motor.spec(self._effector)[1]

    @Slot(str, str)
    def setInput(self, key: str, text: str) -> None:
        if key not in self._values:
            return
        ok, value = _number(text)
        if ok and self._values[key] != value:
            self._values[key] = value
            self.inputsChanged.emit()
            self.resultChanged.emit()

    @Slot(int)
    def setEffector(self, index: int) -> None:
        if 0 <= index < len(EFFECTORS) and EFFECTORS[index] != self._effector:
            self._effector = EFFECTORS[index]
            self.inputsChanged.emit()
            self.resultChanged.emit()

    @Property(bool, notify=inputsChanged)
    def hasVehicle(self) -> bool:
        return self._vehicle() is not None

    @Property(bool, notify=inputsChanged)
    def hasControl(self) -> bool:
        return self._control_result() is not None

    @Property(str, notify=inputsChanged)
    def upstreamMessage(self) -> str:
        if self._vehicle() is None:
            return "Choose a vehicle on Vehicle Stability first."
        r = self._control.result()
        if r is None:
            return "Compute Control Surfaces first: this page uses its control power and actuator."
        if r.solution.value is None:
            return "Control Surfaces refused its inputs; fix them there first."
        if self._control.resultStale:
            return "The Control Surfaces result is stale; compute it again first."
        return ""

    @Property(int, notify=inputsChanged)
    def effectorIndex(self) -> int:
        return EFFECTORS.index(self._effector)

    @Property("QVariantMap", notify=inputsChanged)
    def inputValues(self):
        return {k: _text(v) for k, v in self._values.items()}

    @Property(bool, notify=inputsChanged)
    def canCompute(self) -> bool:
        return (self._steps is None and self._question() is not None
                and self._inputs() is not None and self.motorHint == "")

    # -- for the PID design page (AER-12) ---------------------------------------

    def design_case(self) -> dict | None:
        """What a design needs, as stated here; gains and weights may be missing (None)."""
        vehicle, control, v = self._vehicle(), self._control_result(), self._values
        if vehicle is None or control is None or v["time"] is None or not v["step_deg"]:
            return None
        gains = [v[k] for k in ("kp", "ki", "kd")]
        maxima = [_rad(v[k]) for k in ("theta_max_deg", "alpha_max_deg", "rate_max_deg",
                                       "delta_max_deg")]
        return {
            "vehicle": vehicle, "control": control, "effector": self._effector,
            "time": v["time"], "step": _rad(v["step_deg"]), "jet_damping": v["jet_damping"],
            "stated": None if None in gains else PidGains(*gains),
            "maxima": tuple(maxima) if maxima[0] and maxima[3] else None,
            "motor": self._motor.spec(self._effector)[0], "motor_kind": self._motor.kind,
            "question": (vehicle_fingerprint(vehicle), control.question, self._effector,
                         tuple(v[k] for k in ("time", "step_deg", "jet_damping", "kp", "ki", "kd",
                                              "theta_max_deg", "alpha_max_deg", "rate_max_deg",
                                              "delta_max_deg")),
                         self._motor.kind, self._motor.spec(self._effector)[0])}

    def use_gains(self, gains: PidGains) -> None:
        """State these PID gains in place of the ones here; the result goes stale."""
        self._values.update(kp=gains.kp, ki=gains.ki, kd=gains.kd)
        self._on_upstream_changed()

    # -- computing -------------------------------------------------------------

    @Slot()
    def compute(self) -> None:
        """Compute now; the caller waits (a motor on a large vehicle takes some seconds)."""
        if self._steps is not None:
            self._stop()
            self.inputsChanged.emit()
        if self._ready():
            vehicle, control = self._vehicle(), self._control_result()
            self._publish(vehicle, control, service.compute(
                vehicle, control, self._inputs(), self._question()))

    @Slot()
    def start(self) -> None:
        """Compute in short turns of the event loop; the page stays alive meanwhile."""
        if self._steps is not None or not self._ready():
            return
        vehicle, control = self._vehicle(), self._control_result()
        self._pending = (vehicle, control)
        self._steps = service.compute_steps(vehicle, control, self._inputs(), self._question())
        self._message = ""
        self.inputsChanged.emit()
        self.resultChanged.emit()
        self._timer.start()

    def _ready(self) -> bool:
        if self.canCompute:
            return True
        self._message = self.upstreamMessage or self.motorHint or (
            "State the burn instant, the PID gains, θ_max and δ_max, the step and the gust.")
        self.resultChanged.emit()
        return False

    def _advance(self) -> None:
        try:
            next(self._steps)
        except StopIteration as end:
            vehicle, control = self._pending
            self._stop()
            self._publish(vehicle, control, end.value)
            self.inputsChanged.emit()

    def _stop(self) -> None:
        """Drop a computation that is under way."""
        self._timer.stop()
        self._steps = self._pending = None

    @Property(bool, notify=inputsChanged)
    def busy(self) -> bool:
        return self._steps is not None

    def _publish(self, vehicle, control, r: service.PitchResult) -> None:
        self.computations += 1
        self._result = r
        if self._run >= len(service.run_labels(r)):
            self._run = 0
        self._message = ""
        self._model_rows.set_rows(service.model_rows(r))
        self._controller_rows.set_rows(service.controller_rows(r))
        self._response_rows.set_rows(service.response_rows(r))
        self._poles.set_rows(service.poles(r))
        self._equations.set_rows(service.equations(r))
        self._diagnostics.set_rows(service.diagnostics(r.solution))
        self._curves = {"step": service.response_curves(r, "step"),
                        "gust": service.response_curves(r, "gust")}
        self._burn = service.burn_curves(r)
        self._drawing = service.drawing(vehicle, control, r)
        self._frames = service.frames(r, self._run)
        self._frame = 0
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
        if self._steps is not None:
            return "Computing"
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
        return {"Not computed": "neutral", "Computing": "neutral",
                "Computed": "success",
                "Refused": "error"}.get(self.statusLabel, "warning")

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        return self._message

    @Property(QObject, constant=True)
    def modelRowsModel(self):
        return self._model_rows

    @Property(QObject, constant=True)
    def controllerModel(self):
        return self._controller_rows

    @Property(QObject, constant=True)
    def responseModel(self):
        return self._response_rows

    @Property(QObject, constant=True)
    def poleModel(self):
        return self._poles

    @Property(QObject, constant=True)
    def equationModel(self):
        return self._equations

    @Property(QObject, constant=True)
    def diagnosticModel(self):
        return self._diagnostics

    @Property(QObject, constant=True)
    def assumptionModel(self):
        return self._assumptions

    @Property("QVariantMap", notify=resultChanged)
    def drawing(self):
        return self._drawing if self._analysis() is not None else {}

    @Property("QVariantMap", notify=resultChanged)
    def poleExtent(self):
        """Largest |Re| and |Im| over the poles, rad/s, for the pole map's axes."""
        rows = self._poles.rows()
        if not rows:
            return {"re": 1.0, "im": 1.0}
        return {"re": max(abs(p["re"]) for p in rows) or 1.0,
                "im": max(abs(p["im"]) for p in rows) or 1.0}

    @Property("QVariantList", notify=resultChanged)
    def stepTheta(self):
        return self._curves["step"]["theta"]

    @Property("QVariantList", notify=resultChanged)
    def stepDelta(self):
        return self._curves["step"]["delta"]

    @Property("QVariantList", notify=resultChanged)
    def gustTheta(self):
        return self._curves["gust"]["theta"]

    @Property("QVariantList", notify=resultChanged)
    def gustDelta(self):
        return self._curves["gust"]["delta"]

    @Property("QVariantList", notify=resultChanged)
    def burnCurves(self):
        return self._burn

    @Property(float, notify=resultChanged)
    def commandDeg(self) -> float:
        a = self._analysis()
        return 0.0 if a is None else math.degrees(a.step)

    @Property(float, notify=resultChanged)
    def limitDeg(self) -> float:
        a = self._analysis()
        return 0.0 if a is None else math.degrees(a.deflection_limit)

    @Property(float, notify=resultChanged)
    def duration(self) -> float:
        a = self._analysis()
        return 0.0 if a is None else a.duration

    # -- the response player ---------------------------------------------------

    @Property("QVariantList", notify=resultChanged)
    def runNames(self):
        return service.run_labels(self._result)

    @Property(bool, notify=frameChanged)
    def stepRun(self) -> bool:
        """The shown response answers the attitude step, not the gust."""
        return service.run_labels(self._result)[self._run].startswith("Step")

    @Property(int, notify=frameChanged)
    def runIndex(self) -> int:
        return self._run

    @Slot(int)
    def setRun(self, index: int) -> None:
        """Choose the response the side view plays. Reads stored runs; computes nothing."""
        if not 0 <= index < len(service.run_labels(self._result)) or index == self._run:
            return
        self._run = index
        if self._result is not None:
            self._frames = service.frames(self._result, index)
        self._frame = 0
        self.frameChanged.emit()

    @Property(int, notify=frameChanged)
    def frameCount(self) -> int:
        return len(self._frames)

    @Property(int, notify=frameChanged)
    def frameIndex(self) -> int:
        return self._frame

    @Slot(int)
    def setFrame(self, index: int) -> None:
        if not self._frames:
            return
        index = max(0, min(int(index), len(self._frames) - 1))
        if index != self._frame:
            self._frame = index
            self.frameChanged.emit()

    def _frame_value(self, key: str, default=0.0):
        return self._frames[self._frame][key] if self._frames else default

    @Property(float, notify=frameChanged)
    def frameTheta(self) -> float:
        """Attitude of the shown frame, rad (drawn as a rotation)."""
        return self._frame_value("theta")

    @Property(float, notify=frameChanged)
    def frameAlpha(self) -> float:
        return self._frame_value("alpha")

    @Property(float, notify=frameChanged)
    def frameDelta(self) -> float:
        return self._frame_value("delta")

    @Property(float, notify=frameChanged)
    def frameAeroShare(self) -> float:
        return self._frame_value("aeroShare")

    @Property(float, notify=frameChanged)
    def frameControlShare(self) -> float:
        return self._frame_value("controlShare")

    @Property(str, notify=frameChanged)
    def frameLabel(self) -> str:
        if not self._frames:
            return ""
        f = self._frames[self._frame]
        return (f"{service.run_labels(self._result)[self._run]} · t {f['t']:.3g} s · θ "
                f"{math.degrees(f['theta']):.2f}° · α {math.degrees(f['alpha']):.2f}° · "
                f"δ {math.degrees(f['delta']):.2f}°")
