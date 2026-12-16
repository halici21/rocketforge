"""The QObject the Vehicle Stability page binds to (AER-1/AER-2).

Opening the page computes nothing. A result is computed by a user action
only: choosing an example vehicle, editing an input, or choosing the Mach
number. Barrowman's relations are closed-form algebra with no provider, so
each action evaluates at once. Theme, window size and burn playback only
re-read what was computed.

Repeated rows are published through stable ``RowListModel`` instances
(rf-qml-architecture rule 1); the burn player reads one frame at a time
through scalar properties, so playback converts no lists.
"""

from __future__ import annotations

import dataclasses
import math
import pathlib

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from rocketforge.core.result import Status
from rocketforge.engine.concept_motor import ConceptMotorError, ThrustBasis, read_concept_json

from ..rowmodel import RowListModel
from . import vehicle_stability_service as service

__all__ = ["VehicleStabilityController"]

#: The key of the rocket handed over by Vehicle Sizing, beside the examples' keys.
SIZED = "sized"


def _number(text: str) -> tuple[bool, float | None]:
    text = str(text).strip()
    if not text:
        return True, None
    try:
        value = float(text)
    except ValueError:
        return False, None
    return math.isfinite(value), value


class VehicleStabilityController(QObject):
    """Application-side facade for the Vehicle Stability page."""

    resultChanged = Signal()
    frameChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._example: str | None = None
        self._sized = None                # (vehicle, flight seed) from Vehicle Sizing (AER-7)
        self._sized_count = 0
        self._edits = service.Edits()
        self._mach = 0.0
        self._vehicle = None
        self._solution = None
        self._drawing: dict = {}
        self._message = ""
        self.evaluations = 0          # counted by the runtime test
        self._frames: list[dict] = []
        self._frame = 0
        self._parameters = RowListModel(("group", "groupStart", "key", "label", "unit",
                                         "fieldText", "step"), self)
        self._summary = RowListModel(("key", "label", "rowValue", "unit", "note"), self)
        self._components = RowListModel(("label", "kind", "cna", "xcp", "share", "shareValue",
                                         "note"), self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._validity = RowListModel(("label", ("verdict", "state"), "note"), self)
        self._diagnostics = RowListModel(("code", "message", "tone"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        self._cp_ticks = RowListModel(("label", ("xm", "x"), "share"), self)
        # AER-6d: a motor from an engine concept record.
        self._concept = None              # ConceptCarried
        self._basis: ThrustBasis | None = None
        self._concept_motor = None        # ConceptMotor, when in use
        self._concept_message = ""
        self._motor_rows = RowListModel(("key", "label", "rowValue", "unit", "note"), self)

    # -- actions -----------------------------------------------------------

    def _base(self):
        """The vehicle before edits: the one Vehicle Sizing handed over, or an example."""
        return (self._sized[0] if self._example == SIZED
                else service.EXAMPLE_VEHICLES[self._example]())

    def loadSizedVehicle(self, vehicle, flight_seed: dict) -> None:
        """Take the rocket Vehicle Sizing made (AER-7). Its edits start empty."""
        self._sized = (vehicle, dict(flight_seed))
        self._sized_count += 1
        self._example = SIZED
        self._edits = service.Edits()
        self._evaluate()

    def sized_flight_seed(self) -> dict | None:
        """What the sizing stated about the launch, while its rocket is in use."""
        return self._sized[1] if self._example == SIZED else None

    def _evaluate(self) -> None:
        if self._example is None:
            self._motor_rows.set_rows(service.motor_rows(self._concept, None))
            self.resultChanged.emit()
            return
        self._concept_motor, self._concept_message = service.build_concept_motor(
            self._base(), self._concept, self._basis)
        cm = self._concept_motor
        self._vehicle, self._solution = service.evaluate(
            self._base(), self._edits, self._mach, None if cm is None else cm.motor)
        self.evaluations += 1
        refused = self._solution.status is Status.NO_SOLUTION
        self._message = self._solution.diagnostics[0].message if refused else ""
        self._publish()
        self.resultChanged.emit()
        self.frameChanged.emit()

    def _publish(self) -> None:
        a = self._analysis()
        rows = []
        if self._vehicle is not None:
            for group in service.parameter_groups(self._vehicle, self._edits):
                for i, row in enumerate(group["rows"]):
                    rows.append({"group": group["title"], "groupStart": i == 0,
                                 "key": row["key"], "label": row["label"], "unit": row["unit"],
                                 "fieldText": row["text"], "step": row["step"]})
        self._parameters.set_rows(rows)
        self._diagnostics.set_rows(
            ([] if self._solution is None else service.diagnostics(self._solution))
            + service.concept_diagnostics(self._vehicle, self._concept_motor))
        self._motor_rows.set_rows(service.motor_rows(self._concept, self._concept_motor))
        self._summary.set_rows([] if a is None else
                               [dict(r, rowValue=r["value"]) for r in service.summary_rows(a)])
        self._components.set_rows([] if a is None else service.component_rows(a))
        self._equations.set_rows(
            ([] if a is None else service.equations(self._vehicle, a))
            + ([] if a is None or self._concept_motor is None
               else service.concept_equations(self._concept_motor)))
        self._validity.set_rows([] if a is None else service.validity(self._vehicle, a))
        self._drawing = {} if a is None else service.drawing(self._vehicle, a)
        self._cp_ticks.set_rows(self._drawing.get("components", []))
        previous = self._frames[self._frame]["t"] if self._frames else 0.0
        self._frames = [] if a is None else service.frames(a)
        # Keep the player at the same time when an edit re-evaluates.
        self._frame = min(range(len(self._frames)),
                          key=lambda i: abs(self._frames[i]["t"] - previous)) if self._frames else 0

    @Slot(str)
    def loadExample(self, key: str) -> None:
        if key not in dict(service.EXAMPLES) and not (key == SIZED and self._sized):
            return
        self._example = key
        self._edits = service.Edits()
        self._evaluate()

    @Slot(str, str)
    def setParameter(self, key: str, text: str) -> None:
        if self._example is None:
            return
        ok, value = _number(text)
        if not ok:
            return
        edits = self._edits
        if key == "nose_length":
            edits = dataclasses.replace(edits, nose_length=value)
        elif key == "ballast_mass":
            edits = dataclasses.replace(edits, ballast_mass=value)
        elif key == "ballast_x":
            edits = dataclasses.replace(edits, ballast_x=value)
        elif key.startswith("fin:"):
            _, index, name = key.split(":")
            kept = tuple(e for e in edits.fins if (e[0], e[1]) != (int(index), name))
            edits = dataclasses.replace(
                edits, fins=kept if value is None else kept + ((int(index), name, value),))
        else:
            return
        if edits != self._edits:
            self._edits = edits
            self._evaluate()

    @Slot(int)
    def setNoseShape(self, index: int) -> None:
        if self._example is None or not 0 <= index < len(service.NOSE_SHAPES):
            return
        self._edits = dataclasses.replace(self._edits, nose_shape=index)
        self._evaluate()

    @Slot(str)
    def setMach(self, text: str) -> None:
        ok, value = _number(text)
        if not ok or value is None or value == self._mach:
            return
        self._mach = value
        if self._example is not None:
            self._evaluate()
        else:
            self.resultChanged.emit()

    # -- AER-6d: the motor source ------------------------------------------------

    @Slot(str, result=bool)
    def loadConceptJson(self, text: str) -> bool:
        """Read an engine concept record; the thrust basis starts unchosen (M3)."""
        try:
            concept = read_concept_json(text)
        except ConceptMotorError as error:
            self._concept_message = f"Not loaded — {error.code}: {error}"
            self.resultChanged.emit()
            return False
        self._concept, self._basis = concept, None
        self._evaluate()
        return True

    @Slot(result=bool)
    def pasteConcept(self) -> bool:
        clipboard = QGuiApplication.clipboard()
        return False if clipboard is None else self.loadConceptJson(clipboard.text())

    @Slot(str, result=bool)
    def loadConceptFile(self, location: str) -> bool:
        url = QUrl(str(location))
        path = pathlib.Path(url.toLocalFile() if url.isLocalFile() else str(location))
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            self._concept_message = f"Not loaded: {error}"
            self.resultChanged.emit()
            return False
        return self.loadConceptJson(text)

    @Slot(int)
    def setThrustBasis(self, index: int) -> None:
        if self._concept is None or not 0 <= index < len(service.THRUST_BASES):
            return
        key = service.THRUST_BASES[index][0]
        basis = ThrustBasis(key) if key else None
        if basis != self._basis:
            self._basis = basis
            self._evaluate()

    @Slot()
    def useExampleMotor(self) -> None:
        if self._concept is None:
            return
        self._concept, self._basis, self._concept_message = None, None, ""
        self._evaluate()

    @Property(bool, notify=resultChanged)
    def conceptLoaded(self) -> bool:
        return self._concept is not None

    @Property(bool, notify=resultChanged)
    def conceptInUse(self) -> bool:
        return self._concept_motor is not None

    @Property("QVariantList", constant=True)
    def thrustBases(self):
        return [label for _, label in service.THRUST_BASES]

    @Property(int, notify=resultChanged)
    def thrustBasisIndex(self) -> int:
        keys = [k for k, _ in service.THRUST_BASES]
        return keys.index("" if self._basis is None else self._basis.value)

    @Property(str, notify=resultChanged)
    def motorSourceText(self) -> str:
        if self._concept_motor is not None:
            return self._concept_motor.motor.label
        motor = None if self._vehicle is None else self._vehicle.motor
        return "No motor" if motor is None else f"Own motor · {motor.label}"

    @Property(str, notify=resultChanged)
    def conceptMessage(self) -> str:
        return self._concept_message

    @Property(QObject, constant=True)
    def motorModel(self):
        return self._motor_rows

    @Slot()
    def resetEdits(self) -> None:
        if self._example is not None:
            self._edits = service.Edits()
            self._evaluate()

    # -- state -------------------------------------------------------------

    def _analysis(self):
        if self._solution is None or self._solution.value is None:
            return None
        return self._solution.value

    @Property("QVariantList", notify=resultChanged)
    def examples(self):
        sized = () if self._sized is None else ((SIZED, "Sized rocket"),)
        return [{"key": k, "label": label} for k, label in tuple(service.EXAMPLES) + sized]

    @Property("QVariantList", constant=True)
    def noseShapes(self):
        return [label for _, label, _ in service.NOSE_SHAPES]

    @Property(str, notify=resultChanged)
    def exampleKey(self) -> str:
        return self._example or ""

    @Property(int, notify=resultChanged)
    def noseShapeIndex(self) -> int:
        return -1 if self._vehicle is None else service.nose_shape_index(self._vehicle.nose)

    @Property(str, notify=resultChanged)
    def machText(self) -> str:
        return f"{self._mach:.6g}"

    @Property(bool, notify=resultChanged)
    def hasVehicle(self) -> bool:
        return self._vehicle is not None

    @Property(bool, notify=resultChanged)
    def hasResult(self) -> bool:
        return self._analysis() is not None

    @Property(str, notify=resultChanged)
    def vehicleName(self) -> str:
        return "" if self._vehicle is None else self._vehicle.name

    @Property("QVariantList", notify=resultChanged)
    def vehicleNotes(self):
        return [] if self._vehicle is None else list(self._vehicle.notes)

    @Property(str, notify=resultChanged)
    def statusLabel(self) -> str:
        if self._solution is None:
            return "No vehicle"
        return {Status.OK: "Evaluated", Status.OK_WITH_WARNINGS: "Evaluated with warnings",
                Status.NO_SOLUTION: "Refused"}[self._solution.status]

    @Property(str, notify=resultChanged)
    def statusTone(self) -> str:
        if self._solution is None:
            return "neutral"
        return {Status.OK: "success", Status.OK_WITH_WARNINGS: "warning",
                Status.NO_SOLUTION: "error"}[self._solution.status]

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        return self._message

    @Property(QObject, constant=True)
    def parameterModel(self):
        return self._parameters

    @Property(QObject, constant=True)
    def diagnosticModel(self):
        return self._diagnostics

    @Property(QObject, constant=True)
    def summaryModel(self):
        return self._summary

    @Property(QObject, constant=True)
    def componentModel(self):
        return self._components

    @Property(QObject, constant=True)
    def equationModel(self):
        return self._equations

    @Property(QObject, constant=True)
    def validityModel(self):
        return self._validity

    @Property(QObject, constant=True)
    def assumptionModel(self):
        return self._assumptions

    @Property(QObject, constant=True)
    def cpTickModel(self):
        """Each body component's and fin set's own CP, with its share of CNα."""
        return self._cp_ticks

    # -- drawing (metres from the nose tip) ----------------------------------

    @Property("QVariantMap", notify=resultChanged)
    def drawing(self):
        """Outline and fin corners for the side view, re-read once per result."""
        return {k: v for k, v in self._drawing.items() if k != "components"} \
            if self._analysis() is not None else {}

    def _scalar(self, name: str) -> float:
        a = self._analysis()
        return 0.0 if a is None else float(getattr(a, name))

    @Property(float, notify=resultChanged)
    def xcp(self) -> float:
        return self._scalar("x_cp")

    @Property(float, notify=resultChanged)
    def vehicleLength(self) -> float:
        return self._scalar("length")

    @Property(float, notify=resultChanged)
    def referenceDiameter(self) -> float:
        return self._scalar("reference_diameter")

    @Property("QVariantList", notify=resultChanged)
    def marginPoints(self):
        """Static margin against time, for the chart (one list per result)."""
        return [{"x": f["t"], "y": f["margin"]} for f in self._frames]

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
    def frameTime(self) -> float:
        return self._frame_value("t")

    @Property(float, notify=frameChanged)
    def frameXcg(self) -> float:
        return self._frame_value("xcg")

    @Property(float, notify=frameChanged)
    def frameMargin(self) -> float:
        return self._frame_value("margin")

    @Property(float, notify=frameChanged)
    def frameThrustShare(self) -> float:
        return self._frame_value("thrustShare")

    @Property(str, notify=frameChanged)
    def frameLabel(self) -> str:
        return self._frame_value("label", "")

    @Property(str, notify=frameChanged)
    def frameMarginText(self) -> str:
        return f"{self._frame_value('margin'):.2f} cal" if self._frames else ""

    # -- for other controllers and tests ---------------------------------------

    def analysis(self):
        return self._analysis()

    def vehicle(self):
        """The vehicle as last evaluated (examples plus edits), or None."""
        return self._vehicle

    def mach(self) -> float:
        return self._mach

    def example(self) -> str | None:
        """Which vehicle is in use. Each rocket handed over by Vehicle Sizing is a new one,
        so the pages that read it ask for its conditions again."""
        return f"{SIZED}-{self._sized_count}" if self._example == SIZED else self._example

    def concept_motor(self):
        """The engine-concept motor in use (AER-6d), or None."""
        return self._concept_motor
