"""LIQ-10: expander and staged-combustion rows of the concept ledger
(``LIQ10_CLOSED_CYCLES.md`` §8).

The chain is the LIQ-7 test chain (O2/CH4, 1 MN, 100 bar) with the stub
provider, whose gas is a test number and not a CEA value, and for the expander
an ideal-gas coolant model. Expected values are worked here from the upstream
records with the design document's formulas.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import fluid_property_provider as fluids
from rocketforge.application.analysis.engine_power_service import field_display
from rocketforge.application.analysis.thermochemistry_provider import availability
from rocketforge.core.result import Solution, Status
from rocketforge.engine.concept import (
    CLOSED_CYCLE_ROWS,
    ConceptInputs,
    ConceptRecord,
    RowState,
)
from rocketforge.engine.concept_motor import read_concept
from rocketforge.engine.contour import ContourInputs
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.cooling_channel import ChannelInputs, ChannelRoute
from rocketforge.engine.envelope import EnvelopeInputs, NozzleShape
from rocketforge.engine.injector import LossMode
from rocketforge.engine.power import CYCLE_FIELDS, POWER_FIELDS, PowerInputs
from rocketforge.engine.requirement import CyclePreference, FeedArchitecture, RequirementFormatError
from rocketforge.physics.fluids import (
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)

BAR = 1.0e5
S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
EXPANDER, STAGED, FULL = (CyclePreference.EXPANDER, CyclePreference.STAGED_COMBUSTION,
                          CyclePreference.FULL_FLOW_STAGED_COMBUSTION)
PUMPS = PowerInputs(
    oxidiser_inlet_pressure=4 * BAR, fuel_inlet_pressure=3 * BAR, oxidiser_pump_efficiency=0.75,
    fuel_pump_efficiency=0.70, mechanical_efficiency=0.98, turbine_efficiency=0.72,
    temperature_limit=1000.0)
#: fuel-rich: the stub gives 3035 K and cp 2003.5 at O/F 0.35
RICH = replace(PUMPS, drive_mixture_ratio=0.35, preburner_share=0.8, preburner_drop=0.15)
TWO = replace(PUMPS, drive_mixture_ratio=0.35, oxidiser_mixture_ratio=10.0, preburner_drop=0.15,
              oxidiser_turbine_efficiency=0.68)
COOLING = CoolingInputs(
    wall_temperature=800.0, throat_curvature=1.5, cooled_area_ratio=6.0,
    diverging_half_angle=math.radians(15.0), coolant="fuel", coolant_share=1.0,
    inlet_temperature=120.0, inlet_pressure=220 * BAR, temperature_limit=900.0,
    coolant_cp=3500.0)
JACKET = 12 * BAR
requires_real = pytest.mark.skipif(
    not (availability().usable and fluids.availability().is_usable),
    reason="NASA CEA or CoolProp is not installed")


def chain(cycle, **branches):
    requirement = replace(concept_tests.BASE, feed=FeedArchitecture.PUMP_FED, cycle=cycle)
    return concept_tests.chain(requirement, with_feed=False, **branches)


def with_jacket(branch):
    return replace(branch, loss_modes={**branch.loss_modes, "cooling_jacket_loss": LossMode.STATED},
                   loss_values={**branch.loss_values, "cooling_jacket_loss": JACKET})


@pytest.fixture()
def staged(stub_gateway):
    return chain(STAGED)


@pytest.fixture()
def full_flow(stub_gateway):
    return chain(FULL)


class IdealCoolant:
    """p = ρ R T with cp 3500 and R 2500 J/(kg K): test numbers, so a 1 MN engine closes."""

    def evaluate(self, request):
        t, p = request.temperature, request.pressure
        values = {FluidProperty.SPECIFIC_ENTHALPY: 3500.0 * t,
                  FluidProperty.DENSITY: p / (2500.0 * t),
                  FluidProperty.SPECIFIC_HEAT_CP: 3500.0}
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=p, phase=FluidPhase.GAS,
            provenance=FluidPropertyProvenance("ideal", "Ideal coolant", library_version="1"),
            values=values, statuses={q: PropertyStatus.AVAILABLE if q in values
                                     else PropertyStatus.NOT_REQUESTED for q in FluidProperty}))


@pytest.fixture()
def ideal_coolant(monkeypatch):
    there = fluids.FluidProviderAvailability(installed=True, label="Ideal coolant",
                                             library_version="1", backend="", detail="")
    monkeypatch.setattr(fluids, "availability", lambda: there)
    monkeypatch.setattr(fluids, "property_provider", lambda: IdealCoolant())


@pytest.fixture()
def expander(stub_gateway, ideal_coolant):
    return chain(EXPANDER, fuel=with_jacket(concept_tests.FUEL))


def recorded(c, power, cooling=CoolingInputs(), **inputs) -> ConceptRecord:
    return concept_tests.record(c, ConceptInputs(power=power, cooling=cooling, **inputs))


def row(r: ConceptRecord, key: str):
    return r.row(f"cycle.{key}")


def value(r: ConceptRecord, key: str) -> float:
    assert row(r, key).known, (key, row(r, key).reason)
    return row(r, key).value


def liq6(c, name: str) -> dict:
    return getattr(c.injector, name).quantities


def losses(c, name: str) -> float:
    return liq6(c, name)["required_pressure"] - 100 * BAR - liq6(c, name)["pressure_drop"]


# ===========================================================================
# staged combustion, by hand
# ===========================================================================

@pytest.mark.parametrize("ratio, drive, minor", [
    (0.35, "fuel", "oxidiser"), (10.0, "oxidiser", "fuel")])
def test_a_staged_balance_by_hand(staged, stub_gas_constant, ratio, drive, minor):
    r = recorded(staged, replace(RICH, drive_mixture_ratio=ratio))
    flows = {b: staged.sizing.quantities[f"{b}_mass_flow"] for b in ("oxidiser", "fuel")}
    rho = {"oxidiser": 1141.0, "fuel": 422.6}
    eta = {"oxidiser": 0.75, "fuel": 0.70}
    suction = {"oxidiser": 4 * BAR, "fuel": 3 * BAR}
    cp = 2000.0 + 10.0 * ratio
    gamma = cp / (cp - stub_gas_constant)
    rich = 0.8 * flows[drive]
    kick_flow = ratio * rich if minor == "oxidiser" else rich / ratio
    p_pb, p_out = value(r, "drive_pressure"), 100 * BAR + liq6(staged, drive)["pressure_drop"]
    assert p_pb > p_out

    # what each pump must reach, at the preburner pressure the record gives
    discharge = {drive: losses(staged, drive) + 1.15 * p_pb,
                 minor: liq6(staged, minor)["required_pressure"]}
    kick_rise = losses(staged, minor) + 1.15 * p_pb - discharge[minor]
    power = {b: flows[b] * (discharge[b] - suction[b]) / (rho[b] * eta[b]) for b in flows}
    kick = kick_flow * kick_rise / (rho[minor] * eta[minor])
    # each stream brings the work of the pumps it passed (LIQ-13 §3.3). The gas is the one at the
    # loop's last pressure but one, which is within 0.1 %
    gain = (rich * power[drive] / flows[drive] + kick_flow * power[minor] / flows[minor] + kick) / (
        rich + kick_flow)
    t = value(r, "turbine_gas_temperature")
    assert gain > 1.0e4 and t - (3000.0 + 100.0 * ratio) == pytest.approx(gain / cp, rel=2e-3)
    brought = (t - 3000.0 - 100.0 * ratio) * cp / 1e3
    assert f"{brought:,.4g} kJ/kg of pump work" in row(r, "turbine_gas_temperature").note
    work = 0.72 * cp * t * (1.0 - (p_out / p_pb) ** ((gamma - 1.0) / gamma))
    turbine = (rich + kick_flow) * work
    assert 0.98 * turbine == pytest.approx(sum(power.values()) + kick, rel=1e-9)     # it closes

    engine = sum(flows.values())
    expected = {
        **{f"pump_discharge_pressure.{b}": p for b, p in discharge.items()},
        **{f"pump_pressure_rise.{b}": discharge[b] - suction[b] for b in flows},
        **{f"pump_head.{b}": (discharge[b] - suction[b]) / (rho[b] * 9.80665) for b in flows},
        **{f"pump_flow.{b}": flows[b] for b in flows},
        **{f"pump_power.{b}": power[b] for b in flows},
        f"kick_pump_flow.{minor}": kick_flow, f"kick_pump_rise.{minor}": kick_rise,
        f"kick_pump_power.{minor}": kick, "turbine_gas_temperature": t, "turbine_gas_cp": cp,
        "turbine_gas_gamma": gamma, "turbine_pressure_ratio": p_pb / p_out,
        "turbine_exit_pressure": p_out, "turbine_exit_temperature": t - work / cp,
        "turbine_power": turbine, "turbine_flow": rich + kick_flow,
        "turbine_flow_share": (rich + kick_flow) / engine, "engine_flow": engine}
    for key, want in expected.items():
        assert value(r, key) == pytest.approx(want, rel=1e-9), key
        assert row(r, key).state is C, key
    for key in ("kick_pump_flow", "kick_pump_rise", "kick_pump_power"):
        assert row(r, f"{key}.{drive}").state is NA, key
    for key, want in {"drive_mixture_ratio": ratio, "preburner_share": 0.8, "preburner_drop": 0.15,
                      "turbine_efficiency": 0.72, "mechanical_efficiency": 0.98,
                      "turbine_temperature_limit": 1000.0, "pump_inlet_pressure.fuel": 3 * BAR,
                      "pump_efficiency.oxidiser": 0.75}.items():
        assert value(r, key) == want and row(r, key).state is S, key
    assert row(r, "dumped_exhaust_penalty").state is NA


def test_the_gas_is_solved_at_the_preburner_pressure_it_gives(staged, stub_gateway):
    calls = len(stub_gateway.calls)
    r = recorded(staged, RICH)
    made = stub_gateway.calls[calls:]
    assert 2 <= len(made) <= 4 and {m.of_mass for m in made} == {0.35}
    assert made[-1].chamber_pressure == pytest.approx(value(r, "drive_pressure"), rel=1e-3)
    point = staged.sizing.definition.point
    assert made[-1].fuel.temperature == point.fuel_temperature
    assert made[-1].oxidiser.temperature == point.oxidiser_temperature


def test_a_gas_that_changes_with_pressure_is_repeated_until_it_agrees(staged, monkeypatch):
    from rocketforge.application.analysis import engine_closed_cycle_service as closed
    from rocketforge.application.analysis.engine_power_service import DriveGas
    asked = []

    def gas(_basis, _ratio, pressure, *_rest):
        asked.append(pressure)
        return DriveGas(C, 900.0 + pressure / BAR, 3000.0, 1.2, 0.0, source="made so")

    monkeypatch.setattr(closed, "equilibrium_gas", gas)
    r = recorded(staged, RICH)
    assert value(r, "turbine_gas_temperature") == pytest.approx(
        900.0 + value(r, "drive_pressure") / BAR, rel=1e-3)
    assert len(asked) >= 3 and asked[0] == value(r, "turbine_exit_pressure")


def test_a_stated_gas_needs_no_provider_call(staged, stub_gateway):
    calls = len(stub_gateway.calls)
    r = recorded(staged, replace(RICH, gas_temperature=900.0, gas_cp=3700.0, gas_gamma=1.15))
    assert len(stub_gateway.calls) == calls
    assert value(r, "turbine_gas_temperature") == 900.0
    assert row(r, "turbine_gas_cp").state is S and row(r, "turbine_gas_condensed").state is NA
    assert value(r, "turbine_pressure_ratio") > 1.0
    assert r.provenance["LIQ-10 preburner gas"] == "stated by the designer"


def test_a_loop_without_a_solution_says_so_and_still_shows_its_gas(staged):
    cold = replace(RICH, gas_temperature=120.0, gas_cp=1500.0, gas_gamma=1.3)
    r = recorded(staged, cold)
    assert row(r, "drive_pressure").state is U
    assert "no turbine pressure ratio closes the loop" in row(r, "drive_pressure").reason
    assert value(r, "turbine_gas_temperature") == 120.0 and value(r, "turbine_flow") > 0.0
    for key in ("turbine_pressure_ratio", "turbine_power", "turbine_exit_temperature",
                "pump_power.fuel", "kick_pump_power.oxidiser"):
        assert "preburner-pressure row says why" in row(r, key).reason, key
    assert value(r, "pump_power.oxidiser") > 0.0      # its discharge is LIQ-6's, not the loop's


def test_a_preburner_at_the_chamber_ratio_has_no_rich_side(staged):
    ratio = (staged.sizing.quantities["oxidiser_mass_flow"]
             / staged.sizing.quantities["fuel_mass_flow"])
    r = recorded(staged, replace(RICH, drive_mixture_ratio=ratio))
    for key in ("drive_pressure", "turbine_flow", "turbine_exit_pressure", "kick_pump_flow.fuel",
                "pump_discharge_pressure.oxidiser"):
        assert "neither side is rich" in row(r, key).reason, key


# ===========================================================================
# full flow, by hand
# ===========================================================================

def test_a_full_flow_balance_by_hand(full_flow, stub_gas_constant):
    r = recorded(full_flow, TWO)
    m_ox = full_flow.sizing.quantities["oxidiser_mass_flow"]
    m_f = full_flow.sizing.quantities["fuel_mass_flow"]
    fuel = (m_f - m_ox / 10.0) / (1.0 - 0.35 / 10.0)
    flows = {"fuel": 1.35 * fuel, "oxidiser": (m_ox - 0.35 * fuel) * (1.0 + 1.0 / 10.0)}
    assert sum(flows.values()) == pytest.approx(m_ox + m_f, rel=1e-12)
    p = {b: value(r, f"drive_pressure.{b}") for b in flows}
    top = max(p.values())
    assert p["fuel"] != p["oxidiser"]
    for b, ratio, whole, rho, eta, eta_t, suction in (
            ("fuel", 0.35, m_f, 422.6, 0.70, 0.72, 3 * BAR),
            ("oxidiser", 10.0, m_ox, 1141.0, 0.75, 0.68, 4 * BAR)):
        cp = 2000.0 + 10.0 * ratio
        gamma = cp / (cp - stub_gas_constant)
        # the pump work both streams bring, at the pressure both pumps reach (LIQ-13 §3.3)
        lift = {n: (losses(full_flow, n) + 1.15 * top - s) / (d * e) for n, s, d, e in (
            ("fuel", 3 * BAR, 422.6, 0.70), ("oxidiser", 4 * BAR, 1141.0, 0.75))}
        gain = (ratio * lift["oxidiser"] + lift["fuel"]) / (1.0 + ratio)
        t = value(r, f"turbine_gas_temperature.{b}")
        assert t - (3000.0 + 100.0 * ratio) == pytest.approx(gain / cp, rel=2e-3), b
        p_out = 100 * BAR + liq6(full_flow, b)["pressure_drop"]
        discharge = losses(full_flow, b) + 1.15 * top           # the higher of the two
        pump = whole * (discharge - suction) / (rho * eta)
        work = eta_t * cp * t * (1.0 - (p_out / p[b]) ** ((gamma - 1.0) / gamma))
        assert 0.98 * flows[b] * work == pytest.approx(pump, rel=1e-9), b
        for key, want in {"pump_discharge_pressure": discharge, "pump_power": pump,
                          "pump_flow": whole, "turbine_power": flows[b] * work,
                          "turbine_flow": flows[b], "turbine_gas_temperature": t,
                          "turbine_exit_pressure": p_out, "turbine_pressure_ratio": p[b] / p_out,
                          "turbine_exit_temperature": t - work / cp}.items():
            assert value(r, f"{key}.{b}") == pytest.approx(want, rel=1e-9), (key, b)
        assert value(r, f"drive_mixture_ratio.{b}") == ratio
        assert value(r, f"turbine_efficiency.{b}") == eta_t
    assert value(r, "turbine_flow_share.fuel") + value(r, "turbine_flow_share.oxidiser") == \
        pytest.approx(1.0, rel=1e-12)
    assert set(r.provenance) >= {"LIQ-10 fuel-rich preburner gas",
                                 "LIQ-10 oxidiser-rich preburner gas"}


def test_full_flow_ratios_on_the_wrong_sides_are_refused(full_flow):
    r = recorded(full_flow, replace(TWO, drive_mixture_ratio=5.0))
    assert "must lie between" in row(r, "drive_pressure.fuel").reason
    assert "must lie between" in row(r, "turbine_flow.oxidiser").reason


# ===========================================================================
# the closed expander, by hand
# ===========================================================================

def test_an_expander_balance_by_hand(expander, stub_gateway):
    r = recorded(expander, PUMPS, COOLING)
    cooling = {x.key: x.value for x in r.rows_of("cooling")}
    m_ox = expander.sizing.quantities["oxidiser_mass_flow"]
    m_f = expander.sizing.quantities["fuel_mass_flow"]
    p_in, t_in = 208 * BAR, cooling["coolant_outlet_temperature"]
    p_out = 100 * BAR + liq6(expander, "fuel")["pressure_drop"]
    work = 0.72 * 3500.0 * t_in * (1.0 - (p_out / p_in) ** (2500.0 / 3500.0))
    # the fuel pump reaches the jacket inlet plus the fuel losses other than the jacket
    fuel_discharge = 220 * BAR + losses(expander, "fuel") - JACKET
    fuel = m_f * (fuel_discharge - 3 * BAR) / (422.6 * 0.70)
    ox = m_ox * (liq6(expander, "oxidiser")["required_pressure"] - 4 * BAR) / (1141.0 * 0.75)
    flow = (ox + fuel) / (0.98 * work)
    assert 0.0 < flow < m_f
    for key, want in {
            "turbine_inlet_pressure": p_in, "turbine_gas_temperature": t_in,
            "turbine_exit_pressure": p_out, "turbine_pressure_ratio": p_in / p_out,
            "turbine_exit_temperature": t_in - work / 3500.0, "turbine_flow": flow,
            "turbine_power": flow * work, "turbine_bypass": 1.0 - flow / m_f,
            "turbine_flow_share": flow / (m_ox + m_f), "engine_flow": m_ox + m_f,
            "pump_discharge_pressure.fuel": fuel_discharge, "pump_power.fuel": fuel,
            "pump_power.oxidiser": ox}.items():
        assert value(r, key) == pytest.approx(want, rel=1e-7), key
        assert row(r, key).state is C, key
    assert r.provenance["LIQ-10 turbine expansion"] == "Ideal coolant 1, real gas"
    assert "bleed expander" in row(r, "dumped_exhaust_penalty").reason
    calls = len(stub_gateway.calls)
    recorded(expander, PUMPS, COOLING)
    assert len(stub_gateway.calls) == calls                # an expander burns nothing new


def test_a_cooling_channel_changes_the_turbine_and_not_the_pump(expander):
    """LIQ-15 §6: the pump still reaches the jacket inlet; only LIQ-6's own jacket term is taken off."""
    shape = EnvelopeInputs(shape=NozzleShape.CONICAL, nozzle_half_angle=math.radians(15.0))
    channel = ChannelInputs(
        route=ChannelRoute.FROM_NOZZLE, channels=120.0, rib=1.0e-3, chamber_depth=4.0e-3,
        throat_depth=2.5e-3, end_depth=5.0e-3, wall_thickness=0.8e-3, wall_conductivity=320.0,
        roughness=2.0e-6, coolant_density=420.0, coolant_viscosity=1.1e-4, coolant_conductivity=0.18)
    r = recorded(expander, PUMPS, COOLING, envelope=shape, channel=channel,
                 contour=ContourInputs(upstream_radius=1.5, downstream_radius=0.4))
    loss = r.row("channel.pressure_loss").value
    assert loss > 2.0 * JACKET                             # or the two terms could not be told apart
    assert value(r, "turbine_inlet_pressure") == pytest.approx(220 * BAR - loss, rel=1e-12)
    assert value(r, "pump_discharge_pressure.fuel") == pytest.approx(
        220 * BAR + losses(expander, "fuel") - JACKET, rel=1e-12)
    assert value(r, "turbine_gas_temperature") == r.row("cooling.coolant_outlet_temperature").value


