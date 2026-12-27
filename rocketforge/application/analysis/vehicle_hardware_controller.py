"""The QObject behind the Vehicle Hardware page (HW-2).

It draws one of two vehicles: the one in use on Vehicle Stability, or the shipped example, which is
built around Engine Hardware's example engine. It reads the vehicle and never changes it.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.hardware import HardwareError
from rocketforge.engine.vehicle import vehicle_fingerprint
from rocketforge.engine.vehicle_hardware import LIQUID_FIELDS, VehicleHardwareInputs

from ..rowmodel import RowListModel
from . import engine_hardware_service as engines
from . import vehicle_hardware_service as service
from .hardware_page import PART_ROLES, HardwarePageController, SolidShapes

__all__ = ["VehicleHardwareController"]


class VehicleHardwareController(HardwarePageController):
    vehicleChanged = Signal()
    burnChanged = Signal()

    FIELDS = service.FIELD_DISPLAY
    EXAMPLE = service.EXAMPLE_INPUTS
    NOTHING = ("No vehicle is in use. Choose one on the Vehicle Stability page, or look at the example "
               "vehicle.")

    def __init__(self, vehicle_source, engine_source, parent: QObject | None = None) -> None:
        self._source, self._engines = vehicle_source, engine_source
        self._liquid = True
        self._time = 0.0
        self._state: dict = {}
        self._example_engine: engines.EngineModel | None = None
        super().__init__(VehicleHardwareInputs(), parent)
        self.changed.connect(self.vehicleChanged)
        self.inputsChanged.connect(self.vehicleChanged)
        self._engine_parts = RowListModel(PART_ROLES, self)
        self._liquids = SolidShapes(self)
        vehicle_source.resultChanged.connect(self._source_changed)

    # -- which vehicle -----------------------------------------------------------------

    def _described(self) -> bool:
        return self._source.vehicle() is not None

    def _vehicle(self):
        return service.example_vehicle() if self.exampleShown else self._source.vehicle()

    def _is_liquid(self) -> bool:
        return self.exampleShown or self._liquid

    def _shown_fields(self) -> tuple:
        skip = ("propellant_density",) if self._is_liquid() else LIQUID_FIELDS
        return tuple(f for f in self.FIELDS if f[0] not in skip)

    def _subject(self) -> tuple | None:
        vehicle = self._vehicle()
        return None if vehicle is None else (vehicle_fingerprint(vehicle), self._is_liquid(), self._carried())

    def _carried(self) -> str:
        """The fingerprint of the engine concept that drives the vehicle, or ""."""
        if self.exampleShown:
            return ""
        motor = self._source.concept_motor()
        return "" if motor is None else motor.carried.fingerprint

    def _engine(self) -> tuple[engines.EngineModel | None, str]:
        if self.exampleShown:
            if self._example_engine is None:
                self._example_engine = engines.build_engine(engines.example_record(), engines.EXAMPLE_INPUTS)
            return self._example_engine, ""
        if not self._carried():
            return None, ("No engine is drawn: the vehicle's motor is a thrust curve, not an engine concept.")
        try:
            return self._engines.engine_of(self._carried()), ""
        except HardwareError as error:
            return None, f"No engine is drawn. {error}"

    def _build(self) -> service.VehicleModel:
        engine, note = self._engine()
        return service.build_vehicle(self._vehicle(), self._inputs(), liquid=self._is_liquid(),
                                     engine=engine, engine_note=note)

    def _with(self, inputs, key, value):
        return service.with_field(inputs, key, value)

    def _show_model(self) -> None:
        super()._show_model()
        self._engine_parts.set_rows([] if self._model is None else self._model.engine_parts())
        self._time = 0.0
        self._show_burn()

    @Property(bool, notify=vehicleChanged)
    def liquid(self) -> bool:
        """Two liquid tanks, or one solid propellant."""
        return self._is_liquid()

    @Slot(bool)
    def setLiquid(self, liquid: bool) -> None:
        if not self.exampleShown and bool(liquid) != self._liquid:
            self._liquid = bool(liquid)
            self._source_changed()

    # -- what the page shows -----------------------------------------------------------

    @Property(QObject, constant=True)
    def engineParts(self):
        return self._engine_parts

    @Property("QStringList", notify=vehicleChanged)
    def notes(self) -> list[str]:
        if self._model is None:
            return []
        return [*self._model.hardware.notes, *([self._model.engine_note] if self._model.engine_note else [])]

    @Property(bool, notify=vehicleChanged)
    def hasEngine(self) -> bool:
        return self._model is not None and self._model.engine is not None

    @Property("QVariantMap", notify=vehicleChanged)
    def scales(self) -> dict:
        return {} if self._model is None else self._model.scales()

    @Slot(float, result="QVariantMap")
    def readLoads(self, y: float) -> dict:
        along, words = (-1.0, "") if self._model is None else self._model.read_loads(y)
        return {"along": along, "text": words}

    # -- the burn --------------------------------------------------------------------------

    def _show_burn(self) -> None:
        model = self._model
        self._state = {} if model is None else model.at_time(self._time)
        share = self._state.get("share", 0.0)
        self._liquids.show(None if model is None else lambda key: model.liquid(key, share))
        self.burnChanged.emit()

    @Property(QObject, constant=True)
    def liquids(self):
        return self._liquids

    @Property(float, notify=vehicleChanged)
    def burnTime(self) -> float:
        return 0.0 if self._model is None else self._model.burn

    @Property(float, notify=burnChanged)
    def time(self) -> float:
        return self._time

    @Slot(float)
    def setTime(self, time: float) -> None:
        if self._model is None:
            return
        time = min(max(float(time), 0.0), self._model.burn)
        if time != self._time:
            self._time = time
            self._show_burn()

    @Property("QVariantMap", notify=burnChanged)
    def burn(self) -> dict:
        """Mass, centre of gravity and margin at the shown time, and their places in the scene."""
        model, s = self._model, self._state
        if model is None or not s:
            return {}
        return {"share": s["share"], "massText": f"{s['mass']:.4g} kg", "cgText": f"{s['cg']:.2f} m",
                "cpText": f"{model.x_cp:.2f} m", "marginText": f"{s['margin']:.2f} calibers",
                "cg": float(model.solids.y(s["cg"])), "cp": float(model.solids.y(model.x_cp)),
                "timeText": f"{self._time:.1f} s"}
