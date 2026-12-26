"""AER-7 Vehicle Sizing controller, its rows and the hand-over, without QML.

The real VehicleStabilityController receives the sized rocket and the real
Vehicle pages read it there, as in the application.
"""

from __future__ import annotations

import math
import re
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication  # noqa: E402

from rocketforge.application.analysis import vehicle_sizing_service as service  # noqa: E402
from rocketforge.application.analysis.control_surface_controller import (  # noqa: E402
    ControlSurfaceController,
)
from rocketforge.application.analysis.fin_design_controller import (  # noqa: E402
    FinDesignController,
)
from rocketforge.application.analysis.flight_controller import FlightController  # noqa: E402
from rocketforge.application.analysis.pitch_control_controller import (  # noqa: E402
    PitchControlController,
)
from rocketforge.application.analysis.vehicle_sizing_controller import (  # noqa: E402
    VehicleSizingController,
)
from rocketforge.application.analysis.vehicle_stability_controller import (  # noqa: E402
    VehicleStabilityController,
)
from rocketforge.engine.vehicle import EXAMPLE_SIZING  # noqa: E402
from rocketforge.engineering.vehicle import size_vehicle  # noqa: E402


@pytest.fixture()
def pair(qt_app):
    """The trade's timer needs the application; the shared one is a QGuiApplication."""
    target = VehicleStabilityController()
    return target, VehicleSizingController(target)


def _rows(model) -> dict[str, dict]:
    names = {bytes(v).decode(): k for k, v in model.roleNames().items()}
    out = {}
    for i in range(model.rowCount()):
        row = {n: model.data(model.index(i, 0), r) for n, r in names.items()}
        out[row.get("key", i)] = row
    return out


def _fields(c) -> dict[str, dict]:
    return {k: v for group in ("Mission", "Propulsion", "Body", "Tail fins, in diameters", "Drag")
            for k, v in _rows(c.fieldModel(group)).items()}


# -- statements -------------------------------------------------------------------


def test_nothing_is_stated_and_nothing_is_computed_at_the_start(pair):
    _, c = pair
    assert c.statusLabel == "Not sized" and not c.canSize and not c.hasResult
    assert c.inputHint.startswith("State: Payload mass, Payload bay length")
    assert all(r["fieldText"] == "" for r in _fields(c).values())
    c.size()
    assert c.computations == 0 and not c.hasResult


@pytest.mark.parametrize("key", sorted(EXAMPLE_SIZING))
def test_an_example_fills_the_fields_that_describe_it(pair, key):
    _, c = pair
    c.loadExample(key)
    assert c.canSize and c.computations == 0 and c.exampleKey == key
    made, meant = c._inputs(), EXAMPLE_SIZING[key]()
    for part in ("mission", "propulsion", "body", "fins"):
        for name in type(getattr(meant, part)).__dataclass_fields__:
            want = getattr(getattr(meant, part), name)
            got = getattr(getattr(made, part), name)
            assert got == (pytest.approx(want) if isinstance(want, float) else want), name
    assert made.drag_source == meant.drag_source and made.drag_table == meant.drag_table
    assert made.fin_profile == meant.fin_profile


def test_a_field_reads_display_units_and_ignores_text_that_is_no_number(pair):
    _, c = pair
    c.loadExample("small")
    c.setInput("diameter", "60")
    c.setInput("structure_cg", "55")
    made = c._inputs()
    assert made.body.diameter == pytest.approx(0.060)
    assert made.body.structure_cg == pytest.approx(0.55)
    c.setInput("diameter", "wide")
    c.setInput("diameter", "nan")
    assert _fields(c)["diameter"]["fieldText"] == "60"
    c.setInput("payload_mass", "")
    assert not c.canSize and c.inputHint == "State: Payload mass."


