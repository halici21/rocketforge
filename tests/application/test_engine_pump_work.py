"""T2: the real hydrogen pump in the concept ledger's power balance (``T2_REAL_HYDROGEN_PUMP_WORK.md`` §3, §5, §6).

The chains are the LIQ-8 and LIQ-10 test chains, which burn methane, so methane stands in for hydrogen here:
``REAL_HEAD_PROPELLANTS`` is patched, and one test holds the set itself. The stub's liquid has ρ = 415 + p/c², whose
isentropic work is ``c² ln(ρ_d/ρ_s)``; every balance is closed by hand with it, from the record's own rows.
"""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

import test_engine_closed_cycle as closed_tests  # noqa: E402  (same directory)
import test_engine_concept as concept_tests  # noqa: E402
import test_engine_power as power_tests  # noqa: E402

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_pump_work, engine_turbopump_service
from rocketforge.application.analysis import fluid_property_provider as fluids
from rocketforge.core.result import Solution, Status
from rocketforge.engine.concept import ConceptInputs, RowState
from rocketforge.engine.turbopump import TurbopumpInputs
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle import fluid_compression
from rocketforge.physics.fluids import (
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)

U = RowState.UNRESOLVED
G0, BAR, SOUND, INJECTOR = 9.80665, 1.0e5, 900.0, 422.6          # 422.6: the chain's LIQ-6 density
COLD = TurbopumpInputs(fuel_inlet_temperature=100.0)


class Methane:
    """Below 119 K the liquid above; above it closed_tests' ideal coolant. A gas under 1 bar × exp(10 (1 − 112 K/T))."""

    beta = 0.0

    def evaluate(self, request):
        t, p = request.temperature, request.pressure
        if t >= 119.0 and p > 50.0 * BAR:
            return closed_tests.IdealCoolant().evaluate(request)
        rho = 415.0 + p / SOUND ** 2
        values = {FluidProperty.DENSITY: rho - self.beta * (t - 100.0), FluidProperty.SPECIFIC_HEAT_CP: 3500.0,
                  FluidProperty.SPECIFIC_ENTHALPY: 3500.0 * t + SOUND ** 2 * math.log(rho / 415.0)}
        phase = FluidPhase.GAS if p < BAR * math.exp(10.0 * (1.0 - 112.0 / t)) else FluidPhase.LIQUID
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=p, phase=phase,
            provenance=FluidPropertyProvenance("stub", "Stub methane", library_version="1"),
            values=values, statuses={q: PropertyStatus.AVAILABLE if q in values
                                     else PropertyStatus.NOT_REQUESTED for q in FluidProperty}))


def work(rise: float, suction: float) -> float:
    """J/kg, by hand."""
    low = 415.0 + suction / SOUND ** 2
    return SOUND ** 2 * math.log1p(rise / SOUND ** 2 / low)


@pytest.fixture()
def liquid(monkeypatch):
    stub = Methane()
    there = fluids.FluidProviderAvailability(installed=True, label="Stub methane", library_version="1",
                                             backend="", detail="")
    monkeypatch.setattr(fluids, "availability", lambda: there)
    monkeypatch.setattr(fluids, "property_provider", lambda: stub)
    return stub


@pytest.fixture()
def methane(monkeypatch, liquid):
    for module in (engine_pump_work, engine_turbopump_service):
        monkeypatch.setattr(module, "REAL_HEAD_PROPELLANTS", frozenset({"LCH4"}))
    return liquid


#: cycle -> (chain, power inputs, cooling inputs)
def case(cycle: str):
    if cycle == "gas generator":
        return concept_tests.chain(power_tests.GG, with_feed=False), power_tests.POWER, {}
    if cycle == "expander":
        return (closed_tests.chain(closed_tests.EXPANDER, fuel=closed_tests.with_jacket(concept_tests.FUEL)),
                closed_tests.PUMPS, {"cooling": replace(closed_tests.COOLING, coolant_cp=None)})
    if cycle == "full flow":
        return closed_tests.chain(closed_tests.FULL), closed_tests.TWO, {}
    ratio = 10.0 if cycle == "oxidiser-rich" else 0.35
    return closed_tests.chain(closed_tests.STAGED), replace(closed_tests.RICH, drive_mixture_ratio=ratio), {}


CYCLES = ("gas generator", "expander", "fuel-rich", "oxidiser-rich", "full flow")


