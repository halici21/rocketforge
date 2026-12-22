"""AER-12: the PID Design page's controller and Pitch Control's computation in turns."""

from __future__ import annotations

import math

import pytest

pytest.importorskip("PySide6")

from test_motor_loop_controller import Chain, read  # noqa: E402  (same directory)

from rocketforge.application.analysis import pid_design_service as service  # noqa: E402
from rocketforge.application.analysis.pid_design_controller import (  # noqa: E402
    PidDesignController,
)


class Pages(Chain):
    def __init__(self, app):
        super().__init__(app)
        self.design = PidDesignController(self.vehicles, self.pitch)

    def designed(self, key="small", motor=0):
        self.ready(key)
        self.design.setMotor(motor)
        self.design.compute()
        assert self.design.hasDesign, self.design.message
        return self.design


@pytest.fixture()
def pages(qt_app):
    return Pages(qt_app)


@pytest.fixture(scope="module")
def shown(qt_app):
    """One design with the servo; tests may change what it shows, not its inputs."""
    p = Pages(qt_app)
    p.designed(motor=1)
    return p


def area(polygon):
    x, y = polygon[::2], polygon[1::2]
    return abs(sum(x[i - 1] * y[i] - x[i] * y[i - 1] for i in range(len(x)))) / 2.0


# -- inputs and states ---------------------------------------------------------------------------


def test_the_page_says_what_is_missing(pages):
    d = pages.design
    assert not d.canCompute and "Vehicle Stability" in d.upstreamMessage
    d.compute()
    assert d.message and not d.hasResult and d.computations == 0
    pages.ready()
    assert d.canCompute and d.upstreamMessage == ""
    assert d.inputValues == {"integral_time": "2", "sensitivity_limit": "2"}
    assert d.caseLabel == "Fins · t 0.5 s · step 5°"
    pages.pitch.setInput("step_deg", "")
    assert not d.canCompute and "attitude step" in d.upstreamMessage


def test_an_empty_or_a_refused_input(pages):
    pages.ready()
    d = pages.design
    d.setInput("integral_time", "")
    assert not d.canCompute and "T_i" in d.inputHint
    d.setInput("integral_time", "abc")
    d.setInput("integral_time", "nan")
    assert d.inputValues["integral_time"] == ""
    d.setInput("integral_time", "2")
    d.setInput("sensitivity_limit", "0.9")
    d.compute()
    assert d.hasResult and not d.hasDesign and d.statusLabel == "Refused"
    assert d.statusTone == "error" and d.mapDrawing == {} and d.walkCount == 0
    d.pick(0.1, 0.0)
    d.walkTo(3)
    d.show("stated")
    d.useGains()
    assert d.shownPoint == {} and d.nyquistCurve == [] and not d.canUse


def test_gains_are_not_needed_to_design(pages):
    pages.ready()
    for key in ("kp", "ki", "kd", "theta_max_deg"):
        pages.pitch.setInput(key, "")
    d = pages.design
    d.compute()
    assert d.hasDesign and d.shown == "design" and set(d.points) == {"design"}
    assert [r["ms"] for r in read(d.loopModel) if r["key"] in ("stated", "lqr")] == ["—", "—"]
    assert not pages.pitch.canCompute
    d.useGains()
    assert pages.pitch.inputValues["kp"] == "0.542"


def test_the_result_goes_stale_with_the_pages_it_came_from(pages):
    d = pages.designed()
    assert d.statusLabel == "Designed" and d.statusTone == "success"
    for change, back in ((lambda: pages.pitch.setInput("time", "0.6"),
                          lambda: pages.pitch.setInput("time", "0.5")),
                         (lambda: d.setInput("sensitivity_limit", "1.5"),
                          lambda: d.setInput("sensitivity_limit", "2")),
                         (lambda: d.setMotor(1), lambda: d.setMotor(0))):
        change()
        assert d.resultStale and d.statusTone == "warning" and not d.canUse
        back()
        assert not d.resultStale
    # the gust and the reading order of Pitch Control do not matter here
    pages.pitch.setInput("gust", "7")
    assert not d.resultStale


