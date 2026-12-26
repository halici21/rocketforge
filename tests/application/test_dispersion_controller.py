"""AER-6c Flight Dispersion controller and presentation, without QML."""

from __future__ import annotations

import math

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Signal  # noqa: E402

from rocketforge.application.analysis import dispersion_service  # noqa: E402
from rocketforge.application.analysis.dispersion_controller import (  # noqa: E402
    FlightDispersionController,
)
from rocketforge.application.analysis.dispersion_service import fraction_rows  # noqa: E402
from rocketforge.application.analysis.flight_controller import FlightController  # noqa: E402
from rocketforge.engine.vehicle import EXAMPLE_VEHICLES  # noqa: E402
from rocketforge.engineering.vehicle import analyse_vehicle  # noqa: E402
from rocketforge.engineering.vehicle.dispersion import (  # noqa: E402
    Dispersion,
    DispersionSummary,
    run_dispersion,
    summarise,
)


class _Vehicles(QObject):
    resultChanged = Signal()

    def __init__(self):
        QObject.__init__(self)
        self._vehicle = self._key = self._analysis = None

    def load(self, key):
        self._key, self._vehicle = key, EXAMPLE_VEHICLES[key]()
        self._analysis = analyse_vehicle(self._vehicle).value
        self.resultChanged.emit()

    def vehicle(self):
        return self._vehicle

    def analysis(self):
        return self._analysis

    def example(self):
        return self._key


@pytest.fixture()
def chain(qt_app):
    vehicles = _Vehicles()
    flight = FlightController(vehicles)
    disp = FlightDispersionController(flight)
    return qt_app, vehicles, flight, disp


def _drain(app, disp, limit=400):
    for _ in range(limit):
        if not disp.busy:
            return
        app.processEvents()
    raise AssertionError("the dispersion did not finish")


def test_no_nominal_flight_means_nothing_to_run(chain):
    _app, vehicles, flight, disp = chain
    assert not disp.hasNominal and not disp.canRun and disp.statusLabel == "Not run"
    vehicles.load("small")
    assert not disp.hasNominal          # loaded, not computed
    flight.compute()
    assert disp.hasNominal and disp.canRun and disp.started == 0
    assert disp.estimatedSeconds > 0.0


def test_a_run_flies_one_flight_per_turn_and_matches_the_engine(chain):
    app, vehicles, flight, disp = chain
    vehicles.load("small")
    flight.setInput("turbulence_pct", "0")
    flight.compute()
    disp.setInput("runs", "6")
    disp.setInput("thrust_pct", "2")
    disp.setGusts(False)
    disp.run()
    assert disp.busy and disp.runsDone == 0 and disp.statusLabel == "Running 0 of 6"
    app.processEvents()
    assert 1 <= disp.runsDone < 6       # one flight per event-loop turn, not all at once
    _drain(app, disp)
    assert disp.runsDone == 6 and disp.statusLabel == "Run" and disp.started == 1
    case = flight.nominal_case()
    d = Dispersion(runs=6, seed=1, thrust_sigma=0.02, vary_gusts=False)
    direct = summarise(list(run_dispersion(case.vehicle, case.inputs, d)), case.flight, d)
    row = next(r for r in disp.spreadModel.rows() if r["key"] == "apogee")
    assert float(row["mean"]) == pytest.approx(direct.spread("apogee").mean, rel=1e-4)
    assert float(row["nominal"]) == pytest.approx(case.flight.apogee, rel=1e-4)
    assert len(disp.histogramSeries) == 1 and len(disp.histogramGuides) == 4
    assert len(disp.scatterPoints) == 6 and disp.scatterSeries == []     # no ellipse in 3-DOF
    assert len(disp.pathSeries) == 6 and len(disp.convergenceSeries) == 3
    assert disp.coarse


def test_cancel_keeps_the_finished_runs(chain):
    app, vehicles, flight, disp = chain
    vehicles.load("small")
    flight.compute()
    disp.setInput("runs", "50")
    disp.run()
    app.processEvents()
    app.processEvents()
    disp.cancel()
    k = disp.runsDone
    assert 1 <= k < 50 and not disp.busy
    assert disp.statusLabel == f"Cancelled after {k} of 50"
    for _ in range(5):
        app.processEvents()
    assert disp.runsDone == k


