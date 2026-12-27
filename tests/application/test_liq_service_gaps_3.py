"""V2: limits, refusals and words of the LIQ services that no earlier test compared (``V2_TEST_AUDIT.md`` §4)."""

from __future__ import annotations

import math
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
import test_engine_contour as contour_tests  # noqa: E402
import test_engine_cooling as cooling_tests  # noqa: E402
from test_engine_concept import catalog, full  # noqa: E402, F401
from test_liq_service_gaps import with_values  # noqa: E402

from rocketforge.application.analysis import chamber_geometry_service, chamber_sizing_service
from rocketforge.application.analysis import engine_channel_service as channel_service
from rocketforge.application.analysis import engine_closed_cycle_service as closed_cycles
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_package_service as package_service
from rocketforge.application.analysis import engine_sensitivity_service as sensitivity
from rocketforge.application.analysis.engine_power_service import DriveGas
from rocketforge.application.analysis.engine_contour_service import RADIUS_TOLERANCE
from rocketforge.application.analysis.engine_cooling_service import CORRELATION_NOTE
from rocketforge.application.analysis.engine_envelope_service import CONTOUR_NOTE, LOSS_NOTE
from rocketforge.engine.concept import ConceptInputs, MassBasis
from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.engine.injector import Branch, DensitySource, HoleMode, InjectorStatus, LedgerLine, LossMode
from rocketforge.engine.propellant_trade import MixtureRatioSource
from rocketforge.engine.requirement import CyclePreference, FeedArchitecture
from rocketforge.engine.sensitivity import SETTLED_FLOOR, Slope, edge_offset, settled, slope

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


# ===========================================================================
# the domain of the inputs, just inside and just outside
# ===========================================================================

@pytest.mark.parametrize("key, code, inside, outside", [
    ("discharge_coefficient", "DISCHARGE_COEFFICIENT", (0.01, 1.0), (0.0, 1.001)),
    ("pressure_drop", "PRESSURE_DROP", (0.01,), (0.0,)),
    ("density", "DENSITY", (0.01,), (0.0,)),
])
def test_the_injectors_inputs_end_where_the_page_says(stub_gateway, key, code, inside, outside):
    sized = injector_tests.sizing()
    for values, found in ((inside, []), (outside, [f"{code}_INVALID"])):
        for value in values:
            assert injector_tests.codes(sized, ox=replace(injector_tests.OX, **{key: value})) == found, value


def test_a_loss_may_be_zero_or_small_and_not_negative(stub_gateway):
    sized = injector_tests.sizing()
    for value, found in ((0.0, []), (0.01, []), (-0.01, ["TERM_INVALID"])):
        ox = cooling_tests.with_jacket(injector_tests.OX, LossMode.STATED, value)
        assert injector_tests.codes(sized, ox=ox) == found, value
    for value in (0.0, 0.01):
        assert LedgerLine("line", "Line", "resolved", value, "stated", "").value == value
    for value in (-0.01, float("inf"), float("nan")):
        with pytest.raises(ValueError, match="at or above zero"):
            LedgerLine("line", "Line", "resolved", value, "stated", "")


def test_the_records_take_every_area_ratio_above_one(stub_gateway):
    sized = injector_tests.sizing()
    trade = sizing_tests.trade().definition
    basis = geometry_tests.geometry(sized).definition.basis
    point = replace(sized.definition.point, trade_area_ratio=None)
    cases = {
        "trade": lambda e: replace(trade, area_ratio=e),
        "point": lambda e: replace(point, trade_area_ratio=e),
        "sizing": lambda e: replace(sized.definition, point=replace(point, trade_area_ratio=e), area_ratio=e),
        "throat": lambda e: replace(basis, area_ratio=e),
    }
    for name, make in cases.items():
        assert make(1.001) is not None
        for bad in (1.0, float("nan"), float("inf")):
            with pytest.raises(ValueError, match="above 1"):
                make(bad)


def test_the_records_take_every_positive_number(stub_gateway):
    sized = injector_tests.sizing()
    basis = geometry_tests.geometry(sized).definition.basis
    for record, key in ((sized.definition.point, "thrust"), (basis, "thrust"), (basis, "throat_area")):
        assert getattr(replace(record, **{key: 0.001}), key) == 0.001
        for bad in (0.0, float("nan"), float("inf")):
            with pytest.raises(ValueError, match=key):
                replace(record, **{key: bad})


# ===========================================================================
# a wall that is cooled a little beyond the throat
# ===========================================================================

