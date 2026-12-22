"""T2: a real pump's work over discharge pressure, and the loop that uses it (``T2_REAL_HYDROGEN_PUMP_WORK.md`` §4, §6).

The stub liquid has ρ = ρ₀ + p/c², so its isentropic work is ``c² ln(ρ_d/ρ_s)`` and nothing here is read back from the
module under test. Real hydrogen is used for what a stub cannot show: how well six points carry the curve, and the
bulk modulus that keeps the loop's margin concave.
"""

from __future__ import annotations

import math
import random

import pytest

import test_closed_cycle_balance as loop_tests  # noqa: E402  (same directory)

from rocketforge.core.result import Solution, Status
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle import (
    CompressionError,
    Demand,
    LoopError,
    LoopTurbine,
    PumpCurve,
    PumpStage,
    RealPump,
    fluid_compression,
    solve_loop,
)
from rocketforge.physics.fluids import (
    FluidError,
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)

BAR = 1.0e5
HYDROGEN = coolant_fluid("LH2")
RHO, SOUND, CP = 70.0, 1100.0, 12000.0          # test numbers near liquid hydrogen's
SUCTION = 3.0 * BAR


class Liquid:
    """ρ = ρ₀ + p/c² − β (T − 21 K), h = cp T + c² ln ρ₀(p); with β = 0 the isentrope has a closed form."""

    def __init__(self, sound=SOUND, beta=0.0, limit=math.inf):
        self.sound, self.beta, self.limit, self.calls = sound, beta, limit, 0

    def evaluate(self, request):
        self.calls += 1
        t, p = request.temperature, request.pressure
        if p > self.limit:
            raise FluidError("above the model's highest pressure")
        cold = RHO + p / self.sound ** 2
        values = {FluidProperty.DENSITY: cold - self.beta * (t - 21.0), FluidProperty.SPECIFIC_HEAT_CP: CP,
                  FluidProperty.SPECIFIC_ENTHALPY: CP * t + self.sound ** 2 * math.log(cold / RHO)}
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=p, phase=FluidPhase.LIQUID,
            provenance=FluidPropertyProvenance("stub", "Stub liquid", library_version="1"),
            values=values, statuses={q: PropertyStatus.AVAILABLE if q in values
                                     else PropertyStatus.NOT_REQUESTED for q in FluidProperty}))


def real(provider=None, efficiency=0.7, stages=1, suction=SUCTION, temperature=21.0) -> RealPump:
    return RealPump(provider or Liquid(), HYDROGEN, temperature, suction, efficiency, stages)


def by_hand(discharge, suction=SUCTION, sound=SOUND) -> tuple[float, float]:
    """``(w_s, dw_s/dp_d)`` of the stub: c² ln(ρ_d/ρ_s) and 1/ρ_d."""
    density = RHO + discharge / sound ** 2
    return sound ** 2 * math.log(density / (RHO + suction / sound ** 2)), 1.0 / density


# =============================================================================
# the curve
# =============================================================================

@pytest.mark.parametrize("first", [20.0 * BAR, 250.0 * BAR])
def test_work_and_slope_against_the_closed_form(first):
    curve = PumpCurve(real(), first)
    for discharge in (first, 1.3 * first, 1.99 * first, 3.0 * first):
        work, slope = by_hand(discharge)
        assert curve.work(discharge) == pytest.approx(work, rel=1e-7)
        assert curve.slope(discharge) == pytest.approx(slope, rel=1e-5)


def test_an_incompressible_liquid_gives_the_rise_over_its_density():
    stiff = Liquid(sound=1.0e9)
    curve = PumpCurve(real(stiff), 100.0 * BAR)
    for discharge in (100.0 * BAR, 170.0 * BAR):
        assert curve.work(discharge) == pytest.approx((discharge - SUCTION) / RHO, rel=1e-8)
        assert curve.slope(discharge) == pytest.approx(1.0 / RHO, rel=1e-7)


def test_neighbouring_intervals_meet():
    curve, first = PumpCurve(real(), 100.0 * BAR), 97.0 * BAR
    for doubling in (1.0, 2.0, 4.0):
        edge = SUCTION + 0.9 * first * doubling
        assert curve.work(edge * (1.0 + 1e-13)) == pytest.approx(curve.work(edge * (1.0 - 1e-13)), rel=1e-12)


