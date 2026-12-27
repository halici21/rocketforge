"""V2: limits, refusals and words of the LIQ services that no earlier test compared (``V2_TEST_AUDIT.md`` §4)."""

from __future__ import annotations

from dataclasses import replace

import pytest

import test_chamber_geometry as geometry_tests  # noqa: E402  (same directory)
import test_chamber_sizing as sizing_tests  # noqa: E402
import test_engine_channel as channel_tests  # noqa: E402
import test_engine_closed_cycle as cycles  # noqa: E402
import test_engine_concept as concept_tests  # noqa: E402
import test_engine_package as package_tests  # noqa: E402
import test_engine_power as power_tests  # noqa: E402
import test_engine_turbopump as pump_tests  # noqa: E402
import test_injector as injector_tests  # noqa: E402
from test_engine_concept import catalog, full  # noqa: E402, F401

from rocketforge.application.analysis import chamber_geometry_service, chamber_sizing_service
from rocketforge.application.analysis import engine_channel_service as channel_service
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.engine.concept import MassBasis
from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.engine.injector import HoleMode
from rocketforge.engine.requirement import CyclePreference

engine = package_tests.engine
liquids = pump_tests.liquids


@pytest.mark.parametrize("stated, accepted", [(1.0, False), (1.001, True), (float("nan"), False)])
def test_every_area_ratio_above_one_can_be_sized_at(stub_gateway, stated, accepted):
    point, _ = chamber_sizing_service.operating_point(sizing_tests.trade(), stale=False)
    definition, issues = chamber_sizing_service.build_definition(
        point, chamber_sizing_service.SizingSettings(area_ratio=stated))
    assert (definition is not None) == accepted
    assert [i.code for i in issues] == ([] if accepted else ["AREA_RATIO_INVALID"])


def test_one_hole_is_a_whole_number_of_holes(stub_gateway):
    sized = injector_tests.sizing()
    for count, found in ((1.0, []), (0.0, ["HOLE_COUNT_INVALID"]), (1.5, ["HOLE_COUNT_INVALID"])):
        ox = replace(injector_tests.OX, hole_mode=HoleMode.HOLE_COUNT, hole_count=count, hole_diameter=None)
        assert injector_tests.codes(sized, ox=ox) == found


def test_a_light_engine_has_a_mass(full):  # noqa: F811
    for mass, codes in ((0.02, []), (0.0, ["ENGINE_MASS_INVALID"])):
        inputs = replace(concept_tests.INPUTS, engine_mass=mass, mass_basis=MassBasis.DRY)
        assert [i.code for i in service.input_issues(inputs)] == codes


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


def test_the_caption_names_the_first_pass_only_when_there_are_two(engine):
    deep = dict(chamber_depth=6.0e-3, throat_depth=5.0e-3, end_depth=8.0e-3)
    for route, two in ((ChannelRoute.FROM_NOZZLE, False), (ChannelRoute.TWO_PASS, True)):
        r = package_tests.cooled(engine, channel=replace(channel_tests.CHANNEL, route=route, **deep))
        assert ("Dashed: the first pass." in channel_service.channel_caption(r)) == two


def test_the_ledger_shows_the_notes_of_its_list_and_no_others(full):  # noqa: F811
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


def test_a_recorded_engine_shows_the_units_as_printed(full, catalog):  # noqa: F811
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


def test_the_coverage_counts_the_engines_with_a_pair_and_a_cycle(full, catalog):  # noqa: F811
    def has(cfg, path):
        return bool(service._own_tokens(catalog, cfg).get(path))

    ids = [e.configuration_id for e in catalog.entries()]
    for feed, cycle, path in ((concept_tests.P, CyclePreference.EXPANDER, "architecture.cycle"),
                              (concept_tests.FeedArchitecture.PRESSURE_FED, None, "architecture.feed")):
        r = concept_tests._as(concept_tests.record(full), "sutton-o2-h2", feed, cycle)
        n = sum(all(has(c, p) for p in ("propellants.oxidizer", "propellants.fuel", path)) for c in ids)
        assert service.database_context(r, catalog)["coverage"].startswith(f"{n} of {len(ids)} ")


def test_the_side_of_a_turbine_speed_is_named_only_when_there_are_two(stub_gateway, liquids):
    one = pump_tests.recorded(concept_tests.chain(power_tests.GG, with_feed=False),
                              replace(pump_tests.PUMP, turbine_speed=None))
    assert {x.reason for x in one.rows if "turbine speed" in x.reason} == {"turbine speed not stated"}
    pump = replace(pump_tests.PUMP, oxidiser_turbine_speed=None, oxidiser_turbine_diameter=0.2)
    two = cycles.recorded(cycles.chain(cycles.FULL), cycles.TWO, turbopump=pump)
    assert pump_tests.row(two, "gear_ratio", "oxidiser").reason == "oxidiser-side turbine speed not stated"
    assert pump_tests.row(two, "gear_ratio", "fuel").known


def test_a_refusal_other_than_the_volume_keeps_its_own_words():
    from rocketforge.engineering.chamber_geometry import cylindrical_conical_chamber

    refused = cylindrical_conical_chamber(-1.0, 1.0, 3.0, 0.5)
    error, = refused.diagnostics
    assert chamber_geometry_service._refusal_text(replace(error, detail={"throat_area": -1.0})) == error.message
    assert geometry_tests.geometry(geometry_tests.sizing(), replace(
        geometry_tests.STATED, characteristic_length=0.2)).message.startswith("The converging section alone")