def test_the_roughness_belongs_to_the_estimate_and_the_table_to_the_table(pair):
    _, c = pair
    c.loadExample("small")
    assert "roughness" in _fields(c) and not c.dragIsTable
    c.setDragSource(1)
    assert "roughness" not in _fields(c) and c.dragIsTable
    c.setDragTable("0 0.5\n1, 0.6\n\n2; 0.5")
    assert c._inputs().drag_table == ((0.0, 0.5), (1.0, 0.6), (2.0, 0.5))
    assert c._inputs().roughness is None and c._inputs().fin_profile is None
    c.setDragTable("0 0.5 7")
    assert not c.canSize and "two numbers" in c.inputHint


# -- sizing ---------------------------------------------------------------------------


def test_the_drag_free_cards_agree_with_each_other_at_a_high_site(pair):
    # The printed exhaust velocity, burn time and mass ratio must give the printed apogee.
    _, c = pair
    c.loadExample("large")
    c.setInput("site_altitude", "1500")
    c.size()
    cards = {r["title"]: r["substituted"] for r in _rows(c.equationModel).values()}
    c_s, ratio = (float(x) for x in re.match(r"(\S+) ln (\S+) =",
                                             cards["Speed at burnout, no drag"]).groups())
    burn = float(re.search(r"= (\S+) s$", cards["Thrust and burn time"]).group(1))
    printed = float(cards["Apogee, no drag"].split(" m ")[0])
    assert 2350.0 < c_s < 2750.0
    g = 9.80
    speed = c_s * math.log(ratio) - g * burn
    apogee = (c_s * burn * (1.0 - math.log(ratio) / (ratio - 1.0)) - g * burn ** 2 / 2.0
              + speed ** 2 / (2.0 * g))
    assert apogee == pytest.approx(printed, rel=3e-3)


def test_the_rows_are_the_engineering_result(pair):
    _, c = pair
    c.loadExample("large")
    c.size()
    s = size_vehicle(EXAMPLE_SIZING["large"]()).value
    rows = _rows(c.summaryModel)
    for key, want in (("liftoff_mass", s.trial.liftoff_mass),
                      ("propellant_mass", s.trial.propellant_mass),
                      ("thrust", s.trial.thrust / 1e3), ("diameter", 1e3 * s.trial.diameter),
                      ("length", 1e3 * s.trial.length), ("span", 1e3 * s.trial.span),
                      ("burnout_altitude", s.ascent.burnout.altitude),
                      ("max_q", s.ascent.max_q / 1e3), ("apogee", s.ascent.apogee),
                      ("exit_diameter", 1e3 * math.sqrt(4 * s.trial.exit_area / math.pi))):
        assert float(rows[key]["rowValue"]) == pytest.approx(want, rel=6e-4), key
        assert "e" not in rows[key]["rowValue"]
    assert c.statusLabel == "Sized with warnings" and c.computations == 1
    shares = [r["share"] for r in _rows(c.budgetModel).values()]
    assert sum(shares) == pytest.approx(1.0, abs=1e-3)
    # a drag table cannot be flown by Flight Simulation, and the page says so
    assert "check_apogee" not in _rows(c.checkModel)
    assert "FLIGHT_CHECK_NOT_RUN" in {r["code"] for r in _rows(c.diagnosticModel).values()}


def test_the_small_rocket_is_flown_again_by_flight_simulation(pair):
    _, c = pair
    c.loadExample("small")
    c.size()
    checks = _rows(c.checkModel)
    assert abs(float(checks["check_difference"]["rowValue"])) < 0.1
    assert float(checks["check_apogee"]["rowValue"]) == pytest.approx(1000.0, rel=1e-3)
    assert float(checks["ideal_apogee"]["rowValue"]) > 1000.0


def test_a_supersonic_rocket_is_not_flown_again_and_the_page_says_why(pair):
    _, c = pair
    c.loadExample("small")
    c.setInput("target_apogee", "4000")
    c.setInput("structural_coefficient", "0.6")
    c.size()
    assert float(_rows(c.summaryModel)["max_mach"]["rowValue"]) > 1.0
    assert "check_apogee" not in _rows(c.checkModel)
    note = {r["code"]: r["message"] for r in _rows(c.diagnosticModel).values()}
    assert "supersonic" in note["FLIGHT_CHECK_NOT_RUN"]


