"""The QObject the Controlled Flight page binds to (AER-8).

It reads four upstream pages, all duck-typed: the vehicle of Vehicle Stability
(``vehicle_source``), the launch stated on Flight Simulation
(``flight_source.stated_case()``, which needs no computed flight), and the
fresh results of Control Surfaces and Pitch Control. :meth:`run` flies the
airframe alone and then the four controllers, one flight per event-loop turn
on a zero-interval timer (the AER-6c pattern): serial and cancellable between
flights. The player reads stored frames and computes nothing.

With a motor of Actuators chosen, the four controllers fly once more with it
(AER-11). The page then shows one of the two sets at a time.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from rocketforge.engine.vehicle import EXAMPLE_AUTOPILOT
from rocketforge.engineering.vehicle import AttitudeProgram, AutopilotInputs, check_autopilot
from rocketforge.engineering.vehicle.controlled_flight import (
    CONTROLLERS,
    PID_SCHEDULED,
    UNCONTROLLED,
)

from ..rowmodel import RowListModel
from . import controlled_flight_service as service
from .motor_choice import MOTOR_NAMES, MotorChoice

__all__ = ["ControlledFlightController"]

ROW_ROLES = ("key", "label", "rowValue", "unit", "note")
COMPARISON_ROLES = ("runKey", "runLabel", "outcome", "tone", "apogee", "maxError",
                    "burnoutError", "qAlpha", "peakDeflection", "travel", "limited")
MOTOR_ROLES = ("runKey", "runLabel", "statedOutcome", "motorOutcome", "tone", "statedError",
               "motorError", "statedTravel", "motorTravel", "motorNote")
MARKER_ROLES = ("runKey", "mx", "mz", "theta", "thrusting")

# Inputs as the page states them (degrees in the application layer only).
FIELDS = ("turn_start", "turn_rate_deg", "final_deg", "schedule_limit", "tracking_gain")
REQUIRED = ("turn_start", "turn_rate_deg", "final_deg", "schedule_limit")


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


class ControlledFlightController(QObject):
    """Application-side facade for the Controlled Flight page."""

    inputsChanged = Signal()
    progressChanged = Signal()
    resultChanged = Signal()
    selectionChanged = Signal()
    frameChanged = Signal()

    def __init__(self, vehicle_source, flight_source, control_source, pitch_source,
                 parent: QObject | None = None, actuator_source=None) -> None:
        QObject.__init__(self, parent)
        self._vehicle_source = vehicle_source
        self._flight = flight_source
        self._control = control_source
        self._pitch = pitch_source
        self._motor = MotorChoice(actuator_source)
        self._show_motor = True
        self._values: dict[str, float | None] = dict.fromkeys(FIELDS)
        self._seeded_for: str | None = None
        self._case: service.ControlledCase | None = None
        self._views: list[service.RunView] = []
        self._selected = PID_SCHEDULED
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
        self._motor_rows = RowListModel(MOTOR_ROLES, self)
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
        flight_source.inputsChanged.connect(self._announce)
        control_source.resultChanged.connect(self._announce)
        pitch_source.resultChanged.connect(self._announce)
        if actuator_source is not None:
            actuator_source.inputsChanged.connect(self._on_motor_stated)

    # -- upstream --------------------------------------------------------------

    def _on_vehicle_changed(self) -> None:
        example = self._vehicle_source.example()
        if example is not None and example != self._seeded_for:
            self._seeded_for = example
            e = EXAMPLE_AUTOPILOT.get(example)
            # A sized rocket (AER-7) states no autopilot: the fields start empty.
            self._values = dict.fromkeys(FIELDS) if e is None else {
                "turn_start": e["turn_start"], "turn_rate_deg": math.degrees(e["turn_rate"]),
                "final_deg": math.degrees(e["final"]), "schedule_limit": e["schedule_limit"],
                "tracking_gain": e["tracking_gain"]}
        self._announce()

    def _on_motor_stated(self) -> None:
        if self._motor.wanted:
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
        """The upstream pages whose result is missing or stale, in their order."""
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
        """Every upstream statement and result is there."""
        return self._has_vehicle() and self.upstreamMessage == ""

    @Property(str, notify=inputsChanged)
    def upstreamMessage(self) -> str:
        if not self._has_vehicle():
            return "Choose a vehicle on Vehicle Stability first."
        launch = self._flight.stated_case()
        if launch is None:
            return ("Flight Simulation does not state a complete launch. "
                    + (self._flight.upstreamMessage or self._flight.inputHint))
        if launch.six_dof:
            return ("Flight Simulation is set to 6-DOF. The controllers are pitch-plane "
                    "controllers; choose the 3-DOF plane there.")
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
        launch = self._flight.stated_case()
        if launch is None or launch.six_dof:
            return "flightsimulation"
        missing = self._missing()
        return "controlsurface" if "Control Surfaces" in missing else \
            "pitchcontrol" if missing else ""

    @Property(bool, notify=inputsChanged)
    def canComputeUpstream(self) -> bool:
        """The missing results can be computed from what their pages already state."""
        launch = self._flight.stated_case() if self._has_vehicle() else None
        if launch is None or launch.six_dof or not self._missing():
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

    def _autopilot(self) -> AutopilotInputs | None:
        v = self._values
        if any(v[k] is None for k in REQUIRED):
            return None
        return AutopilotInputs(
            AttitudeProgram(v["turn_start"], math.radians(v["turn_rate_deg"]),
                            math.radians(v["final_deg"])),
            v["schedule_limit"], v["tracking_gain"])

    def stated_autopilot(self) -> AutopilotInputs | None:
        """The turn, the schedule limit and the anti-windup gain, for Three-Axis Control."""
        return self._autopilot()

    def _question(self):
        if not self.ready:
            return None
        return (self._flight.stated_case().question, self._pitch.result().question,
                tuple(self._values[k] for k in FIELDS), self._motor.kind, self._motor_spec()[0])

    def _motor_spec(self):
        r = self._fresh(self._pitch)
        return self._motor.spec("fins" if r is None else r.solution.value.model.effector)

    @Slot(int)
    def setMotor(self, index: int) -> None:
        """Choose the motor of the extra flights: 0 none, 1 the servo, 2 the stepper."""
        if not self._busy and self._motor.choose(index):
            self._message = ""
            self._announce()

    @Property("QVariantList", constant=True)
    def motorNames(self):
        return list(MOTOR_NAMES)

    @Property(int, notify=inputsChanged)
    def motorIndex(self) -> int:
        return self._motor.index

    @Property(str, notify=inputsChanged)
    def motorHint(self) -> str:
        """Why the chosen motor cannot fly; empty when it can."""
        return self._motor_spec()[1]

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

    @Property(str, notify=inputsChanged)
    def inputHint(self) -> str:
        if not self.ready:
            return ""
        autopilot = self._autopilot()
        if autopilot is None:
            return ("State the turn (start, rate, final attitude) and the largest schedule "
                    "factor. The anti-windup gain may stay empty.")
        launch = self._flight.stated_case()
        errors = check_autopilot(launch.vehicle, launch.inputs,
                                 self._control.result().solution.value,
                                 self._pitch.result().solution.value, autopilot)
        return " ".join([e.message for e in errors] + ([self.motorHint] if self.motorHint else []))

    @Property(str, notify=inputsChanged)
    def effectorLabel(self) -> str:
        r = self._fresh(self._pitch)
        if r is None:
            return ""
        return "fins" if r.solution.value.model.effector == "fins" else "thrust vector"

    @Property(bool, notify=progressChanged)
    def canRun(self) -> bool:
        return (not self._busy and self.ready and self._autopilot() is not None
                and self.inputHint == "")

    # -- flying ----------------------------------------------------------------

    @Slot()
    def run(self) -> None:
        """The only entry point that flies."""
        if not self.canRun:
            self._message = self.upstreamMessage or self.inputHint
            self.resultChanged.emit()
            return
        launch = self._flight.stated_case()
        self.started += 1
        self._case = service.ControlledCase(
            self._question(), launch.vehicle, launch.inputs, self._control.result(),
            self._pitch.result(), self._autopilot(), self._motor_spec()[0])
        self._views, self._frame = [], 0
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
            # the launch is outside the flight model; the message states why
            self._refused = str(refused)
            self._finish()
            return
        if len(self._views) == self.runsPlanned:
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

    def _shown(self) -> list[service.RunView]:
        """The set of flights on the page; the motor's own only once all have landed."""
        moved = [v for v in self._views if v.run.motor is not None]
        if self._show_motor and moved and not self._busy:
            return [v for v in self._views if v.key == UNCONTROLLED] + moved
        return [v for v in self._views if v.run.motor is None]

    def _publish(self) -> None:
        views = self._shown()
        self._motor_rows.set_rows(service.motor_rows(self._views))
        self._comparison.set_rows(service.comparison_rows(views))
        self._curves = service.curves(views)
        self._guides = service.guides(views)
        self._trajectory = service.trajectory(views)
        self._equations.set_rows(service.equations(self._case, views))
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

    @Property(int, notify=progressChanged)
    def runsPlanned(self) -> int:
        """Five flights, and four more when the case has a motor."""
        moved = self._case is not None and self._case.motor is not None
        return len(CONTROLLERS) + (len(CONTROLLERS) - 1 if moved else 0)

    @Property(bool, notify=resultChanged)
    def hasMotorFlights(self) -> bool:
        return not self._busy and any(v.run.motor is not None for v in self._views)

    @Property(bool, notify=resultChanged)
    def showMotor(self) -> bool:
        return self.hasMotorFlights and self._show_motor

    @Slot(bool)
    def setShowMotor(self, on: bool) -> None:
        """Show the flights with the motor, or those with the stated actuator. Flies nothing."""
        if on != self._show_motor:
            self._show_motor = on
            self._publish()

    @Property(str, notify=resultChanged)
    def motorLabel(self) -> str:
        """The motor of the landed flights, not the one chosen since."""
        kinds = [v.run.motor.kind for v in self._views if v.run.motor is not None]
        return "" if not kinds else MOTOR_NAMES[1 if kinds[0] == "servo" else 2]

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
            return f"Flying {len(self._views) + 1} of {self.runsPlanned}"
        if self._refused:
            return "Refused"
        if not self._views:
            return "Cancelled" if self._cancelled else "Not flown"
        if self.resultStale:
            return "Stale — fly again"
        if self._cancelled:
            return f"Cancelled after {len(self._views)} of {self.runsPlanned}"
        # The airframe alone is the comparison: losing it is a result, not a warning.
        tones = [service.outcome(v.run)[1] for v in self._views if v.key != UNCONTROLLED]
        return "Flown" if all(t == "success" for t in tones) else "Flown, with warnings"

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
    def motorModel(self):
        return self._motor_rows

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
    def attitudeCurves(self):
        return self._curves["attitude"]

    @Property("QVariantList", notify=resultChanged)
    def errorCurves(self):
        return self._curves["error"]

    @Property("QVariantList", notify=resultChanged)
    def deflectionCurves(self):
        return self._curves["deflection"]

    @Property("QVariantList", notify=resultChanged)
    def scheduleCurves(self):
        return self._curves["schedule"]

    @Property("QVariantList", notify=resultChanged)
    def dampingCurves(self):
        return self._curves["damping"]

    @Property("QVariantList", notify=resultChanged)
    def authorityCurves(self):
        return self._curves["authority"]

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

    def _view(self) -> service.RunView | None:
        """The selected flight, or the last one that landed until it does."""
        shown = self._shown()
        chosen = next((v for v in shown if v.key == self._selected), None)
        return chosen or (shown[-1] if shown else None)

    @Property(str, notify=selectionChanged)
    def selectedKey(self) -> str:
        v = self._view()
        return "" if v is None else v.key

    @Property(str, notify=selectionChanged)
    def selectedLabel(self) -> str:
        v = self._view()
        return "" if v is None else service.LABELS[v.key]

    @Property(bool, notify=selectionChanged)
    def selectedFlown(self) -> bool:
        v = self._view()
        return v is not None and v.flown

    @Slot(str)
    def select(self, key: str) -> None:
        """Choose the flight the large view plays. Reads stored flights; computes nothing."""
        if key not in CONTROLLERS or key == self._selected:
            return
        self._selected = key
        self._publish_selection()
        self.selectionChanged.emit()
        self.frameChanged.emit()

    # -- the player ------------------------------------------------------------

    @Property(float, notify=resultChanged)
    def duration(self) -> float:
        return service.duration(self._shown())

    @Property(int, notify=resultChanged)
    def frameCount(self) -> int:
        return service.FRAME_COUNT if self.hasResult else 0

    @Property(int, notify=frameChanged)
    def frameIndex(self) -> int:
        return self._frame

    def _time(self) -> float:
        return self.duration * self._frame / (service.FRAME_COUNT - 1)

    def _publish_markers(self) -> None:
        """Every vehicle at the shown time; a flight that has ended stays where it ended."""
        t = self._time()
        rows = []
        for v in self._shown():
            f = service.frame_at(v, t)
            if f is not None:
                rows.append({"runKey": v.key, "mx": f["x"], "mz": f["z"], "theta": f["theta"],
                             "thrusting": f["thrusting"] and t <= v.times[-1]})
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
        """The shown frame of the selected flight: positions m, angles rad, shares in [-1, 1]."""
        v = self._view()
        return {} if v is None else service.frame_at(v, self._time()) or {}

    @Property(str, notify=frameChanged)
    def frameMotor(self) -> str:
        """The motor's current or load angle in this frame; empty without a motor."""
        v = self._view()
        return service.motor_text(v, None if v is None else service.frame_at(v, self._time()))

    @Property(str, notify=frameChanged)
    def frameLabel(self) -> str:
        v = self._view()
        f = None if v is None else service.frame_at(v, self._time())
        if f is None:
            return ""
        deg = math.degrees
        ended = self._time() > v.times[-1] + 1e-9
        return (f"{service.LABELS[v.key]} · t {f['t']:.2f} s" + (" (ended)" if ended else "")
                + f" · h {f['z']:.0f} m · M {f['mach']:.2f} · q {f['q'] / 1000:.1f} kPa · "
                f"θ {deg(f['theta']):.2f}° · θ_c {deg(f['command']):.2f}° · "
                f"α {deg(f['alpha']):.2f}° · δ {deg(f['delta']):.2f}°"
                + (" · at a limit" if f["limited"] else ""))
