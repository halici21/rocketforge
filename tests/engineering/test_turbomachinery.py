"""LIQ-16: similarity, suction, vapour pressure and real-fluid compression
(``docs/engineering/design/LIQ16_TURBOPUMP.md`` §3, §8).

Hand values are worked here from the design document's formulas with the unit
definitions written out again. The vapour pressure is checked against a stub
whose saturation line is known exactly and against CoolProp's own saturation
call; the compression against an incompressible stub, where the integral is
exact, and against CoolProp's entropy, which the integration never reads.
"""

from __future__ import annotations

import math

import pytest

from rocketforge.core.result import Diagnostic, Severity, Solution, Status
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle import CompressionError, fluid_compression
from rocketforge.engineering.turbomachinery import (
    FOOT,
    GALLON_PER_MINUTE,
    RPM,
    SuctionError,
    VapourError,
    impeller_diameter,
    net_positive_suction_head,
    pitch_line_velocity,
    specific_speed,
    specific_speed_si,
    speed_at_suction_limit,
    spouting_velocity,
    suction_specific_speed,
    tip_speed,
    vapour_pressure,
)
from rocketforge.physics.fluids import (
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)

G0, BAR = 9.80665, 1.0e5
LH2, LOX = coolant_fluid("LH2"), coolant_fluid("LOX")


# =============================================================================
# 1. the units and the similarity relations, by hand
# =============================================================================

def test_the_unit_definitions_are_exact():
    assert RPM == 2.0 * math.pi / 60.0
    assert GALLON_PER_MINUTE == pytest.approx(3.785411784e-3 / 60.0, rel=1e-15)   # 231 in³ = 3.785411784 L
    assert FOOT == 0.3048


def test_specific_speeds_in_the_sources_units():
    # 10 000 rpm, 500 gpm, 1000 ft: N Q^½ / H^¾ = 10 000 × 22.360 680 / 177.827 941
    omega, flow, head = 10000.0 * RPM, 500.0 * GALLON_PER_MINUTE, 1000.0 * FOOT
    assert specific_speed(omega, flow, head) == pytest.approx(1257.4334, rel=1e-7)
    assert suction_specific_speed(omega, flow, head) == pytest.approx(1257.4334, rel=1e-7)


def test_the_si_specific_speed_is_the_same_quantity_without_units():
    omega, flow, head = 3298.0, 0.0392, 5197.8
    by_hand = omega * math.sqrt(flow) / (G0 * head) ** 0.75
    assert specific_speed_si(omega, flow, head) == pytest.approx(by_hand, rel=1e-14)
    # the ratio of the two numbers is a constant of the units alone
    gallon = 231.0 * 0.0254 ** 3 / 60.0
    ratio = (60.0 / (2.0 * math.pi)) / math.sqrt(gallon) * 0.3048 ** 0.75 * G0 ** 0.75
    for case in ((3298.0, 0.0392, 5197.8), (1319.3, 0.0124, 368.3), (50.0, 2.0, 10.0)):
        assert specific_speed(*case) / specific_speed_si(*case) == pytest.approx(ratio, rel=1e-13)


def test_the_speed_at_the_suction_limit_meets_the_limit():
    flow, npsh = 0.0391, 67.9
    for limit in (12000.0, 40000.0):
        speed = speed_at_suction_limit(limit, flow, npsh)
        assert suction_specific_speed(speed, flow, npsh) == pytest.approx(limit, rel=1e-13)


def test_the_suction_head_and_a_boiling_inlet():
    assert net_positive_suction_head(3.0 * BAR, 1.0 * BAR, 70.0) == pytest.approx(2.0e5 / (70.0 * G0))
    assert net_positive_suction_head(3.0 * BAR, 0.0, 70.0) == pytest.approx(3.0e5 / (70.0 * G0))
    for vapour in (3.0 * BAR, 3.5 * BAR):
        with pytest.raises(SuctionError, match="boils at the pump inlet"):
            net_positive_suction_head(3.0 * BAR, vapour, 70.0)
    with pytest.raises(ValueError) as caught:
        net_positive_suction_head(3.0 * BAR, -1.0, 70.0)
    assert not isinstance(caught.value, SuctionError)