def test_the_oxidiser_may_drive_the_expander(stub_gateway, ideal_coolant):
    c = chain(EXPANDER, ox=with_jacket(concept_tests.OX))
    r = recorded(c, PUMPS, replace(COOLING, coolant="oxidiser"))
    assert value(r, "turbine_exit_pressure") == 100 * BAR + liq6(c, "oxidiser")["pressure_drop"]
    assert value(r, "pump_discharge_pressure.fuel") == liq6(c, "fuel")["required_pressure"]
    assert value(r, "pump_discharge_pressure.oxidiser") == pytest.approx(
        220 * BAR + losses(c, "oxidiser") - JACKET)


def test_an_expander_that_cannot_close_says_how_much_is_missing(expander):
    short = recorded(expander, PUMPS, replace(COOLING, inlet_pressure=130 * BAR))
    assert "does not close at this coolant inlet pressure" in row(short, "turbine_flow").reason
    for key in ("turbine_power", "turbine_bypass", "turbine_flow_share"):
        assert "turbine-flow row says why" in row(short, key).reason
    assert value(short, "turbine_pressure_ratio") > 1.0
    none = recorded(expander, PUMPS, replace(COOLING, inlet_pressure=125 * BAR))
    assert "no pressure is left for a turbine" in row(none, "turbine_pressure_ratio").reason
    assert "no pressure is left for a turbine" in row(none, "turbine_flow").reason
    assert row(none, "turbine_exit_temperature").state is U


