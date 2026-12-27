"""The QObject behind the Engine Hardware page (HW-1).

It draws one of two engines: the recorded engine concept, or the shipped example. It reads the
record from :class:`EngineConceptController` and never writes one. The gas field is worked out the
first time the gas view asks for it.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.hardware import HardwareError, HardwareInputs

from . import engine_hardware_service as service
from .hardware_page import HardwarePageController

__all__ = ["EngineHardwareController"]


class EngineHardwareController(HardwarePageController):
    engineChanged = Signal()
    gasChanged = Signal()

    FIELDS = tuple((key, "", *rest) for key, *rest in service.FIELD_DISPLAY)
    EXAMPLE = service.EXAMPLE_INPUTS
    NOTHING = ("No engine concept is recorded. Open the Engine Concept page and press Record concept, "
               "or look at the example engine.")

    def __init__(self, concept_source, parent: QObject | None = None) -> None:
        self._source = concept_source
        super().__init__(HardwareInputs(), parent)
        self.changed.connect(self.engineChanged)
        concept_source.resultChanged.connect(self._source_changed)

    def _described(self) -> bool:
        return self._source.result() is not None

    def _record(self):
        return service.example_record() if self.exampleShown else self._source.result()

    def _subject(self) -> tuple | None:
        record = self._record()
        return None if record is None else (record.fingerprint,)

    def _build(self) -> service.EngineModel:
        return service.build_engine(self._record(), self._inputs())

    def _with(self, inputs, key, value):
        return service.with_field(inputs, key, value)

    def _show_model(self) -> None:
        super()._show_model()
        self.gasChanged.emit()

    def engine_of(self, fingerprint: str) -> service.EngineModel | None:
        """The recorded engine with that fingerprint and this page's own values, for the vehicle
        that carries it. :class:`HardwareError` says why there is none."""
        record = self._source.result()
        if record is None or record.fingerprint != fingerprint:
            raise HardwareError("The vehicle's engine is not the one that is recorded in this session.")
        return service.build_engine(record, self._own)

    # -- what the page shows -------------------------------------------------------

    @Property(bool, notify=engineChanged)
    def hasRecord(self) -> bool:
        return self._described()

    @Property("QStringList", notify=engineChanged)
    def notes(self) -> list[str]:
        return [] if self._model is None else list(self._model.spec.notes)

    @Property(bool, notify=engineChanged)
    def stale(self) -> bool:
        return not self.exampleShown and bool(self._source.resultStale)

    @Property(bool, notify=engineChanged)
    def cooled(self) -> bool:
        return self._model is not None and self._model.channel is not None

    @Property("QVariantMap", notify=gasChanged)
    def scales(self) -> dict:
        return {} if self._model is None else self._model.scales()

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

    @Property(float, notify=engineChanged)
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
