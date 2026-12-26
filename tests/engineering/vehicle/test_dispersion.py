"""AER-6c flight dispersion: the draws, the zero case, the statistics, the ellipse."""

from __future__ import annotations

import dataclasses
import math
import statistics

import pytest

from rocketforge.engine.vehicle import example_flight_inputs, small_example
from rocketforge.engineering.vehicle import simulate_flight
from rocketforge.engineering.vehicle.dispersion import (
    ELLIPSE_95,
    Dispersion,
    binomial_error,
    check_dispersion,
    draws,
    ellipse,
    quantile,
    run_dispersion,
    summarise,
)
from rocketforge.engineering.vehicle.flight import FlightInputs


def _calm(**changes) -> FlightInputs:
    return dataclasses.replace(example_flight_inputs("small"), turbulence_intensity=0.0,
                               **changes)


# ------------------------------------------------------------ the engine fields


def test_the_dispersion_fields_are_neutral_by_default_and_act_as_stated():
    v = small_example()
    base = simulate_flight(v, _calm()).value
    same = simulate_flight(v, _calm(thrust_scale=1.0, drag_scale=1.0, dry_mass_scale=1.0,
                                    dry_cg_shift=0.0)).value
    assert same.apogee == base.apogee
    more_thrust = simulate_flight(v, _calm(thrust_scale=1.05)).value
    more_drag = simulate_flight(v, _calm(drag_scale=1.2)).value
    heavier = simulate_flight(v, _calm(dry_mass_scale=1.1)).value
    aft = simulate_flight(v, _calm(dry_cg_shift=0.02)).value
    assert more_thrust.apogee > base.apogee
    assert more_drag.apogee < base.apogee
    assert heavier.apogee < base.apogee
    # moving the dry mass aft by 2 cm moves the CG aft and cuts the margin
    assert aft.min_margin < base.min_margin
    # the mass shift is exact: the liftoff CG moves by the dry share of 2 cm
    s0, s1 = base.samples[0], aft.samples[0]
    m = s0.mass
    dry = m - v.motor.propellant_mass
    assert s1.x_cg - s0.x_cg == pytest.approx(0.02 * dry / m, rel=1e-9)


@pytest.mark.parametrize("field", ["thrust_scale", "drag_scale", "dry_mass_scale"])
def test_a_scale_must_be_above_zero(field):
    out = simulate_flight(small_example(), _calm(**{field: 0.0}))
    assert [d.code for d in out.diagnostics] == ["FLIGHT_INPUT_INVALID"]


# ------------------------------------------------------------------- the draws


def test_draws_are_reproducible_and_fixed_in_order():
    gen = draws(Dispersion(seed=4))
    b = [next(gen) for _ in range(5)]
    gen = draws(Dispersion(seed=4))
    a = [next(gen) for _ in range(5)]
    assert a == b
    # the draws do not depend on the deviations, only on the seed
    gen = draws(Dispersion(seed=4, thrust_sigma=0.1, drag_sigma=0.05))
    assert [next(gen) for _ in range(5)] == a
    assert all(0 <= z.gust_seed < 2 ** 31 for z in a)


def test_drawn_thrust_scales_have_the_stated_mean_and_deviation():
    d = Dispersion(seed=9, thrust_sigma=0.02)
    gen = draws(d)
    ks = [1.0 + d.thrust_sigma * next(gen).thrust for _ in range(2000)]
    se = 0.02 / math.sqrt(2000)
    assert statistics.fmean(ks) == pytest.approx(1.0, abs=3 * se)
    assert statistics.stdev(ks) == pytest.approx(0.02, rel=3 / math.sqrt(2 * 1999))


# -------------------------------------------------------------------- the runs


def test_with_nothing_varied_every_run_is_the_nominal_flight():
    v = small_example()
    nominal = _calm()
    d = Dispersion(runs=4, vary_gusts=False)
    runs = list(run_dispersion(v, nominal, d))
    base = simulate_flight(v, nominal).value
    assert len(runs) == 4
    assert all(r.flight.apogee == base.apogee for r in runs)
    s = summarise(runs, base, d)
    apogee = s.spread("apogee")
    assert apogee.deviation == 0.0 and apogee.mean == pytest.approx(base.apogee, rel=1e-15)
    assert s.reached == 4 and s.stopped == s.refused == s.clipped == 0
    # a run keeps a thinned path, not its samples
    assert runs[0].flight.samples == () and len(runs[0].path) == 40
    assert runs[0].path[0] == (0.0, 0.0, 0.0)
    assert runs[0].path[-1][2] == pytest.approx(base.apogee, rel=1e-12)


def test_thrust_spread_follows_the_linear_sensitivity():
    v = small_example()
    nominal = _calm()
    high = simulate_flight(v, _calm(thrust_scale=1.01)).value.apogee
    low = simulate_flight(v, _calm(thrust_scale=0.99)).value.apogee
    slope = (high - low) / 0.02
    d = Dispersion(runs=40, seed=3, thrust_sigma=0.02, vary_gusts=False)
    s = summarise(list(run_dispersion(v, nominal, d)), None, d)
    # The linear estimate is |dh/dk| sigma. 40 runs estimate a deviation to about
    # 11 % (one standard error), so 25 % is about two; measured 1.6 % (seed 3).
    assert s.spread("apogee").deviation == pytest.approx(abs(slope) * 0.02, rel=0.25)


