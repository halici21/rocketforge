"""AER-9 Three-Axis Control controller and presentation, without QML."""

from __future__ import annotations

import math

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Signal  # noqa: E402

from rocketforge.application.analysis import three_axis_service as service  # noqa: E402
from rocketforge.application.analysis.control_surface_controller import (  # noqa: E402
    ControlSurfaceController,
)
from rocketforge.application.analysis.controlled_flight_controller import (  # noqa: E402
    ControlledFlightController,
)
from rocketforge.application.analysis.flight_controller import FlightController  # noqa: E402
from rocketforge.application.analysis.pitch_control_controller import (  # noqa: E402
    PitchControlController,
)
from rocketforge.application.analysis.three_axis_controller import (  # noqa: E402
    ThreeAxisController,
)
from rocketforge.engine.vehicle import EXAMPLE_VEHICLES  # noqa: E402
from rocketforge.engineering.vehicle import analyse_vehicle, fly_axes  # noqa: E402
from rocketforge.engineering.vehicle.three_axis import (  # noqa: E402
    AIRFRAME,
    MODES,
    PITCH,
    PITCH_YAW,
    THREE_AXIS,
)


class _Vehicles(QObject):
    resultChanged = Signal()

    def __init__(self):
        QObject.__init__(self)
        self._vehicle = self._key = self._analysis = None

    def load(self, key, vehicle=None):
        self._key, self._vehicle = key, vehicle or EXAMPLE_VEHICLES[key]()
        self._analysis = analyse_vehicle(self._vehicle).value
        self.resultChanged.emit()

    def vehicle(self):
        return self._vehicle

    def analysis(self):
        return self._analysis

    def example(self):
        return self._key

    def sized_flight_seed(self):
        return {}


class Chain:
    def __init__(self, app):
        self.app = app
        self.vehicles = _Vehicles()
        self.flight = FlightController(self.vehicles)
        self.control = ControlSurfaceController(self.vehicles)
        self.pitch = PitchControlController(self.vehicles, self.control)
        self.autopilot = ControlledFlightController(self.vehicles, self.flight, self.control,
                                                    self.pitch)
        self.page = ThreeAxisController(self.vehicles, self.flight, self.control, self.pitch,
                                        self.autopilot)

    def ready(self, key="small"):
        self.vehicles.load(key)
        self.page.computeUpstream()
        assert self.page.ready, self.page.upstreamMessage
        return self.page

    def land(self, count):
        while self.page.busy and self.page.runsDone < count:
            self.app.processEvents()

    def fly(self):
        self.page.run()
        assert self.page.busy
        self.land(len(MODES) + 1)
        return self.page


@pytest.fixture()
def chain(qt_app):
    return Chain(qt_app)


@pytest.fixture(scope="module")
def flown(qt_app):
    """The small example flown once, read by many tests."""
    c = Chain(qt_app)
    c.ready()
    c.fly()
    return c


@pytest.fixture(scope="module")
def large(qt_app):
    c = Chain(qt_app)
    c.ready("large")
    c.fly()
    return c


# -- upstream ----------------------------------------------------------------------


def test_each_missing_step_is_named_in_order(chain):
    page = chain.page
    assert not page.ready and page.upstreamPage == "vehiclestability" and not page.canRun
    chain.vehicles.load("small")
    assert page.upstreamPage == "controlsurface" and page.canComputeUpstream
    chain.control.compute()
    assert page.upstreamPage == "pitchcontrol"
    chain.pitch.compute()
    assert page.ready and page.canRun and page.effectorLabel == "fins"
    chain.flight.setInput("wind_speed", "")
    assert page.upstreamPage == "flightsimulation" and "wind" in page.upstreamMessage
    chain.flight.setInput("wind_speed", "3")
    chain.autopilot.setInput("final_deg", "")
    assert page.upstreamPage == "controlledflight" and not page.canRun
    assert "Controlled Flight" in page.upstreamMessage


def test_nothing_flies_unasked_and_either_flight_model_serves(chain):
    page = chain.ready()
    question = page._question()
    chain.flight.setModel(1)
    assert page.ready and page.canRun and page.started == 0
    assert page._question() == question        # the model toggle belongs to its own page


def test_a_sized_rocket_starts_with_empty_fields(chain):
    page = chain.ready()
    assert page.inputValues["cant_deg"] == "0.5"
    chain.vehicles.load("sized", EXAMPLE_VEHICLES["small"]())
    assert set(page.inputValues.values()) == {""}


# -- inputs ------------------------------------------------------------------------


def test_the_example_is_stated_in_degrees(chain):
    page = chain.ready()
    assert page.inputValues == {
        "wind_from_deg": "90", "cant_deg": "0.5", "roll_inertia": "0.0009", "roll_kp": "0.01",
        "roll_ki": "0.03", "roll_kd": "0", "roll_limit_deg": "5"}
    assert page.lawLabels[page.lawIndex] == "PID, scheduled"


