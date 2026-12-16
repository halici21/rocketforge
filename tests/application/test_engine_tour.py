"""The steps, explanations and stream rows of the cycle drawing
(``docs/engineering/design/ENGINE_CONCEPT_ANIMATION.md`` §9.1 to §9.4)."""

from __future__ import annotations

import pathlib
import re

import pytest

import test_engine_schematic as schematic_tests  # noqa: E402  (same directory)
from test_engine_schematic import (  # noqa: E402, F401  (fixtures)
    every_record,
    expander,
    full_flow,
    ideal_coolant,
    on_edge,
    staged,
    through,
)

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_schematic_service as schematic
from rocketforge.application.analysis import engine_tour_service as tour
from rocketforge.engine.concept import RowState

DESIGN = pathlib.Path(__file__).resolve().parents[2] / "docs" / "engineering" / "design"
ROTATING = (schematic.GAS_GENERATOR, schematic.STAGED, schematic.FULL_FLOW)
LESSONS = [(schematic.PRESSURE_FED, c, "fuel") for c in ("", "fuel", "oxidiser")]
LESSONS += [(schematic.EXPANDER, c, "fuel") for c in ("fuel", "oxidiser")]
LESSONS += [(cycle, c, d) for cycle in ROTATING for c in ("", "fuel", "oxidiser")
            for d in (("fuel", "oxidiser") if cycle == schematic.STAGED else ("fuel",))]


@pytest.fixture(params=LESSONS, ids=lambda p: "-".join(x or "none" for x in p))
def lesson(request):
    return schematic.lesson(*request.param)


def everything(t: tour.Tour) -> list[tour.Stop]:
    return [t.whole, *t.steps, *t.picks.values()]


# ===========================================================================
# one topology (§9.1)
# ===========================================================================

def test_a_lesson_is_the_records_own_topology(every_record):
    compared = 0
    for name, r in every_record.items():
        top, choices = schematic.topology(r), schematic.choices_of(r)
        if top.cycle == "open" or (top.cycle == schematic.STAGED and not (choices.direct and choices.drive)):
            continue                          # a lesson has no open row and always a direct line
        cycle = schematic.PRESSURE_FED if top.cycle == schematic.PRESSURE_FED else choices.cycle
        if cycle == schematic.EXPANDER and not choices.coolant:
            continue
        taught = schematic.lesson(cycle, choices.coolant, choices.drive or "fuel")
        assert [(c.key, c.title, c.kind) for c in taught.components] == \
               [(c.key, c.title, c.kind) for c in top.components], name
        assert taught.links == top.links, name
        compared += 1
    assert compared >= 8


def test_a_lesson_holds_no_value(lesson):
    assert not any(c.values for c in lesson.components)
    assert not lesson.notes
    assert schematic.layout(lesson)["values"] == []
    assert not any(stop.values for stop in everything(tour.cycle_tour(lesson, None)))


@pytest.mark.parametrize("cycle, coolant, drive", [
    ("tap_off", "", "fuel"), (schematic.EXPANDER, "", "fuel"),
    (schematic.STAGED, "water", "fuel"), (schematic.STAGED, "", "")])
def test_a_lesson_that_has_no_model_is_refused(cycle, coolant, drive):
    with pytest.raises(ValueError):
        schematic.lesson(cycle, coolant, drive)


def test_every_lesson_layout_is_readable(lesson):
    plan = schematic.layout(lesson)
    boxes = {b["boxKey"]: b for b in plan["boxes"]}
    items = list(boxes.values())
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            assert (a["bx"] + a["bw"] <= b["bx"] + 0.01 or b["bx"] + b["bw"] <= a["bx"] + 0.01
                    or a["by"] + a["bh"] <= b["by"] + 0.01
                    or b["by"] + b["bh"] <= a["by"] + 0.01), (a["boxKey"], b["boxKey"])
    for line in plan["lines"]:
        source, rest = line["lineKey"].split(">")
        target = rest.split(":")[0]
        points = line["points"]
        assert on_edge(points[0], boxes[source]) and on_edge(points[-1], boxes[target]), line
        for key, box in boxes.items():
            assert not any(through(p, q, box) for p, q in zip(points, points[1:])), \
                (line["lineKey"], key)


# ===========================================================================
# steps (§9.2)
# ===========================================================================

