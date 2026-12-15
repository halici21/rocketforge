"""LIQ-10 relations: the closed pressure loop (``LIQ10_CLOSED_CYCLES.md`` §8).

* **Against the source.** The expander example of MIT 16.512 Lecture 25, p. 4,
  with its printed numbers: the loop closes above the printed minimum of ψ and
  refuses below it.
* **Lowest root, and no false refusal.** Newton's result is compared with a
  bisection that shares no code with it, for one and for two shafts.
* **Flows.** Two preburners use exactly the chamber's propellant.
* **Expansion.** An ideal gas gives the closed form; CoolProp's own entropy,
  which the code never asks for, gives the same work for real fluids.
"""

from __future__ import annotations

import math
import random
from dataclasses import replace

import pytest

from rocketforge.core.result import Solution, Status
from rocketforge.engineering.power_cycle import (
    Demand,
    ExpansionError,
    LoopError,
    LoopTurbine,
    PumpStage,
    fluid_expansion,
    full_flow_split,
    solve_loop,
    staged_split,
)
from rocketforge.physics.fluids import (
    HYDROGEN,
    METHANE,
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)

BAR = 1.0e5


# ===========================================================================
# the printed example
# ===========================================================================

def lecture_ratio(psi: float) -> float:
    """p_in/p_out of Eq. (10): O/F 5, densities 69 and 1140, η 0.7, δ_TK 0.1, δ_cool 0.2.

    The lecture's example takes both pressures upstream of the pumps as 0.1 P_inj,
    the oxidiser pump to P_inj and the fuel pump to P_ti + 0.2 P_inj.
    """
    p_inj, rho_f, t = 70.0 * BAR, 69.0, 200.0
    turbine = LoopTurbine(1.0, t, psi * p_inj / (0.7 * rho_f * t), 1.4, 0.7, p_inj)
    pumps = (PumpStage(5.0, 1140.0, 0.7, 0.1 * p_inj, (Demand(p_inj),)),
             PumpStage(1.0, rho_f, 0.7, 0.1 * p_inj, (Demand(0.2 * p_inj, 1.0),)))
    return solve_loop((turbine,), (pumps,), 1.0)[0] / p_inj


def test_the_lectures_expander_bound():
    """Printed: no solution below ψ = 17.76, where p_in/p_out = 2.68; 1.33 near ψ = 30."""
    assert 2.6 < lecture_ratio(17.77) < 2.69
    with pytest.raises(LoopError) as caught:
        lecture_ratio(17.76)
    assert caught.value.pressure_ratios[0] == pytest.approx(2.68, abs=0.05)
    assert "no turbine pressure ratio closes the loop" in str(caught.value)
    assert lecture_ratio(31.1) == pytest.approx(1.33, abs=0.005)


# ===========================================================================
# the lowest root, against a method that shares nothing with Newton's
# ===========================================================================

def margin(turbine, pumps, eta, own, pressures) -> float:
    """η_m P_t − ΣP_pumps, written out from §3."""
    g = turbine.gamma
    gained = eta * turbine.flow * turbine.efficiency * turbine.cp * turbine.temperature * (
        1.0 - (turbine.exit_pressure / own) ** ((g - 1.0) / g))
    spent = sum(p.flow * max(0.0, max(d.constant + d.factor * pressures[d.turbine]
                                      for d in p.demands) - p.suction)
                / (p.density * p.efficiency) for p in pumps)
    return gained - spent


def first_crossing(f, start, stop, steps=4000):
    """The lowest zero of f on a log grid, then bisection; None when f stays below zero."""
    low = start
    for i in range(1, steps + 1):
        high = start * (stop / start) ** (i / steps)
        if f(high) >= 0.0:
            for _ in range(80):
                mid = 0.5 * (low + high)
                low, high = (low, mid) if f(mid) >= 0.0 else (mid, high)
            return high
        low = high
    return None


