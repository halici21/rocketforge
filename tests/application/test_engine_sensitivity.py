"""LIQ-17: the sensitivity study of a recorded concept (``LIQ17_SENSITIVITY.md`` §8).

The chain is LIQ-8's gas-generator test chain with the stub provider. Every
expected derivative is the closed-form derivative of the LIQ-8 balance, worked
here from rows of the record; none is read through the study.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)
import test_engine_power as power_tests  # noqa: E402

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_sensitivity_service as sensitivity
from rocketforge.engine.concept import ConceptInputs, RowState
from rocketforge.engine.sensitivity import STEP, InputKind
from rocketforge.engine.turbopump import TurbopumpInputs

BAR = 1.0e5
GG_INPUTS = ("power.oxidiser_inlet_pressure", "power.fuel_inlet_pressure",
             "power.oxidiser_pump_efficiency", "power.fuel_pump_efficiency",
             "power.mechanical_efficiency", "power.turbine_efficiency", "power.turbine_pressure_ratio",
             "power.drive_mixture_ratio", "power.drive_pressure", "power.temperature_limit",
             "power.exhaust_impulse")


@pytest.fixture()
def gg(stub_gateway):
    return concept_tests.chain(power_tests.GG, with_feed=False)


def study(c, power=power_tests.POWER, ranges=None, **inputs):
    basis, issues = concept_tests.resolve(c)
    assert basis is not None, issues
    record = service.record_concept(basis, ConceptInputs(power=power, **inputs))
    return record, sensitivity.SensitivityRun(basis, record, ranges or {}).run()


def v(record, key):
    row = record.row(f"cycle.{key}")
    assert row.state is RowState.COMPUTED, (key, row.reason)
    return row.value


def balance_elasticity(record, efficiency):
    """drive = A / (η·w − c), with w the turbine work per kg and c the pump work its own propellant
    takes per kg (LIQ-8 §3): an efficiency η on w has the elasticity −η·w / (η·w − c)."""
    k_ox = v(record, "pump_power.oxidiser") / v(record, "pump_flow.oxidiser")
    k_f = v(record, "pump_power.fuel") / v(record, "pump_flow.fuel")
    c = (0.35 * k_ox + k_f) / 1.35
    work = v(record, "turbine_power") / v(record, "turbine_flow")      # η_t is inside it
    return -efficiency * work / (efficiency * work - c)


# ===========================================================================
# 1. derivatives against the balance worked by hand (§8.2)
# ===========================================================================

def test_the_inputs_are_the_pages_numbers_and_every_one_is_moved(gg):
    record, found = study(gg)
    assert [i.address for i in found.inputs] == list(GG_INPUTS)
    assert all(i.kind is InputKind.REAL for i in found.inputs)
    assert found.complete and found.records == 4 * len(GG_INPUTS)
    rows = {r.id for r in sensitivity.output_choices(record)}
    assert "cycle.turbine_flow" in rows and "cycle.engine_impulse" in rows
    assert not rows & {r.id for r in record.rows if r.state is not RowState.COMPUTED}
    assert not any(r.source in ("LIQ-2", "LIQ-3", "LIQ-4", "LIQ-5", "LIQ-6", "SYS-5")
                   for r in sensitivity.output_choices(record))
    assert {(a, r) for a, r in found.effects} == {(a, r) for a in GG_INPUTS for r in rows}


def test_the_pump_rise_falls_one_for_one_with_its_inlet_pressure(gg):
    record, found = study(gg)
    e = found.effect("power.oxidiser_inlet_pressure", "cycle.pump_pressure_rise.oxidiser")
    assert e.side == 0 and e.reason == ""
    assert e.derivative == pytest.approx(-1.0, rel=1e-8)
    assert e.elasticity == pytest.approx(-4 * BAR / v(record, "pump_pressure_rise.oxidiser"), rel=1e-8)
    # the other branch's pump does not see it
    assert found.effect("power.oxidiser_inlet_pressure", "cycle.pump_pressure_rise.fuel").derivative == 0.0


def test_the_turbine_exit_pressure_follows_the_drive_pressure_over_the_pressure_ratio(gg):
    _record, found = study(gg)
    assert found.effect("power.drive_pressure", "cycle.turbine_exit_pressure").elasticity == \
        pytest.approx(1.0, rel=1e-8)
    assert found.effect("power.turbine_pressure_ratio", "cycle.turbine_exit_pressure").elasticity == \
        pytest.approx(-1.0, rel=1e-5)          # 1/x: the central difference is off by δ²


def test_the_engine_impulse_moves_with_the_exhaust_impulse_by_the_turbine_flow_share(gg):
    record, found = study(gg)
    e = found.effect("power.exhaust_impulse", "cycle.engine_impulse")
    assert e.derivative == pytest.approx(v(record, "turbine_flow_share"), rel=1e-8)
    assert found.effect("power.exhaust_impulse", "cycle.turbine_flow").derivative == 0.0


def test_the_drive_flow_against_the_turbine_and_mechanical_efficiencies(gg):
    record, found = study(gg)
    for address, eta in (("power.turbine_efficiency", 0.55), ("power.mechanical_efficiency", 0.98)):
        e = found.effect(address, "cycle.turbine_flow")
        assert e.side == 0
        # η_t and η_m multiply the same work: both have the balance's elasticity at η_m·η_t.
        # The central difference is off by about δ² times the curvature: 1e-6 here.
        assert e.elasticity == pytest.approx(balance_elasticity(record, 0.98), rel=1e-5), address
    # the check is the same slope at twice the step: within 1 % (§3.4)
    e = found.effect("power.turbine_efficiency", "cycle.turbine_flow")
    assert abs(e.check - e.derivative) <= 0.01 * abs(e.derivative)


def test_at_the_edge_of_its_domain_an_input_is_differenced_on_one_side(gg):
    # η_m = 1 cannot move up: x₀ + h is refused, so the study steps down 1, 2 and 4 times
    record, found = study(gg, replace(power_tests.POWER, mechanical_efficiency=1.0))
    e = found.effect("power.mechanical_efficiency", "cycle.turbine_flow")
    assert e.side == -1 and e.reason == ""
    assert e.elasticity == pytest.approx(balance_elasticity(record, 1.0), rel=1e-5)
    assert found.records == 4 * len(GG_INPUTS) + 1
    # 0.999 + 2h is above 1 as well; 0.99 + 2h is not, and is differenced centrally
    assert study(gg, replace(power_tests.POWER, mechanical_efficiency=0.999))[1].effect(
        "power.mechanical_efficiency", "cycle.turbine_flow").side == -1
    record, interior = study(gg, replace(power_tests.POWER, mechanical_efficiency=0.99))
    near = interior.effect("power.mechanical_efficiency", "cycle.turbine_flow")
    assert near.side == 0
    assert near.elasticity == pytest.approx(balance_elasticity(record, 0.99), rel=1e-5)


# ===========================================================================
# 2. ranges (§4)
# ===========================================================================

def test_a_range_records_both_ends_and_its_swing_is_theirs(gg):
    record, found = study(gg, ranges={"power.turbine_efficiency": 0.05})
    assert found.records == 4 * len(GG_INPUTS) + 2
    e = found.effect("power.turbine_efficiency", "cycle.turbine_flow")
    basis = concept_tests.resolve(gg)[0]
    for end, eta in ((e.low, 0.55 - 0.05), (e.high, 0.55 + 0.05)):
        alone = service.record_concept(basis, ConceptInputs(
            power=replace(power_tests.POWER, turbine_efficiency=eta)))
        assert end == alone.row("cycle.turbine_flow").value
    lines = {line["inputKey"]: line for line in sensitivity.effect_rows(found, "cycle.turbine_flow")}
    line = lines["power.turbine_efficiency"]
    assert line["swingText"] == format(e.high - e.low, "+,.4f")
    assert line["linearText"] == format(2 * 0.05 * e.derivative, "+,.4f")
    assert line["rangeText"] == "0.05"
    assert e.high < v(record, "turbine_flow") < e.low          # a better turbine takes less gas


def test_an_end_outside_the_domain_is_named_and_the_other_end_kept(gg):
    _record, found = study(gg, ranges={"power.turbine_efficiency": 0.5})
    e = found.effect("power.turbine_efficiency", "cycle.turbine_flow")
    assert e.high is None and e.low is not None
    assert e.end_reason.startswith("x₀ + Δ: ") and "turbine efficiency" in e.end_reason
    line = next(x for x in sensitivity.effect_rows(found, "cycle.turbine_flow")
                if x["inputKey"] == "power.turbine_efficiency")
    assert line["highText"] == "—" and line["swingText"] == "—" and line["endReason"] == e.end_reason


def test_a_zero_and_a_whole_number_get_a_range_and_no_derivative(gg):
    pump = TurbopumpInputs(fuel_stages=2.0)
    record, found = study(gg, replace(power_tests.POWER, exhaust_impulse=0.0),
                          ranges={"power.exhaust_impulse": 50.0, "turbopump.fuel_stages": 1.0},
                          turbopump=pump)
    kinds = {i.address: i.kind for i in found.inputs}
    assert kinds["power.exhaust_impulse"] is InputKind.ZERO
    assert kinds["turbopump.fuel_stages"] is InputKind.WHOLE
    assert found.records == 4 * (len(GG_INPUTS) - 1) + 2 + 2
    zero = found.effect("power.exhaust_impulse", "cycle.engine_impulse")
    assert zero.derivative is None and zero.reason == sensitivity.ZERO_REASON
    assert zero.low is None and "exhaust specific impulse" in zero.end_reason    # −50 s is refused
    assert zero.high == pytest.approx(v(record, "engine_impulse") + 50.0 * v(record, "turbine_flow_share"),
                                      rel=1e-12)
    whole = found.effect("turbopump.fuel_stages", "cycle.turbine_flow")
    assert whole.derivative is None and whole.reason == sensitivity.WHOLE_REASON
    assert whole.low == whole.high == v(record, "turbine_flow")     # stages do not enter the balance


def test_a_range_must_belong_to_the_record_and_be_usable(gg):
    basis = concept_tests.resolve(gg)[0]
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    with pytest.raises(ValueError, match="not an input"):
        sensitivity.SensitivityRun(basis, record, {"cooling.inlet_pressure": 1.0})
    with pytest.raises(ValueError, match="finite and above zero"):
        sensitivity.SensitivityRun(basis, record, {"power.drive_pressure": -1.0})
    assert sensitivity.planned_records(record, {"power.drive_pressure": 1.0}) == 4 * len(GG_INPUTS) + 2


# ===========================================================================
# 3. the run and the page's table (§7)
# ===========================================================================

def test_the_study_leaves_the_record_as_it_was(gg):
    basis = concept_tests.resolve(gg)[0]
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    text = record.to_json()
    sensitivity.SensitivityRun(basis, record, {"power.turbine_efficiency": 0.05}).run()
    assert record.to_json() == text


def test_a_cancelled_study_keeps_the_inputs_it_finished(gg):
    basis = concept_tests.resolve(gg)[0]
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    run = sensitivity.SensitivityRun(basis, record, {})
    for _ in range(6):                     # one input and a half
        assert run.step()
    run.cancel()
    assert not run.step() and run.done
    found = run.result()
    assert not found.complete and found.records == 6
    assert {a for a, _r in found.effects} == {"power.oxidiser_inlet_pressure"}
    assert [x["inputKey"] for x in sensitivity.effect_rows(found, "cycle.turbine_flow")] == \
        ["power.oxidiser_inlet_pressure"]


def test_the_table_ranks_swings_then_elasticities_then_the_rest(gg):
    _record, found = study(gg, ranges={"power.drive_mixture_ratio": 0.01, "power.turbine_efficiency": 0.05})
    lines = sensitivity.effect_rows(found, "cycle.turbine_flow")
    swings = [x for x in lines if x["swingText"] != "—"]
    assert [x["inputKey"] for x in lines[:2]] == [x["inputKey"] for x in swings]
    assert abs(float(swings[0]["swingText"].replace(",", ""))) >= \
        abs(float(swings[1]["swingText"].replace(",", "")))
    rest = [abs(found.effect(x["inputKey"], "cycle.turbine_flow").elasticity) for x in lines[2:]
            if found.effect(x["inputKey"], "cycle.turbine_flow").elasticity is not None]
    assert rest == sorted(rest, reverse=True)
    top = max(lines, key=lambda x: abs(x["barFraction"]))
    assert abs(top["barFraction"]) == 1.0
    for x in lines:                        # the bar keeps the elasticity's sign
        e = found.effect(x["inputKey"], "cycle.turbine_flow").elasticity
        if x["barFraction"]:
            assert (x["barFraction"] < 0) == (e < 0)
    assert next(x for x in lines if x["inputKey"] == "power.turbine_efficiency")["barFraction"] < 0
    zero = next(x for x in lines if x["inputKey"] == "power.exhaust_impulse")
    assert zero["elasticityText"] == "0" and zero["barFraction"] == 0.0
    assert sensitivity.effect_rows(found, "cycle.no_such_row") == []


def test_a_row_that_is_zero_keeps_its_derivative(gg):
    # the drive pressure does not reach the stub's drive gas: the exit-pressure rise is linear in it,
    # while the pump-rise rows see none of it. A row at zero, made here by hand, keeps ∂y/∂x.
    _record, found = study(gg)
    e = found.effect("power.drive_pressure", "cycle.turbine_exit_pressure")
    zero = replace(found, effects={**found.effects, ("power.drive_pressure", "cycle.turbine_exit_pressure"):
                                   replace(e, elasticity=None)})
    line = next(x for x in sensitivity.effect_rows(zero, "cycle.turbine_exit_pressure")
                if x["inputKey"] == "power.drive_pressure")
    assert line["elasticityText"] == "—" and line["barFraction"] == 0.0
    assert line["effectReason"] == f"the row is zero here: no elasticity; ∂y/∂x = {e.derivative:.4g} in SI units"


def test_a_row_that_jumps_between_the_steps_is_not_settled(gg):
    # a recorder that puts a 0.1 % kink into one row at x₀ + h only: D(h) and D(2h) then differ by about 50 %
    from types import SimpleNamespace
    basis = concept_tests.resolve(gg)[0]
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    kinked = 0.55 * (1.0 + STEP)

    def recorder(b, inputs):
        found = service.record_concept(b, inputs)
        if abs(inputs.power.turbine_efficiency - kinked) > 1e-12:
            return found
        return SimpleNamespace(rows=[replace(r, value=r.value * 1.001) if r.id == "cycle.turbine_flow" else r
                                     for r in found.rows])
    found = sensitivity.SensitivityRun(basis, record, {}, recorder=recorder).run()
    e = found.effect("power.turbine_efficiency", "cycle.turbine_flow")
    assert e.derivative is None and e.elasticity is None
    assert e.reason.startswith("not settled: elasticity ") and "at twice the step" in e.reason
    line = next(x for x in sensitivity.effect_rows(found, "cycle.turbine_flow")
                if x["inputKey"] == "power.turbine_efficiency")
    assert line["elasticityText"] == "—" and line["effectReason"] == e.reason
    # the other rows of the same records are settled
    assert found.effect("power.turbine_efficiency", "cycle.turbine_power").reason == ""


def test_every_page_number_has_a_label_and_a_unit():
    shown = sensitivity.input_display()
    from rocketforge.engine.contour import CONTOUR_FIELDS
    from rocketforge.engine.cooling import COOLING_FIELDS
    from rocketforge.engine.cooling_channel import CHANNEL_FIELDS
    from rocketforge.engine.envelope import ENVELOPE_FIELDS
    from rocketforge.engine.power import POWER_FIELDS
    from rocketforge.engine.sensitivity import TOP_INPUTS
    from rocketforge.engine.turbopump import TURBOPUMP_FIELDS
    tables = {"power": POWER_FIELDS, "cooling": COOLING_FIELDS, "channel": CHANNEL_FIELDS,
              "envelope": ENVELOPE_FIELDS, "contour": CONTOUR_FIELDS, "turbopump": TURBOPUMP_FIELDS}
    numbers = {f"{block}.{key}" for block, table in tables.items() for key, *_r in table}
    assert set(shown) == numbers | set(TOP_INPUTS)
