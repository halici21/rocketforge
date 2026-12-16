"""The QObject behind the engine concept animations (``ENGINE_CONCEPT_ANIMATION.md``).

It holds whether the animations play and how fast, the step the reader is at on
each drawing, and the cycle chosen for the lesson. It reads the recorded concept
from :class:`EngineConceptController` and never writes one, and stepping,
picking, playing and changing the lesson or the view call no solver: they choose
which prepared rows are shown. Only a started preview calls a model (§8).
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.concept import ConceptRecord

from ..rowmodel import RowListModel
from . import engine_preview_service as previews
from . import engine_scene_service as scenes
from . import engine_schematic_service as schematic
from . import engine_tour_service as tours
from .engine_concept_controller import SCHEMATIC_ROLES

__all__ = ["ComponentScene", "CycleLesson", "DrawingTour", "EngineAnimationController"]

VALUE_ROLES = ("rowId", "shortLabel", "fullLabel", "valueText", "valueUnit", "valueMark",
               "valueState", "valueKnown", "valueWhy")
COMPARISON_ROLES = ("cycleKey", "cycleTitle", "energyFrom", "gasFrom", "exhaustTo", "pumpCount",
                    "turbineCount", "burnerCount")
SLIDER_ROLES = ("sliderKey", "sliderTitle", "sliderLow", "sliderHigh", "sliderValue",
                "sliderRecorded", "sliderText", "recordedText")
PREVIEW_ROLES = ("rowId", "rowTitle", "recordedText", "previewText", "changeText")
SCENE_ROLES = {
    "shapes": ("shapeKey", "partKey", "shapePath", "shapeInk", "shapeFill", "shapeWidth",
               "shapeDashed"),
    "lines": ("lineKey", "partKey", "lineKind", "linePath", "headPath", "midX", "midY",
              "markCount", "lineShown"),
    "wheels": ("partKey", "wx", "wy", "wsize", "outlinePath", "wheelPath"),
    "texts": ("textKey", "partKey", "tx", "ty", "tw", "th", "textRole", "textAlign", "textLabel",
              "textValue", "textUnit", "textMark", "textKnown", "rowId"),
    "boxes": ("boxKey", "boxTitle", "bx", "by", "bw", "bh"),
}
#: Mark spacings per second at playback 1. A choice for the eye, no physical speed (§4.2).
MARK_RATE = 1.1
SPEEDS = (0.5, 1.0, 2.0)
MOTION_LABEL = ("MOVING MARKS SHOW DIRECTION ONLY: ONE SPEED FOR EVERY STREAM, NOT A FLOW RATE OR "
                "A VELOCITY")
WHEEL_LABEL = "A turning wheel means that the part turns. The model has no pump or turbine speed."
#: A press this close to a line picks it, in the drawing's own pixels.
REACH = 9.0


class DrawingTour(QObject):
    """Where the reader is in the steps of one drawing, and what that shows."""

    changed = Signal()
    drawingChanged = Signal()

    def __init__(self, whole: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._whole = whole                     # the name of the place before the first step
        self._tour: tours.Tour | None = None
        self._plan: dict = {}
        self._step = -1                         # -1: the whole drawing
        self._picked = ""
        self._values = RowListModel(VALUE_ROLES, self)

    def show(self, tour: tours.Tour | None, plan: dict) -> None:
        """Another drawing. The place is kept where the new one has it too."""
        before = self._tour
        self._plan = plan
        self._tour = tour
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
                    near, found = max(dx, dy), line.get("partKey", line["lineKey"])
        if found:
            return found
        return next((t["partKey"] for t in self._plan.get("texts", ())
                     if 0.0 <= x - t["tx"] <= t["tw"] and 0.0 <= y - t["ty"] <= t["th"]), "")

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
            return self._whole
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
        """The rectangle of the lit components and their words, in the drawing's pixels."""
        stop = self.stop()
        if stop is None:
            return 0.0, 0.0, 0.0, 0.0
        places = [(b["bx"], b["by"], b["bw"], b["bh"]) for b in self._plan.get("boxes", ())
                  if b["boxKey"] in stop.lit]
        places += [(t["tx"], t["ty"], t["tw"], t["th"]) for t in self._plan.get("texts", ())
                   if t["partKey"] in stop.lit]
        if not places:
            return 0.0, 0.0, 0.0, 0.0
        x, y = min(p[0] for p in places), min(p[1] for p in places)
        return x, y, max(p[0] + p[2] for p in places) - x, max(p[1] + p[3] for p in places) - y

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


