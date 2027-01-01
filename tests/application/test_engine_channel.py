"""LIQ-15: the cooling-channel rows of the concept ledger (``LIQ15_COOLING_CHANNEL.md`` §2, §6, §7).

The chain is the LIQ-7 test chain with the stub provider. The march itself is
verified in ``tests/engineering/test_cooling_channel.py``; here it is called
again with the numbers of the upstream records, and the rows are checked.
"""

from __future__ import annotations

import json
import math
from dataclasses import fields, replace

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)
import test_injector as injector_tests  # noqa: E402
from test_engine_cooling import with_jacket  # noqa: E402

from rocketforge.application.analysis import engine_channel_service as channel_service
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_schematic_service as schematic
from rocketforge.application.analysis import fluid_property_provider as fluids
from rocketforge.application.analysis.engine_channel_service import (
    CHANNEL_FIELD_DISPLAY,
    INCOMPLETE,
    NO_SOLUTION,
    channel_caption,
    channel_field_display,
)
from rocketforge.application.analysis.engine_cooling_service import cooling_field_display
from rocketforge.application.analysis.engine_scene_service import SCENES, scene
from rocketforge.application.analysis.engine_tour_service import cycle_tour
from rocketforge.engine.concept import (
    CHANNEL_ROWS,
    COOLING_ROWS,
    ConceptInputs,
    ConceptRecord,
    RowState,
)
from rocketforge.engine.contour import ContourInputs
from rocketforge.engine.concept_motor import read_concept
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.cooling_channel import (
    CHANNEL_FIELDS,
    COOLANT_PROPERTY_FIELDS,
    ChannelInputs,
    ChannelRoute,
)
from rocketforge.engine.envelope import EnvelopeInputs, NozzleShape
from rocketforge.engine.injector import LossMode
from rocketforge.engine.requirement import RequirementFormatError
from rocketforge.engineering.heat_transfer import (
    ChannelDepths,
    ChannelWall,
    ConstantCoolant,
    CoolantEquation,
    HotGas,
    Throat,
    adiabatic_wall_temperature,
    channel_passes,
    heat_flux,
    march_channel,
)
from rocketforge.engineering.nozzle_contour import bell_wall, converging_wall

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
DEG, BAR = math.pi / 180.0, 1.0e5
BELL = EnvelopeInputs(shape=NozzleShape.BELL, bell_fraction=0.8, forward_length=0.35)
CONTOUR = ContourInputs(upstream_radius=1.0, downstream_radius=0.4, initial_angle=30.0 * DEG,
                        exit_angle=8.5 * DEG)
COOLING = CoolingInputs(throat_curvature=0.8, cooled_area_ratio=6.0, coolant="fuel",
                        coolant_share=1.0, inlet_temperature=120.0, inlet_pressure=250.0 * BAR,
                        coolant_cp=3500.0)
CHANNEL = ChannelInputs(route=ChannelRoute.FROM_NOZZLE, channels=120.0, rib=1.0e-3,
                        chamber_depth=4.0e-3, throat_depth=2.5e-3, end_depth=5.0e-3,
                        wall_thickness=0.8e-3, wall_conductivity=320.0, roughness=2.0e-6,
                        wall_limit=900.0, coolant_density=420.0, coolant_viscosity=1.1e-4,
                        coolant_conductivity=0.18)
requires_fluids = pytest.mark.skipif(not fluids.availability().is_usable,
                                     reason="CoolProp is not installed")


@pytest.fixture()
def engine(stub_gateway):
    return concept_tests.chain(with_feed=False, fuel=with_jacket(concept_tests.FUEL))


def recorded(c, channel=CHANNEL, cooling=COOLING, contour=CONTOUR, envelope=BELL,
             **inputs) -> ConceptRecord:
    return concept_tests.record(c, ConceptInputs(contour=contour, envelope=envelope,
                                                 cooling=cooling, channel=channel, **inputs))


def row(r, key):
    found = r.row(key if "." in key else f"channel.{key}")
    assert found is not None, key
    return found


def value(r, key):
    assert row(r, key).known, (key, row(r, key).reason)
    return row(r, key).value


def codes(r):
    return [w.code for w in service.channel_warnings(r)]


