"""AER-6b six-degree-of-freedom flight: the pitch plane, symmetry, roll."""

from __future__ import annotations

import dataclasses
import math

import pytest

from rocketforge.engine.vehicle import example_flight_inputs, large_example, small_example
from rocketforge.engineering.vehicle import AeroTableRow, simulate_flight
from rocketforge.engineering.vehicle.flight6 import (
    roll_damping_moment_of_area,
    simulate_flight_6dof,
)
from rocketforge.physics.aerodynamics.barrowman import single_fin_cn_alpha, trapezoidal_fin_mac
from rocketforge.engineering.vehicle.mass import fin_root_section


def _codes(result):
    return [d.code for d in result.diagnostics]


@pytest.mark.parametrize("key", ["small", "large"])
def test_in_the_launch_plane_six_dof_is_the_pitch_plane_flight(key):
    vehicle = small_example() if key == "small" else large_example()
    inputs = example_flight_inputs(key)
    three = simulate_flight(vehicle, inputs).value
    six = simulate_flight_6dof(vehicle, inputs).value
    assert six.six_dof and not three.six_dof
    assert six.apogee == pytest.approx(three.apogee, rel=1e-6)
    assert six.apogee_downrange == pytest.approx(three.apogee_downrange, rel=1e-5)
    assert six.max_q == pytest.approx(three.max_q, rel=1e-6)
    assert six.rail_exit_alpha == pytest.approx(three.rail_exit_alpha, rel=1e-9)
    assert abs(six.apogee_crossrange) < 1e-9
    assert six.max_roll_rate == 0.0
    # The same steps, and the attitude read back from the quaternion matches.
    assert six.steps == three.steps
    assert len(six.samples) == len(three.samples)
    for a, b in zip(six.samples, three.samples):
        assert a.time == pytest.approx(b.time, abs=1e-12)
        assert a.theta == pytest.approx(b.theta, abs=1e-6)
        assert a.omega == pytest.approx(b.omega, abs=1e-5)
        assert a.alpha == pytest.approx(b.alpha, abs=1e-6)
        assert a.sideslip == 0.0 and a.roll_rate == 0.0
    for s in six.samples:
        assert abs(math.sqrt(sum(c * c for c in s.quaternion)) - 1.0) < 1e-12


def test_turning_launch_and_wind_together_changes_nothing():
    v = small_example()
    base = dataclasses.replace(example_flight_inputs("small"), wind_speed=4.0,
                               wind_from=math.radians(250.0), launch_azimuth=math.radians(10.0))
    turned = dataclasses.replace(base, wind_from=math.radians(250.0 + 77.0),
                                 launch_azimuth=math.radians(10.0 + 77.0))
    a = simulate_flight_6dof(v, base).value
    b = simulate_flight_6dof(v, turned).value
    assert b.apogee == pytest.approx(a.apogee, rel=1e-9)
    assert b.apogee_downrange == pytest.approx(a.apogee_downrange, rel=1e-7)
    assert b.apogee_crossrange == pytest.approx(a.apogee_crossrange, rel=1e-7)


def test_a_crosswind_turns_the_flight_into_it_mirror_symmetrically():
    v = small_example()
    base = dataclasses.replace(example_flight_inputs("small"), rail_elevation=math.pi / 2,
                               turbulence_intensity=0.0, wind_speed=5.0)
    # A wind from the right of the launch azimuth (from azimuth +90°) blows to the left (+y).
    right = simulate_flight_6dof(v, dataclasses.replace(base, wind_from=math.radians(90.0))).value
    left = simulate_flight_6dof(v, dataclasses.replace(base, wind_from=math.radians(270.0))).value
    assert all(abs(s.wind) < 1e-9 and s.wind_cross == pytest.approx(5.0) for s in right.samples)
    # Weathercocking turns the nose into the wind, so the flight drifts upwind.
    assert right.apogee_crossrange < -10.0
    assert left.apogee_crossrange == pytest.approx(-right.apogee_crossrange, rel=1e-9)
    assert left.apogee == pytest.approx(right.apogee, rel=1e-12)
    assert abs(right.apogee_downrange) < 1e-6


def test_roll_damping_integral_is_eq_3_70_by_quadrature():
    cr, ct, s, r = 0.07, 0.03, 0.05, 0.02
    n = 20000
    total = sum((cr + (ct - cr) * (i + 0.5) / n) * (r + s * (i + 0.5) / n) ** 2 * s / n
                for i in range(n))
    assert roll_damping_moment_of_area(cr, ct, s, r) == pytest.approx(total, rel=1e-8)


def test_canted_fins_settle_at_the_equilibrium_roll_rate():
    v = small_example()
    fins = v.fin_sets[-1]
    cant = math.radians(2.0)
    cants = tuple(cant if f is fins else 0.0 for f in v.fin_sets)
    inputs = dataclasses.replace(example_flight_inputs("small"), wind_speed=0.0,
                                 turbulence_intensity=0.0, fin_cant=cants, roll_inertia=2e-4)
    f = simulate_flight_6dof(v, inputs).value
    # Eq. 3.66 = Eq. 3.69 at the instant: p = V (y_MAC + r_t) (C_Na)_1 A_ref delta / (C_Na0 S).
    s = max(f.samples, key=lambda s: s.dynamic_pressure)
    radius = fin_root_section(v, fins).diameter_fore / 2.0
    _, y_mac, _ = trapezoidal_fin_mac(fins.root_chord, fins.tip_chord, fins.span,
                                      fins.sweep_distance)
    cn1 = single_fin_cn_alpha(fins.root_chord, fins.tip_chord, fins.span, fins.sweep_distance,
                              v.reference_area, s.mach)
    beta = math.sqrt(1 - s.mach ** 2)
    area = roll_damping_moment_of_area(fins.root_chord, fins.tip_chord, fins.span, radius)
    p_eq = s.airspeed * (y_mac + radius) * cn1 * v.reference_area * cant / (2 * math.pi / beta * area)
    assert s.roll_rate == pytest.approx(p_eq, rel=0.02)
    assert f.max_roll_rate > 0.0
    # Without wind only the gyroscopic coupling p x q (I_x != I_t) leaves the plane.
    assert 0.0 < abs(f.apogee_crossrange) < 1e-4 * f.apogee
    plane = simulate_flight(v, dataclasses.replace(inputs, fin_cant=())).value
    assert f.apogee == pytest.approx(plane.apogee, rel=1e-3)


def test_six_dof_inputs_are_refused_by_the_pitch_plane_and_checked_by_six_dof():
    v = small_example()
    inputs = dataclasses.replace(example_flight_inputs("small"), wind_from=0.5)
    assert "FLIGHT_INPUT_INVALID" in _codes(simulate_flight(v, inputs))
    bad = dataclasses.replace(example_flight_inputs("small"), fin_cant=(0.5,))
    assert "FLIGHT_INPUT_INVALID" in _codes(simulate_flight_6dof(v, bad))
    no_inertia = dataclasses.replace(
        example_flight_inputs("small"), fin_cant=tuple(0.01 for _ in v.fin_sets),
        aero_source="table", table=(AeroTableRow(0.0, 0.5, 10.0, 0.5),
                                    AeroTableRow(0.99, 0.6, 10.0, 0.5)))
    stripped = dataclasses.replace(v, fin_sets=tuple(
        dataclasses.replace(fs, thickness=None, material_density=None) for fs in v.fin_sets))
    assert _codes(simulate_flight_6dof(stripped, no_inertia)) == ["ROLL_INERTIA_MISSING"]
