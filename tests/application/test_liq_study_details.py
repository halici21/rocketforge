"""V2: the sensitivity study's slopes, ends, bars and progress.

Each test covers a fault that no earlier test caught (``V2_TEST_AUDIT.md`` §4).
"""

from __future__ import annotations

import math

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)
import test_engine_package as package_tests  # noqa: E402
import test_engine_power as power_tests  # noqa: E402

from rocketforge.application.analysis import engine_sensitivity_service as sensitivity
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.engine.concept import ConceptInputs
from rocketforge.engine.sensitivity import SETTLED_FLOOR, Slope, edge_offset, settled, slope

BAR = 1.0e5
engine = package_tests.engine


def test_the_study_shows_an_input_and_its_ends_in_the_pages_units(stub_gateway):
    c = concept_tests.chain(power_tests.GG, with_feed=False)
    basis, _ = concept_tests.resolve(c)
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    address, output = "power.fuel_inlet_pressure", "cycle.pump_pressure_rise.fuel"
    found = sensitivity.SensitivityRun(basis, record, {address: 0.5 * BAR}).run()
    line = next(x for x in sensitivity.effect_rows(found, output) if x["inputKey"] == address)
    inlet, rise = power_tests.POWER.fuel_inlet_pressure, record.row(output).value
    assert line["inputUnit"] == "bar" and float(line["inputValue"]) == pytest.approx(inlet / BAR)
    assert float(line["rangeText"]) == pytest.approx(0.5)
    # the rise falls one for one with the inlet pressure
    assert line["outputUnit"] == "bar"
    for key, moved in (("lowText", 0.5), ("highText", -0.5)):
        assert float(line[key].replace(",", "")) == pytest.approx(rise / BAR + moved, abs=0.051), key
    assert line["effectReason"] == ""


def test_a_one_sided_slope_needs_its_three_points():
    def y(k):
        return 7.0 + 3.0 * k + 0.5 * k * k             # y'(0) = 3 per step

    for side in (1, -1):
        known = {0: y(0), side: y(side), 2 * side: y(2 * side)}
        assert slope(known, 1.0) is None and edge_offset([known]) == (4 * side,)
        found = slope({**known, 4 * side: y(4 * side)}, 1.0)
        assert (found.value, found.check, found.side) == (pytest.approx(3.0), pytest.approx(3.0), side)
        assert slope({0: y(0), 2 * side: y(2 * side), 4 * side: y(4 * side)}, 1.0) is None


@pytest.mark.parametrize("known, lost, words", [
    ((), (1, -1, 2, -2), "lost at 1 (at x₀ + h)"), ((1,), (-1, 2, -2), "lost at -1 (at x₀ − h)"),
    ((1, -1), (2, -2), "lost at 2 (at x₀ + 2h)"), ((1, -1, 2), (-2,), "lost at -2 (at x₀ − 2h)"),
    ((1, 2), (4,), "lost at 4 (at x₀ + 4h)"), ((-1, -2), (-4,), "lost at -4 (at x₀ − 4h)"),
    ((), (), "the samples do not make a difference")])
def test_a_row_without_a_slope_names_the_nearest_step_that_lost_it(engine, known, lost, words):
    row = next(x for x in concept_tests.record(engine, ConceptInputs()).rows if x.value)
    entry = sensitivity.StudyInput("power.drive_pressure", "p", "bar", 1.0e5, sensitivity.InputKind.REAL, 6.0e6)
    samples = {**{k: sensitivity._Sample(values={row.id: row.value}) for k in known},
               **{k: sensitivity._Sample(reasons={row.id: f"lost at {k}"}) for k in lost}}
    found = sensitivity._derivatives(entry, (row,), samples)[row.id]
    assert found.derivative is None and found.reason == words