def solution(c, route=ChannelRoute.FROM_NOZZLE, factor=1.0, inlet_area_ratio=None,
             depths=(4.0e-3, 2.5e-3, 5.0e-3), share=1.0, equation=CoolantEquation.HEATED_TUBE):
    """The same channel, laid and marched from the upstream records."""
    q, g, point = c.sizing.quantities, c.geometry.quantities, c.sizing.definition.point
    metrics = c.trade.candidate(injector_tests.KEY).metrics
    rt = q["throat_diameter"] / 2.0
    ahead = converging_wall(rt, g["chamber_volume"], g["contraction_ratio"],
                            g["converging_half_angle"], 1.0)
    behind = bell_wall(rt, q["area_ratio"], 0.8, 0.4, 30.0 * DEG, 8.5 * DEG)
    gas = HotGas(point.chamber_pressure, metrics["chamber_temperature"],
                 q["characteristic_velocity"], metrics[f"gamma_{point.gamma_basis}"], 1.0e-4,
                 2000.0 + 10.0 * point.oxidiser_fuel_ratio, 0.7)      # the stub's transport set
    result = march_channel(
        gas, Throat(2.0 * rt, 0.8 * rt),
        channel_passes(ahead, behind, route=route, channels=120,
                       depths=ChannelDepths(*depths), cooled_area_ratio=6.0,
                       inlet_area_ratio=inlet_area_ratio),
        ChannelWall(1.0e-3, 0.8e-3, 320.0, 2.0e-6), ConstantCoolant(420.0, 3500.0, 1.1e-4, 0.18),
        coolant_flow=share * q["fuel_mass_flow"], inlet_temperature=120.0, inlet_pressure=250.0 * BAR,
        gas_side_factor=factor, equation=equation)
    return gas, Throat(2.0 * rt, 0.8 * rt), ahead, result


# ===========================================================================
# the rows
# ===========================================================================

def test_the_rows_are_the_march_on_the_upstream_records(engine):
    r = recorded(engine)
    gas, throat, ahead, result = solution(engine)
    at_throat, = [s for s in result.stations if s.area == 0.0 and s.area_ratio == 1.0]
    hottest = max(result.stations, key=lambda s: s.gas_wall)
    assert value(r, "throat_gas_wall") == pytest.approx(at_throat.gas_wall, rel=1e-9)
    assert value(r, "throat_coolant_wall") == pytest.approx(at_throat.coolant_wall, rel=1e-9)
    assert value(r, "throat_coefficient") == pytest.approx(at_throat.coefficient, rel=1e-9)
    assert value(r, "throat_width") == pytest.approx(at_throat.width, rel=1e-12)
    assert value(r, "highest_gas_wall") == pytest.approx(hottest.gas_wall, rel=1e-9)
    assert f"at A/At {hottest.area_ratio:.4g}" in row(r, "highest_gas_wall").note
    assert value(r, "highest_coolant_wall") == pytest.approx(
        max(s.coolant_wall for s in result.stations), rel=1e-9)
    assert value(r, "pressure_loss") == pytest.approx(result.pressure_loss, rel=1e-9)
    assert value(r, "highest_velocity") == pytest.approx(
        max(s.velocity for s in result.stations), rel=1e-9)
    assert value(r, "lowest_reynolds") == pytest.approx(
        min(s.reynolds for s in result.stations), rel=1e-9)
    assert row(r, "highest_mach").state is NA                # stated mean properties
    # LIQ-9's rows come from the same solution
    flux = value(r, "cooling.throat_heat_flux")
    assert flux == pytest.approx(heat_flux(1.0, gas, throat, at_throat.gas_wall), rel=1e-6)
    recovery = adiabatic_wall_temperature(1.0, gas)
    assert value(r, "cooling.throat_heat_transfer_coefficient") == pytest.approx(
        flux / (recovery - at_throat.gas_wall), rel=1e-9)
    shoulder, = [s for s in result.stations if s.area == 0.0
                 and s.x == ahead.cylinder_length - ahead.length]
    assert value(r, "cooling.chamber_heat_flux") == pytest.approx(shoulder.heat_flux, rel=1e-9)
    assert value(r, "cooling.heat_load") == pytest.approx(result.heat, rel=1e-9)
    assert value(r, "cooling.cooled_wall_area") == pytest.approx(result.area, rel=1e-9)
    assert value(r, "cooling.coolant_outlet_pressure") == pytest.approx(
        250.0 * BAR - result.pressure_loss, rel=1e-9)
    assert value(r, "cooling.coolant_outlet_temperature") == pytest.approx(
        120.0 + result.heat / (engine.sizing.quantities["fuel_mass_flow"] * 3500.0), rel=1e-9)
    assert row(r, "cooling.wall_temperature").state is NA
    assert "LIQ-15 channel" in row(r, "cooling.wall_temperature").reason
    # and LIQ-13 takes that heat to the injector
    assert value(r, "closure.jacket_heat_returned") == value(r, "cooling.heat_load")


