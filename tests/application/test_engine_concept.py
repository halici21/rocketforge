"""LIQ-7: the engine concept record (``LIQ7_ENGINE_CONCEPT_RECORD.md`` §8).

* **Carrying, by hand.** For one complete chain (LIQ-2 to LIQ-6 and SYS-5),
  every ledger row equals the value in its source record, read here by its
  key and not through the concept code, with the same unit, state and reason.
* **Consistency.** One test per §3 code: one relation broken, nothing recorded.
* **SYS-5 states**, the **cycle table** (§4.4) and the **correction factors** (§5).
* **Negative controls.** A changed upstream value changes its row and makes the
  concept stale; a changed stated input makes it stale.
* **Database context** (§6.2) against the shipped catalog.
* **Round trip.** The JSON record loads equal; an unknown schema, version or a
  hand-edited record is refused.

No test compares a concept value with a reference engine's value (§8.10).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace

import pytest

from rocketforge.application.analysis import chamber_geometry_service as geometry_service
from rocketforge.application.analysis import chamber_sizing_service as sizing_service
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import propellant_trade_service as trade_service
from rocketforge.engine.chamber_geometry import GeometryStatus
from rocketforge.engine.chamber_sizing import SIZING_QUANTITIES, SizingStatus
from rocketforge.engine.concept import (
    CONCEPT_SCHEMA,
    ConceptInputs,
    ConceptRecord,
    FeedState,
    MassBasis,
    RowState,
)
from rocketforge.engine.injector import Branch, InjectorStatus
from rocketforge.engine.propulsion_system.records import StudyStatus
from rocketforge.engine.requirement import (
    CyclePreference,
    DesignPriority,
    FeedArchitecture,
    RequirementFormatError,
)

import test_feed_network as feed_tests  # noqa: E402  (same directory)
import test_injector as injector_tests  # noqa: E402
from test_propellant_management import management  # noqa: E402

BASE = injector_tests.BASE
BAR = 1.0e5
GEOMETRY = geometry_service.GeometrySettings(characteristic_length=1.0, contraction_ratio=3.0,
                                             converging_half_angle_deg=25.0)
OX = replace(injector_tests.OX, **feed_tests.INJECTOR_LEDGER)
FUEL = replace(injector_tests.FUEL, **feed_tests.INJECTOR_LEDGER)
INPUTS = ConceptInputs(engine_mass=850.0, mass_basis=MassBasis.DRY, eta_cstar=0.97,
                       eta_cf=0.98)


@dataclass
class Chain:
    trade: object
    sizing: object
    geometry: object
    injector: object
    feed: object | None


def trade_and_sizing(requirement=BASE, settings=injector_tests.IDEAL):
    definition, issues = trade_service.build_definition(requirement, settings)
    assert definition is not None, issues
    rows = tuple(trade_service.evaluate_candidate(definition, k) for k in definition.candidates)
    trade = trade_service.assemble_result(definition, rows).with_selection(injector_tests.KEY)
    point, _ = sizing_service.operating_point(trade, stale=False)
    sized_definition, _ = sizing_service.build_definition(point, sizing_service.SizingSettings())
    return trade, sizing_service.solve_sizing(sized_definition)


def geometry(sized, settings=GEOMETRY):
    basis, issues = geometry_service.throat_basis(sized, False)
    assert basis is not None, issues
    definition, issues = geometry_service.build_definition(basis, settings)
    assert definition is not None, issues
    return geometry_service.solve_geometry(definition)


def chain(requirement=BASE, with_feed=True, ox=OX, fuel=FUEL) -> Chain:
    trade, sized = trade_and_sizing(requirement)
    injector = injector_tests.study(sized, ox, fuel)
    feed = None
    if with_feed:
        pressurization = feed_tests.pressurization_study(feed_tests.REG, feed_tests.BLOW,
                                                         mgmt=management())
        feed = feed_tests.feed(ups=(pressurization, injector))
    return Chain(trade, sized, geometry(sized), injector, feed)


def resolve(c: Chain, **flags):
    return service.resolve_basis(c.trade, c.sizing, flags.get("sizing_stale", False),
                                 c.geometry, flags.get("geometry_stale", False),
                                 c.injector, flags.get("injector_stale", False),
                                 c.feed, flags.get("feed_stale", False))


def record(c: Chain, inputs=INPUTS) -> ConceptRecord:
    basis, issues = resolve(c)
    assert basis is not None, issues
    return service.record_concept(basis, inputs)


@pytest.fixture()
def full(stub_gateway) -> Chain:
    return chain()


# ===========================================================================
# 1. carrying, by hand
# ===========================================================================

#: (row key, state) per source, written here and not imported from the service.
LIQ4 = [("mass_flow", "computed"), ("oxidiser_mass_flow", "computed"),
        ("fuel_mass_flow", "computed"), ("throat_area", "computed"),
        ("throat_diameter", "computed"), ("area_ratio", "stated"), ("exit_area", "computed"),
        ("exit_diameter", "computed"), ("characteristic_velocity", "computed"),
        ("thrust_coefficient", "computed"), ("effective_exhaust_velocity", "computed"),
        ("specific_impulse", "computed"), ("exit_pressure", "computed"),
        ("exit_mach", "computed"), ("exit_temperature", "computed")]
LIQ5 = [("characteristic_length", "stated", "m"), ("contraction_ratio", "stated", ""),
        ("converging_half_angle", "stated", "rad"), ("chamber_volume", "computed", "m³"),
        ("chamber_diameter", "computed", "m"), ("cylinder_length", "computed", "m"),
        ("converging_length", "computed", "m"), ("injector_to_throat_length", "computed", "m")]
LIQ6 = [("pressure_drop", "stated", "Pa"), ("discharge_coefficient", "stated", ""),
        ("density", "stated", "kg/m³"), ("flow_area", "computed", "m²"),
        ("injection_velocity", "computed", "m/s"), ("pressure_drop_ratio", "computed", ""),
        ("minimum_known_pressure", "computed", "Pa"), ("required_pressure", "computed", "Pa")]
LEDGER = ["feed_line_loss", "valve_loss", "cooling_jacket_loss", "dynamic_head", "other_loss",
          "margin"]
SYS5 = ["network_drop", "tank_required"]


def test_every_ledger_row_is_carried_verbatim(full):
    c, r = full, record(full)
    units = {q.key: q.unit for q in SIZING_QUANTITIES}
    for key, state in LIQ4:
        row = r.row(f"chamber.{key}")
        assert (row.value, row.unit, row.state.value, row.source) == (
            c.sizing.quantities[key], units[key], state, "LIQ-4"), key
    assert r.row("chamber.flow_regime").text == c.sizing.regime != ""
    for key, state, unit in LIQ5:
        row = r.row(f"chamber.{key}")
        assert (row.value, row.unit, row.state.value, row.source) == (
            c.geometry.quantities[key], unit, state, "LIQ-5"), key
    for branch in Branch:
        b = branch.value
        result = c.injector.branch(branch)
        for key, state, unit in LIQ6:
            row = r.row(f"injector.{key}.{b}")
            assert (row.value, row.unit, row.state.value, row.source) == (
                result.quantities[key], unit, state, "LIQ-6"), (key, b)
        lines = {line.key: line for line in result.ledger}
        for key in LEDGER:
            row, line = r.row(f"injector.{key}.{b}"), lines[key]
            assert row.value == line.value and row.source == "LIQ-6"
            expected = {"resolved": "stated", "not_applicable": "not_applicable",
                        "unresolved": "unresolved"}[line.status]
            assert row.state.value == expected, (key, b)
            assert row.reason == ("" if line.status == "resolved" else line.reason)
        outcome = c.feed.branch(branch)
        for key in SYS5:
            row = r.row(f"injector.{key}.{b}")
            assert (row.value, row.state, row.source) == (
                outcome.quantities[key], RowState.COMPUTED, "SYS-5"), (key, b)
    # requirement and choice: the trade's snapshot and the selected candidate
    req = c.trade.definition.requirement
    candidate = c.trade.candidate(injector_tests.KEY)
    assert r.row("requirement.target_thrust").value == req.thrust
    assert r.row("requirement.burn_time").value == req.burn_time
    assert r.row("requirement.design_ambient_pressure").value == \
        c.sizing.definition.point.ambient_pressure
    assert r.row("requirement.oxidiser_fuel_ratio").value == candidate.oxidiser_fuel_ratio
    assert r.row("requirement.chamber_pressure").value == candidate.chamber_pressure
    assert r.row("requirement.chamber_temperature").value == candidate.metrics["chamber_temperature"]
    assert r.row("requirement.molar_mass").value == candidate.metrics["molar_mass"]
    assert r.row("requirement.propellant_pair").note == injector_tests.KEY
    # identities, in gate order
    assert [u.gate for u in r.upstream] == ["LIQ-2", "LIQ-3", "LIQ-4", "LIQ-5", "LIQ-6", "SYS-5"]
    assert r.upstream_of("LIQ-4").fingerprint == c.sizing.definition.fingerprint
    assert r.upstream_of("SYS-5").fingerprint == c.feed.definition.fingerprint


def test_an_unresolved_upstream_value_keeps_its_upstream_reason(stub_gateway):
    ox = replace(OX, **injector_tests.losses())          # every LIQ-6 loss term unresolved
    c = chain(ox=ox, with_feed=False)
    r = record(c)
    reason = c.injector.oxidiser.unresolved["required_pressure"]
    row = r.row("injector.required_pressure.oxidiser")
    assert row.state is RowState.UNRESOLVED and row.value is None and row.reason == reason
    line = next(x for x in c.injector.oxidiser.ledger if x.key == "valve_loss")
    assert r.row("injector.valve_loss.oxidiser").reason == line.reason


def test_closures_and_hole_layout_are_not_carried(full):
    keys = {row.key for row in record(full).rows}
    assert not keys & {"thrust_closure", "mass_flow_closure", "hole_area_closure", "hole_count",
                       "hole_diameter", "whole_hole_count", "characteristic_length_closure"}


# ===========================================================================
# 2. consistency refusals, one per §3 code
# ===========================================================================

def _refused_sizing(s):
    return replace(s, status=SizingStatus.REFUSED, quantities={}, regime="",
                   unresolved={k: "refused" for k in s.quantities})


def _refused_branch(b):
    return replace(b, status=InjectorStatus.REFUSED, quantities={}, ledger=(),
                   unresolved={"flow_area": "refused"})


BREAKS = {
    "NO_SIZING": lambda c, o: (replace(c, sizing=None), {}),
    "SIZING_STALE": lambda c, o: (c, {"sizing_stale": True}),
    "SIZING_REFUSED": lambda c, o: (replace(c, sizing=_refused_sizing(c.sizing)), {}),
    "SIZING_INCOMPLETE": lambda c, o: (replace(c, sizing=replace(
        c.sizing, quantities={k: v for k, v in c.sizing.quantities.items() if k != "mass_flow"},
        unresolved={**c.sizing.unresolved, "mass_flow": "not computed"})), {}),
    "NO_GEOMETRY": lambda c, o: (replace(c, geometry=None), {}),
    "GEOMETRY_STALE": lambda c, o: (c, {"geometry_stale": True}),
    "GEOMETRY_REFUSED": lambda c, o: (replace(c, geometry=replace(
        c.geometry, status=GeometryStatus.REFUSED, quantities={},
        unresolved={k: "refused" for k in c.geometry.quantities})), {}),
    "GEOMETRY_MISMATCH": lambda c, o: (replace(c, geometry=o.geometry), {}),
    "NO_INJECTOR": lambda c, o: (replace(c, injector=None), {}),
    "INJECTOR_STALE": lambda c, o: (c, {"injector_stale": True}),
    "INJECTOR_REFUSED": lambda c, o: (replace(c, injector=replace(
        c.injector, status=InjectorStatus.REFUSED, pair={},
        oxidiser=_refused_branch(c.injector.oxidiser))), {}),
    "INJECTOR_MISMATCH": lambda c, o: (replace(c, injector=o.injector), {}),
}


@pytest.mark.parametrize("code", BREAKS)
def test_each_broken_relation_refuses_with_its_code(full, code):
    other_trade, other_sizing = trade_and_sizing(settings=replace(injector_tests.IDEAL,
                                                                  area_ratio=25.0))
    other = Chain(other_trade, other_sizing, geometry(other_sizing),
                  injector_tests.study(other_sizing, OX, FUEL), None)
    broken, flags = BREAKS[code](full, other)
    basis, issues = resolve(broken, **flags)
    assert basis is None and [i.code for i in issues] == [code]
    assert resolve(full)[0] is not None                  # the unbroken chain records


def test_a_changed_trade_selection_makes_the_sizing_stale(full):
    other_key = next(k for k in full.trade.definition.candidates if k != injector_tests.KEY)
    moved = replace(full, trade=full.trade.with_selection(other_key))
    assert [i.code for i in resolve(moved)[1]] == ["SIZING_STALE"]


def test_both_geometry_and_injector_issues_are_listed_but_not_before_the_anchor(full):
    both = replace(full, geometry=None, injector=None)
    assert [i.code for i in resolve(both)[1]] == ["NO_GEOMETRY", "NO_INJECTOR"]
    nothing = replace(both, sizing=None)
    assert [i.code for i in resolve(nothing)[1]] == ["NO_SIZING"]


# ===========================================================================
# 3. SYS-5 never refuses; its rows carry the stated reason
# ===========================================================================

def _feed_reasons(r):
    return {r.row(f"injector.{k}.{b.value}").reason for b in Branch
            for k in ("network_drop", "tank_required", "margin_regulated", "margin_start",
                      "margin_end")}


def test_sys5_states(full):
    cases = {
        FeedState.NONE: (replace(full, feed=None), {}, "no SYS-5 feed network"),
        FeedState.STALE: (full, {"feed_stale": True}, "SYS-5 feed network is stale"),
        FeedState.OTHER_POINT: (replace(full, injector=injector_tests.study(
            full.sizing, replace(OX, pressure_drop=21 * BAR), FUEL)), {},
            "SYS-5 feed network belongs to another design point"),
    }
    refused = replace(full.feed, status=StudyStatus.REFUSED, message="a branch was refused",
                      oxidiser=replace(full.feed.oxidiser, status=StudyStatus.REFUSED,
                                       quantities={}, ledger=(), series=()))
    cases[FeedState.REFUSED] = (replace(full, feed=refused), {},
                                "SYS-5 feed network was refused: a branch was refused")
    for state, (c, flags, reason) in cases.items():
        basis, issues = resolve(c, **flags)
        assert basis is not None and not issues, state
        r = service.record_concept(basis, INPUTS)
        assert r.feed_state is state and r.feed_reason == reason
        assert r.upstream_of("SYS-5") is None
        assert _feed_reasons(r) == {reason}, state
        for b in Branch:
            assert r.row(f"injector.network_drop.{b.value}").state is RowState.UNRESOLVED


def test_a_current_sys5_marks_the_other_modes_margins_not_applicable(full):
    r = record(full)
    assert r.feed_state is FeedState.CURRENT and r.feed_reason == ""
    ox, fuel = Branch.OXIDISER.value, Branch.FUEL.value      # regulated / blowdown
    assert r.row(f"injector.margin_regulated.{ox}").state is RowState.COMPUTED
    assert r.row(f"injector.margin_start.{ox}").state is RowState.NOT_APPLICABLE
    assert r.row(f"injector.margin_regulated.{fuel}").state is RowState.NOT_APPLICABLE
    for key in ("margin_start", "margin_end"):
        row = r.row(f"injector.{key}.{fuel}")
        assert row.state is RowState.COMPUTED
        assert row.value == full.feed.fuel.quantities[key]


# ===========================================================================
# 4. the cycle table (§4.4)
# ===========================================================================

CYCLE_KEYS = ["pump_pressure_rise", "pump_power", "turbine_power", "turbine_flow",
              "turbine_flow_share", "turbine_gas_temperature", "turbine_pressure_ratio"]
#: The rows of a stated cycle are LIQ-8's and LIQ-10's: test_engine_power.py and
#: test_engine_closed_cycle.py.
CYCLES = [
    (FeedArchitecture.PRESSURE_FED, None, "not_applicable", "not_applicable"),
    (FeedArchitecture.AUTO, None, "feed architecture open in LIQ-2",
     "feed architecture open in LIQ-2"),
    (FeedArchitecture.PUMP_FED, CyclePreference.AUTO, "cycle open in LIQ-2",
     "cycle open in LIQ-2"),
]


@pytest.mark.parametrize("feed, cycle, rows, dumped", CYCLES)
def test_cycle_rows(stub_gateway, feed, cycle, rows, dumped):
    requirement = replace(BASE, feed=feed, cycle=cycle)
    r = record(chain(requirement, with_feed=False))
    ids = [f"cycle.{k}" + (f".{b}" if k.startswith("pump") else "")
           for k in CYCLE_KEYS for b in (("oxidiser", "fuel") if k.startswith("pump") else ("",))]
    for row_id in [i.rstrip(".") for i in ids]:
        row = r.row(row_id)
        assert row is not None and row.value is None, row_id
        if rows == "not_applicable":
            assert row.state is RowState.NOT_APPLICABLE
        else:
            assert row.state is RowState.UNRESOLVED and row.reason == rows
    penalty = r.row("cycle.dumped_exhaust_penalty")
    if dumped == "not_applicable":
        assert penalty.state is RowState.NOT_APPLICABLE
    else:
        assert penalty.state is RowState.UNRESOLVED and penalty.reason == dumped
    assert not any(row.state is RowState.COMPUTED for row in r.rows_of("cycle"))
    power = r.row("requirement.power_cycle")
    if feed is FeedArchitecture.PRESSURE_FED:
        assert power.state is RowState.NOT_APPLICABLE
    elif cycle in (None, CyclePreference.AUTO):
        assert power.state is RowState.UNRESOLVED
    else:
        assert power.text == cycle.value


def before_liq13(r: ConceptRecord) -> ConceptRecord:
    """The record as the phases before LIQ-13 wrote it: without its group."""
    return replace(r, rows=tuple(row for row in r.rows if row.group != "closure"))


def test_cooling_and_envelope_are_unresolved_and_priority_not_stated_is_not_applicable(full):
    r = record(full)
    cooling = r.rows_of("cooling")                       # nothing of LIQ-9 is stated
    assert all(row.state is RowState.UNRESOLVED and row.value is None and "not stated" in row.reason
               for row in cooling if row.key != "heat_load") and len(cooling) == 24
    assert r.schema_version == 6 and before_liq13(r).schema_version == 1
    assert r.row("mass.engine_length").reason == (
        "nozzle shape not stated; length ahead of the injector face not stated")
    assert r.row("mass.envelope_diameter").reason == "radial allowance not stated"
    assert BASE.priority is DesignPriority.UNSTATED
    assert r.row("requirement.design_priority").state is RowState.NOT_APPLICABLE
    assert r.row("mass.engine_mass").value == 850.0 and r.row("mass.engine_mass").note == "dry"


# ===========================================================================
# 5. correction factors (§5)
# ===========================================================================

def test_both_factors_stated_give_the_product_and_its_operands(full):
    r = record(full)
    ideal = full.sizing.quantities["specific_impulse"]
    row = r.row("chamber.corrected_specific_impulse")
    assert row.state is RowState.COMPUTED and row.value == 0.97 * 0.98 * ideal
    assert dict(r.operands) == {"eta_cstar": 0.97, "eta_cf": 0.98,
                                "specific_impulse_ideal": ideal}
    assert r.row("chamber.specific_impulse").value == ideal       # the ideal row stays


@pytest.mark.parametrize("cstar, cf, missing", [(None, 0.98, "η_c*"), (0.97, None, "η_CF"),
                                                (None, None, "η_c* and η_CF")])
def test_a_missing_factor_is_never_one(full, cstar, cf, missing):
    r = record(full, replace(INPUTS, eta_cstar=cstar, eta_cf=cf))
    row = r.row("chamber.corrected_specific_impulse")
    assert row.state is RowState.UNRESOLVED and row.value is None
    assert row.reason.startswith(missing + " not stated") and r.operands == {}


@pytest.mark.parametrize("value", [0.0, -0.1, 1.0000001, math.nan, math.inf])
def test_a_factor_outside_zero_one_is_refused(full, value):
    for name, code in (("eta_cstar", "ETA_CSTAR_INVALID"), ("eta_cf", "ETA_CF_INVALID")):
        inputs = replace(INPUTS, **{name: value})
        assert [i.code for i in service.input_issues(inputs)] == [code]
        basis, _ = resolve(full)
        with pytest.raises(ValueError):
            service.record_concept(basis, inputs)


def test_a_mass_needs_its_basis(full):
    assert [i.code for i in service.input_issues(replace(INPUTS, mass_basis=None))] == [
        "MASS_BASIS_UNRESOLVED"]
    assert [i.code for i in service.input_issues(replace(INPUTS, engine_mass=-1.0))] == [
        "ENGINE_MASS_INVALID"]
    assert service.input_issues(ConceptInputs()) == ()


# ===========================================================================
# 6. negative controls: a changed input changes its row and makes the concept stale
# ===========================================================================

def test_a_changed_upstream_value_changes_its_row_and_makes_the_concept_stale(full):
    r = record(full)
    basis, issues = resolve(full)
    assert service.stale_reasons(r, basis, issues, INPUTS) == []
    moved = replace(full, injector=injector_tests.study(full.sizing,
                                                        replace(OX, pressure_drop=25 * BAR), FUEL))
    basis2, issues2 = resolve(moved)
    reasons = service.stale_reasons(r, basis2, issues2, INPUTS)
    assert "LIQ-6 injector study changed" in reasons
    assert "SYS-5 feed network is no longer used: " \
           "SYS-5 feed network belongs to another design point" in reasons
    r2 = service.record_concept(basis2, INPUTS)
    assert r2.row("injector.pressure_drop.oxidiser").value == 25 * BAR
    assert r.row("injector.pressure_drop.oxidiser").value == 20 * BAR


def test_a_changed_stated_input_makes_the_concept_stale(full):
    r = record(full)
    basis, issues = resolve(full)
    assert service.stale_reasons(r, basis, issues, replace(INPUTS, eta_cf=0.95)) == [
        "a stated input on this page changed"]


def test_a_stale_upstream_names_its_gate_and_unloaded_results_say_so(full):
    r = record(full)
    basis, issues = resolve(full, geometry_stale=True)
    assert service.stale_reasons(r, basis, issues, INPUTS) == ["LIQ-5 chamber geometry: "
                                                                "geometry stale"]
    assert service.stale_reasons(r, None, (), INPUTS, results_present=False) == [
        "upstream results not loaded"]


def test_status_chip_states():
    assert service.status(None, False, False) == ("Not recorded", "neutral")
    assert service.status(None, False, True) == ("Refused", "warning")


def test_status_of_a_record(full):
    r = record(full)
    label, tone = service.status(r, False, False)
    assert label == f"Recorded with {r.open_count} open terms" and tone == "neutral"
    assert service.status(r, True, False) == ("Stale — record again", "warning")


# ===========================================================================
# 7. database context (§6.2), against the shipped catalog
# ===========================================================================

@pytest.fixture(scope="module")
def catalog():
    from rocketforge.application.analysis.reference_engine_catalog import load_reference_engines

    return load_reference_engines()


def _as(r: ConceptRecord, pair: str, feed: FeedArchitecture,
        cycle: CyclePreference | None) -> ConceptRecord:
    rows = []
    for row in r.rows:
        if row.id == "requirement.propellant_pair":
            row = replace(row, note=pair)
        elif row.id == "requirement.feed_architecture":
            row = (replace(row, state=RowState.UNRESOLVED, text="", reason="open")
                   if feed is FeedArchitecture.AUTO else
                   replace(row, state=RowState.STATED, text=feed.value, reason=""))
        elif row.id == "requirement.power_cycle":
            row = (replace(row, state=RowState.STATED, text=cycle.value, reason="")
                   if cycle not in (None, CyclePreference.AUTO) else
                   replace(row, state=RowState.UNRESOLVED, text="", reason="open"))
        rows.append(row)
    return replace(r, rows=tuple(rows))


P = FeedArchitecture.PUMP_FED
MATCHES = [
    ("sutton-o2-h2", CyclePreference.GAS_GENERATOR, ["CFG-J2-230K"]),
    ("sutton-o2-h2", CyclePreference.EXPANDER, ["CFG-RL10A-3-3A"]),        # OXYGEN, HYDROGEN
    ("sutton-o2-h2", CyclePreference.STAGED_COMBUSTION, ["CFG-LE7-H2-1990-REVIEW"]),
    ("sutton-o2-h2", CyclePreference.FULL_FLOW_STAGED_COMBUSTION, ["CFG-IPD"]),
    ("sutton-o2-rp1", CyclePreference.GAS_GENERATOR, ["CFG-F1", "CFG-H1-188K-SA10"]),
    ("sutton-o2-rp1", CyclePreference.STAGED_COMBUSTION, []),     # RD-170 records KEROSENE
    ("sutton-nto-a50", CyclePreference.GAS_GENERATOR, ["CFG-LR87-AJ-11-T3E"]),
    ("sutton-o2-ch4", CyclePreference.GAS_GENERATOR, []),         # no methane token mapped
    ("sutton-nto-mmh", CyclePreference.GAS_GENERATOR, []),
    ("sutton-f2-h2", CyclePreference.GAS_GENERATOR, []),          # every other pair: none
]


@pytest.mark.parametrize("pair, cycle, expected", MATCHES)
def test_the_mapping_table_against_the_catalog(full, catalog, pair, cycle, expected):
    context = service.database_context(_as(record(full), pair, P, cycle), catalog)
    assert context["open"] == ""
    assert [m["configurationId"] for m in context["matches"]] == expected
    for match in context["matches"]:
        assert [v["label"] for v in match["values"]][:1] == ["Chamber pressure"]


def test_kerosene_and_tap_off_match_nothing(full, catalog):
    found = set()
    for pair in service.PAIR_TOKENS:
        for cycle in service.CYCLE_TOKENS:
            context = service.database_context(
                _as(record(full), pair, P, CyclePreference(cycle)), catalog)
            found |= {m["configurationId"] for m in context["matches"]}
    assert "CFG-J2S" not in found                 # TAP_OFF
    assert not any("RD-170" in c for c in found)  # KEROSENE


def test_open_choices_form_no_list_and_the_coverage_counts_the_catalog(full, catalog):
    r = record(full)
    auto = service.database_context(_as(r, "sutton-o2-h2", FeedArchitecture.AUTO, None), catalog)
    assert auto["open"] == "feed architecture open in LIQ-2" and auto["matches"] == []
    cycle_open = service.database_context(_as(r, "sutton-o2-h2", P, CyclePreference.AUTO),
                                          catalog)
    assert cycle_open["open"] == "cycle open in LIQ-2" and cycle_open["matches"] == []
    n = len(catalog.entries())
    assert cycle_open["coverage"] == (f"8 of {n} configurations record a pair and a cycle; "
                                      "the others are not considered.")
    fed = service.database_context(_as(r, "sutton-o2-h2", FeedArchitecture.PRESSURE_FED, None),
                                   catalog)
    assert fed["open"] == "" and fed["matches"] == []
    assert "feed architecture" in fed["coverage"]


def test_the_context_is_not_part_of_the_record(full, catalog):
    r = record(full)
    service.database_context(r, catalog)
    assert "CFG-" not in r.to_json()


# ===========================================================================
# 9. round trip
# ===========================================================================

def test_the_record_round_trips(full):
    for r in (record(full), before_liq13(record(full))):
        loaded = ConceptRecord.from_json(r.to_json())
        assert loaded == r and loaded.fingerprint == r.fingerprint


def test_unknown_schema_version_or_a_hand_edit_is_refused(full):
    payload = json.loads(record(full).to_json())
    for change in ({"schema": "rocketforge.other"}, {"version": 5}, {"version": 8}):
        with pytest.raises(RequirementFormatError):
            ConceptRecord.from_dict({**payload, **change})
    edited = json.loads(json.dumps(payload))
    edited["rows"][0]["value"] = 1.0
    with pytest.raises(RequirementFormatError):
        ConceptRecord.from_dict(edited)
    assert payload["schema"] == CONCEPT_SCHEMA


# ===========================================================================
# presentation
# ===========================================================================

def test_ledger_rows_pair_the_branches_and_keep_every_group(full):
    rows = service.ledger_rows(record(full))
    assert [r["groupTitle"] for r in rows if r["firstInGroup"]] == [
        "Requirement and choice", "Thrust chamber and nozzle", "Injector and feed pressure",
        "Cycle and power", "Cooling", "Energy and pressure at the injector",
        "Mass and envelope"]
    drop = next(r for r in rows if r["rowKey"] == "injector.pressure_drop")
    assert drop["branched"] and drop["oxValue"] == "20.0000" and drop["fuelValue"] == "15.0000"
    assert drop["rowUnit"] == "bar"
    angle = next(r for r in rows if r["rowKey"] == "chamber.converging_half_angle")
    assert angle["rowValue"] == "25" and angle["rowUnit"] == "°"
    keys = [r["rowKey"] for r in rows]
    assert len(keys) == len(set(keys))
