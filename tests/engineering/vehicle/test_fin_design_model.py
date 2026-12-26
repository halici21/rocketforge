"""AER-3: the TN 4197 flutter screen, the fin load and span sizing.

The flutter oracles come from the report itself: its constant 39.3 (Eq. 18)
and its worked example (p. 6: A = 2, t/c = 4 % gives X of about 1.25e6 psi).
"""

from __future__ import annotations

import dataclasses
import math

import pytest

from rocketforge.core.result import Status
from rocketforge.engine.vehicle import (
    EXAMPLE_FLIGHT_CONDITIONS,
    EXAMPLE_VEHICLES,
    small_example,
    vehicle_from_dict,
    vehicle_to_dict,
)
from rocketforge.engineering.vehicle import (
    FlightCondition,
    analyse_vehicle,
    fin_load,
    flight_state,
    flutter_screen,
    flutter_versus_altitude,
    flutter_versus_span,
    margin_versus_span,
    size_span,
)
from rocketforge.physics.aerodynamics import (
    fin_normal_force,
    flutter_constant,
    flutter_parameter_x,
    flutter_speed_index,
    panel_aspect_ratio,
    single_fin_cn_alpha,
    trapezoidal_fin_mac,
)

PSI = 6894.757293168361


def codes(solution):
    return {d.code for d in solution.diagnostics}


def test_constant_reproduces_the_reports_39_3():
    assert flutter_constant() * 14.7 == pytest.approx(39.3, abs=0.01)


def test_reports_worked_example_x():
    # p. 6: "a value of X of about 1.25 x 10^6 pounds per square inch".
    assert flutter_parameter_x(2.0, 0.04, 14.7) == pytest.approx(1.25e6, rel=0.03)


def test_index_is_unit_free():
    si = flutter_speed_index(26e9, 101325.0, 340.0, 1.5, 0.5, 0.03)
    imperial = flutter_speed_index(26e9 / PSI, 101325.0 / PSI, 340.0, 1.5, 0.5, 0.03)
    assert si == pytest.approx(imperial, rel=1e-12)


def test_index_trends():
    base = flutter_speed_index(26e9, 50e3, 300.0, 1.5, 0.5, 0.03)
    assert flutter_speed_index(52e9, 50e3, 300.0, 1.5, 0.5, 0.03) == pytest.approx(base * math.sqrt(2))
    assert flutter_speed_index(26e9, 50e3, 300.0, 1.5, 0.5, 0.04) > base
    assert flutter_speed_index(26e9, 50e3, 300.0, 2.0, 0.5, 0.03) < base
    assert flutter_speed_index(26e9, 100e3, 300.0, 1.5, 0.5, 0.03) < base


def test_panel_aspect_ratio_is_span_over_midchord():
    assert panel_aspect_ratio(0.1, 0.12, 0.08) == pytest.approx(0.1 / 0.1)


def condition(key="small"):
    return FlightCondition(*EXAMPLE_FLIGHT_CONDITIONS[key])


def test_flight_state_uses_the_standard_atmosphere():
    s = flight_state(FlightCondition(0.5, 0.0, 0.0)).value
    assert s.pressure == pytest.approx(101325.0)
    assert s.speed == pytest.approx(0.5 * 340.294, rel=1e-4)
    assert s.dynamic_pressure == pytest.approx(0.5 * 1.225 * s.speed ** 2, rel=1e-3)


def test_flutter_screen_matches_the_relation_by_hand():
    v = small_example()
    fins = v.fin_sets[0]
    screen = flutter_screen(v, 0, condition()).value
    s = screen.state
    expected = s.speed_of_sound * math.sqrt(fins.shear_modulus / (
        flutter_constant() * s.pressure * screen.aspect_ratio ** 3
        / ((fins.thickness / fins.root_chord) ** 3 * (screen.aspect_ratio + 2))
        * (fins.tip_chord / fins.root_chord + 1) / 2))
    assert screen.flutter_speed == pytest.approx(expected, rel=1e-12)
    assert screen.ratio == pytest.approx(screen.flutter_speed / s.speed)


def test_flutter_below_flight_speed_is_warned():
    v = small_example()
    soft = dataclasses.replace(v, fin_sets=(dataclasses.replace(v.fin_sets[0], shear_modulus=2e8),))
    s = flutter_screen(soft, 0, condition())
    assert s.status is Status.OK_WITH_WARNINGS
    assert "FLUTTER_INDEX_BELOW_FLIGHT_SPEED" in codes(s)


def test_flutter_needs_stiffness():
    v = small_example()
    bare = dataclasses.replace(v, fin_sets=(dataclasses.replace(v.fin_sets[0], shear_modulus=None),))
    assert "FIN_STIFFNESS_NOT_STATED" in codes(flutter_screen(bare, 0, condition()))


