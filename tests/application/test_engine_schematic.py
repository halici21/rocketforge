"""LIQ-12: the cycle schematic of a recorded concept (``LIQ12_CYCLE_SCHEMATIC.md`` §8).

The streams of each cycle are written here by hand from the LIQ-8 and LIQ-10
equations, not read from the service. Every value on the drawing is compared
with the ledger's own row. The geometry is checked for what a reader would see:
no overlap, no line through a box, every line starting and ending on its boxes.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

import test_engine_closed_cycle as closed_tests  # noqa: E402  (same directory)
import test_engine_concept as concept_tests  # noqa: E402
from test_engine_closed_cycle import (  # noqa: E402, F401  (fixtures)
    COOLING,
    PUMPS,
    RICH,
    TWO,
    expander,
    full_flow,
    ideal_coolant,
    staged,
)

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_schematic_service as schematic
from rocketforge.engine.concept import ConceptInputs, ConceptRecord, RowState
from rocketforge.engine.requirement import CyclePreference, FeedArchitecture

OX_COOLING = replace(COOLING, coolant="oxidiser")
GG = replace(PUMPS, drive_mixture_ratio=0.35, drive_pressure=80e5, turbine_pressure_ratio=16.0,
             exhaust_impulse=150.0)


def recorded(feed, cycle=None, inputs=ConceptInputs()) -> ConceptRecord:
    requirement = replace(concept_tests.BASE, feed=feed, cycle=cycle)
    return concept_tests.record(concept_tests.chain(requirement, with_feed=False), inputs)


def streams(record: ConceptRecord) -> set[str]:
    """``a > b`` per stream; shafts as ``a = b`` and heat as ``a ~ b``."""
    sign = {"shaft": "=", "heat": "~"}
    return {f"{k.source} {sign.get(k.kind, '>')} {k.target}"
            for k in schematic.topology(record).links}


def kinds(record: ConceptRecord) -> dict[str, str]:
    return {f"{k.source} > {k.target}": k.kind for k in schematic.topology(record).links
            if k.kind not in ("shaft", "heat")}


def components(record: ConceptRecord) -> list[str]:
    return [c.key for c in schematic.topology(record).components]


CHAMBER = {"injector", "chamber", "nozzle"}
SUPPLIES = {"supply.oxidiser", "supply.fuel"}
PUMP_BOXES = {"pump.oxidiser", "pump.fuel"}
SUCTION = {"supply.oxidiser > pump.oxidiser", "supply.fuel > pump.fuel"}
ONE_SHAFT = {"turbine = pump.oxidiser", "turbine = pump.fuel"}


# ===========================================================================
# 1. topology, by hand (§3.1)
# ===========================================================================

@pytest.mark.parametrize("coolant, want", [
    (None, {"supply.oxidiser > injector", "supply.fuel > injector"}),
    ("fuel", {"supply.oxidiser > injector", "supply.fuel > jacket", "jacket > injector",
              "chamber ~ jacket"}),
    ("oxidiser", {"supply.oxidiser > jacket", "jacket > injector", "supply.fuel > injector",
                  "chamber ~ jacket"})])
def test_pressure_fed(stub_gateway, coolant, want):
    r = recorded(FeedArchitecture.PRESSURE_FED,
                 inputs=ConceptInputs(cooling=replace(COOLING, coolant=coolant)))
    assert streams(r) == want
    assert set(components(r)) == CHAMBER | SUPPLIES | ({"jacket"} if coolant else set())


GG_STREAMS = SUCTION | ONE_SHAFT | {
    "pump.oxidiser > burner", "pump.fuel > burner", "burner > turbine", "turbine > exhaust"}


@pytest.mark.parametrize("coolant, want", [
    (None, {"pump.oxidiser > injector", "pump.fuel > injector"}),
    ("fuel", {"pump.oxidiser > injector", "pump.fuel > jacket", "jacket > injector",
              "chamber ~ jacket"}),
    ("oxidiser", {"pump.oxidiser > jacket", "pump.fuel > injector", "jacket > injector",
                  "chamber ~ jacket"})])
def test_gas_generator(stub_gateway, coolant, want):
    r = recorded(FeedArchitecture.PUMP_FED, CyclePreference.GAS_GENERATOR,
                 ConceptInputs(power=GG, cooling=replace(COOLING, coolant=coolant)))
    assert streams(r) == GG_STREAMS | want
    assert set(components(r)) == (CHAMBER | SUPPLIES | PUMP_BOXES
                                  | {"burner", "turbine", "exhaust"}
                                  | ({"jacket"} if coolant else set()))
    assert kinds(r)["turbine > exhaust"] == "gas"


@pytest.mark.parametrize("coolant, other", [("fuel", "oxidiser"), ("oxidiser", "fuel")])
def test_expander(expander, coolant, other):
    r = closed_tests.recorded(expander, PUMPS, replace(COOLING, coolant=coolant))
    assert streams(r) == SUCTION | ONE_SHAFT | {
        f"pump.{other} > injector", f"pump.{coolant} > jacket", "jacket > turbine",
        "turbine > injector", "jacket > injector", "chamber ~ jacket"}
    # no combustion upstream of the turbine: the stream keeps its propellant
    assert {kinds(r)[k] for k in ("jacket > turbine", "turbine > injector",
                                  "jacket > injector")} == {coolant}
    assert "burner" not in components(r) and "exhaust" not in components(r)


@pytest.mark.parametrize("ratio, drive, minor", [(0.35, "fuel", "oxidiser"),
                                                 (10.0, "oxidiser", "fuel")])
@pytest.mark.parametrize("share, direct", [(0.8, True), (1.0, False)])
@pytest.mark.parametrize("coolant", [None, "fuel", "oxidiser"])
def test_staged(staged, ratio, drive, minor, share, direct, coolant):
    r = closed_tests.recorded(
        staged, replace(RICH, drive_mixture_ratio=ratio, preburner_share=share),
        replace(COOLING, coolant=coolant))
    want = SUCTION | ONE_SHAFT | {f"pump.{minor} = kick", "kick > burner", "burner > turbine",
                                  "turbine > injector"}
    # every stream of the cooled branch has passed the jacket (LIQ-10 adds its loss to each)
    from_minor = "jacket" if coolant == minor else f"pump.{minor}"
    from_drive = "jacket" if coolant == drive else f"pump.{drive}"
    want |= {f"{from_minor} > injector", f"{from_minor} > kick", f"{from_drive} > burner"}
    if direct:
        want |= {f"{from_drive} > injector"}
    if coolant:
        want |= {f"pump.{coolant} > jacket", "chamber ~ jacket"}
    assert streams(r) == want
    top = schematic.topology(r)
    assert top.drive == drive
    assert top.component("kick").title == f"{minor.capitalize()} kick pump"


@pytest.mark.parametrize("coolant", [None, "fuel", "oxidiser"])
def test_full_flow(full_flow, coolant):
    r = closed_tests.recorded(full_flow, TWO, replace(COOLING, coolant=coolant))
    want = SUCTION | {"turbine.oxidiser = pump.oxidiser", "turbine.fuel = pump.fuel",
                      "burner.oxidiser > turbine.oxidiser", "burner.fuel > turbine.fuel",
                      "turbine.oxidiser > injector", "turbine.fuel > injector"}
    for b in ("oxidiser", "fuel"):
        source = "jacket" if b == coolant else f"pump.{b}"
        want |= {f"{source} > burner.oxidiser", f"{source} > burner.fuel"}
        if b == coolant:
            want |= {f"pump.{b} > jacket", "chamber ~ jacket"}
    assert streams(r) == want
    assert "kick" not in components(r)


def test_no_component_without_a_model(every_record):
    """The boxes are exactly the §3 table's, and none of what it says is not drawn."""
    known = {"supply", "pump", "burner", "turbine", "jacket", "exhaust", "injector", "chamber",
             "nozzle"}
    for name, r in every_record.items():
        for c in schematic.topology(r).components:
            assert c.kind in known, (name, c.key)
            assert c.values, (name, c.key)
            for word in ("tank", "valve", "regulator", "igniter", "boost", "gear", "duct"):
                assert word not in c.title.lower(), (name, c.title)


