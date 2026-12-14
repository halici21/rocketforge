"""AER-6a Flight Simulation controller and presentation, without QML."""

from __future__ import annotations

import math

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Signal  # noqa: E402

from rocketforge.application.analysis import flight_service  # noqa: E402
from rocketforge.application.analysis.flight_controller import (  # noqa: E402
    FlightController,
    parse_table,
)
from rocketforge.engine.vehicle import EXAMPLE_VEHICLES, example_flight_inputs  # noqa: E402
from rocketforge.engineering.vehicle import analyse_vehicle, simulate_flight  # noqa: E402


class _Source(QObject):
    """The part of Vehicle Stability the controller reads."""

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
def pair():
    source = _Source()
    return source, FlightController(source)


def test_choosing_a_vehicle_seeds_inputs_and_computes_nothing(pair):
    source, c = pair
    assert not c.hasVehicle and not c.canCompute
    source.load("small")
    assert c.hasVehicle and c.canCompute and c.computations == 0
    assert c.inputValues["rail_elevation_deg"] == "85"
    assert c.inputValues["turbulence_pct"] == "10"
    assert c.roughnessPresetIndex == 2          # 5 µm, the optimum paint-sprayed surface
    assert c.statusLabel == "Not computed"


def test_compute_matches_the_engineering_flight_and_playing_computes_nothing(pair):
    source, c = pair
    source.load("small")
    c.compute()
    assert c.computations == 1 and c.hasFlight and c.completed
    direct = simulate_flight(EXAMPLE_VEHICLES["small"](), example_flight_inputs("small")).value
    apogee = next(r for r in c.summaryModel.rows() if r["key"] == "apogee")
    assert float(apogee["rowValue"]) == pytest.approx(direct.apogee, rel=1e-3)
    assert flight_service.FRAME_COUNT <= c.frameCount <= flight_service.FRAME_COUNT + 8
    c.setFrame(c.frameCount - 1)
    assert c.frameZ == pytest.approx(direct.apogee, rel=1e-9)
    assert c.computations == 1
    assert c.statusLabel.startswith("Computed")


def test_an_edit_makes_the_result_stale(pair):
    source, c = pair
    source.load("small")
    c.compute()
    c.setInput("wind_speed", "5")
    assert c.resultStale and c.statusLabel == "Stale — compute again"
    c.setInput("wind_speed", "3")
    assert not c.resultStale


def test_the_stated_table(pair):
    source, c = pair
    source.load("large")
    assert c.sourceIndex == 1 and c.tableReadable
    assert len(parse_table(c.tableText)) == 12
    c.setTable(c.tableText + "\n3.5 0.4 # three numbers")
    assert not c.tableReadable and not c.canCompute
    assert "four numbers" in c.inputHint
    c.setTable("0, 0.4, 10, 0.9   # commas and comments\n1 0.5 10 0.9")
    assert c.tableReadable and c.canCompute


def test_missing_and_non_integer_inputs_are_named(pair):
    source, c = pair
    source.load("small")
    c.setInput("seed", "1.5")
    assert not c.canCompute and "whole number" in c.inputHint
    c.setInput("seed", "2")
    c.setInput("roughness_um", "")
    assert not c.canCompute and "roughness" in c.inputHint
    c.compute()
    assert c.computations == 0 and c.message


def test_thinning_keeps_events_and_alpha_starts_at_rail_exit():
    v = EXAMPLE_VEHICLES["small"]()
    r = flight_service.compute(v, example_flight_inputs("small"), ())
    f = r.solution.value
    frames = flight_service.frames(r)
    times = {round(fr["t"], 9) for fr in frames}
    for e in f.events:
        if e.key == "max_q":      # a polished peak between two samples
            continue
        nearest = min(times, key=lambda t: abs(t - e.time))
        assert nearest == pytest.approx(e.time, abs=1e-9)
    alpha = flight_service.curves(r)["alpha"][0]["points"]
    assert alpha[0]["x"] == pytest.approx(f.rail_exit_time, abs=1e-9)
    assert alpha[0]["y"] == pytest.approx(math.degrees(f.rail_exit_alpha), rel=1e-9)
    assert alpha[-1]["x"] < f.apogee_time
    drag = flight_service.drag_curve(r)
    total = drag[-1]["points"]
    assert all(b["y"] >= a["y"] - 1e-12 for s1, s2 in zip(drag, drag[1:])
               for a, b in zip(s1["points"], s2["points"]))
    assert total[0]["x"] == pytest.approx(0.05)