def check_steps(top: schematic.Topology, t: tour.Tour) -> None:
    keys = {c.key for c in top.components} | {k.key for k in top.links}
    lit = [set(s.lit) for s in t.steps]
    assert t.steps and all(lit)
    assert set().union(*lit) == keys, "a part or a stream that no step shows"
    assert set(t.picks) == keys
    for key, stop in t.picks.items():
        assert key in stop.lit and set(stop.lit) <= keys
    assert len({s.title for s in t.steps}) == len(t.steps)


def test_every_part_and_stream_is_in_a_step(lesson):
    check_steps(lesson, tour.cycle_tour(lesson, None))


def test_every_recorded_part_and_stream_is_in_a_step(every_record):
    for name, r in every_record.items():
        top = schematic.topology(r)
        if top.cycle == "open" or (top.cycle == schematic.EXPANDER and not top.coolant):
            t = tour.cycle_tour(top, r)        # the parts past the open row have no step
            keys = {c.key for c in top.components} | {k.key for k in top.links}
            assert all(set(s.lit) <= keys for s in t.steps), name
            assert set(t.picks) == keys
            continue
        check_steps(top, tour.cycle_tour(top, r))


def test_no_text_holds_a_number(lesson, every_record):
    """Chemistry and subscripts stand only in a relation, which is quoted."""
    tours = [tour.cycle_tour(lesson, None)]
    tours += [tour.cycle_tour(schematic.topology(r), r) for r in every_record.values()]
    for t in tours:
        for stop in everything(t):
            assert stop.title and stop.text.endswith("."), stop
            assert not re.search(r"\d", stop.title + stop.text), stop
            for sentence in re.split(r"(?<=[.:])\s", stop.text):
                assert len(sentence.split()) <= 32, sentence


def test_every_relation_names_a_section_that_exists(lesson):
    for stop in everything(tour.cycle_tour(lesson, None)):
        assert bool(stop.relation) == bool(stop.source), stop
        if not stop.source:
            continue
        number, _, section = stop.source.partition(" §")
        files = list(DESIGN.glob(number.replace("-", "") + "_*.md"))
        assert len(files) == 1, stop.source
        if section:
            assert re.search(rf"^#+ {re.escape(section)}[ .]", files[0].read_text("utf-8"),
                             re.MULTILINE), stop.source


def test_a_step_never_names_what_the_cycle_lacks(lesson):
    words = {"kick pump": "kick", "jacket": "jacket", "preburner": "burner", "dumped.": "",
             "gas generator": "burner"}
    kinds = {c.key.partition(".")[0] for c in lesson.components}
    for stop in tour.cycle_tour(lesson, None).steps:
        for word, part in words.items():
            if part and word in (stop.title + " " + stop.text).lower():
                assert part in kinds, (word, stop)


# ===========================================================================
# values (§9.3)
# ===========================================================================

def test_every_value_is_the_ledgers_row(every_record):
    shown = 0
    for name, r in every_record.items():
        for key, stop in tour.cycle_tour(schematic.topology(r), r).picks.items():
            for v in stop.values:
                row = r.row(v.row_id)
                assert row is not None, (name, key, v.row_id)
                assert row.state is not RowState.NOT_APPLICABLE, (name, key, v.row_id)
                want = service.display_value(row) if row.known else service.state_word(row)
                assert v.text == want and v.state == service.state_word(row)
                shown += row.known
    assert shown > 100


#: streams whose flow the ledger has, written by hand from LIQ-8 §3 and LIQ-10 §4
FLOWS = {
    "supply.fuel>pump.fuel:fuel": "cycle.pump_flow.fuel",
    "turbine>exhaust:gas": "cycle.turbine_flow",
    "jacket>turbine:fuel": "cycle.turbine_flow",
    "turbine>injector:fuel": "cycle.turbine_flow",
    "turbine.fuel>injector:gas": "cycle.turbine_flow.fuel",
    "kick>burner:oxidiser": "cycle.kick_pump_flow.oxidiser",
    "pump.fuel>jacket:fuel": "cooling.coolant_flow",
    "jacket>injector:oxidiser": "cooling.coolant_flow",
}