def test_flutter_index_falls_with_lower_altitude():
    curve = flutter_versus_altitude(small_example(), 0, condition(), top=20000.0, count=5)
    speeds = [vf for _, vf in curve]
    assert speeds[0] < speeds[-1]


def test_fin_load_by_hand_and_root_moment():
    v = small_example()
    fins = v.fin_sets[0]
    c = condition()
    load = fin_load(v, 0, c).value
    r = v.reference_diameter / 2
    cn1 = single_fin_cn_alpha(fins.root_chord, fins.tip_chord, fins.span, fins.sweep_distance,
                              v.reference_area, c.mach)
    expected = fin_normal_force(load.state.dynamic_pressure, v.reference_area, cn1,
                                1 + r / (fins.span + r), c.angle_of_attack)
    assert load.normal_force == pytest.approx(expected)
    _, y_mac, _ = trapezoidal_fin_mac(fins.root_chord, fins.tip_chord, fins.span, fins.sweep_distance)
    assert load.root_moment == pytest.approx(expected * y_mac)
    doubled = fin_load(v, 0, dataclasses.replace(c, angle_of_attack=2 * c.angle_of_attack))
    assert doubled.value.normal_force == pytest.approx(2 * load.normal_force)


def test_fin_load_refuses_supersonic_and_warns_high_alpha():
    v = small_example()
    assert "FIN_LOAD_SUPERSONIC" in codes(fin_load(v, 0, FlightCondition(1.2, 1000.0, 0.03)))
    assert "ANGLE_OF_ATTACK_ABOVE_LINEAR" in codes(fin_load(v, 0, FlightCondition(0.5, 0.0, math.radians(12.0))))


def test_invalid_condition_is_refused():
    assert "FLIGHT_CONDITION_INVALID" in codes(flight_state(FlightCondition(0.0, 0.0, 0.0)))
    assert "FLIGHT_CONDITION_INVALID" in codes(flight_state(FlightCondition(0.5, 0.0, math.radians(95.0))))


@pytest.mark.parametrize("key", sorted(EXAMPLE_VEHICLES))
def test_sized_span_reaches_the_target(key):
    v = EXAMPLE_VEHICLES[key]()
    index = len(v.fin_sets) - 1
    sized = size_span(v, index, 2.0)
    assert sized.status is Status.OK
    again = dataclasses.replace(v, fin_sets=v.fin_sets[:index] + (
        dataclasses.replace(v.fin_sets[index], span=sized.value.sized_span),))
    assert analyse_vehicle(again).value.minimum_margin.margin == pytest.approx(2.0, abs=1e-6)


def test_margin_peaks_because_fin_mass_moves_the_cg_aft_and_flutter_falls():
    v = small_example()
    margins = [m for _, m in margin_versus_span(v, 0, count=9)]
    speeds = [s for _, s in flutter_versus_span(v, 0, condition(), count=9)]
    peak = margins.index(max(margins))
    assert 0 < peak < len(margins) - 1
    assert all(b > a for a, b in zip(margins[:peak], margins[1:peak + 1]))
    assert all(b < a for a, b in zip(speeds, speeds[1:]))
    # Without the fins' own mass the margin only rises.
    light = dataclasses.replace(v, fin_sets=(dataclasses.replace(
        v.fin_sets[0], thickness=None, material_density=None, shear_modulus=None),))
    bare = [m for _, m in margin_versus_span(light, 0, count=9)]
    assert all(b > a for a, b in zip(bare, bare[1:]))


def test_two_crossings_give_the_smaller_span():
    v = small_example()
    curve = margin_versus_span(v, 0, count=41)
    peak_span, peak = max(curve, key=lambda p: p[1])
    target = peak - 0.05
    sized = size_span(v, 0, target).value
    assert sized.sized_span < peak_span
    assert sized.sized_margin == pytest.approx(target, abs=1e-6)


def test_unreachable_target_is_refused():
    assert "TARGET_NOT_BRACKETED" in codes(size_span(small_example(), 0, 50.0))


def test_shear_modulus_round_trips():
    v = small_example()
    assert vehicle_from_dict(vehicle_to_dict(v)).fin_sets[0].shear_modulus == v.fin_sets[0].shear_modulus


@pytest.mark.parametrize("stated", [0.004, 0.02, 0.3, 1.2, 5.0])
def test_the_sized_span_does_not_depend_on_the_stated_one(stated):
    v = small_example()
    first = size_span(v, 0, 2.0).value.sized_span
    other = dataclasses.replace(v, fin_sets=(dataclasses.replace(v.fin_sets[0], span=stated),))
    assert size_span(other, 0, 2.0).value.sized_span == pytest.approx(first, rel=1e-5)


def test_a_target_below_every_span_is_refused_by_name():
    # Without fins this vehicle already has more margin than -20 cal.
    r = size_span(small_example(), 0, -20.0)
    assert codes(r) == {"TARGET_ALREADY_EXCEEDED"}
    assert "-20" in r.diagnostics[0].message