def random_shaft(rng, p_out, index, count):
    turbine = LoopTurbine(rng.uniform(20, 200), rng.uniform(300, 1100), rng.uniform(1100, 9000),
                          rng.uniform(1.12, 1.4), rng.uniform(0.5, 0.85), p_out)
    demands = tuple(Demand(rng.uniform(5, 40) * BAR, rng.uniform(1.0, 1.3), j)
                    for j in (range(count) if count == 2 else (index,)))
    return turbine, (PumpStage(rng.uniform(50, 600), rng.uniform(70, 1141), rng.uniform(0.5, 0.8),
                               3.0 * BAR, demands),)


def test_one_shaft_finds_the_lowest_root_and_never_refuses_a_loop_that_closes():
    rng = random.Random(10)
    closed = refused = 0
    for _ in range(120):
        p_out = rng.uniform(30, 250) * BAR
        turbine, pumps = random_shaft(rng, p_out, 0, 1)
        pumps += (PumpStage(rng.uniform(1, 40), 1141.0, 0.7, 1.1 * p_out,
                            (Demand(10 * BAR, 1.2),)),)
        eta = rng.uniform(0.9, 1.0)
        want = first_crossing(lambda p: margin(turbine, pumps, eta, p, (p,)), p_out, 1e4 * p_out)
        try:
            found = solve_loop((turbine,), (pumps,), eta)[0]
        except LoopError:
            assert want is None
            refused += 1
        else:
            assert want is not None and found == pytest.approx(want, rel=1e-9)
            closed += 1
    assert closed > 20 and refused > 20


def test_two_coupled_shafts_close_at_the_lowest_pair():
    rng = random.Random(11)
    closed = refused = 0
    for _ in range(80):
        exits = [rng.uniform(80, 200) * BAR for _ in range(2)]
        pairs = [random_shaft(rng, p, i, 2) for i, p in enumerate(exits)]
        turbines, shafts = tuple(t for t, _ in pairs), tuple(s for _, s in pairs)
        # each shaft's lowest pressure for the other's, repeated from below: a rising sequence
        want: list[float] | None = list(exits)
        for _ in range(400):
            new = []
            for i in (0, 1):
                def f(p, i=i, at=tuple(want)):
                    both = (p, at[1]) if i == 0 else (at[0], p)
                    return margin(turbines[i], shafts[i], 0.97, p, both)
                new.append(first_crossing(f, exits[i], 60.0 * exits[i], 400))
            if None in new:
                want = None
                break
            done = all(abs(a / b - 1.0) < 1e-11 for a, b in zip(new, want))
            want = new
            if done:
                break
        try:
            found = solve_loop(turbines, shafts, 0.97)
        except LoopError:
            assert want is None
            refused += 1
        else:
            assert want is not None and found == pytest.approx(want, rel=1e-6)
            for i in (0, 1):
                spent = sum(s.power(found) for s in shafts[i])
                assert 0.97 * turbines[i].power(found[i]) == pytest.approx(spent, rel=1e-9)
            closed += 1
    assert closed > 10 and refused > 10


def test_two_shafts_that_feed_each_other_close_right_up_to_the_limit():
    """Equal shafts, each pump governed by the other preburner: the answer is one shaft's.

    0.1 % below the largest flow that closes, a step that ignored the coupling
    would crawl and call the loop open.
    """
    turbine = LoopTurbine(100.0, 800.0, 3000.0, 1.3, 0.7, 100 * BAR)

    def pump(flow, index):
        return (PumpStage(flow, 400.0, 0.7, 3 * BAR, (Demand(20 * BAR, 1.15, index),)),)

    for flow in (150.0, 288.4):
        alone = solve_loop((turbine,), (pump(flow, 0),), 0.98)[0]
        pair = solve_loop((turbine, turbine), (pump(flow, 1), pump(flow, 0)), 0.98)
        assert pair == pytest.approx((alone, alone), rel=1e-9)
    with pytest.raises(LoopError):
        solve_loop((turbine, turbine), (pump(289.0, 1), pump(289.0, 0)), 0.98)