# ===========================================================================
# 2. open topologies (§3.2)
# ===========================================================================

def test_an_open_feed_draws_only_the_thrust_chamber(stub_gateway):
    r = recorded(FeedArchitecture.AUTO)
    assert set(components(r)) == CHAMBER and streams(r) == set()
    notes = schematic.topology(r).notes
    assert any("feed architecture open in LIQ-2" in n for n in notes)


def test_an_open_cycle_draws_pumps_without_their_lines(stub_gateway):
    r = recorded(FeedArchitecture.PUMP_FED, CyclePreference.AUTO,
                 ConceptInputs(cooling=COOLING))
    assert set(components(r)) == CHAMBER | SUPPLIES | PUMP_BOXES
    assert streams(r) == SUCTION
    notes = " ".join(schematic.topology(r).notes)
    assert "cycle open in LIQ-2" in notes and "the coolant is the fuel" in notes
    # LIQ-6's required pressure is a pump's discharge in a gas-generator engine only (LIQ-8 P3)
    for b in ("oxidiser", "fuel"):
        assert {v.mark for v in schematic.topology(r).component(f"pump.{b}").values} == {"U"}


def test_the_discharge_row_of_each_cycle(every_record):
    for name, r in every_record.items():
        pump = schematic.topology(r).component("pump.fuel")
        rows = [] if pump is None else [v.row_id for v in pump.values if v.short == "p out"]
        assert rows == ([] if name.startswith(("pressure fed", "open"))
                        else ["injector.required_pressure.fuel"] if name.startswith("gas")
                        else ["cycle.pump_discharge_pressure.fuel"]), name