def test_tip_speed_diameter_and_the_turbines_velocities():
    # SP-8109 Eq. (7): ψ = g H / u²
    assert tip_speed(5000.0, 0.6) == pytest.approx(math.sqrt(G0 * 5000.0 / 0.6), rel=1e-15)
    assert impeller_diameter(290.0, 3300.0) == pytest.approx(2.0 * 290.0 / 3300.0, rel=1e-15)
    assert pitch_line_velocity(3298.0, 0.14986) == pytest.approx(3298.0 * 0.07493, rel=1e-15)
    assert spouting_velocity(291000.0) == pytest.approx(math.sqrt(582000.0), rel=1e-15)


@pytest.mark.parametrize("call", [
    lambda bad: specific_speed(bad, 1.0, 1.0), lambda bad: specific_speed(1.0, bad, 1.0),
    lambda bad: specific_speed(1.0, 1.0, bad), lambda bad: specific_speed_si(bad, 1.0, 1.0),
    lambda bad: suction_specific_speed(1.0, 1.0, bad), lambda bad: speed_at_suction_limit(bad, 1.0, 1.0),
    lambda bad: speed_at_suction_limit(1.0, bad, 1.0), lambda bad: speed_at_suction_limit(1.0, 1.0, bad),
    lambda bad: tip_speed(bad, 0.5), lambda bad: tip_speed(10.0, bad), lambda bad: impeller_diameter(bad, 1.0),
    lambda bad: impeller_diameter(1.0, bad), lambda bad: pitch_line_velocity(bad, 1.0),
    lambda bad: pitch_line_velocity(1.0, bad), lambda bad: spouting_velocity(bad),
    lambda bad: net_positive_suction_head(bad, 0.0, 1.0), lambda bad: net_positive_suction_head(1.0, 0.0, bad)])
@pytest.mark.parametrize("bad", [0.0, -1.0, math.inf, math.nan])
def test_every_relation_refuses_a_value_outside_its_domain(call, bad):
    with pytest.raises(ValueError):
        call(bad)


# =============================================================================
# 2. the vapour pressure
# =============================================================================

def _state(request, phase, values=None):
    values = values or {FluidProperty.DENSITY: 1.0}
    return Solution(status=Status.OK, value=FluidState(
        fluid=request.fluid, temperature=request.temperature, pressure=request.pressure, phase=phase,
        provenance=FluidPropertyProvenance("stub", "Stub fluid", library_version="1"), values=values,
        statuses={q: PropertyStatus.AVAILABLE if q in values else PropertyStatus.NOT_REQUESTED
                  for q in FluidProperty}))


class Saturating:
    """A gas below p_sat(T) = 1 bar × exp(10 (1 − 100/T)), a liquid above it; no gas from ``critical`` up."""

    def __init__(self, critical=150.0, above=FluidPhase.LIQUID):
        self.critical, self.above, self.calls = critical, above, 0

    @staticmethod
    def saturation(t):
        return BAR * math.exp(10.0 * (1.0 - 100.0 / t))

    def evaluate(self, request):
        self.calls += 1
        t, p = request.temperature, request.pressure
        if t >= self.critical:
            return _state(request, FluidPhase.SUPERCRITICAL)
        return _state(request, FluidPhase.GAS if p < self.saturation(t) else self.above)


@pytest.mark.parametrize("temperature", [60.0, 90.0, 100.0, 120.0, 149.0])
def test_the_vapour_pressure_is_where_the_phase_changes(temperature):
    fluid = Saturating()
    found = vapour_pressure(fluid, LH2, temperature, 400.0 * BAR)
    assert found == pytest.approx(Saturating.saturation(temperature), rel=2e-10)
    assert fluid.calls < 140


def test_a_gas_at_the_stated_pressure_has_no_vapour_pressure_to_find():
    with pytest.raises(VapourError, match="is a gas at"):
        vapour_pressure(Saturating(), LH2, 120.0, 0.5 * Saturating.saturation(120.0))


def test_a_fluid_above_its_critical_temperature_is_refused():
    with pytest.raises(VapourError, match="critical temperature"):
        vapour_pressure(Saturating(), LH2, 150.0, 400.0 * BAR)


def test_a_change_to_anything_but_a_liquid_is_refused():
    with pytest.raises(VapourError, match="turns from gas to solid"):
        vapour_pressure(Saturating(above=FluidPhase.SOLID), LH2, 100.0, 400.0 * BAR)


