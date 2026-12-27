"""V2: refusals, notes and exported columns that no earlier test compared (``V2_TEST_AUDIT.md`` §4)."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

import test_engine_channel as channel_tests  # noqa: E402  (same directory)
import test_engine_closed_cycle as cycles  # noqa: E402
import test_engine_concept as concept_tests  # noqa: E402
import test_engine_contour as contour_tests  # noqa: E402
import test_engine_package as package_tests  # noqa: E402
import test_engine_power as power_tests  # noqa: E402
import test_injector as injector_tests  # noqa: E402
from test_liq_service_gaps import with_values  # noqa: E402

from rocketforge.application.analysis import engine_channel_service as channel_service
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_package_service as packages
from rocketforge.application.analysis import engine_sensitivity_service as sensitivity
from rocketforge.application.analysis.engine_channel_service import LOSS_AGREEMENT
from rocketforge.application.analysis.engine_contour_service import PRESSURE_RISE
from rocketforge.application.analysis.engine_cooling_service import (
    PRESSURE_TOLERANCE,
    _preburner_feed,
)
from rocketforge.engine.concept import ConceptInputs
from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.engine.injector import BranchDefinition
from rocketforge.engine.power import PowerInputs
from rocketforge.engine.requirement import (
    AmbientMode,
    ChamberPressureMode,
    ChamberPressurePreference,
    DesignEnvironment,
    EngineRequirement,
    validate_requirement,
)

BAR = 1.0e5
engine = package_tests.engine
staged = cycles.staged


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


def test_the_preburner_feed_is_the_pressure_the_coolant_is_held_to(stub_gateway):
    """p_pb (1 + phi), and the warning starts a rounding below it, not above it."""
    c = cycles.chain(cycles.STAGED, fuel=cycles.with_jacket(concept_tests.FUEL))
    r = cycles.recorded(c, replace(cycles.RICH, preburner_share=1.0), cycles.COOLING)
    feed = 1.15 * cycles.value(r, "drive_pressure")
    assert _preburner_feed(r, "fuel") == pytest.approx(feed, rel=1e-12)
    assert _preburner_feed(r, None) is None
    for outlet, warned in ((feed, False), (feed * (1.0 - 0.5 * PRESSURE_TOLERANCE), False),
                           (feed * (1.0 - 2.0 * PRESSURE_TOLERANCE), True)):
        found = service.cooling_warnings(with_values(r, cooling__coolant_outlet_pressure=outlet))
        assert ("COOLANT_OUTLET_BELOW_PREBURNER" in [w.code for w in found]) == warned


def test_the_gas_of_an_open_loop_is_marked_as_the_last_one_tried(staged):
    closed = cycles.recorded(staged, cycles.RICH)
    assert "last pressure tried" not in cycles.row(closed, "turbine_gas_temperature").note
    r = cycles.recorded(staged, replace(cycles.RICH, turbine_efficiency=0.05))
    assert cycles.row(r, "drive_pressure").state is cycles.U
    note = cycles.row(r, "turbine_gas_temperature").note
    assert "chemical equilibrium assumed" in note and note.endswith("at the last pressure tried")
    for key in ("turbine_gas_cp", "turbine_gas_gamma"):
        assert "last pressure tried" not in cycles.row(r, key).note


def test_an_incomplete_requirement_lists_the_terms_that_are_open(stub_gateway):
    ox = injector_tests.study(injector_tests.sizing()).oxidiser
    words = ox.unresolved["required_pressure"]
    listed = words.removeprefix("Not complete: unresolved ").split(". ")[0].split(", ")
    assert listed == [line.label.lower() for line in ox.ledger if line.status == "unresolved"]
    assert len(listed) == 6 and not any("chamber pressure" in x for x in listed)


@pytest.mark.parametrize("count", [True, False, 12.5])
def test_a_hole_count_in_a_file_is_a_whole_number(stub_gateway, count):
    definition = injector_tests.study(injector_tests.sizing()).definition.oxidiser
    payload = definition.to_dict()
    assert BranchDefinition.from_dict(payload) == definition
    with pytest.raises(ValueError, match="whole number"):
        BranchDefinition.from_dict({**payload, "hole_count": count})


def test_a_partly_stated_drive_gas_points_at_its_first_field():
    for stated in ({"gas_temperature": 900.0}, {"gas_cp": 2500.0}, {"gas_cp": 2500.0, "gas_gamma": 1.3}):
        (code, field, message), = PowerInputs(**stated).issues()
        assert (code, field) == ("DRIVE_GAS_INCOMPLETE", "gas_temperature")
        assert "Missing: " in message


def test_the_words_and_the_scope_of_the_ambient_check():
    low = 5.0e4

    def issues(environment, mode=ChamberPressureMode.TARGET):
        return validate_requirement(EngineRequirement(
            thrust=1.0e6, burn_time=200.0, environment=environment,
            chamber_pressure=ChamberPressurePreference(mode, low)))

    sea = DesignEnvironment(AmbientMode.CUSTOM, 101325.0)
    for mode, word in ((ChamberPressureMode.TARGET, "target"), (ChamberPressureMode.UPPER_LIMIT, "limit")):
        assert [i.code for i in issues(sea, mode)] == ["CHAMBER_PRESSURE_NOT_ABOVE_AMBIENT"]
        assert f"The chamber-pressure {word} is not above" in issues(sea, mode)[0].message
    # an ambient that is not known yet is one fault, not two
    assert [i.code for i in issues(DesignEnvironment(AmbientMode.CUSTOM, math.inf))] == ["AMBIENT_PRESSURE_INVALID"]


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


@pytest.mark.parametrize("known, lost, words", [
    ((), (1, -1, 2, -2), "lost at 1 (at x₀ + h)"), ((1,), (-1, 2, -2), "lost at -1 (at x₀ − h)"),
    ((1, -1), (2, -2), "lost at 2 (at x₀ + 2h)"), ((1, -1, 2), (-2,), "lost at -2 (at x₀ − 2h)"),
    ((1, 2), (4,), "lost at 4 (at x₀ + 4h)"), ((-1, -2), (-4,), "lost at -4 (at x₀ − 4h)"),
    ((), (), "the samples do not make a difference")])
def test_a_row_without_a_slope_names_the_nearest_step_that_lost_it(engine, known, lost, words):
    row = next(x for x in concept_tests.record(engine, ConceptInputs()).rows if x.value)
    entry = sensitivity.StudyInput("power.drive_pressure", "p", "bar", 1.0e5, sensitivity.InputKind.REAL, 6.0e6)
    samples = {**{k: sensitivity._Sample(values={row.id: row.value}) for k in known},
               **{k: sensitivity._Sample(reasons={row.id: f"lost at {k}"}) for k in lost}}
    found = sensitivity._derivatives(entry, (row,), samples)[row.id]
    assert found.derivative is None and found.reason == words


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


def test_what_the_gas_generator_still_needs_is_listed(stub_gateway):
    c = concept_tests.chain(power_tests.GG, with_feed=False)
    for left_out, words in ((("drive_mixture_ratio",), "O/F"), (("drive_pressure",), "pressure"),
                            (("drive_mixture_ratio", "drive_pressure"), "O/F and pressure")):
        r = concept_tests.record(c, ConceptInputs(power=replace(power_tests.POWER, **dict.fromkeys(left_out))))
        assert r.row("cycle.turbine_gas_temperature").reason == f"gas-generator {words} not stated"


def test_the_ends_of_a_range_are_differenced_in_the_pages_units(stub_gateway):
    c = concept_tests.chain(power_tests.GG, with_feed=False)
    basis, _ = concept_tests.resolve(c)
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    address = "power.fuel_inlet_pressure"
    found = sensitivity.SensitivityRun(basis, record, {address: 0.5 * BAR}).run()
    line = next(x for x in sensitivity.effect_rows(found, "cycle.pump_pressure_rise.fuel") if x["inputKey"] == address)
    # the rise falls by 1 bar when its inlet goes from 0.5 bar below to 0.5 bar above
    for key in ("swingText", "linearText"):
        assert float(line[key]) == pytest.approx(-1.0, abs=1e-3), key


def test_an_input_that_cannot_rise_is_differenced_downward_at_its_own_size(stub_gateway):
    """The further step of a one-sided difference is four steps of the input, not of 1."""
    c = concept_tests.chain(power_tests.GG, with_feed=False)
    basis, _ = concept_tests.resolve(c)
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    stated, asked = power_tests.POWER.drive_pressure, []

    def recorder(b, inputs):
        asked.append(inputs.power.drive_pressure)
        if inputs.power.drive_pressure > stated:
            raise ValueError("no higher")
        return service.record_concept(b, inputs)

    run = sensitivity.SensitivityRun(basis, record, {}, recorder=recorder)
    found = run.run()
    e = found.effect("power.drive_pressure", "cycle.turbine_exit_pressure")
    assert e.side == -1 and e.elasticity == pytest.approx(1.0, rel=1e-8)
    assert min(asked) == pytest.approx(stated * (1.0 - 4.0 * sensitivity.STEP), rel=1e-12)
    assert run.made == run.planned == found.records
