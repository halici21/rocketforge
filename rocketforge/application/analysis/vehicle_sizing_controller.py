"""The QObject the Vehicle Sizing page binds to (AER-7).

Opening the page, loading an example or typing computes nothing. ``size``
sizes the rocket; ``runTrade`` sizes it again for eleven multiples of one
stated value, one per turn of the event loop, and can be cancelled. The
search player reads stored frames. ``useVehicle`` hands the sized rocket to
the Vehicle Stability controller (duck-typed), which the other Vehicle pages
read.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from rocketforge.core.result import Status
from rocketforge.engine.vehicle import EXAMPLE_SIZING
from rocketforge.engineering.vehicle.sizing import (
    DRAG_ESTIMATE,
    DRAG_TABLE,
    TRADE_FACTORS,
    trade_variable,
)

from ..rowmodel import RowListModel
from . import vehicle_sizing_service as service

__all__ = ["VehicleSizingController"]

ROW_ROLES = ("key", "label", "rowValue", "unit", "note")
EXAMPLES = (("small", "Small rocket · 1 km"), ("large", "Sounding rocket · 100 km"))
DRAG_SOURCES = ((DRAG_ESTIMATE, "RocketForge estimate"), (DRAG_TABLE, "Stated table"))


def _number(text: str) -> tuple[bool, float | None]:
    text = str(text).strip()
    if not text:
        return True, None
    try:
        value = float(text)
    except ValueError:
        return False, None
    return math.isfinite(value), value


class VehicleSizingController(QObject):
    """Application-side facade for the Vehicle Sizing page."""

    inputsChanged = Signal()
    resultChanged = Signal()
    frameChanged = Signal()
    tradeChanged = Signal()

    def __init__(self, vehicle_target, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._target = vehicle_target
        self._example = ""
        self._values: dict[str, float | None] = dict.fromkeys(service.FIELDS)
        self._nose = 0
        self._profile: int | None = None
        self._drag: str | None = None
        self._table_text = ""
        self._result: service.SizingResult | None = None
        self._frames: list[dict] = []
        self._frame = 0
        self._message = ""
        self.computations = 0
        self._trade_key = "thrust_to_weight"
        self._trade: list = []
        self._trade_of: tuple | None = None      # (key, question) the points belong to
        self._steps = None
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._advance)
        self._fields = {group: RowListModel(("key", "label", "unit", "fieldText", "step"), self)
                        for group in dict.fromkeys(f[0] for f in service.FIELDS.values())}
        self._summary = RowListModel(ROW_ROLES, self)
        self._checks = RowListModel(ROW_ROLES, self)
        self._budget = RowListModel(("key", "label", "speed", "share"), self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._diagnostics = RowListModel(("code", "message", "tone"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        self._publish_fields()

    # -- inputs ----------------------------------------------------------------

    def _publish_fields(self) -> None:
        rows: dict[str, list] = {group: [] for group in self._fields}
        for key, (group, label, unit, _, step, _) in service.FIELDS.items():
            if key == "roughness" and self._drag != DRAG_ESTIMATE:
                continue
            value = self._values[key]
            rows[group].append({"key": key, "label": label, "unit": unit, "step": float(step),
                                "fieldText": "" if value is None else f"{value:.8g}"})
        for group, model in self._fields.items():
            model.set_rows(rows[group])

    def _announce(self) -> None:
        self._stop_trade()
        self._publish_fields()
        self.inputsChanged.emit()
        self.resultChanged.emit()
        self.tradeChanged.emit()

    @Slot(str)
    def loadExample(self, key: str) -> None:
        if key not in EXAMPLE_SIZING:
            return
        inputs = EXAMPLE_SIZING[key]()
        self._example = key
        self._values = service.display_values(inputs)
        self._nose = [n[0] for n in service.NOSE_SHAPES].index(inputs.body.nose_shape)
        self._drag = inputs.drag_source
        self._profile = (None if inputs.fin_profile is None else
                         [p[0] for p in service.FIN_PROFILES].index(inputs.fin_profile))
        self._table_text = service.format_table(inputs.drag_table)
        self._announce()

    @Slot(str, str)
    def setInput(self, key: str, text: str) -> None:
        if key not in self._values:
            return
        ok, value = _number(text)
        if ok and value != self._values[key]:
            self._values[key] = value
            self._announce()

    @Slot(int)
    def setNoseShape(self, index: int) -> None:
        if 0 <= index < len(service.NOSE_SHAPES) and index != self._nose:
            self._nose = index
            self._announce()

    @Slot(int)
    def setFinProfile(self, index: int) -> None:
        if 0 <= index < len(service.FIN_PROFILES) and index != self._profile:
            self._profile = index
            self._announce()

    @Slot(int)
    def setDragSource(self, index: int) -> None:
        if 0 <= index < len(DRAG_SOURCES) and DRAG_SOURCES[index][0] != self._drag:
            self._drag = DRAG_SOURCES[index][0]
            self._announce()

    @Slot(str)
    def setDragTable(self, text: str) -> None:
        if text != self._table_text:
            self._table_text = text
            self._announce()

    def _table(self):
        return service.parse_table(self._table_text) if self._drag == DRAG_TABLE else ()

    def _question(self) -> tuple:
        return (tuple(self._values.values()), self._nose, self._profile, self._drag,
                self._table())

    def _missing(self) -> list[str]:
        missing = service.missing_fields(self._values, self._drag)
        if self._drag == DRAG_ESTIMATE and self._profile is None:
            missing.append("Fin profile")
        return missing

    @Property(str, notify=inputsChanged)
    def inputHint(self) -> str:
        """What stops the sizing, or an empty text."""
        missing = self._missing()
        if missing:
            shown = ", ".join(missing[:4]).replace("  ", " ")
            more = f" and {len(missing) - 4} more" if len(missing) > 4 else ""
            return f"State: {shown}{more}."
        if self._table() is None:
            return "Each line of the drag table needs two numbers: Mach and C_D."
        return ""

    @Property(bool, notify=inputsChanged)
    def canSize(self) -> bool:
        return self.inputHint == ""

    @Property("QVariantList", constant=True)
    def examples(self):
        return [{"key": k, "label": label} for k, label in EXAMPLES]

    @Property(str, notify=inputsChanged)
    def exampleKey(self) -> str:
        return self._example

    @Property("QVariantList", constant=True)
    def noseShapes(self):
        return [label for _, label, _ in service.NOSE_SHAPES]

    @Property(int, notify=inputsChanged)
    def noseShapeIndex(self) -> int:
        return self._nose

    @Property("QVariantList", constant=True)
    def finProfiles(self):
        return [label for _, label in service.FIN_PROFILES]

    @Property(int, notify=inputsChanged)
    def finProfileIndex(self) -> int:
        return -1 if self._profile is None else self._profile

    @Property("QVariantList", constant=True)
    def dragSources(self):
        return [label for _, label in DRAG_SOURCES]

    @Property(int, notify=inputsChanged)
    def dragSourceIndex(self) -> int:
        return next((i for i, (k, _) in enumerate(DRAG_SOURCES) if k == self._drag), -1)

    @Property(bool, notify=inputsChanged)
    def dragIsTable(self) -> bool:
        return self._drag == DRAG_TABLE

    @Property(str, notify=inputsChanged)
    def dragTableText(self) -> str:
        return self._table_text

    # -- sizing ------------------------------------------------------------------

    def _inputs(self):
        return service.build_inputs(self._values, self._nose, self._profile, self._drag,
                                    self._table())

    @Slot()
    def size(self) -> None:
        """The only entry point that sizes the rocket."""
        if not self.canSize:
            self._message = self.inputHint
            self.resultChanged.emit()
            return
        self._stop_trade()
        self._result = service.compute(self._inputs(), self._question())
        self.computations += 1
        r = self._result
        self._message = "" if r.solution.value is not None else r.solution.diagnostics[0].message
        self._trade, self._trade_of = [], None
        self._summary.set_rows(service.summary_rows(r))
        self._checks.set_rows(service.check_rows(r))
        self._budget.set_rows(service.budget_rows(r))
        self._equations.set_rows(service.equations(r))
        self._diagnostics.set_rows(service.diagnostics(r))
        self._frames = service.frames(r)
        self._frame = max(0, len(self._frames) - 1)
        self.resultChanged.emit()
        self.frameChanged.emit()
        self.tradeChanged.emit()

    @Slot(result=bool)
    def useVehicle(self) -> bool:
        """Hand the sized rocket to Vehicle Stability; the other Vehicle pages read it there."""
        s = self._sizing()
        if s is None or self.resultStale:
            return False
        self._target.loadSizedVehicle(s.trial.vehicle, service.flight_seed(s))
        self._message = ("The sized rocket is on Vehicle Stability, and the other Vehicle pages "
                         "read it there.")
        self.resultChanged.emit()
        return True

    # -- the trade -----------------------------------------------------------------

    def _trade_field(self) -> str:
        if self._trade_key != "shape":
            return self._trade_key
        return "fineness" if self._values["fineness"] is not None else "diameter"

    @Property("QVariantList", constant=True)
    def tradeChoices(self):
        return [label for _, label, _ in service.TRADE_CHOICES]

    @Property(int, notify=tradeChanged)
    def tradeIndex(self) -> int:
        return [k for k, *_ in service.TRADE_CHOICES].index(self._trade_key)

    @Slot(int)
    def setTrade(self, index: int) -> None:
        if 0 <= index < len(service.TRADE_CHOICES):
            key = service.TRADE_CHOICES[index][0]
            if key != self._trade_key:
                self._stop_trade()
                self._trade_key = key
                self.tradeChanged.emit()

    @Property(bool, notify=tradeChanged)
    def canRunTrade(self) -> bool:
        return self._sizing() is not None and not self.resultStale and self._steps is None

    @Property(bool, notify=tradeChanged)
    def tradeBusy(self) -> bool:
        return self._steps is not None

    @Property(bool, notify=tradeChanged)
    def hasTrade(self) -> bool:
        """Points of the chosen variable for the result on screen."""
        return bool(self._trade) and self._trade_of == (self._trade_key, self._question())

    @Slot()
    def runTrade(self) -> None:
        if not self.canRunTrade:
            return
        self._trade = []
        self._trade_of = (self._trade_key, self._question())
        self._steps = trade_variable(self._sizing().inputs, self._trade_field())
        self.tradeChanged.emit()
        self._timer.start()

    def _advance(self) -> None:
        try:
            self._trade.append(next(self._steps))
        except StopIteration:
            self._stop_trade()
        self.tradeChanged.emit()

    @Slot()
    def cancelTrade(self) -> None:
        self._stop_trade()
        self.tradeChanged.emit()

    def _stop_trade(self) -> None:
        self._timer.stop()
        self._steps = None

    @Property(str, notify=tradeChanged)
    def tradeText(self) -> str:
        if self.tradeBusy:
            return f"Sizing {len(self._trade) + 1} of {len(TRADE_FACTORS)}"
        return service.trade_message(self._trade) if self.hasTrade else ""

    @Property(str, notify=tradeChanged)
    def tradeAxis(self) -> str:
        if self._trade_key == "shape":
            return ("Body length / d" if self._trade_field() == "fineness"
                    else "Diameter  d  [mm]")
        return next(axis for k, _, axis in service.TRADE_CHOICES if k == self._trade_key)

    def _trade_scale(self) -> float:
        return service.FIELDS[self._trade_field()][3]

    @Property("QVariantList", notify=tradeChanged)
    def tradePoints(self):
        return service.trade_points(self._trade, self._trade_scale()) if self.hasTrade else []

    @Property(float, notify=tradeChanged)
    def tradeStated(self) -> float:
        value = self._values[self._trade_field()]
        return math.nan if value is None else value

    # -- results ---------------------------------------------------------------

    def _sizing(self):
        return None if self._result is None else self._result.solution.value

    def result(self):
        return self._result

    @Property(bool, notify=resultChanged)
    def hasResult(self) -> bool:
        return self._sizing() is not None

    @Property(bool, notify=resultChanged)
    def resultStale(self) -> bool:
        return self._result is not None and self._question() != self._result.question

    @Property(bool, notify=resultChanged)
    def canUseVehicle(self) -> bool:
        return self._sizing() is not None and not self.resultStale

    @Property(str, notify=resultChanged)
    def statusLabel(self) -> str:
        if self._result is None:
            return "Not sized"
        if self.resultStale:
            return "Stale — size again"
        return {Status.OK: "Sized", Status.OK_WITH_WARNINGS: "Sized with warnings",
                Status.NO_SOLUTION: "Refused"}[self._result.solution.status]

    @Property(str, notify=resultChanged)
    def statusTone(self) -> str:
        return {"Not sized": "neutral", "Sized": "success",
                "Refused": "error"}.get(self.statusLabel, "warning")

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        if self.resultStale:
            return "What is shown belongs to the earlier statements. Press Size."
        return self._message

    @Slot(str, result=QObject)
    def fieldModel(self, group: str):
        return self._fields.get(group)

    @Property(QObject, constant=True)
    def summaryModel(self):
        return self._summary

    @Property(QObject, constant=True)
    def checkModel(self):
        return self._checks

    @Property(QObject, constant=True)
    def budgetModel(self):
        return self._budget

    @Property(QObject, constant=True)
    def equationModel(self):
        return self._equations

    @Property(QObject, constant=True)
    def diagnosticModel(self):
        return self._diagnostics

    @Property(QObject, constant=True)
    def assumptionModel(self):
        return self._assumptions

    @Property("QVariantList", notify=resultChanged)
    def searchCurve(self):
        return [] if self._result is None else service.search_curve(self._result)

    @Property(float, notify=resultChanged)
    def targetApogee(self) -> float:
        s = self._sizing()
        return math.nan if s is None else s.inputs.mission.target_apogee

    @Property(str, notify=resultChanged)
    def idealSpeedText(self) -> str:
        s = self._sizing()
        return "" if s is None else f"{s.budget.ideal:.4g} m/s"

    # -- the search player -----------------------------------------------------

    @Property(int, notify=resultChanged)
    def frameCount(self) -> int:
        return len(self._frames)

    @Property(int, notify=frameChanged)
    def frameIndex(self) -> int:
        return self._frame

    @Slot(int)
    def setFrame(self, index: int) -> None:
        """Choose the trial shown. Reads a stored frame; computes nothing."""
        if not self._frames:
            return
        index = max(0, min(int(index), len(self._frames) - 1))
        if index != self._frame:
            self._frame = index
            self.frameChanged.emit()

    @Property("QVariantMap", notify=frameChanged)
    def frame(self):
        return self._frames[self._frame] if self._frames else {}

    @Property("QVariantList", notify=resultChanged)
    def noseProfile(self):
        return [] if self._result is None else service.nose_profile(self._result)

    @Property(float, notify=resultChanged)
    def largestLength(self) -> float:
        """The longest trial, so that every trial is drawn to one scale."""
        return max((f["length"] for f in self._frames), default=0.0)

    @Property(float, notify=resultChanged)
    def largestHalfHeight(self) -> float:
        return max((f["half"] for f in self._frames), default=0.0)
