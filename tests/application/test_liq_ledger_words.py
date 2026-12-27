"""V2: which rows, units, reasons and warnings the concept ledger shows.

Each test covers a fault that no earlier test caught (``V2_TEST_AUDIT.md`` §4).
"""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

import test_engine_agreement as agreement_tests  # noqa: E402  (same directory)
import test_engine_concept as concept_tests  # noqa: E402
import test_engine_closed_cycle as cycles  # noqa: E402
import test_injector as injector_tests  # noqa: E402
import test_engine_power as power_tests  # noqa: E402
import test_engine_turbopump as pump_tests  # noqa: E402

from rocketforge.application.analysis import engine_agreement_service as agreement
from rocketforge.application.analysis import fluid_property_provider as fluids
from rocketforge.application.analysis import chamber_geometry_service as geometry_service
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import chamber_sizing_service as sizing_service
from rocketforge.application.analysis import injector_service
from rocketforge.engine.chamber_geometry import GEOMETRY_QUANTITIES
from rocketforge.engine.chamber_sizing import SIZING_QUANTITIES
from rocketforge.engine.concept import ConceptInputs, FeedState, RowState
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.requirement import CyclePreference
from rocketforge.evidence.engines import SubjectKind

U = RowState.UNRESOLVED
catalog = concept_tests.catalog
full = concept_tests.full


def with_values(r, **values):
    """The record with other numbers in some rows; ``None`` leaves a row without a value."""
    wanted = {key.replace("__", "."): v for key, v in values.items()}
    assert wanted.keys() <= {x.id for x in r.rows}, wanted.keys() - {x.id for x in r.rows}
    return replace(r, rows=tuple(
        x if x.id not in wanted else
        replace(x, state=U, value=None, note="", reason="not there") if wanted[x.id] is None else
        replace(x, state=RowState.COMPUTED, value=wanted[x.id], reason="") for x in r.rows))


@pytest.mark.parametrize("which", ["sizing", "geometry"])
def test_each_quantity_stands_in_its_own_group_with_its_own_unit(full, which):
    module, result, listed = ((sizing_service, full.sizing, SIZING_QUANTITIES) if which == "sizing"
                              else (geometry_service, full.geometry, GEOMETRY_QUANTITIES))
    groups = module.quantity_groups(result)
    for group in groups:
        assert [x["key"] for x in group["rows"]] == [q.key for q in listed if group["key"] == q.group]
    rows = {x["key"]: x for g in groups for x in g["rows"]}
    assert len(rows) == len(listed)
    area, diameter = result.value("throat_area"), result.value("throat_diameter")
    assert (rows["throat_area"]["unit"], rows["throat_diameter"]["unit"]) == ("cm²", "mm")
    assert float(rows["throat_area"]["value"].replace(",", "")) == pytest.approx(1.0e4 * area, abs=6e-4)
    assert float(rows["throat_diameter"]["value"].replace(",", "")) == pytest.approx(1.0e3 * diameter, abs=6e-3)


def test_the_open_rows_are_counted_once_each(full):
    r = concept_tests.record(full)
    assert r.open_count == len([x for x in r.rows if x.state is U]) > 1
    one = replace(r, rows=(*[x for x in r.rows if x.state is not U], next(x for x in r.rows if x.state is U)))
    assert service.status(one, False, False)[0] == "Recorded with 1 open term"


def test_a_feed_network_that_comes_or_goes_is_named(full):
    without = replace(full, feed=None)
    (basis, _), (bare, _) = concept_tests.resolve(full), concept_tests.resolve(without)
    assert bare.feed_state is FeedState.NONE
    inputs = concept_tests.INPUTS
    recorded_with, recorded_without = concept_tests.record(full), concept_tests.record(without)
    assert service.stale_reasons(recorded_without, basis, (), inputs) == ["SYS-5 feed network is now available"]
    gone = service.stale_reasons(recorded_with, bare, (), inputs)
    assert gone == ["SYS-5 feed network is no longer used: no SYS-5 feed network"]
    assert service.stale_reasons(recorded_with, basis, (), inputs) == []
    assert service.stale_reasons(recorded_with, basis, (), inputs, results_present=False) == [service.NOT_LOADED]


def test_the_reason_of_a_pair_of_branches(full):
    row = next(x for x in concept_tests.record(full).rows if x.branch == "oxidiser")
    known = replace(row, state=RowState.COMPUTED, value=1.0, reason="")
    ox, fuel = (replace(row, state=U, value=None, text="", branch=b, reason=why)
                for b, why in (("oxidiser", "no a"), ("fuel", "no b")))
    same = replace(fuel, reason="no a")
    for rows, words in (([known, known], ""), ([known, fuel], "Fuel: no b"), ([ox, same], "no a"),
                        ([ox, fuel], "Oxidiser: no a · Fuel: no b"), ([ox], "no a")):
        assert service._reason(rows) == words