@pytest.mark.parametrize(("key", "text", "words"), [
    ("wind_from_deg", "", "wind direction"),
    ("cant_deg", "", "misalignment"),
    ("cant_deg", "20", "10°"),
    ("roll_kp", "", "roll gains"),
    ("roll_kp", "0", "roll gains"),
    ("roll_limit_deg", "15", "below the panel's 15°"),
    ("roll_inertia", "0", "roll inertia"),
])
def test_a_wrong_input_blocks_the_flight_with_its_reason(chain, key, text, words):
    page = chain.ready()
    page.setInput(key, text)
    assert words in page.inputHint and not page.canRun
    page.run()
    assert page.started == 0 and words in page.message


def test_the_roll_loop_is_shown_beside_its_gains(chain):
    page = chain.ready()
    assert "ζ = 0.97" in page.rollHint
    page.setInput("roll_kp", "1")
    assert "unstable" in page.rollHint and page.canRun      # a stated gain may be a bad one
    page.setInput("roll_kp", "0.001")
    page.setInput("roll_ki", "0")
    assert "no oscillation" in page.rollHint


def test_a_thrust_vector_asks_for_no_roll_gains(large):
    page = large.page
    assert "thrust" in page.rollRefusal and page.rollHint == "" and page.inputHint == ""
    rows = {r["runKey"]: r for r in page.comparisonModel.rows()}
    assert rows[THREE_AXIS]["outcome"] == "not possible here"
    assert rows[THREE_AXIS]["apogee"] == rows[THREE_AXIS]["rollRate"] == "—"
    assert rows[PITCH_YAW]["rollRate"] == "0"               # round-off reads as zero
    assert page.statusLabel == "Flown"
    assert page.selectedKey == PITCH_YAW                    # the refused flight has no picture
    assert len(page.effectorCurves) == 2 and len(page.commandCurves) == 2


# -- the flights -------------------------------------------------------------------


def test_one_flight_lands_per_turn_and_cancel_keeps_it(chain):
    page = chain.ready()
    page.run()
    assert page.busy and page.runsDone == 0 and page.statusLabel == "Flying 1 of 4"
    chain.land(1)
    assert page.runsDone == 1 and page.selectedKey == AIRFRAME
    page.cancel()
    assert not page.busy and page.statusLabel == "Cancelled after 1 of 4" and page.hasResult
    # every statement a flight depends on marks it stale, and taking it back does not
    changes = [
        (page, "cant_deg", "0.6", "0.5"), (page, "wind_from_deg", "80", "90"),
        (page, "roll_kp", "0.02", "0.01"), (chain.flight, "wind_speed", "4", "3"),
        (chain.pitch, "kp", "1.2", "1"), (chain.autopilot, "final_deg", "89", "90")]
    for source, key, new, old in changes:
        assert source.inputValues[key] == old
        source.setInput(key, new)
        assert page.resultStale and page.statusLabel == "Stale — fly again", key
        assert page.hasResult
        source.setInput(key, old)
        assert not page.resultStale, key
    # gains computed anew upstream are another question, though every page is fresh again
    chain.pitch.setInput("kp", "1.2")
    chain.pitch.compute()
    assert page.ready and page.resultStale
    chain.pitch.setInput("kp", "1")
    chain.pitch.compute()
    assert page.ready and not page.resultStale
    page.setLaw(2)
    assert page.resultStale


def test_the_page_shows_the_engineering_numbers(flown):
    page, case = flown.page, flown.page._case
    direct = {r.mode: r for r in fly_axes(case.vehicle, case.inputs, case.control, case.pitch,
                                          case.actuator, case.axes)}
    assert page.statusLabel == "Flown" and page.statusTone == "success"
    rows = {r["runKey"]: r for r in page.comparisonModel.rows()}
    assert tuple(rows) == MODES
    for key, row in rows.items():
        run = direct[key]
        assert float(row["apogee"]) == pytest.approx(run.flight.apogee, abs=0.5)
        assert float(row["drift"]) == pytest.approx(-run.flight.apogee_crossrange, abs=0.5)
        assert float(row["maxError"]) == pytest.approx(math.degrees(run.max_error), rel=5e-3)
        assert float(row["rollRate"]) == pytest.approx(math.degrees(run.max_roll_rate), rel=5e-3)
        assert float(row["qAlpha"]) == pytest.approx(math.degrees(run.max_q_alpha) / 1e3, rel=5e-3)
        if key == AIRFRAME:
            assert row["peakDeflection"] == row["limited"] == "—"
        else:
            assert float(row["peakDeflection"]) == pytest.approx(
                math.degrees(run.peak_deflection), rel=5e-3)


def test_the_charts_keep_every_peak_and_the_samples_are_dropped(flown):
    for curves, peak in ((flown.page.pointingCurves, "max_error"),
                         (flown.page.rollRateCurves, "max_roll_rate")):
        assert [s["runKey"] for s in curves] == list(MODES)
        for v, series in zip(flown.page.views(), curves):
            assert max(abs(p["y"]) for p in series["points"]) == pytest.approx(
                math.degrees(getattr(v.run, peak)), rel=1e-9)
    assert all(v.run.flight.samples == () and len(v.frames) <= service.FRAME_COUNT
               for v in flown.page.views())