def test_the_motor_choice_is_the_one_of_pitch_control(pages):
    pages.ready()
    pages.design.setMotor(2)
    assert pages.pitch.motorIndex == pages.design.motorIndex == 2
    pages.pitch.setMotor(1)
    assert pages.design.motorIndex == 1
    pages.vehicles.load("large")
    pages.control.compute()
    assert not pages.design.canCompute and "gimbal" in pages.design.inputHint


def test_a_new_vehicle_brings_its_own_integral_time(pages):
    pages.ready()
    pages.design.setInput("integral_time", "0.5")
    pages.ready("large")
    assert pages.design.inputValues["integral_time"] == "2"


# -- what is on show -----------------------------------------------------------------------------


def test_a_pick_is_evaluated_and_clamped_to_the_map(shown):
    d = shown.design
    d.pick(0.1, 0.002)
    assert d.shown == "picked" and d.shownPoint == {"kp": 0.1, "kd": 0.002}
    assert d.walkIndex == -1 and d.shownStable
    row = next(r for r in read(d.loopModel) if r["key"] == "picked")
    assert (row["kp"], row["ki"], row["kd"]) == ("0.1", "0.05", "0.002")
    d.pick(1e9, 1e9)
    assert d.shownPoint == {"kp": d.mapDrawing["kpMax"], "kd": d.mapDrawing["kdMax"]}
    assert not d.shownStable and d.shownLabel.endswith("unstable") and not d.canUse
    d.pick(-1.0, -1.0)
    assert d.shownPoint["kp"] > 0.0 and d.shownPoint["kd"] == 0.0
    before = d.shownPoint
    d.pick(math.nan, 0.0)
    assert d.shownPoint == before
    assert d.computations == 1


def test_the_walk_evaluates_each_stop_once(shown, monkeypatch):
    d, calls = shown.design, []
    real = service.evaluate
    monkeypatch.setattr(service, "evaluate", lambda *a: calls.append(a) or real(*a))
    for index in (3, 4, 3, 4):
        d.walkTo(index)
        assert d.walkIndex == index and d.shown == "picked"
    assert len(calls) == 2
    d.walkTo(d.walkCount)
    d.walkTo(-1)
    assert d.walkIndex == 4
    kp = [p["x"] for p in d.mapDrawing["ridge"]]
    assert d.shownPoint["kp"] == kp[4] and len(kp) == d.walkCount


def test_show_switches_between_stored_loops(shown):
    d = shown.design
    d.pick(0.1, 0.002)
    d.show("stated")
    assert d.shown == "stated" and not d.shownStable and not d.canUse
    d.show("design")
    assert d.shownPoint == d.points["design"] and d.canUse
    d.show("nothing")
    assert d.shown == "design"


def test_the_curves_are_those_of_the_shown_loop(shown):
    d = shown.design
    d.show("design")
    near = math.hypot(1.0 + d.nearest["x"], d.nearest["y"])
    assert near == pytest.approx(1.0 / d.sensitivityLimit, abs=0.01)
    curve = d.nyquistCurve
    assert 100 < len(curve) < 800 and all(math.hypot(p["x"], p["y"]) <= 12.01 for p in curve)
    assert abs(curve[-1]["x"]) + abs(curve[-1]["y"]) < 0.05
    r = d.shownResponse
    assert r["theta"][0] == {"x": 0.0, "y": 0.0} and r["theta"][-1]["x"] <= d.window * 1.001
    report = shown.design.result().solution.value.designed
    inside = [v for t, v in zip(report.time, report.theta) if t <= d.window]
    assert max(p["y"] for p in r["theta"]) == pytest.approx(5.0 * max(inside), rel=1e-3)
    assert 100 < len(r["theta"]) == len(r["delta"]) < 900
    assert d.statedResponse["theta"][-1]["x"] < d.window      # it ran away


