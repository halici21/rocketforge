"""The component scenes (``docs/engineering/design/ENGINE_CONCEPT_ANIMATION.md`` §6,
§4.3, §9.2, §9.3, §9.5 and §9.6)."""

from __future__ import annotations

import math
import re
from dataclasses import replace

import pytest

import test_engine_channel as channel_tests  # noqa: E402  (same directory)
import test_engine_contour as contour_tests  # noqa: E402
import test_engine_envelope as envelope_tests  # noqa: E402
from test_engine_envelope import engine  # noqa: E402, F401  (fixtures)
from test_engine_schematic import (  # noqa: E402, F401
    every_record,
    expander,
    full_flow,
    ideal_coolant,
    staged,
    through,
)
from test_engine_tour import DESIGN, LESSONS, everything  # noqa: E402

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import engine_animation_controller as controller
from rocketforge.application.analysis import engine_scene_service as scenes
from rocketforge.application.analysis import engine_schematic_service as schematic
from rocketforge.engine.concept import ConceptRecord, RowState
from rocketforge.engine.contour import ContourInputs
from rocketforge.engineering.nozzle_contour import bell_wall, conical_wall

KEYS = [key for key, _title in scenes.SCENES]
NO_TURBINE = (schematic.PRESSURE_FED, schematic.OPEN)


#: Names that stand over bars or a drawn part, not over rows.
BARE_NAMES = {"Power on the shaft, all bars on one scale", "Oxidiser over fuel, by mass",
              "Cooling jacket"}


def scene_of(record: ConceptRecord, key: str) -> scenes.Scene:
    return scenes.scene(key, schematic.topology(record), record)


@pytest.fixture()
def contours(engine):
    """Records with a LIQ-14 contour: whole, sharp, one half, and refused."""
    c = contour_tests
    allowed = {"radial_allowance": 0.1}
    bell, cone = replace(c.BELL, **allowed), replace(c.CONE, **allowed)
    return {
        "contour bell": c.recorded(engine, envelope=bell),
        "contour cone": c.recorded(engine, envelope=cone),
        "contour sharp cone": c.recorded(engine, c.SHARP, cone),
        "contour behind": c.recorded(engine, replace(c.CONTOUR, upstream_radius=None), bell),
        "contour ahead": c.recorded(engine, ContourInputs(upstream_radius=1.0), bell),
        "contour refused": c.recorded(engine, replace(c.CONTOUR, exit_angle=29.0 * c.DEG), bell),
    }


@pytest.fixture()
def channelled(stub_gateway):
    return channel_tests.recorded(channel_tests.concept_tests.chain(
        with_feed=False, fuel=channel_tests.with_jacket(channel_tests.concept_tests.FUEL)))


@pytest.fixture()
def recorded_scenes(every_record, engine, contours, channelled):
    records = {**every_record, **contours, "channel": channelled,
               "bell": envelope_tests.recorded(engine, envelope_tests.BELL),
               "cone": envelope_tests.recorded(engine, envelope_tests.CONE)}
    return [(f"{name}/{key}", record, scene_of(record, key))
            for name, record in records.items() for key in KEYS]


@pytest.fixture()
def lesson_scenes():
    return [(f"{choice}/{key}", scenes.scene(key, schematic.lesson(*choice), None))
            for choice in LESSONS for key in KEYS]


@pytest.fixture()
def all_scenes(recorded_scenes, lesson_scenes):
    return [(name, s) for name, _r, s in recorded_scenes] + lesson_scenes


