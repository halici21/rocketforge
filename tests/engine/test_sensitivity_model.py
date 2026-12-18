"""LIQ-17: the difference formulas and the input catalogue (``LIQ17_SENSITIVITY.md`` §2, §3, §8.1).

Every expected slope is a closed-form derivative of the test function, worked
here, not read through the module.
"""

from __future__ import annotations

import math
from dataclasses import fields

import pytest

from rocketforge.engine.concept import ConceptInputs
from rocketforge.engine.contour import CONTOUR_FIELDS, ContourInputs
from rocketforge.engine.cooling import COOLING_FIELDS, CoolingInputs
from rocketforge.engine.cooling_channel import CHANNEL_FIELDS, ChannelInputs, ChannelRoute
from rocketforge.engine.envelope import ENVELOPE_FIELDS, EnvelopeInputs, NozzleShape
from rocketforge.engine.power import POWER_FIELDS, PowerInputs
from rocketforge.engine.sensitivity import (
    BLOCKS,
    SETTLED_FLOOR,
    STEP,
    TOP_INPUTS,
    WHOLE_INPUTS,
    InputKind,
    Slope,
    edge_offset,
    elasticity,
    input_kind,
    range_issue,
    settled,
    slope,
    stated_numbers,
    value_of,
    with_value,
)
from rocketforge.engine.turbopump import TURBOPUMP_FIELDS, TurbopumpInputs


def samples(f, x0, h, ks=(-2, -1, 0, 1, 2)):
    return {k: f(x0 + k * h) for k in ks}


# ===========================================================================
# 1. the formulas (§3.2, §3.3)
# ===========================================================================

def test_central_and_one_sided_are_exact_for_a_quadratic():
    f = lambda x: 3.0 * x * x - 2.0 * x + 5.0       # noqa: E731
    x0, h = 1.7, 0.01
    central = slope(samples(f, x0, h), h)
    assert central.side == 0
    assert central.value == pytest.approx(6.0 * x0 - 2.0, rel=1e-12)
    assert central.check == pytest.approx(6.0 * x0 - 2.0, rel=1e-12)
    for side in (1, -1):
        one = slope(samples(f, x0, h, (0, side, 2 * side, 4 * side)), h)
        assert one.side == side
        assert one.value == pytest.approx(6.0 * x0 - 2.0, rel=1e-10)
        assert one.check == pytest.approx(6.0 * x0 - 2.0, rel=1e-10)


def test_the_check_differs_by_the_third_derivative_for_a_cubic():
    # central: D(h) = y' + h²y'''/6, D(2h) = y' + 4h²y'''/6, so D(2h) - D(h) = h²y'''/2
    f = lambda x: x ** 3                             # noqa: E731
    x0, h = 2.0, 0.05
    found = slope(samples(f, x0, h), h)
    assert found.value == pytest.approx(3.0 * x0 ** 2 + h ** 2, rel=1e-12)
    assert found.check - found.value == pytest.approx(h ** 2 * 6.0 / 2.0, rel=1e-9)
    # one-sided: D(h) = y' - h²y'''/3, D(2h) = y' - 4h²y'''/3
    fwd = slope(samples(f, x0, h, (0, 1, 2, 4)), h)
    assert fwd.value == pytest.approx(3.0 * x0 ** 2 - 2.0 * h ** 2, rel=1e-12)
    assert fwd.check == pytest.approx(3.0 * x0 ** 2 - 8.0 * h ** 2, rel=1e-12)


def test_exp_at_the_study_step():
    x0 = 0.8
    h = STEP * x0
    central = slope(samples(math.exp, x0, h), h)
    assert central.value == pytest.approx(math.exp(x0), rel=1e-6)
    assert settled(central, x0, math.exp(x0 + 2 * h))
    back = slope(samples(math.exp, x0, h, (0, -1, -2, -4)), h)
    assert back.side == -1 and back.value == pytest.approx(math.exp(x0), rel=1e-5)
    assert settled(back, x0, math.exp(x0))
    assert elasticity(central.value, x0, math.exp(x0)) == pytest.approx(x0, rel=1e-6)


def test_central_wins_and_a_missing_sample_needs_the_far_side():
    f = lambda x: x * x                              # noqa: E731
    full = samples(f, 1.0, 0.1, (-4, -2, -1, 0, 1, 2, 4))
    assert slope(full, 0.1).side == 0
    gap = {k: v for k, v in full.items() if k != -1}
    assert slope(gap, 0.1).side == 1
    assert slope({0: 1.0, 1: 2.0, 2: 3.0}, 0.1) is None
    assert slope({1: 2.0, 2: 3.0, 4: 5.0}, 0.1) is None          # one-sided needs y₀
    with pytest.raises(ValueError):
        slope(full, 0.0)
    with pytest.raises(ValueError):
        slope(full, math.inf)


def test_edge_offset_asks_for_the_far_sample_only_where_it_is_needed():
    full = {k: 1.0 for k in (-2, -1, 0, 1, 2)}
    assert edge_offset([full]) == ()
    upper_gone = {0: 1.0, -1: 1.0, -2: 1.0}
    lower_gone = {0: 1.0, 1: 1.0, 2: 1.0}
    assert edge_offset([upper_gone]) == (-4,)
    assert edge_offset([lower_gone]) == (4,)
    assert edge_offset([full, upper_gone, lower_gone]) == (4, -4)
    assert edge_offset([{0: 1.0, 1: 1.0, -1: 1.0}]) == ()        # neither side has two
    assert edge_offset([{0: 1.0, -1: 1.0, -2: 1.0, -4: 1.0}]) == ()