def test_an_expander_without_its_coolant_gives_that_one_reason(expander):
    r = recorded(expander, PUMPS)
    for key in ("pump_power.fuel", "pump_power.oxidiser", "turbine_exit_pressure",
                "turbine_pressure_ratio", "turbine_exit_temperature", "turbine_flow"):
        assert row(r, key).reason == "coolant not stated in the cooling inputs", key
    partial = recorded(expander, PUMPS, replace(COOLING, wall_temperature=None))
    assert "no coolant outlet temperature from LIQ-9" in row(partial, "turbine_flow").reason
    assert value(partial, "turbine_pressure_ratio") > 1.0
    share = recorded(expander, PUMPS, replace(COOLING, coolant_share=None))
    assert "no coolant flow from LIQ-9" in row(share, "turbine_flow").reason


def test_an_expander_needs_the_coolants_fluid_model(expander, monkeypatch):
    from rocketforge.application.analysis import engine_closed_cycle_service as closed

    absent = fluids.FluidProviderAvailability(installed=False, label="x", library_version="",
                                              backend="", detail="Install it.")
    with monkeypatch.context() as patch:
        patch.setattr(fluids, "availability", lambda: absent)
        r = recorded(expander, PUMPS, COOLING)
        assert "no fluid model is installed. Install it." in row(r, "turbine_flow").reason
    monkeypatch.setattr(closed, "coolant_fluid", lambda _propellant: None)
    r = recorded(expander, PUMPS, COOLING)
    assert "its expansion is not known" in row(r, "turbine_exit_temperature").reason