def test_six_dof_runs_give_a_position_covariance_and_an_ellipse():
    v = small_example()
    nominal = _calm(wind_from=math.radians(90.0), wind_speed=3.0)
    d = Dispersion(runs=6, seed=2, wind_direction_sigma=math.radians(20.0),
                   wind_speed_sigma=1.0, vary_gusts=False)
    s = summarise(list(run_dispersion(v, nominal, d, six_dof=True)), None, d)
    assert s.reached == 6 and s.coarse
    cxx, cxy, cyy = s.covariance
    assert cxx > 0.0 and cyy > 0.0 and cxy * cxy <= cxx * cyy
    assert s.spread("apogee_crossrange") is not None


def test_dispersion_inputs_are_checked():
    v = small_example()
    nominal = _calm()
    assert check_dispersion(v, nominal, Dispersion(), False) == []
    for bad in (Dispersion(runs=1), Dispersion(thrust_sigma=0.3),
                Dispersion(azimuth_sigma=0.01), Dispersion(dry_cg_sigma=10.0)):
        assert [d.code for d in check_dispersion(v, nominal, bad, False)] == [
            "DISPERSION_INPUT_INVALID"]
    assert check_dispersion(v, nominal, Dispersion(wind_direction_sigma=0.1), True) != []


# ------------------------------------------------------------------ statistics


def test_quantile_is_the_inclusive_method():
    data = [3.1, 1.0, 7.5, 2.2, 9.9, 4.4, 5.0]
    s = sorted(data)
    ref = statistics.quantiles(data, n=20, method="inclusive")
    assert quantile(s, 0.05) == pytest.approx(ref[0], rel=1e-15)
    assert quantile(s, 0.95) == pytest.approx(ref[18], rel=1e-15)
    assert quantile(s, 0.5) == statistics.median(data)
    # by hand: n = 7, h = 6 * 0.25 = 1.5, between 2.2 and 3.1
    assert quantile(s, 0.25) == pytest.approx(2.65, rel=1e-15)


def test_the_ellipse_by_hand():
    # var 4 along x, 1 along y, no correlation: semi-axes k*2 and k*1 along x and y
    (a, b, angle), outline = ellipse((4.0, 0.0, 1.0))
    assert a == pytest.approx(2.0 * ELLIPSE_95) and b == pytest.approx(ELLIPSE_95)
    assert angle == pytest.approx(0.0, abs=1e-15)
    assert outline[0] == pytest.approx((a, 0.0))
    # turned 45 degrees: equal variances 2.5 and covariance 1.5 give eigenvalues 4 and 1
    (a2, b2, angle2), _ = ellipse((2.5, 1.5, 2.5))
    assert (a2, b2) == pytest.approx((a, b)) and angle2 == pytest.approx(math.pi / 4)
    assert ELLIPSE_95 == pytest.approx(2.4477, abs=1e-4)
    assert binomial_error(0.1, 100) == pytest.approx(0.03)


def test_each_input_takes_its_own_draw():
    from rocketforge.engineering.vehicle.dispersion import _apply

    nominal = _calm(wind_from=math.radians(200.0), wind_speed=4.0)
    d = Dispersion(seed=6, thrust_sigma=0.01, drag_sigma=0.02, dry_mass_sigma=0.03,
                   dry_cg_sigma=0.004, elevation_sigma=0.005, azimuth_sigma=0.006,
                   wind_speed_sigma=0.7, wind_direction_sigma=0.08)
    gen = draws(d)
    for _ in range(5):
        z = next(gen)
        inputs, clipped = _apply(nominal, d, z)
        assert inputs.thrust_scale == 1.0 + 0.01 * z.thrust
        assert inputs.drag_scale == 1.0 + 0.02 * z.drag
        assert inputs.dry_mass_scale == 1.0 + 0.03 * z.dry_mass
        assert inputs.dry_cg_shift == 0.004 * z.dry_cg
        assert inputs.rail_elevation == min(nominal.rail_elevation + 0.005 * z.elevation,
                                            math.pi / 2)
        assert inputs.launch_azimuth == 0.006 * z.azimuth
        assert inputs.wind_speed == max(0.0, 4.0 + 0.7 * z.wind_speed)
        assert inputs.wind_from == math.radians(200.0) + 0.08 * z.wind_direction
        assert inputs.seed == z.gust_seed and not clipped


def test_the_risk_shares_count_the_flights_that_stopped():
    # Fast runs meet Mach 0.999 and stop, after they left the rail: dropping them
    # would keep only the slow ones and overstate the share below the minimum.
    v = small_example()
    d = Dispersion(runs=24, seed=1, thrust_sigma=0.12, vary_gusts=False, min_rail_speed=24.5)
    runs = list(run_dispersion(v, _calm(thrust_scale=1.35), d))
    s = summarise(runs, None, d)
    assert 0 < s.reached < 24 and s.stopped == 24 - s.reached
    speeds = [r.flight.rail_exit_speed for r in runs]
    assert s.rail_runs == s.margin_runs == 24
    assert s.low_rail_speed == sum(x < 24.5 for x in speeds) / 24
    slow_only = [r.flight.rail_exit_speed for r in runs if r.reached_apogee]
    assert s.low_rail_speed < sum(x < 24.5 for x in slow_only) / len(slow_only)