def test_the_channel_carries_the_stated_share_of_the_fuel(engine):
    r = recorded(engine, cooling=replace(COOLING, coolant_share=0.8))
    *_rest, result = solution(engine, share=0.8)
    assert value(r, "pressure_loss") == pytest.approx(result.pressure_loss, rel=1e-9)
    assert value(r, "highest_gas_wall") == pytest.approx(
        max(s.gas_wall for s in result.stations), rel=1e-9)
    assert value(r, "pressure_loss") < value(recorded(engine), "pressure_loss")


def test_the_group_is_whole_and_every_statement_is_there(engine):
    r = recorded(engine)
    rows = r.rows_of("channel")
    assert [(x.key, x.label, x.unit) for x in rows] == list(CHANNEL_ROWS)
    assert {x.source for x in rows if x.key != "stated_loss"} == {"LIQ-15"}
    assert (row(r, "stated_loss").source, row(r, "stated_loss").state) == ("LIQ-6", S)
    for key in ("channels", "rib", "chamber_depth", "throat_depth", "end_depth", "wall_thickness",
                "wall_conductivity", "roughness", "wall_limit", *COOLANT_PROPERTY_FIELDS):
        assert value(r, key) == getattr(CHANNEL, key) and row(r, key).state is S, key
    assert row(r, "route").text == "One pass, from the nozzle end"
    assert [x.key for x in r.rows_of("cooling")] == [k for k, _l, _u in COOLING_ROWS]
    order = list(dict.fromkeys(x.group for x in r.rows))
    assert order[order.index("channel") - 1:order.index("channel") + 2] == [
        "cooling", "channel", "closure"]


def test_the_recorded_profile_is_the_solution(engine):
    r = recorded(engine)
    _gas, _throat, _ahead, result = solution(engine)
    assert len(r.profile) == len(result.stations)
    for point, s in zip(r.profile, result.stations):
        assert point == pytest.approx((s.passage, s.x, s.area_ratio, s.heat_flux, s.gas_wall,
                                       s.coolant_wall, s.coolant_temperature, s.pressure), rel=1e-9)
    series = service.profile_series(r)
    wall, = series["gas_wall"]
    assert wall["points"][0] == {"x": 1000.0 * r.profile[0].x, "y": r.profile[0].gas_wall}
    assert series["pressure"][0]["points"][-1]["y"] == pytest.approx(
        r.profile[-1].pressure / BAR, rel=1e-12)
    assert series["heat_flux"][0]["points"][3]["y"] == pytest.approx(r.profile[3].heat_flux / 1.0e6)
    assert "Dashed" not in channel_caption(r)


def test_two_passes_show_the_hotter_one_and_the_mean_flux(engine):
    deep = (6.0e-3, 5.0e-3, 8.0e-3)
    r = recorded(engine, replace(CHANNEL, route=ChannelRoute.TWO_PASS, chamber_depth=deep[0],
                                 throat_depth=deep[1], end_depth=deep[2]))
    _gas, _throat, _ahead, result = solution(engine, ChannelRoute.TWO_PASS, depths=deep)
    first, second = [s for s in result.stations if s.area == 0.0 and s.area_ratio == 1.0]
    assert value(r, "throat_gas_wall") == pytest.approx(max(first.gas_wall, second.gas_wall),
                                                        rel=1e-9)
    assert first.gas_wall != pytest.approx(second.gas_wall, rel=1e-6)
    assert value(r, "cooling.throat_heat_flux") == pytest.approx(
        0.5 * (first.heat_flux + second.heat_flux), rel=1e-9)
    assert "pass " in row(r, "highest_gas_wall").note
    curves = service.profile_series(r)["pressure"]
    assert [s["passage"] for s in curves] == [1, 2]
    for curve in curves:                                     # each pass draws its own stations only
        assert curve["points"] == [{"x": 1000.0 * p.x, "y": pytest.approx(p.pressure / BAR)}
                                   for p in r.profile if p.passage == curve["passage"]]
    assert "Dashed: the first pass" in channel_caption(r)


