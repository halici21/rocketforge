"""V2: the drawn and exported wall, the cooled wall, its channel and the analysis package.

Each test covers a fault that no earlier test caught (``V2_TEST_AUDIT.md`` §4).
"""

from __future__ import annotations

import math
import pathlib
from dataclasses import replace

import pytest

import test_engine_agreement as agreement_tests  # noqa: E402  (same directory)
import test_engine_channel as channel_tests  # noqa: E402
import test_engine_concept as concept_tests  # noqa: E402
import test_engine_contour as contour_tests  # noqa: E402
import test_engine_cooling as cooling_tests  # noqa: E402
import test_engine_package as package_tests  # noqa: E402

from rocketforge.application.analysis import engine_channel_service as channel_service
from rocketforge.application.analysis import engine_cooling_service as cooling_service
from rocketforge.application.analysis import chamber_geometry_service as geometry_service
from rocketforge.application.analysis import engine_package_service as packages
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis.engine_channel_service import LOSS_AGREEMENT, channel_caption, profile_series
from rocketforge.application.analysis.engine_contour_service import PRESSURE_RISE, RADIUS_TOLERANCE
from rocketforge.application.analysis.engine_cooling_service import CORRELATION_NOTE
from rocketforge.application.analysis.engine_envelope_service import CONTOUR_NOTE, LOSS_NOTE
from rocketforge.engine.concept import ConceptInputs, RowState
from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.engine.injector import LossMode

BAR = 1.0e5
U = RowState.UNRESOLVED
engine = package_tests.engine
full = concept_tests.full


def with_values(r, **values):
    """The record with other numbers in some rows; ``None`` leaves a row without a value."""
    wanted = {key.replace("__", "."): v for key, v in values.items()}
    assert wanted.keys() <= {x.id for x in r.rows}, wanted.keys() - {x.id for x in r.rows}
    return replace(r, rows=tuple(
        x if x.id not in wanted else
        replace(x, state=U, value=None, note="", reason="not there") if wanted[x.id] is None else
        replace(x, state=RowState.COMPUTED, value=wanted[x.id], reason="") for x in r.rows))


def test_the_drawn_wall_starts_on_the_axis_at_the_injector_face(full):
    points = geometry_service.profile(full.geometry)
    q = full.geometry.quantities
    assert points[0] == {"x": 0.0, "r": 0.0}
    assert points[1] == {"x": 0.0, "r": pytest.approx(500.0 * q["chamber_diameter"])}
    assert points[-1]["x"] == pytest.approx(1000.0 * q["injector_to_throat_length"])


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


def test_the_exported_channel_radius_belongs_to_the_area_ratio(engine):
    record = package_tests.cooled(engine)
    found = package_tests.rows(packages.build_package(record), "cooling_channel.csv")
    throat = engine.sizing.quantities["throat_area"]
    assert len(found) == len(record.profile) > 50
    for p in found:
        assert math.pi * p["r_m"] ** 2 == pytest.approx(p["area_ratio"] * throat, rel=1e-9)


def test_the_loss_of_the_jacket_is_compared_with_the_larger_of_the_two(engine):
    record = package_tests.cooled(engine)

    def named(loss, stated):
        r = with_values(record, channel__pressure_loss=loss, channel__stated_loss=stated)
        return "JACKET_LOSS_DIFFERS" in [w.code for w in service.channel_warnings(r)]

    big = 40.0 * BAR
    for small, warned in ((big * (1.0 - 0.999 * LOSS_AGREEMENT), False), (big * (1.0 - 1.001 * LOSS_AGREEMENT), True)):
        assert named(big, small) == named(small, big) == warned