def test_the_selected_flight_shows_its_own_axes(flown):
    page = flown.page
    expected = {AIRFRAME: (0, 0, 0), PITCH: (4, 1, 0), PITCH_YAW: (4, 2, 2), THREE_AXIS: (4, 3, 2)}
    for key, counts in expected.items():
        page.select(key)
        assert page.selectedKey == key
        assert (len(page.effectorCurves), len(page.commandCurves),
                len(page.couplingCurves)) == counts
    page.select("guidance")
    assert page.selectedKey == THREE_AXIS and page.started == 1
    keys = {r["key"] for r in page.runRowModel.rows()}
    assert {"critical", "roll_damping", "roll_error", "turned"} <= keys


def test_the_growth_curve_crosses_zero_at_the_critical_rate(flown):
    points = flown.page.growthCurve
    critical = flown.page.criticalRollRateDeg
    below = [p for p in points if p["x"] < 0.99 * critical]
    above = [p for p in points if 1.01 * critical < p["x"] < 1.3 * critical]
    assert critical > 1000.0 and below and above
    assert all(p["y"] < 0.0 for p in below) and all(p["y"] > 0.0 for p in above)


# -- the drawings --------------------------------------------------------------------


def test_the_nose_is_drawn_in_space_not_in_the_turning_body(flown):
    """Seen along the command the size is the pointing error, whatever the roll angle."""
    for v in flown.page.views():
        for f in v.frames[60:400:20]:
            assert math.hypot(f["right"], f["up"]) == pytest.approx(
                math.degrees(f["error"]), rel=1e-9, abs=1e-12)
    # The wind comes from the right, so the stable airframe turns its nose to the right and
    # drifts there, while it also spins through many turns.
    alone = flown.page.views()[0]
    late = [f for f in alone.frames if 3.0 < f["t"] < 8.0]
    assert all(f["right"] > 0.0 for f in late) and alone.frames[-1]["drift"] > 50.0
    assert abs(alone.run.turned) > 5.0 * math.tau


def test_the_panel_forces_add_up_to_the_drawn_arrow(flown):
    """Panel k sits left, up, right, down for k = 1..4 and pushes a quarter turn clockwise."""
    v = flown.page.views()[-1]
    push = ((0.0, 1.0), (1.0, 0.0), (0.0, -1.0), (-1.0, 0.0))      # (right, up) on the screen
    ratios = []
    for f in v.frames[20:400:7]:
        right = sum(p[0] * d for p, d in zip(push, f["panels"]))
        up = sum(p[1] * d for p, d in zip(push, f["panels"]))
        size = math.hypot(right, up)
        if size < 1e-3:
            continue
        drawn = math.hypot(f["forceRight"], f["forceUp"])
        assert f["forceRight"] * size == pytest.approx(right * drawn, abs=1e-9)
        assert f["forceUp"] * size == pytest.approx(up * drawn, abs=1e-9)
        ratios.append(drawn)
    assert len(ratios) > 20 and max(ratios) <= 1.0 + 1e-12


def test_every_vehicle_is_shown_at_one_time(flown):
    page = flown.page
    page.setFrame(200)
    t = page.duration * 200 / (service.FRAME_COUNT - 1)
    rows = page.markerModel.rows()
    assert [r["runKey"] for r in rows] == list(MODES)
    for v, r in zip(page.views(), rows):
        f = service.frame_at(v, t)
        assert (r["mx"], r["mz"], r["nx"], r["ny"]) == (f["drift"], f["z"], f["right"], f["up"])
    assert "pointing error" in page.frameLabel


def test_a_refused_launch_says_why_and_shows_no_flight(chain, monkeypatch):
    page = chain.ready()

    def refuse(_case):
        raise ValueError("the launch is outside the model")
        yield   # a generator, like the real one

    monkeypatch.setattr(service, "fly", refuse)
    page.run()
    chain.land(1)
    assert page.statusLabel == "Refused" and page.statusTone == "error"
    assert page.message == "the launch is outside the model" and not page.hasResult


# -- teaching text -----------------------------------------------------------------


def test_the_equations_follow_the_effector_and_the_law(flown, large):
    small = {r["title"]: r for r in flown.page.equationModel.rows()}
    big = {r["title"]: r for r in large.page.equationModel.rows()}
    assert "Roll control" in small and "Roll control" not in big
    assert "Four panels, three commands" in small and "One gimbal, two commands" in big
    assert "K_p = 1," in small["Pitch and yaw use one law"]["substituted"]
    critical = f"{flown.page.criticalRollRateDeg:.4g}°/s"
    assert critical in small["Roll couples pitch and yaw"]["substituted"]


def test_the_limits_of_the_model_are_stated(flown):
    text = " ".join(r["text"] for r in flown.page.assumptionModel.rows())
    for words in ("Perfect sensors", "no induced roll", "subsonic", "not modelled", "Rigid body",
                  "launch plane"):
        assert words in text