# ===========================================================================
# missing inputs, and what each cycle reads
# ===========================================================================

CASES = {EXPANDER: PUMPS, STAGED: RICH, FULL: TWO}
ANSWER = {EXPANDER: "turbine_flow", STAGED: "drive_pressure", FULL: "drive_pressure.fuel"}
OPTIONAL = {"temperature_limit", "gas_temperature", "gas_cp", "gas_gamma"}


def case(cycle):
    return chain(cycle, fuel=with_jacket(concept_tests.FUEL)) if cycle is EXPANDER else chain(cycle)


@pytest.mark.parametrize("cycle, field", [
    (cycle, field) for cycle in CASES for field, *_ in POWER_FIELDS
    if field in CYCLE_FIELDS[cycle] - OPTIONAL])
def test_each_missing_input_opens_the_answer_and_is_named(stub_gateway, ideal_coolant, cycle,
                                                          field):
    c = case(cycle)
    assert row(recorded(c, CASES[cycle], COOLING), ANSWER[cycle]).known
    r = recorded(c, replace(CASES[cycle], **{field: None}), COOLING)
    answer = row(r, ANSWER[cycle])
    assert answer.state is U and answer.value is None and "not stated" in answer.reason
    own = [x for x in r.rows_of("cycle") if x.reason == "not stated"]
    assert len(own) == 1 and own[0].source == "LIQ-10"
    assert not any(x.value == 0.0 for x in r.rows_of("cycle") if x.key != "turbine_gas_condensed")