def test_a_recorded_engine_shows_its_own_values_under_their_own_labels(full, catalog):
    context = service.database_context(
        concept_tests._as(concept_tests.record(full), "sutton-o2-h2", concept_tests.P,
                          CyclePreference.EXPANDER), catalog)
    match, = context["matches"]
    own = [a for a in catalog.assertions(match["configurationId"])
           if a.subject.kind is SubjectKind.CONFIGURATION and a.subject.id == match["configurationId"]]
    assert own
    for path, label in service.CONTEXT_FIELDS:
        shown = [v for v in match["values"] if v["label"] == label]
        kept = [a for a in own if a.field_path == path]
        assert [v["locator"] for v in shown] == ([a.locator for a in kept] or [""])
        for v, a in zip(shown, kept):
            assert v["rowStatus"] == ("" if a.status is None else a.status.value.replace("_", " ").capitalize())
            assert v["conditions"]


def test_the_limits_of_the_agreement_checks(stub_gateway):
    r = agreement_tests.recorded()

    def found(**values):
        return [w.code for w in agreement.agreement_warnings(with_values(r, **values))]

    cold, exhaust = "COOLANT_INLET_BELOW_STORAGE_TEMPERATURE", "EXHAUST_IMPULSE_ABOVE_ENERGY_LIMIT"
    stored = r.row("requirement.fuel_temperature").value
    for below, warned in ((-5.0, False), (0.0, False), (0.9, False), (1.1, True)):
        assert (cold in found(cooling__coolant_inlet_temperature=stored - below,
                              **{"turbopump.discharge_temperature.fuel": None})) == warned, below
    # all heat into speed: sqrt(2 cp T) / g0
    most = math.sqrt(2.0 * 2500.0 * 700.0) / 9.80665
    for impulse, warned in ((0.99 * most, False), (1.01 * most, True), (None, False)):
        assert (exhaust in found(cycle__exhaust_impulse=impulse, cycle__turbine_gas_cp=2500.0,
                                 cycle__turbine_exit_temperature=700.0)) == warned


def test_a_feed_network_that_appears_or_goes_is_said(stub_gateway):
    with_feed, without = concept_tests.chain(), concept_tests.chain(with_feed=False)
    old, new = concept_tests.record(without), concept_tests.record(with_feed)
    basis, issues = concept_tests.resolve(with_feed)
    assert service.stale_reasons(old, basis, issues, concept_tests.INPUTS) == ["SYS-5 feed network is now available"]
    basis, issues = concept_tests.resolve(without)
    gone, = service.stale_reasons(new, basis, issues, concept_tests.INPUTS)
    assert gone.startswith("SYS-5 feed network is no longer used: ")
    # a network that is there both times, and another one
    basis, issues = concept_tests.resolve(with_feed)
    moved = replace(new, upstream=tuple(
        replace(u, fingerprint="0" * 64) if u.gate == "SYS-5" else u for u in new.upstream))
    assert service.stale_reasons(moved, basis, issues, concept_tests.INPUTS) == ["SYS-5 feed network changed"]


def test_the_ledger_shows_the_notes_of_its_list_and_no_others(full):
    """A note beside its value for the keys of the list; for the others only behind the row."""
    r = concept_tests.record(full)
    beside = behind = 0
    for row in service.ledger_rows(r):
        notes = {x.note for x in r.rows if f"{x.group}.{x.key}" == row["rowKey"] and x.note}
        if not notes or not row["known"]:
            continue
        listed = row["rowKey"].split(".")[1] in service._NOTES_SHOWN
        beside, behind = beside + listed, behind + (not listed)
        for note in notes:
            assert (note in row["rowReason"], note in row["rowNote"]) == (listed, not listed), row["rowKey"]
    assert beside and behind


def test_a_recorded_engine_shows_the_units_as_printed(full, catalog):
    context = service.database_context(concept_tests._as(
        concept_tests.record(full), "sutton-o2-h2", concept_tests.P, CyclePreference.EXPANDER), catalog)
    match, = context["matches"]
    own = catalog.assertions(match["configurationId"])
    seen = set()
    for path, label in service.CONTEXT_FIELDS:
        kept = [a for a in own if a.field_path == path]
        shown = [v["unit"] for v in match["values"] if v["label"] == label]
        assert shown == ([a.unit_as_printed or "" for a in kept] or [""]), label
        seen |= set(shown)
    assert len(seen) > 2


