"""V2: loops, reasons and notes of the cycles, the turbines and the closure.

Each test covers a fault that no earlier test caught (``V2_TEST_AUDIT.md`` §4).
"""

from __future__ import annotations

import types
from dataclasses import replace

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)
import test_engine_closed_cycle as cycles  # noqa: E402
import test_engine_power as power_tests  # noqa: E402
import test_engine_turbopump as pump_tests  # noqa: E402

from rocketforge.application.analysis import engine_closed_cycle_service as closed_cycles
from rocketforge.application.analysis import engine_closure_service as closure
from rocketforge.application.analysis import engine_turbopump_service as pumps
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis.engine_cooling_service import PRESSURE_TOLERANCE, _preburner_feed
from rocketforge.application.analysis.engine_power_service import DriveGas
from rocketforge.engine.concept import ConceptInputs, RowState
from rocketforge.engine.injector import LossMode
from rocketforge.engine.requirement import CyclePreference, FeedArchitecture

U = RowState.UNRESOLVED
staged = cycles.staged
liquids = pump_tests.liquids
ideal_coolant = cycles.ideal_coolant


def with_values(r, **values):
    """The record with other numbers in some rows; ``None`` leaves a row without a value."""
    wanted = {key.replace("__", "."): v for key, v in values.items()}
    assert wanted.keys() <= {x.id for x in r.rows}, wanted.keys() - {x.id for x in r.rows}
    return replace(r, rows=tuple(
        x if x.id not in wanted else
        replace(x, state=U, value=None, note="", reason="not there") if wanted[x.id] is None else
        replace(x, state=RowState.COMPUTED, value=wanted[x.id], reason="") for x in r.rows))


def test_the_preburner_feed_is_the_pressure_the_coolant_is_held_to(stub_gateway):
    """p_pb (1 + phi), and the warning starts a rounding below it, not above it."""
    c = cycles.chain(cycles.STAGED, fuel=cycles.with_jacket(concept_tests.FUEL))
    r = cycles.recorded(c, replace(cycles.RICH, preburner_share=1.0), cycles.COOLING)
    feed = 1.15 * cycles.value(r, "drive_pressure")
    assert _preburner_feed(r, "fuel") == pytest.approx(feed, rel=1e-12)
    assert _preburner_feed(r, None) is None
    for outlet, warned in ((feed, False), (feed * (1.0 - 0.5 * PRESSURE_TOLERANCE), False),
                           (feed * (1.0 - 2.0 * PRESSURE_TOLERANCE), True)):
        found = service.cooling_warnings(with_values(r, cooling__coolant_outlet_pressure=outlet))
        assert ("COOLANT_OUTLET_BELOW_PREBURNER" in [w.code for w in found]) == warned


def test_the_gas_of_an_open_loop_is_marked_as_the_last_one_tried(staged):
    closed = cycles.recorded(staged, cycles.RICH)
    assert "last pressure tried" not in cycles.row(closed, "turbine_gas_temperature").note
    r = cycles.recorded(staged, replace(cycles.RICH, turbine_efficiency=0.05))
    assert cycles.row(r, "drive_pressure").state is cycles.U
    note = cycles.row(r, "turbine_gas_temperature").note
    assert "chemical equilibrium assumed" in note and note.endswith("at the last pressure tried")
    for key in ("turbine_gas_cp", "turbine_gas_gamma"):
        assert "last pressure tried" not in cycles.row(r, key).note


def test_what_the_gas_generator_still_needs_is_listed(stub_gateway):
    c = concept_tests.chain(power_tests.GG, with_feed=False)
    for left_out, words in ((("drive_mixture_ratio",), "O/F"), (("drive_pressure",), "pressure"),
                            (("drive_mixture_ratio", "drive_pressure"), "O/F and pressure")):
        r = concept_tests.record(c, ConceptInputs(power=replace(power_tests.POWER, **dict.fromkeys(left_out))))
        assert r.row("cycle.turbine_gas_temperature").reason == f"gas-generator {words} not stated"


def test_the_side_of_a_turbine_speed_is_named_only_when_there_are_two(stub_gateway, liquids):
    one = pump_tests.recorded(concept_tests.chain(power_tests.GG, with_feed=False),
                              replace(pump_tests.PUMP, turbine_speed=None))
    assert {x.reason for x in one.rows if "turbine speed" in x.reason} == {"turbine speed not stated"}
    pump = replace(pump_tests.PUMP, oxidiser_turbine_speed=None, oxidiser_turbine_diameter=0.2)
    two = cycles.recorded(cycles.chain(cycles.FULL), cycles.TWO, turbopump=pump)
    assert pump_tests.row(two, "gear_ratio", "oxidiser").reason == "oxidiser-side turbine speed not stated"
    assert pump_tests.row(two, "gear_ratio", "fuel").known