def test_an_interval_is_computed_once_and_only_when_needed():
    liquid = Liquid()
    curve = PumpCurve(real(liquid), 100.0 * BAR)
    assert liquid.calls == 0
    curve.work(100.0 * BAR)
    once = liquid.calls
    curve.work(150.0 * BAR), curve.slope(170.0 * BAR)
    assert liquid.calls == once
    curve.work(300.0 * BAR)
    assert once < liquid.calls <= 2.2 * once


def test_each_stage_starts_warmer_than_an_isentrope_when_stages_are_stated():
    """A liquid that expands on heating: the stage split must reach the compression."""
    warm = Liquid(beta=0.8)
    works = {}
    for stages in (1, 3):
        want = fluid_compression(warm, HYDROGEN, inlet_temperature=21.0, inlet_pressure=SUCTION,
                                 discharge_pressure=300.0 * BAR, efficiency=0.7, stages=stages)
        assert real(warm, stages=stages).compression(300.0 * BAR) == want
        assert PumpCurve(real(warm, stages=stages), 250.0 * BAR).work(300.0 * BAR) == pytest.approx(
            want.isentropic_work, rel=1e-7)
        works[stages] = want.isentropic_work
    assert works[3] > 1.005 * works[1]


def test_what_the_curve_refuses():
    with pytest.raises(CompressionError, match="highest pressure"):       # a provider's own refusal
        PumpCurve(real(Liquid(limit=200.0 * BAR)), 150.0 * BAR).work(150.0 * BAR)
    for discharge in (SUCTION, 1.0 * BAR, math.nan):
        with pytest.raises(ValueError, match="above its inlet"):
            PumpCurve(real(), 100.0 * BAR).work(discharge)
    # a first discharge below the suction only places the intervals badly
    assert PumpCurve(real(), 1.0 * BAR).work(50.0 * BAR) == pytest.approx(by_hand(50.0 * BAR)[0], rel=1e-7)


# =============================================================================
# the pump stage and the loop
# =============================================================================

def stage(demands, flow=80.0, efficiency=0.7, first=100.0 * BAR, provider=None) -> PumpStage:
    return PumpStage(flow, None, efficiency, SUCTION, demands, PumpCurve(real(provider, efficiency), first))


def test_a_stage_with_a_curve_by_hand():
    pump = stage((Demand(20.0 * BAR, 1.2),))
    at, discharge = (100.0 * BAR,), 140.0 * BAR
    work, slope = by_hand(discharge)
    assert pump.discharge(at) == discharge and pump.rise(at) == discharge - SUCTION
    assert pump.power(at) == pytest.approx(80.0 * work / 0.7, rel=1e-7)
    assert pump.slope(at, 0) == pytest.approx(80.0 * slope / 0.7 * 1.2, rel=1e-5)
    assert pump.slope(at, 1) == 0.0
    idle = stage((Demand(2.0 * BAR),))
    assert idle.power(at) == idle.slope(at, 0) == 0.0


def test_a_stage_has_a_density_or_a_curve_from_its_own_suction():
    curve, demands = PumpCurve(real(), 100.0 * BAR), (Demand(1e7),)
    for density, suction, given in ((None, SUCTION, None), (70.0, SUCTION, curve), (None, 2.0 * SUCTION, curve)):
        with pytest.raises(ValueError):
            PumpStage(10.0, density, 0.7, suction, demands, given)


def margin(turbine, pump, eta, own, pressures) -> float:
    """η_m P_t − P_p with the closed-form liquid."""
    g = turbine.gamma
    gained = eta * turbine.flow * turbine.efficiency * turbine.cp * turbine.temperature * (
        1.0 - (turbine.exit_pressure / own) ** ((g - 1.0) / g))
    discharge = max(d.constant + d.factor * pressures[d.turbine] for d in pump.demands)
    return gained - pump.flow * by_hand(discharge)[0] / pump.efficiency


def shaft(rng, p_out, index, count):
    turbine = LoopTurbine(rng.uniform(40, 200), rng.uniform(500, 1100), 8000.0, 1.36, rng.uniform(0.6, 0.8), p_out)
    demands = tuple(Demand(rng.uniform(5, 40) * BAR, rng.uniform(1.0, 1.3), j)
                    for j in (range(count) if count == 2 else (index,)))
    return turbine, stage(demands, rng.uniform(20, 250), rng.uniform(0.5, 0.8), p_out)