def test_the_coverage_counts_the_engines_with_a_pair_and_a_cycle(full, catalog):
    def has(cfg, path):
        return bool(service._own_tokens(catalog, cfg).get(path))

    ids = [e.configuration_id for e in catalog.entries()]
    for feed, cycle, path in ((concept_tests.P, CyclePreference.EXPANDER, "architecture.cycle"),
                              (concept_tests.FeedArchitecture.PRESSURE_FED, None, "architecture.feed")):
        r = concept_tests._as(concept_tests.record(full), "sutton-o2-h2", feed, cycle)
        n = sum(all(has(c, p) for p in ("propellants.oxidizer", "propellants.fuel", path)) for c in ids)
        assert service.database_context(r, catalog)["coverage"].startswith(f"{n} of {len(ids)} ")


def test_the_page_keeps_its_inputs_while_there_is_no_basis():
    inputs = ConceptInputs(power=power_tests.POWER, turbopump=pump_tests.PUMP)
    assert service.effective_inputs(None, inputs) == inputs


def test_a_feed_network_is_current_unless_it_is_said_to_be_stale(stub_gateway):
    c = concept_tests.chain()
    basis, _ = service.resolve_basis(c.trade, c.sizing, False, c.geometry, False, c.injector, False, c.feed)
    assert basis.feed_state is FeedState.CURRENT


def test_without_an_installed_fluid_model_no_stored_density_is_claimed(stub_gateway, monkeypatch):
    absent = fluids.FluidProviderAvailability(installed=False, label="x", library_version="", backend="",
                                              detail="Install it.")
    monkeypatch.setattr(fluids, "availability", lambda: absent)
    r = agreement_tests.recorded(cooling=CoolingInputs(), pump=agreement_tests.TurbopumpInputs())
    for key in ("stored_density", "stored_vapour_pressure"):
        row = r.row(f"closure.{key}.fuel")
        assert not row.known and row.reason == "Install it."


@agreement_tests.requires_real
def test_a_stored_density_without_a_pressure_says_which_pressure():
    r = agreement_tests.recorded(power=replace(power_tests.POWER, fuel_inlet_pressure=None), cooling=CoolingInputs(),
                                 pump=agreement_tests.TurbopumpInputs())
    row = r.row("closure.stored_density.fuel")
    assert not row.known and row.reason == "the pump inlet pressure is not known"
    assert r.row("closure.stored_density.oxidiser").known


@pytest.mark.parametrize("fails", [False, True])
def test_one_expansion_that_fails_does_not_take_the_source_of_the_other(stub_gateway, monkeypatch, fails):
    real = stub_gateway.rocket_expansion
    monkeypatch.setattr(stub_gateway, "rocket_expansion", lambda request, *, frozen, **more: (
        None if frozen is fails else real(request, frozen=frozen, **more)))
    c = cycles.chain(CyclePreference.GAS_GENERATOR, fuel=cycles.with_jacket(concept_tests.FUEL))
    r = cycles.recorded(c, power_tests.POWER, replace(cycles.COOLING, wall_temperature=None))
    known = [r.row(f"closure.{key}").known for key in ("stored_impulse_equilibrium", "stored_impulse_frozen")]
    assert known == [fails, not fails] and "LIQ-13 expansions" in r.provenance


def test_a_unit_without_a_display_is_shown_as_it_is():
    row = service.ConceptRow("tail", "Tail", "mass", service.RowState.STATED, value=2.0, unit="furlong", source="LIQ-2")
    assert service._display(row)[:2] == ("furlong", 1.0)


def test_the_upstream_table_names_every_result_and_says_when_a_feed_network_is_not_used(stub_gateway):
    for with_feed in (True, False):
        r = concept_tests.record(concept_tests.chain(with_feed=with_feed))
        found = service.upstream_rows(r)
        assert [x["gate"] for x in found] == ["LIQ-2", "LIQ-3", "LIQ-4", "LIQ-5", "LIQ-6", "SYS-5"]
        for shown, kept in zip(found, r.upstream):
            assert (shown["identity"], shown["rowStatus"]) == (kept.fingerprint[:12], kept.status)
            assert len(shown["identity"]) == 12
        assert (found[-1]["identity"] == "—") == (not with_feed)
        if not with_feed:
            assert found[-1]["rowStatus"] == r.feed_reason != ""


def test_power_inputs_belong_to_an_engine_with_a_modelled_cycle(stub_gateway):
    assert not service.power_applies(None)
    for requirement, applies in ((concept_tests.BASE, False), (power_tests.GG, True)):
        basis, _ = concept_tests.resolve(concept_tests.chain(requirement, with_feed=False))
        assert service.power_applies(basis) == applies


def test_the_pair_table_of_an_injector_has_one_unit_for_each_row(stub_gateway):
    result = injector_tests.study(injector_tests.sizing())
    for row in injector_service.pair_rows(result):
        assert row["unit"] == injector_service.DISPLAY[row["key"]][0]
        assert isinstance(row["unit"], str)
