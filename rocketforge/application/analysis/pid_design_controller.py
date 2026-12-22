"""The QObject the PID Design page binds to (AER-12).

It reads the case that Pitch Control states (vehicle, burn instant, effector,
attitude step, gains, motor) from ``pitch_source``, duck-typed, and holds two
inputs of its own: the integral time and the sensitivity limit. The design is
computed **only** from :meth:`compute`. Choosing a point of the map or walking
up it evaluates that one set of gains on the stored plant. :meth:`useGains`
states the shown gains on Pitch Control; nothing is computed there by it.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.vehicle import EXAMPLE_PITCH
from rocketforge.engineering.vehicle import PidGains

from ..rowmodel import RowListModel
from . import pid_design_service as service
from .motor_choice import MOTOR_NAMES

__all__ = ["PidDesignController"]

FIELDS = ("integral_time", "sensitivity_limit")
#: Stability margin 0.5: the edge of the range Feedback Systems calls reasonable.
START_LIMIT = 2.0
SHOWN = ("stated", "design", "picked")


class PidDesignController(QObject):
    """Application-side facade for the PID Design page."""

    inputsChanged = Signal()
    resultChanged = Signal()
    shownChanged = Signal()

    def __init__(self, vehicle_source, pitch_source, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._vehicle_source = vehicle_source
        self._pitch = pitch_source
        self._values: dict[str, float | None] = {"integral_time": None,
                                                 "sensitivity_limit": START_LIMIT}
        self._seeded_for: str | None = None
        self._result: service.DesignResult | None = None
        self._shown = "design"
        self._picked = None
        self._walk = -1
        self._walked: dict[int, object] = {}
        self._drawing: dict = {}
        self._message = ""
        self.computations = 0
        self._loops = RowListModel(("key", "label", "stable", "kp", "ki", "kd", "ms", "gm", "pm",
                                    "delay", "overshoot", "settles"), self)
        self._rows = RowListModel(("key", "label", "rowValue", "unit", "note"), self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._diagnostics = RowListModel(("code", "message", "tone"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        vehicle_source.resultChanged.connect(self._on_vehicle_changed)
        pitch_source.inputsChanged.connect(self._on_pitch_changed)

    # -- inputs ----------------------------------------------------------------

    def _on_vehicle_changed(self) -> None:
        example = self._vehicle_source.example()
        if example is None or example == self._seeded_for:
            return
        self._seeded_for = example
        seed = EXAMPLE_PITCH.get(example)
        # a sized rocket (AER-7) states no controller: its integral time starts empty
        self._values = {"integral_time": None if seed is None else seed["pid"][0] / seed["pid"][1],
                        "sensitivity_limit": START_LIMIT}
        self._on_pitch_changed()

    def _on_pitch_changed(self) -> None:
        self.inputsChanged.emit()
        self.resultChanged.emit()

    def _question(self):
        case = self._pitch.design_case()
        return None if case is None else (case["question"], tuple(self._values.items()))

    @Slot(str, str)
    def setInput(self, key: str, text: str) -> None:
        if key not in self._values:
            return
        text = str(text).strip()
        try:
            value = float(text) if text else None
        except ValueError:
            return
        if value is not None and not math.isfinite(value) or value == self._values[key]:
            return
        self._values[key] = value
        self._on_pitch_changed()

    @Property("QVariantMap", notify=inputsChanged)
    def inputValues(self):
        return {k: "" if v is None else f"{v:.6g}" for k, v in self._values.items()}

    @Property(str, notify=inputsChanged)
    def upstreamMessage(self) -> str:
        """What is missing on the pages before this one; empty when nothing is."""
        if self._pitch.upstreamMessage:
            return self._pitch.upstreamMessage
        if self._pitch.design_case() is None:
            return "State the burn instant and an attitude step on Pitch Control first."
        return ""

    @Property(str, notify=inputsChanged)
    def inputHint(self) -> str:
        if self.motorHint:
            return self.motorHint
        if None in self._values.values():
            return "State the integral time T_i and the largest M_s."
        return ""

    @Property(str, notify=inputsChanged)
    def caseLabel(self) -> str:
        """The case of Pitch Control in one line."""
        case = self._pitch.design_case()
        if case is None:
            return ""
        return (f"{'Fins' if case['effector'] == 'fins' else 'Thrust vector'} · t "
                f"{case['time']:.3g} s · step {math.degrees(case['step']):.3g}°")

    @Property("QVariantList", constant=True)
    def motorNames(self):
        return list(MOTOR_NAMES)

    @Property(int, notify=inputsChanged)
    def motorIndex(self) -> int:
        return self._pitch.motorIndex

    @Property(str, notify=inputsChanged)
    def motorHint(self) -> str:
        return self._pitch.motorHint

    @Slot(int)
    def setMotor(self, index: int) -> None:
        """The same choice as on Pitch Control."""
        self._pitch.setMotor(index)

    @Property(bool, notify=inputsChanged)
    def canCompute(self) -> bool:
        return self.upstreamMessage == "" and self.inputHint == ""

    # -- computing -------------------------------------------------------------

    @Slot()
    def compute(self) -> None:
        """The only entry point that designs."""
        if not self.canCompute:
            self._message = self.upstreamMessage or self.inputHint
            self.resultChanged.emit()
            return
        inputs = service.DesignInputs(self._values["integral_time"],
                                      self._values["sensitivity_limit"])
        r = service.compute(self._pitch.design_case(), inputs, self._question())
        self.computations += 1
        self._result, self._message = r, ""
        self._picked, self._walk, self._walked = None, -1, {}
        d = r.solution.value
        self._shown = "stated" if d is None or d.designed is None else "design"
        self._drawing = service.map_drawing(r)
        self._rows.set_rows(service.result_rows(r))
        self._equations.set_rows(service.equations(r))
        self._publish_loops()

    def _publish_loops(self) -> None:
        self._diagnostics.set_rows(service.diagnostics(self._result.solution))
        self._loops.set_rows(service.loop_rows(self._result, self._picked))
        self.resultChanged.emit()
        self.shownChanged.emit()

    # -- results ---------------------------------------------------------------

    def result(self):
        return self._result

    def _design(self):
        return None if self._result is None else self._result.solution.value

    @Property(bool, notify=resultChanged)
    def hasResult(self) -> bool:
        return self._result is not None

    @Property(bool, notify=resultChanged)
    def hasDesign(self) -> bool:
        return self._design() is not None

    @Property(bool, notify=resultChanged)
    def resultStale(self) -> bool:
        return self._result is not None and self._question() != self._result.question

    @Property(str, notify=resultChanged)
    def statusLabel(self) -> str:
        if self._result is None:
            return "Not computed"
        if self.resultStale:
            return "Stale — design again"
        if self._design() is None:
            return "Refused"
        if any(d["tone"] == "warning" for d in self._diagnostics.rows()):
            return "Designed, with warnings"
        return "Designed"

    @Property(str, notify=resultChanged)
    def statusTone(self) -> str:
        return {"Not computed": "neutral", "Designed": "success",
                "Refused": "error"}.get(self.statusLabel, "warning")

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        return self._message

    @Property("QVariantMap", notify=resultChanged)
    def mapDrawing(self):
        return self._drawing

    @Property(QObject, constant=True)
    def loopModel(self):
        return self._loops

    @Property(QObject, constant=True)
    def resultModel(self):
        return self._rows

    @Property(QObject, constant=True)
    def equationModel(self):
        return self._equations

    @Property(QObject, constant=True)
    def diagnosticModel(self):
        return self._diagnostics

    @Property(QObject, constant=True)
    def assumptionModel(self):
        return self._assumptions

    @Property(float, notify=resultChanged)
    def sensitivityLimit(self) -> float:
        """Of the result on the page, not of the input."""
        d = self._design()
        return START_LIMIT if d is None else d.design.sensitivity_limit

    @Property(float, notify=resultChanged)
    def stepDeg(self) -> float:
        d = self._design()
        return 0.0 if d is None else math.degrees(d.step)

    @Property(float, notify=resultChanged)
    def limitDeg(self) -> float:
        d = self._design()
        return 0.0 if d is None else math.degrees(d.deflection_limit)

    @Property(float, notify=resultChanged)
    def window(self) -> float:
        """s, the time axis of the response charts."""
        d = self._design()
        return 1.0 if d is None else d.window

    @Property("QVariantMap", notify=resultChanged)
    def points(self):
        """The two fixed points of the map; a missing one is left out."""
        d, out = self._design(), {}
        for key, report in (() if d is None else (("stated", d.stated), ("design", d.designed))):
            if report is not None:
                out[key] = {"kp": report.gains.kp, "kd": report.gains.kd}
        return out

    # -- the loop on show ------------------------------------------------------

    def _report(self):
        d = self._design()
        if d is None:
            return None
        return {"stated": d.stated, "design": d.designed, "picked": self._picked}[self._shown]

    @Property(str, notify=shownChanged)
    def shown(self) -> str:
        return self._shown

    @Slot(str)
    def show(self, key: str) -> None:
        """Show the stated, the designed or the picked gains; computes nothing."""
        d = self._design()
        if d is None or key not in SHOWN or key == self._shown:
            return
        if {"stated": d.stated, "design": d.designed, "picked": self._picked}[key] is None:
            return
        self._shown = key
        self.shownChanged.emit()

    @Slot(float, float)
    def pick(self, kp: float, kd: float) -> None:
        """Evaluate one point of the map."""
        d = self._design()
        if d is None or not (math.isfinite(kp) and math.isfinite(kd)):
            return
        kp = max(1e-3 * d.design.map.kp[-1], min(kp, d.design.map.kp[-1]))
        kd = max(0.0, min(kd, d.design.map.kd[-1]))
        self._walk = -1
        self._show_picked(service.evaluate(
            self._result, PidGains(kp, kp / d.design.integral_time, kd)))

    def _show_picked(self, report) -> None:
        self._picked, self._shown = report, "picked"
        self._loops.set_rows(service.loop_rows(self._result, report))
        self.shownChanged.emit()

    @Property(int, notify=resultChanged)
    def walkCount(self) -> int:
        d = self._design()
        return 0 if d is None else len(d.design.ridge)

    @Property(int, notify=shownChanged)
    def walkIndex(self) -> int:
        """The step of the walk on show, or -1."""
        return self._walk

    @Slot(int)
    def walkTo(self, index: int) -> None:
        """Raise K_p along the best K_d; each stop is evaluated once and kept."""
        d = self._design()
        if d is None or not 0 <= index < len(d.design.ridge) or (
                index == self._walk and self._shown == "picked"):
            return
        self._walk = index
        if index not in self._walked:
            self._walked[index] = service.evaluate(self._result, d.design.ridge[index])
        self._show_picked(self._walked[index])

    @Property("QVariantMap", notify=shownChanged)
    def shownPoint(self):
        report = self._report()
        return {} if report is None else {"kp": report.gains.kp, "kd": report.gains.kd}

    @Property(str, notify=shownChanged)
    def shownLabel(self) -> str:
        report = self._report()
        if report is None:
            return ""
        m = report.margins
        return service.gains_text(report.gains) + (
            f" · M_s {m.sensitivity:.3g}" if m.stable else " · unstable")

    @Property(bool, notify=shownChanged)
    def shownStable(self) -> bool:
        report = self._report()
        return report is None or report.margins.stable

    @Property("QVariantList", notify=shownChanged)
    def nyquistCurve(self):
        return service.nyquist(self._report())

    @Property("QVariantMap", notify=shownChanged)
    def nearest(self):
        """The point of the shown curve closest to -1, for the drawing."""
        report = self._report()
        if report is None:
            return {}
        z = min(report.loop, key=lambda v: abs(1.0 + v))
        return {"x": z.real, "y": z.imag}

    @Property("QVariantMap", notify=shownChanged)
    def shownResponse(self):
        return service.response(self._design(), self._report())

    @Property("QVariantMap", notify=resultChanged)
    def statedResponse(self):
        d = self._design()
        return service.response(d, None if d is None else d.stated)

    @Property("QVariantList", notify=resultChanged)
    def statedNyquist(self):
        d = self._design()
        return service.nyquist(None if d is None else d.stated)

    @Property(bool, notify=shownChanged)
    def canUse(self) -> bool:
        report = self._report()
        return (report is not None and report.margins.stable and self._shown != "stated"
                and not self.resultStale)

    @Slot()
    def useGains(self) -> None:
        """State the shown gains on Pitch Control, to three digits as the page shows them."""
        if self.canUse:
            g = self._report().gains
            g = PidGains(*(float(f"{v:.3g}") for v in (g.kp, g.ki, g.kd)))
            self._pitch.use_gains(g)
            # the map does not depend on them: only the stated loop is evaluated again
            self._result = service.restate(self._result, g, self._question())
            self._publish_loops()