def test_one_and_a_half_passes_state_where_the_coolant_enters(engine):
    half = replace(CHANNEL, route=ChannelRoute.PASS_AND_A_HALF, inlet_area_ratio=3.0)
    r = recorded(engine, half)
    _gas, _throat, _ahead, result = solution(engine, ChannelRoute.PASS_AND_A_HALF,
                                             inlet_area_ratio=3.0)
    assert value(r, "pressure_loss") == pytest.approx(result.pressure_loss, rel=1e-9)
    assert value(r, "inlet_area_ratio") == 3.0
    assert row(recorded(engine), "inlet_area_ratio").state is NA
    missing = recorded(engine, replace(half, inlet_area_ratio=None))
    assert row(missing, "highest_gas_wall").reason == "area ratio where the coolant enters not stated"
    beyond = recorded(engine, replace(half, inlet_area_ratio=7.0))
    assert "one and a half passes enter" in row(beyond, "highest_gas_wall").reason


def test_the_factor_on_the_correlation(engine):
    """It belongs to LIQ-9: with a channel and without one."""
    r = recorded(engine, cooling=replace(COOLING, bartz_factor=0.5))
    _gas, _throat, _ahead, result = solution(engine, factor=0.5)
    assert value(r, "cooling.heat_load") == pytest.approx(result.heat, rel=1e-9)
    assert value(r, "cooling.bartz_factor") == 0.5 and r.schema_version == 8
    assert "times the stated factor 0.5" in row(r, "cooling.throat_heat_flux").note
    flat = replace(COOLING, wall_temperature=800.0)
    plain = recorded(engine, ChannelInputs(), flat)
    half = recorded(engine, ChannelInputs(), replace(flat, bartz_factor=0.5))
    for key in ("throat_heat_transfer_coefficient", "throat_heat_flux", "chamber_heat_flux",
                "heat_load"):
        assert value(half, f"cooling.{key}") == pytest.approx(
            0.5 * value(plain, f"cooling.{key}"), rel=1e-12), key
    assert value(half, "cooling.cooled_wall_area") == value(plain, "cooling.cooled_wall_area")
    assert plain.row("cooling.bartz_factor") is None and plain.schema_version == 7
    assert half.schema_version == 8 and half.rows_of("channel") == ()
    # LIQ-9's own cones, without a contour
    cone = replace(flat, diverging_half_angle=15.0 * DEG)
    bare = recorded(engine, ChannelInputs(), cone, ContourInputs())
    scaled = recorded(engine, ChannelInputs(), replace(cone, bartz_factor=0.5), ContourInputs())
    assert value(scaled, "cooling.heat_load") == pytest.approx(
        0.5 * value(bare, "cooling.heat_load"), rel=1e-12)


# ===========================================================================
# what is missing, what does not exist
# ===========================================================================

SOLVED = ("highest_gas_wall", "highest_coolant_wall", "throat_gas_wall", "throat_coolant_wall",
          "throat_coefficient", "pressure_loss", "highest_velocity", "highest_mach",
          "lowest_reynolds")
LIQ9_SOLVED = ("throat_heat_transfer_coefficient", "throat_heat_flux", "chamber_heat_flux",
               "cooled_wall_area", "heat_load", "coolant_outlet_pressure")


@pytest.mark.parametrize("key, words", [
    ("channels", "number of channels not stated"), ("rib", "rib thickness not stated"),
    ("chamber_depth", "channel depth at the chamber not stated"),
    ("throat_depth", "channel depth at the throat not stated"),
    ("end_depth", "channel depth at the cooled end not stated"),
    ("wall_thickness", "hot-wall thickness not stated"),
    ("wall_conductivity", "wall conductivity not stated"),
    ("roughness", "channel roughness not stated"),
    ("coolant_density", "coolant density not stated"),
    ("coolant_viscosity", "coolant viscosity not stated"),
    ("coolant_conductivity", "coolant conductivity not stated")])
