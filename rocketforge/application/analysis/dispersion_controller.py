"""The Qt facade for the Flight Dispersion page (AER-6c).

It reads the nominal case from Flight Simulation (duck-typed:
``nominal_case()`` and its ``resultChanged``/``inputsChanged`` signals) and
runs the dispersion one flight per event-loop turn on a zero-interval timer
(AER-6c H6, the Trade Study pattern): serial, cancellable, with progress.
No equation and no statistic is computed here.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from rocketforge.application.analysis import dispersion_service as service
from rocketforge.application.rowmodel import RowListModel
from rocketforge.engineering.vehicle.dispersion import (
    MAX_RUNS,
    Dispersion,
    check_dispersion,
    run_dispersion,
    summarise,
)

__all__ = ["FlightDispersionController"]

FIELDS = ("runs", "seed", "thrust_pct", "drag_pct", "dry_mass_pct", "dry_cg_mm",
          "elevation_deg", "azimuth_deg", "wind_speed", "wind_direction_deg", "min_rail_speed")
SIGMAS = ("thrust_pct", "drag_pct", "dry_mass_pct", "dry_cg_mm", "elevation_deg",
          "azimuth_deg", "wind_speed", "wind_direction_deg")
DEFAULTS = {"runs": 50.0, "seed": 1.0, **dict.fromkeys(SIGMAS, 0.0), "min_rail_speed": None}
SPREAD_ROLES = ("key", "label", "unit", "nominal", "mean", "deviation", "standardError",
                "p05", "p50", "p95", "minimum", "maximum")
ROW_ROLES = ("key", "label", "rowValue", "unit", "note")
#: How many times the charts refresh while a run is under way.
PARTIAL_PUBLICATIONS = 20


def _number(text: str) -> tuple[bool, float | None]:
    text = text.strip().replace(",", ".")
    if text == "":
        return True, None
    try:
        value = float(text)
    except ValueError:
        return False, None
    return (True, value) if math.isfinite(value) else (False, None)


class FlightDispersionController(QObject):
    """Application-side facade for the Flight Dispersion page."""

    inputsChanged = Signal()
    progressChanged = Signal()
    resultChanged = Signal()

    def __init__(self, flight_source, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._source = flight_source
        self._values: dict[str, float | None] = dict(DEFAULTS)
        self._gusts = True
        self._case = None            # the nominal case the runs fly
        self._question = None
        self._dispersion: Dispersion | None = None
        self._runs: list = []
        self._summary = None
        self._steps = None
        self._busy = False
        self._cancelled = False
        self._message = ""
        self.started = 0             # tests: how many dispersion runs were started
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._advance)
        self._spreads = RowListModel(SPREAD_ROLES, self)
        self._fractions = RowListModel(ROW_ROLES, self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        self._equations.set_rows(service.equations(None))
        self._hist: dict = {"series": [], "guides": []}
        self._scatter: dict = {"points": [], "series": [], "markers": []}
        self._paths: list = []
        self._convergence: list = []
        flight_source.resultChanged.connect(self._upstream)
        flight_source.inputsChanged.connect(self._upstream)

    # -- upstream ----------------------------------------------------------------

    def _upstream(self) -> None:
        self.inputsChanged.emit()
        self.progressChanged.emit()
        self.resultChanged.emit()

    def _nominal(self):
        return self._source.nominal_case()

    @Property(bool, notify=inputsChanged)
    def hasNominal(self) -> bool:
        return self._nominal() is not None

    @Property(str, notify=inputsChanged)
    def upstreamMessage(self) -> str:
        if self._nominal() is not None:
            return ""
        return ("Compute a flight that reaches apogee on Flight Simulation first; the "
                "dispersion flies that vehicle, model and nominal inputs.")

    @Property(bool, notify=inputsChanged)
    def sixDof(self) -> bool:
        case = self._nominal()
        return case is not None and case.six_dof

    # -- inputs ----------------------------------------------------------------

    def _dispersion_inputs(self) -> Dispersion | None:
        v = self._values
        if v["runs"] is None or v["seed"] is None:
            return None
        if v["runs"] != int(v["runs"]) or v["seed"] != int(v["seed"]):
            return None
        sig = {k: (v[k] or 0.0) for k in SIGMAS}
        return Dispersion(
            runs=int(v["runs"]), seed=int(v["seed"]),
            thrust_sigma=sig["thrust_pct"] / 100.0, drag_sigma=sig["drag_pct"] / 100.0,
            dry_mass_sigma=sig["dry_mass_pct"] / 100.0, dry_cg_sigma=sig["dry_cg_mm"] / 1000.0,
            elevation_sigma=math.radians(sig["elevation_deg"]),
            azimuth_sigma=math.radians(sig["azimuth_deg"]),
            wind_speed_sigma=sig["wind_speed"],
            wind_direction_sigma=math.radians(sig["wind_direction_deg"]),
            vary_gusts=self._gusts, min_rail_speed=v["min_rail_speed"])

    def _current_question(self):
        case = self._nominal()
        if case is None:
            return None
        return (case.question, tuple(self._values[k] for k in FIELDS), self._gusts)

    @Slot(str, str)
    def setInput(self, key: str, text: str) -> None:
        if key not in self._values:
            return
        ok, value = _number(text)
        if not ok or (value is None and key in ("runs", "seed")):
            self.inputsChanged.emit()
            return
        self._values[key] = value
        self._message = ""
        self._upstream()

    @Slot(bool)
    def setGusts(self, on: bool) -> None:
        if on != self._gusts:
            self._gusts = on
            self._upstream()

    @Slot()
    def useIllustrative(self) -> None:
        six = self.sixDof
        case = self._nominal()
        for k, value in service.ILLUSTRATIVE.items():
            if not six and k in ("azimuth_deg", "wind_direction_deg"):
                value = 0.0
            if k == "wind_direction_deg" and (case is None or case.inputs.wind_from is None):
                value = 0.0
            self._values[k] = value
        self._upstream()

    @Slot()
    def clearSpreads(self) -> None:
        for k in SIGMAS:
            self._values[k] = 0.0
        self._upstream()

    @Property("QVariantMap", notify=inputsChanged)
    def inputValues(self):
        out = {}
        for k in FIELDS:
            v = self._values[k]
            out[k] = "" if v is None else (f"{v:.0f}" if k in ("runs", "seed") else f"{v:g}")
        return out

    @Property(bool, notify=inputsChanged)
    def gusts(self) -> bool:
        return self._gusts

    @Property(str, notify=inputsChanged)
    def inputHint(self) -> str:
        case = self._nominal()
        d = self._dispersion_inputs()
        if d is None:
            return "The run count and the seed are whole numbers."
        if case is None:
            return ""
        errors = check_dispersion(case.vehicle, case.inputs, d, case.six_dof)
        return errors[0].message if errors else ""

    @Property(float, notify=inputsChanged)
    def estimatedSeconds(self) -> float:
        """The nominal flight's own compute time times the run count."""
        case = self._nominal()
        d = self._dispersion_inputs()
        if case is None or d is None:
            return 0.0
        return case.seconds * d.runs

    @Property(bool, notify=inputsChanged)
    def canRun(self) -> bool:
        return (not self._busy and self._nominal() is not None
                and self._dispersion_inputs() is not None and self.inputHint == "")

    # -- running -----------------------------------------------------------------

    @Slot()
    def run(self) -> None:
        """The only entry point that flies."""
        if not self.canRun:
            self._message = self.upstreamMessage or self.inputHint
            self.resultChanged.emit()
            return
        case = self._nominal()
        d = self._dispersion_inputs()
        self.started += 1
        self._case, self._dispersion = case, d
        self._question = self._current_question()
        self._runs, self._summary = [], None
        self._steps = run_dispersion(case.vehicle, case.inputs, d, case.six_dof)
        self._busy, self._cancelled, self._message = True, False, ""
        self._publish()
        self.inputsChanged.emit()
        self._timer.start()

    def _advance(self) -> None:
        """One flight, then back to the event loop.

        The progress moves every flight; the charts are republished at most
        PARTIAL_PUBLICATIONS times during a run and once at its end, because
        a re-read QVariantList costs QML memory (rf-qml-architecture rule 1).
        """
        try:
            self._runs.append(next(self._steps))
        except StopIteration:
            self._finish()
            return
        every = max(1, self.runsPlanned // PARTIAL_PUBLICATIONS)
        if len(self._runs) % every == 0:
            self._publish()
        else:
            self.progressChanged.emit()

    def _finish(self) -> None:
        self._timer.stop()
        self._steps = None
        self._busy = False
        self._publish()
        self.inputsChanged.emit()

    @Slot()
    def cancel(self) -> None:
        if self._busy:
            self._cancelled = True
            self._finish()

    def _publish(self) -> None:
        runs, case = self._runs, self._case
        self._summary = (summarise(runs, case.flight, self._dispersion)
                         if runs and case is not None else None)
        six = case is not None and case.six_dof
        self._spreads.set_rows(service.spread_rows(self._summary))
        self._fractions.set_rows(service.fraction_rows(self._summary, self._dispersion))
        self._equations.set_rows(service.equations(self._summary))
        self._hist = service.histogram(runs, self._summary)
        self._scatter = service.scatter(runs, self._summary, six)
        self._paths = service.paths(runs, six)
        self._convergence = service.convergence(runs)
        self.progressChanged.emit()
        self.resultChanged.emit()

    # -- state -------------------------------------------------------------------

    @Property(bool, notify=progressChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(int, notify=progressChanged)
    def runsDone(self) -> int:
        return len(self._runs)

    @Property(int, notify=progressChanged)
    def runsPlanned(self) -> int:
        return 0 if self._dispersion is None else self._dispersion.runs

    @Property(float, notify=progressChanged)
    def progressFraction(self) -> float:
        planned = self.runsPlanned
        return len(self._runs) / planned if planned else 0.0

    @Property(bool, notify=resultChanged)
    def hasResult(self) -> bool:
        return self._summary is not None

    @Property(bool, notify=resultChanged)
    def resultStale(self) -> bool:
        return (self._summary is not None and not self._busy
                and self._current_question() != self._question)

    @Property(str, notify=progressChanged)
    def statusLabel(self) -> str:
        if self._busy:
            return f"Running {len(self._runs)} of {self.runsPlanned}"
        if self._summary is None:
            return "Not run"
        if self.resultStale:
            return "Stale — run again"
        if self._cancelled:
            return f"Cancelled after {len(self._runs)} of {self.runsPlanned}"
        s = self._summary
        if s.stopped or s.refused:
            return "Run — some flights did not reach apogee"
        return "Run"

    @Property(str, notify=progressChanged)
    def statusTone(self) -> str:
        label = self.statusLabel
        if label == "Run":
            return "success"
        if label in ("Not run",) or label.startswith("Running"):
            return "neutral"
        return "warning"

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        return self._message

    @Property(bool, notify=resultChanged)
    def coarse(self) -> bool:
        return self._summary is not None and self._summary.coarse

    @Property(QObject, constant=True)
    def spreadModel(self):
        return self._spreads

    @Property(QObject, constant=True)
    def fractionModel(self):
        return self._fractions

    @Property(QObject, constant=True)
    def equationModel(self):
        return self._equations

    @Property(QObject, constant=True)
    def assumptionModel(self):
        return self._assumptions

    @Property("QVariantList", notify=resultChanged)
    def histogramSeries(self):
        return self._hist["series"]

    @Property("QVariantList", notify=resultChanged)
    def histogramGuides(self):
        return self._hist["guides"]

    @Property("QVariantList", notify=resultChanged)
    def scatterPoints(self):
        return self._scatter["points"]

    @Property("QVariantList", notify=resultChanged)
    def scatterSeries(self):
        return self._scatter["series"]

    @Property("QVariantList", notify=resultChanged)
    def scatterMarkers(self):
        return self._scatter["markers"]

    @Property("QVariantList", notify=resultChanged)
    def pathSeries(self):
        return self._paths

    @Property("QVariantList", notify=resultChanged)
    def convergenceSeries(self):
        return self._convergence

    @Property(int, constant=True)
    def maxRuns(self) -> int:
        return MAX_RUNS