def test_noise_is_not_settled_and_the_floor_is_against_the_largest_value():
    x0, h = 1.0, STEP
    noisy = {k: x0 + k * h + (1e-4 if k == 1 else 0.0) for k in (-2, -1, 0, 1, 2)}   # 5 % at h
    found = slope(noisy, h)
    assert not settled(found, x0, 1.0)
    # the same spread passes when it is small against what the samples hold
    assert settled(found, x0, abs(found.value - found.check) * x0 / SETTLED_FLOOR)
    flat = Slope(0.0, 1e-9, 0)
    assert settled(flat, 1.0, 100.0) and not settled(flat, 1.0, 1e-6)
    assert settled(Slope(2.0, 2.019, 0), 1.0, 0.0) and not settled(Slope(2.0, 2.021, 0), 1.0, 0.0)
    # the test is on elasticities: x₀ multiplies both sides, and the floor is not scaled by it
    assert not settled(Slope(2.0, 2.03, 0), 10.0, 0.0)
    assert settled(Slope(2.0, 2.03, 0), 10.0, 0.3 / SETTLED_FLOOR)


def test_elasticity_needs_a_row_value():
    assert elasticity(2.0, 3.0, 4.0) == pytest.approx(1.5)
    assert elasticity(2.0, 3.0, 0.0) is None


def test_ranges():
    assert range_issue(InputKind.REAL, 0.5) is None
    assert range_issue(InputKind.ZERO, 0.5) is None
    assert range_issue(InputKind.WHOLE, 2.0) is None
    assert range_issue(InputKind.WHOLE, 1.5) == "A range on a whole number must be whole."
    for bad in (0.0, -1.0, math.nan, math.inf):
        assert range_issue(InputKind.REAL, bad) == "A range must be finite and above zero."


# ===========================================================================
# 2. the catalogue (§2)
# ===========================================================================

TABLES = {"power": POWER_FIELDS, "cooling": COOLING_FIELDS, "channel": CHANNEL_FIELDS,
          "envelope": ENVELOPE_FIELDS, "contour": CONTOUR_FIELDS, "turbopump": TURBOPUMP_FIELDS}
BLOCK_TYPES = {"power": PowerInputs, "cooling": CoolingInputs, "channel": ChannelInputs,
               "envelope": EnvelopeInputs, "contour": ContourInputs, "turbopump": TurbopumpInputs}


def test_the_blocks_are_every_input_block_of_the_concept():
    blocks = {f.name for f in fields(ConceptInputs)} - set(TOP_INPUTS) - {"mass_basis"}
    assert blocks == set(BLOCKS) == set(TABLES)


def test_the_whole_inputs_are_the_ones_whose_domain_is_whole():
    whole = {f"{block}.{key}" for block, table in TABLES.items() for key, _n, test, _w in table
             if test(2.0) and test(3.0) and not test(2.5)}
    assert whole == WHOLE_INPUTS
    assert input_kind("channel.channels", 40.0) is InputKind.WHOLE
    assert input_kind("channel.roughness", 0.0) is InputKind.ZERO
    assert input_kind("channel.roughness", 1e-6) is InputKind.REAL


def every_number(value: float) -> ConceptInputs:
    """Every block with every number stated, and every choice made."""
    blocks = {block: BLOCK_TYPES[block](**{key: value for key, *_r in table})
              for block, table in TABLES.items()}
    blocks["channel"] = ChannelInputs(route=ChannelRoute.TWO_PASS, **{
        f.name: value for f in fields(ChannelInputs) if f.name != "route"})
    blocks["envelope"] = EnvelopeInputs(shape=NozzleShape.BELL, **{
        f.name: value for f in fields(EnvelopeInputs) if f.name != "shape"})
    return ConceptInputs(engine_mass=value, eta_cstar=value, eta_cf=value, **blocks)


def test_every_number_is_found_in_page_order_and_no_choice_is():
    found = stated_numbers(every_number(0.5))
    addresses = [a for a, _v in found]
    expected = list(TOP_INPUTS) + [f"{block}.{key}" for block in BLOCKS for key, *_r in TABLES[block]]
    assert addresses == expected
    assert all(v == 0.5 for _a, v in found)
    assert not any(a.endswith((".route", ".shape")) or a == "mass_basis" for a in addresses)
    assert stated_numbers(ConceptInputs()) == ()


def test_with_value_changes_one_number_and_nothing_else():
    inputs = every_number(0.5)
    for address, _v in stated_numbers(inputs):
        moved = with_value(inputs, address, 0.75)
        assert value_of(moved, address) == 0.75
        assert [v for a, v in stated_numbers(moved) if a != address] == \
               [v for a, v in stated_numbers(inputs) if a != address]
        assert moved.channel.route is ChannelRoute.TWO_PASS
        assert moved.envelope.shape is NozzleShape.BELL
    assert value_of(inputs, "channel.route") is None
    for bad in ("mass_basis", "power.nothing", "nothing.rib", "channel"):
        with pytest.raises((ValueError, AttributeError)):
            with_value(inputs, bad, 1.0)
