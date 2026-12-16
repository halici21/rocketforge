"""The QObject behind the engine concept animations (``ENGINE_CONCEPT_ANIMATION.md``).

It holds whether the animations play and how fast, the step the reader is at on
each drawing, and the cycle chosen for the lesson. It reads the recorded concept
from :class:`EngineConceptController` and never writes one, and it never calls a
solver: stepping, picking, playing and changing the lesson only choose which
prepared rows are shown.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.concept import ConceptRecord

from ..rowmodel import RowListModel
from . import engine_schematic_service as schematic
from . import engine_tour_service as tours
from .engine_concept_controller import SCHEMATIC_ROLES

__all__ = ["CycleLesson", "CycleTour", "EngineAnimationController"]

VALUE_ROLES = ("rowId", "shortLabel", "fullLabel", "valueText", "valueUnit", "valueMark",
               "valueState", "valueKnown", "valueWhy")
COMPARISON_ROLES = ("cycleKey", "cycleTitle", "energyFrom", "gasFrom", "exhaustTo", "pumpCount",
                    "turbineCount", "burnerCount")
#: Mark spacings per second at playback 1. A choice for the eye, no physical speed (§4.2).
MARK_RATE = 1.1
SPEEDS = (0.5, 1.0, 2.0)
MOTION_LABEL = ("MOVING MARKS SHOW DIRECTION ONLY: ONE SPEED FOR EVERY STREAM, NOT A FLOW RATE OR "
                "A VELOCITY")
WHEEL_LABEL = "A turning wheel means that the part turns. The model has no pump or turbine speed."
#: A press this close to a line picks it, in the drawing's own pixels.
REACH = 9.0


class CycleTour(QObject):
    """Where the reader is in the steps of one drawing, and what that shows."""

    changed = Signal()
    drawingChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tour: tours.Tour | None = None
        self._plan: dict = {}
        self._step = -1                         # -1: the whole drawing
        self._picked = ""
        self._values = RowListModel(VALUE_ROLES, self)

    def show(self, top: schematic.Topology | None, record: ConceptRecord | None,
             plan: dict) -> None:
        """Another drawing. The place is kept where the new one has it too."""
        before = self._tour
        self._plan = plan
        self._tour = None if top is None else tours.cycle_tour(top, record)
        same = (before is not None and self._tour is not None
                and [s.title for s in before.steps] == [s.title for s in self._tour.steps])
        if not same:
            self._step = -1
        if self._tour is None or self._picked not in self._tour.picks:
            self._picked = ""
        self._publish()
        self.drawingChanged.emit()

    def stop(self) -> tours.Stop | None:
        if self._tour is None:
            return None
        if self._picked:
            return self._tour.picks[self._picked]
        return self._tour.whole if self._step < 0 else self._tour.steps[self._step]

    def _publish(self) -> None:
        stop = self.stop()
        self._values.set_rows([] if stop is None else [
            {"rowId": v.row_id, "shortLabel": v.short, "fullLabel": v.label, "valueText": v.text,
             "valueUnit": v.unit, "valueMark": v.mark, "valueState": v.state,
             "valueKnown": v.known, "valueWhy": v.reason} for v in stop.values])
        self.changed.emit()

    def _go(self, step: int, picked: str = "") -> None:
        if self._tour is not None and (step, picked) != (self._step, self._picked):
            self._step, self._picked = step, picked
            self._publish()

    # -- moving ---------------------------------------------------------------

    @Slot()
    def whole(self) -> None:
        self._go(-1)

    @Slot(int)
    def goTo(self, step: int) -> None:
        if self._tour is not None and 0 <= step < len(self._tour.steps):
            self._go(step)

    @Slot()
    def next(self) -> None:
        self.goTo(self._step + 1)

    @Slot()
    def previous(self) -> None:
        self._go(max(-1, self._step - 1))

    @Slot(str)
    def pick(self, key: str) -> None:
        """One component or stream; "" and a key the drawing lacks go back to the step."""
        known = self._tour is not None and key in self._tour.picks
        self._go(self._step, key if known else "")

    @Slot(float, float, result=str)
    def keyAt(self, x: float, y: float) -> str:
        """The component under a point of the drawing, else the line near it, else ""."""
        for b in self._plan.get("boxes", ()):
            if b["bx"] <= x <= b["bx"] + b["bw"] and b["by"] <= y <= b["by"] + b["bh"]:
                return b["boxKey"]
        near, found = REACH, ""
        for line in self._plan.get("lines", ()):
            for (ax, ay), (bx, by) in zip(line["points"], line["points"][1:]):
                dx = max(min(ax, bx) - x, 0.0, x - max(ax, bx))
                dy = max(min(ay, by) - y, 0.0, y - max(ay, by))
                if max(dx, dy) < near:
                    near, found = max(dx, dy), line["lineKey"]
        return found

    # -- what is shown ----------------------------------------------------------

    @Property(int, notify=changed)
    def step(self) -> int:
        return self._step

    @Property(int, notify=changed)
    def stepCount(self) -> int:
        return 0 if self._tour is None else len(self._tour.steps)

    @Property(str, notify=changed)
    def picked(self) -> str:
        return self._picked

    @Property(str, notify=changed)
    def pickedBox(self) -> str:
        """The picked component, "" when a stream or nothing is picked."""
        return "" if ">" in self._picked else self._picked

    @Property(str, notify=changed)
    def place(self) -> str:
        if self._step < 0:
            return "Whole cycle"
        return f"Step {self._step + 1} of {self.stepCount}"

    @Property(str, notify=changed)
    def title(self) -> str:
        stop = self.stop()
        return "" if stop is None else stop.title

    @Property(str, notify=changed)
    def text(self) -> str:
        stop = self.stop()
        return "" if stop is None else stop.text

    @Property(str, notify=changed)
    def relation(self) -> str:
        stop = self.stop()
        return "" if stop is None else stop.relation

    @Property(str, notify=changed)
    def relationSource(self) -> str:
        stop = self.stop()
        return "" if stop is None else stop.source

    @Property(str, notify=changed)
    def litKeys(self) -> str:
        """``|key|key|`` of what is lit; "" when everything is."""
        stop = self.stop()
        return "" if stop is None or not stop.lit else "|" + "|".join(stop.lit) + "|"

    def _area(self) -> tuple[float, float, float, float]:
        """The rectangle of the lit components, in the drawing's pixels."""
        stop = self.stop()
        boxes = [] if stop is None else [b for b in self._plan.get("boxes", ())
                                         if b["boxKey"] in stop.lit]
        if not boxes:
            return 0.0, 0.0, 0.0, 0.0
        x, y = min(b["bx"] for b in boxes), min(b["by"] for b in boxes)
        return (x, y, max(b["bx"] + b["bw"] for b in boxes) - x,
                max(b["by"] + b["bh"] for b in boxes) - y)

    @Property(float, notify=changed)
    def litX(self) -> float:
        return self._area()[0]

    @Property(float, notify=changed)
    def litY(self) -> float:
        return self._area()[1]

    @Property(float, notify=changed)
    def litWidth(self) -> float:
        return self._area()[2]

    @Property(float, notify=changed)
    def litHeight(self) -> float:
        return self._area()[3]

    @Property(QObject, constant=True)
    def values(self):
        return self._values

    # A list to pick from without a pointer. Read again only for another drawing.

    @Property("QStringList", notify=drawingChanged)
    def subjects(self) -> list[str]:
        stops = () if self._tour is None else self._tour.picks.values()
        return ["Look at a part or stream", *(s.title for s in stops)]

    @Property("QStringList", notify=drawingChanged)
    def stepTitles(self) -> list[str]:
        return [] if self._tour is None else [s.title for s in self._tour.steps]

    @Property(int, notify=changed)
    def pickedIndex(self) -> int:
        """The picked one's place in ``subjects``; 0 for none."""
        keys = [] if self._tour is None else list(self._tour.picks)
        return keys.index(self._picked) + 1 if self._picked in keys else 0

    @Slot(int)
    def pickIndex(self, index: int) -> None:
        keys = [] if self._tour is None else list(self._tour.picks)
        self.pick(keys[index - 1] if 1 <= index <= len(keys) else "")


