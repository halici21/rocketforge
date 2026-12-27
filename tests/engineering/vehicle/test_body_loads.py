"""Buckling of a thin cylinder and the loads along a body (HW2_VEHICLE_HARDWARE.md sections 2, 3)."""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from rocketforge.engine.vehicle import large_example, small_example
from rocketforge.engineering import structure as st
from rocketforge.engineering.vehicle import MassItem, mass_properties
from rocketforge.engineering.vehicle.body_loads import MassColumn, body_loads
from rocketforge.engineering.vehicle.stability import aero_components

FLIGHT = dict(mach=0.6, dynamic_pressure=2.0e4, angle_of_attack=math.radians(4.0), time=0.5, drag=80.0)


# -- the shell ----------------------------------------------------------------------------------

@pytest.mark.parametrize("ratio, axial, bending", [
    (10.0, 0.84, 0.87), (100.0, 0.58, 0.66), (1000.0, 0.22, 0.37)])
def test_the_correlation_factors_are_the_monographs_curves(ratio, axial, bending):
    """Read off Figs. 2 and 3 of SP-8007, to the width of the line."""
    assert st.buckling_correlation(ratio, bending=False) == pytest.approx(axial, abs=0.015)
    assert st.buckling_correlation(ratio, bending=True) == pytest.approx(bending, abs=0.015)


def test_the_buckling_stress_is_the_classical_one_times_the_factor():
    e, r, t = 69.0e9, 0.2, 1.0e-3
    classical = e * t / r / math.sqrt(3.0 * (1.0 - 0.33 ** 2))
    assert st.buckling_stress(e, 0.33, r, t, bending=False) == pytest.approx(
        classical * st.buckling_correlation(200.0, bending=False))
    # Eq. (4) prints 0.6 for a Poisson's ratio of 0.3
    assert e * t / r / math.sqrt(3.0 * 0.91) == pytest.approx(0.6 * e * t / r, rel=0.01)


@pytest.mark.parametrize("force, moment", [(2.0e4, 0.0), (0.0, 3.0e3), (2.0e4, 3.0e3)])
def test_the_wall_reaches_exactly_one_in_the_interaction(force, moment):
    r, e, nu = 0.21, 69.0e9, 0.33
    t, strong = st.body_wall_thickness(force, moment, r, modulus=e, poisson=nu, stress=240.0e6)
    axial, bent = force / (2 * math.pi * r * t), moment / (math.pi * r * r * t)
    assert (axial / st.buckling_stress(e, nu, r, t, bending=False)
            + bent / st.buckling_stress(e, nu, r, t, bending=True)) == pytest.approx(1.0, rel=1e-6)
    assert force / (2 * math.pi * r * strong) + moment / (math.pi * r * r * strong) == pytest.approx(240.0e6)


def test_a_body_without_load_needs_no_wall_and_bad_numbers_are_refused():
    ok = dict(modulus=69e9, poisson=0.33, stress=1e8)
    assert st.body_wall_thickness(0.0, 0.0, 0.2, **ok) == (0.0, 0.0)
    for force, moment in ((-1.0, 0.0), (0.0, math.nan)):
        with pytest.raises(ValueError):
            st.body_wall_thickness(force, moment, 0.2, **ok)
    with pytest.raises(ValueError):
        st.buckling_stress(69e9, 0.5, 0.2, 1e-3, bending=False)


# -- the loads -----------------------------------------------------------------------------------

@pytest.mark.parametrize("make", [small_example, large_example])
def test_the_body_is_in_balance(make):
    """The air's forces and the masses' resistance leave no shear and no moment at the aft end."""
    loads = body_loads(make(), **FLIGHT)
    assert loads.closure < 1.0e-9
    assert abs(loads.shear[-1]) < 1.0e-9 * np.abs(loads.shear).max()
    assert loads.moment[0] == pytest.approx(0.0, abs=1e-9 * np.abs(loads.moment).max())


def test_the_accelerations_are_newtons():
    vehicle = small_example()
    loads = body_loads(vehicle, **FLIGHT)
    props = mass_properties(vehicle, 0.5)
    q = FLIGHT["dynamic_pressure"] * vehicle.reference_area * FLIGHT["angle_of_attack"]
    parts = aero_components(vehicle, 0.6)
    assert loads.mass == pytest.approx(props.mass) and loads.x_cg == pytest.approx(props.x_cg)
    assert loads.side_acceleration == pytest.approx(q * sum(p.cn_alpha for p in parts) / props.mass)
    turn = q * sum(p.cn_alpha * (props.x_cg - p.x_cp) for p in parts if p.cn_alpha) / loads.pitch_inertia
    assert loads.turn_acceleration == pytest.approx(turn)
    # every part of this vehicle states an inertia, so the two add up to the same total
    assert loads.pitch_inertia == pytest.approx(props.pitch_inertia, rel=1e-9)


def test_the_moment_is_the_integral_of_the_shear():
    loads = body_loads(large_example(), **(FLIGHT | {"time": 10.0}))
    step = np.diff(loads.x)
    summed = np.concatenate([[0.0], np.cumsum(loads.shear[:-1] * step)])
    # no couples here: every mass is spread, so the shear carries everything but the slices' own share
    assert summed == pytest.approx(loads.moment, abs=0.02 * np.abs(loads.moment).max())


def test_compression_goes_from_the_drag_to_the_thrust():
    vehicle = small_example()
    loads = body_loads(vehicle, **FLIGHT)
    thrust = 300.0 + (240.0 - 300.0) * (0.5 - 0.25) / (1.30 - 0.25)
    assert loads.compression[0] == pytest.approx(80.0)
    assert loads.compression[-1] == pytest.approx(thrust)
    assert np.all(np.diff(loads.compression) >= -1e-12)


def test_two_masses_and_one_force_by_hand():
    """A nose force on a dumbbell: solved on paper."""
    base = small_example()
    vehicle = dataclasses.replace(base, fin_sets=(), motor=None,
                                  mass_items=(MassItem("a", 1.0, 0.3), MassItem("b", 1.0, 0.9)))
    loads = body_loads(vehicle, **(FLIGHT | {"drag": 0.0}))
    nose = next(c for c in aero_components(vehicle, 0.6) if c.cn_alpha)
    force = loads.normal_force
    side, inertia = force / 2.0, 2.0 * 0.3 ** 2
    turn = force * (0.6 - nose.x_cp) / inertia
    first = side + turn * 0.3
    for x in (0.2, 0.5, 0.8, 1.0):
        wanted = force * (x - nose.x_cp) - first * max(x - 0.3, 0.0) - (side - turn * 0.3) * max(x - 0.9, 0.0)
        assert loads.at(x)[2] == pytest.approx(wanted, abs=2e-4 * abs(force)), x


def test_columns_take_the_propellants_place():
    vehicle = large_example()
    m, x = vehicle.motor.propellant_mass, vehicle.motor.propellant_x_cg
    one = body_loads(vehicle, **(FLIGHT | {"time": 0.0}))
    two = body_loads(vehicle, **(FLIGHT | {"time": 0.0}), columns=(
        MassColumn("a", 0.5 * m, x - 2.0, x), MassColumn("b", 0.5 * m, x, x + 2.0)))
    assert two.mass == pytest.approx(one.mass) and two.x_cg == pytest.approx(one.x_cg)
    assert two.pitch_inertia == pytest.approx(one.pitch_inertia) and two.closure < 1e-9


def test_speeds_of_mach_one_are_refused():
    with pytest.raises(ValueError):
        body_loads(small_example(), **(FLIGHT | {"mach": 1.0}))