# ---------------------------------------------------------------- AER-6b


def test_the_six_dof_model_is_one_more_question_and_matches_the_engine(pair):
    import dataclasses

    from rocketforge.engineering.vehicle import simulate_flight_6dof

    source, c = pair
    source.load("small")
    c.compute()
    assert not c.sixDof and c.groundTrack == {} and c.rollCurve == []
    c.setModel(1)
    assert c.modelIndex == 1 and c.statusLabel == "Stale — compute again"
    for key, text in (("launch_azimuth_deg", "30"), ("wind_from_deg", "120"),
                      ("fin_cant_deg", "1"), ("roll_inertia", "0.0003")):
        c.setInput(key, text)
    c.compute()
    assert c.computations == 2 and c.sixDof and c.completed
    vehicle = EXAMPLE_VEHICLES["small"]()
    aft = max(range(len(vehicle.fin_sets)), key=lambda i: vehicle.fin_sets[i].root_leading_edge)
    cants = tuple(math.radians(1.0) if i == aft else 0.0 for i in range(len(vehicle.fin_sets)))
    inputs = dataclasses.replace(example_flight_inputs("small"),
                                 launch_azimuth=math.radians(30.0),
                                 wind_from=math.radians(120.0), fin_cant=cants,
                                 roll_inertia=3e-4)
    direct = simulate_flight_6dof(vehicle, inputs).value
    rows = {r["key"]: r for r in c.summaryModel.rows()}
    assert float(rows["apogee"]["rowValue"]) == pytest.approx(direct.apogee, rel=1e-3)
    assert float(rows["crossrange"]["rowValue"]) == pytest.approx(direct.apogee_crossrange,
                                                                 rel=1e-3)
    assert "max_roll" in rows and "rail_beta" in rows
    # The ground track turns the launch axes to east and north.
    track = c.groundTrack
    end = track["path"][-1]
    psi = math.radians(30.0)
    assert end["x"] == pytest.approx(direct.apogee_downrange * math.sin(psi)
                                     - direct.apogee_crossrange * math.cos(psi), rel=1e-6)
    assert end["z"] == pytest.approx(direct.apogee_downrange * math.cos(psi)
                                     + direct.apogee_crossrange * math.sin(psi), rel=1e-6)
    assert track["windFrom"] == pytest.approx(math.radians(120.0))
    assert len(c.rollCurve[0]["points"]) > 10 and len(c.alphaCurve) == 2
    assert [d["cant"] for d in c.drawing["rear"]] == list(cants)
    c.setFrame(c.frameCount // 2)
    assert c.frameRoll != 0.0 and "β" in c.frameLabel
    titles = [e["title"] for e in c.equationModel.rows()]
    assert "Roll of canted fins" in titles
    assert c.assumptionModel.rows()[0]["text"].startswith("Six degrees")
    assert c.computations == 2


def test_the_pitch_plane_model_ignores_the_six_dof_inputs(pair):
    source, c = pair
    source.load("small")
    c.setInput("wind_from_deg", "90")
    c.setInput("fin_cant_deg", "2")
    c.compute()
    assert c.hasFlight and not c.sixDof
    direct = simulate_flight(EXAMPLE_VEHICLES["small"](), example_flight_inputs("small")).value
    apogee = next(r for r in c.summaryModel.rows() if r["key"] == "apogee")
    assert float(apogee["rowValue"]) == pytest.approx(direct.apogee, rel=1e-3)
    assert not any(r["key"] == "crossrange" for r in c.summaryModel.rows())