def test_use_states_the_gains_on_pitch_control(pages):
    d = pages.designed(motor=1)
    assert not next(r for r in read(d.loopModel) if r["key"] == "stated")["stable"]
    d.useGains()
    assert {k: pages.pitch.inputValues[k] for k in ("kp", "ki", "kd")} == {
        "kp": "0.23", "ki": "0.115", "kd": "0.00453"}
    assert not d.resultStale and d.computations == 1 and d.mapDrawing["kpMax"] > 0
    stated = next(r for r in read(d.loopModel) if r["key"] == "stated")
    assert stated["stable"] and stated["ms"] == "2.00"
    assert "STATED_GAINS_UNSTABLE" not in [r["code"] for r in read(d.diagnosticModel)]
    pages.pitch.compute()
    assert pages.pitch.hasResult and "MOTOR_LOOP_UNSTABLE" not in [
        x.code for x in pages.pitch.result().solution.diagnostics
        if "PID" in x.message]


# -- the drawing and the text ----------------------------------------------------------------------


def test_the_regions_cover_what_the_map_says(shown):
    m, drawing = shown.design.result().solution.value.design.map, shown.design.mapDrawing
    cell = m.kp[1] * m.kd[1]
    whole = cell * (len(m.kp) - 1) * (len(m.kd) - 1)
    for key, level in (("stable", 0.0), ("within", 0.5), ("calm", 0.8)):
        share = sum(v >= level for row in m.distance for v in row) / (len(m.kp) * len(m.kd))
        covered = sum(area(p) for p in drawing[key]) / whole
        assert covered == pytest.approx(share, abs=0.02), key
    assert drawing["statedEdge"] and all(len(e) == 4 for e in drawing["statedEdge"])


def test_a_cell_is_cut_where_the_value_passes_the_level():
    kp, kd = (0.0, 1.0), (0.0, 1.0)
    distance = ((0.0, 0.0), (1.0, 1.0))
    (polygon,) = service._region(kp, kd, distance, 0.25)
    assert area(polygon) == pytest.approx(0.75)
    ((x0, y0, x1, y1),) = service._edge(kp, kd, distance, 0.25)
    assert (x0, x1) == (0.25, 0.25) and sorted((y0, y1)) == [0.0, 1.0]


def test_rows_equations_and_notes(shown):
    d = shown.design
    rows = {r["key"]: r for r in read(d.resultModel)}
    assert rows["behind"]["rowValue"] == "DC servo"
    assert float(rows["ms"]["rowValue"]) == pytest.approx(2.0, abs=0.01)
    assert float(rows["phase_floor"]["rowValue"]) == pytest.approx(28.96, abs=0.05)
    assert float(rows["first_command"]["rowValue"]) == pytest.approx(1.151, abs=0.002)
    titles = [e["title"] for e in read(d.equationModel)]
    assert len(titles) == 6 and "What the servo adds to G" in titles
    table = {r["key"]: r for r in read(d.loopModel)}
    assert table["stated"]["ms"] == "unstable" and table["stated"]["gm"] == "—"
    assert table["design"]["gm"] == "2.46" and table["design"]["pm"] == "53"
    assert len(read(d.assumptionModel)) == 5


# -- Pitch Control in turns -------------------------------------------------------------------


def test_pitch_control_computes_in_turns_and_gets_the_same(pages):
    pages.ready()
    p = pages.pitch
    p.setMotor(1)
    p.compute()
    whole, before = p.result().solution, p.computations
    p.start()
    assert p.busy and p.statusLabel == "Computing" and not p.canCompute
    under_way = p._steps
    p.start()                                     # a second click changes nothing
    assert p._steps is under_way and p.message == ""
    turns = 0
    while p.busy:
        pages.app.processEvents()
        turns += 1
        assert turns < 5000
    assert turns > 5 and p.computations == before + 1
    assert p.result().solution.value.responses == whole.value.responses
    assert not p.resultStale and p.canCompute


def test_an_input_changed_during_the_computation_leaves_it_stale(pages):
    pages.ready()
    p = pages.pitch
    before = p.computations
    p.start()
    p.setInput("kp", "0.9")
    while p.busy:
        pages.app.processEvents()
    assert p.hasResult and p.resultStale
    p.start()
    p.compute()                                   # the synchronous one takes over
    assert not p.busy and not p.resultStale and p.computations == before + 2