def test_upstream_changes_make_the_result_stale_and_block_the_run(chain):
    app, vehicles, flight, disp = chain
    vehicles.load("small")
    flight.compute()
    disp.setInput("runs", "3")
    disp.run()
    _drain(app, disp)
    disp.setInput("drag_pct", "5")
    assert disp.statusLabel == "Stale — run again"
    flight.setInput("rail_length", "2")       # the nominal is now stale on Flight Simulation
    assert not disp.hasNominal and not disp.canRun


def test_six_dof_runs_give_the_ellipse_and_the_ground_paths(chain):
    app, vehicles, flight, disp = chain
    vehicles.load("small")
    flight.setModel(1)
    flight.setInput("wind_from_deg", "90")
    flight.setInput("turbulence_pct", "0")
    flight.compute()
    assert disp.sixDof
    disp.setInput("runs", "5")
    disp.useIllustrative()
    assert disp.inputValues["wind_direction_deg"] == "15"
    disp.run()
    _drain(app, disp, limit=800)
    assert len(disp.scatterSeries) == 1 and disp.scatterSeries[0]["label"] == "95 % ellipse"
    assert any(r["key"] == "apogee_crossrange" for r in disp.spreadModel.rows())


def test_inputs_are_checked_before_a_run(chain):
    _app, vehicles, flight, disp = chain
    vehicles.load("small")
    flight.compute()
    disp.setInput("runs", "1")
    assert not disp.canRun and "run count" in disp.inputHint
    disp.setInput("runs", "2.5")
    assert not disp.canRun and "whole numbers" in disp.inputHint
    disp.setInput("runs", "10")
    disp.setInput("azimuth_deg", "1")         # the pitch plane has no azimuth spread
    assert not disp.canRun and "6-DOF" in disp.inputHint
    disp.clearSpreads()
    assert disp.canRun


def test_the_histogram_counts_every_run_and_the_convergence_band_narrows():
    from rocketforge.engine.vehicle import example_flight_inputs, small_example
    import dataclasses

    v = small_example()
    nominal = dataclasses.replace(example_flight_inputs("small"), turbulence_intensity=0.0)
    d = Dispersion(runs=25, seed=5, thrust_sigma=0.03, vary_gusts=False)
    runs = list(run_dispersion(v, nominal, d))
    s = summarise(runs, None, d)
    h = dispersion_service.histogram(runs, s)
    counts = [p["y"] for p in h["series"][0]["points"][1:-1:2]]
    assert sum(counts) == 25 and h["bins"] == len(counts) == 5
    mean, upper, lower = dispersion_service.convergence(runs)
    assert mean["points"][-1]["y"] == pytest.approx(s.spread("apogee").mean, rel=1e-12)
    width_early = upper["points"][3]["y"] - lower["points"][3]["y"]
    width_late = upper["points"][-1]["y"] - lower["points"][-1]["y"]
    assert width_late < width_early
    assert width_late / 2 == pytest.approx(2 * s.spread("apogee").standard_error, rel=1e-9)


def test_the_risk_rows_state_how_many_flights_they_count():
    blank = dict.fromkeys(DispersionSummary.__dataclass_fields__)
    s = DispersionSummary(**{**blank, "runs": 60, "reached": 29, "stopped": 31, "refused": 0,
                             "clipped": 0, "spreads": (), "low_margin": 3 / 60,
                             "low_rail_speed": 29 / 60, "margin_runs": 60, "rail_runs": 60})
    rows = {r["key"]: r for r in fraction_rows(s, Dispersion(min_rail_speed=20.0))}
    assert rows["low_rail"]["rowValue"] == "29 of 60" and "48.3 %" in rows["low_rail"]["unit"]
    assert rows["low_margin"]["rowValue"] == "3 of 60"
    assert "stopped" in rows["low_margin"]["note"]
