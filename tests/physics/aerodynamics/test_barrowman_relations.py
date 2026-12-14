"""AER-2 physics: nose profiles and Barrowman's relations.

Oracles are closed forms derived independently of the code under test
(cone volume and CP, conical-frustum CP, the classic incompressible fin
formula, the MAC quarter chord by quadrature), not the code's own output.
"""

from __future__ import annotations

import math

import pytest

from rocketforge.physics.aerodynamics import (
    FIN_FIN_INTERFERENCE,
    NoseShape,
    body_component,
    classic_barrowman_fin_cn_alpha,
    combine,
    ComponentNormalForce,
    fin_body_interference,
    fin_fin_interference,
    fin_set_cn_alpha,
    frustum_volume,
    nose_radius,
    nose_volume,
    single_fin_cn_alpha,
    trapezoidal_fin_centroid,
    trapezoidal_fin_cp,
    trapezoidal_fin_mac,
)

L, R = 0.30, 0.04
A_REF = math.pi * R * R


@pytest.mark.parametrize("shape,parameter", [
    (NoseShape.CONE, 0.0), (NoseShape.TANGENT_OGIVE, 0.0), (NoseShape.POWER, 0.5),
    (NoseShape.PARABOLIC, 0.75), (NoseShape.HAACK, 0.0), (NoseShape.HAACK, 1.0 / 3.0)])
def test_profiles_start_sharp_end_at_base_radius_and_never_shrink(shape, parameter):
    assert nose_radius(shape, L, R, 0.0, parameter) == 0.0
    assert nose_radius(shape, L, R, L, parameter) == pytest.approx(R, rel=1e-12)
    radii = [nose_radius(shape, L, R, L * i / 200, parameter) for i in range(201)]
    assert all(b >= a - 1e-15 for a, b in zip(radii, radii[1:]))
    # Every profile lies between a cone (thinnest of these) and the cylinder.
    for i, r in enumerate(radii[1:-1], start=1):
        assert R * i / 200 - 1e-12 <= r <= R


def test_haack_end_radius_closed_form():
    # theta = pi at x = L: r = (R/sqrt(pi)) sqrt(pi) = R for any C.
    assert nose_radius(NoseShape.HAACK, L, R, L * (1 - 1e-12), 0.2) == pytest.approx(R, rel=1e-5)


def test_cone_volume_matches_closed_form():
    assert nose_volume(NoseShape.CONE, L, R) == pytest.approx(math.pi * R * R * L / 3, rel=1e-9)


def test_power_half_volume_matches_closed_form():
    # r^2 = R^2 x/L -> V = pi R^2 L / 2 (the paraboloid).
    assert nose_volume(NoseShape.POWER, L, R, 0.5) == pytest.approx(math.pi * R * R * L / 2,
                                                                     rel=1e-9)


def test_any_nose_has_cn_alpha_two():
    for shape, p in ((NoseShape.CONE, 0), (NoseShape.TANGENT_OGIVE, 0), (NoseShape.HAACK, 0)):
        c = body_component(L, 0.0, A_REF, nose_volume(shape, L, R, p), A_REF)
        assert c.cn_alpha == pytest.approx(2.0, rel=1e-12)


def test_cone_nose_cp_is_two_thirds_length():
    c = body_component(L, 0.0, A_REF, nose_volume(NoseShape.CONE, L, R), A_REF)
    assert c.x_cp == pytest.approx(2 * L / 3, rel=1e-8)


def test_blunter_nose_puts_cp_further_forward():
    # More volume for the same length moves X = l - V/A forward.
    cone = body_component(L, 0, A_REF, nose_volume(NoseShape.CONE, L, R), A_REF).x_cp
    ogive = body_component(L, 0, A_REF, nose_volume(NoseShape.TANGENT_OGIVE, L, R), A_REF).x_cp
    assert ogive < cone
    # Tangent ogive CP ~ 0.466 L is the textbook figure.
    assert ogive / L == pytest.approx(0.466, abs=0.005)


def test_conical_transition_cp_closed_form():
    r0, r1, length, x0 = 0.03, 0.05, 0.12, 1.0
    a0, a1 = math.pi * r0 ** 2, math.pi * r1 ** 2
    c = body_component(length, a0, a1, frustum_volume(length, r0, r1), A_REF, x0)
    assert c.cn_alpha == pytest.approx(2 * (a1 - a0) / A_REF)
    assert c.x_cp == pytest.approx(x0 + length * (2 * r1 + r0) / (3 * (r1 + r0)), rel=1e-12)