def recorded(cycle: str, pumps: TurbopumpInputs = COLD, **power):
    chain, inputs, others = case(cycle)
    return concept_tests.record(chain, ConceptInputs(power=replace(inputs, **power), turbopump=pumps, **others))


def cell(r, key: str):
    return r.row(f"cycle.{key}")


def value(r, key: str) -> float:
    assert cell(r, key).known, (key, cell(r, key).reason)
    return cell(r, key).value


def cycle_rows(r):
    return [row for row in r.rows if row.id.startswith("cycle.")]


# =============================================================================
# the rows and the balance
# =============================================================================

def test_only_hydrogen_takes_the_real_head():
    assert engine_pump_work.REAL_HEAD_PROPELLANTS == {"LH2"}


@pytest.mark.parametrize("cycle", CYCLES)
def test_every_cycle_closes_on_the_real_head(stub_gateway, methane, cycle):
    r, before = recorded(cycle), recorded(cycle, TurbopumpInputs())
    rise, flow = value(r, "pump_pressure_rise.fuel"), value(r, "pump_flow.fuel")
    head = work(rise, 3 * BAR)
    assert value(r, "pump_head.fuel") == pytest.approx(head / G0, rel=1e-7)
    power = {"fuel": flow * head / value(r, "pump_efficiency.fuel"),
             "oxidiser": value(r, "pump_flow.oxidiser") * value(r, "pump_pressure_rise.oxidiser")
             / (1141.0 * value(r, "pump_efficiency.oxidiser"))}
    for name, spent in power.items():
        assert value(r, f"pump_power.{name}") == pytest.approx(spent, rel=1e-7)

    if cycle == "full flow":                       # a shaft per branch
        for name, spent in power.items():
            assert 0.98 * value(r, f"turbine_power.{name}") == pytest.approx(spent, rel=1e-6)
    else:
        kick = {"fuel-rich": "oxidiser", "oxidiser-rich": "fuel"}.get(cycle)
        if kick:                                   # the kick pump keeps LIQ-6's density (§2)
            density, efficiency = (1141.0, 0.75) if kick == "oxidiser" else (INJECTOR, 0.70)
            by_hand = value(r, f"kick_pump_flow.{kick}") * value(r, f"kick_pump_rise.{kick}") / (density * efficiency)
            assert value(r, f"kick_pump_power.{kick}") == pytest.approx(by_hand, rel=1e-9)
            power["kick"] = by_hand
        assert 0.98 * value(r, "turbine_power") == pytest.approx(sum(power.values()), rel=1e-6)

    # and what the row says about it
    model = "Stub methane 1"
    dense = f"a constant density gives {rise / (INJECTOR * G0):,.0f} m"
    assert cell(r, "pump_head.fuel").note == (
        f"hydrogen pump, {model}: one compression at the pump's efficiency; {dense}")
    gate = "LIQ-8" if cycle == "gas generator" else "LIQ-10"
    assert r.provenance[f"{gate} fuel pump work"] == f"{model}, real propellant"
    assert not any("pump work" in key for key in before.provenance)
    assert value(before, "pump_head.fuel") == pytest.approx(
        value(before, "pump_pressure_rise.fuel") / (INJECTOR * G0), rel=1e-12)


def test_without_an_inlet_temperature_the_row_says_what_it_assumes(stub_gateway, methane):
    for cycle in CYCLES:
        r = recorded(cycle, TurbopumpInputs(fuel_stages=2.0))
        assert cell(r, "pump_head.fuel").note == engine_pump_work.CONSTANT_DENSITY_NOTE
        assert cell(r, "pump_head.oxidiser").note == ""
        shown = next(line for line in service.ledger_rows(r) if line["rowKey"] == "cycle.pump_head")
        assert "hydrogen pump at a constant density" in shown["rowReason"] and shown["rowNote"] == ""       # not in a tooltip


@pytest.mark.parametrize("cycle", CYCLES)
def test_another_propellant_keeps_its_rows_value_for_value(stub_gateway, liquid, cycle):
    """Methane outside the set, with and without its inlet temperature."""
    assert cycle_rows(recorded(cycle)) == cycle_rows(recorded(cycle, TurbopumpInputs()))