@pytest.mark.parametrize("cycle", CASES)
def test_nothing_stated_opens_every_row_but_the_chambers_flows(stub_gateway, cycle):
    c = case(cycle)
    calls = len(stub_gateway.calls)
    r = recorded(c, PowerInputs())
    assert len(stub_gateway.calls) == calls
    known = {x.key for x in r.rows_of("cycle") if x.known}
    assert known <= {"pump_flow", "engine_flow", "turbine_exit_pressure"}
    assert all(x.reason for x in r.rows_of("cycle") if not x.known)
    table = [k for k, _l, _u, branched in CLOSED_CYCLE_ROWS[cycle]
             for _ in range(2 if branched else 1)]
    assert [x.key for x in r.rows_of("cycle")] == table


@pytest.mark.parametrize("cycle", CASES)
def test_an_inlet_pressure_above_the_discharge_stops_the_balance(stub_gateway, ideal_coolant,
                                                                 cycle):
    r = recorded(case(cycle), replace(CASES[cycle], oxidiser_inlet_pressure=900 * BAR), COOLING)
    assert "not below its discharge" in row(r, ANSWER[cycle]).reason
    assert row(r, "pump_power.oxidiser").state is U
    assert row(r, "turbine_power" + (".fuel" if cycle is FULL else "")).state is U