def test_an_expander_without_a_coolant_leaves_its_feed_open(expander):
    r = closed_tests.recorded(expander, PUMPS)
    assert streams(r) == SUCTION | ONE_SHAFT | {"jacket > turbine", "turbine > injector",
                                                "jacket > injector", "chamber ~ jacket"}
    assert any("coolant not stated" in n for n in schematic.topology(r).notes)


@pytest.mark.parametrize("ratio", [None, 4.0])
def test_a_staged_engine_with_an_open_side(staged, ratio):
    if ratio is not None:                                  # on the chamber's own O/F: no rich side
        ratio = staged.sizing.definition.point.oxidiser_fuel_ratio
    r = closed_tests.recorded(staged, replace(RICH, drive_mixture_ratio=ratio), COOLING)
    assert streams(r) == SUCTION | ONE_SHAFT | {
        "pump.oxidiser > burner", "pump.fuel > burner", "burner > turbine", "turbine > injector"}
    assert "kick" not in components(r) and "jacket" not in components(r)
    notes = " ".join(schematic.topology(r).notes)
    assert r.row("cycle.kick_pump_flow.fuel").reason in notes


def test_an_open_share_leaves_out_the_direct_line(staged):
    r = closed_tests.recorded(staged, replace(RICH, preburner_share=None))
    assert "pump.fuel > injector" not in streams(r)
    assert "pump.oxidiser > kick" in streams(r)            # the side is known
    assert any("share" in n and "direct fuel line" in n for n in schematic.topology(r).notes)


def test_a_share_of_the_coolant_is_named_not_drawn(stub_gateway):
    part = ConceptInputs(power=GG, cooling=replace(COOLING, coolant_share=0.4))
    r = recorded(FeedArchitecture.PUMP_FED, CyclePreference.GAS_GENERATOR, part)
    assert "pump.fuel > injector" not in streams(r)
    assert any("beside the jacket" in n for n in schematic.topology(r).notes)
    whole = recorded(FeedArchitecture.PUMP_FED, CyclePreference.GAS_GENERATOR,
                     ConceptInputs(power=GG, cooling=COOLING))
    assert not any("beside the jacket" in n for n in schematic.topology(whole).notes)


# ===========================================================================
# 3 and 4. parity with the ledger, and states (§4, §5)
# ===========================================================================