def test_an_edit_makes_the_result_stale_and_undoing_it_restores_it(pair):
    _, c = pair
    c.loadExample("small")
    c.size()
    c.setInput("payload_mass", "0.6")
    assert c.resultStale and c.statusLabel.startswith("Stale") and not c.canUseVehicle
    assert "earlier statements" in c.message
    assert not c.useVehicle()
    c.setInput("payload_mass", "0.5")
    assert not c.resultStale and c.canUseVehicle and c.computations == 1


def test_a_refusal_shows_its_reason_and_no_numbers(pair):
    _, c = pair
    c.loadExample("large")
    c.size()
    c.setInput("structural_coefficient", "0.6")
    c.size()
    assert c.statusLabel == "Refused" and not c.hasResult and "One stage" in c.message
    assert c.summaryModel.rowCount() == 0 and c.frameCount == 0 and c.searchCurve == []
    assert [r["code"] for r in _rows(c.diagnosticModel).values()] == ["TARGET_NOT_REACHED"]


# -- the search player -----------------------------------------------------------------------


def test_the_player_shows_the_rockets_really_flown_and_ends_on_the_answer(pair):
    _, c = pair
    c.loadExample("large")
    c.size()
    s = c.result().solution.value
    assert c.frameCount == len(s.history) and c.frameIndex == c.frameCount - 1
    last = c.frame
    assert last["propellant"] == s.trial.propellant_mass and last["apogee"] == s.ascent.apogee
    seen = set()
    for i in range(c.frameCount):
        c.setFrame(i)
        f = c.frame
        seen.add(f["propellant"])
        assert f["length"] <= c.largestLength and f["half"] <= c.largestHalfHeight
        assert f["half"] == pytest.approx(f["radius"] + f["span"])
    assert seen == {t.propellant_mass for t, _ in s.history}
    c.setFrame(99)
    assert c.frameIndex == c.frameCount - 1 and c.computations == 1
    nose = c.noseProfile
    assert (nose[0]["x"], nose[0]["r"]) == (0.0, 0.0)
    assert (nose[-1]["x"], nose[-1]["r"]) == (pytest.approx(1.0), pytest.approx(1.0))


# -- the trade ----------------------------------------------------------------------------------


def _finish_trade(c):
    end = time.perf_counter() + 60
    while c.tradeBusy and time.perf_counter() < end:
        QCoreApplication.processEvents()
    assert not c.tradeBusy


def test_the_trade_runs_on_request_one_rocket_per_turn(pair):
    _, c = pair
    assert not c.canRunTrade
    c.loadExample("large")
    c.size()
    c.setTrade(1)
    assert c.canRunTrade and c.tradePoints == [] and not c.tradeBusy
    c.runTrade()
    assert c.tradeBusy and c.tradePoints == [] and c.tradeText == "Sizing 1 of 11"
    c._advance()
    assert len(c.tradePoints) == 1
    _finish_trade(c)
    assert len(c.tradePoints) == 11 and c.tradeText == "" and c.computations == 1
    assert c.tradeStated == pytest.approx(0.3) and "ε" in c.tradeAxis
    c.setTrade(0)
    assert c.tradePoints == []                  # those points belong to another variable


def test_a_cancel_and_an_edit_both_stop_the_trade(pair):
    _, c = pair
    c.loadExample("large")
    c.size()
    c.runTrade()
    c._advance()
    c.cancelTrade()
    assert not c.tradeBusy and c.canRunTrade
    c.runTrade()
    c.setInput("payload_mass", "90")
    assert not c.tradeBusy and c.tradePoints == [] and not c.canRunTrade