def test_a_missing_dimension_is_named_once(engine, key, words):
    r = recorded(engine, replace(CHANNEL, **{key: None}))
    assert row(r, "highest_gas_wall").reason == words
    assert row(r, key).state is U
    for other in SOLVED[1:]:
        assert (row(r, other).state, row(r, other).reason) == (U, INCOMPLETE), other
    for other in LIQ9_SOLVED:
        assert (row(r, f"cooling.{other}").state, row(r, f"cooling.{other}").reason) == (
            U, INCOMPLETE), other
    assert row(r, "cooling.gas_viscosity").known             # the gas does not wait for the channel
    assert r.profile == () and service.profile_series(r)["gas_wall"] == []
    assert channel_caption(r) == ""


@pytest.mark.parametrize("change, words", [
    ({"throat_curvature": None}, "throat curvature not stated"),
    ({"coolant": None}, "coolant not stated"), ({"coolant_share": None}, "coolant share not stated"),
    ({"inlet_temperature": None}, "coolant inlet temperature not stated"),
    ({"inlet_pressure": None}, "coolant inlet pressure not stated"),
    ({"cooled_area_ratio": None}, "area ratio where the cooled wall ends not stated"),
    ({"cooled_area_ratio": 4000.0}, "beyond the nozzle exit")])
def test_a_missing_cooling_input_is_named(engine, change, words):
    r = recorded(engine, cooling=replace(COOLING, **change))
    assert words in row(r, "highest_gas_wall").reason
    assert row(r, "cooling.heat_load").reason == INCOMPLETE
    assert row(r, "pressure_loss").state is U


def test_the_channel_needs_the_contour(engine):
    r = recorded(engine, contour=ContourInputs())
    assert row(r, "highest_gas_wall").reason == "no LIQ-14 nozzle contour to lay the channel on"
    half = recorded(engine, contour=replace(CONTOUR, exit_angle=None))
    assert row(half, "highest_gas_wall").reason == "exit wall angle not stated"
    # the stated wall temperature is no fallback
    typed = recorded(engine, contour=ContourInputs(), cooling=replace(COOLING, wall_temperature=800.0))
    assert row(typed, "cooling.heat_load").state is U


def test_a_channel_without_a_solution_says_why_once(engine):
    r = recorded(engine, replace(CHANNEL, channels=5000.0))
    assert row(r, "highest_gas_wall").reason.startswith("no room for 5000 channels at A/At 1")
    assert row(r, "throat_width").reason == "the ribs take the whole circumference"
    for other in SOLVED[1:]:
        assert row(r, other).reason == NO_SOLUTION
    assert row(r, "cooling.heat_load").reason == NO_SOLUTION
    assert codes(r) == []


def test_a_wall_cooled_to_the_throat(engine):
    r = recorded(engine, cooling=replace(COOLING, cooled_area_ratio=1.0))
    assert row(r, "end_depth").state is NA and value(r, "highest_gas_wall") > 0.0
    assert r.inputs.channel.end_depth is None
    assert min(p.x for p in r.profile) < 0.0 == max(p.x for p in r.profile)


# ===========================================================================
# the coolant
# ===========================================================================

@requires_fluids
def test_a_fluid_model_and_its_speed_of_sound(engine):
    """The stub chain burns LCH4; its fluid is the frozen provider's methane."""
    r = recorded(engine, cooling=replace(COOLING, coolant_cp=None))
    for key in COOLANT_PROPERTY_FIELDS:
        assert row(r, key).state is NA and getattr(r.inputs.channel, key) is None
    assert 0.0 < value(r, "highest_mach") < 1.0
    # the same heat through the enthalpy balance of LIQ-9: the last station is the outlet
    last = r.profile[-1]
    assert value(r, "cooling.coolant_outlet_temperature") == pytest.approx(
        last.coolant_temperature, abs=1.0)


@requires_fluids
def test_a_coolant_that_would_boil_is_refused(engine):
    r = recorded(engine, cooling=replace(COOLING, coolant_cp=None, inlet_pressure=40.0 * BAR))
    assert "would boil on its wall" in row(r, "highest_gas_wall").reason


# ===========================================================================
# inputs, warnings, record
# ===========================================================================