def test_stated_stages_are_compressed_one_after_the_other(stub_gateway, methane):
    methane.beta = 1.5                                         # a liquid that expands on heating
    heads = {}
    for stages in (None, 1.0, 3.0):
        r = recorded("gas generator", replace(COLD, fuel_stages=stages))
        found = fluid_compression(methane, coolant_fluid("LCH4"), inlet_temperature=100.0, inlet_pressure=3 * BAR,
                                  discharge_pressure=3 * BAR + value(r, "pump_pressure_rise.fuel"),
                                  efficiency=0.65, stages=int(stages or 1))
        heads[stages] = value(r, "pump_head.fuel")
        assert heads[stages] == pytest.approx(found.isentropic_work / G0, rel=1e-12)
    assert heads[None] == heads[1.0] < heads[3.0]
    assert "3 stages, each at the stated efficiency" in cell(r, "pump_head.fuel").note
    # LIQ-16's own head is then the same one
    assert r.row("turbopump.head_ratio.fuel").value == pytest.approx(1.0, rel=1e-12)
    assert r.row("turbopump.head_ratio.fuel").note == engine_turbopump_service.REAL_HEAD_NOTE


def test_the_drive_gas_carries_the_real_pump_work(stub_gateway, methane):
    r, before = recorded("gas generator"), recorded("gas generator", TurbopumpInputs())
    spent = {name: value(r, f"pump_power.{name}") / value(r, f"pump_flow.{name}") for name in ("oxidiser", "fuel")}
    gain = (0.35 * spent["oxidiser"] + spent["fuel"]) / 1.35
    assert value(r, "turbine_gas_temperature") == pytest.approx(3035.0 + gain / 2003.5, rel=1e-9)
    assert value(r, "turbine_gas_temperature") != value(before, "turbine_gas_temperature")


# =============================================================================
# what it refuses: never back to the constant density
# =============================================================================

@pytest.mark.parametrize("cycle", CYCLES)
def test_a_gas_at_the_inlet_leaves_the_balance_open(stub_gateway, methane, cycle):
    r = recorded(cycle, replace(COLD, fuel_inlet_temperature=140.0))
    main = "drive_pressure.fuel" if cycle == "full flow" else (
        "drive_pressure" if cycle.endswith("rich") else "turbine_flow")
    assert cell(r, main).state is U and "reaches the pump as a gas" in cell(r, main).reason
    for key in ("pump_head.fuel", "pump_power.fuel"):
        assert cell(r, key).state is U and cell(r, key).value is None and cell(r, key).reason
    if cycle in ("gas generator", "expander", "oxidiser-rich"):          # the discharge is known without the loop
        assert "reaches the pump as a gas" in cell(r, "pump_head.fuel").reason
        assert value(r, "pump_pressure_rise.fuel") > 0.0


@pytest.mark.parametrize("cycle", CYCLES)
def test_without_a_fluid_model_the_reason_is_given(stub_gateway, methane, monkeypatch, cycle):
    gone = fluids.FluidProviderAvailability(installed=False, label="", library_version="", backend="",
                                            detail="CoolProp is missing.")
    monkeypatch.setattr(fluids, "availability", lambda: gone)
    r = recorded(cycle)
    main = "drive_pressure.fuel" if cycle == "full flow" else (
        "drive_pressure" if cycle.endswith("rich") else "turbine_flow")
    assert "CoolProp is missing." in cell(r, main).reason
    assert cell(r, "pump_head.fuel").state is U


@pytest.mark.parametrize("cycle", CYCLES)
def test_a_missing_efficiency_is_named_once(stub_gateway, methane, cycle):
    r = recorded(cycle, fuel_pump_efficiency=None)
    head = cell(r, "pump_head.fuel")
    assert head.state is U
    if cycle in ("gas generator", "expander", "oxidiser-rich"):
        assert head.reason == "pump efficiency not stated"
    main = "drive_pressure.fuel" if cycle == "full flow" else (
        "drive_pressure" if cycle.endswith("rich") else "turbine_flow")
    assert cell(r, main).reason.count("efficiency not stated") == 1


def test_a_missing_inlet_pressure_is_named_once(stub_gateway, methane):
    for cycle in ("gas generator", "expander"):
        assert cell(recorded(cycle, fuel_inlet_pressure=None), "pump_head.fuel").reason == (
            "pump inlet pressure not stated")


def test_repeated_records_reuse_the_curve(stub_gateway, methane, monkeypatch):
    """A sensitivity study repeats most pumps unchanged."""
    recorded("fuel-rich")
    calls = []
    original = Methane.evaluate
    monkeypatch.setattr(Methane, "evaluate", lambda self, q: calls.append(1) or original(self, q))
    recorded("fuel-rich")
    again = len(calls)
    calls.clear()
    recorded("fuel-rich", replace(COLD, fuel_inlet_temperature=101.0))
    assert again < 0.5 * len(calls)