def test_the_body_trade_varies_what_is_stated_and_names_what_gave_no_rocket(pair):
    _, c = pair
    c.loadExample("small")
    c.setTrade(3)
    assert "Diameter" in c.tradeAxis and c.tradeStated == pytest.approx(54.0)
    c.size()
    c.runTrade()
    _finish_trade(c)
    points = c.tradePoints
    assert 4 <= len(points) < 11
    assert points[0]["x"] == pytest.approx(0.6 * 54.0)      # in the field's unit
    assert "MARGIN_NOT_REACHED" in c.tradeText
    c.loadExample("large")
    assert "Body length" in c.tradeAxis


# -- the hand-over -----------------------------------------------------------------------------------


def test_the_sized_rocket_goes_to_vehicle_stability_as_it_is(pair):
    target, c = pair
    assert [e["key"] for e in target.examples] == ["small", "large"]
    target.loadExample("small")
    target.setParameter("fin:0:span", "0.09")       # an edit of the example, not of this rocket
    c.loadExample("small")
    c.size()
    assert c.useVehicle()
    s = c.result().solution.value
    assert target.vehicle() == s.trial.vehicle
    assert target.exampleKey == "sized" and target.examples[-1]["label"] == "Sized rocket"
    assert target.statusLabel.startswith("Evaluated")
    assert min(f.margin for f in target.analysis().frames) == pytest.approx(1.5, abs=1e-6)
    # an edit there changes a copy; choosing it again brings the sized rocket back
    target.setParameter("fin:0:span", "0.06")
    assert target.vehicle() != s.trial.vehicle
    target.loadExample("small")
    target.loadExample("sized")
    assert target.vehicle() == s.trial.vehicle


def test_the_other_pages_take_the_rocket_and_state_nothing_for_the_user(pair):
    target, c = pair
    fins, control = FinDesignController(target), ControlSurfaceController(target)
    pitch, flight = PitchControlController(target, control), FlightController(target)
    target.loadExample("large")                  # every page holds an example's statements
    assert flight.inputValues["wind_speed"] != ""
    c.loadExample("small")
    c.size()
    c.useVehicle()
    assert fins.hasVehicle and fins.machText == "" and fins.altitudeText == ""
    assert control.hasVehicle and control.inputText("hinge") == ""
    assert not control.canCompute and not pitch.canCompute
    # Flight Simulation takes what the sizing stated and asks for the wind
    values = flight.inputValues
    assert values["rail_length"] == "1.5" and values["rail_elevation_deg"] == "88"
    assert values["roughness_um"] == "20" and values["wind_speed"] == ""
    assert not flight.canCompute
    for key, text in (("wind_speed", "0"), ("turbulence_pct", "0"), ("seed", "1")):
        flight.setInput(key, text)
    flight.compute()
    flown = flight.result().solution.value
    assert flown.apogee == pytest.approx(c.result().check_apogee, rel=1e-9)


def test_a_second_rocket_is_a_new_one_for_the_other_pages(pair):
    target, c = pair
    flight = FlightController(target)
    c.loadExample("small")
    c.size()
    c.useVehicle()
    flight.setInput("wind_speed", "4")
    c.setInput("rail_length", "2")
    c.size()
    c.useVehicle()
    assert flight.inputValues["rail_length"] == "2" and flight.inputValues["wind_speed"] == ""


def test_the_seed_carries_the_nozzle_when_a_vacuum_value_is_stated():
    s = size_vehicle(EXAMPLE_SIZING["large"]()).value
    seed = service.flight_seed(s)
    diameter = math.sqrt(4 * s.trial.exit_area / math.pi)
    assert seed["nozzle_exit_mm"] == pytest.approx(1e3 * diameter)
    assert seed["thrust_reference_kpa"] == pytest.approx(101.325)
    none = service.flight_seed(size_vehicle(EXAMPLE_SIZING["small"]()).value)
    assert none["nozzle_exit_mm"] is None and none["thrust_reference_kpa"] is None
