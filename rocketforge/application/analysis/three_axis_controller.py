"""The QObject the Three-Axis Control page binds to (AER-9).

It reads the launch of Flight Simulation, the turn and schedule limit stated on
Controlled Flight, and the fresh results of Control Surfaces and Pitch Control,
all duck-typed. The page itself states the side wind, the fin misalignment, the
roll inertia and the roll gains. :meth:`run` flies the four modes, one per
event-loop turn on a zero-interval timer; the player reads stored frames.
"""

from __future__ import annotations

import dataclasses
import math

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from rocketforge.engine.vehicle import EXAMPLE_THREE_AXIS
from rocketforge.engineering.vehicle import (
    PidGains,
    ThreeAxisInputs,
    check_three_axis,
    roll_loop,
    roll_refusal,
)
from rocketforge.engineering.vehicle.three_axis import AIRFRAME, LAWS, MODES, THREE_AXIS

from ..rowmodel import RowListModel
from . import three_axis_service as service

__all__ = ["ThreeAxisController"]

ROW_ROLES = ("key", "label", "rowValue", "unit", "note")
COMPARISON_ROLES = ("runKey", "runLabel", "outcome", "tone", "apogee", "drift", "maxError",
                    "burnoutError", "rollRate", "qAlpha", "peakDeflection", "limited")
MARKER_ROLES = ("runKey", "mx", "mz", "nx", "ny", "thrusting")

# Inputs as the page states them (degrees in the application layer only).
FIELDS = ("wind_from_deg", "cant_deg", "roll_inertia", "roll_kp", "roll_ki", "roll_kd",
          "roll_limit_deg")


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