def test_the_exported_cone_is_a_cone(engine):
    """Every other export test has a bell."""
    record = contour_tests.recorded(engine, envelope=contour_tests.CONE)
    package = packages.build_package(record)
    assert not {"contour.csv", "nozzle_wall_pressure.csv"} & {name for name, _why in package.absent}
    wall = [p for p in package_tests.rows(package, "contour.csv") if p["x_m"] >= 0.0]
    throat, exit_ = (0.5 * record.row(f"chamber.{key}").value for key in ("throat_diameter", "exit_diameter"))
    assert wall[0]["r_m"] == pytest.approx(throat) and wall[-1]["r_m"] == pytest.approx(exit_, rel=1e-9)
    a, b = wall[-2:]
    assert (b["r_m"] - a["r_m"]) / (b["x_m"] - a["x_m"]) == pytest.approx(math.tan(math.radians(15.0)), rel=1e-9)
    assert wall[-1]["x_m"] == pytest.approx(record.row("mass.nozzle_length").value, rel=1e-9)


def test_a_wall_pressure_that_rises_is_named_from_one_percent(engine):
    record = contour_tests.recorded(engine)
    for rise, warned in ((0.0, False), (0.9 * PRESSURE_RISE, False), (1.1 * PRESSURE_RISE, True)):
        r = with_values(record, contour__lowest_wall_pressure=1.0e5, contour__exit_wall_pressure=1.0e5 * (1.0 + rise))
        assert ("WALL_PRESSURE_RISES" in contour_tests.codes(r)) == warned


@channel_tests.requires_fluids
def test_the_mach_number_is_the_one_of_the_fastest_station(engine):
    """The row stands under the highest velocity and says "there"."""
    from CoolProp.CoolProp import PropsSI

    r = channel_tests.recorded(engine, cooling=replace(channel_tests.COOLING, coolant_cp=None))
    # one pass at a constant number of channels: the flux of mass is the flow over the channels' section
    rows = package_tests.rows(packages.build_package(r), "cooling_channel.csv")
    flow = engine.sizing.quantities["fuel_mass_flow"]
    speeds = []
    for p in rows:
        state = ("T", p["coolant_temperature_K"], "P", p["coolant_pressure_Pa"], "Methane")
        speeds.append((flow / (p["channels"] * p["width_m"] * p["depth_m"] * PropsSI("D", *state)), PropsSI("A", *state)))
    fastest, sound = max(speeds)
    assert channel_tests.value(r, "highest_velocity") == pytest.approx(fastest, rel=1e-3)
    assert channel_tests.value(r, "highest_mach") == pytest.approx(fastest / sound, rel=2e-3)


def test_the_throat_names_the_hotter_pass_only_when_there_are_two(engine):
    deep = dict(chamber_depth=6.0e-3, throat_depth=5.0e-3, end_depth=8.0e-3)
    for route, words in ((ChannelRoute.FROM_NOZZLE, ""), (ChannelRoute.TWO_PASS, "the hotter pass")):
        r = package_tests.cooled(engine, channel=replace(channel_tests.CHANNEL, route=route, **deep))
        assert channel_tests.row(r, "throat_gas_wall").note == words
        entry = channel_tests.row(r, "inlet_area_ratio")
        assert entry.state is channel_tests.NA and entry.reason == "this route enters at an end of the cooled wall"
    r = package_tests.cooled(engine, channel=replace(
        channel_tests.CHANNEL, route=ChannelRoute.PASS_AND_A_HALF, inlet_area_ratio=3.0, **deep))
    assert channel_tests.value(r, "inlet_area_ratio") == 3.0


def test_a_place_on_the_wall_is_said_on_its_side_of_the_throat(engine):
    ahead, at, behind = (channel_service._place(p, 1) for p in (
        min(package_tests.cooled(engine).profile, key=lambda p: p.x),
        min(package_tests.cooled(engine).profile, key=lambda p: (abs(p.area_ratio - 1.0), abs(p.x))),
        max(package_tests.cooled(engine).profile, key=lambda p: p.x)))
    assert "ahead of the throat" in ahead
    assert "ahead of the throat" not in at and "ahead of the throat" not in behind


