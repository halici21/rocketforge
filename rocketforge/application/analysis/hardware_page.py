"""What the hardware pages' controllers share: which object is drawn, its stated values, its meshes.

A page draws one of two objects: the one that other pages describe, or a shipped example. The
example's values are fixed; the other's are typed and start empty. The solid model is built while
the page is open, and only when its object or a value changed.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from rocketforge.engine.hardware import HardwareError

from ..rowmodel import RowListModel
from ..visualization.solids import MeshData

__all__ = ["HardwarePageController", "SolidShapes"]

ROW_ROLES = ("rowView", "rowTitle", "rowLabel", "rowText", "rowWhy")
PART_ROLES = ("partKey", "partName", "partLift", "partTone", "partText")
PIN_ROLES = ("pinView", "pinX", "pinY", "pinText", "pinDx", "pinDy")
FIELD_ROLES = ("fieldKey", "fieldGroup", "fieldLabel", "fieldUnit", "fieldStep", "fieldText")


class SolidShapes(QObject):
    """Meshes by key. An ``RFSolidGeometry`` reads them from here and again on ``changed``."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._give: Callable[[str], MeshData | None] | None = None

    def show(self, give: Callable[[str], MeshData | None] | None) -> None:
        self._give = give
        self.changed.emit()

    def mesh(self, key: str) -> MeshData | None:
        return None if self._give is None else self._give(key)


class HardwarePageController(QObject):
    """The subclass says what is drawn (:meth:`_subject`) and builds it (:meth:`_build`).

    A subclass's properties need a notify signal of its own: PySide6 6.12 crashes when QML binds
    to a property whose notify signal belongs to the base class.
    """

    changed = Signal()                   # another object, or none
    inputsChanged = Signal()

    #: Rows of (key, group, label, unit, SI per unit, step), and the example's values.
    FIELDS: tuple = ()
    EXAMPLE: Any = None
    #: What the page says when there is no object to draw.
    NOTHING = ""

    def __init__(self, own_inputs: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._example: bool | None = None                        # None: the example when there is no other
        self._own = own_inputs
        self._texts: dict[str, str] = {}                         # as typed
        self._open = False
        self._built: tuple | None = None
        self._model: Any = None
        self._message = ""
        self._shapes = SolidShapes(self)
        self._rows = RowListModel(ROW_ROLES, self)
        self._parts = RowListModel(PART_ROLES, self)
        self._pins = RowListModel(PIN_ROLES, self)
        self._fields = RowListModel(FIELD_ROLES, self)
        self._typing = QTimer(self, singleShot=True, interval=400)       # one build per pause
        self._typing.timeout.connect(self._refresh)
        self._show_fields()

    # -- for the subclass ----------------------------------------------------------

    def _described(self) -> bool:
        """Whether other pages describe an object."""
        raise NotImplementedError

    def _subject(self) -> tuple | None:
        """What identifies the object that is wanted; None when there is none."""
        raise NotImplementedError

    def _build(self) -> Any:
        """The model. :class:`HardwareError` says why there is none."""
        raise NotImplementedError

    def _with(self, inputs: Any, key: str, value: float | None) -> Any:
        """``inputs`` with ``value`` in the page's unit."""
        raise NotImplementedError

    def _shown_fields(self) -> tuple:
        return self.FIELDS

    # -- which object ----------------------------------------------------------------

    @Property(bool, notify=changed)
    def exampleShown(self) -> bool:
        return not self._described() if self._example is None else self._example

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

    def _inputs(self) -> Any:
        return self.EXAMPLE if self.exampleShown else self._own

    def _source_changed(self) -> None:
        self._show_fields()
        self._refresh()

    def _refresh(self) -> None:
        """Builds the object if the page is open and it is not the one already built."""
        if not self._open:
            return
        subject = self._subject()
        wanted = (subject, self._inputs(), self.exampleShown)
        if wanted != self._built:
            self._built = wanted
            self._model, self._message = None, ""
            if subject is not None:
                try:
                    self._model = self._build()
                except HardwareError as error:
                    self._message = str(error)
            self._show_model()
        self.changed.emit()

    def _show_model(self) -> None:
        model = self._model
        self._shapes.show(None if model is None else model.shape)
        self._rows.set_rows([] if model is None else model.tables())
        self._parts.set_rows([] if model is None else model.parts())
        self._pins.set_rows([] if model is None else model.pins())

    def model(self) -> Any:
        return self._model

    # -- what the page shows -----------------------------------------------------------

    @Property(bool, notify=changed)
    def hasModel(self) -> bool:
        return self._model is not None

    @Property(str, notify=changed)
    def message(self) -> str:
        """Why there is nothing to draw; "" when there is something."""
        return "" if self._model is not None else self._message or self.NOTHING

    @Property(str, notify=changed)
    def title(self) -> str:
        return "" if self._model is None else self._model.title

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

    @Property("QVariantMap", notify=changed)
    def curves(self) -> dict:
        return {} if self._model is None else self._model.curves()

    @Property("QVariantMap", notify=changed)
    def places(self) -> dict:
        """Heights and sizes that aim the camera, in scene units."""
        return {} if self._model is None else self._model.places()

    # -- the stated values ---------------------------------------------------------------

    @Property(QObject, constant=True)
    def fields(self):
        return self._fields

    @Property(str, notify=inputsChanged)
    def missing(self) -> str:
        """Which stated values the object still waits for."""
        inputs = self._inputs()
        waits = [f[2] for f in self._shown_fields() if getattr(inputs, f[0]) is None]
        if len(waits) > 3:
            return f"{len(waits)} values are not stated. The solid model is drawn when all are."
        return "Not stated: " + ", ".join(waits) + "." if waits else ""

    @Property(bool, notify=inputsChanged)
    def inputsEditable(self) -> bool:
        return not self.exampleShown

    def _show_fields(self) -> None:
        inputs, rows, group = self._inputs(), [], None
        for key, title, label, unit, per, step in self._shown_fields():
            value = getattr(inputs, key)
            text = "" if value is None else f"{value / per:.6g}"
            rows.append({"fieldKey": key, "fieldGroup": title if title != group else "", "fieldLabel": label,
                         "fieldUnit": unit, "fieldStep": step,
                         "fieldText": self._texts.get(key, text) if not self.exampleShown else text})
            group = title
        self._fields.set_rows(rows)
        self.inputsChanged.emit()

    @Slot(str, str)
    def setInput(self, key: str, text: str) -> None:
        """A field of the described object. The example's values are fixed."""
        if self.exampleShown or key not in {f[0] for f in self.FIELDS}:
            return
        text = text.strip()
        try:
            value = float(text) if text else None
        except ValueError:
            value = math.nan
        if value is not None and not math.isfinite(value):
            value = None                                         # a number that is not finished yet
        self._texts[key] = text
        self._own = self._with(self._own, key, value)
        self._show_fields()
        self._typing.start()

    @Slot()
    def copyExampleValues(self) -> None:
        """Starts the described object from the example's values. They are illustrative."""
        self._own, self._texts = self.EXAMPLE, {}
        self._show_fields()
        self._refresh()
