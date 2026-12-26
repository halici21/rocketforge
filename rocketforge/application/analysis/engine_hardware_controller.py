"""The QObject behind the Engine Hardware page (HW-1).

It draws one of two engines: the recorded engine concept, or the shipped example. It reads the
record from :class:`EngineConceptController` and never writes one. The solid model is built while
the page is open and only when its engine or a stated value changed; a view or a pick builds
nothing. The gas field is worked out the first time the gas view asks for it.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from rocketforge.engine.hardware import HardwareError, HardwareInputs

from ..rowmodel import RowListModel
from ..visualization.solids import MeshData
from . import engine_hardware_service as service

__all__ = ["EngineHardwareController", "EngineShapes"]

ROW_ROLES = ("rowView", "rowTitle", "rowLabel", "rowText", "rowWhy")
PART_ROLES = ("partKey", "partName", "partLift", "partTone", "partText")
PIN_ROLES = ("pinView", "pinX", "pinY", "pinText", "pinDx", "pinDy")
FIELD_ROLES = ("fieldKey", "fieldLabel", "fieldUnit", "fieldStep", "fieldText")


class EngineShapes(QObject):
    """The meshes of the engine on the page, by key. A geometry item reads them from here."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._model: service.EngineModel | None = None

    def show(self, model: service.EngineModel | None) -> None:
        self._model = model
        self.changed.emit()

    def mesh(self, key: str) -> MeshData | None:
        return None if self._model is None else self._model.shape(key)