@pytest.mark.parametrize("key, bad", [
    ("channels", 0.0), ("channels", 99.5), ("channels", math.inf), ("rib", 0.0),
    ("inlet_area_ratio", 1.0), ("throat_depth", -1.0e-3), ("wall_thickness", math.nan),
    ("wall_conductivity", 0.0), ("roughness", -1.0e-9), ("wall_limit", 0.0),
    ("coolant_density", 0.0)])
def test_an_input_outside_its_domain_is_refused(engine, key, bad):
    route = ChannelRoute.PASS_AND_A_HALF
    inputs = ConceptInputs(envelope=BELL, contour=CONTOUR, cooling=COOLING,
                           channel=replace(CHANNEL, route=route, inlet_area_ratio=3.0)).channel
    inputs = replace(inputs, **{key: bad})
    words = next(w for k, _n, _d, w in CHANNEL_FIELDS if k == key)
    issues = service.input_issues(ConceptInputs(channel=inputs))
    assert [(i.code, i.field) for i in issues] == [("CHANNEL_INPUT_INVALID", key)]
    assert issues[0].message.endswith(f"must be {words}.")
    with pytest.raises(ValueError):
        recorded(engine, inputs)


def test_what_does_not_apply_stays_on_the_page_and_out_of_the_record(engine):
    r = recorded(engine)
    basis, issues = concept_tests.resolve(engine)
    typed = ConceptInputs(contour=CONTOUR, envelope=BELL,
                          cooling=replace(COOLING, wall_temperature=-5.0),
                          channel=replace(CHANNEL, inlet_area_ratio=0.2))
    assert service.input_issues(service.effective_inputs(basis, typed)) == ()
    assert service.stale_reasons(r, basis, issues, typed) == []
    assert service.stale_reasons(r, basis, issues, replace(
        typed, channel=replace(CHANNEL, rib=1.1e-3))) == ["a stated input on this page changed"]


def test_without_a_route_nothing_changes(engine):
    plain = recorded(engine, ChannelInputs(), replace(COOLING, wall_temperature=800.0))
    typed = recorded(engine, replace(CHANNEL, route=None), replace(COOLING, wall_temperature=800.0))
    assert typed == plain and plain.schema_version == 7
    assert plain.rows_of("channel") == () and plain.profile == ()
    assert "channel" not in plain.to_json().replace("channel_", "")
    assert value(plain, "cooling.wall_temperature") == 800.0


def test_the_wall_limit(engine):
    hottest = value(recorded(engine), "highest_gas_wall")
    for limit, want in ((None, ["WALL_LIMIT_NOT_STATED"]), (hottest + 1.0, []),
                        (hottest - 1.0, ["WALL_OVER_LIMIT"])):
        got = codes(recorded(engine, replace(CHANNEL, wall_limit=limit)))
        assert [c for c in got if c.startswith("WALL")] == want


def test_the_two_jacket_losses_are_compared_and_neither_is_changed(stub_gateway, engine):
    loss = value(recorded(engine), "pressure_loss")

    def chain(**jacket):
        return concept_tests.chain(with_feed=False, fuel=with_jacket(concept_tests.FUEL, **jacket))

    same, other = chain(value=1.005 * loss), chain(value=1.05 * loss)
    assert "JACKET_LOSS_DIFFERS" not in codes(recorded(same))
    assert "JACKET_LOSS_DIFFERS" in codes(recorded(other))
    assert value(recorded(other), "stated_loss") == pytest.approx(1.05 * loss)
    assert value(recorded(other), "pressure_loss") == pytest.approx(loss, rel=1e-9)
    none = recorded(chain(mode=LossMode.NOT_APPLICABLE, value=None))
    assert row(none, "stated_loss").state is NA
    warning, = [w for w in service.channel_warnings(none) if w.code == "JACKET_LOSS_DIFFERS"]
    assert "LIQ-6 has no jacket loss" in warning.message


def test_a_fast_liquid_is_named(engine):
    calm = replace(CHANNEL, chamber_depth=2.0e-2, throat_depth=2.0e-2, end_depth=2.0e-2)
    assert value(recorded(engine, calm), "highest_velocity") < 61.0
    assert "COOLANT_TOO_FAST" not in codes(recorded(engine, calm))
    fast = replace(CHANNEL, chamber_depth=1.0e-3, throat_depth=1.0e-3, end_depth=1.0e-3)
    r = recorded(engine, fast, replace(COOLING, inlet_pressure=2000.0 * BAR))
    assert value(r, "highest_velocity") > 61.0 and "COOLANT_TOO_FAST" in codes(r)