def test_the_flow_of_a_stream_is_its_own_row(every_record):
    seen = set()
    for r in every_record.values():
        top = schematic.topology(r)
        if top.cycle not in (schematic.PRESSURE_FED, schematic.GAS_GENERATOR) and any(
                k.key == "jacket>injector:oxidiser" for k in top.links):
            continue                           # there the jacket feeds more than the injector
        for link in top.links:
            rows, note = tour.stream_rows(top, link)
            flows = [row_id for short, row_id in rows if short == "Flow"]
            assert bool(note) != bool(flows) or link.kind in ("shaft", "heat"), link.key
            if link.key in FLOWS:
                assert flows == [FLOWS[link.key]], link.key
                seen.add(link.key)
    assert seen == set(FLOWS)


def test_a_stream_without_a_row_says_so(every_record):
    """A staged engine's pump sends its flow three ways; the ledger has one of them."""
    r = next(r for r in every_record.values() if schematic.topology(r).drive == "fuel"
             and schematic.topology(r).cycle == schematic.STAGED
             and not schematic.topology(r).coolant)
    picks = tour.cycle_tour(schematic.topology(r), r).picks
    assert tour.NO_FLOW_ROW in picks["pump.fuel>burner:fuel"].text
    assert all(v.short != "Flow" for v in picks["pump.fuel>burner:fuel"].values)


def test_the_chamber_flow_is_the_whole_stream_into_the_injector(stub_gateway):
    """Gas generator: pump flow = chamber branch flow + drive share (LIQ-8 §3.1)."""
    r = schematic_tests.recorded(
        schematic_tests.FeedArchitecture.PUMP_FED, schematic_tests.CyclePreference.GAS_GENERATOR,
        schematic_tests.ConceptInputs(power=schematic_tests.GG))
    rows, _note = tour.stream_rows(schematic.topology(r), next(
        k for k in schematic.topology(r).links if k.key == "pump.fuel>injector:fuel"))
    assert dict(rows)["Flow"] == "chamber.fuel_mass_flow"
    assert r.row("cycle.pump_flow.fuel").value > r.row("chamber.fuel_mass_flow").value


# ===========================================================================
# marks (§9.4) and the comparison (§3)
# ===========================================================================

def test_every_stream_has_the_same_mark_spacing(lesson):
    for line in schematic.layout(lesson)["lines"]:
        if line["lineKind"] == "shaft":
            assert line["markCount"] == 0
            continue
        length = schematic.polyline_length(line["points"])
        spacing = length / line["markCount"]
        # one mark more or less is the rounding; a long line is within a few percent
        assert line["markCount"] >= 1
        assert abs(length / schematic.MARK_SPACING - line["markCount"]) <= 0.85, line["lineKey"]
        if line["markCount"] >= 5:
            assert spacing == pytest.approx(schematic.MARK_SPACING, rel=0.17)


def test_a_shaft_symbol_stands_clear_of_every_other_line(every_record):
    """Half a symbol is 8 px; a fuel line that turns back crosses the shaft's middle."""
    for name, r in every_record.items():
        lines = schematic.layout(schematic.topology(r))["lines"]
        for shaft in (k for k in lines if k["lineKind"] == "shaft"):
            spot = {"bx": shaft["midX"] - 8, "by": shaft["midY"] - 8, "bw": 16, "bh": 16}
            for other in lines:
                if other is not shaft:
                    assert not any(through(p, q, spot) for p, q
                                   in zip(other["points"], other["points"][1:])), \
                        (name, shaft["lineKey"], other["lineKey"])


def test_the_comparison_is_counted_from_the_drawings():
    rows = {r["cycleKey"]: r for r in tour.comparison()}
    assert list(rows) == [key for key, _ in tour.CYCLES]
    counted = {k: (r["pumpCount"], r["turbineCount"], r["burnerCount"]) for k, r in rows.items()}
    assert counted == {                        # by hand: LIQ-8 and LIQ-10 §3
        schematic.PRESSURE_FED: ("0", "0", "0"), schematic.GAS_GENERATOR: ("2", "1", "1"),
        schematic.EXPANDER: ("2", "1", "0"), schematic.STAGED: ("3", "1", "1"),
        schematic.FULL_FLOW: ("2", "2", "2")}
    for key, _title in tour.CYCLES:
        top = schematic.lesson(key, "fuel" if key == schematic.EXPANDER else "")
        dumped = any(c.kind == "exhaust" for c in top.components)
        assert (rows[key]["exhaustTo"] == "Dumped") == dumped