@pytest.fixture()
def every_record(staged, full_flow, expander):
    """Every cycle, with and without a jacket, and every open state."""
    out = {}
    for coolant in (None, "fuel", "oxidiser"):
        cooling = replace(COOLING, coolant=coolant)
        out[f"pressure fed, {coolant}"] = recorded(FeedArchitecture.PRESSURE_FED,
                                                   inputs=ConceptInputs(cooling=cooling))
        out[f"gas generator, {coolant}"] = recorded(
            FeedArchitecture.PUMP_FED, CyclePreference.GAS_GENERATOR,
            ConceptInputs(power=GG, cooling=cooling))
        out[f"expander, {coolant}"] = closed_tests.recorded(expander, PUMPS, cooling)
        for ratio in (0.35, 10.0, None):
            for share in (0.8, 1.0, None):
                out[f"staged {ratio} {share}, {coolant}"] = closed_tests.recorded(
                    staged, replace(RICH, drive_mixture_ratio=ratio, preburner_share=share),
                    cooling)
        out[f"full flow, {coolant}"] = closed_tests.recorded(full_flow, TWO, cooling)
    out["full flow, nothing stated"] = closed_tests.recorded(full_flow, PUMPS)
    out["open feed"] = recorded(FeedArchitecture.AUTO)
    out["open cycle"] = recorded(FeedArchitecture.PUMP_FED, CyclePreference.AUTO)
    return out


def test_every_value_is_the_ledgers(every_record):
    words = {"computed": ("Computed", "C"), "stated": ("Stated", "S"),
             "unresolved": ("Unresolved", "U"), "not_applicable": ("Not applicable", "N")}
    seen = set()
    for name, r in every_record.items():
        ledger = {x["rowKey"]: x for x in service.ledger_rows(r)}
        for c in schematic.topology(r).components:
            for v in c.values:
                row = r.row(v.row_id)
                assert row is not None, (name, v.row_id)
                line = ledger[f"{row.group}.{row.key}"]
                column = {"": "rowValue", "oxidiser": "oxValue", "fuel": "fuelValue"}[row.branch]
                state = {"": "rowState", "oxidiser": "oxState", "fuel": "fuelState"}[row.branch]
                word, mark = words[row.state.value]
                assert (v.state, v.mark) == (word, mark) == (line[state], mark), (name, v.row_id)
                assert v.source == row.source and v.label == row.label
                seen.add(row.state)
                if row.known:
                    assert (v.text, v.unit) == (line[column], line["rowUnit"]), (name, v.row_id)
                else:
                    assert (v.text, v.unit) == (word, ""), (name, v.row_id)
                    assert not any(ch.isdigit() for ch in v.text)
                    assert v.reason == row.reason and v.reason
    # no cycle puts a Not applicable row on its own drawing today; the next test draws one
    assert seen == {RowState.COMPUTED, RowState.STATED, RowState.UNRESOLVED}


def test_a_not_applicable_value_says_so_and_is_not_open(stub_gateway):
    r = recorded(FeedArchitecture.PUMP_FED, CyclePreference.GAS_GENERATOR, ConceptInputs(power=GG))
    key = "cycle.dumped_exhaust_penalty"
    changed = replace(r, rows=tuple(
        replace(x, state=RowState.NOT_APPLICABLE, value=None, reason="no exhaust")
        if x.id == key else x for x in r.rows))
    top = schematic.topology(changed)
    value = next(v for v in top.component("exhaust").values if v.row_id == key)
    assert (value.text, value.mark, value.state) == ("Not applicable", "N", "Not applicable")
    assert not any("Penalty" in x["openNames"] for x in schematic.open_values(top))


def test_every_open_value_has_its_reason_in_the_list(every_record):
    for name, r in every_record.items():
        top = schematic.topology(r)
        listed = {(n, x["openReason"]) for x in schematic.open_values(top)
                  for n in x["openNames"].split(", ")}
        want = {(f"{c.title} {v.short}", r.row(v.row_id).reason) for c in top.components
                for v in c.values if r.row(v.row_id).state is RowState.UNRESOLVED}
        assert listed == want, name


def test_a_row_the_record_lacks_is_said_not_left_out(stub_gateway):
    r = recorded(FeedArchitecture.PUMP_FED, CyclePreference.GAS_GENERATOR,
                 ConceptInputs(power=GG))
    cut = replace(r, rows=tuple(x for x in r.rows if x.key != "turbine_power"))
    turbine = schematic.topology(cut).component("turbine")
    value = next(v for v in turbine.values if v.row_id == "cycle.turbine_power")
    assert (value.text, value.mark, value.known) == ("Not in this record", "", False)
    assert any("Turbine Power" in x["openNames"] for x in
               schematic.open_values(schematic.topology(cut)))


# ===========================================================================
# 5. only the record
# ===========================================================================

