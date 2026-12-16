"""The QObject the Fin Sizing & Flutter page binds to (AER-3).

It reads the vehicle the Vehicle Stability controller holds (duck-typed
``vehicle_source``), holds the stated flight condition and target margin,
and computes **only** from :meth:`compute`. A change of vehicle or input only
re-announces state; a result whose question has moved is reported stale.
"Apply span" hands the sized span back to the vehicle as an ordinary edit.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.vehicle import EXAMPLE_FLIGHT_CONDITIONS, vehicle_fingerprint
from rocketforge.engineering.vehicle import FlightCondition

from ..rowmodel import RowListModel
from . import fin_design_service as service

__all__ = ["FinDesignController"]

ROW_ROLES = ("key", "label", "rowValue", "unit", "note")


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


class FinDesignController(QObject):
    """Application-side facade for the Fin Sizing & Flutter page."""

    inputsChanged = Signal()
    resultChanged = Signal()

    def __init__(self, vehicle_source, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._source = vehicle_source
        self._fin_index: int | None = None
        self._mach: float | None = None
        self._altitude: float | None = None
        self._alpha_deg: float | None = None
        self._target: float | None = None
        self._seeded_for: str | None = None
        self._result: service.FinDesignResult | None = None
        self._message = ""
        self.computations = 0
        self._sizing = RowListModel(ROW_ROLES, self)
        self._flutter = RowListModel(ROW_ROLES, self)
        self._load = RowListModel(ROW_ROLES, self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._diagnostics = RowListModel(("code", "message", "tone"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        vehicle_source.resultChanged.connect(self._on_vehicle_changed)

    # -- inputs ----------------------------------------------------------------

    def _on_vehicle_changed(self) -> None:
        # Announce only. A new example brings its illustrative flight condition.
        example = self._source.example()
        if example is not None and example != self._seeded_for:
            self._seeded_for = example
            # A sized rocket (AER-7) states no flight condition: the fields start empty.
            mach, altitude, alpha = EXAMPLE_FLIGHT_CONDITIONS.get(example, (None, None, None))
            self._mach, self._altitude = mach, altitude
            self._alpha_deg = None if alpha is None else math.degrees(alpha)
            vehicle = self._source.vehicle()
            self._fin_index = len(vehicle.fin_sets) - 1 if vehicle and vehicle.fin_sets else None
        self.inputsChanged.emit()
        self.resultChanged.emit()

    def _vehicle(self):
        vehicle = self._source.vehicle()
        if vehicle is None or self._source.analysis() is None:
            return None
        return vehicle

    def _condition(self) -> FlightCondition | None:
        if None in (self._mach, self._altitude, self._alpha_deg):
            return None
        return FlightCondition(self._mach, self._altitude, math.radians(self._alpha_deg))

    def _question(self):
        vehicle = self._vehicle()
        if vehicle is None:
            return None
        return (vehicle_fingerprint(vehicle), self._fin_index, self._mach, self._altitude,
                self._alpha_deg, self._target, self._source.mach())

    def _set(self, name: str, text: str) -> None:
        ok, value = _number(text)
        if ok and getattr(self, name) != value:
            setattr(self, name, value)
            self.inputsChanged.emit()
            self.resultChanged.emit()

    @Slot(str)
    def setMach(self, text: str) -> None:
        self._set("_mach", text)

    @Slot(str)
    def setAltitude(self, text: str) -> None:
        self._set("_altitude", text)

    @Slot(str)
    def setAngleOfAttack(self, text: str) -> None:
        self._set("_alpha_deg", text)

    @Slot(str)
    def setTargetMargin(self, text: str) -> None:
        self._set("_target", text)

    @Slot(int)
    def setFinSet(self, index: int) -> None:
        vehicle = self._vehicle()
        if vehicle is not None and 0 <= index < len(vehicle.fin_sets) and index != self._fin_index:
            self._fin_index = index
            self.inputsChanged.emit()
            self.resultChanged.emit()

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

    @Property(str, notify=inputsChanged)
    def machText(self) -> str:
        return _text(self._mach)

    @Property(str, notify=inputsChanged)
    def altitudeText(self) -> str:
        return _text(self._altitude)

    @Property(str, notify=inputsChanged)
    def angleOfAttackText(self) -> str:
        return _text(self._alpha_deg)

    @Property(str, notify=inputsChanged)
    def targetMarginText(self) -> str:
        return _text(self._target)

    @Property(bool, notify=inputsChanged)
    def canCompute(self) -> bool:
        return (self._vehicle() is not None and self._fin_index is not None
                and self._condition() is not None)

    # -- computing -------------------------------------------------------------

    @Slot()
    def compute(self) -> None:
        """The only entry point that computes."""
        if not self.canCompute:
            self._message = ("Choose a vehicle on Vehicle Stability first."
                             if self._vehicle() is None else
                             "State the flight Mach number, altitude and angle of attack.")
            self.resultChanged.emit()
            return
        self._result = service.compute(self._vehicle(), self._fin_index, self._condition(),
                                       self._target, self._source.mach(), self._question())
        self.computations += 1
        self._message = ("" if self._target is not None else
                         "No target margin stated: the span is not sized.")
        r = self._result
        self._sizing.set_rows(service.sizing_rows(r))
        self._flutter.set_rows(service.flutter_rows(r))
        self._load.set_rows(service.load_rows(r))
        self._equations.set_rows(service.equations(r))
        self._diagnostics.set_rows(service.diagnostics(r))
        self.resultChanged.emit()

    @Slot()
    def applySizedSpan(self) -> None:
        """Send the sized span to the vehicle as an ordinary input edit."""
        r = self._result
        if r is None or r.sizing is None or r.sizing.value is None or self.resultStale:
            return
        self._source.setParameter(f"fin:{r.fin_index}:span", f"{r.sizing.value.sized_span:.6g}")

    # -- results ---------------------------------------------------------------

    def result(self):
        return self._result

    @Property(bool, notify=resultChanged)
    def hasResult(self) -> bool:
        return self._result is not None

    @Property(bool, notify=resultChanged)
    def resultStale(self) -> bool:
        return self._result is not None and self._question() != self._result.question

    @Property(str, notify=resultChanged)
    def statusLabel(self) -> str:
        if self._result is None:
            return "Not computed"
        if self.resultStale:
            return "Stale — compute again"
        if any(d["tone"] == "warning" for d in self._diagnostics.rows()):
            return "Computed with warnings"
        return "Computed"

    @Property(str, notify=resultChanged)
    def statusTone(self) -> str:
        label = self.statusLabel
        return {"Not computed": "neutral", "Computed": "success"}.get(label, "warning")

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        return self._message

    @Property(QObject, constant=True)
    def sizingModel(self):
        return self._sizing

    @Property(QObject, constant=True)
    def flutterModel(self):
        return self._flutter

    @Property(QObject, constant=True)
    def loadModel(self):
        return self._load

    @Property(QObject, constant=True)
    def equationModel(self):
        return self._equations

    @Property(QObject, constant=True)
    def diagnosticModel(self):
        return self._diagnostics

    @Property(QObject, constant=True)
    def assumptionModel(self):
        return self._assumptions

    def _value(self, getter, default=0.0):
        try:
            value = getter(self._result)
        except (AttributeError, TypeError):
            return default
        return default if value is None else value

    # Planform, in metres: the page draws the trapezoid from these numbers.
    @Property(float, notify=resultChanged)
    def rootChord(self) -> float:
        return self._value(lambda r: r.root_chord)

    @Property(float, notify=resultChanged)
    def tipChord(self) -> float:
        return self._value(lambda r: r.tip_chord)

    @Property(float, notify=resultChanged)
    def sweepDistance(self) -> float:
        return self._value(lambda r: r.sweep_distance)

    @Property(float, notify=resultChanged)
    def statedSpan(self) -> float:
        return self._value(lambda r: r.stated_span)

    @Property(float, notify=resultChanged)
    def bodyRadius(self) -> float:
        return self._value(lambda r: r.body_radius)

    @Property(bool, notify=resultChanged)
    def hasSizedSpan(self) -> bool:
        return self._value(lambda r: r.sizing.value, None) is not None

    @Property(float, notify=resultChanged)
    def sizedSpan(self) -> float:
        return self._value(lambda r: r.sizing.value.sized_span, self.statedSpan)

    @Property(float, notify=resultChanged)
    def flightSpeed(self) -> float:
        return self._value(lambda r: r.flutter.value.state.speed)

    @Property(float, notify=resultChanged)
    def flutterSpeed(self) -> float:
        return self._value(lambda r: r.flutter.value.flutter_speed)

    @Property(float, notify=resultChanged)
    def targetMargin(self) -> float:
        return self._value(lambda r: r.target_margin, math.nan)

    @Property(float, notify=resultChanged)
    def flightAltitude(self) -> float:
        return self._value(lambda r: r.condition.altitude)

    @Property("QVariantList", notify=resultChanged)
    def marginCurve(self):
        return [{"x": s, "y": m} for s, m in self._value(lambda r: r.margin_curve, ())]

    @Property("QVariantList", notify=resultChanged)
    def flutterSpanCurve(self):
        return [{"x": s, "y": v} for s, v in self._value(lambda r: r.flutter_span_curve, ())]

    @Property("QVariantList", notify=resultChanged)
    def flutterAltitudeCurve(self):
        return [{"x": h / 1000.0, "y": v}
                for h, v in self._value(lambda r: r.flutter_altitude_curve, ())]