class CycleLesson(QObject):
    """A cycle nobody recorded, with the property names of a recorded one's drawing."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cycle, self._coolant, self._drive = schematic.GAS_GENERATOR, "", schematic.FUEL
        self._models = {name: RowListModel(roles, self) for name, roles in SCHEMATIC_ROLES.items()}
        self._plan: dict = {}
        self._description = ""
        self.top: schematic.Topology | None = None

    def choose(self, cycle: str, coolant: str, drive: str) -> None:
        if cycle == schematic.EXPANDER and not coolant:
            coolant = schematic.FUEL                    # an expander has a coolant
        self.top = schematic.lesson(cycle, coolant, drive)
        self._cycle, self._coolant, self._drive = cycle, coolant, drive
        self._plan = schematic.layout(self.top)
        self._description = schematic.describe(self.top)
        for name, model in self._models.items():
            model.set_rows(self._plan.get(name, []))
        self.changed.emit()

    def plan(self) -> dict:
        return self._plan

    @Property(str, notify=changed)
    def cycle(self) -> str:
        return self._cycle

    @Property(str, notify=changed)
    def coolant(self) -> str:
        return self._coolant

    @Property(str, notify=changed)
    def drive(self) -> str:
        return self._drive

    @Property(QObject, constant=True)
    def schematicBoxes(self):
        return self._models["boxes"]

    @Property(QObject, constant=True)
    def schematicValues(self):
        return self._models["values"]

    @Property(QObject, constant=True)
    def schematicLines(self):
        return self._models["lines"]

    @Property(QObject, constant=True)
    def schematicKinds(self):
        return self._models["kinds"]

    @Property(QObject, constant=True)
    def schematicNotes(self):
        return self._models["notes"]

    @Property(QObject, constant=True)
    def schematicOpen(self):
        return self._models["open"]

    @Property(str, notify=changed)
    def schematicTitle(self) -> str:
        return self._plan.get("title", "")

    @Property(str, notify=changed)
    def schematicDescription(self) -> str:
        return self._description

    @Property(float, notify=changed)
    def schematicWidth(self) -> float:
        return self._plan.get("width", 0.0)

    @Property(float, notify=changed)
    def schematicHeight(self) -> float:
        return self._plan.get("height", 0.0)

    @Property(bool, notify=changed)
    def schematicHasBoundary(self) -> bool:
        return any(b["boxBoundary"] for b in self._plan.get("boxes", ()))

    @Property(bool, constant=True)
    def resultStale(self) -> bool:
        return False                                    # nothing was recorded


class EngineAnimationController(QObject):
    """Play state, the two tours and the lesson, for QML as ``EngineAnimation``."""

    playChanged = Signal()
    sourceChanged = Signal()

    def __init__(self, concept, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._concept = concept
        self._record: ConceptRecord | None = None
        self._choice = ""                               # "", "play" or "pause"
        self._speed = 1.0
        self._record_tour = CycleTour(self)
        self._lesson_tour = CycleTour(self)
        self._lesson = CycleLesson(self)
        self._source = ""                               # "", "record" or "lesson"
        self._comparison = RowListModel(COMPARISON_ROLES, self)
        self._comparison.set_rows(tours.comparison())
        self.setLesson(schematic.GAS_GENERATOR, "", schematic.FUEL)
        concept.resultChanged.connect(self._follow_record)
        self._follow_record()

    def _follow_record(self) -> None:
        """The signal also says that an input changed; only another record matters here."""
        record = self._concept.result()
        if record is self._record:
            return
        self.sourceChanged.emit()
        self._record = record
        top = None if record is None else schematic.topology(record)
        self._record_tour.show(top, record, {} if top is None else schematic.layout(top))

    # -- playing (§4.4) ---------------------------------------------------------

    @Property(str, notify=playChanged)
    def playChoice(self) -> str:
        """ "" until a person presses Play or Pause: the motion setting decides then."""
        return self._choice

    @Slot(bool)
    def setPlaying(self, playing: bool) -> None:
        self._choice = "play" if playing else "pause"
        self.playChanged.emit()

    @Property(float, notify=playChanged)
    def speed(self) -> float:
        return self._speed

    @Slot(float)
    def setSpeed(self, speed: float) -> None:
        if speed in SPEEDS and speed != self._speed:
            self._speed = speed
            self.playChanged.emit()

    @Property(float, notify=playChanged)
    def markRate(self) -> float:
        """Mark spacings per second, the same for every stream (§4.2)."""
        return MARK_RATE * self._speed

    @Property(str, constant=True)
    def motionLabel(self) -> str:
        return MOTION_LABEL

    @Property(str, constant=True)
    def wheelLabel(self) -> str:
        return WHEEL_LABEL

    # -- the drawings -----------------------------------------------------------

    @Property(QObject, constant=True)
    def recordTour(self):
        return self._record_tour

    @Property(QObject, constant=True)
    def lessonTour(self):
        return self._lesson_tour

    @Property(QObject, constant=True)
    def lesson(self):
        return self._lesson

    @Property(bool, notify=sourceChanged)
    def lessonShown(self) -> bool:
        """All cycles rather than the recorded concept (§3). A choice stays."""
        return self._source == "lesson" or (not self._source and self._concept.result() is None)

    @Slot(bool)
    def showLesson(self, lesson: bool) -> None:
        self._source = "lesson" if lesson else "record"
        self.sourceChanged.emit()

    @Property(QObject, constant=True)
    def comparison(self):
        return self._comparison

    @Slot(str, str, str)
    def setLesson(self, cycle: str, coolant: str, drive: str) -> None:
        self._lesson.choose(cycle, coolant, drive)
        self._lesson_tour.show(self._lesson.top, None, self._lesson.plan())