def test_a_saved_record_draws_the_same(every_record):
    for name, r in every_record.items():
        again = ConceptRecord.from_json(json.dumps(json.loads(r.to_json())))
        assert schematic.topology(again) == schematic.topology(r), name
        assert (schematic.layout(schematic.topology(again))
                == schematic.layout(schematic.topology(r))), name


# ===========================================================================
# 6. geometry
# ===========================================================================

def on_edge(p, b) -> bool:
    x, y = p
    inside_x, inside_y = b["bx"] <= x <= b["bx"] + b["bw"], b["by"] <= y <= b["by"] + b["bh"]
    return ((inside_y and min(abs(x - b["bx"]), abs(x - b["bx"] - b["bw"])) < 1e-6)
            or (inside_x and min(abs(y - b["by"]), abs(y - b["by"] - b["bh"])) < 1e-6))


def through(a, c, b) -> bool:
    """Whether the segment a-c enters the inside of the box."""
    x0, x1 = sorted((a[0], c[0]))
    y0, y1 = sorted((a[1], c[1]))
    e = 0.5
    return (x0 < b["bx"] + b["bw"] - e and x1 > b["bx"] + e
            and y0 < b["by"] + b["bh"] - e and y1 > b["by"] + e)


def test_the_geometry_is_readable(every_record):
    for name, r in every_record.items():
        drawn = schematic.layout(schematic.topology(r))
        boxes = {b["boxKey"]: b for b in drawn["boxes"]}
        rows = list(boxes.values())
        for i, a in enumerate(rows):
            assert a["bx"] >= 0 and a["by"] >= 0, (name, a["boxKey"])
            assert a["bx"] + a["bw"] <= drawn["width"], (name, a["boxKey"])
            assert a["by"] + a["bh"] <= drawn["height"], (name, a["boxKey"])
            for b in rows[i + 1:]:
                apart = (a["bx"] + a["bw"] <= b["bx"] + 1e-6 or b["bx"] + b["bw"] <= a["bx"] + 1e-6
                         or a["by"] + a["bh"] <= b["by"] + 1e-6
                         or b["by"] + b["bh"] <= a["by"] + 1e-6)
                assert apart, (name, a["boxKey"], b["boxKey"])
        for v in drawn["values"]:
            b = boxes[v["boxKey"]]
            assert (b["by"] < v["by"] and v["by"] + v["bh"] <= b["by"] + b["bh"]
                    and v["bx"] == b["bx"] and v["bw"] == b["bw"]), (name, v["rowId"])
        for line in drawn["lines"]:
            ends, _kind = line["lineKey"].split(":")
            source, target = ends.split(">")
            points = line["points"]
            assert on_edge(points[0], boxes[source]), (name, line["lineKey"], points)
            assert on_edge(points[-1], boxes[target]), (name, line["lineKey"], points)
            for a, c in zip(points, points[1:]):
                assert (a[0] == c[0]) != (a[1] == c[1]), (name, line["lineKey"], points)
                for key, b in boxes.items():
                    assert not through(a, c, b), (name, line["lineKey"], key, a, c)
            assert bool(line["headPath"]) == (line["lineKind"] != "shaft")
        assert drawn["width"] <= 821, (name, drawn["width"])          # the view at 1366


def test_no_two_lines_run_on_top_of_each_other(every_record):
    for name, r in every_record.items():
        segments = [(line["lineKey"], *sorted((a, c)))
                    for line in schematic.layout(schematic.topology(r))["lines"]
                    for a, c in zip(line["points"], line["points"][1:])]
        for i, (key, a, b) in enumerate(segments):
            for other, c, d in segments[i + 1:]:
                if key == other:
                    continue
                for k in (0, 1):                           # same x, or same y, and overlapping
                    if a[k] == b[k] and c[k] == d[k] and abs(a[k] - c[k]) < 4:
                        low, high = max(a[1 - k], c[1 - k]), min(b[1 - k], d[1 - k])
                        assert high - low <= 1, (name, key, other, a, b, c, d)


def test_the_description_names_every_component_and_stream(every_record):
    for name, r in every_record.items():
        top = schematic.topology(r)
        text = schematic.describe(top)
        assert all(c.title in text for c in top.components), name
        assert text.count(" to ") >= len(top.links), name
        assert all(note in text for note in top.notes), name