def test_a_state_without_a_phase_keeps_the_providers_words():
    class Silent:
        def evaluate(self, request):
            return Solution(status=Status.NO_SOLUTION, value=None, diagnostics=(
                Diagnostic("NO_DATA", Severity.ERROR, "outside the table"),))

    with pytest.raises(VapourError, match="outside the table"):
        vapour_pressure(Silent(), LH2, 100.0, 10.0 * BAR)
    for bad in ((0.0, BAR), (100.0, 0.0), (math.nan, BAR), (100.0, math.inf)):
        with pytest.raises(ValueError):
            vapour_pressure(Saturating(), LH2, *bad)


@pytest.mark.parametrize("propellant, name, temperature", [
    ("LH2", "ParaHydrogen", 20.0), ("LH2", "ParaHydrogen", 25.0), ("LOX", "Oxygen", 90.0),
    ("LOX", "Oxygen", 120.0), ("LCH4", "Methane", 112.0)])
def test_the_vapour_pressure_agrees_with_the_librarys_saturation_line(propellant, name, temperature):
    coolprop = pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.providers.fluid_properties import coolprop_provider

    fluid = coolant_fluid(propellant)
    assert fluid is not None, propellant
    found = vapour_pressure(coolprop_provider(), fluid, temperature, 60.0 * BAR)
    # the library's phase flag changes up to 1.0e-6 below its own saturation pressure (measured, LIQ-16 §10)
    assert found == pytest.approx(coolprop.PropsSI("P", "T", temperature, "Q", 0, name), rel=3e-6)


# =============================================================================
# 3. the compression
# =============================================================================

class Incompressible:
    """ρ 70, cp 9000: h = cp T + p/ρ, so the isentropic work is Δp/ρ exactly and the losses heat the liquid."""

    RHO, CP = 70.0, 9000.0

    def evaluate(self, request):
        t, p = request.temperature, request.pressure
        return _state(request, FluidPhase.LIQUID, {
            FluidProperty.DENSITY: self.RHO, FluidProperty.SPECIFIC_HEAT_CP: self.CP,
            FluidProperty.SPECIFIC_ENTHALPY: self.CP * t + p / self.RHO})


@pytest.mark.parametrize("stages", [1, 2, 3])
def test_an_incompressible_liquid_by_hand(stages):
    rise, eta = 70.0 * BAR, 0.6
    found = fluid_compression(Incompressible(), LH2, inlet_temperature=21.0, inlet_pressure=3.0 * BAR,
                              discharge_pressure=3.0 * BAR + rise, efficiency=eta, stages=stages)
    ideal = rise / Incompressible.RHO
    assert found.isentropic_work == pytest.approx(ideal, rel=1e-12)
    assert found.specific_work == pytest.approx(ideal / eta, rel=1e-12)
    assert found.discharge_temperature == pytest.approx(21.0 + ideal * (1.0 / eta - 1.0) / Incompressible.CP,
                                                        rel=1e-10)
    assert found.inlet_density == Incompressible.RHO and found.model == "Stub fluid 1"


@pytest.mark.parametrize("propellant, name, temperature, p_in, p_out", [
    ("LH2", "ParaHydrogen", 21.44, 1.875, 36.87), ("LH2", "ParaHydrogen", 26.47, 36.87, 73.59),
    ("LH2", "ParaHydrogen", 22.0, 3.0, 250.0), ("LOX", "Oxygen", 97.06, 2.755, 42.82),
    ("LOX", "Oxygen", 90.0, 4.0, 300.0), ("LCH4", "Methane", 112.0, 3.0, 200.0)])
def test_one_stage_agrees_with_the_librarys_entropy(propellant, name, temperature, p_in, p_out):
    coolprop = pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.providers.fluid_properties import coolprop_provider

    eta = 0.62
    found = fluid_compression(coolprop_provider(), coolant_fluid(propellant), inlet_temperature=temperature,
                              inlet_pressure=p_in * BAR, discharge_pressure=p_out * BAR, efficiency=eta)

    def prop(out, a, x, b, y):
        return coolprop.PropsSI(out, a, x, b, y, name)

    h_in = prop("H", "T", temperature, "P", p_in * BAR)
    ideal = prop("H", "S", prop("S", "T", temperature, "P", p_in * BAR), "P", p_out * BAR) - h_in
    assert found.isentropic_work == pytest.approx(ideal, rel=1e-6)
    assert found.specific_work == pytest.approx(ideal / eta, rel=1e-6)
    assert found.discharge_temperature == pytest.approx(prop("T", "H", h_in + ideal / eta, "P", p_out * BAR),
                                                        rel=1e-6)
    assert found.inlet_density == pytest.approx(prop("D", "T", temperature, "P", p_in * BAR), rel=1e-12)