def test_a_wall_cooled_just_beyond_the_throat_is_cooled_there(engine):
    beyond = replace(cooling_tests.COOLING, cooled_area_ratio=1.02)
    to_throat = replace(beyond, cooled_area_ratio=1.0)
    # LIQ-9's cones
    r = cooling_tests.recorded(engine, replace(beyond, diverging_half_angle=None))
    assert cooling_tests.row(r, "heat_load").reason == "half-angle of the cooled diverging cone not stated"
    for make in (cooling_tests.recorded, lambda c, cooling: contour_tests.recorded(c, cooling=cooling)):
        more, less = make(engine, beyond), make(engine, to_throat)
        for key in ("cooled_wall_area", "heat_load"):
            assert more.row(f"cooling.{key}").value > 1.0005 * less.row(f"cooling.{key}").value, key
    # LIQ-15's channel
    cooling = replace(channel_tests.COOLING, cooled_area_ratio=1.02)
    r = channel_tests.recorded(engine, cooling=cooling, channel=replace(channel_tests.CHANNEL, end_depth=None))
    assert channel_tests.row(r, "highest_gas_wall").reason == "channel depth at the cooled end not stated"
    r = channel_tests.recorded(engine, cooling=cooling)
    assert max(p.area_ratio for p in r.profile if p.x > 0.0) == pytest.approx(1.02, rel=2e-3)
    found = package_tests.rows(package_service.build_package(r), "cooling_channel.csv")
    assert len(found) == len(r.profile)


# ===========================================================================
# notes and reasons
# ===========================================================================

def test_a_channel_with_one_pass_has_no_pass_number(engine):
    r = package_tests.cooled(engine)
    station = r.profile[0]
    assert channel_service._place(station, 1).startswith("at A/At ") and "pass" not in channel_service._place(station, 1)
    assert channel_service._place(station, 2).endswith(", pass 1")


def test_a_stated_factor_is_in_the_notes_only_when_it_is_stated(engine):
    for factor, end in ((None, CORRELATION_NOTE), (0.7, CORRELATION_NOTE + "; times the stated factor 0.7")):
        r = cooling_tests.recorded(engine, replace(cooling_tests.COOLING, bartz_factor=factor))
        assert cooling_tests.row(r, "throat_heat_flux").note == end


def test_the_nozzle_length_says_which_nozzle_it_is(engine):
    plain = concept_tests.record(engine, ConceptInputs(envelope=contour_tests.BELL))
    drawn = contour_tests.recorded(engine)
    assert plain.row("mass.nozzle_length").note == LOSS_NOTE
    assert drawn.row("mass.nozzle_length").note == CONTOUR_NOTE


@pytest.mark.parametrize("mode, value, state, reason", [
    (LossMode.STATED, cooling_tests.JACKET, channel_tests.S, ""),
    (LossMode.NOT_APPLICABLE, None, channel_tests.NA, "declared not applicable for the fuel branch in LIQ-6"),
    (LossMode.UNRESOLVED, None, channel_tests.U, "not stated for the fuel branch in LIQ-6")])
def test_the_stated_jacket_loss_is_liq6s_jacket_line(stub_gateway, mode, value, state, reason):
    # the other lines of the branch are stated, so that a wrong line shows
    fuel = concept_tests.FUEL
    fuel = replace(fuel, loss_modes={**fuel.loss_modes, **dict.fromkeys(fuel.loss_modes, LossMode.STATED)},
                   loss_values=dict.fromkeys(fuel.loss_modes, 1.0e4))
    c = concept_tests.chain(with_feed=False, fuel=cooling_tests.with_jacket(fuel, mode, value))
    r = concept_tests.record(c, ConceptInputs(channel=channel_tests.CHANNEL, cooling=channel_tests.COOLING))
    found = channel_tests.row(r, "stated_loss")
    assert (found.state, found.value, found.reason) == (state, value, reason)


def test_the_radius_that_was_read_about_ends_at_its_two_limits(engine):
    for radius, outside in ((0.59, True), (0.6, False), (1.5, False), (1.51, True)):
        r = contour_tests.recorded(engine, contour=replace(contour_tests.CONTOUR, upstream_radius=radius))
        note = contour_tests.row(r, "contour.divergence_efficiency").note
        assert ("is outside 0.6 to 1.5" in note) == outside, radius


def test_the_cooling_radius_may_be_either_of_the_walls_radii(engine):
    r = contour_tests.recorded(engine)
    low, high = sorted((r.row("contour.upstream_radius").value, r.row("contour.downstream_radius").value))
    for curvature, warned in ((low, False), (high, False), (0.5 * (low + high), False),
                              (low * (1.0 - 10.0 * RADIUS_TOLERANCE), True),
                              (high * (1.0 + 10.0 * RADIUS_TOLERANCE), True), (0.98 * low, True), (1.02 * high, True)):
        found = service.contour_warnings(with_values(r, cooling__throat_curvature=curvature))
        assert ("THROAT_RADIUS_DIFFERS_FROM_COOLING" in [w.code for w in found]) == warned, curvature


