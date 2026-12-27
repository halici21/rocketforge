"""Tank and bottle walls and the liquid's level (HW-3): the source's worked example and independent statics."""

from __future__ import annotations

import math

import numpy as np
import pytest

from rocketforge.engineering import structure as st
from rocketforge.engineering.propulsion_system.tank_geometry import dome_volume, liquid_level, volume_below

A, STRESS, K = 41.0, 34560.0, 1.395    # inches and psi: Huzel and Huang, Sample Calculation (8-3)


def test_the_sources_worked_example():
    """Pages 339 to 341. The book rounds its chart reading and its results to three digits."""
    assert st.end_stress_factor(K) == pytest.approx(0.80, abs=0.005)
    assert st.tank_end_thickness(180.0, A, K, STRESS) == pytest.approx(0.171, abs=0.001)
    assert st.tank_end_thickness(170.0, A, K, STRESS) == pytest.approx(0.162, abs=0.001)
    assert st.cylinder_thickness(170.0, A, STRESS) == pytest.approx(0.202, abs=0.0005)
    assert st.crushing_pressure_end(10.4e6, A, K, 0.16, 0.10) == pytest.approx(16.3, abs=0.05)
    assert st.crushing_pressure_end(10.4e6, A, K, 0.152, 0.10) == pytest.approx(14.7, abs=0.05)
    assert st.crushing_pressure_barrel(10.4e6, 0.36, A, 46.9, 0.202) == pytest.approx(13.9, abs=0.05)


def test_the_chart_meets_its_notes_and_the_two_to_one_end_of_hw1():
    assert st.end_stress_factor(1.0) == 0.67                     # "for spherical heads use K = 0.67"
    assert st.tank_end_thickness(3e5, 0.2, 2.0, 1e8) == pytest.approx(st.ellipsoidal_dome_thickness(3e5, 0.2, 1e8))
    k = np.linspace(1.0, 2.0, 101)
    factor = np.array([st.end_stress_factor(v) for v in k])
    assert np.all(np.diff(factor) > 0.0) and np.all(factor > 0.5 * k)      # always above the crown's k/2
    for outside in (0.99, 2.01, math.nan):
        with pytest.raises(ValueError):
            st.end_stress_factor(outside)


@pytest.mark.parametrize("ratio", [1.0, 1.3, 1.8, 2.0])
def test_the_membrane_stress_balances_the_pressure(ratio):
    """Cut the end at a height: the pull along the wall carries the pressure on the cut."""
    s = np.linspace(0.05, 0.95, 19)
    r, slope = np.sqrt(1.0 - s * s), -s * ratio / np.sqrt(1.0 - s * s)      # radius, dr/d(height)
    upward = 1.0 / np.hypot(1.0, slope)
    pull = r ** 2 / (2.0 * r * upward)
    assert np.all(st.end_membrane_factor(ratio, s) >= pull * (1.0 - 1e-12))
    assert st.end_membrane_factor(ratio, 1.0) == pytest.approx(0.5 * ratio)
    assert st.end_membrane_factor(ratio, 0.0) == pytest.approx(max(0.5, abs(1.0 - 0.5 * ratio ** 2)))


def test_the_thick_sphere_solves_the_two_boundary_conditions():
    """The radial stress ``A - 2B/r^3`` is ``-p`` inside and 0 outside; the hoop stress is ``A + B/r^3``."""
    p, inside, wall = 30e6, 0.1, 0.006
    outside = inside + wall
    a, b = np.linalg.solve([[1.0, -2.0 / inside ** 3], [1.0, -2.0 / outside ** 3]], [-p, 0.0])
    assert st.sphere_stress(p, inside, wall) == pytest.approx(a + b / inside ** 3, rel=1e-10)
    assert st.sphere_stress(p, inside, st.sphere_thickness(p, inside, 4e8)) == pytest.approx(4e8, rel=1e-10)


def test_a_thin_bottle_agrees_with_the_thin_rule_and_a_thick_one_needs_more():
    assert st.sphere_thickness(1e5, 0.1, 4e8) == pytest.approx(st.thin_sphere_thickness(1e5, 0.1, 4e8), rel=1e-3)
    assert st.sphere_thickness(3e8, 0.1, 4e8) > 1.05 * st.thin_sphere_thickness(3e8, 0.1, 4e8)
    with pytest.raises(ValueError, match="no wall"):
        st.sphere_thickness(8e8, 0.1, 4e8)


def test_the_short_and_the_long_barrel_are_near_each_other_at_the_limit():
    a, t, e, nu = 0.3, 1e-3, 70e9, 0.33
    limit = 4.9 * a * math.sqrt(a / t)
    short = st.crushing_pressure_barrel(e, nu, a, 0.999 * limit, t)
    long = st.crushing_pressure_barrel(e, nu, a, 1.001 * limit, t)
    assert short == pytest.approx(long, rel=0.4)                 # two curve fits of the source
    assert st.crushing_pressure_barrel(e, nu, a, 0.3, t) > short


@pytest.mark.parametrize("end,barrel", [(0.3, 0.0), (0.21, 0.9), (0.15, 0.4)])
def test_the_level_of_a_volume(end, barrel):
    a, height = 0.3, 2.0 * end + barrel
    whole = math.pi * a * a * barrel + 2.0 * dome_volume(a, end / a)
    assert float(volume_below(height, a, end, barrel)) == pytest.approx(whole, rel=1e-12)
    # discs of the drawn shape, summed
    z = (np.arange(20000) + 0.5) / 20000 * 0.8 * height
    beyond = np.maximum(np.maximum(end - z, z - end - barrel), 0.0) / end
    discs = float(np.sum(math.pi * a * a * (1.0 - beyond ** 2)) * 0.8 * height / 20000)
    assert float(volume_below(0.8 * height, a, end, barrel)) == pytest.approx(discs, rel=1e-6)
    assert liquid_level(discs, a, end, barrel) == pytest.approx(0.8 * height, rel=1e-6)
    assert liquid_level(0.0, a, end, barrel) == pytest.approx(0.0, abs=1e-12)
    with pytest.raises(ValueError):
        liquid_level(1.01 * whole, a, end, barrel)
