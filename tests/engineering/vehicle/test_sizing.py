"""AER-7: a one-stage rocket sized from its payload and apogee."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from rocketforge.core.result import Severity, Status
from rocketforge.engine.vehicle import large_sizing, small_sizing
from rocketforge.engineering.vehicle import (
    FlightInputs,
    analyse_vehicle,
    mass_properties,
    simulate_flight,
)
from rocketforge.engineering.vehicle.mass import fin_set_mass
from rocketforge.engineering.vehicle.sizing import (
    SEA_LEVEL_PRESSURE,
    TRADE_FACTORS,
    build_trial,
    fly_trial,
    ideal_propellant_mass,
    size_vehicle,
    trade_variable,
)
from rocketforge.physics.aerodynamics import NoseShape
from rocketforge.physics.atmosphere import standard_atmosphere
from rocketforge.physics.flight import WGS84_SPHERICAL, vertical_apogee


def _with(inputs, part, **changes):
    return replace(inputs, **{part: replace(getattr(inputs, part), **changes)})


@pytest.fixture(scope="module")
def small():
    return size_vehicle(small_sizing())


@pytest.fixture(scope="module")
def large():
    return size_vehicle(large_sizing())


@pytest.fixture(scope="module", params=["small", "large"])
def either(request):
    return request.getfixturevalue(request.param)


# -- the sized rocket satisfies every statement ---------------------------------


def test_the_rocket_reaches_the_target(either):
    s = either.value
    assert s.ascent.apogee == pytest.approx(s.inputs.mission.target_apogee, rel=1e-6)
    assert fly_trial(s.inputs, build_trial(s.inputs, s.trial.propellant_mass)).apogee \
        == s.ascent.apogee


def test_masses_thrust_and_burn_time_follow_the_statements(either):
    s = either.value
    t, p, m = s.trial, s.inputs.propulsion, s.inputs.mission
    assert t.structure_mass / (t.structure_mass + t.propellant_mass) == pytest.approx(
        p.structural_coefficient)
    assert t.liftoff_mass == pytest.approx(m.payload_mass + t.structure_mass + t.propellant_mass)
    weight = t.liftoff_mass * WGS84_SPHERICAL.acceleration(m.site_altitude)
    assert t.thrust / weight == pytest.approx(p.thrust_to_weight)
    assert t.thrust * t.burn_time / t.propellant_mass == pytest.approx(p.exhaust_velocity)
    # the vehicle handed on carries the same masses, fins included
    assert mass_properties(t.vehicle, 0.0).mass == pytest.approx(t.liftoff_mass)
    assert mass_properties(t.vehicle, t.burn_time).mass == pytest.approx(t.dry_mass)
    fins = fin_set_mass(t.vehicle.fin_sets[0], t.diameter / 2.0).mass
    assert 0.0 < fins < t.structure_mass


def test_the_body_holds_the_propellant(either):
    s = either.value
    t, p, b = s.trial, s.inputs.propulsion, s.inputs.body
    section = math.pi * t.diameter ** 2 / 4.0 * t.propulsion_length
    assert section * p.fill_fraction * p.propellant_density == pytest.approx(t.propellant_mass)
    assert t.length == pytest.approx(
        b.nose_fineness * t.diameter + s.inputs.mission.payload_length + t.propulsion_length)
    if b.diameter is None:
        assert t.length / t.diameter == pytest.approx(b.fineness)
    else:
        assert t.diameter == b.diameter


def test_the_fins_give_the_stated_margin_at_its_worst_instant(either):
    s = either.value
    frames = analyse_vehicle(s.trial.vehicle, 0.0).value.frames
    assert min(f.margin for f in frames) == pytest.approx(s.inputs.fins.margin, abs=1e-6)
    assert s.trial.margin == pytest.approx(s.inputs.fins.margin, abs=1e-6)


def test_the_masses_sit_where_the_statements_put_them(either):
    s = either.value
    t, v = s.trial, s.trial.vehicle
    payload, structure = v.mass_items
    assert payload.x_cg == pytest.approx(t.nose_length + s.inputs.mission.payload_length / 2.0)
    assert structure.x_cg == pytest.approx(s.inputs.body.structure_cg * t.length)
    assert v.motor.propellant_x_cg == pytest.approx(t.length - t.propulsion_length / 2.0)
    (fins,) = v.fin_sets
    assert fins.root_leading_edge + fins.root_chord == pytest.approx(t.length)


def test_burnout_is_the_worst_instant_when_the_structure_is_heavy_aft():
    """The propellant then sits ahead of the rest, and burning it moves the CG aft."""
    inputs = _with(_with(large_sizing(), "body", structure_cg=0.8), "mission", payload_mass=20.0)
    margins = [f.margin for f in
               analyse_vehicle(build_trial(inputs, 290.0).vehicle, 0.0).value.frames]
    assert margins[-1] < margins[0]
    assert min(margins) == margins[-1] == pytest.approx(inputs.fins.margin, abs=1e-6)


def test_no_smaller_rocket_reaches_the_target(either):
    s = either.value
    built = 0
    for share in (0.4, 0.6, 0.8, 0.95, 0.999):
        try:
            trial = build_trial(s.inputs, share * s.trial.propellant_mass)
        except Exception as refused:
            assert "No fin span" in str(refused)        # too short for the stated margin
            continue
        built += 1
        assert fly_trial(s.inputs, trial).apogee < s.inputs.mission.target_apogee
    assert built >= 3


def test_the_speed_budget_closes(either):
    s = either.value
    b = s.budget
    assert b.ideal - b.gravity - b.drag == pytest.approx(b.burnout_speed, rel=2e-4)
    assert min(b.gravity, b.drag) > 0.0
    if s.trial.exit_area is None:
        c = s.inputs.propulsion.exhaust_velocity
        assert b.ideal == pytest.approx(c * math.log(s.trial.mass_ratio), rel=2e-4)


def test_the_history_holds_every_flight_and_the_answer(either):
    s = either.value
    assert any(t is s.trial for t, _ in s.history)
    ordered = sorted((t.propellant_mass, a) for t, a in s.history if a is not None)
    assert all(a1 > a0 for (_, a0), (_, a1) in zip(ordered, ordered[1:]))


# -- compared with something else --------------------------------------------------


def test_the_drag_free_rocket_is_smaller_and_solves_the_closed_form(either):
    s = either.value
    p, m = s.inputs.propulsion, s.inputs.mission
    ideal = ideal_propellant_mass(s.inputs)
    assert 0.0 < ideal < s.trial.propellant_mass
    liftoff = m.payload_mass + ideal / (1.0 - p.structural_coefficient)
    g = WGS84_SPHERICAL.acceleration(m.site_altitude)
    burn = ideal * p.exhaust_velocity / (p.thrust_to_weight * liftoff * g)
    assert vertical_apogee(p.exhaust_velocity, liftoff / (liftoff - ideal), burn, g) \
        == pytest.approx(m.target_apogee, rel=1e-9)
    assert s.ideal_apogee > s.ascent.apogee


def test_the_flight_simulation_model_agrees_on_the_small_rocket(small):
    """AER-6a has attitude, normal force and damping; with no wind they change little."""
    s = small.value
    i = s.inputs
    flown = simulate_flight(s.trial.vehicle, FlightInputs(
        aero_source="estimate", site_altitude=0.0, rail_length=i.mission.rail_length,
        rail_elevation=i.mission.rail_elevation, wind_speed=0.0, turbulence_intensity=0.0,
        seed=1, roughness=i.roughness, fin_profile=i.fin_profile)).value
    assert flown.apogee == pytest.approx(s.ascent.apogee, rel=1e-3)


# -- the vacuum exhaust velocity -----------------------------------------------------


def test_the_exit_area_comes_from_the_two_exhaust_velocities(large):
    s = large.value
    p = s.inputs.propulsion
    gained = s.trial.exit_area * SEA_LEVEL_PRESSURE
    assert gained == pytest.approx(
        s.trial.mass_flow * (p.vacuum_exhaust_velocity - p.exhaust_velocity))
    # the samples show the thrust rising from the sea-level to near the vacuum value
    burning = [x.thrust for x in s.ascent.samples if x.time <= s.trial.burn_time and x.thrust > 0]
    assert burning[0] == pytest.approx(s.trial.thrust)
    assert 0.9 * gained < burning[-1] - burning[0] < gained


def test_without_a_vacuum_value_the_thrust_is_constant_and_the_rocket_is_larger(large):
    flat = size_vehicle(_with(large_sizing(), "propulsion", vacuum_exhaust_velocity=None))
    assert flat.value.trial.exit_area is None
    assert flat.value.trial.propellant_mass > large.value.trial.propellant_mass
    assert "THRUST_AT_ONE_PRESSURE" in {d.code for d in flat.diagnostics}


# -- what it says about itself ---------------------------------------------------------


def test_a_supersonic_flight_warns_that_the_margin_is_subsonic(small, large):
    assert large.status is Status.OK_WITH_WARNINGS
    codes = {d.code: d.severity for d in large.diagnostics}
    assert codes["MARGIN_IS_SUBSONIC"] is Severity.WARNING
    assert codes["DRAG_OFF_ABOVE_86_KM"] is Severity.INFO
    assert small.status is Status.OK
    assert "MARGIN_IS_SUBSONIC" not in {d.code for d in small.diagnostics}


@pytest.mark.parametrize("part, changes, field", [
    ("mission", {"payload_mass": 0.0}, "payload_mass"),
    ("mission", {"target_apogee": None}, "target_apogee"),
    ("mission", {"rail_elevation": 0.0}, "rail_elevation"),
    ("mission", {"rail_elevation": 2.0}, "rail_elevation"),
    ("mission", {"site_altitude": 60000.0}, "site_altitude"),
    ("propulsion", {"exhaust_velocity": math.nan}, "exhaust_velocity"),
    ("propulsion", {"propellant_density": -1.0}, "propellant_density"),
    ("propulsion", {"fill_fraction": 1.01}, "fill_fraction"),
    ("propulsion", {"thrust_to_weight": 1.0}, "thrust_to_weight"),
    ("propulsion", {"structural_coefficient": 1.0}, "structural_coefficient"),
    ("propulsion", {"vacuum_exhaust_velocity": 1000.0}, "vacuum_exhaust_velocity"),
    ("body", {"structure_cg": 0.0}, "structure_cg"),
    ("body", {"fineness": 12.0}, "fineness"),            # the diameter is stated too
    ("body", {"diameter": None}, "fineness"),            # neither is
    ("body", {"diameter": None, "fineness": 5.9}, "fineness"),   # nose plus root is 6
    ("fins", {"count": 2}, "fin_count"),
    ("fins", {"count": 4.0}, "fin_count"),
    ("fins", {"margin": 0.0}, "margin"),
])
def test_a_statement_outside_its_range_is_refused(part, changes, field):
    solution = size_vehicle(_with(small_sizing(), part, **changes))
    assert solution.value is None and solution.status is Status.NO_SOLUTION
    assert [(d.code, d.field) for d in solution.diagnostics] == [("SIZING_INPUT_INVALID", field)]


@pytest.mark.parametrize("rows", [
    (), ((0.0, 0.4),), ((0.1, 0.4), (5.0, 0.3)), ((0.0, 0.4), (0.0, 0.3)), ((0.0, 0.0), (5.0, 0.3)),
])
def test_a_bad_drag_table_is_refused(rows):
    solution = size_vehicle(replace(large_sizing(), drag_table=rows))
    assert [d.code for d in solution.diagnostics] == ["DRAG_TABLE_INVALID"]


def test_the_drag_source_is_stated_with_what_it_needs():
    assert size_vehicle(replace(small_sizing(), drag_source="")).value is None
    missing = size_vehicle(replace(small_sizing(), roughness=None, fin_profile=None))
    assert {d.field for d in missing.diagnostics} == {"roughness", "fin_profile"}


def test_a_target_past_the_structural_limit_is_refused_by_name():
    heavy = size_vehicle(_with(large_sizing(), "propulsion", structural_coefficient=0.6))
    (d,) = heavy.diagnostics
    assert d.code == "TARGET_NOT_REACHED" and "1.67" in d.message
    assert ideal_propellant_mass(_with(large_sizing(), "propulsion",
                                       structural_coefficient=0.9)) is None


def test_a_drag_source_that_ends_too_early_is_refused_by_name():
    short = size_vehicle(replace(large_sizing(), drag_table=((0.0, 0.42), (2.0, 0.54))))
    (d,) = short.diagnostics
    assert d.code == "DRAG_SOURCE_ENDS" and "Mach 2" in d.message


def test_the_drag_estimate_ends_where_its_nose_data_end():
    haack = _with(_with(small_sizing(), "body", nose_shape=NoseShape.HAACK),
                  "mission", target_apogee=8000.0)
    (d,) = size_vehicle(haack).diagnostics
    assert d.code == "DRAG_SOURCE_ENDS" and "another nose shape" in d.message


def test_a_margin_out_of_reach_is_refused_by_name():
    stubby = size_vehicle(_with(small_sizing(), "body", diameter=0.09))
    assert stubby.diagnostics[0].code == "MARGIN_NOT_REACHED"
    greedy = size_vehicle(_with(small_sizing(), "fins", density=60000.0))
    assert greedy.diagnostics[0].code in ("FINS_OVER_STRUCTURE", "MARGIN_NOT_REACHED")


def test_a_fin_root_longer_than_the_tube_is_refused_by_name():
    long_root = _with(_with(small_sizing(), "fins", root_chord=30.0), "mission",
                      payload_length=0.0)
    with pytest.raises(Exception, match="longer than the tube"):
        build_trial(long_root, 0.1)


def test_small_rockets_that_cannot_be_built_do_not_stop_the_search(small):
    """Half the drag-free propellant gives a body too short for its fins."""
    inputs = small_sizing()
    with pytest.raises(Exception, match="No fin span"):
        build_trial(inputs, ideal_propellant_mass(inputs) / 2.0)
    assert small.value is not None


# -- the trade ------------------------------------------------------------------------------


def test_the_trade_sizes_again_for_each_multiple(large):
    points = list(trade_variable(large_sizing(), "structural_coefficient"))
    assert [p.value for p in points] == pytest.approx([0.3 * f for f in TRADE_FACTORS])
    masses = [p.liftoff_mass for p in points]
    assert all(b > a for a, b in zip(masses, masses[1:]))
    assert masses[TRADE_FACTORS.index(1.0)] == pytest.approx(large.value.trial.liftoff_mass)


def test_the_trade_moves_both_exhaust_velocities_and_names_what_is_missing():
    points = {round(p.value): p for p in trade_variable(large_sizing(), "exhaust_velocity")}
    alone = size_vehicle(_with(large_sizing(), "propulsion", exhaust_velocity=2350.0 * 0.9,
                               vacuum_exhaust_velocity=2750.0 * 0.9))
    assert points[2115].liftoff_mass == pytest.approx(alone.value.trial.liftoff_mass)
    weak = list(trade_variable(large_sizing(), "thrust_to_weight"))
    assert weak[0].liftoff_mass is None and weak[0].reason == "DRAG_SOURCE_ENDS"


def test_the_structural_coefficient_stops_below_one_and_an_unstated_value_is_an_error():
    values = [p.value for p in trade_variable(small_sizing(), "structural_coefficient")]
    assert max(values) < 1.0 and len(values) == 7
    with pytest.raises(ValueError, match="fineness"):
        next(trade_variable(small_sizing(), "fineness"))


@pytest.mark.parametrize("altitude", [0.0, 1500.0, 3000.0])
def test_the_flown_thrust_to_weight_is_the_stated_one_at_any_site(altitude):
    s = size_vehicle(_with(large_sizing(), "mission", site_altitude=altitude)).value
    first = s.ascent.samples[0]
    g = WGS84_SPHERICAL.acceleration(altitude)
    assert first.thrust / (first.mass * g) == pytest.approx(3.0, rel=1e-12)
    assert first.thrust == pytest.approx(s.trial.site_thrust, rel=1e-12)
    # the nozzle: F at the stated c, plus the pressure it no longer pushes against
    p = standard_atmosphere("ussa1976", altitude).value.pressure
    assert s.trial.site_thrust == pytest.approx(
        s.trial.thrust + (SEA_LEVEL_PRESSURE - p) * s.trial.exit_area, rel=1e-12)
    assert s.trial.thrust == pytest.approx(
        s.trial.mass_flow * s.inputs.propulsion.exhaust_velocity, rel=1e-12)
    assert (s.trial.site_thrust > s.trial.thrust) == (altitude > 0.0)