def test_boattail_has_negative_slope():
    c = body_component(0.1, A_REF, A_REF * 0.6, frustum_volume(0.1, R, R * math.sqrt(0.6)), A_REF)
    assert c.cn_alpha < 0


def test_tube_contributes_nothing():
    c = body_component(1.0, A_REF, A_REF, A_REF * 1.0, A_REF, 0.5)
    assert c.cn_alpha == 0.0


def test_combine_is_the_weighted_mean():
    total = combine([ComponentNormalForce(2.0, 0.2), ComponentNormalForce(6.0, 1.0)])
    assert total.cn_alpha == 8.0
    assert total.x_cp == pytest.approx((0.4 + 6.0) / 8.0)


@pytest.mark.parametrize("cr,ct,s,xt,n", [(0.12, 0.05, 0.07, 0.06, 4), (0.20, 0.0, 0.10, 0.20, 3),
                                          (0.10, 0.10, 0.05, 0.0, 4)])
def test_zero_mach_fin_set_reduces_to_classic_barrowman(cr, ct, s, xt, n):
    d = 2 * R
    ours = fin_set_cn_alpha(n, cr, ct, s, xt, R, A_REF, 0.0) / fin_body_interference(s, R)
    assert ours == pytest.approx(classic_barrowman_fin_cn_alpha(n, cr, ct, s, xt, d), rel=1e-12)


def test_compressibility_raises_fin_slope():
    args = (0.12, 0.05, 0.07, 0.06, A_REF)
    assert single_fin_cn_alpha(*args, mach=0.8) > single_fin_cn_alpha(*args, mach=0.0)


def test_subsonic_fin_relation_refuses_sonic():
    with pytest.raises(ValueError):
        single_fin_cn_alpha(0.12, 0.05, 0.07, 0.06, A_REF, mach=1.0)


def test_fin_cp_is_quarter_mac_by_quadrature():
    cr, ct, s, xt = 0.15, 0.06, 0.09, 0.08
    c_bar, _, x_mac_le = trapezoidal_fin_mac(cr, ct, s, xt)
    assert trapezoidal_fin_cp(cr, ct, xt) == pytest.approx(x_mac_le + c_bar / 4, rel=1e-12)
    # Independent quadrature of Eqs. 3.30-3.32 (MAC and its leading edge).
    n = 20000
    area = mac_num = le_num = 0.0
    for i in range(n):
        y = s * (i + 0.5) / n
        c = cr + (ct - cr) * y / s
        le = xt * y / s
        area += c
        mac_num += c * c
        le_num += c * le
    assert mac_num / area == pytest.approx(c_bar, rel=1e-6)
    assert le_num / area == pytest.approx(x_mac_le, rel=1e-6)


def test_fin_centroid_is_half_mac():
    cr, ct, xt = 0.15, 0.06, 0.08
    c_bar, _, x_mac_le = trapezoidal_fin_mac(cr, ct, 0.1, xt)
    assert trapezoidal_fin_centroid(cr, ct, xt) == pytest.approx(x_mac_le + c_bar / 2, rel=1e-12)


def test_interference_table_and_body_term():
    assert [fin_fin_interference(n) for n in range(1, 9)] == [FIN_FIN_INTERFERENCE[n]
                                                             for n in range(1, 9)]
    assert fin_fin_interference(6) == 0.913
    with pytest.raises(ValueError):
        fin_fin_interference(9)
    assert fin_body_interference(0.1, 0.0) == 1.0
    assert fin_body_interference(0.0001, 1.0) == pytest.approx(2.0, rel=1e-3)


def test_fin_slope_scales_with_count_up_to_four():
    base = fin_set_cn_alpha(3, 0.12, 0.05, 0.07, 0.06, R, A_REF)
    assert fin_set_cn_alpha(4, 0.12, 0.05, 0.07, 0.06, R, A_REF) == pytest.approx(base * 4 / 3)
    with pytest.raises(ValueError):
        fin_set_cn_alpha(2, 0.12, 0.05, 0.07, 0.06, R, A_REF)
