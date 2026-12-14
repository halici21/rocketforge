"""NACA Report 1307 slender-body factors and the techdoc fin CP travel (AER-4)."""

from __future__ import annotations

import math

import pytest

from rocketforge.physics.aerodynamics import (
    body_carryover_alpha,
    body_carryover_deflection,
    fin_cp_fraction,
    panel_in_body_alpha,
    panel_in_body_deflection,
    radius_to_semispan,
)

RATIOS = [0.0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.97]


def test_limits_stated_by_the_report():
    # p. 570: K_W(B) = 1 at r/s = 0 and 2 as r/s -> 1; p. 572: K_B(W) = 0 at r/s = 0.
    assert panel_in_body_alpha(0.0) == 1.0
    assert body_carryover_alpha(0.0) == 0.0
    assert panel_in_body_alpha(0.999) == pytest.approx(2.0, abs=2e-3)
    assert panel_in_body_alpha(1e-6) == pytest.approx(1.0, abs=1e-5)
    assert panel_in_body_deflection(1e-6) == pytest.approx(1.0, abs=1e-5)
    assert panel_in_body_deflection(0.999) == pytest.approx(1.0, abs=2e-3)


@pytest.mark.parametrize("x", RATIOS)
def test_total_slender_body_lift_is_one_plus_x_squared(x):
    assert panel_in_body_alpha(x) + body_carryover_alpha(x) == pytest.approx((1.0 + x) ** 2,
                                                                             rel=1e-12)


@pytest.mark.parametrize("x", [r for r in RATIOS if r > 0.0])
def test_eq34_approximation_within_report_tolerance(x):
    # p. 576: k_B(W) from Eq. 33 and k'_B(W) = k_W(B) K_B(W)/K_W(B) (Eq. 34)
    # "do not differ by more than 0.01".
    k_prime = panel_in_body_deflection(x) * body_carryover_alpha(x) / panel_in_body_alpha(x)
    assert abs(body_carryover_deflection(x) - k_prime) <= 0.01


@pytest.mark.parametrize("x", RATIOS)
def test_deflection_lift_below_angle_of_attack_lift(x):
    # A deflected panel gets no body upwash: k_W(B) <= K_W(B), and both carry-overs >= 0.
    assert panel_in_body_deflection(x) <= panel_in_body_alpha(x) + 1e-12
    assert body_carryover_deflection(x) >= -1e-12


def test_radius_to_semispan_and_domain():
    assert radius_to_semispan(0.027, 0.07) == pytest.approx(0.027 / 0.097)
    with pytest.raises(ValueError):
        panel_in_body_alpha(1.0)
    with pytest.raises(ValueError):
        panel_in_body_deflection(-0.1)


def test_negative_control_factor_moves_with_ratio():
    assert panel_in_body_alpha(0.3) != panel_in_body_alpha(0.4)
    assert panel_in_body_deflection(0.3) != panel_in_body_deflection(0.6)


@pytest.mark.parametrize("aspect", [0.8, 1.6, 3.0])
def test_cp_fraction_subsonic_and_supersonic_branches(aspect):
    assert fin_cp_fraction(0.0, aspect) == 0.25
    assert fin_cp_fraction(0.5, aspect) == 0.25
    for m in (2.0, 2.5, 4.0):
        g = aspect * math.sqrt(m * m - 1.0)
        assert fin_cp_fraction(m, aspect) == pytest.approx((g - 0.67) / (2.0 * g - 1.0))


@pytest.mark.parametrize("aspect", [0.8, 1.6, 3.0])
def test_eq336_polynomial_meets_its_constraints(aspect):
    h = 1e-5
    f = lambda m: fin_cp_fraction(m, aspect)  # noqa: E731
    # p(0.5) = 0.25, p'(0.5) = 0
    assert f(0.5 + h) == pytest.approx(0.25, abs=1e-8)
    # p(2) = f(2), p'(2) = f'(2): value and slope continuous across M 2
    assert f(2.0 - 1e-9) == pytest.approx(f(2.0), abs=1e-8)
    left = (f(2.0 - h) - f(2.0 - 2 * h)) / h
    right = (f(2.0 + 2 * h) - f(2.0 + h)) / h
    assert left == pytest.approx(right, rel=1e-3)
    # monotonic rearward travel between M 0.5 and M 2
    values = [f(0.5 + 0.05 * i) for i in range(31)]
    assert all(b >= a - 1e-12 for a, b in zip(values, values[1:]))


def test_cp_fraction_tends_to_half_chord():
    assert fin_cp_fraction(50.0, 10.0) == pytest.approx(0.5, abs=2e-3)
    with pytest.raises(ValueError):
        fin_cp_fraction(-0.1, 1.0)