def test_the_ends_of_a_range_are_differenced_in_the_pages_units(stub_gateway):
    c = concept_tests.chain(power_tests.GG, with_feed=False)
    basis, _ = concept_tests.resolve(c)
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    address = "power.fuel_inlet_pressure"
    found = sensitivity.SensitivityRun(basis, record, {address: 0.5 * BAR}).run()
    line = next(x for x in sensitivity.effect_rows(found, "cycle.pump_pressure_rise.fuel") if x["inputKey"] == address)
    # the rise falls by 1 bar when its inlet goes from 0.5 bar below to 0.5 bar above
    for key in ("swingText", "linearText"):
        assert float(line[key]) == pytest.approx(-1.0, abs=1e-3), key


def test_an_input_that_cannot_rise_is_differenced_downward_at_its_own_size(stub_gateway):
    """The further step of a one-sided difference is four steps of the input, not of 1."""
    c = concept_tests.chain(power_tests.GG, with_feed=False)
    basis, _ = concept_tests.resolve(c)
    record = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    stated, asked = power_tests.POWER.drive_pressure, []

    def recorder(b, inputs):
        asked.append(inputs.power.drive_pressure)
        if inputs.power.drive_pressure > stated:
            raise ValueError("no higher")
        return service.record_concept(b, inputs)

    run = sensitivity.SensitivityRun(basis, record, {}, recorder=recorder)
    found = run.run()
    e = found.effect("power.drive_pressure", "cycle.turbine_exit_pressure")
    assert e.side == -1 and e.elasticity == pytest.approx(1.0, rel=1e-8)
    assert min(asked) == pytest.approx(stated * (1.0 - 4.0 * sensitivity.STEP), rel=1e-12)
    assert run.made == run.planned == found.records


def test_one_lost_step_on_either_side_gives_a_one_sided_slope():
    y = {k: math.exp(0.01 * k) for k in (-4, -2, -1, 0, 1, 2, 4)}
    for lost in (-2, -1, 1, 2):
        side = -1 if lost > 0 else 1
        near = {k: v for k, v in y.items() if k in (-2, -1, 0, 1, 2) and k != lost}
        assert edge_offset([near]) == (4 * side,)
        found = slope({**near, 4 * side: y[4 * side]}, 1.0)
        assert found is not None and found.side == side
        assert found.value == pytest.approx(0.01, rel=1e-3) and found.check == pytest.approx(0.01, rel=1e-3)


def test_settled_is_a_share_of_the_elasticity_at_any_size_of_the_input():
    for x in (1.0e-6, 0.1, 10.0, 1.0e7):
        assert settled(Slope(2.0, 2.015, 0), x, 0.0) and not settled(Slope(2.0, 2.025, 0), x, 0.0)
        assert settled(Slope(2.0, 2.025, 0), x, 0.03 * x / SETTLED_FLOOR)


def test_only_an_elasticity_has_a_bar(stub_gateway):
    basis, _ = concept_tests.resolve(concept_tests.chain(power_tests.GG, with_feed=False))
    r = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    found = sensitivity.SensitivityRun(basis, r, {}).run()
    kinds = set()
    for output in ("cycle.pump_power.fuel", "cycle.turbine_exit_pressure"):
        lines = sensitivity.effect_rows(found, output)
        assert max(abs(x["barFraction"]) for x in lines) == 1.0
        for x in lines:
            shown = x["elasticityText"] not in ("—", "0")
            kinds.add(shown)
            assert (x["barFraction"] != 0.0) == shown, x["inputKey"]
    assert kinds == {True, False}


def test_the_planned_number_of_records_is_ahead_of_the_made_one(stub_gateway):
    basis, _ = concept_tests.resolve(concept_tests.chain(power_tests.GG, with_feed=False))
    r = service.record_concept(basis, ConceptInputs(power=power_tests.POWER))
    run = sensitivity.SensitivityRun(basis, r, {})
    whole = sensitivity.planned_records(r, {})
    assert (run.made, run.planned) == (0, whole) and whole > 4
    run.step()
    assert (run.made, run.planned) == (1, whole)
    run.run()
    assert run.made == run.planned >= whole