def test_the_loop_ends_only_when_the_gas_of_every_turbine_agrees():
    """Shaft 0 is settled after one pass. The gas of shaft 1 still depends on its pressure."""
    from rocketforge.engineering.power_cycle.closed_cycle import Demand, PumpStage

    def gas_at(index, pressures):
        hot = 800.0 if index == 0 else 800.0 * (pressures[1] / 1.0e7) ** 0.4
        return DriveGas(closed_cycles.C, hot, 6000.0, 1.3)

    shafts = tuple((PumpStage(200.0, 1000.0, 0.7, 3.0e5, (Demand(5.0e5, 1.2, i),)),) for i in (0, 1))
    found = closed_cycles._close((60.0, 60.0), (1.0e7, 1.0e7), (0.7, 0.7), shafts, 0.98, gas_at)
    assert found.reason == "" and found.pressures[1] > 1.02e7
    for i, gas in enumerate(found.gases):
        assert gas.temperature == pytest.approx(gas_at(i, found.pressures).temperature,
                                                rel=closed_cycles.PRESSURE_AGREEMENT)


def test_a_preburner_of_an_engine_without_a_jacket_does_not_claim_its_heat(stub_gateway):
    r = cycles.recorded(cycles.chain(cycles.STAGED), cycles.RICH)
    note = cycles.row(r, "turbine_gas_temperature").note
    assert "kJ/kg of pump work" in note and "pump work and jacket heat" not in note


def test_the_open_cycle_rows_name_their_phase_and_the_others_do_not(stub_gateway):
    for feed, cycle, note in ((FeedArchitecture.PUMP_FED, CyclePreference.AUTO, "filled by LIQ-8 or LIQ-10"),
                              (FeedArchitecture.PRESSURE_FED, None, "")):
        requirement = replace(concept_tests.BASE, feed=feed, cycle=cycle)
        r = concept_tests.record(concept_tests.chain(requirement, with_feed=False), ConceptInputs())
        assert {row.note for row in r.rows_of("cycle")} == {note}


def test_a_branch_past_the_preburner_needs_no_preburner_pressure(stub_gateway):
    c = cycles.chain(cycles.STAGED, ox=cycles.with_jacket(concept_tests.OX))
    r = cycles.recorded(c, cycles.RICH, replace(cycles.COOLING, coolant="oxidiser", coolant_share=1.0))
    assert cycles.value(r, "drive_pressure") > 0.0
    assert _preburner_feed(r, "oxidiser") is None and _preburner_feed(r, "fuel") is not None


def test_an_expander_says_which_pressure_its_coolant_pump_lacks(stub_gateway, ideal_coolant):
    good = cycles.case(cycles.EXPANDER)
    open_loss = cycles.with_jacket(replace(concept_tests.FUEL, loss_modes={
        **concept_tests.FUEL.loss_modes, "valve_loss": LossMode.UNRESOLVED}))
    for c, cooling, words in (
            (cycles.chain(cycles.EXPANDER, fuel=open_loss), cycles.COOLING, "no required upstream pressure from LIQ-6"),
            (good, replace(cycles.COOLING, inlet_pressure=None), "coolant inlet pressure")):
        rise = cycles.row(cycles.recorded(c, cycles.PUMPS, cooling), "pump_pressure_rise.fuel")
        assert rise.state is cycles.U and words in rise.reason, rise.reason


def test_the_expansions_are_recorded_while_the_jacket_heat_is_open(stub_gateway):
    c = cycles.chain(CyclePreference.GAS_GENERATOR, fuel=cycles.with_jacket(concept_tests.FUEL))
    r = cycles.recorded(c, power_tests.POWER, replace(cycles.COOLING, wall_temperature=None))
    assert not r.row("closure.injected_cstar").known and r.row("closure.stored_cstar").known
    assert "infinite-area chamber" in r.provenance["LIQ-13 expansions"]


@pytest.mark.parametrize("gamma, contraction, reason", [
    (None, 3.0, "no chamber γ from LIQ-3"), (1.2, None, "no contraction ratio from LIQ-5"), (1.2, 3.0, "")])
def test_the_chambers_pressure_loss_names_the_number_it_lacks(stub_gateway, gamma, contraction, reason):
    basis, _ = concept_tests.resolve(concept_tests.chain())
    point = basis.sizing.definition.point
    stand_in = types.SimpleNamespace(
        sizing=basis.sizing, geometry=types.SimpleNamespace(value=lambda _key: contraction),
        candidate=types.SimpleNamespace(metrics={} if gamma is None else {f"gamma_{point.gamma_basis}": gamma}))
    said = {}
    ledger = types.SimpleNamespace(computed=lambda key, value, why, **_note: said.update({key: (value, why)}))
    closure._pressure_rows(stand_in, ledger)
    value, why = said["combustion_pressure_ratio"]
    assert (value is None) == bool(reason) and (value is not None or why == reason)


@pytest.mark.parametrize("ratio, kind", [
    (0.199, "two-row velocity-compounded"), (0.201, "two-stage pressure-compounded"),
    (0.339, "two-stage pressure-compounded"), (0.341, "reaction"), (0.9, "reaction")])
def test_the_turbine_types_change_where_sp8107_p46_says(ratio, kind):
    assert pumps._velocity_ratio_note(ratio) == f"NASA SP-8107 p. 46 uses a {kind} turbine at this ratio"