class ComponentScene(QObject):
    """One component scene (§6) as the rows that a single QML file draws."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._models = {name: RowListModel(roles, self) for name, roles in SCENE_ROLES.items()}
        self._scene: scenes.Scene | None = None

    def show(self, scene: scenes.Scene | None) -> None:
        self._scene = scene
        for name, model in self._models.items():
            model.set_rows([] if scene is None else scene.plan.get(name, []))
        self.changed.emit()

    @Property(QObject, constant=True)
    def shapes(self):
        return self._models["shapes"]

    @Property(QObject, constant=True)
    def streams(self):
        return self._models["lines"]

    @Property(QObject, constant=True)
    def wheels(self):
        return self._models["wheels"]

    @Property(QObject, constant=True)
    def texts(self):
        return self._models["texts"]

    @Property(QObject, constant=True)
    def areas(self):
        return self._models["boxes"]

    @Property(str, notify=changed)
    def title(self) -> str:
        return "" if self._scene is None else self._scene.title

    @Property(str, notify=changed)
    def description(self) -> str:
        return "" if self._scene is None else self._scene.tour.whole.text

    @Property(str, notify=changed)
    def honesty(self) -> str:
        return "" if self._scene is None else self._scene.honesty

    @Property(str, notify=changed)
    def missing(self) -> str:
        """Why this concept has no such drawing; "" when there is one."""
        return "" if self._scene is None else self._scene.missing

    @Property(float, notify=changed)
    def sceneWidth(self) -> float:
        return 0.0 if self._scene is None else self._scene.plan.get("width", 0.0)

    @Property(float, notify=changed)
    def sceneHeight(self) -> float:
        return 0.0 if self._scene is None else self._scene.plan.get("height", 0.0)


class BalancePreview(QObject):
    """The what-if preview of a recorded gas generator (§8). It writes nothing.

    The model is called only between ``start`` and ``end``, once per change.
    """

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._record: ConceptRecord | None = None
        self._why = previews.available(None)
        self._running = False
        self._changes: dict[str, float] = {}
        self._refusal = ""
        self._sliders = RowListModel(SLIDER_ROLES, self)
        self._rows = RowListModel(PREVIEW_ROLES, self)

    def follow(self, record: ConceptRecord | None) -> None:
        """Another record ends the preview."""
        self._record, self._why = record, previews.available(record)
        self.end()

    def _publish(self) -> None:
        if self._running and self._record is not None:
            record = self._record
            result = previews.evaluate_preview(record, self._changes)
            self._refusal = result.refusal
            self._sliders.set_rows([
                {"sliderKey": s.key, "sliderTitle": s.title, "sliderLow": s.low,
                 "sliderHigh": s.high, "sliderRecorded": s.recorded,
                 "sliderValue": self._changes.get(s.key, s.recorded),
                 "sliderText": previews.shown(record.row(s.key),
                                              self._changes.get(s.key, s.recorded)),
                 "recordedText": previews.shown(record.row(s.key), s.recorded)}
                for s in previews.sliders(record)])
            self._rows.set_rows([
                {"rowId": r.row_id, "rowTitle": r.title, "recordedText": r.recorded,
                 "previewText": r.preview, "changeText": r.change} for r in result.rows])
        else:
            self._refusal = ""
            self._sliders.set_rows([])
            self._rows.set_rows([])
        self.changed.emit()

    @Slot()
    def start(self) -> None:
        if not self._why and not self._running:
            self._running = True
            self._publish()

    @Slot()
    def end(self) -> None:
        self._running, self._changes = False, {}
        self._publish()

    @Slot()
    def reset(self) -> None:
        self._changes = {}
        self._publish()

    @Slot(str, float)
    def change(self, key: str, value: float) -> None:
        """One slider, held inside its range."""
        if not self._running or self._record is None:
            return
        slider = next((s for s in previews.sliders(self._record) if s.key == key), None)
        if slider is None:
            return
        value = min(max(value, slider.low), slider.high)
        if value != self._changes.get(key, slider.recorded):
            self._changes[key] = value
            self._publish()

    @Property(bool, notify=changed)
    def running(self) -> bool:
        return self._running

    @Property(bool, notify=changed)
    def moved(self) -> bool:
        return bool(self._changes)

    @Property(str, notify=changed)
    def why(self) -> str:
        """Why this record has no preview; "" when it has one."""
        return self._why

    @Property(str, notify=changed)
    def refusal(self) -> str:
        return self._refusal

    @Property(QObject, constant=True)
    def sliders(self):
        return self._sliders

    @Property(QObject, constant=True)
    def rows(self):
        return self._rows


class EngineAnimationController(QObject):
    """Play state, the tours, the lesson and the scene, for QML as ``EngineAnimation``."""

    playChanged = Signal()
    sourceChanged = Signal()
    viewChanged = Signal()

    def __init__(self, concept, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._concept = concept
        self._record: ConceptRecord | None = None
        self._record_top: schematic.Topology | None = None
        self._choice = ""                               # "", "play" or "pause"
        self._speed = 1.0
        self._record_tour = DrawingTour("Whole cycle", self)
        self._lesson_tour = DrawingTour("Whole cycle", self)
        self._scene_tour = DrawingTour("Whole scene", self)
        self._scene = ComponentScene(self)
        self._preview = BalancePreview(self)
        self._view = 0                                  # 0: the cycle, then the scenes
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
        self._record = record
        self._record_top = None if record is None else schematic.topology(record)
        if self._record_top is None:
            self._record_tour.show(None, {})
        else:
            self._record_tour.show(tours.cycle_tour(self._record_top, record),
                                   schematic.layout(self._record_top))
        self._preview.follow(record)
        self.sourceChanged.emit()
        self._show_scene()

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
        self._show_scene()

    @Property(QObject, constant=True)
    def comparison(self):
        return self._comparison

    @Slot(str, str, str)
    def setLesson(self, cycle: str, coolant: str, drive: str) -> None:
        self._lesson.choose(cycle, coolant, drive)
        self._lesson_tour.show(tours.cycle_tour(self._lesson.top, None), self._lesson.plan())
        self._show_scene()

    # -- the component scenes (§6) ------------------------------------------------

    def _show_scene(self) -> None:
        """Only the view on the page is built, for the source that the page shows."""
        top, record = ((self._lesson.top, None) if self.lessonShown
                       else (self._record_top, self._record))
        if self._view == 0 or top is None:
            scene = None
        else:
            scene = scenes.scene(scenes.SCENES[self._view - 1][0], top, record)
        self._scene.show(scene)
        self._scene_tour.show(None if scene is None else scene.tour,
                              {} if scene is None else scene.plan)

    @Property("QStringList", constant=True)
    def views(self) -> list[str]:
        return ["Cycle", *(title for _key, title in scenes.SCENES)]

    @Property(int, notify=viewChanged)
    def view(self) -> int:
        return self._view

    @Slot(int)
    def showView(self, view: int) -> None:
        if 0 <= view <= len(scenes.SCENES) and view != self._view:
            self._view = view
            self.viewChanged.emit()
            self._show_scene()

    @Property(QObject, constant=True)
    def scene(self):
        return self._scene

    @Property(QObject, constant=True)
    def preview(self):
        return self._preview

    @Property(QObject, constant=True)
    def sceneTour(self):
        return self._scene_tour