def test_published_coolant_side_limits(engine):
    """NASA SP-8087 p. 62, read from the recorded coolant's name."""
    r = recorded(engine)
    hottest = value(r, "highest_coolant_wall")
    assert "COOLANT_WALL_ABOVE_PUBLISHED_LIMIT" not in codes(r)          # no limit printed for LCH4

    def renamed(text, wall):
        rows = tuple(replace(x, text=text) if x.id == "cooling.coolant"
                     else replace(x, value=wall) if x.id == "channel.highest_coolant_wall" else x
                     for x in r.rows)
        return [c for c in codes(replace(r, rows=rows)) if "PUBLISHED" in c]

    assert hottest > 0.0
    assert renamed("RP-1 (fuel)", 727.0) == [] and len(renamed("RP-1 (fuel)", 729.0)) == 1
    assert renamed("A-50 (fuel)", 588.0) == [] and len(renamed("A-50 (fuel)", 590.0)) == 1


def test_the_coolant_chooses_the_equation(engine, monkeypatch):
    """The stub chain burns methane, so another coolant's equation is exchanged for the coolant side only."""
    asked = []

    def unmeasured(propellant):
        asked.append(propellant)
        return CoolantEquation.FILM

    r = recorded(engine)
    assert "TN D-4332" in row(r, "throat_coefficient").note
    monkeypatch.setattr(channel_service, "coolant_equation", unmeasured)
    film = recorded(engine)
    *_rest, result = solution(engine, equation=CoolantEquation.FILM)
    assert asked == ["LCH4"]
    assert value(film, "highest_gas_wall") == pytest.approx(max(s.gas_wall for s in result.stations), rel=1e-9)
    assert value(r, "highest_gas_wall") != pytest.approx(value(film, "highest_gas_wall"), rel=1e-3)
    assert row(film, "throat_coefficient").note == "Colburn's equation with properties at the film temperature"


def test_the_two_limits_of_the_coolant_side(engine):
    r = recorded(engine)
    film, tube = (channel_service.EQUATION_NOTES[e] for e in (CoolantEquation.FILM, CoolantEquation.HEATED_TUBE))

    def side(note, ratio=2.0, inlet=120.0, pressure=250.0 * BAR, coolant="LH2"):
        changed = {"channel.throat_coefficient": dict(note=note),
                   "cooling.coolant": dict(text=f"{coolant} (fuel)"),
                   "cooling.coolant_inlet_temperature": dict(value=inlet),
                   "cooling.coolant_inlet_pressure": dict(value=pressure)}
        rows = tuple(replace(x, **changed.get(x.id, {})) for x in r.rows)
        first = r.profile[0]._replace(coolant_wall=ratio * r.profile[0].coolant_temperature)
        cool = tuple(p._replace(coolant_wall=p.coolant_temperature) for p in r.profile[1:])
        return [c for c in codes(replace(r, rows=rows, profile=(first, *cool)))
                if c in ("COOLANT_SIDE_UNTESTED", "COOLANT_NEAR_CRITICAL")]

    assert side(film, 3.49) == [] and side(film, 3.51) == ["COOLANT_SIDE_UNTESTED"]
    assert side(tube, 9.0) == [] and side(film, 2.0, 30.0, 20.0 * BAR) == []
    assert side(tube, 9.0, 41.9, 36.5 * BAR) == ["COOLANT_NEAR_CRITICAL"]
    for inlet, pressure in ((42.0, 20.0), (30.0, 36.6), (30.0, 12.8)):
        assert side(tube, 9.0, inlet, pressure * BAR) == []
    # methane was measured from 130 bar up, and from 73 bar up with a warm inlet
    assert side(tube, 3.0, 120.0, 129.0 * BAR, "LCH4") == ["COOLANT_SIDE_UNTESTED"]
    for inlet, pressure in ((120.0, 130.0), (289.0, 80.0)):
        assert side(tube, 3.0, inlet, pressure * BAR, "LCH4") == []