def test_a_pump_already_above_its_demand_does_no_work():
    stage = PumpStage(10.0, 1000.0, 0.5, 50 * BAR, (Demand(40 * BAR),))
    assert stage.rise((60 * BAR,)) == stage.power((60 * BAR,)) == stage.slope((60 * BAR,), 0) == 0.0
    higher = replace(stage, demands=(Demand(40 * BAR), Demand(0.0, 1.0)))
    assert higher.discharge((60 * BAR,)) == 60 * BAR
    assert higher.power((60 * BAR,)) == pytest.approx(10.0 * 10 * BAR / (1000.0 * 0.5))


@pytest.mark.parametrize("make", [
    lambda: LoopTurbine(0.0, 800.0, 8000.0, 1.3, 0.7, 1e7),
    lambda: LoopTurbine(10.0, 800.0, 8000.0, 1.0, 0.7, 1e7),
    lambda: LoopTurbine(10.0, 800.0, 8000.0, 1.3, 1.1, 1e7),
    lambda: PumpStage(10.0, 1000.0, 0.0, 1e5, (Demand(1e7),)),
    lambda: PumpStage(10.0, 1000.0, 0.7, 1e5, ()),
    lambda: PumpStage(10.0, 1000.0, 0.7, 1e5, (Demand(1e7, -1.0),)),
    lambda: solve_loop((), (), 1.0),
    lambda: solve_loop((LoopTurbine(10.0, 800.0, 8000.0, 1.3, 0.7, 1e7),), ((),), 1.2),
])
def test_inputs_outside_their_domain_are_refused(make):
    with pytest.raises(ValueError) as caught:
        make()
    assert not isinstance(caught.value, LoopError)


# ===========================================================================
# preburner flows
# ===========================================================================

def test_the_staged_split_takes_the_rich_side_from_the_two_ratios():
    drive, flows = staged_split(300.0, 100.0, 0.5, 0.8)
    assert drive == "fuel" and (flows.oxidiser, flows.fuel) == (40.0, 80.0) and flows.total == 120.0
    drive, flows = staged_split(300.0, 100.0, 60.0, 0.9)
    assert drive == "oxidiser" and flows.oxidiser == 270.0 and flows.fuel == 4.5
    with pytest.raises(LoopError, match="equals the chamber O/F"):
        staged_split(300.0, 100.0, 3.0, 0.8)
    with pytest.raises(ValueError, match="share"):
        staged_split(300.0, 100.0, 0.5, 0.0)


def test_full_flow_uses_all_the_propellant_at_the_two_ratios():
    rng = random.Random(12)
    for _ in range(50):
        fuel, ratio = rng.uniform(20, 200), rng.uniform(2, 8)
        low, high = rng.uniform(0.1, 1.5), rng.uniform(20, 100)
        rich, lean = full_flow_split(ratio * fuel, fuel, low, high)
        assert rich.oxidiser + lean.oxidiser == pytest.approx(ratio * fuel, rel=1e-12)
        assert rich.fuel + lean.fuel == pytest.approx(fuel, rel=1e-12)
        assert rich.oxidiser / rich.fuel == pytest.approx(low, rel=1e-12)
        assert lean.oxidiser / lean.fuel == pytest.approx(high, rel=1e-9)
        assert min(rich.oxidiser, rich.fuel, lean.oxidiser, lean.fuel) > 0.0
    for low, high in ((3.0, 60.0), (0.3, 2.5), (60.0, 0.3)):
        with pytest.raises(LoopError, match="must lie between"):
            full_flow_split(300.0, 100.0, low, high)


# ===========================================================================
# the expansion of a real coolant
# ===========================================================================

