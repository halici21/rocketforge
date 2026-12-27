"""The QObject behind the Tank Hardware page (HW-3).

It draws one of two pairs of tanks: the ones that Tank Geometry and Tank Pressurization computed, or
the shipped example's, which feed Engine Hardware's example engine. It reads those results and never
changes them.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.tank_hardware import BOTTLE_FIELDS, TankHardwareInputs, duties_of_records

from ..rowmodel import RowListModel
from . import tank_hardware_service as service
from .hardware_page import ROW_ROLES, HardwarePageController, SolidShapes

__all__ = ["TankHardwareController"]


class TankHardwareController(HardwarePageController):
    tanksChanged = Signal()
    expulsionChanged = Signal()

    FIELDS = service.FIELD_DISPLAY
    EXAMPLE = service.EXAMPLE_INPUTS
    NOTHING = ("No tanks with a pressure are computed. Compute Tank Geometry, Propellant Management and Tank "
               "Pressurization, or look at the example.")

    def __init__(self, inventory_source, tank_source, gas_source, parent: QObject | None = None) -> None:
        self._sources = (inventory_source, tank_source, gas_source)
        self._share = 0.0
        super().__init__(TankHardwareInputs(), parent)
        self.changed.connect(self.tanksChanged)
        self.inputsChanged.connect(self.tanksChanged)
        self._moving = SolidShapes(self)
        self._now = RowListModel(ROW_ROLES, self)
        for source in self._sources:
            source.resultChanged.connect(self._source_changed)

    # -- which tanks -------------------------------------------------------------------

    def _records(self) -> tuple | None:
        """The chain's three results when they are current and none was refused."""
        results = tuple(source.result() for source in self._sources)
        if any(r is None or not r.ok for r in results) or any(source.property("resultStale") for source in self._sources):
            return None
        return results

    def _described(self) -> bool:
        return self._records() is not None

    def _bottled(self) -> bool:
        if self.exampleShown:
            return True
        records = self._records()
        return records is None or any(records[2].definition.branch(o.branch).mode.value != "blowdown"
                                      for o in (records[2].oxidiser, records[2].fuel))

    def _shown_fields(self) -> tuple:
        return self.FIELDS if self._bottled() else tuple(f for f in self.FIELDS if f[0] not in BOTTLE_FIELDS)

    def _subject(self) -> tuple | None:
        if self.exampleShown:
            return ("example",)
        records = self._records()
        return None if records is None else tuple(r.definition.fingerprint for r in records)

    def _build(self) -> service.TankModel:
        if self.exampleShown:
            return service.build_tanks(service.example_duties(), self._inputs(), "tanks for the 20 kN engine")
        records = self._records()
        return service.build_tanks(duties_of_records(*records), self._inputs(), records[2].definition.basis.pair_label)

    def _with(self, inputs, key, value):
        return service.with_field(inputs, key, value)

    def _show_model(self) -> None:
        super()._show_model()
        self._share = 0.0
        self._show_share()

    # -- what the page shows -----------------------------------------------------------

    @Property("QStringList", notify=tanksChanged)
    def notes(self) -> list[str]:
        return [] if self._model is None else list(self._model.hardware.notes)

    @Property("QVariantMap", notify=tanksChanged)
    def scales(self) -> dict:
        return {} if self._model is None else self._model.scales()

    # -- the expulsion --------------------------------------------------------------------

    def _show_share(self) -> None:
        model, share = self._model, self._share
        self._moving.show(None if model is None else lambda key: model.moving(key, share))
        self._now.set_rows([] if model is None else model.now(share))
        self.expulsionChanged.emit()

    @Property(QObject, constant=True)
    def moving(self):
        """The liquids and the coloured walls."""
        return self._moving

    @Property(QObject, constant=True)
    def now(self):
        return self._now

    @Property(float, notify=expulsionChanged)
    def share(self) -> float:
        """Of the liquid that is to be expelled, how much is out: 0 to 1."""
        return self._share

    @Slot(float)
    def setShare(self, share: float) -> None:
        share = min(max(float(share), 0.0), 1.0)
        if self._model is not None and share != self._share:
            self._share = share
            self._show_share()

    @Slot(float, float, result=str)
    def readStress(self, x: float, y: float) -> str:
        return "" if self._model is None else self._model.read_stress(x, y, self._share)