def test_two_stages_are_two_compressions_in_a_row():
    pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.providers.fluid_properties import coolprop_provider

    provider, eta = coolprop_provider(), 0.6

    def pump(t, p_in, p_out, stages=1, efficiency=eta):
        return fluid_compression(provider, LH2, inlet_temperature=t, inlet_pressure=p_in * BAR,
                                 discharge_pressure=p_out * BAR, efficiency=efficiency, stages=stages)

    first = pump(21.0, 2.0, 61.0)
    second = pump(first.discharge_temperature, 61.0, 120.0)
    both = pump(21.0, 2.0, 120.0, stages=2)
    assert both.isentropic_work == pytest.approx(first.isentropic_work + second.isentropic_work, rel=1e-9)
    assert both.discharge_temperature == pytest.approx(second.discharge_temperature, rel=1e-9)
    # the first stage's losses warm the second stage's liquid, so its head is larger than one stage's
    assert both.isentropic_work > pump(21.0, 2.0, 120.0).isentropic_work * 1.005
    # with no losses there is nothing to warm it, and the split changes nothing
    lossless = (pump(21.0, 2.0, 120.0, 2, 1.0), pump(21.0, 2.0, 120.0, 1, 1.0))
    assert lossless[0].isentropic_work == pytest.approx(lossless[1].isentropic_work, rel=1e-7)


def test_what_cannot_be_pumped_is_refused():
    pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.providers.fluid_properties import coolprop_provider

    with pytest.raises(CompressionError, match="reaches the pump as a gas"):
        fluid_compression(coolprop_provider(), LH2, inlet_temperature=30.0, inlet_pressure=2.0 * BAR,
                          discharge_pressure=50.0 * BAR, efficiency=0.6)
    for change in ({"discharge_pressure": 2.0 * BAR}, {"inlet_pressure": 0.0}, {"efficiency": 0.0},
                   {"efficiency": 1.2}, {"stages": 0}, {"stages": 1.5}, {"stages": True}):
        arguments = dict(inlet_temperature=21.0, inlet_pressure=2.0 * BAR, discharge_pressure=50.0 * BAR,
                         efficiency=0.6) | change
        with pytest.raises(ValueError) as caught:
            fluid_compression(Incompressible(), LH2, **arguments)
        assert not isinstance(caught.value, CompressionError)


def test_a_path_into_two_phases_is_refused():
    class Boiling(Incompressible):
        def evaluate(self, request):
            found = super().evaluate(request)
            if 20.0 * BAR < request.pressure < 30.0 * BAR:
                state = found.value
                return Solution(status=Status.OK, value=FluidState(
                    fluid=state.fluid, temperature=state.temperature, pressure=state.pressure,
                    phase=FluidPhase.TWO_PHASE, provenance=state.provenance, values=state.values,
                    statuses=state.statuses))
            return found

    with pytest.raises(CompressionError, match="no single-phase state"):
        fluid_compression(Boiling(), LH2, inlet_temperature=21.0, inlet_pressure=2.0 * BAR,
                          discharge_pressure=50.0 * BAR, efficiency=0.6)


def test_a_state_without_data_is_refused_with_the_providers_words():
    class Gap(Incompressible):
        def evaluate(self, request):
            if request.pressure > 30.0 * BAR:
                return Solution(status=Status.NO_SOLUTION, value=None, diagnostics=(
                    Diagnostic("NO_DATA", Severity.ERROR, "outside the table"),))
            return super().evaluate(request)

    with pytest.raises(CompressionError, match="outside the table"):
        fluid_compression(Gap(), LH2, inlet_temperature=21.0, inlet_pressure=2.0 * BAR,
                          discharge_pressure=50.0 * BAR, efficiency=0.6)