@pytest.mark.parametrize("cycle", CASES)
def test_an_unresolved_liq6_pressure_keeps_its_reason(stub_gateway, ideal_coolant, cycle):
    ox = replace(concept_tests.OX, loss_modes={**concept_tests.OX.loss_modes,
                                               "valve_loss": LossMode.UNRESOLVED})
    fuel = with_jacket(concept_tests.FUEL) if cycle is EXPANDER else concept_tests.FUEL
    r = recorded(chain(cycle, ox=ox, fuel=fuel), CASES[cycle], COOLING)
    assert "no required upstream pressure from LIQ-6" in row(r, ANSWER[cycle]).reason


def test_each_cycle_shows_and_records_only_its_own_inputs(staged, full_flow):
    everything = replace(TWO, preburner_share=0.8, gas_temperature=900.0, gas_cp=3700.0,
                         gas_gamma=1.15, exhaust_impulse=100.0, turbine_pressure_ratio=16.0,
                         drive_pressure=60 * BAR)
    kept = recorded(full_flow, everything).inputs.power
    assert kept == TWO
    assert recorded(staged, everything).inputs.power == replace(
        RICH, gas_temperature=900.0, gas_cp=3700.0, gas_gamma=1.15)
    known = {name for name, *_ in POWER_FIELDS}
    for cycle, names in CYCLE_FIELDS.items():
        assert names <= known
        assert {key for key, *_ in field_display(cycle)} == names
    assert set().union(*CYCLE_FIELDS.values()) == known
    assert field_display(None) == field_display(CyclePreference.AUTO) == ()
    assert dict(x[:2] for x in field_display(STAGED))["drive_mixture_ratio"] == "Preburner O/F"
    # a field the cycle does not use cannot block or stale it
    basis, issues = concept_tests.resolve(staged)
    r = recorded(staged, RICH)
    odd = ConceptInputs(power=replace(RICH, turbine_pressure_ratio=0.5))
    assert service.stale_reasons(r, basis, issues, odd) == []
    changed = ConceptInputs(power=replace(RICH, preburner_drop=0.2))
    assert service.stale_reasons(r, basis, issues, changed) == [
        "a stated input on this page changed"]


@pytest.mark.parametrize("field, bad", [
    ("preburner_share", 0.0), ("preburner_share", 1.01), ("preburner_drop", 0.0),
    ("preburner_drop", 1.2), ("oxidiser_mixture_ratio", 0.0),
    ("oxidiser_turbine_efficiency", 1.1)])
def test_new_input_domains(field, bad):
    assert [i[:2] for i in replace(TWO, **{field: bad}).issues()] == [
        ("POWER_INPUT_INVALID", field)]


# ===========================================================================
# warnings, the page's lines, the record, the vehicle
# ===========================================================================

def codes(r):
    return [w.code for w in (*service.power_warnings(r), *service.closed_cycle_warnings(r))]


def test_warnings_come_from_the_rows(staged, full_flow):
    assert codes(recorded(staged, RICH)) == ["TURBINE_TEMPERATURE_OVER_LIMIT"]
    r = recorded(full_flow, TWO)
    assert codes(r) == ["TURBINE_TEMPERATURE_OVER_LIMIT"] * 2
    words = [w.message for w in service.power_warnings(r)]
    for word, side in zip(words, ("oxidiser", "fuel"), strict=True):
        at = value(r, f"turbine_gas_temperature.{side}")
        assert word.startswith(f"The {side}-rich drive gas is at {at:,.0f} K")
    open_limit = recorded(full_flow, replace(TWO, temperature_limit=None))
    assert codes(open_limit) == ["TURBINE_LIMIT_NOT_STATED"]
    assert codes(recorded(staged, replace(RICH, temperature_limit=1e4))) == []


