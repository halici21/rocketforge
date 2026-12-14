"""AER-6a drag build-up and turbulence: each relation by hand, then the vehicle sum."""

from __future__ import annotations

import math
import statistics

import pytest

from rocketforge.engine.vehicle import large_example, small_example
from rocketforge.engineering.vehicle import (
    NOSE_DATA_MACH_LIMIT,
    BodyTube,
    DragInputs,
    MassItem,
    NoseCone,
    Vehicle,
    drag_model,
)
from rocketforge.physics.aerodynamics import (
    FinProfile,
    NoseShape,
    base_drag,
    blunt_body_drag,
    boattail_pressure_drag,
    conical_pressure_drag,
    conical_transonic_anchor,
    fin_leading_edge_drag,
    fin_pressure_drag,
    friction_drag_coefficient,
    interpolated_pressure_drag,
    roughness_critical_reynolds,
    roughness_skin_friction,
    skin_friction_coefficient,
    stagnation_pressure_ratio,
    subsonic_pressure_drag,
    trapezoidal_fin_mac,
    turbulent_skin_friction,
)
from rocketforge.physics.flight import (
    GaussianStream,
    PinkNoiseWind,
    kasdin_coefficients,
    two_pole_deviation,
)

REL = 1e-12


# ---------------------------------------------------------------- friction

def test_turbulent_friction_by_hand_and_the_low_reynolds_floor():
    assert turbulent_skin_friction(1e6) == pytest.approx(
        1.0 / (1.5 * math.log(1e6) - 5.6) ** 2, rel=REL)
    # Eq. 3.81: below 1e4 the value is held; the source quotes 1.48e-2.
    assert turbulent_skin_friction(10.0) == turbulent_skin_friction(1e4)
    assert turbulent_skin_friction(0.0) == pytest.approx(1.48e-2, abs=5e-5)


def test_roughness_relations_by_hand():
    r_s, length = 20e-6, 1.0
    assert roughness_critical_reynolds(r_s, length) == pytest.approx(
        51.0 * (2e-5) ** -1.039, rel=REL)
    assert roughness_skin_friction(r_s, length) == pytest.approx(0.032 * (2e-5) ** 0.2,
                                                                 rel=REL)


def test_compressibility_branches():
    r_s, length = 20e-6, 1.0
    r_crit = roughness_critical_reynolds(r_s, length)
    low = r_crit / 10.0
    # Below R_crit, subsonic: turbulent times (1 - 0.1 M^2).
    assert skin_friction_coefficient(low, 0.5, r_s, length) == pytest.approx(
        turbulent_skin_friction(low) * (1 - 0.025), rel=REL)
    # Supersonic turbulent: divided by (1 + 0.15 M^2)^0.58.
    assert skin_friction_coefficient(low, 2.0, r_s, length) == pytest.approx(
        turbulent_skin_friction(low) / 1.6 ** 0.58, rel=REL)
    high = r_crit * 10.0
    rough = roughness_skin_friction(r_s, length)
    assert rough > turbulent_skin_friction(high)
    assert skin_friction_coefficient(high, 0.5, r_s, length) == pytest.approx(
        rough * 0.975, rel=REL)
    assert skin_friction_coefficient(high, 2.0, r_s, length) == pytest.approx(
        max(rough / 1.72, turbulent_skin_friction(high) / 1.6 ** 0.58), rel=REL)


def test_corrected_roughness_value_never_falls_below_turbulent():
    # Just above R_crit the roughness value leads; at M 3 its stronger
    # correction (1 + 0.18 M^2) would drop it below the turbulent one.
    r_s, length = 20e-6, 1.0
    re = 10.0 * roughness_critical_reynolds(r_s, length)
    rough, turbulent = roughness_skin_friction(r_s, length), turbulent_skin_friction(re)
    assert rough > turbulent
    rough_c, turbulent_c = rough / (1 + 0.18 * 9), turbulent / (1 + 0.15 * 9) ** 0.58
    assert rough_c < turbulent_c
    assert skin_friction_coefficient(re, 3.0, r_s, length) == pytest.approx(turbulent_c, rel=REL)


def test_friction_drag_eq_3_85_by_hand():
    cf, fineness, wet_body, a_ref = 0.003, 10.0, 0.5, 0.01
    fins = ((0.003, 0.1, 0.08), (0.002, 0.05, 0.02))
    expected = cf * ((1 + 1 / 20) * 0.5 + (1 + 0.06) * 0.08 + (1 + 0.08) * 0.02) / a_ref
    assert friction_drag_coefficient(cf, fineness, wet_body, fins, a_ref) == pytest.approx(
        expected, rel=REL)


# ------------------------------------------------------- pressure and base

