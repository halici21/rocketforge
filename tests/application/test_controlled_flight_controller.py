"""AER-8 Controlled Flight controller and presentation, without QML."""

from __future__ import annotations

import dataclasses
import math

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Signal  # noqa: E402

from rocketforge.application.analysis import controlled_flight_service as service  # noqa: E402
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
from rocketforge.engine.vehicle import EXAMPLE_VEHICLES  # noqa: E402
from rocketforge.engineering.vehicle import analyse_vehicle, fly_controllers  # noqa: E402
from rocketforge.engineering.vehicle.controlled_flight import (  # noqa: E402
    CONTROLLERS,
    LQR,
    LQR_SCHEDULED,
    PID_SCHEDULED,
    UNCONTROLLED,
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
        self.page = ControlledFlightController(self.vehicles, self.flight, self.control, self.pitch)

    def ready(self, key="small", vehicle=None):
        self.vehicles.load(key, vehicle)
        self.page.computeUpstream()
        assert self.page.ready, self.page.upstreamMessage
        return self.page

    def fly(self, limit=200):
        self.page.run()
        for _ in range(limit):
            if not self.page.busy:
                return self.page
            self.app.processEvents()
        raise AssertionError("the flights did not finish")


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


# -- upstream ----------------------------------------------------------------------


def test_each_missing_step_is_named_in_order(chain):
    page = chain.page
    assert not page.ready and page.upstreamPage == "vehiclestability"
    assert page.statusLabel == "Not flown" and not page.canRun and not page.canComputeUpstream
    chain.vehicles.load("small")
    assert page.upstreamPage == "controlsurface" and page.canComputeUpstream
    assert "Control Surfaces and Pitch Control" in page.upstreamMessage
    chain.control.compute()
    assert page.upstreamPage == "pitchcontrol" and page.canComputeUpstream
    chain.pitch.compute()
    assert page.ready and page.upstreamPage == "" and page.canRun
    assert page.effectorLabel == "fins"


def test_one_press_computes_only_what_is_missing(chain):
    chain.vehicles.load("small")
    chain.control.compute()
    chain.page.computeUpstream()
    assert (chain.control.computations, chain.pitch.computations) == (1, 1)
    assert chain.page.ready
    chain.page.computeUpstream()                       # nothing is missing: nothing happens
    assert (chain.control.computations, chain.pitch.computations) == (1, 1)


def test_no_computed_flight_is_needed_and_nothing_flies_unasked(chain):
    page = chain.ready()
    assert not chain.flight.hasResult and page.canRun and page.started == 0


def test_a_six_dof_launch_is_refused(chain):
    page = chain.ready()
    chain.flight.setModel(1)
    assert not page.ready and not page.canRun and page.upstreamPage == "flightsimulation"
    assert "6-DOF" in page.upstreamMessage and not page.canComputeUpstream


def test_an_incomplete_launch_is_refused_with_its_reason(chain):
    page = chain.ready()
    chain.flight.setInput("wind_speed", "")
    assert page.upstreamPage == "flightsimulation"
    assert "wind" in page.upstreamMessage


def test_a_sized_rocket_starts_with_empty_fields(chain):
    chain.ready()
    assert chain.page.inputValues["turn_start"] == "0.5"
    chain.vehicles.load("sized", EXAMPLE_VEHICLES["small"]())
    assert set(chain.page.inputValues.values()) == {""}
    assert not chain.page.canRun


# -- inputs ------------------------------------------------------------------------


def test_the_example_autopilot_is_stated_in_degrees(chain):
    values = chain.ready("large").inputValues
    assert values == {"turn_start": "8", "turn_rate_deg": "1", "final_deg": "88",
                      "schedule_limit": "3", "tracking_gain": "0.5"}


@pytest.mark.parametrize(("key", "text", "words"), [
    ("turn_rate_deg", "", "State the turn"),
    ("turn_rate_deg", "0", "turn rate above zero"),
    ("final_deg", "95", "at most 90°"),
    ("schedule_limit", "0.5", "schedule factor of 1 or more"),
])
def test_a_wrong_input_blocks_the_flight_with_its_reason(chain, key, text, words):
    page = chain.ready()
    page.setInput(key, text)
    assert words in page.inputHint and not page.canRun
    page.run()
    assert page.started == 0 and words in page.message


def test_the_anti_windup_gain_may_stay_empty(chain):
    page = chain.ready()
    page.setInput("tracking_gain", "")
    assert page.inputHint == "" and page.canRun


def test_text_that_is_no_number_changes_nothing(chain):
    page = chain.ready()
    page.setInput("final_deg", "up")
    assert page.inputValues["final_deg"] == "90"


# -- the flights -------------------------------------------------------------------


def test_one_flight_lands_per_turn_and_cancel_keeps_it(chain):
    page = chain.ready()
    page.run()
    assert page.busy and page.runsDone == 0 and page.statusLabel == "Flying 1 of 5"
    while page.runsDone == 0:
        chain.app.processEvents()
    assert page.runsDone == 1 and page.busy
    assert page.selectedKey == UNCONTROLLED            # the chosen one has not landed yet
    page.cancel()
    assert not page.busy and page.statusLabel == "Cancelled after 1 of 5" and page.hasResult
    for _ in range(5):
        chain.app.processEvents()
    assert page.runsDone == 1


def test_the_page_shows_the_engineering_numbers(flown):
    page, case = flown.page, flown.page._case
    direct = {r.controller: r for r in fly_controllers(
        case.vehicle, case.inputs, case.control, case.pitch, case.actuator, case.autopilot)}
    assert page.statusLabel == "Flown" and page.statusTone == "success"
    rows = {r["runKey"]: r for r in page.comparisonModel.rows()}
    assert tuple(rows) == CONTROLLERS
    for key, row in rows.items():
        run = direct[key]
        assert float(row["apogee"]) == pytest.approx(run.flight.apogee, abs=0.5)
        assert float(row["maxError"]) == pytest.approx(math.degrees(run.max_error), rel=5e-3)
        assert float(row["qAlpha"]) == pytest.approx(math.degrees(run.max_q_alpha) / 1e3, rel=5e-3)
        if key == UNCONTROLLED:
            assert row["peakDeflection"] == row["travel"] == row["limited"] == "—"
        else:
            assert float(row["peakDeflection"]) == pytest.approx(
                math.degrees(run.peak_deflection), rel=5e-3)
            assert float(row["travel"]) == pytest.approx(math.degrees(run.travel), rel=5e-3)


def test_the_charts_keep_every_peak(flown):
    """The thinned error curve reaches the engineering maximum, not a smaller one."""
    peaks = {v.key: math.degrees(v.run.max_error) for v in flown.page.views()}
    for series in flown.page.errorCurves:
        drawn = max(abs(p["y"]) for p in series["points"])
        assert drawn == pytest.approx(peaks[series["runKey"]], rel=1e-12)
        assert len(series["points"]) <= 4 * service.BUCKETS
        xs = [p["x"] for p in series["points"]]
        assert xs == sorted(xs)


def test_thinning_keeps_the_ends_and_the_extremes():
    points = [(0.01 * i, 0.0) for i in range(3000)]
    points[1234], points[2001] = (12.34, 9.0), (20.01, -7.0)
    out = [(p["x"], p["y"]) for p in service._envelope(points)]
    assert out[0] == points[0] and out[-1] == points[-1]
    assert (12.34, 9.0) in out and (20.01, -7.0) in out and len(out) <= 4 * service.BUCKETS
    short = points[:10]
    assert [(p["x"], p["y"]) for p in service._envelope(short)] == short


def test_the_samples_are_not_kept(flown):
    assert all(v.run.flight.samples == () for v in flown.page.views())
    assert all(len(v.frames) <= service.FRAME_COUNT for v in flown.page.views())


def test_each_chart_has_the_flights_it_should(flown):
    page = flown.page

    def keys(curves):
        return [s["runKey"] for s in curves]

    controlled = list(CONTROLLERS[1:])
    assert keys(page.attitudeCurves) == ["command", *CONTROLLERS]
    assert keys(page.errorCurves) == list(CONTROLLERS)
    assert keys(page.dampingCurves) == list(CONTROLLERS)
    assert keys(page.deflectionCurves) == keys(page.authorityCurves) == controlled
    assert keys(page.scheduleCurves) == [PID_SCHEDULED, "effectiveness"]


def test_the_schedule_undoes_the_effectiveness(flown):
    """s = min(s_max, 1 / (mu / mu_design)) on the drawn points themselves."""
    s, mu = (c["points"] for c in flown.page.scheduleCurves)
    factor = {p["x"]: p["y"] for p in s}
    compared = 0
    for p in mu:
        if p["x"] in factor:
            assert factor[p["x"]] == pytest.approx(min(5.0, 1.0 / p["y"]), rel=1e-9)
            compared += 1
    assert compared > 100


def test_the_authority_share_is_alpha_over_the_balanced_alpha(flown):
    v = next(v for v in flown.page.views() if v.key == LQR)
    point = max(v.run.loop, key=lambda p: p.alpha / p.trim_alpha)
    drawn = next(s for s in flown.page.authorityCurves if s["runKey"] == LQR)["points"]
    assert max(p["y"] for p in drawn) == pytest.approx(point.alpha / point.trim_alpha, rel=1e-12)


# -- the player --------------------------------------------------------------------


def test_every_vehicle_is_shown_at_one_time(flown):
    page = flown.page
    page.setFrame(0)
    assert all(r["mz"] == 0.0 for r in page.markerModel.rows())
    page.setFrame(200)
    t = page.duration * 200 / (service.FRAME_COUNT - 1)
    step = page.duration / (service.FRAME_COUNT - 1)
    rows = page.markerModel.rows()
    assert [r["runKey"] for r in rows] == list(CONTROLLERS)
    for v, r in zip(page.views(), rows):
        f = service.frame_at(v, t)
        assert abs(f["t"] - t) <= step and r["mz"] == f["z"] and r["theta"] == f["theta"]


def test_a_flight_that_has_ended_stays_where_it_ended(flown):
    v = flown.page.views()[0]
    assert service.frame_at(v, v.times[-1] + 5.0) == v.frames[-1]
    assert service.frame_at(v, -1.0) == v.frames[0]


def test_selecting_a_flight_changes_the_rows_and_computes_nothing(flown):
    page = flown.page
    page.setFrame(40)
    page.select(LQR)
    assert page.selectedKey == LQR and page.frameLabel.startswith("LQR · t ")
    lqr = {r["key"] for r in page.runRowModel.rows()}
    page.select(LQR_SCHEDULED)
    assert {r["key"] for r in page.runRowModel.rows()} - lqr == {"table"}
    page.select(UNCONTROLLED)
    assert "deflection" not in {r["key"] for r in page.runRowModel.rows()}
    page.select("guidance")
    assert page.selectedKey == UNCONTROLLED and page.started == 1
    page.select(PID_SCHEDULED)


def test_the_frame_carries_the_command_the_panel_follows(flown):
    page = flown.page
    page.select(LQR)
    v = next(v for v in page.views() if v.key == LQR)
    lagging = max(v.frames, key=lambda f: abs(f["wanted"] - f["delta"]))
    assert abs(lagging["wanted"] - lagging["delta"]) > math.radians(0.1)
    assert all(abs(f["wanted"]) <= page._case.pitch.deflection_limit + 1e-12 for f in v.frames)
    page.select(PID_SCHEDULED)


# -- stale, lost and refused -------------------------------------------------------


def test_every_upstream_change_makes_the_flights_stale(chain):
    page = chain.ready()
    page.run()
    while page.runsDone == 0:
        chain.app.processEvents()
    page.cancel()
    assert not page.resultStale
    changes = [
        (page, "schedule_limit", "4", "5"),
        (chain.flight, "wind_speed", "4", "3"),
        (chain.pitch, "kp", "1.2", "1"),
        (chain.control, "bandwidth", "6", "8"),
    ]
    for source, key, new, old in changes:
        assert source.inputValues[key] == old
        source.setInput(key, new)
        assert page.resultStale and page.statusLabel == "Stale — fly again", key
        assert page.hasResult                          # the old flights stay, marked stale
        source.setInput(key, old)
        assert not page.resultStale, key


def test_an_airframe_that_cannot_fly_alone_flies_controlled(chain):
    """Fins of 40 % span put the CP ahead of the CG: lost alone, held by every controller."""
    v = EXAMPLE_VEHICLES["small"]()
    small_fins = tuple(dataclasses.replace(f, span=0.4 * f.span) for f in v.fin_sets)
    chain.ready("small", dataclasses.replace(v, fin_sets=small_fins))
    page = chain.fly()
    rows = {r["runKey"]: r for r in page.comparisonModel.rows()}
    assert rows[UNCONTROLLED]["outcome"].startswith("lost control at 1.0")
    assert rows[UNCONTROLLED]["apogee"] == "—" and rows[UNCONTROLLED]["tone"] == "error"
    for key in CONTROLLERS[1:]:
        assert rows[key]["outcome"].startswith("apogee") and float(rows[key]["maxError"]) < 1.5
    assert page.statusLabel == "Flown, with warnings" and page.statusTone == "warning"
    page.select(UNCONTROLLED)
    shown = {r["key"]: r["rowValue"] for r in page.runRowModel.rows()}
    assert shown["apogee"] == shown["max_q"] == "Unresolved"
    # what a flight reached before it ended early is a lower bound, and says so
    assert shown["max_error"].startswith("≥ ") and rows[UNCONTROLLED]["qAlpha"].startswith("≥ ")
    assert not rows[PID_SCHEDULED]["qAlpha"].startswith("≥")


def test_losing_the_airframe_alone_is_a_result_and_not_a_warning(flown, monkeypatch):
    def outcome(run):
        return ("lost", "error") if run.controller == UNCONTROLLED else ("apogee", "success")

    monkeypatch.setattr(service, "outcome", outcome)
    assert flown.page.statusLabel == "Flown"
    monkeypatch.setattr(service, "outcome", lambda run: ("apogee, with warnings", "warning"))
    assert flown.page.statusLabel == "Flown, with warnings"


def test_a_refused_launch_says_why_and_shows_no_flight(chain, monkeypatch):
    """A refusal that only the first flight can give."""
    page = chain.ready()

    def refuse(_case):
        raise ValueError("the launch is outside the model")
        yield   # a generator, like the real one

    monkeypatch.setattr(service, "fly", refuse)
    page.run()
    while page.busy:
        chain.app.processEvents()
    assert page.statusLabel == "Refused" and page.statusTone == "error"
    assert page.message == "the launch is outside the model" and not page.hasResult


# -- teaching text -----------------------------------------------------------------


def test_the_equations_carry_this_flight(flown):
    rows = {r["title"]: r for r in flown.page.equationModel.rows()}
    assert len(rows) == 9
    assert "t₀ = 0.5 s" in rows["The attitude command"]["substituted"]
    assert "k_t = 0.5 /s" in rows["Integral part with tracking anti-windup"]["substituted"]
    table = next(v for v in flown.page.views() if v.key == LQR_SCHEDULED).run.table
    assert f"{len(table.times)} rows" in rows["LQR with a gain table"]["substituted"]


def test_the_limits_of_the_model_are_stated(flown):
    text = " ".join(r["text"] for r in flown.page.assumptionModel.rows())
    for words in ("Perfect sensors", "Pitch plane only", "not modelled", "not guidance",
                  "Rigid body", "in advance"):
        assert words in text