class IdealGas:
    """p = ρ R T with a constant cp; a liquid below ``boiling``, no data above 900 K."""

    R, CP = 500.0, 2500.0

    def __init__(self, boiling: float = 0.0, two_phase: tuple[float, float] = (0.0, 0.0)) -> None:
        self.boiling, self.two_phase = boiling, two_phase

    def evaluate(self, request):
        t, p = request.temperature, request.pressure
        if t > 900.0:
            return Solution(value=None, status=Status.NO_SOLUTION)
        low, high = self.two_phase
        phase = (FluidPhase.LIQUID if t < self.boiling else
                 FluidPhase.TWO_PHASE if low <= t < high else FluidPhase.GAS)
        values = {FluidProperty.SPECIFIC_ENTHALPY: self.CP * t - 1.0e6,
                  FluidProperty.DENSITY: p / (self.R * t),
                  FluidProperty.SPECIFIC_HEAT_CP: self.CP}
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=p, phase=phase,
            provenance=FluidPropertyProvenance("ideal", "Ideal gas", library_version="1"),
            values=values, statuses={q: PropertyStatus.AVAILABLE if q in values
                                     else PropertyStatus.NOT_REQUESTED for q in FluidProperty}))


def expand(provider=None, fluid=METHANE, **change):
    return fluid_expansion(provider or IdealGas(), fluid, **{
        "inlet_temperature": 400.0, "inlet_pressure": 200 * BAR, "exit_pressure": 80 * BAR,
        "efficiency": 0.7, **change})


@pytest.mark.parametrize("exit_bar", [195.0, 80.0, 10.0])
def test_an_ideal_gas_expands_by_the_closed_form(exit_bar):
    found = expand(exit_pressure=exit_bar * BAR)
    work = 0.7 * 2500.0 * 400.0 * (1.0 - (exit_bar / 200.0) ** (500.0 / 2500.0))
    assert found.specific_work == pytest.approx(work, rel=1e-7)
    assert found.exit_temperature == pytest.approx(400.0 - work / 2500.0, rel=1e-7)
    assert (found.inlet_phase, found.exit_phase) == ("gas", "gas")
    assert found.model == "Ideal gas 1"


def test_states_that_cannot_drive_a_turbine_are_refused():
    with pytest.raises(ExpansionError, match="as a liquid"):
        expand(IdealGas(boiling=450.0))
    with pytest.raises(ExpansionError, match="no single-phase state"):
        expand(IdealGas(two_phase=(330.0, 380.0)))
    with pytest.raises(ExpansionError, match="no single-phase state at 950.0 K"):
        expand(inlet_temperature=950.0)
    for change in ({"exit_pressure": 200 * BAR}, {"exit_pressure": 0.0}, {"efficiency": 0.0}):
        with pytest.raises(ValueError) as caught:
            expand(**change)
        assert not isinstance(caught.value, ExpansionError)


@pytest.mark.parametrize("fluid, name, temperature, p_in, p_out", [
    (HYDROGEN, "Hydrogen", 60.0, 100.0, 30.0), (HYDROGEN, "Hydrogen", 180.0, 80.0, 45.0),
    (HYDROGEN, "Hydrogen", 300.0, 300.0, 120.0), (METHANE, "Methane", 280.0, 160.0, 110.0),
    (METHANE, "Methane", 450.0, 250.0, 100.0)])
def test_real_fluids_agree_with_the_librarys_entropy(fluid, name, temperature, p_in, p_out):
    coolprop = pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.providers.fluid_properties import coolprop_provider

    found = expand(coolprop_provider(), fluid, inlet_temperature=temperature,
                   inlet_pressure=p_in * BAR, exit_pressure=p_out * BAR)

    def prop(out, a, x, b, y):
        return coolprop.PropsSI(out, a, x, b, y, name)

    h_in = prop("H", "T", temperature, "P", p_in * BAR)
    s_in = prop("S", "T", temperature, "P", p_in * BAR)
    work = 0.7 * (h_in - prop("H", "S", s_in, "P", p_out * BAR))
    assert found.specific_work == pytest.approx(work, rel=1e-7)
    assert found.exit_temperature == pytest.approx(
        prop("T", "H", h_in - work, "P", p_out * BAR), rel=1e-7)
    assert math.isfinite(found.specific_work) and "CoolProp" in found.model


def test_an_exhaust_that_would_condense_is_refused():
    pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.providers.fluid_properties import coolprop_provider

    with pytest.raises(ExpansionError, match="two-phase region"):
        expand(coolprop_provider(), METHANE, inlet_temperature=200.0, inlet_pressure=60 * BAR,
               exit_pressure=20 * BAR)