def test_condensed_gas_is_named_by_its_side(full_flow, monkeypatch):
    from rocketforge.application.analysis import engine_closed_cycle_service as closed
    from rocketforge.application.analysis.engine_power_service import DriveGas

    monkeypatch.setattr(closed, "equilibrium_gas", lambda _b, ratio, *_rest: DriveGas(
        C, 950.0, 2000.0, 1.25, 0.18 if ratio < 1.0 else 0.0, source="made so"))
    r = recorded(full_flow, TWO)
    assert codes(r) == ["DRIVE_GAS_CONDENSED"]
    assert "18 % of the fuel-rich drive gas" in service.power_warnings(r)[0].message


def test_a_coolant_above_its_pumps_discharge_is_a_warning(stub_gateway):
    c = chain(STAGED, fuel=with_jacket(concept_tests.FUEL))
    fine = recorded(c, replace(RICH, temperature_limit=1e4), replace(COOLING,
                                                                    inlet_pressure=130 * BAR))
    assert codes(fine) == []
    high = recorded(c, replace(RICH, temperature_limit=1e4), replace(COOLING,
                                                                     inlet_pressure=900 * BAR))
    assert codes(high) == ["COOLANT_INLET_ABOVE_DISCHARGE"]


def test_a_gas_generators_pump_is_checked_too(stub_gateway):
    """Its pump delivers LIQ-6's required pressure (LIQ-8 §3.1)."""
    c = chain(CyclePreference.GAS_GENERATOR, fuel=with_jacket(concept_tests.FUEL))
    power = replace(PUMPS, drive_mixture_ratio=0.35, drive_pressure=60 * BAR,
                    turbine_pressure_ratio=16.0, temperature_limit=1e4)
    discharge = liq6(c, "fuel")["required_pressure"]
    for scale, expected in ((0.999, []), (1.001, ["COOLANT_INLET_ABOVE_DISCHARGE"])):
        r = recorded(c, power, replace(COOLING, inlet_pressure=scale * discharge))
        assert codes(r) == expected, scale
    # a loss LIQ-6 does not know leaves the discharge unknown, and its known part is no limit
    partial = with_jacket(replace(concept_tests.FUEL, loss_modes={
        **concept_tests.FUEL.loss_modes, "valve_loss": LossMode.UNRESOLVED}))
    unknown = chain(CyclePreference.GAS_GENERATOR, fuel=partial)
    assert codes(recorded(unknown, power, replace(COOLING, inlet_pressure=900 * BAR))) == []
    # the other branch has its own pump, and a pressure-fed engine has none
    c = chain(CyclePreference.GAS_GENERATOR)
    discharge = liq6(c, "oxidiser")["required_pressure"]
    assert discharge != liq6(c, "fuel")["required_pressure"]
    for scale, expected in ((0.999, []), (1.001, ["COOLANT_INLET_ABOVE_DISCHARGE"])):
        r = recorded(c, power, replace(COOLING, coolant="oxidiser", inlet_pressure=scale * discharge))
        assert codes(r) == expected, scale
    fed = concept_tests.chain(replace(concept_tests.BASE, feed=FeedArchitecture.PRESSURE_FED, cycle=None),
                              with_feed=False, fuel=with_jacket(concept_tests.FUEL))
    assert codes(recorded(fed, PowerInputs(), replace(COOLING, inlet_pressure=900 * BAR))) == []


def outlet_codes(c, power, outlet, **cooling):
    """The jacket-outlet warnings with the coolant leaving at ``outlet`` Pa."""
    r = recorded(c, power, replace(COOLING, inlet_pressure=outlet + JACKET, **cooling))
    return [w.code for w in service.cooling_warnings(r) if w.code.startswith("COOLANT_OUTLET")]


def test_a_coolant_that_burns_in_a_preburner_must_reach_it(stub_gateway):
    """Staged, rich branch: p_pb (1 + phi) and not the main injector's pressure."""
    c = chain(STAGED, fuel=with_jacket(concept_tests.FUEL))
    whole = replace(RICH, preburner_share=1.0)
    feed = 1.15 * value(recorded(c, whole, COOLING), "drive_pressure")
    injector = 115 * BAR
    assert feed > 1.05 * injector
    assert outlet_codes(c, whole, 0.99 * feed) == ["COOLANT_OUTLET_BELOW_PREBURNER"]
    assert outlet_codes(c, whole, 1.01 * feed) == []
    assert outlet_codes(c, whole, 0.99 * injector) == ["COOLANT_OUTLET_BELOW_INJECTOR"]
    # a fifth of the branch passes the preburner by, and a small coolant flow may be that fifth
    feed = 1.15 * value(recorded(c, RICH, COOLING), "drive_pressure")
    assert outlet_codes(c, RICH, 0.99 * feed, coolant_share=0.19) == []
    assert outlet_codes(c, RICH, 0.99 * feed, coolant_share=0.21) == ["COOLANT_OUTLET_BELOW_PREBURNER"]
    # the loop is open: nothing is known of the preburner
    assert outlet_codes(c, replace(whole, turbine_efficiency=None), 0.99 * feed) == []