def test_stagnation_and_base_by_hand():
    assert stagnation_pressure_ratio(0.5) == pytest.approx(1 + 0.0625 + 0.0625 / 40, rel=REL)
    assert stagnation_pressure_ratio(2.0) == pytest.approx(
        1.84 - 0.19 + 0.166 / 16 + 0.035 / 64, rel=REL)
    assert blunt_body_drag(0.0) == 0.85
    # B.1's two branches meet within 0.5 % at M = 1.
    assert stagnation_pressure_ratio(0.999999) == pytest.approx(
        stagnation_pressure_ratio(1.0), rel=5e-3)
    assert base_drag(0.5) == pytest.approx(0.12 + 0.0325, rel=REL)
    assert base_drag(2.0) == 0.125


def test_fin_leading_edge_branches_meet():
    assert fin_leading_edge_drag(0.5, FinProfile.ROUNDED, 0.0) == pytest.approx(
        0.75 ** -0.417 - 1, rel=REL)
    below, above = (fin_leading_edge_drag(m, FinProfile.ROUNDED, 0.0) for m in (0.8999999, 0.9))
    assert below == pytest.approx(above, abs=2e-3)
    below, above = (fin_leading_edge_drag(m, FinProfile.ROUNDED, 0.0) for m in (0.9999999, 1.0))
    assert below == pytest.approx(above, abs=1e-6)
    # Sweep enters as cos^2 (3.91).
    assert fin_leading_edge_drag(0.5, FinProfile.ROUNDED, math.radians(60)) == pytest.approx(
        0.25 * (0.75 ** -0.417 - 1), rel=1e-12)


def test_fin_profiles():
    m, sweep = 0.6, 0.3
    c2 = math.cos(sweep) ** 2
    assert fin_pressure_drag(m, FinProfile.SQUARE, sweep) == pytest.approx(
        blunt_body_drag(m) * c2 + base_drag(m), rel=REL)
    le = fin_leading_edge_drag(m, FinProfile.ROUNDED, sweep)
    assert fin_pressure_drag(m, FinProfile.ROUNDED, sweep) == pytest.approx(
        le + base_drag(m) / 2, rel=REL)
    assert fin_pressure_drag(m, FinProfile.AIRFOIL, sweep) == pytest.approx(le, rel=REL)


@pytest.mark.parametrize(("length", "share"), [(0.05, 1.0), (0.2, 0.5), (0.5, 0.0)])
def test_boattail_length_ratio(length, share):
    # d1 - d2 = 0.1: gamma = 0.5, 2 and 5.
    assert boattail_pressure_drag(0.5, length, 0.4, 0.3) == pytest.approx(
        base_drag(0.5) * share, rel=REL)


def test_conical_chain_is_continuous_in_value_and_slope():
    eps = math.atan(1 / 6)
    v1, s1 = conical_transonic_anchor(eps)
    assert v1 == pytest.approx(math.sin(eps), rel=REL)
    assert s1 == pytest.approx(4 / 2.4 * (1 - 0.5 * math.sin(eps)), rel=REL)
    low = subsonic_pressure_drag(eps)

    def chain(m):
        if m < 1.0:
            return interpolated_pressure_drag(m, low, v1, s1)
        return conical_pressure_drag(m, eps)

    d = 1e-6
    for anchor in (1.0, 1.3):
        left, right = chain(anchor - d), chain(anchor + d)
        assert left == pytest.approx(right, abs=1e-5)
        slope_left = (chain(anchor - d) - chain(anchor - 2 * d)) / d
        slope_right = (chain(anchor + 2 * d) - chain(anchor + d)) / d
        assert slope_left == pytest.approx(slope_right, rel=1e-3)
    assert chain(0.0) == pytest.approx(0.8 * math.sin(eps) ** 2, rel=REL)
    # B.4 above M 1.3, by hand.
    s = math.sin(eps)
    assert chain(2.0) == pytest.approx(2.1 * s * s + 0.5 * s / math.sqrt(3), rel=REL)


# ------------------------------------------------------------- the vehicle

def test_cone_wetted_area_and_tube_are_exact():
    v = Vehicle("cone", NoseCone(NoseShape.CONE, 0.3, 0.1), (BodyTube(1.0, 0.1),),
                mass_items=(MassItem("Ballast", 1.0, 0.5),))
    model = drag_model(v, DragInputs(5e-6, FinProfile.ROUNDED)).value
    r = 0.05
    assert model.body_wetted_area == pytest.approx(
        math.pi * r * math.hypot(r, 0.3) + math.pi * 0.1 * 1.0, rel=1e-12)
    assert model.fineness == pytest.approx(13.0, rel=REL)
    assert model.nose_joint_angle == pytest.approx(math.atan(r / 0.3), rel=1e-6)