def extent(path: str) -> tuple[float, float, float, float]:
    """Left, top, right, bottom of a path of straight segments."""
    numbers = [float(n) for n in re.findall(r"-?\d+\.\d+", path)]
    xs, ys = numbers[0::2], numbers[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def shapes(s: scenes.Scene, part: str, **look) -> list[tuple[float, float, float, float]]:
    return [extent(x["shapePath"]) for x in s.plan["shapes"]
            if x["partKey"] == part and all(x[k] == v for k, v in look.items())]


def value(r: ConceptRecord, row_id: str) -> float:
    row = r.row(row_id)
    assert row is not None and row.known, row_id
    return row.value


# ===========================================================================
# which scene exists
# ===========================================================================

def test_a_part_the_engine_lacks_has_no_scene_and_a_reason(every_record):
    seen = set()
    for name, r in every_record.items():
        top = schematic.topology(r)
        for key in KEYS:
            s = scene_of(r, key)
            lacks = (key in ("turbopump", "drive") and top.cycle in NO_TURBINE
                     or key == "cooling" and not top.coolant
                     or key == "drive" and top.cycle == schematic.EXPANDER and not top.coolant)
            assert bool(s.missing) == lacks, (name, key)
            assert bool(s.plan) != lacks and bool(s.tour.steps) != lacks
            if lacks:
                if key == "cooling" or top.cycle == schematic.EXPANDER:
                    assert "not state" in s.missing, name
                assert s.tour.whole.text == s.missing and s.missing.endswith(".")
                seen.add(key)
            else:
                assert s.honesty
    assert seen == {"turbopump", "drive", "cooling"}


def test_a_chamber_without_its_lengths_has_no_section(every_record):
    """No dimension is filled in: the four section scenes go, with the ledger's reason."""
    r = next(x for x in every_record.values() if schematic.topology(x).coolant)
    rows = tuple(replace(row, state=RowState.UNRESOLVED, value=None, reason="no length was stated")
                 if row.id == "chamber.cylinder_length" else row for row in r.rows)
    broken = replace(r, rows=rows)
    assert scenes.section_of(r) is not None and scenes.section_of(broken) is None
    for key in ("cooling", "chamber", "nozzle", "envelope"):
        assert scene_of(broken, key).missing == "No section is drawn: no length was stated."


# ===========================================================================
# steps and words (§9.2)
# ===========================================================================

def parts(s: scenes.Scene) -> set[str]:
    return {x["partKey"] for k in ("shapes", "lines", "wheels", "texts") for x in s.plan[k]} - {""}


def test_every_part_can_be_picked_and_is_in_a_step(all_scenes):
    for name, s in all_scenes:
        if s.missing:
            continue
        drawn = parts(s)
        # the bars have no step when a power is open: their text says why
        no_bars = {"balance"} if "balance" in drawn and not any(
            x["partKey"] == "balance" for x in s.plan["shapes"]) else set()
        stepped = {key for step in s.tour.steps for key in step.lit}
        assert drawn - no_bars <= stepped <= drawn, (name, drawn ^ stepped)
        assert drawn <= {k for p in s.tour.picks.values() for k in p.lit}, name
        for key, stop in s.tour.picks.items():
            assert key in stop.lit and set(stop.lit) <= drawn, (name, key, set(stop.lit) - drawn)
        assert {b["boxKey"] for b in s.plan["boxes"]} <= set(s.tour.picks), name
        assert all(b["boxTitle"] == s.tour.picks[b["boxKey"]].title for b in s.plan["boxes"])


def test_the_words_hold_no_number_and_name_their_document(all_scenes):
    for name, s in all_scenes:
        for stop in everything(s.tour):
            if s.missing:
                continue
            assert stop.title and stop.text.endswith("."), (name, stop)
            assert not re.search(r"\d", stop.title + stop.text), (name, stop)
            assert all(len(x.split()) <= 32 for x in re.split(r"(?<=[.:])\s", stop.text)), stop
            assert bool(stop.relation) == bool(stop.source), stop
            if stop.source:
                number, _, section = stop.source.partition(" §")
                files = list(DESIGN.glob(number.replace("-", "") + "_*.md"))
                assert len(files) == 1, stop.source
                assert not section or re.search(rf"^#+ {re.escape(section)}[ .]",
                                                files[0].read_text("utf-8"), re.MULTILINE), stop


# ===========================================================================
# values (§9.3)
# ===========================================================================

def test_every_value_is_the_ledgers_row(recorded_scenes):
    shown = 0
    for name, r, s in recorded_scenes:
        rows = [(t["rowId"], t["textValue"], t["textKnown"]) for t in s.plan.get("texts", ())
                if t["rowId"]]
        rows += [(v.row_id, v.text, v.known) for p in s.tour.picks.values() for v in p.values]
        for row_id, text, known in rows:
            row = r.row(row_id)
            assert row is not None and known == row.known, (name, row_id)
            assert text == (service.display_value(row) if row.known
                            else service.state_word(row)), (name, row_id)
            shown += known
    assert shown > 1000


def test_a_lesson_has_no_value_no_bar_and_the_fixed_outline(lesson_scenes):
    for name, s in lesson_scenes:
        if s.missing:
            continue
        assert not any(t["rowId"] or t["textValue"] for t in s.plan["texts"]), name
        assert not any(p.values for p in s.tour.picks.values()), name
        assert not re.search(r"\d", " ".join(t["textLabel"] for t in s.plan["texts"])), name
        assert not {"balance", "ratio"} & parts(s), name
        if s.key in ("cooling", "chamber", "nozzle", "envelope"):
            assert s.honesty.startswith("ILLUSTRATIVE OUTLINE"), name
        else:
            assert s.honesty.startswith("SCHEMATIC"), name


# ===========================================================================
# lengths that are scaled by a value (§9.5, §4.3)
# ===========================================================================

def test_the_power_bars_are_in_the_ratio_of_the_rows(every_record):
    compared = 0
    for name, r in every_record.items():
        s = scene_of(r, "turbopump")
        bars = [] if s.missing else shapes(s, "balance")
        if not bars:
            continue
        top = schematic.topology(r)
        sides = (".oxidiser", ".fuel") if top.cycle == schematic.FULL_FLOW else ("",)
        turbine = [value(r, f"cycle.turbine_power{t}") for t in sides]
        efficiency = value(r, "cycle.mechanical_efficiency")
        width = [right - left for left, _t, right, _b in bars]
        scale = scenes.BAR_LENGTH / max(turbine)
        at = 0
        for side, power in zip(sides, turbine):
            assert width[at] == pytest.approx(power * efficiency * scale, abs=0.02), name
            assert width[at + 1] == pytest.approx(power * (1 - efficiency) * scale, abs=0.02), name
            if side:
                pumps = [value(r, f"cycle.pump_power{side}")]
            else:
                pumps = [value(r, f"cycle.pump_power.{b}") for b in ("oxidiser", "fuel")]
                if top.component("kick"):
                    kick = value(r, "cycle.kick_pump_power." +
                                 ("oxidiser" if top.drive == "fuel" else "fuel"))
                    pumps = [kick, *pumps] if top.drive == "fuel" else [*pumps, kick]
            at += 2
            for pump in pumps:
                assert width[at] == pytest.approx(pump * scale, abs=0.02), name
                at += 1
            # LIQ-8 §3.3: what the eye compares is the balance itself
            assert sum(pumps) == pytest.approx(power * efficiency, rel=1e-4), name
        assert at == len(width)
        compared += 1
    assert compared >= 8


def test_an_open_power_draws_no_bar_and_says_why(every_record):
    said = 0
    for name, r in every_record.items():
        s = scene_of(r, "turbopump")
        if s.missing or shapes(s, "balance"):
            continue
        note = [t["textLabel"] for t in s.plan["texts"] if t["partKey"] == "balance"]
        assert len(note) == 1 and note[0].startswith("No power bars are drawn: "), name
        assert "not in this record" not in note[0], name
        said += 1
    assert said >= 1


def test_an_unclosed_cycle_gives_its_own_reason(every_record):
    """Not the pointer to another row: that row's reason is on another scene."""
    r = next(x for x in every_record.values() if schematic.topology(x).cycle == schematic.EXPANDER
             and x.row("cycle.turbine_power").known)
    reasons = {"cycle.turbine_flow": "the turbine needs more coolant than the jacket gives",
               "cycle.turbine_power": "the balance is not closed; the turbine-flow row says why"}
    r = replace(r, rows=tuple(
        replace(row, value=None, state=RowState.UNRESOLVED, reason=reasons[row.id])
        if row.id in reasons else row for row in r.rows))
    note = [t["textLabel"] for t in scene_of(r, "turbopump").plan["texts"]
            if t["partKey"] == "balance"]
    assert note == [f"No power bars are drawn: {reasons['cycle.turbine_flow']}."]


def test_no_table_has_a_name_and_no_row(recorded_scenes):
    """A heading over nothing reads as a lost value."""
    for name, _record, s in recorded_scenes:
        texts = [] if s.missing else s.plan["texts"]
        for head in (t for t in texts if t["textRole"] == "title"):
            if head["textLabel"] in BARE_NAMES:
                continue
            assert any(t["rowId"] and abs(t["tx"] - head["tx"]) < 0.01
                       and 0.0 < t["ty"] - head["ty"] < 30.0 for t in texts), (name, head)


def test_the_heat_arrows_are_in_the_ratio_of_the_fluxes(every_record):
    compared = 0
    for name, r in every_record.items():
        s = scene_of(r, "cooling")
        if s.missing:
            continue
        rows = [r.row(f"cooling.{k}_heat_flux") for k in ("chamber", "throat")]
        arrows = {x["partKey"]: schematic.polyline_length(x["points"]) for x in s.plan["lines"]
                  if x["partKey"].startswith("flux.")}
        cylinder, throat = arrows["flux.cylinder"], arrows["flux.throat"]
        if all(row.known for row in rows):
            assert cylinder / throat == pytest.approx(rows[0].value / rows[1].value, rel=1e-6)
            assert "in the ratio of the recorded heat fluxes" in s.tour.whole.text
            compared += 1
        else:
            assert cylinder == throat and "CARRY NO MEANING" in s.honesty, name
    assert compared >= 4


def test_the_ratio_bars_are_the_mixture_ratios(every_record):
    compared = 0
    for name, r in every_record.items():
        s = scene_of(r, "drive")
        bars = [] if s.missing else shapes(s, "ratio")
        if not bars:
            continue
        sides = (".oxidiser", ".fuel") if len(bars) == 8 else ("",)
        width = [right - left for left, _t, right, _b in bars]
        chamber = value(r, "requirement.oxidiser_fuel_ratio")
        for i, side in enumerate(sides):
            ox, fuel, main_ox, main_fuel = width[4 * i:4 * i + 4]
            assert ox / fuel == pytest.approx(value(r, f"cycle.drive_mixture_ratio{side}"),
                                              rel=2e-3), name
            assert main_ox / main_fuel == pytest.approx(chamber, rel=2e-3) and fuel == main_fuel
            assert max(ox, fuel, main_ox) == pytest.approx(scenes.RATIO_LENGTH, abs=0.02)
        compared += 1
    assert compared >= 6


# ===========================================================================
# the section against the recorded lengths, one scale on both axes (§9.5)
# ===========================================================================

def test_the_section_by_hand(engine):
    r = envelope_tests.recorded(engine, envelope_tests.CONE)
    g = scenes.section_of(r)
    assert (g.throat, g.chamber) == (value(r, "chamber.throat_diameter"),
                                     value(r, "chamber.chamber_diameter"))
    assert g.face_to_throat == pytest.approx(value(r, "chamber.injector_to_throat_length"))
    assert not g.bell and scenes.section_of(
        envelope_tests.recorded(engine, envelope_tests.BELL)).bell


def test_every_section_has_the_recorded_diameters(every_record, engine):
    """Chamber and throat heights, read back from the two walls of each scene."""
    r = envelope_tests.recorded(engine, envelope_tests.BELL)
    cooled = next(x for x in every_record.values() if schematic.topology(x).coolant)
    for record, key, part in ((cooled, "cooling", "wall"), (r, "chamber", "chamber"),
                              (r, "nozzle", "throat"), (r, "envelope", "gas")):
        outlines = [[(float(x), float(y)) for x, y in re.findall(
            r"[ML] (-?[\d.]+) (-?[\d.]+)", shape["shapePath"])]
            for shape in scene_of(record, key).plan["shapes"]
            if shape["partKey"] == part and shape["shapeInk"] != "thin"]
        upper, lower = [o for o in outlines if len(o) >= 3][:2]    # a wall and its mirror image
        assert [x for x, _y in upper] == [x for x, _y in lower], key
        (a, top), (b, _), (c, throat) = upper[:3]
        scale = (c - b) / value(record, "chamber.converging_length")
        assert lower[0][1] - top == pytest.approx(
            scale * value(record, "chamber.chamber_diameter"), abs=0.1), key
        assert lower[2][1] - throat == pytest.approx(
            scale * value(record, "chamber.throat_diameter"), abs=0.1), key
        if key != "nozzle":                              # that one starts inside the cylinder
            assert b - a == pytest.approx(scale * value(record, "chamber.cylinder_length"), abs=0.1)


def test_the_envelope_is_drawn_to_one_scale(engine):
    for stated, dashed in ((envelope_tests.BELL, True), (envelope_tests.CONE, False)):
        r = envelope_tests.recorded(engine, stated)
        s = scene_of(r, "envelope")
        (left, top, right, bottom), = shapes(s, "envelope", shapeInk="accent")
        scale = (right - left) / value(r, "mass.engine_length")
        assert bottom - top == pytest.approx(scale * value(r, "mass.envelope_diameter"), abs=0.05)
        (a, b, c, d), = shapes(s, "forward", shapeDashed=True)
        assert a == pytest.approx(left) and c - a == pytest.approx(
            scale * value(r, "mass.forward_length"), abs=0.05)
        assert d - b == pytest.approx(scale * value(r, "chamber.chamber_diameter"), abs=0.05)
        nozzle = [x for x in shapes(s, "gas", shapeInk="wall") if x[2] == pytest.approx(right, abs=0.05)]
        assert len(nozzle) == 2
        assert max(x[3] for x in nozzle) - min(x[1] for x in nozzle) == pytest.approx(
            scale * value(r, "chamber.exit_diameter"), abs=0.05)
        assert nozzle[0][2] - nozzle[0][0] == pytest.approx(
            scale * value(r, "mass.nozzle_length"), abs=0.05)
        # a bell has a length and no contour; a cone is the model's own wall
        assert bool(shapes(s, "gas", shapeDashed=True)) == dashed
        assert ("NO CONTOUR" in s.honesty) == dashed


def test_the_nozzle_ends_at_the_throat_without_a_length(every_record, engine):
    for r in every_record.values():
        s = scene_of(r, "nozzle")
        assert not shapes(s, "exit") and "NO NOZZLE LENGTH" in s.honesty
        assert any(t["textLabel"].startswith("The section ends at the throat") for t in s.plan["texts"])
    for stated, dashed in ((envelope_tests.BELL, True), (envelope_tests.CONE, False)):
        s = scene_of(envelope_tests.recorded(engine, stated), "nozzle")
        assert len(shapes(s, "exit", shapeDashed=dashed, shapeInk="wall")) == 2


def test_the_cooled_wall_ends_at_the_cooled_area_ratio(every_record):
    checked = 0
    for r in every_record.values():
        s = scene_of(r, "cooling")
        if s.missing:
            continue
        walls = shapes(s, "wall", shapeWidth=5.0)
        assert len(walls) == 2
        g = scenes.section_of(r)
        left, right = walls[0][0], walls[0][2]
        scale = (right - left) / (g.face_to_throat + g.cooled_length)
        ratio, angle = value(r, "cooling.cooled_area_ratio"), value(r, "cooling.diverging_half_angle")
        assert (g.cooled_diameter / g.throat) ** 2 == pytest.approx(ratio)
        assert (g.cooled_diameter - g.throat) / 2 / g.cooled_length == pytest.approx(math.tan(angle))
        tall = max(g.chamber, g.cooled_diameter)
        assert max(w[3] for w in walls) - min(w[1] for w in walls) == pytest.approx(
            scale * tall, abs=0.05)
        checked += 1
    assert checked >= 4


# ===========================================================================
# the recorded contour (LIQ-14)
# ===========================================================================

def points(path: str) -> list[tuple[float, float]]:
    return [(float(x), float(y)) for x, y in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", path)]


def walls(s: scenes.Scene, part: str) -> list[list[tuple[float, float]]]:
    """The upper half of each drawn wall of a part."""
    found = [points(x["shapePath"]) for x in s.plan["shapes"]
             if x["partKey"] == part and x["shapeInk"] != "thin" and not x["shapeFill"]
             and "Z" not in x["shapePath"]]
    return [w for w in found if len(w) > 2 or w[0][0] != w[-1][0]][::2]


def dimension(s: scenes.Scene, name: str) -> float:
    """The drawn length of a horizontal dimension line, found by its letter."""
    text = next(t for t in s.plan["texts"] if t["textRole"] == "symbol" and t["textLabel"] == name)
    middle, y = text["tx"] + text["tw"] / 2, text["ty"] - 3.0
    line, = [x for x in s.plan["shapes"] if x["shapeInk"] == "thin" and not x["shapeDashed"]
             and (e := extent(x["shapePath"])) and abs((e[0] + e[2]) / 2 - middle) < 0.02
             and abs((e[1] + e[3]) / 2 - y) < 0.02]
    left, _t, right, _b = extent(line["shapePath"])
    return right - left


def test_the_drawn_wall_is_the_recorded_contour(contours):
    """Every point of the wall, read back from the pixels, lies on the wall made by hand."""
    deg = math.pi / 180.0
    for name, make in (
            ("contour bell", lambda rt, e: bell_wall(rt, e, 0.8, 0.4, 30.0 * deg, 8.5 * deg)),
            ("contour behind", lambda rt, e: bell_wall(rt, e, 0.8, 0.4, 30.0 * deg, 8.5 * deg)),
            ("contour cone", lambda rt, e: conical_wall(rt, e, 15.0 * deg, 0.4)),
            ("contour sharp cone", lambda rt, e: conical_wall(rt, e, 15.0 * deg, 0.0))):
        r = contours[name]
        s = scene_of(r, "nozzle")
        wall = make(value(r, "chamber.throat_diameter") / 2, value(r, "chamber.area_ratio"))
        assert wall.wall_area() == pytest.approx(value(r, "contour.nozzle_wall_area"))
        drawn, = walls(s, "exit")
        (x0, y0), (x1, y1) = drawn[0], drawn[-1]
        scale = (x1 - x0) / wall.length
        axis = y0 + scale * wall.throat_radius
        assert axis - y1 == pytest.approx(scale * value(r, "chamber.exit_diameter") / 2, abs=0.05)
        assert len(drawn) > 20
        for x, y in drawn:
            assert axis - y == pytest.approx(
                scale * wall.radius(min((x - x0) / scale, wall.length)), abs=0.05), (name, x)
        # between two points the straight piece leaves the wall by less than a fifth of a pixel
        for (xa, ya), (xb, yb) in zip(drawn, drawn[1:]):
            middle = scale * wall.radius(((xa + xb) / 2 - x0) / scale)
            assert abs(axis - (ya + yb) / 2 - middle) < 0.2, (name, xa)
        assert not shapes(s, "exit", shapeDashed=True), name
        assert "NO CONTOUR" not in s.honesty and "RECORDED CONTOUR" in s.honesty, name


def test_the_rounded_throat_is_drawn_ahead_of_it(contours):
    r = contours["contour bell"]
    rt, beta = value(r, "chamber.throat_diameter") / 2, value(r, "chamber.converging_half_angle")
    drawn, = walls(scene_of(r, "chamber"), "chamber")
    (face, top), (corner, _), throat = drawn[0], drawn[1], drawn[-1]
    scale = (throat[0] - face) / value(r, "contour.injector_to_throat_length")
    assert corner - face == pytest.approx(scale * value(r, "contour.cylinder_length"), abs=0.05)
    axis = top + scale * value(r, "chamber.chamber_diameter") / 2
    checked = 0
    for x, y in drawn[2:]:
        back = (throat[0] - x) / scale / rt                       # R_u = R_t: one unit circle
        if back <= math.sin(beta):
            assert (axis - y) / scale / rt == pytest.approx(2.0 - math.sqrt(1.0 - back ** 2),
                                                            abs=2e-3)
            checked += 1
    assert checked > 10
    # without the radius ahead the chamber is LIQ-5's, and the label says which half is which
    assert len(walls(scene_of(contours["contour behind"], "chamber"), "chamber")[0]) == 3
    assert "BEHIND THE THROAT" in scene_of(contours["contour behind"], "nozzle").honesty
    assert "AHEAD OF THE THROAT" in scene_of(contours["contour ahead"], "nozzle").honesty


def test_the_lengths_of_the_envelope_add_up(contours, engine):
    """Lf + Lc + Ln = L, in the values shown and in the lines drawn."""
    records = {**contours, "cone": envelope_tests.recorded(engine, envelope_tests.CONE)}
    checked = 0
    for name, r in records.items():
        s = scene_of(r, "envelope")
        shown = {t["textLabel"]: t["rowId"] for t in s.plan["texts"] if t["rowId"]}
        if not r.row("mass.engine_length").known:
            assert "L" not in {t["textLabel"] for t in s.plan["texts"] if t["textRole"] == "symbol"}
            continue
        total = value(r, shown["L"])
        assert sum(value(r, shown[k]) for k in ("Lf", "Lc", "Ln")) == pytest.approx(total), name
        scale = dimension(s, "L") / total
        for k in ("Lf", "Lc", "Ln"):
            assert dimension(s, k) == pytest.approx(scale * value(r, shown[k]), abs=0.05), (name, k)
        checked += 1
    assert checked >= 4


def test_a_chamber_dimension_is_the_value_beside_it(contours, engine):
    for r in (*contours.values(), envelope_tests.recorded(engine, envelope_tests.CONE)):
        s = scene_of(r, "chamber")
        rows = {t["textLabel"]: t["rowId"] for t in s.plan["texts"] if t["rowId"]}
        drawn, = walls(s, "chamber")
        scale = (drawn[1][0] - drawn[0][0]) / value(r, rows["Lcyl"])
        letters = {t["textLabel"] for t in s.plan["texts"] if t["textRole"] == "symbol"}
        assert len(letters & {"Lcyl", "Lcon", "Lc"}) == 2
        for name in letters & {"Lcyl", "Lcon", "Lc"}:
            assert dimension(s, name) == pytest.approx(scale * value(r, rows[name]), abs=0.05), name


def test_the_cooled_wall_follows_the_contour(contours, channelled):
    for r in (contours["contour bell"], contours["contour cone"], channelled):
        g, s = scenes.section_of(r), scene_of(r, "cooling")
        drawn, = walls(s, "wall")
        # the scale from the two radii, then the throat plane from the recorded length
        low = max(y for _x, y in drawn)
        scale = (low - drawn[0][1]) / ((g.chamber - g.throat) / 2)
        throat = drawn[0][0] + scale * value(r, "contour.injector_to_throat_length")
        ratio = value(r, "cooling.cooled_area_ratio")
        axis = low + scale * g.throat / 2
        assert (axis - drawn[-1][1]) / scale == pytest.approx(g.throat / 2 * math.sqrt(ratio),
                                                              rel=1e-3)
        assert (drawn[-1][0] - throat) / scale == pytest.approx(g.cooled_length, rel=1e-3)
        assert g.behind.radius(g.cooled_length) == pytest.approx(g.throat / 2 * math.sqrt(ratio))


def test_a_refused_contour_leaves_the_dashed_line(contours):
    for name in ("contour refused", "contour ahead"):
        s = scene_of(contours[name], "nozzle")
        assert len(shapes(s, "exit", shapeDashed=True, shapeInk="wall")) == 2, name
        assert "DASHED: A BELL HAS A LENGTH HERE BUT NO CONTOUR" in s.honesty, name


def test_no_word_denies_what_a_record_can_hold(all_scenes, channelled):
    """LIQ-14 to LIQ-16 gave the model a contour, channels, a wall thickness, speeds and sizes."""
    denial = re.compile(r"not in the model|the model (does not|has no)|; NO CHANNELS|"
                        r"has no pump speed|without a wall contour", re.I)
    assert not denial.search(controller.WHEEL_LABEL)
    allowed = ("the model has no place where the burning ends", "the model has no exhaust duct")
    for name, s in all_scenes:
        stops = (s.tour.whole, *s.tour.steps, *s.tour.picks.values())
        for words in (s.honesty, *(x.text for x in stops)):
            for one in allowed:
                words = words.replace(one, "")
            assert not denial.search(words), (name, words)
    s = scene_of(channelled, "cooling")
    assert "channel.highest_gas_wall" in {t["rowId"] for t in s.plan["texts"]}


def test_the_gas_marks_stay_inside_the_throat(all_scenes):
    """They give a direction. A mark past the throat's radius would claim a flow field."""
    checked = 0
    for name, s in all_scenes:
        if s.missing or s.key not in ("cooling", "chamber", "nozzle", "envelope"):
            continue
        wall = "wall" if s.key == "cooling" else "throat" if s.key == "nozzle" else \
            "gas" if s.key == "envelope" else "chamber"
        marks = [x for x in s.plan["lines"] if x["lineKind"] == "gas"]
        assert marks and not any(x["lineShown"] or x["headPath"] for x in marks), name
        levels = {y for x in marks for _x, y in x["points"]}
        assert all(len({y for _x, y in x["points"]}) == 1 for x in marks), name   # straight
        # the throat's half-height is the gap between the two walls' inner ends
        inner = sorted({round(y, 2) for x in s.plan["shapes"] if x["partKey"] == wall
                        and x["shapeInk"] not in ("thin",) for y in
                        [float(n) for n in re.findall(r"-?\d+\.\d+", x["shapePath"])][1::2]})
        middle = sum(levels) / len(levels)
        half = min(abs(y - middle) for y in inner)
        assert all(abs(y - middle) <= 0.61 * half for y in levels), (name, levels, half)
        checked += 1
    assert checked > 50


# ===========================================================================
# the sheet (§9.6)
# ===========================================================================

def test_every_word_stands_clear(all_scenes):
    """Inside the scene, over no other word, and crossed by no pipe."""
    for name, s in all_scenes:
        if s.missing:
            continue
        words = s.plan["texts"]
        for i, a in enumerate(words):
            assert a["tx"] >= 0 and a["tx"] + a["tw"] <= s.plan["width"] + 0.01, (name, a)
            assert a["ty"] >= 0 and a["ty"] + a["th"] <= s.plan["height"], (name, a)
            for b in words[i + 1:]:
                assert (a["tx"] + a["tw"] <= b["tx"] + 0.01 or b["tx"] + b["tw"] <= a["tx"] + 0.01
                        or a["ty"] + a["th"] <= b["ty"] + 0.01
                        or b["ty"] + b["th"] <= a["ty"] + 0.01), (name, a["textLabel"], b["textLabel"])
            box = {"bx": a["tx"], "by": a["ty"], "bw": a["tw"], "bh": a["th"]}
            for line in s.plan["lines"]:
                assert not any(through(p, q, box) for p, q
                               in zip(line["points"], line["points"][1:])), \
                    (name, a["textLabel"], line["lineKey"])


def test_every_row_key_is_its_own(all_scenes):
    for name, s in all_scenes:
        for rows, key in (("shapes", "shapeKey"), ("lines", "lineKey"), ("texts", "textKey"),
                          ("boxes", "boxKey")):
            keys = [x[key] for x in s.plan.get(rows, ())]
            assert len(keys) == len(set(keys)), (name, rows)


def test_no_mark_runs_on_a_shaft_and_the_spacing_is_one(all_scenes):
    for name, s in all_scenes:
        for line in s.plan.get("lines", ()):
            length = schematic.polyline_length(line["points"])
            if line["lineKind"] == "shaft":
                assert line["markCount"] == 0
            else:
                assert abs(length / schematic.MARK_SPACING - line["markCount"]) <= 0.85, (
                    name, line["lineKey"], length)