def test_the_other_branch_of_a_staged_engine_feeds_the_main_injector(stub_gateway):
    c = chain(STAGED, ox=with_jacket(concept_tests.OX))
    injector = 120 * BAR
    for outlet, expected in ((1.01 * injector, []), (0.99 * injector, ["COOLANT_OUTLET_BELOW_INJECTOR"])):
        assert outlet_codes(c, RICH, outlet, coolant="oxidiser") == expected


def test_a_full_flow_coolant_must_reach_the_higher_preburner(stub_gateway):
    c = chain(FULL, fuel=with_jacket(concept_tests.FUEL))
    r = recorded(c, TWO, COOLING)
    burners = [value(r, f"drive_pressure.{b}") for b in ("oxidiser", "fuel")]
    low, high = (1.15 * p for p in sorted(burners))
    assert 0.99 * high > low
    assert outlet_codes(c, TWO, 0.99 * high) == ["COOLANT_OUTLET_BELOW_PREBURNER"]
    assert outlet_codes(c, TWO, 1.01 * high) == []


def test_the_page_always_shows_what_the_numbers_leave_out(staged, expander):
    rows = {x["rowKey"]: x for x in service.ledger_rows(recorded(staged, RICH))}
    assert "kJ/kg of pump work" in rows["cycle.turbine_gas_temperature"]["rowReason"]
    assert "lowest pressure that closes the loop" in rows["cycle.drive_pressure"]["rowReason"]
    assert "arrives as a gas" in rows["cycle.turbine_exit_pressure"]["rowReason"]
    assert rows["cycle.preburner_drop"]["rowValue"] == "15"
    kick = rows["cycle.kick_pump_flow"]
    assert kick["fuelState"] == "Not applicable" and kick["oxState"] == "Computed"
    rows = {x["rowKey"]: x for x in service.ledger_rows(recorded(expander, PUMPS, COOLING))}
    assert "real gas" in rows["cycle.turbine_exit_temperature"]["rowReason"]


@pytest.mark.parametrize("cycle", CASES)
def test_version_four_round_trips_and_its_number_must_match(stub_gateway, ideal_coolant, cycle):
    r = concept_tests.before_liq13(recorded(case(cycle), CASES[cycle], COOLING))
    assert r.schema_version == 4 and {x.source for x in r.rows_of("cycle")} == {"LIQ-10"}
    loaded = ConceptRecord.from_json(r.to_json())
    assert loaded == r and loaded.fingerprint == r.fingerprint
    assert codes(loaded) == codes(r)
    with pytest.raises(RequirementFormatError, match="content is version 4, not 3"):
        ConceptRecord.from_dict({**json.loads(r.to_json()), "version": 3})


def test_the_vehicle_motor_does_not_count_the_turbine_flow_twice(staged):
    """LIQ-10 §7: the turbine flow is inside the chamber flow, known or not."""
    for power in (RICH, PowerInputs()):
        carried = read_concept(json.loads(recorded(staged, power).to_json()))
        assert carried.closed_cycle and carried.drive_flow is None
        assert carried.drive_flow_reason == ""


# ===========================================================================
# NASA CEA and CoolProp through the whole chain
# ===========================================================================

@requires_real
def test_the_cycles_with_the_real_providers(gateway):
    gateway._availability = gateway._provider = None
    r = recorded(chain(STAGED), replace(RICH, drive_mixture_ratio=0.3))
    # order of magnitude only: no engine's value is used here
    assert 700.0 < value(r, "turbine_gas_temperature") < 1100.0
    assert 1.0 < value(r, "turbine_pressure_ratio") < 2.5
    assert value(r, "turbine_gas_condensed") > 0.0 and "DRIVE_GAS_CONDENSED" in codes(r)
    r = recorded(chain(FULL), replace(TWO, drive_mixture_ratio=0.3,
                                              oxidiser_mixture_ratio=60.0))
    assert 600.0 < value(r, "turbine_gas_temperature.oxidiser") < 800.0
    r = recorded(chain(EXPANDER, fuel=with_jacket(concept_tests.FUEL)), PUMPS,
                 replace(COOLING, coolant_cp=None))
    assert "CoolProp" in r.provenance["LIQ-10 turbine expansion"]
    assert value(r, "turbine_exit_temperature") < value(r, "turbine_gas_temperature")
    refused = recorded(chain(STAGED), replace(RICH, drive_mixture_ratio=150.0))
    assert "preburner equilibrium" in row(refused, "drive_pressure").reason