class EngineHardwareController(QObject):
    changed = Signal()                   # another engine, or none
    inputsChanged = Signal()
    gasChanged = Signal()

    def __init__(self, concept_source, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._source = concept_source
        self._example: bool | None = None                        # None: the record when there is one
        self._own = HardwareInputs()
        self._texts: dict[str, str] = {}                         # as typed
        self._open = False
        self._built: tuple | None = None
        self._model: service.EngineModel | None = None
        self._message = ""
        self._shapes = EngineShapes(self)
        self._rows = RowListModel(ROW_ROLES, self)
        self._parts = RowListModel(PART_ROLES, self)
        self._pins = RowListModel(PIN_ROLES, self)
        self._fields = RowListModel(FIELD_ROLES, self)
        self._typing = QTimer(self, singleShot=True, interval=400)       # one build per pause
        self._typing.timeout.connect(self._refresh)
        self._show_fields()
        concept_source.resultChanged.connect(self._refresh)

    # -- which engine ------------------------------------------------------------

    @Property(bool, notify=changed)
    def exampleShown(self) -> bool:
        return self._source.result() is None if self._example is None else self._example

    @Slot(bool)
    def showExample(self, shown: bool) -> None:
        self._example = bool(shown)
        self._show_fields()
        self._refresh()

    @Slot()
    def open(self) -> None:
        self._open = True
        self._refresh()

    @Slot()
    def close(self) -> None:
        self._open = False

    def _inputs(self) -> HardwareInputs:
        return service.EXAMPLE_INPUTS if self.exampleShown else self._own

    def _refresh(self) -> None:
        """Builds the engine if the page is open and it is not the one already built."""
        if not self._open:
            return
        record = service.example_record() if self.exampleShown else self._source.result()
        wanted = (None if record is None else record.fingerprint, self._inputs(), self.exampleShown)
        if wanted == self._built:
            self.changed.emit()
            return
        self._built = wanted
        self._model, self._message = None, ""
        if record is not None:
            try:
                self._model = service.build_engine(record, self._inputs())
            except HardwareError as error:
                self._message = str(error)
        self._shapes.show(self._model)
        self._publish()
        self.changed.emit()
        self.gasChanged.emit()

    def _publish(self) -> None:
        model = self._model
        self._rows.set_rows([] if model is None else model.tables())
        self._parts.set_rows([] if model is None else model.parts())
        self._pins.set_rows([] if model is None else model.pins())

    def model(self) -> service.EngineModel | None:
        return self._model

    # -- what the page shows -------------------------------------------------------

    @Property(bool, notify=changed)
    def hasModel(self) -> bool:
        return self._model is not None

    @Property(bool, notify=changed)
    def hasRecord(self) -> bool:
        return self._source.result() is not None

    @Property(str, notify=changed)
    def message(self) -> str:
        """Why there is no engine to draw; "" when there is one."""
        if self._model is not None:
            return ""
        return self._message or ("No engine concept is recorded. Open the Engine Concept page and press "
                                 "Record concept, or look at the example engine.")

    @Property(str, notify=changed)
    def title(self) -> str:
        return "" if self._model is None else self._model.title

    @Property("QStringList", notify=changed)
    def notes(self) -> list[str]:
        return [] if self._model is None else list(self._model.spec.notes)

    @Property(str, notify=inputsChanged)
    def missing(self) -> str:
        """Which stated values the engine still waits for."""
        inputs = self._inputs()
        waits = [f[1] for f in service.FIELD_DISPLAY if getattr(inputs, f[0]) is None]
        if len(waits) > 3:
            return f"{len(waits)} values are not stated. The engine is drawn when all are."
        return "Not stated: " + ", ".join(waits) + "." if waits else ""

    @Property(bool, notify=changed)
    def stale(self) -> bool:
        return not self.exampleShown and bool(self._source.resultStale)

    @Property(bool, notify=changed)
    def cooled(self) -> bool:
        return self._model is not None and self._model.channel is not None

    @Property(QObject, constant=True)
    def shapes(self):
        return self._shapes

    @Property(QObject, constant=True)
    def rows(self):
        return self._rows

    @Property(QObject, constant=True)
    def parts(self):
        return self._parts

    @Property(QObject, constant=True)
    def pins(self):
        return self._pins

    @Property("QVariantMap", notify=gasChanged)
    def scales(self) -> dict:
        return {} if self._model is None else self._model.scales()

    @Property("QVariantMap", notify=changed)
    def curves(self) -> dict:
        return {} if self._model is None else self._model.curves()

    @Property("QVariantMap", notify=changed)
    def places(self) -> dict:
        """Heights and sizes that aim the camera, in scene units."""
        return {} if self._model is None else self._model.places()

    # -- the gas, on demand ----------------------------------------------------------

    @Slot()
    def needGas(self) -> None:
        if self._model is None or self._model.has_gas:
            return
        try:
            self._model.gas_shapes                               # noqa: B018 - worked out once, then kept
        except HardwareError as error:
            self._model.gas_refusal = str(error)
        self._pins.set_rows(self._model.pins())
        self.gasChanged.emit()

    @Property(bool, notify=gasChanged)
    def gasReady(self) -> bool:
        return self._model is not None and self._model.has_gas

    @Property(str, notify=gasChanged)
    def gasNote(self) -> str:
        if self._model is None:
            return ""
        return self._model.gas.note if self._model.has_gas else self._model.gas_refusal

    @Property(float, notify=gasChanged)
    def gasPeriod(self) -> float:
        """Seconds of the gas's travel between two marks."""
        return self._model.solids.gas_period if self.gasReady else 1.0

    @Property(float, notify=changed)
    def coolantPeriod(self) -> float:
        return 1.0 if self._model is None else self._model.solids.coolant_period

    # -- readings ----------------------------------------------------------------------

    @Slot(float, float, result=str)
    def readGas(self, x: float, y: float) -> str:
        return self._model.read_gas(x, y) if self.gasReady else ""

    @Slot(float, result="QVariantMap")
    def readChannel(self, y: float) -> dict:
        along, words = (-1.0, "") if self._model is None else self._model.read_channel(y)
        return {"along": along, "text": words}

    # -- the stated values ---------------------------------------------------------------

    @Property(QObject, constant=True)
    def fields(self):
        return self._fields

    def _show_fields(self) -> None:
        inputs, rows = self._inputs(), []
        for key, label, unit, per, step in service.FIELD_DISPLAY:
            value = getattr(inputs, key)
            text = "" if value is None else f"{value / per:.6g}"
            rows.append({"fieldKey": key, "fieldLabel": label, "fieldUnit": unit, "fieldStep": step,
                         "fieldText": self._texts.get(key, text) if not self.exampleShown else text})
        self._fields.set_rows(rows)
        self.inputsChanged.emit()

    @Slot(str, str)
    def setInput(self, key: str, text: str) -> None:
        """A field of the recorded engine. The example's values are fixed."""
        if self.exampleShown or key not in {f[0] for f in service.FIELD_DISPLAY}:
            return
        text = text.strip()
        try:
            value = float(text) if text else None
        except ValueError:
            value = math.nan
        if value is not None and not math.isfinite(value):
            value = None                                         # a number that is not finished yet
        self._texts[key] = text
        self._own = service.with_field(self._own, key, value)
        self._show_fields()
        self._typing.start()

    @Slot()
    def copyExampleValues(self) -> None:
        """Starts the recorded engine from the example's values. They are illustrative."""
        self._own, self._texts = service.EXAMPLE_INPUTS, {}
        self._show_fields()
        self._refresh()

    @Property(bool, notify=inputsChanged)
    def inputsEditable(self) -> bool:
        return not self.exampleShown