def test_small_example_breakdown_is_the_sum_of_its_terms():
    v = small_example()
    model = drag_model(v, DragInputs(5e-6, FinProfile.ROUNDED)).value
    mach, re = 0.6, 1.4e7
    b = model.coefficient(mach, re, False)
    a_ref = v.reference_area
    fins = v.fin_sets[0]
    c_bar, _, _ = trapezoidal_fin_mac(fins.root_chord, fins.tip_chord, fins.span,
                                      fins.sweep_distance)
    cf = skin_friction_coefficient(re, mach, 5e-6, model.length)
    friction = friction_drag_coefficient(
        cf, model.fineness, model.body_wetted_area,
        ((fins.thickness, c_bar, 2 * fins.count * fins.fin_area),), a_ref)
    sweep = math.atan(fins.sweep_distance / fins.span)
    fin = fins.count * fins.thickness * fins.span / a_ref * fin_pressure_drag(
        mach, FinProfile.ROUNDED, sweep)
    base = base_drag(mach)    # the base is the reference diameter here
    assert b.friction == pytest.approx(friction, rel=REL)
    assert b.fin_pressure == pytest.approx(fin, rel=REL)
    assert b.base == pytest.approx(base, rel=REL)
    assert b.total == pytest.approx(
        b.friction + b.nose_pressure + b.transitions + b.base + b.fin_pressure, rel=REL)
    # A tangent ogive meets the body smoothly: no low-speed pressure drag.
    assert model.coefficient(0.0, re, False).nose_pressure == pytest.approx(0.0, abs=1e-12)
    assert not b.nose_lower_bound


def test_nozzle_exit_area_reduces_base_drag_only_while_thrusting():
    v = small_example()
    model = drag_model(v, DragInputs(5e-6, FinProfile.ROUNDED, 0.03)).value
    coast = model.coefficient(0.5, 1e7, False)
    burn = model.coefficient(0.5, 1e7, True)
    share = 1 - 0.03 ** 2 / 0.054 ** 2
    assert burn.base == pytest.approx(coast.base * share, rel=REL)
    assert burn.friction == coast.friction


def test_haack_nose_ends_at_mach_0_8_and_ogive_does_not():
    large = drag_model(large_example(), DragInputs(20e-6, FinProfile.ROUNDED)).value
    assert large.mach_limit == NOSE_DATA_MACH_LIMIT
    assert large.coefficient(0.8, 1e8, False).nose_lower_bound
    assert large.coefficient(0.81, 1e8, False) is None
    small = drag_model(small_example(), DragInputs(5e-6, FinProfile.ROUNDED)).value
    assert small.mach_limit == math.inf
    assert small.coefficient(1.5, 1e7, False) is not None


def test_missing_drag_inputs_are_refused():
    v = small_example()
    out = drag_model(v, DragInputs(None, FinProfile.ROUNDED))
    assert out.value is None and out.diagnostics[0].code == "DRAG_INPUT_MISSING"
    fins = v.fin_sets[0]
    bare = Vehicle(v.name, v.nose, v.sections,
                   (type(fins)(fins.label, fins.count, fins.root_chord, fins.tip_chord,
                               fins.span, fins.sweep_distance, fins.root_leading_edge),),
                   v.mass_items, v.motor)
    out = drag_model(bare, DragInputs(5e-6, FinProfile.ROUNDED))
    assert [d.code for d in out.diagnostics] == ["DRAG_INPUT_MISSING"]


# ------------------------------------------------------------- turbulence

def test_kasdin_coefficients_and_the_sources_deviation():
    a1, a2 = kasdin_coefficients(5 / 3, 2)
    assert a1 == pytest.approx(-5 / 6, rel=REL)
    assert a2 == pytest.approx(-5 / 72, rel=REL)
    # The source quotes 2.252 for the two-pole filter (p. 62).
    assert two_pole_deviation(a1, a2) == pytest.approx(2.252, abs=1e-3)


def test_the_white_noise_is_splitmix64_and_unit_gaussian():
    # The published first outputs of SplitMix64 from state 0.
    stream = GaussianStream(0)
    assert [stream.next_uint64() for _ in range(3)] == [
        0xE220A8397B1DCDAF, 0x6E789E6AA1B965F4, 0x06C45D188009454F]
    g = GaussianStream(11)
    xs = [g.gauss() for _ in range(200_000)]
    assert statistics.fmean(xs) == pytest.approx(0.0, abs=0.01)
    assert statistics.pstdev(xs) == pytest.approx(1.0, abs=0.01)
    # about 4.55 % beyond two deviations, as for a normal distribution
    assert sum(abs(x) > 2.0 for x in xs) / len(xs) == pytest.approx(0.0455, abs=0.002)
    assert GaussianStream(-1).uniform() <= 1.0


def test_turbulence_is_normalised_reproducible_and_scaled():
    wind = PinkNoiseWind(5.0, 0.2, 7)
    xs = [wind.sample(i) for i in range(100_000)]
    assert statistics.pstdev(xs) == pytest.approx(1.0, abs=0.03)
    again = PinkNoiseWind(5.0, 0.2, 7)
    assert [again.sample(i) for i in range(50)] == xs[:50]
    other = PinkNoiseWind(5.0, 0.2, 8)
    assert [other.sample(i) for i in range(50)] != xs[:50]
    # sigma = I_u U, and the value interpolates linearly between 20 Hz samples.
    assert wind.sigma == pytest.approx(1.0, rel=REL)
    assert wind.at(0.125) == pytest.approx(5.0 + (xs[2] + xs[3]) / 2, rel=1e-12)
    assert PinkNoiseWind(5.0, 0.0, 7).at(3.3) == 5.0