def test_the_caption_names_the_first_pass_only_when_there_are_two(engine):
    deep = dict(chamber_depth=6.0e-3, throat_depth=5.0e-3, end_depth=8.0e-3)
    for route, two in ((ChannelRoute.FROM_NOZZLE, False), (ChannelRoute.TWO_PASS, True)):
        r = package_tests.cooled(engine, channel=replace(channel_tests.CHANNEL, route=route, **deep))
        assert ("Dashed: the first pass." in channel_service.channel_caption(r)) == two


def test_a_wall_cooled_just_beyond_the_throat_is_cooled_there(engine):
    beyond = replace(cooling_tests.COOLING, cooled_area_ratio=1.02)
    to_throat = replace(beyond, cooled_area_ratio=1.0)
    # LIQ-9's cones
    r = cooling_tests.recorded(engine, replace(beyond, diverging_half_angle=None))
    assert cooling_tests.row(r, "heat_load").reason == "half-angle of the cooled diverging cone not stated"
    for make in (cooling_tests.recorded, lambda c, cooling: contour_tests.recorded(c, cooling=cooling)):
        more, less = make(engine, beyond), make(engine, to_throat)
        for key in ("cooled_wall_area", "heat_load"):
            assert more.row(f"cooling.{key}").value > 1.0005 * less.row(f"cooling.{key}").value, key
    # LIQ-15's channel
    cooling = replace(channel_tests.COOLING, cooled_area_ratio=1.02)
    r = channel_tests.recorded(engine, cooling=cooling, channel=replace(channel_tests.CHANNEL, end_depth=None))
    assert channel_tests.row(r, "highest_gas_wall").reason == "channel depth at the cooled end not stated"
    r = channel_tests.recorded(engine, cooling=cooling)
    assert max(p.area_ratio for p in r.profile if p.x > 0.0) == pytest.approx(1.02, rel=2e-3)
    found = package_tests.rows(packages.build_package(r), "cooling_channel.csv")
    assert len(found) == len(r.profile)


def test_a_channel_with_one_pass_has_no_pass_number(engine):
    r = package_tests.cooled(engine)
    station = r.profile[0]
    assert channel_service._place(station, 1).startswith("at A/At ") and "pass" not in channel_service._place(station, 1)
    assert channel_service._place(station, 2).endswith(", pass 1")


def test_a_stated_factor_is_in_the_notes_only_when_it_is_stated(engine):
    for factor, end in ((None, CORRELATION_NOTE), (0.7, CORRELATION_NOTE + "; times the stated factor 0.7")):
        r = cooling_tests.recorded(engine, replace(cooling_tests.COOLING, bartz_factor=factor))
        assert cooling_tests.row(r, "throat_heat_flux").note == end


def test_the_nozzle_length_says_which_nozzle_it_is(engine):
    plain = concept_tests.record(engine, ConceptInputs(envelope=contour_tests.BELL))
    drawn = contour_tests.recorded(engine)
    assert plain.row("mass.nozzle_length").note == LOSS_NOTE
    assert drawn.row("mass.nozzle_length").note == CONTOUR_NOTE


@pytest.mark.parametrize("mode, value, state, reason", [
    (LossMode.STATED, cooling_tests.JACKET, channel_tests.S, ""),
    (LossMode.NOT_APPLICABLE, None, channel_tests.NA, "declared not applicable for the fuel branch in LIQ-6"),
    (LossMode.UNRESOLVED, None, channel_tests.U, "not stated for the fuel branch in LIQ-6")])
def test_the_stated_jacket_loss_is_liq6s_jacket_line(stub_gateway, mode, value, state, reason):
    # the other lines of the branch are stated, so that a wrong line shows
    fuel = concept_tests.FUEL
    fuel = replace(fuel, loss_modes={**fuel.loss_modes, **dict.fromkeys(fuel.loss_modes, LossMode.STATED)},
                   loss_values=dict.fromkeys(fuel.loss_modes, 1.0e4))
    c = concept_tests.chain(with_feed=False, fuel=cooling_tests.with_jacket(fuel, mode, value))
    r = concept_tests.record(c, ConceptInputs(channel=channel_tests.CHANNEL, cooling=channel_tests.COOLING))
    found = channel_tests.row(r, "stated_loss")
    assert (found.state, found.value, found.reason) == (state, value, reason)