def test_one_lost_step_on_either_side_gives_a_one_sided_slope():
    y = {k: math.exp(0.01 * k) for k in (-4, -2, -1, 0, 1, 2, 4)}
    for lost in (-2, -1, 1, 2):
        side = -1 if lost > 0 else 1
        near = {k: v for k, v in y.items() if k in (-2, -1, 0, 1, 2) and k != lost}
        assert edge_offset([near]) == (4 * side,)
        found = slope({**near, 4 * side: y[4 * side]}, 1.0)
        assert found is not None and found.side == side
        assert found.value == pytest.approx(0.01, rel=1e-3) and found.check == pytest.approx(0.01, rel=1e-3)


def test_an_injector_record_keeps_each_branch_in_its_place(stub_gateway):
    result = injector_tests.study(injector_tests.sizing())
    for record in (result.definition, result):
        for wrong in ({"oxidiser": record.fuel}, {"fuel": record.oxidiser}):
            with pytest.raises(ValueError, match="in their own place"):
                replace(record, **wrong)
    assert result.definition.branch(Branch.FUEL) is result.definition.fuel
    assert result.definition.branch(Branch.OXIDISER) is result.definition.oxidiser
    basis = result.definition.basis
    assert replace(basis, thrust=0.001).thrust == 0.001
    for bad in (0.0, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="thrust"):
            replace(basis, thrust=bad)


def test_an_injector_branch_that_contradicts_itself_is_refused(stub_gateway):
    result = injector_tests.study(injector_tests.sizing())
    stated, branch = result.definition.oxidiser, result.oxidiser
    for wrong in ({"density": None}, {"density_pressure": 1.0e6}, {"density_source": DensitySource.FLUID_MODEL}):
        with pytest.raises(ValueError, match="a stated density carries its value"):
            replace(stated, **wrong)
    everything = dict.fromkeys((*branch.quantities, *branch.unresolved), "refused")
    empty = dict(status=InjectorStatus.REFUSED, unresolved=everything, quantities={}, ledger=())
    assert replace(branch, **empty).status is InjectorStatus.REFUSED
    for wrong in ({"ledger": branch.ledger}, {"quantities": branch.quantities, "unresolved": {}}):
        with pytest.raises(ValueError, match="carries no quantities and no ledger"):
            replace(branch, **{**empty, **wrong})


def test_the_trades_question_takes_every_positive_pressure_and_mixture(stub_gateway):
    definition = replace(sizing_tests.trade().definition, mixture_ratio=3.0,
                         mixture_ratio_source=MixtureRatioSource.STUDY)
    for key in ("chamber_pressure", "mixture_ratio"):
        assert getattr(replace(definition, **{key: 0.001}), key) == 0.001
        for bad in (0.0, float("nan"), float("inf")):
            with pytest.raises(ValueError, match="finite and positive"):
                replace(definition, **{key: bad})


# ===========================================================================
# closed cycles, the sensitivity study and the package
# ===========================================================================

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


def test_a_channel_station_a_few_millionths_away_is_not_the_records(engine):
    good = package_tests.cooled(engine)
    throat = engine.sizing.quantities["throat_diameter"] / 2.0
    first, *rest = good.profile
    for shift, withheld in ((0.2e-6, False), (3.0e-6, True)):
        moved = package_service.build_package(replace(
            good, profile=(first._replace(x=first.x + shift * throat), *rest)))
        assert ("cooling_channel.csv" in dict(moved.absent)) == withheld, shift


def test_a_table_that_is_absent_has_no_note_on_its_columns(engine):
    package = package_service.build_package(concept_tests.record(engine, ConceptInputs()))
    assert package_service.GAS in dict(package.absent)
    assert not [n for n in package.notes if n.startswith(package_service.GAS)]


def test_a_nozzle_wall_that_is_not_there_opens_a_wall_cooled_just_beyond_the_throat(engine):
    r = contour_tests.recorded(
        engine, contour=replace(contour_tests.CONTOUR, initial_angle=None),
        cooling=replace(contour_tests.COOLING, cooled_area_ratio=1.02))
    assert "initial wall angle" in r.row("cooling.heat_load").reason


@channel_tests.requires_fluids
def test_the_coolants_phases_are_named_once_when_they_are_the_same(engine):
    r = cooling_tests.recorded(engine, replace(cooling_tests.COOLING, coolant_cp=None))
    said = r.provenance["LIQ-9 coolant"].rsplit(", ", 1)[1]
    ends = said.split(" to ")
    assert len(ends) == len(set(ends)), said