def test_version_eight_round_trips_and_a_hand_edit_is_refused(engine):
    r = recorded(engine)
    payload = json.loads(r.to_json())
    assert payload["version"] == r.schema_version == 8
    back = ConceptRecord.from_json(r.to_json())
    assert back == r and back.profile == r.profile
    assert service.channel_warnings(back) == service.channel_warnings(r)
    assert service.profile_series(back) == service.profile_series(r)
    with pytest.raises(RequirementFormatError, match="content is version 8, not 7"):
        ConceptRecord.from_dict(dict(payload, version=7))
    edited = json.loads(r.to_json())
    edited["channel_profile"]["stations"][4][4] += 1.0
    with pytest.raises(RequirementFormatError, match="fingerprint"):
        ConceptRecord.from_dict(edited)
    edited["channel_profile"]["columns"][0] = "pass"
    with pytest.raises(RequirementFormatError, match="unknown channel-profile columns"):
        ConceptRecord.from_dict(edited)
    payload["inputs"]["channel"]["ribs"] = 1.0
    with pytest.raises(RequirementFormatError, match="unknown channel inputs"):
        ConceptRecord.from_dict(payload)
    with pytest.raises(ValueError, match="belongs to a channel"):
        replace(r, inputs=replace(r.inputs, channel=ChannelInputs()))


def test_the_vehicle_side_reads_a_version_eight_record(engine):
    inputs = {"engine_mass": concept_tests.INPUTS.engine_mass,
              "mass_basis": concept_tests.INPUTS.mass_basis}
    new = read_concept(recorded(engine, **inputs).to_dict())
    old = read_concept(recorded(engine, ChannelInputs(), **inputs).to_dict())
    assert replace(old, fingerprint=new.fingerprint) == new


@pytest.mark.parametrize("channel", [CHANNEL, replace(CHANNEL, channels=5000.0)])
def test_the_drawn_pages_take_a_record_with_a_channel(engine, channel):
    """The schematic and the animation read LIQ-9's rows, one of which no longer applies."""
    r = recorded(engine, channel)
    top = schematic.topology(r)
    assert schematic.layout(top) and schematic.describe(top) and cycle_tour(top, r).steps
    for key, _title in SCENES:
        assert scene(key, top, r).key == key
    shown = {v.row_id: v for v in scene("cooling", top, r).tour.picks["wall"].values}
    assert shown["cooling.wall_temperature"].state == "Not applicable"
    assert shown["cooling.throat_heat_flux"].known is bool(r.profile)


# ===========================================================================
# presentation
# ===========================================================================

def test_the_page_shows_the_inputs_this_channel_uses():
    def keys(channel, cooling=COOLING):
        return {k for k, *_ in channel_field_display(cooling, channel)}

    everything = {k for k, *_ in CHANNEL_FIELDS}
    assert [k for k, *_ in CHANNEL_FIELD_DISPLAY] == [k for k, *_ in CHANNEL_FIELDS]
    assert [f.name for f in fields(ChannelInputs)] == ["route", *(k for k, *_ in CHANNEL_FIELDS)]
    assert keys(ChannelInputs()) == set()
    half = ChannelInputs(route=ChannelRoute.PASS_AND_A_HALF)
    assert keys(half) == everything
    assert keys(ChannelInputs(route=ChannelRoute.TWO_PASS)) == everything - {"inlet_area_ratio"}
    assert keys(half, replace(COOLING, coolant_cp=None)) == everything - set(COOLANT_PROPERTY_FIELDS)
    assert keys(half, replace(COOLING, cooled_area_ratio=1.0)) == everything - {"end_depth"}
    assert {k for k, *_ in cooling_field_display(True)} - {
        k for k, *_ in cooling_field_display(True, True)} == {"wall_temperature"}


def test_the_ledger_shows_the_units_of_a_channel(engine):
    rows = {x["rowKey"]: x for x in service.ledger_rows(recorded(engine))}
    assert (rows["channel.rib"]["rowValue"], rows["channel.rib"]["rowUnit"]) == ("1.000", "mm")
    assert (rows["channel.roughness"]["rowValue"], rows["channel.roughness"]["rowUnit"]) == ("2", "µm")
    assert rows["channel.channels"]["rowValue"] == "120"
    assert rows["channel.pressure_loss"]["rowUnit"] == "bar"
    assert "manifold" in rows["channel.pressure_loss"]["rowReason"]
