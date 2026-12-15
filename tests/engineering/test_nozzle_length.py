"""LIQ-11: nozzle length from a stated shape (``LIQ11_MASS_ENVELOPE.md`` §3.1)."""

from __future__ import annotations

import math

import pytest

from rocketforge.engineering.chamber_geometry.nozzle_length import (
    REFERENCE_CONE_HALF_ANGLE,
    bell_nozzle_length,
    conical_nozzle_length,
)


def test_a_cone_closes_on_its_own_exit_radius():
    """Worked the other way round: walk the cone and land on sqrt(eps) throat radii."""
    rt, eps, alpha = 0.12, 25.0, math.radians(17.5)
    length = conical_nozzle_length(rt, eps, alpha)
    assert rt + length * math.tan(alpha) == pytest.approx(5.0 * rt, rel=1e-14)
    # a number by hand: 45 degrees, sqrt(eps) = 4, so the length is three throat radii
    assert conical_nozzle_length(0.1, 16.0, math.pi / 4.0) == pytest.approx(0.3, rel=1e-14)


def test_a_bell_is_a_fraction_of_the_fifteen_degree_cone():
    """NASA SP-8120 p. 12. tan 15 deg = 2 - sqrt 3."""
    assert REFERENCE_CONE_HALF_ANGLE == math.radians(15.0)
    cone = 0.1 * (math.sqrt(40.0) - 1.0) / (2.0 - math.sqrt(3.0))
    assert bell_nozzle_length(0.1, 40.0, 1.0) == pytest.approx(cone, rel=1e-13)
    assert bell_nozzle_length(0.1, 40.0, 0.8) == pytest.approx(0.8 * cone, rel=1e-13)


@pytest.mark.parametrize("eps", [16.0, 27.5, 40.0, 57.0])
def test_an_eighty_percent_bell_agrees_with_the_1964_survey(eps):
    """A second source with another equation: NASA TM X-53053 Eq. (3.0b), p. 9,
    L = 1.38 sqrt(Ae), fitted to "several bell-type nozzles of existing liquid
    chemical engines". The area ratios are those of F-1, J-2, J-2S and RL10A-3-3."""
    rt = 0.2
    survey = 1.38 * math.sqrt(math.pi * rt ** 2 * eps)
    assert bell_nozzle_length(rt, eps, 0.8) == pytest.approx(survey, rel=0.09)


@pytest.mark.parametrize("args", [
    (0.0, 10.0, 0.3), (math.nan, 10.0, 0.3), (0.1, 1.0, 0.3), (0.1, math.inf, 0.3),
    (0.1, 10.0, 0.0), (0.1, 10.0, math.pi / 2.0), (0.1, 10.0, math.nan)])
def test_a_cone_out_of_its_domain_is_refused(args):
    with pytest.raises(ValueError):
        conical_nozzle_length(*args)


@pytest.mark.parametrize("fraction", [0.0, -0.8, math.nan, math.inf])
def test_a_bell_fraction_out_of_its_domain_is_refused(fraction):
    with pytest.raises(ValueError):
        bell_nozzle_length(0.1, 10.0, fraction)