def test_one_shaft_with_a_compressible_pump_finds_the_lowest_root():
    rng, closed, refused = random.Random(2), 0, 0
    for _ in range(60):
        p_out = rng.uniform(50, 250) * BAR
        turbine, pump = shaft(rng, p_out, 0, 1)
        want = loop_tests.first_crossing(lambda p: margin(turbine, pump, 0.98, p, (p,)), p_out, 20.0 * p_out, 1500)
        try:
            found = solve_loop((turbine,), ((pump,),), 0.98)[0]
        except LoopError:
            assert want is None
            refused += 1
        else:
            assert want is not None and found == pytest.approx(want, rel=1e-6)
            closed += 1
    assert closed > 10 and refused > 10


def test_two_coupled_shafts_with_compressible_pumps_close_at_the_lowest_pair():
    rng, closed, refused = random.Random(3), 0, 0
    for _ in range(24):
        exits = [rng.uniform(80, 200) * BAR for _ in range(2)]
        pairs = [shaft(rng, p, i, 2) for i, p in enumerate(exits)]
        want: list[float] | None = list(exits)
        for _ in range(300):                   # each shaft's lowest pressure for the other's, from below
            new = [loop_tests.first_crossing(
                lambda p, i=i, at=tuple(want): margin(*pairs[i], 0.97, p, (p, at[1]) if i == 0 else (at[0], p)),
                exits[i], 20.0 * exits[i], 150) for i in (0, 1)]
            if None in new:
                want = None
                break
            settled = all(abs(a / b - 1.0) < 1e-9 for a, b in zip(new, want))
            want = new
            if settled:
                break
        try:
            found = solve_loop(tuple(t for t, _p in pairs), tuple((p,) for _t, p in pairs), 0.97)
        except LoopError:
            assert want is None
            refused += 1
        else:
            assert want is not None and found == pytest.approx(want, rel=1e-6)
            closed += 1
    assert closed >= 5 and refused >= 5


def test_a_loop_the_constant_density_calls_open_closes_with_the_real_work():
    """VAL-3's finding on a stub: the same machine, the same suction density."""
    turbine = LoopTurbine(100.0, 900.0, 8000.0, 1.36, 0.75, 230.0 * BAR)
    demand, flow = (Demand(60.0 * BAR, 1.2),), 90.0
    dense = PumpStage(flow, RHO + SUCTION / SOUND ** 2, 0.7, SUCTION, demand)
    with pytest.raises(LoopError):
        solve_loop((turbine,), ((dense,),), 1.0)
    assert solve_loop((turbine,), ((stage(demand, flow, first=300.0 * BAR),),), 1.0)[0] > 230.0 * BAR


# =============================================================================
# real hydrogen
# =============================================================================

@pytest.fixture(scope="module")
def hydrogen():
    pytest.importorskip("CoolProp")
    from rocketforge.providers.fluid_properties import coolprop_provider

    return coolprop_provider()


@pytest.mark.parametrize("stages, first", [(1, 20.0 * BAR), (1, 250.0 * BAR), (2, 80.0 * BAR)])
def test_six_points_carry_the_curve_of_real_hydrogen(hydrogen, stages, first):
    pump = real(hydrogen, 0.74, stages)
    curve = PumpCurve(pump, first)
    for factor in (1.0, 1.17, 1.6):
        assert curve.work(factor * first) == pytest.approx(
            pump.compression(factor * first).isentropic_work, rel=1e-6)


def test_hydrogen_is_stiff_enough_for_a_concave_margin(hydrogen):
    """§4.2: p (1+φ) < (1 + (γ−1)/γ) ρa², with ρa² = ρ dp/dρ along the isentrope, from the slopes 1/ρ."""
    curve = PumpCurve(real(hydrogen, 1.0), 40.0 * BAR)
    for discharge in (40.0 * BAR, 100.0 * BAR, 250.0 * BAR, 600.0 * BAR):
        step = 0.01 * discharge
        low, high = 1.0 / curve.slope(discharge - step), 1.0 / curve.slope(discharge + step)
        modulus = 0.5 * (low + high) * 2.0 * step / (high - low)
        assert modulus > 3.0 * discharge