def test_the_radius_that_was_read_about_ends_at_its_two_limits(engine):
    for radius, outside in ((0.59, True), (0.6, False), (1.5, False), (1.51, True)):
        r = contour_tests.recorded(engine, contour=replace(contour_tests.CONTOUR, upstream_radius=radius))
        note = contour_tests.row(r, "contour.divergence_efficiency").note
        assert ("is outside 0.6 to 1.5" in note) == outside, radius


def test_the_cooling_radius_may_be_either_of_the_walls_radii(engine):
    r = contour_tests.recorded(engine)
    low, high = sorted((r.row("contour.upstream_radius").value, r.row("contour.downstream_radius").value))
    for curvature, warned in ((low, False), (high, False), (0.5 * (low + high), False),
                              (low * (1.0 - 10.0 * RADIUS_TOLERANCE), True),
                              (high * (1.0 + 10.0 * RADIUS_TOLERANCE), True), (0.98 * low, True), (1.02 * high, True)):
        found = service.contour_warnings(with_values(r, cooling__throat_curvature=curvature))
        assert ("THROAT_RADIUS_DIFFERS_FROM_COOLING" in [w.code for w in found]) == warned, curvature


def test_a_channel_station_a_few_millionths_away_is_not_the_records(engine):
    good = package_tests.cooled(engine)
    throat = engine.sizing.quantities["throat_diameter"] / 2.0
    first, *rest = good.profile
    for shift, withheld in ((0.2e-6, False), (3.0e-6, True)):
        moved = packages.build_package(replace(
            good, profile=(first._replace(x=first.x + shift * throat), *rest)))
        assert ("cooling_channel.csv" in dict(moved.absent)) == withheld, shift


def test_a_table_that_is_absent_has_no_note_on_its_columns(engine):
    package = packages.build_package(concept_tests.record(engine, ConceptInputs()))
    assert packages.GAS in dict(package.absent)
    assert not [n for n in package.notes if n.startswith(packages.GAS)]


def test_a_nozzle_wall_that_is_not_there_opens_a_wall_cooled_just_beyond_the_throat(engine):
    r = contour_tests.recorded(
        engine, contour=replace(contour_tests.CONTOUR, initial_angle=None),
        cooling=replace(contour_tests.COOLING, cooled_area_ratio=1.02))
    assert "initial wall angle" in r.row("cooling.heat_load").reason


@channel_tests.requires_fluids
def test_the_coolants_phases_are_named_once_when_they_are_the_same(engine):
    r = cooling_tests.recorded(engine, replace(cooling_tests.COOLING, coolant_cp=None))
    said = r.provenance["LIQ-9 coolant"].rsplit(", ", 1)[1]
    ends = said.split(" to ")
    assert len(ends) == len(set(ends)), said


@agreement_tests.requires_real
def test_a_pressure_fed_coolant_with_neither_density_is_a_warning():
    cooling = replace(agreement_tests.COOLING, inlet_pressure=110 * agreement_tests.BAR)
    heated = agreement_tests.recorded(None, cooling=cooling)
    injected, stored = (heated.row(f"closure.{key}_density.fuel").value for key in ("injection", "stored"))
    between = replace(agreement_tests.FUEL, density=0.5 * (injected + stored))
    assert agreement_tests.codes(agreement_tests.recorded(None, fuel=between, cooling=cooling)) == [
        "DENSITY_DIFFERS_FROM_FLUID_MODEL"]


def test_a_file_that_cannot_be_opened_keeps_its_own_error(stub_gateway, tmp_path, monkeypatch):
    package = packages.build_package(concept_tests.record(concept_tests.chain()))

    def closed(self, _data):
        raise PermissionError(f"no access to {self.name}")

    monkeypatch.setattr(pathlib.Path, "write_bytes", closed)
    with pytest.raises(PermissionError, match="no access to"):
        packages.write_package(package, tmp_path)
    assert list(tmp_path.iterdir()) == []
