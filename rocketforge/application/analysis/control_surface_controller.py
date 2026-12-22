"""The QObject the Control Surfaces page binds to (AER-4).

It reads the vehicle that Vehicle Stability holds (duck-typed
``vehicle_source``), holds the stated control inputs, and computes **only**
from :meth:`compute`. A change of vehicle or input re-announces state; a
result whose question has moved is reported stale. The burn player reads
stored frames and computes nothing.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.vehicle import EXAMPLE_CONTROL, vehicle_fingerprint
from rocketforge.engineering.vehicle import (
    Actuator,
    FlightCondition,
    ThrustVector,
    vehicle_aft_end,
)

from ..rowmodel import RowListModel
from . import control_surface_service as service

__all__ = ["ControlSurfaceController"]

ROW_ROLES = ("key", "label", "rowValue", "unit", "note")

# Inputs as the page states them (degrees in the application layer only).
FIELDS = ("hinge", "max_deflection_deg", "mach", "altitude", "alpha_deg", "torque",
          "rate_deg", "bandwidth", "gimbal_x", "gimbal_deg")
# The stated actuator: it changes no hinge load, so Actuators (AER-10) ignores it.
ACTUATOR_FIELDS = ("torque", "rate_deg", "bandwidth")


def _load_part(question):
    """A question without the stated actuator's fields."""
    if question is None:
        return None
    fingerprint, fin_index, values = question
    return (fingerprint, fin_index,
            tuple(v for k, v in zip(FIELDS, values) if k not in ACTUATOR_FIELDS))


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


