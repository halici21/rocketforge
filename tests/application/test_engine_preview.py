"""The what-if preview of a recorded gas generator
(``docs/engineering/design/ENGINE_CONCEPT_ANIMATION.md`` §8 and §9.7)."""

from __future__ import annotations

from dataclasses import replace

import pytest

import test_engine_schematic as drawn  # noqa: E402  (same directory)
from test_engine_schematic import every_record, expander, full_flow, ideal_coolant, staged  # noqa: E402, F401

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_preview_service as preview
from rocketforge.application.analysis import engine_schematic_service as schematic
from rocketforge.application.analysis.engine_animation_controller import BalancePreview
from rocketforge.engine.concept import RowState


@pytest.fixture()
def recorded(stub_gateway):
    def make(**power):
        return drawn.recorded(drawn.FeedArchitecture.PUMP_FED, drawn.CyclePreference.GAS_GENERATOR,
                              drawn.ConceptInputs(power=replace(drawn.GG, **power)))
    return make


def by_hand(r, **changes):
    """LIQ-8 §3.1 to §3.4 from the record's own rows, written here without the model."""
    def v(key):
        return changes.get(key, r.row(key).value)
    cp, gamma = v("cycle.turbine_gas_cp"), v("cycle.turbine_gas_gamma")
    work = (v("cycle.turbine_efficiency") * cp * v("cycle.turbine_gas_temperature")
            * (1.0 - v("cycle.turbine_pressure_ratio") ** (-(gamma - 1.0) / gamma)))
    ratio = v("cycle.drive_mixture_ratio")
    share = {"oxidiser": ratio / (1.0 + ratio), "fuel": 1.0 / (1.0 + ratio)}
    k = {b: v(f"cycle.pump_pressure_rise.{b}") / (v(f"injector.density.{b}")
                                                  * v(f"cycle.pump_efficiency.{b}")) for b in share}
    chamber = {b: v(f"chamber.{b}_mass_flow") for b in share}
    drive = sum(k[b] * chamber[b] for b in share) / (
        v("cycle.mechanical_efficiency") * work - sum(k[b] * share[b] for b in share))
    total = v("chamber.mass_flow")
    return {"cycle.turbine_flow": drive, "cycle.turbine_power": drive * work,
            "cycle.turbine_flow_share": drive / (drive + total),
            "cycle.pump_power.oxidiser": k["oxidiser"] * (chamber["oxidiser"] + share["oxidiser"] * drive),
            "cycle.pump_power.fuel": k["fuel"] * (chamber["fuel"] + share["fuel"] * drive),
            "cycle.turbine_exit_temperature": v("cycle.turbine_gas_temperature") - work / cp,
            "cycle.engine_impulse": (v("chamber.specific_impulse") * total
                                     + v("cycle.exhaust_impulse") * drive) / (total + drive)}


def test_at_the_recorded_values_the_preview_is_the_record(recorded):
    r = recorded()
    result = preview.evaluate_preview(r, {})
    assert len(result.rows) == len(preview.RESULTS) and not result.refusal
    for row in result.rows:
        assert row.preview == row.recorded != "—" and row.change == "", row
        ledger = r.row(row.row_id)
        assert row.recorded.split(" ")[0] == service.display_value(ledger)
    same = {s.key: s.recorded for s in preview.sliders(r)}
    assert preview.evaluate_preview(r, same) == result


@pytest.mark.parametrize("changes", [
    {preview.PRESSURE_RATIO: 25.0}, {preview.TURBINE: 0.55}, {preview.OXIDISER_PUMP: 0.6},
    {preview.FUEL_PUMP: 0.85},
    {preview.PRESSURE_RATIO: 9.0, preview.TURBINE: 0.8, preview.OXIDISER_PUMP: 0.8,
     preview.FUEL_PUMP: 0.55}])
def test_elsewhere_it_is_the_balance_by_hand(recorded, changes):
    r = recorded()
    want = by_hand(r, **changes)
    for row in preview.evaluate_preview(r, changes).rows:
        assert row.preview == preview.shown(r.row(row.row_id), want[row.row_id]), row
        share = 100.0 * (want[row.row_id] / r.row(row.row_id).value - 1.0)
        assert row.change == ("" if abs(share) < 0.005 else f"{share:+.2f} %"), row