class ThreeAxisController(QObject):
    """Application-side facade for the Three-Axis Control page."""

    inputsChanged = Signal()
    progressChanged = Signal()
    resultChanged = Signal()
    selectionChanged = Signal()
    frameChanged = Signal()

    def __init__(self, vehicle_source, flight_source, control_source, pitch_source,
                 autopilot_source, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._vehicle_source = vehicle_source
        self._flight = flight_source
        self._control = control_source
        self._pitch = pitch_source
        self._autopilot = autopilot_source
        self._values: dict[str, float | None] = dict.fromkeys(FIELDS)
        self._law = LAWS[1]
        self._seeded_for: str | None = None
        self._case: service.AxisCase | None = None
        self._loop: service.DesignLoop | None = None
        self._views: list[service.AxisView] = []
        self._selected = THREE_AXIS
        self._steps = None
        self._busy = False
        self._cancelled = False
        self._refused = ""
        self._message = ""
        self._frame = 0
        self.started = 0             # tests: how many times the flights were started
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._advance)
        self._comparison = RowListModel(COMPARISON_ROLES, self)
        self._rows = RowListModel(ROW_ROLES, self)
        self._diagnostics = RowListModel(("code", "message", "tone"), self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        self._markers = RowListModel(MARKER_ROLES, self)
        self._curves = {k: [] for k in service.CURVE_KEYS}
        self._guides: list[dict] = []
        self._trajectory: dict = {}
        self._drawing: dict = {}
        vehicle_source.resultChanged.connect(self._on_vehicle_changed)
        for source in (flight_source, autopilot_source):
            source.inputsChanged.connect(self._announce)
        for source in (control_source, pitch_source):
            source.resultChanged.connect(self._announce)

    # -- upstream --------------------------------------------------------------

    def _on_vehicle_changed(self) -> None:
        example = self._vehicle_source.example()
        if example is not None and example != self._seeded_for:
            self._seeded_for = example
            e = EXAMPLE_THREE_AXIS.get(example)
            # A sized rocket (AER-7) states no disturbance and no roll gains.
            self._values = dict.fromkeys(FIELDS)
            if e is not None:
                roll = e["roll"] or (None, None, None)
                limit = e["roll_limit"]
                self._law = e["law"]
                self._values |= {
                    "wind_from_deg": math.degrees(e["wind_from"]),
                    "cant_deg": math.degrees(e["cant"]), "roll_inertia": e["roll_inertia"],
                    "roll_kp": roll[0], "roll_ki": roll[1], "roll_kd": roll[2],
                    "roll_limit_deg": None if limit is None else math.degrees(limit)}
        self._announce()

    def _announce(self) -> None:
        self.inputsChanged.emit()
        self.progressChanged.emit()
        self.resultChanged.emit()

    @staticmethod
    def _fresh(source):
        """The upstream result when it exists, is solved and is not stale; else None."""
        r = source.result()
        return None if r is None or r.solution.value is None or source.resultStale else r

    def _has_vehicle(self) -> bool:
        return (self._vehicle_source.vehicle() is not None
                and self._vehicle_source.analysis() is not None)

    def _missing(self) -> list[str]:
        out = []
        if self._fresh(self._control) is None:
            out.append("Control Surfaces")
        if self._fresh(self._pitch) is None:
            out.append("Pitch Control")
        return out

    @Property(bool, notify=inputsChanged)
    def hasVehicle(self) -> bool:
        return self._has_vehicle()

    @Property(bool, notify=inputsChanged)
    def ready(self) -> bool:
        return self._has_vehicle() and self.upstreamMessage == ""

    @Property(str, notify=inputsChanged)
    def upstreamMessage(self) -> str:
        if not self._has_vehicle():
            return "Choose a vehicle on Vehicle Stability first."
        if self._flight.stated_case() is None:
            return ("Flight Simulation does not state a complete launch. "
                    + (self._flight.upstreamMessage or self._flight.inputHint))
        if self._autopilot.stated_autopilot() is None:
            return ("Controlled Flight does not state the turn and the largest schedule factor. "
                    "This page flies the same attitude command.")
        missing = self._missing()
        if missing:
            return ("This page flies the controllers of Pitch Control with the actuator of Control "
                    f"Surfaces. Not computed, or stale: {' and '.join(missing)}.")
        return ""

    @Property(str, notify=inputsChanged)
    def upstreamPage(self) -> str:
        """The navigation key of the page that has to be visited next."""
        if not self._has_vehicle():
            return "vehiclestability"
        if self._flight.stated_case() is None:
            return "flightsimulation"
        if self._autopilot.stated_autopilot() is None:
            return "controlledflight"
        missing = self._missing()
        return "controlsurface" if "Control Surfaces" in missing else \
            "pitchcontrol" if missing else ""

    @Property(bool, notify=inputsChanged)
    def canComputeUpstream(self) -> bool:
        """The missing results can be computed from what their pages already state."""
        if (not self._has_vehicle() or self._flight.stated_case() is None
                or self._autopilot.stated_autopilot() is None or not self._missing()):
            return False
        return self._fresh(self._control) is not None or self._control.canCompute

    @Slot()
    def computeUpstream(self) -> None:
        """Press Compute on the upstream pages whose result is missing or stale."""
        if not self.canComputeUpstream:
            return
        if self._fresh(self._control) is None:
            self._control.compute()
        if self._fresh(self._control) is not None and self._fresh(self._pitch) is None:
            self._pitch.compute()
        self._message = self.upstreamMessage and (
            "An upstream page refused its inputs; open it to see why.")
        self._announce()

    # -- inputs ----------------------------------------------------------------

    def _refusal(self):
        """Why roll cannot be controlled on this vehicle, or None."""
        return roll_refusal(self._vehicle_source.vehicle(),
                            self._control.result().solution.value,
                            self._pitch.result().solution.value.model.effector)

    def _stated(self):
        """``(vehicle, inputs, control, pitch, axes)`` from everything stated, or None."""
        v = self._values
        if not self.ready or v["wind_from_deg"] is None or v["cant_deg"] is None:
            return None
        launch = self._flight.stated_case()
        fins = launch.vehicle.fin_sets
        aft = max(range(len(fins)), key=lambda i: fins[i].root_leading_edge, default=None)
        inputs = dataclasses.replace(
            launch.inputs, launch_azimuth=0.0, wind_from=math.radians(v["wind_from_deg"]),
            fin_cant=tuple(math.radians(v["cant_deg"]) if i == aft else 0.0
                           for i in range(len(fins))),
            roll_inertia=v["roll_inertia"])
        gains, limit = None, None
        if self._refusal() is None:
            if v["roll_kp"] is not None:
                gains = PidGains(v["roll_kp"], v["roll_ki"] or 0.0, v["roll_kd"] or 0.0)
            if v["roll_limit_deg"] is not None:
                limit = math.radians(v["roll_limit_deg"])
        return (launch.vehicle, inputs, self._control.result().solution.value,
                self._pitch.result().solution.value,
                ThreeAxisInputs(self._autopilot.stated_autopilot(), self._law, gains, limit))

    def _question(self):
        """What a flight depends on; the model toggle of Flight Simulation is not part of it."""
        stated = self._stated()
        if stated is None:
            return None
        vehicle, inputs, _, _, axes = stated
        return vehicle, inputs, self._pitch.result().question, axes

    @Slot(str, str)
    def setInput(self, key: str, text: str) -> None:
        if key not in self._values:
            return
        ok, value = _number(text)
        if ok and self._values[key] != value:
            self._values[key] = value
            self._message = ""
            self._announce()

    @Property("QVariantMap", notify=inputsChanged)
    def inputValues(self):
        return {k: _text(v) for k, v in self._values.items()}

    @Property(int, notify=inputsChanged)
    def lawIndex(self) -> int:
        return LAWS.index(self._law)

    @Property("QStringList", constant=True)
    def lawLabels(self):
        return [service.LAW_LABELS[k] for k in LAWS]

    @Slot(int)
    def setLaw(self, index: int) -> None:
        if 0 <= index < len(LAWS) and LAWS[index] != self._law:
            self._law = LAWS[index]
            self._announce()

    @Property(str, notify=inputsChanged)
    def rollRefusal(self) -> str:
        """Why the roll fields are not asked for; empty when roll can be controlled."""
        if not self.ready:
            return ""
        refusal = self._refusal()
        return "" if refusal is None else refusal.message

    @Property(str, notify=inputsChanged)
    def rollHint(self) -> str:
        """The stated roll loop at the design point, beside its gains."""
        stated = self._stated()
        if stated is None or self.rollRefusal or self.inputHint:
            return ""
        vehicle, inputs, control, pitch, axes = stated
        loop = roll_loop(vehicle, inputs, control, pitch, axes.roll)
        if loop is None or loop.growth is None:
            return ""
        if loop.growth > 0.0:
            return "Roll loop at the design point: unstable with these gains."
        return f"Roll loop at the design point: {service.roll_mode(loop)}."

    @Property(str, notify=inputsChanged)
    def inputHint(self) -> str:
        if not self.ready:
            return ""
        stated = self._stated()
        if stated is None:
            return ("State the wind direction relative to the launch (90° is from the right) and "
                    "the fin misalignment (0° for none).")
        return " ".join(e.message for e in check_three_axis(*stated))

    @Property(str, notify=inputsChanged)
    def effectorLabel(self) -> str:
        r = self._fresh(self._pitch)
        if r is None:
            return ""
        return "fins" if r.solution.value.model.effector == "fins" else "thrust vector"

    @Property(bool, notify=progressChanged)
    def canRun(self) -> bool:
        return (not self._busy and self.ready and self._stated() is not None
                and self.inputHint == "")

    # -- flying ----------------------------------------------------------------

    @Slot()
    def run(self) -> None:
        """The only entry point that flies."""
        if not self.canRun:
            self._message = self.upstreamMessage or self.inputHint
            self.resultChanged.emit()
            return
        vehicle, inputs, _, _, axes = self._stated()
        self.started += 1
        self._case = service.AxisCase(self._question(), vehicle, inputs, self._control.result(),
                                      self._pitch.result(), axes)
        self._views, self._frame = [], 0
        self._loop = service.design_loop(self._case)
        self._steps = service.fly(self._case)
        self._busy, self._cancelled, self._message, self._refused = True, False, "", ""
        self._drawing = service.drawing(self._case)
        self._publish()
        self.inputsChanged.emit()
        self._timer.start()

    def _advance(self) -> None:
        """One flight, then back to the event loop."""
        try:
            self._views.append(next(self._steps))
        except StopIteration:
            self._finish()
            return
        except ValueError as refused:
            self._refused = str(refused)
            self._finish()
            return
        if len(self._views) == len(MODES):
            self._finish()
        else:
            self._publish()

    def _finish(self) -> None:
        self._timer.stop()
        self._steps = None
        self._busy = False
        self._publish()
        self.inputsChanged.emit()

    @Slot()
    def cancel(self) -> None:
        """Stop after the flights that have landed; they stay on the page."""
        if self._busy:
            self._cancelled = True
            self._finish()

    def _publish(self) -> None:
        views = self._views
        self._comparison.set_rows(service.comparison_rows(views))
        self._curves = service.curves(views)
        self._guides = service.guides(views)
        self._trajectory = service.trajectory(views)
        self._equations.set_rows(service.equations(self._case, self._loop, views))
        self._publish_selection()
        self._publish_markers()
        self.progressChanged.emit()
        self.resultChanged.emit()
        self.selectionChanged.emit()
        self.frameChanged.emit()

    def _publish_selection(self) -> None:
        v = self._view()
        self._rows.set_rows([] if v is None else service.run_rows(v))
        self._diagnostics.set_rows([] if v is None else service.diagnostics(v))

    # -- state -----------------------------------------------------------------

    @Property(bool, notify=progressChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(int, notify=progressChanged)
    def runsDone(self) -> int:
        return len(self._views)

    @Property(bool, notify=resultChanged)
    def hasResult(self) -> bool:
        return any(v.flown for v in self._views)

    @Property(bool, notify=resultChanged)
    def resultStale(self) -> bool:
        return (self._case is not None and not self._busy and bool(self._views)
                and self._question() != self._case.question)

    @Property(str, notify=progressChanged)
    def statusLabel(self) -> str:
        if self._busy:
            return f"Flying {len(self._views) + 1} of {len(MODES)}"
        if self._refused:
            return "Refused"
        if not self._views:
            return "Cancelled" if self._cancelled else "Not flown"
        if self.resultStale:
            return "Stale — fly again"
        if self._cancelled:
            return f"Cancelled after {len(self._views)} of {len(MODES)}"
        # The airframe alone is the comparison: losing it is a result, not a warning.
        tones = [service.outcome(v.run)[1] for v in self._views if v.key != AIRFRAME]
        return ("Flown" if all(t in ("success", "neutral") for t in tones)
                else "Flown, with warnings")

    @Property(str, notify=progressChanged)
    def statusTone(self) -> str:
        label = self.statusLabel
        if label == "Flown":
            return "success"
        if label == "Refused":
            return "error"
        if label in ("Not flown", "Cancelled") or label.startswith("Flying"):
            return "neutral"
        return "warning"

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        return self._refused or self._message

    # -- results ---------------------------------------------------------------

    def views(self):
        """The landed flights, for tests."""
        return tuple(self._views)

    @Property(QObject, constant=True)
    def comparisonModel(self):
        return self._comparison

    @Property(QObject, constant=True)
    def runRowModel(self):
        return self._rows

    @Property(QObject, constant=True)
    def diagnosticModel(self):
        return self._diagnostics

    @Property(QObject, constant=True)
    def equationModel(self):
        return self._equations

    @Property(QObject, constant=True)
    def assumptionModel(self):
        return self._assumptions

    @Property(QObject, constant=True)
    def markerModel(self):
        return self._markers

    @Property("QVariantList", notify=resultChanged)
    def pointingCurves(self):
        return self._curves["pointing"]

    @Property("QVariantList", notify=resultChanged)
    def rollRateCurves(self):
        return self._curves["rollRate"]

    @Property("QVariantList", notify=selectionChanged)
    def effectorCurves(self):
        return service.effector_curves(self._view())

    @Property("QVariantList", notify=selectionChanged)
    def commandCurves(self):
        return service.command_curves(self._view())

    @Property("QVariantList", notify=selectionChanged)
    def couplingCurves(self):
        return service.coupling_curves(self._view())

    @Property("QVariantList", notify=resultChanged)
    def growthCurve(self):
        return [] if self._loop is None else list(self._loop.growth)

    @Property(float, notify=resultChanged)
    def criticalRollRateDeg(self) -> float:
        """At the design point; negative when none was found below the search limit."""
        if self._loop is None or self._loop.critical is None:
            return -1.0
        return math.degrees(self._loop.critical)

    @Property("QVariantList", notify=resultChanged)
    def eventGuides(self):
        return self._guides

    @Property("QVariantMap", notify=resultChanged)
    def trajectory(self):
        return self._trajectory

    @Property("QVariantMap", notify=resultChanged)
    def drawing(self):
        return self._drawing if self.hasResult else {}

    @Property(float, notify=resultChanged)
    def limitDeg(self) -> float:
        return 0.0 if self._case is None else math.degrees(self._case.pitch.deflection_limit)

    # -- the selected flight ---------------------------------------------------

    def _view(self) -> service.AxisView | None:
        """The selected flight; while it has not landed, or cannot fly, the last one that did."""
        flown = [v for v in self._views if v.flown]
        chosen = next((v for v in flown if v.key == self._selected), None)
        return chosen or (flown[-1] if flown else None)

    @Property(str, notify=selectionChanged)
    def selectedKey(self) -> str:
        v = self._view()
        return "" if v is None else v.key

    @Property(str, notify=selectionChanged)
    def selectedLabel(self) -> str:
        v = self._view()
        return "" if v is None else service.LABELS[v.key]

    @Property(float, notify=selectionChanged)
    def flownRollRateDeg(self) -> float:
        """The largest roll rate of the selected flight; 0 when nothing rolls it."""
        v = self._view()
        rate = None if v is None else v.run.max_roll_rate
        return 0.0 if rate is None or rate < 1e-6 else math.degrees(rate)

    @Property("QVariantList", notify=selectionChanged)
    def trail(self):
        """The nose of the selected flight seen along the command: {t, x, y} in degrees."""
        v = self._view()
        return [] if v is None else list(v.trail)

    @Slot(str)
    def select(self, key: str) -> None:
        """Choose the flight the large views play. Reads stored flights; computes nothing."""
        if key not in MODES or key == self._selected:
            return
        self._selected = key
        self._publish_selection()
        self.selectionChanged.emit()
        self.frameChanged.emit()

    # -- the player ------------------------------------------------------------

    @Property(float, notify=resultChanged)
    def duration(self) -> float:
        return service.duration(self._views)

    @Property(int, notify=resultChanged)
    def frameCount(self) -> int:
        return service.FRAME_COUNT if self.hasResult else 0

    @Property(int, notify=frameChanged)
    def frameIndex(self) -> int:
        return self._frame

    def _time(self) -> float:
        return self.duration * self._frame / (service.FRAME_COUNT - 1)

    def _publish_markers(self) -> None:
        """Every vehicle at the shown time: where it is, and where its nose points."""
        t = self._time()
        rows = []
        for v in self._views:
            f = service.frame_at(v, t)
            if f is not None:
                rows.append({"runKey": v.key, "mx": f["drift"], "mz": f["z"], "nx": f["right"],
                             "ny": f["up"], "thrusting": f["thrusting"] and t <= v.times[-1]})
        self._markers.set_rows(rows)

    @Slot(int)
    def setFrame(self, index: int) -> None:
        if not self.frameCount:
            return
        index = max(0, min(int(index), self.frameCount - 1))
        if index != self._frame:
            self._frame = index
            self._publish_markers()
            self.frameChanged.emit()

    @Property("QVariantMap", notify=frameChanged)
    def frame(self):
        """The shown frame of the selected flight; angles in rad except the nose, in degrees."""
        v = self._view()
        return {} if v is None else service.frame_at(v, self._time()) or {}

    @Property(str, notify=frameChanged)
    def frameLabel(self) -> str:
        v = self._view()
        f = None if v is None else service.frame_at(v, self._time())
        if f is None:
            return ""
        deg = math.degrees
        ended = self._time() > v.times[-1] + 1e-9
        rate = 0.0 if abs(f["rollRate"]) < 1e-6 else f["rollRate"]
        return (f"{service.LABELS[v.key]} · t {f['t']:.2f} s" + (" (ended)" if ended else "")
                + f" · h {f['z']:.0f} m · M {f['mach']:.2f} · q {f['q'] / 1000:.1f} kPa · "
                f"pointing error {deg(f['error']):.2f}° · p {deg(rate):.0f}°/s · "
                f"α {deg(f['alpha']):.2f}°" + (" · at a limit" if f["limited"] else ""))
