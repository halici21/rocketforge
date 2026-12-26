"""The strength rules of HW-1 against hand values and against the stress they invert."""

from __future__ import annotations

import math

import pytest

from rocketforge.engineering import structure as st


def test_a_cylinder_carries_the_pressure_as_hoop_stress():
    # 12 MPa on 79 mm at 266.7 MPa: 3.555 mm by hand
    assert st.cylinder_thickness(12e6, 0.079, 800e6 / 3) == pytest.approx(3.555e-3, rel=1e-6)


def test_a_two_to_one_dome_is_a_fifth_thicker_than_its_cylinder():
    assert (st.ellipsoidal_dome_thickness(5e6, 0.06, 2e8)
            == pytest.approx(1.2 * st.cylinder_thickness(5e6, 0.06, 2e8)))


def test_a_clamped_plate_bends_to_the_stated_stress_at_its_rim():
    p, r, stress, share = 4.9e6, 0.056, 1.6667e8, 0.6
    t = st.clamped_plate_thickness(p, r, stress, share)
    moment = p * r ** 2 / 8.0                                   # the table's edge moment
    assert 6.0 * moment / t ** 2 / share == pytest.approx(stress)


def test_holes_that_touch_leave_no_plate():
    assert st.ligament_efficiency(10.0, 4.0) == pytest.approx(0.6)
    with pytest.raises(ValueError, match="touch"):
        st.ligament_efficiency(4.0, 4.0)


def test_the_bore_passes_the_flow():
    d = st.bore_diameter(5.32, 1141.0, 8.0)
    assert 1141.0 * 8.0 * math.pi * d ** 2 / 4.0 == pytest.approx(5.32)


@pytest.mark.parametrize(("size", "area"), [(8, 36.6), (10, 58.0), (12, 84.3), (16, 157.0), (20, 245.0)])
def test_bolt_stress_areas_are_the_standard_s_printed_ones(size, area):
    """ISO 898-1 prints the areas, mm², to three digits."""
    assert st.bolt_stress_area(size * 1e-3, st.BOLT_PITCHES[size] * 1e-3) * 1e6 == pytest.approx(area, rel=3e-3)


def test_the_bolts_hold_the_joint_with_the_stated_factor_and_no_bolt_is_spare():
    load, area, proof, share, factor = 67.5e3, 36.6e-6, 580e6, 0.65, 2.0
    count = st.bolt_count(load, area, proof, share, factor)
    assert count * area * proof * share >= factor * load > (count - 1) * area * proof * share


def test_the_separating_load_counts_a_ring_of_another_pressure():
    whole = st.separating_load(4e6, 0.07)
    assert st.separating_load(4e6, 0.07, 0.05) + st.separating_load(4e6, 0.05) == pytest.approx(whole)


def test_the_flange_ring_is_the_thin_ring_in_the_limit_and_thicker_than_it():
    load, lever, stress = 67e3, 0.012, 1.67e8
    exact = st.ring_flange_thickness(load, lever, 0.070, 0.090, stress)
    thin = math.sqrt(3.0 * load * lever / (math.pi * 0.020 * stress))
    assert thin < exact < 1.1 * thin
    narrow = st.ring_flange_thickness(load, lever, 0.070, 0.0701, stress)
    assert narrow == pytest.approx(math.sqrt(3.0 * load * lever / (math.pi * 1e-4 * stress)), rel=1e-3)


@pytest.mark.parametrize("call", [
    lambda: st.cylinder_thickness(0.0, 1.0, 1.0), lambda: st.cylinder_thickness(1.0, math.nan, 1.0),
    lambda: st.clamped_plate_thickness(1.0, 1.0, 1.0, 1.5), lambda: st.bolt_stress_area(1.0, 1.0),
    lambda: st.separating_load(1.0, 1.0, 1.0), lambda: st.bolt_count(1.0, 1.0, 1.0, 1.1, 1.0),
    lambda: st.ring_flange_thickness(1.0, 1.0, 2.0, 2.0, 1.0)])
def test_numbers_without_a_meaning_are_refused(call):
    with pytest.raises(ValueError):
        call()