def test_a_preview_changes_neither_record_nor_fingerprint(recorded):
    r = recorded()
    before = r.to_json()
    preview.evaluate_preview(r, {preview.TURBINE: 0.5})
    assert r.to_json() == before


def test_the_ranges_stand_round_the_record(recorded):
    for ratio, efficiency in ((16.0, 0.72), (1.5, 0.95)):
        r = recorded(turbine_pressure_ratio=ratio, turbine_efficiency=efficiency)
        for s in preview.sliders(r):
            assert s.low < s.recorded <= s.high, s
            if s.key == preview.PRESSURE_RATIO:
                assert s.low == (8.0 if ratio == 16.0 else 1.25) and s.high == 2 * ratio
            else:
                assert s.low == pytest.approx(0.7 * s.recorded)
                assert s.high == pytest.approx(min(1.0, 1.3 * s.recorded))


def test_a_balance_that_does_not_close_says_so(recorded):
    """A weak expansion: each kilogram of gas gives less than its own pumping costs."""
    r = recorded()
    poor = replace(r, rows=tuple(
        replace(row, value=2.0) if row.id == "cycle.turbine_gas_cp" else row for row in r.rows))
    result = preview.evaluate_preview(poor, {})
    assert result.refusal.startswith("The cycle does not close: ")
    assert all(row.preview == "—" and row.change == "" for row in result.rows)


def test_without_an_exhaust_impulse_there_is_no_engine_impulse(recorded):
    r = recorded(exhaust_impulse=None)
    last = preview.evaluate_preview(r, {preview.TURBINE: 0.5}).rows[-1]
    assert last.row_id == "cycle.engine_impulse"
    assert (last.recorded, last.preview) == ("Unresolved", "—")


def test_who_has_a_preview(every_record, recorded):
    for name, r in every_record.items():
        if schematic.topology(r).cycle != schematic.GAS_GENERATOR:
            assert preview.available(r).startswith("Only a recorded gas-generator"), name
            with pytest.raises(ValueError):
                preview.evaluate_preview(r, {})
        else:
            assert preview.available(r) == "", name
    assert preview.available(None)
    assert "efficiency" in preview.available(recorded(turbine_efficiency=None))
    r = recorded()
    high = replace(r, rows=tuple(
        replace(row, value=r.row("injector.required_pressure.fuel").value)
        if row.id == "cycle.drive_pressure" else row for row in r.rows))
    assert "cannot feed the gas generator" in preview.available(high)
    with pytest.raises(ValueError, match="not a slider"):
        preview.evaluate_preview(r, {"chamber.mass_flow": 1.0})


def test_the_preview_runs_only_between_start_and_end(recorded, monkeypatch):
    calls = []
    real = preview.close_balance
    monkeypatch.setattr(preview, "close_balance", lambda *a: calls.append(1) or real(*a))
    r, held = recorded(), BalancePreview()
    held.follow(r)
    held.change(preview.TURBINE, 0.5)
    assert not held.property("running") and calls == []
    held.start(); held.start()
    assert held.property("running") and len(calls) == 1 and not held.property("moved")
    held.change(preview.TURBINE, 0.5)
    held.change(preview.TURBINE, 0.5)                      # the same again: no call
    held.change("chamber.mass_flow", 0.5)                  # no slider
    assert len(calls) == 2 and held.property("moved")
    held.change(preview.TURBINE, 99.0)                     # held inside the range
    values = {s["sliderKey"]: s["sliderValue"] for s in held.property("sliders").rows()}
    assert values[preview.TURBINE] == pytest.approx(1.3 * 0.72)
    held.reset()
    assert held.property("running") and not held.property("moved") and len(calls) == 4
    held.follow(recorded(turbine_efficiency=0.6))          # another record ends it
    assert not held.property("running") and held.property("rows").rows() == []
    assert len(calls) == 4 and r.row(preview.TURBINE).state is RowState.STATED
