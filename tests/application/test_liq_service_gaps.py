"""V2: what the LIQ services show, where an injected fault passed every earlier test (``V2_TEST_AUDIT.md`` §4)."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

import test_engine_agreement as agreement_tests  # noqa: E402  (same directory)
import test_engine_channel as channel_tests  # noqa: E402
import test_engine_concept as concept_tests  # noqa: E402
import test_engine_power as power_tests  # noqa: E402

from rocketforge.application.analysis import chamber_geometry_service as geometry_service
from rocketforge.application.analysis import chamber_sizing_service as sizing_service
from rocketforge.application.analysis import engine_agreement_service as agreement
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_cooling_service as cooling_service
from rocketforge.application.analysis import engine_sensitivity_service as sensitivity
from rocketforge.application.analysis.engine_channel_service import (
    channel_caption,
    profile_series,
)
from rocketforge.engine.chamber_geometry import GEOMETRY_QUANTITIES
from rocketforge.engine.chamber_sizing import SIZING_QUANTITIES
from rocketforge.engine.concept import ConceptInputs, FeedState, RowState
from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.engine.requirement import CyclePreference
from rocketforge.engine.sensitivity import edge_offset, slope
from rocketforge.evidence.engines import SubjectKind

BAR = 1.0e5
U = RowState.UNRESOLVED
engine = channel_tests.engine
full = concept_tests.full
catalog = concept_tests.catalog


def with_values(r, **values):
    """The record with other numbers in some rows; ``None`` leaves a row without a value."""
    wanted = {key.replace("__", "."): v for key, v in values.items()}
    assert wanted.keys() <= {x.id for x in r.rows}, wanted.keys() - {x.id for x in r.rows}
    return replace(r, rows=tuple(
        x if x.id not in wanted else
        replace(x, state=U, value=None, note="", reason="not there") if wanted[x.id] is None else
        replace(x, state=RowState.COMPUTED, value=wanted[x.id], reason="") for x in r.rows))


# ===========================================================================
# LIQ-4 and LIQ-5: the tables
# ===========================================================================

@pytest.mark.parametrize("which", ["sizing", "geometry"])
def test_each_quantity_stands_in_its_own_group_with_its_own_unit(full, which):
    module, result, listed = ((sizing_service, full.sizing, SIZING_QUANTITIES) if which == "sizing"
                              else (geometry_service, full.geometry, GEOMETRY_QUANTITIES))
    groups = module.quantity_groups(result)
    for group in groups:
        assert [x["key"] for x in group["rows"]] == [q.key for q in listed if group["key"] == q.group]
    rows = {x["key"]: x for g in groups for x in g["rows"]}
    assert len(rows) == len(listed)
    area, diameter = result.value("throat_area"), result.value("throat_diameter")
    assert (rows["throat_area"]["unit"], rows["throat_diameter"]["unit"]) == ("cm²", "mm")
    assert float(rows["throat_area"]["value"].replace(",", "")) == pytest.approx(1.0e4 * area, abs=6e-4)
    assert float(rows["throat_diameter"]["value"].replace(",", "")) == pytest.approx(1.0e3 * diameter, abs=6e-3)


def test_the_drawn_wall_starts_on_the_axis_at_the_injector_face(full):
    points = geometry_service.profile(full.geometry)
    q = full.geometry.quantities
    assert points[0] == {"x": 0.0, "r": 0.0}
    assert points[1] == {"x": 0.0, "r": pytest.approx(500.0 * q["chamber_diameter"])}
    assert points[-1]["x"] == pytest.approx(1000.0 * q["injector_to_throat_length"])


# ===========================================================================
# LIQ-7: the ledger, the stale reasons, the recorded engines
# ===========================================================================

def test_the_open_rows_are_counted_once_each(full):
    r = concept_tests.record(full)
    assert r.open_count == len([x for x in r.rows if x.state is U]) > 1
    one = replace(r, rows=(*[x for x in r.rows if x.state is not U], next(x for x in r.rows if x.state is U)))
    assert service.status(one, False, False)[0] == "Recorded with 1 open term"


def test_a_feed_network_that_comes_or_goes_is_named(full):
    without = replace(full, feed=None)
    (basis, _), (bare, _) = concept_tests.resolve(full), concept_tests.resolve(without)
    assert bare.feed_state is FeedState.NONE
    inputs = concept_tests.INPUTS
    recorded_with, recorded_without = concept_tests.record(full), concept_tests.record(without)
    assert service.stale_reasons(recorded_without, basis, (), inputs) == ["SYS-5 feed network is now available"]
    gone = service.stale_reasons(recorded_with, bare, (), inputs)
    assert gone == ["SYS-5 feed network is no longer used: no SYS-5 feed network"]
    assert service.stale_reasons(recorded_with, basis, (), inputs) == []
    assert service.stale_reasons(recorded_with, basis, (), inputs, results_present=False) == [service.NOT_LOADED]


def test_the_reason_of_a_pair_of_branches(full):
    row = next(x for x in concept_tests.record(full).rows if x.branch == "oxidiser")
    known = replace(row, state=RowState.COMPUTED, value=1.0, reason="")
    ox, fuel = (replace(row, state=U, value=None, text="", branch=b, reason=why)
                for b, why in (("oxidiser", "no a"), ("fuel", "no b")))
    same = replace(fuel, reason="no a")
    for rows, words in (([known, known], ""), ([known, fuel], "Fuel: no b"), ([ox, same], "no a"),
                        ([ox, fuel], "Oxidiser: no a · Fuel: no b"), ([ox], "no a")):
        assert service._reason(rows) == words


def test_a_recorded_engine_shows_its_own_values_under_their_own_labels(full, catalog):
    context = service.database_context(
        concept_tests._as(concept_tests.record(full), "sutton-o2-h2", concept_tests.P,
                          CyclePreference.EXPANDER), catalog)
    match, = context["matches"]
    own = [a for a in catalog.assertions(match["configurationId"])
           if a.subject.kind is SubjectKind.CONFIGURATION and a.subject.id == match["configurationId"]]
    assert own
    for path, label in service.CONTEXT_FIELDS:
        shown = [v for v in match["values"] if v["label"] == label]
        kept = [a for a in own if a.field_path == path]
        assert [v["locator"] for v in shown] == ([a.locator for a in kept] or [""])
        for v, a in zip(shown, kept):
            assert v["rowStatus"] == ("" if a.status is None else a.status.value.replace("_", " ").capitalize())
            assert v["conditions"]


# ===========================================================================
# the agreement checks
# ===========================================================================

def test_the_limits_of_the_agreement_checks(stub_gateway):
    r = agreement_tests.recorded()

    def found(**values):
        return [w.code for w in agreement.agreement_warnings(with_values(r, **values))]

    cold, exhaust = "COOLANT_INLET_BELOW_STORAGE_TEMPERATURE", "EXHAUST_IMPULSE_ABOVE_ENERGY_LIMIT"
    stored = r.row("requirement.fuel_temperature").value
    for below, warned in ((-5.0, False), (0.0, False), (0.9, False), (1.1, True)):
        assert (cold in found(cooling__coolant_inlet_temperature=stored - below,
                              **{"turbopump.discharge_temperature.fuel": None})) == warned, below
    # all heat into speed: sqrt(2 cp T) / g0
    most = math.sqrt(2.0 * 2500.0 * 700.0) / 9.80665
    for impulse, warned in ((0.99 * most, False), (1.01 * most, True), (None, False)):
        assert (exhaust in found(cycle__exhaust_impulse=impulse, cycle__turbine_gas_cp=2500.0,
                                 cycle__turbine_exit_temperature=700.0)) == warned


# ===========================================================================
# LIQ-9 and LIQ-15
# ===========================================================================

def test_the_factor_on_the_correlation_stands_after_the_gas():
    plain, stated = ([x[0] for x in cooling_service._table(f)] for f in (None, 1.0))
    added = cooling_service.BARTZ_FACTOR_ROW[0]
    assert stated.index(added) == plain.index("gas_prandtl") + 1
    assert [x for x in stated if x != added] == plain


def test_the_limits_on_the_coolants_speed_and_on_the_wall(engine):
    r = channel_tests.recorded(engine)

    def found(**values):
        return {w.code for w in service.channel_warnings(with_values(r, **values))}

    fast, hot = "COOLANT_TOO_FAST", "WALL_OVER_LIMIT"
    for mach, warned in ((0.29, False), (0.31, True)):                      # SP-8087 p. 62: a gas
        assert (fast in found(channel__highest_mach=mach, channel__highest_velocity=500.0)) == warned
    for speed, warned in ((60.9, False), (61.1, True)):                     # and a liquid
        assert (fast in found(channel__highest_mach=None, channel__highest_velocity=speed)) == warned
    for wall, warned in ((899.0, False), (901.0, True)):
        assert (hot in found(channel__highest_gas_wall=wall)) == warned


def test_the_highest_speed_is_the_fastest_stations(engine):
    r = channel_tests.recorded(engine)
    _gas, _throat, _ahead, result = channel_tests.solution(engine)
    assert channel_tests.value(r, "highest_velocity") == pytest.approx(
        max(s.velocity for s in result.stations), rel=1e-9)


def test_the_drawn_curves_are_the_recorded_profile_in_the_charts_units(engine):
    assert channel_caption(None) == "" and all(v == [] for v in profile_series(None).values())
    end = channel_tests.CHANNEL
    two = replace(end, route=ChannelRoute.TWO_PASS, chamber_depth=6.0e-3, throat_depth=5.0e-3, end_depth=8.0e-3)
    for channel, passes in ((end, 1), (two, 2)):
        r = channel_tests.recorded(engine, channel)
        assert ("Dashed: the first pass." in channel_caption(r)) == (passes == 2)
        series = profile_series(r)
        for name, scale in (("gas_wall", 1.0), ("coolant_wall", 1.0), ("coolant_temperature", 1.0),
                            ("heat_flux", 1.0e-6), ("pressure", 1.0e-5)):      # K, K, K, MW/m², bar
            drawn = [(line["passage"], p["x"], p["y"]) for line in series[name] for p in line["points"]]
            kept = [(p.passage, 1.0e3 * p.x, scale * getattr(p, name))
                    for n in range(1, passes + 1) for p in r.profile if p.passage == n]
            assert drawn == [pytest.approx(k, rel=1e-12) for k in kept] and kept


# ===========================================================================
# LIQ-17
# ===========================================================================

def test_the_study_shows_an_input_and_its_ends_in_the_pages_units(stub_gateway):
    c = concept_tests.chain(power_tests.GG, with_feed=False)
    basis, _ = concept_tests.resolve(c)
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    address, output = "power.fuel_inlet_pressure", "cycle.pump_pressure_rise.fuel"
    found = sensitivity.SensitivityRun(basis, record, {address: 0.5 * BAR}).run()
    line = next(x for x in sensitivity.effect_rows(found, output) if x["inputKey"] == address)
    inlet, rise = power_tests.POWER.fuel_inlet_pressure, record.row(output).value
    assert line["inputUnit"] == "bar" and float(line["inputValue"]) == pytest.approx(inlet / BAR)
    assert float(line["rangeText"]) == pytest.approx(0.5)
    # the rise falls one for one with the inlet pressure
    assert line["outputUnit"] == "bar"
    for key, moved in (("lowText", 0.5), ("highText", -0.5)):
        assert float(line[key].replace(",", "")) == pytest.approx(rise / BAR + moved, abs=0.051), key
    assert line["effectReason"] == ""


def test_a_one_sided_slope_needs_its_three_points():
    def y(k):
        return 7.0 + 3.0 * k + 0.5 * k * k             # y'(0) = 3 per step

    for side in (1, -1):
        known = {0: y(0), side: y(side), 2 * side: y(2 * side)}
        assert slope(known, 1.0) is None and edge_offset([known]) == (4 * side,)
        found = slope({**known, 4 * side: y(4 * side)}, 1.0)
        assert (found.value, found.check, found.side) == (pytest.approx(3.0), pytest.approx(3.0), side)
        assert slope({0: y(0), 2 * side: y(2 * side), 4 * side: y(4 * side)}, 1.0) is None