class ControlSurfaceController(QObject):
    """Application-side facade for the Control Surfaces page."""

    inputsChanged = Signal()
    resultChanged = Signal()
    frameChanged = Signal()

    def __init__(self, vehicle_source, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._source = vehicle_source
        self._fin_index: int | None = None
        self._values: dict[str, float | None] = dict.fromkeys(FIELDS)
        self._seeded_for: str | None = None
        self._result: service.ControlResult | None = None
        self._frames: list[dict] = []
        self._frame = 0
        self._drawing: dict = {}
        self._message = ""
        self.computations = 0
        self._power = RowListModel(ROW_ROLES, self)
        self._trim = RowListModel(ROW_ROLES, self)
        self._hinge = RowListModel(ROW_ROLES, self)
        self._actuator = RowListModel(ROW_ROLES, self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._diagnostics = RowListModel(("code", "message", "tone"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        vehicle_source.resultChanged.connect(self._on_vehicle_changed)

    # -- inputs ----------------------------------------------------------------

    def _on_vehicle_changed(self) -> None:
        example = self._source.example()
        vehicle = self._source.vehicle()
        if example is not None and example != self._seeded_for and vehicle is not None:
            self._seeded_for = example
            c = EXAMPLE_CONTROL.get(example)
            if c is None:
                # A sized rocket (AER-7) states no control surface: the fields start empty.
                self._fin_index = len(vehicle.fin_sets) - 1 if vehicle.fin_sets else None
                self._values = dict.fromkeys(FIELDS)
                self.inputsChanged.emit()
                self.resultChanged.emit()
                return
            mach, altitude, alpha = c["condition"]
            self._fin_index = c["fin_index"]
            self._values = {
                "hinge": c["hinge_m"], "max_deflection_deg": math.degrees(c["max_deflection"]),
                "mach": mach, "altitude": altitude, "alpha_deg": math.degrees(alpha),
                "torque": c["torque"], "rate_deg": math.degrees(c["rate"]),
                "bandwidth": c["bandwidth"], "gimbal_x": vehicle_aft_end(vehicle),
                "gimbal_deg": math.degrees(c["gimbal_deflection"])}
        self.inputsChanged.emit()
        self.resultChanged.emit()

    def _vehicle(self):
        vehicle = self._source.vehicle()
        return None if vehicle is None or self._source.analysis() is None else vehicle

    def _inputs(self) -> service.ControlInputs | None:
        v = self._values
        needed = ("hinge", "max_deflection_deg", "mach", "altitude", "alpha_deg")
        if self._fin_index is None or any(v[k] is None for k in needed):
            return None
        tvc = None
        if v["gimbal_x"] is not None and v["gimbal_deg"] is not None:
            tvc = ThrustVector(v["gimbal_x"], math.radians(v["gimbal_deg"]))
        return service.ControlInputs(
            self._fin_index, v["hinge"], math.radians(v["max_deflection_deg"]),
            FlightCondition(v["mach"], v["altitude"], math.radians(v["alpha_deg"])),
            Actuator(v["torque"], None if v["rate_deg"] is None else math.radians(v["rate_deg"]),
                     v["bandwidth"]),
            tvc)

    def _question(self):
        vehicle = self._vehicle()
        if vehicle is None:
            return None
        return (vehicle_fingerprint(vehicle), self._fin_index,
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

    @Slot(int)
    def setFinSet(self, index: int) -> None:
        vehicle = self._vehicle()
        if vehicle is not None and 0 <= index < len(vehicle.fin_sets) and index != self._fin_index:
            self._fin_index = index
            self.inputsChanged.emit()
            self.resultChanged.emit()

    @Slot(str, result=str)
    def inputText(self, key: str) -> str:
        return _text(self._values.get(key))

    @Property(bool, notify=inputsChanged)
    def hasVehicle(self) -> bool:
        return self._vehicle() is not None

    @Property("QVariantList", notify=inputsChanged)
    def finSets(self):
        vehicle = self._vehicle()
        return [] if vehicle is None else [f"{f.label} · {f.count}" for f in vehicle.fin_sets]

    @Property(int, notify=inputsChanged)
    def finSetIndex(self) -> int:
        return -1 if self._fin_index is None else self._fin_index

    @Property("QVariantMap", notify=inputsChanged)
    def inputValues(self):
        return {k: _text(v) for k, v in self._values.items()}

    @Property(bool, notify=inputsChanged)
    def canCompute(self) -> bool:
        return self._vehicle() is not None and self._inputs() is not None

    # -- computing -------------------------------------------------------------

    @Slot()
    def compute(self) -> None:
        """The only entry point that computes."""
        if not self.canCompute:
            self._message = ("Choose a vehicle on Vehicle Stability first."
                             if self._vehicle() is None else
                             "State the hinge line, deflection limit and flight condition.")
            self.resultChanged.emit()
            return
        vehicle = self._vehicle()
        r = service.compute(vehicle, self._inputs(), self._question())
        self.computations += 1
        self._result = r
        self._message = ""
        self._power.set_rows(service.power_rows(r))
        self._trim.set_rows(service.trim_rows(r))
        self._hinge.set_rows(service.hinge_rows(r))
        self._actuator.set_rows(service.actuator_rows(r))
        self._equations.set_rows(service.equations(r))
        self._diagnostics.set_rows(service.diagnostics(r.solution))
        self._frames = service.frames(r)
        self._drawing = service.drawing(vehicle, r)
        self._frame = 0
        self.resultChanged.emit()
        self.frameChanged.emit()

    # -- results ---------------------------------------------------------------

    def result(self):
        return self._result

    def load_question(self):
        """The current question less the stated actuator (AER-10 reads only the load)."""
        return _load_part(self._question())

    def result_load_question(self):
        return None if self._result is None else _load_part(self._result.question)

    def state_actuator(self, torque: float | None, rate: float | None,
                       bandwidth: float | None) -> None:
        """Replace the stated actuator (N m, rad/s, Hz); the result goes stale."""
        values = {"torque": torque, "rate_deg": None if rate is None else math.degrees(rate),
                  "bandwidth": bandwidth}
        if all(self._values[k] == v for k, v in values.items()):
            return
        self._values.update(values)
        self.inputsChanged.emit()
        self.resultChanged.emit()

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
    def powerModel(self):
        return self._power

    @Property(QObject, constant=True)
    def trimModel(self):
        return self._trim

    @Property(QObject, constant=True)
    def hingeModel(self):
        return self._hinge

    @Property(QObject, constant=True)
    def actuatorModel(self):
        return self._actuator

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

    @Property(float, notify=resultChanged)
    def maxDeflection(self) -> float:
        a = self._analysis()
        return 0.0 if a is None else a.surface.max_deflection

    @Property(float, notify=resultChanged)
    def hingeFraction(self) -> float:
        f = None if self._result is None else self._result.hinge_fraction
        return math.nan if f is None else f

    @Property(float, notify=resultChanged)
    def designHingeMoment(self) -> float:
        a = self._analysis()
        return 0.0 if a is None else a.hinge.design_moment

    @Property("QVariantList", notify=resultChanged)
    def cpCurve(self):
        return [] if self._result is None else [{"x": m, "y": f}
                                                for m, f in self._result.cp_curve]

    @Property("QVariantList", notify=resultChanged)
    def ratioCurve(self):
        return [{"x": f["t"], "y": f["ratio"]} for f in self._frames]

    @Property("QVariantList", notify=resultChanged)
    def finMomentCurve(self):
        return [{"x": f["t"], "y": abs(f["finMoment"])} for f in self._frames]

    @Property("QVariantList", notify=resultChanged)
    def tvcMomentCurve(self):
        return [{"x": f["t"], "y": abs(f["tvcMoment"])} for f in self._frames]

    # -- the burn player -------------------------------------------------------

    @Property(int, notify=resultChanged)
    def frameCount(self) -> int:
        return len(self._frames)

    @Property(int, notify=frameChanged)
    def frameIndex(self) -> int:
        return self._frame

    @Slot(int)
    def setFrame(self, index: int) -> None:
        """Choose the burn instant shown. Reads a stored frame; computes nothing."""
        if not self._frames:
            return
        index = max(0, min(int(index), len(self._frames) - 1))
        if index != self._frame:
            self._frame = index
            self.frameChanged.emit()

    def _frame_value(self, key: str, default=0.0):
        return self._frames[self._frame][key] if self._frames else default

    @Property(float, notify=frameChanged)
    def frameDelta(self) -> float:
        """Trim deflection of the shown frame, rad (drawn as a rotation)."""
        return self._frame_value("delta")

    @Property(float, notify=frameChanged)
    def frameAlpha(self) -> float:
        return self._frame_value("alpha")

    @Property(float, notify=frameChanged)
    def frameXcg(self) -> float:
        return self._frame_value("xcg")

    @Property(float, notify=frameChanged)
    def frameThrustShare(self) -> float:
        return self._frame_value("thrustShare")

    @Property(float, notify=frameChanged)
    def frameTvcShare(self) -> float:
        """TVC moment over the fin moment of the shown frame, for the arrow lengths."""
        fin = abs(self._frame_value("finMoment"))
        tvc = abs(self._frame_value("tvcMoment"))
        top = max(fin, tvc) or 1.0
        return tvc / top

    @Property(float, notify=frameChanged)
    def frameFinShare(self) -> float:
        fin = abs(self._frame_value("finMoment"))
        tvc = abs(self._frame_value("tvcMoment"))
        top = max(fin, tvc) or 1.0
        return fin / top

    @Property(str, notify=frameChanged)
    def frameLabel(self) -> str:
        if not self._frames:
            return ""
        f = self._frames[self._frame]
        return (f"{f['label']} · trim α {math.degrees(f['alpha']):.2f}° · "
                f"δ {math.degrees(f['delta']):.2f}° · n {f['n']:.2f} g")
