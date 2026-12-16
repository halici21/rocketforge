"""Cycle schematic of a recorded engine concept (LIQ-12). Qt-free.

Two steps, both pure functions of one record::

    topology(record)   which components and streams the recorded cycle has
    layout(topology)   where they stand on the page: boxes, values, lines, marks

``lesson(cycle, ...)`` gives the same topology for a cycle that nobody recorded
(``ENGINE_CONCEPT_ANIMATION.md`` §3). Both go through one function of the
:class:`Choices`, so the lesson cannot draw a cycle that a record would draw
otherwise. A lesson holds no value.

**Nothing is computed here.** The cycle, the drive branch and every value are
read from the record's own rows (``LIQ12_CYCLE_SCHEMATIC.md`` §2 to §5), and the
value text is the ledger's. A connection that depends on an unresolved row is
left out and named in a note (§3.2). The only arithmetic is pixels.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Final

from rocketforge.engine.concept import ConceptRecord, RowState
from rocketforge.engine.requirement import CyclePreference, FeedArchitecture

from .engine_concept_service import display_unit, display_value, state_word

__all__ = ["Choices", "Component", "Link", "Topology", "ValueRow", "choices_of", "describe",
           "circle", "layout", "lesson", "open_values", "polyline_length", "stream_row", "symbol", "topology",
           "value_row", "wheel"]

OX, FUEL = "oxidiser", "fuel"
BRANCHES: Final = (OX, FUEL)
_OTHER: Final = {OX: FUEL, FUEL: OX}
#: state -> the letter on the drawing (§5). The legend names them in words.
MARKS: Final = {RowState.COMPUTED: "C", RowState.STATED: "S", RowState.UNRESOLVED: "U",
                RowState.NOT_APPLICABLE: "N"}
MISSING: Final = "Not in this record"


# =============================================================================
# topology (§3)
# =============================================================================

@dataclass(frozen=True, slots=True)
class ValueRow:
    """One ledger row on a component: the ledger's text, unit, state and source."""

    row_id: str
    short: str
    label: str
    text: str
    unit: str
    state: str              # the state in words, "" when the record lacks the row
    mark: str
    known: bool
    source: str
    reason: str
    note: str


@dataclass(frozen=True, slots=True)
class Component:
    key: str
    title: str
    kind: str
    values: tuple[ValueRow, ...]
    boundary: bool = False


@dataclass(frozen=True, slots=True)
class Link:
    """A stream, a shaft or a heat flow from one component to another."""

    source: str
    target: str
    kind: str               # oxidiser, fuel, gas, shaft, heat

    @property
    def key(self) -> str:
        return f"{self.source}>{self.target}:{self.kind}"


@dataclass(frozen=True, slots=True)
class Choices:
    """What decides a topology. Read from a record's rows, or set by a lesson."""

    feed: str               # a FeedArchitecture value, "" when open
    cycle: str = ""         # a CyclePreference value, "" when open
    coolant: str = ""       # the cooled branch, "" for none
    drive: str = ""         # staged: the branch the preburner is rich in, "" when open
    direct: bool | None = None  # staged: part of that branch goes past the preburner; None: open


@dataclass(frozen=True, slots=True)
class Topology:
    cycle: str              # a CyclePreference value, "pressure_fed" or "open"
    title: str
    components: tuple[Component, ...]
    links: tuple[Link, ...]
    notes: tuple[str, ...] = ()
    drive: str = ""         # the branch whose stream drives the turbine, when one does
    coolant: str = ""

    def component(self, key: str) -> Component | None:
        return next((c for c in self.components if c.key == key), None)

    def linked(self, source: str, target: str, kind: str = "") -> bool:
        return any(k.source == source and k.target == target and (not kind or k.kind == kind)
                   for k in self.links)


GAS_GENERATOR = CyclePreference.GAS_GENERATOR.value
EXPANDER = CyclePreference.EXPANDER.value
STAGED = CyclePreference.STAGED_COMBUSTION.value
FULL_FLOW = CyclePreference.FULL_FLOW_STAGED_COMBUSTION.value
PRESSURE_FED, OPEN = FeedArchitecture.PRESSURE_FED.value, "open"
_TITLES: Final = {GAS_GENERATOR: "Gas generator", EXPANDER: "Closed expander",
                  STAGED: "Staged combustion",
                  FULL_FLOW: "Full-flow staged combustion"}


def value_row(record: ConceptRecord, row_id: str, short: str) -> ValueRow:
    """One ledger row with the ledger's own text, unit and state."""
    row = record.row(row_id)
    if row is None:
        return ValueRow(row_id, short, row_id, MISSING, "", "", "", False, "",
                        "the record was written without this row", "")
    text, unit = ((display_value(row), display_unit(row)) if row.known
                  else (state_word(row), ""))
    return ValueRow(row_id, short, row.label, text, unit, state_word(row), MARKS[row.state],
                    row.known, row.source, row.reason, row.note)


class _Builder:
    """Without a record (a lesson) every component has no values, and nothing is open."""

    def __init__(self, record: ConceptRecord | None) -> None:
        self.record = record
        self.components: list[Component] = []
        self.links: list[Link] = []
        self.notes: list[str] = []

    def add(self, key: str, title: str, kind: str, rows: Iterable[tuple[str, str]],
            boundary: bool = False) -> None:
        values = () if self.record is None else tuple(
            value_row(self.record, row_id, short) for short, row_id in rows)
        self.components.append(Component(key, title, kind, values, boundary))

    def link(self, source: str, target: str, kind: str) -> None:
        self.links.append(Link(source, target, kind))

    def supplies(self, pressure_fed: bool) -> None:
        for b in BRANCHES:
            rows = [("T in", f"requirement.{b}_temperature")]
            if pressure_fed:
                rows += [("p required", f"injector.required_pressure.{b}"),
                         ("p tank", f"injector.tank_required.{b}")]
            self.add(f"supply.{b}", f"{b.capitalize()} supply", "supply", rows, boundary=True)

    def pumps(self, delivery: tuple[str, str]) -> None:
        short, row_id = delivery
        for b in BRANCHES:
            self.add(f"pump.{b}", f"{b.capitalize()} pump", "pump",
                     (("p in", f"cycle.pump_inlet_pressure.{b}"), (short, f"{row_id}.{b}"),
                      ("Flow", f"cycle.pump_flow.{b}"), ("Power", f"cycle.pump_power.{b}")))
            self.link(f"supply.{b}", f"pump.{b}", b)

    def turbine(self, branch: str = "") -> None:
        tail = f".{branch}" if branch else ""
        title = f"{branch.capitalize()}-side turbine" if branch else "Turbine"
        self.add(f"turbine{tail}", title, "turbine",
                 (("p ratio", f"cycle.turbine_pressure_ratio{tail}"),
                  ("p out", f"cycle.turbine_exit_pressure{tail}"),
                  ("T out", f"cycle.turbine_exit_temperature{tail}"),
                  ("Flow", f"cycle.turbine_flow{tail}"),
                  ("Power", f"cycle.turbine_power{tail}")))
        for b in (branch,) if branch else BRANCHES:
            self.link(f"turbine{tail}", f"pump.{b}", "shaft")

    def burner(self, title: str, branch: str = "", share: bool = False) -> None:
        tail = f".{branch}" if branch else ""
        rows = [("O/F", f"cycle.drive_mixture_ratio{tail}"), ("p", f"cycle.drive_pressure{tail}"),
                ("T gas", f"cycle.turbine_gas_temperature{tail}")]
        if share:
            rows.append(("Share y", "cycle.preburner_share"))
        self.add(f"burner{tail}", title, "burner", rows)
        self.link(f"burner{tail}", f"turbine{tail}", "gas")

    def jacket(self, expander: bool = False) -> None:
        rows = [("Heat", "cooling.heat_load"), ("Flow", "cooling.coolant_flow"),
                ("Share", "cooling.coolant_share"),
                ("T out", "cooling.coolant_outlet_temperature"),
                ("p out", "cooling.coolant_outlet_pressure")]
        if expander:
            rows.append(("Bypass", "cycle.turbine_bypass"))
        self.add("jacket", "Cooling jacket", "jacket", rows)
        self.link("chamber", "jacket", "heat")

    def thrust_chamber(self) -> None:
        self.add("injector", "Main injector", "injector",
                 (("Ox flow", "chamber.oxidiser_mass_flow"),
                  ("Fuel flow", "chamber.fuel_mass_flow"),
                  ("Ox Δp", "injector.pressure_drop.oxidiser"),
                  ("Fuel Δp", "injector.pressure_drop.fuel")))
        self.add("chamber", "Combustion chamber", "chamber",
                 (("p1", "requirement.chamber_pressure"),
                  ("T0", "requirement.chamber_temperature"), ("Flow", "chamber.mass_flow")))
        self.add("nozzle", "Nozzle", "nozzle",
                 (("Target thrust", "requirement.target_thrust"),
                  ("p exit", "chamber.exit_pressure"), ("T exit", "chamber.exit_temperature"),
                  ("Isp ideal", "chamber.specific_impulse")))

    def feed(self, source: str, branch: str, *targets: str, cooled: bool = False) -> None:
        """One branch's streams; all of them leave from the jacket when it is the coolant (§3.1)."""
        if cooled:
            self.link(source, "jacket", branch)
            source = "jacket"
        for target in targets:
            self.link(source, target, branch)


def _drive_branch(record: ConceptRecord) -> str:
    """The branch of a staged engine that carries the turbine gas, read from its rows (S4).

    LIQ-10 §4 marks the kick-pump rows of that branch Not applicable.
    """
    for b in BRANCHES:
        row, against = (record.row(f"cycle.kick_pump_flow.{x}") for x in (b, _OTHER[b]))
        if (row is not None and row.state is RowState.NOT_APPLICABLE
                and against is not None and against.state is not RowState.NOT_APPLICABLE):
            return b
    return ""


def _reason(record: ConceptRecord | None, row_id: str, default: str) -> str:
    row = None if record is None else record.row(row_id)
    return row.reason if row is not None and row.reason else default


def _text(record: ConceptRecord, row_id: str) -> str:
    row = record.row(row_id)
    return row.text if row is not None and row.known else ""


def choices_of(record: ConceptRecord) -> Choices:
    """The five choices, read from the record's rows and never decided again (S4)."""
    cycle = _text(record, "requirement.power_cycle")
    share = record.row("cycle.preburner_share")
    return Choices(
        feed=_text(record, "requirement.feed_architecture"), cycle=cycle,
        coolant=record.inputs.cooling.coolant or "",
        drive=_drive_branch(record) if cycle == STAGED else "",
        direct=None if share is None or share.value is None else share.value < 1.0)


def topology(record: ConceptRecord) -> Topology:
    """The components and streams of the cycle the record holds (§3)."""
    return _topology(choices_of(record), record)


def lesson(cycle: str, coolant: str = "", drive: str = FUEL) -> Topology:
    """The same for a cycle that is not recorded: names and connections, no value.

    ``cycle`` is "pressure_fed" or one of the four balanced cycles. An expander
    without a coolant does not exist, so it needs one.
    """
    if cycle != PRESSURE_FED and cycle not in _TITLES:
        raise ValueError(f"no model draws the cycle {cycle!r}")
    if coolant not in ("", *BRANCHES) or drive not in BRANCHES:
        raise ValueError(f"not a branch: {coolant!r}, {drive!r}")
    if cycle == EXPANDER and not coolant:
        raise ValueError("an expander needs a coolant")
    if cycle == PRESSURE_FED:
        return _topology(Choices(PRESSURE_FED, coolant=coolant), None)
    staged = cycle == STAGED
    return _topology(Choices(FeedArchitecture.PUMP_FED.value, cycle, coolant,
                             drive if staged else "", True if staged else None), None)


def _topology(choices: Choices, record: ConceptRecord | None) -> Topology:
    build = _Builder(record)
    feed, cycle, coolant = choices.feed, choices.cycle, choices.coolant
    drive = ""
    if feed == PRESSURE_FED:
        name, title = PRESSURE_FED, "Pressure-fed"
        build.supplies(pressure_fed=True)
        if coolant:
            build.jacket()
        for b in BRANCHES:
            build.feed(f"supply.{b}", b, "injector", cooled=coolant == b)
    elif feed != FeedArchitecture.PUMP_FED.value:
        name, title = OPEN, "Feed architecture open"
        reason = _reason(record, "requirement.feed_architecture",
                         "feed architecture not recorded")
        build.notes.append(f"Nothing is drawn upstream of the injector: {reason}.")
    elif cycle not in _TITLES:
        name, title = OPEN, "Pump-fed, cycle open"
        build.supplies(pressure_fed=False)
        build.pumps(("Δp", "cycle.pump_pressure_rise"))      # no cycle says what they deliver
        reason = _reason(record, "requirement.power_cycle", "cycle not recorded")
        build.notes.append("What drives the pumps, and where their streams go, is not drawn: "
                           f"{reason}.")
    else:
        name, title = cycle, _TITLES[cycle]
        drive = _pump_fed(build, choices)
    build.thrust_chamber()
    if record is not None:
        _cooling_notes(build, coolant)
    return Topology(name, title, tuple(build.components), tuple(build.links),
                    tuple(build.notes), drive, coolant)


def _cooling_notes(build: _Builder, coolant: str) -> None:
    if not any(c.key == "jacket" for c in build.components):
        build.notes.append("No cooling jacket is drawn: " + (
            f"the coolant is the {coolant}, but its line is open." if coolant
            else "the coolant is not stated."))
        return
    share = build.record.row("cooling.coolant_share")
    if coolant and share is not None and share.value is not None and share.value < 1.0:
        build.notes.append(f"The {coolant} that is not coolant passes beside the jacket. The "
                           "ledger has no row for that stream, so it is not drawn.")


def _pump_fed(build: _Builder, choices: Choices) -> str:
    """The four cycles with a balance. Returns the drive branch, "" when it is open or none."""
    cycle, coolant = choices.cycle, choices.coolant
    build.supplies(pressure_fed=False)
    build.pumps(("p out", "injector.required_pressure" if cycle == GAS_GENERATOR   # LIQ-8 P3
                 else "cycle.pump_discharge_pressure"))
    if cycle == GAS_GENERATOR:
        build.turbine()
        build.burner("Gas generator")
        if coolant:
            build.jacket()
        for b in BRANCHES:
            build.link(f"pump.{b}", "burner", b)
            build.feed(f"pump.{b}", b, "injector", cooled=coolant == b)
        build.add("exhaust", "Dumped exhaust", "exhaust",
                  (("Isp", "cycle.exhaust_impulse"), ("Penalty", "cycle.dumped_exhaust_penalty")),
                  boundary=True)
        build.link("turbine", "exhaust", "gas")
        return ""
    if cycle == EXPANDER:
        build.turbine()
        build.jacket(expander=True)
        kind = coolant or "gas"
        for source, target in (("jacket", "turbine"), ("jacket", "injector"),
                               ("turbine", "injector")):
            build.link(source, target, kind)
        if coolant:
            build.link(f"pump.{coolant}", "jacket", coolant)
            build.link(f"pump.{_OTHER[coolant]}", "injector", _OTHER[coolant])
        else:
            build.notes.append("The pumps' outlet lines are not drawn: the branch that feeds the "
                               "jacket is open (coolant not stated).")
        return coolant
    if cycle == FULL_FLOW:
        for b in BRANCHES:
            build.turbine(b)
            build.burner(f"{b.capitalize()}-rich preburner", b)
            build.link(f"turbine.{b}", "injector", "gas")
        if coolant:
            build.jacket()
        for b in BRANCHES:
            build.feed(f"pump.{b}", b, f"burner.{b}", f"burner.{_OTHER[b]}", cooled=coolant == b)
        return ""
    return _staged(build, choices)


def _staged(build: _Builder, choices: Choices) -> str:
    coolant, drive = choices.coolant, choices.drive
    build.turbine()
    build.burner("Preburner", share=True)
    build.link("turbine", "injector", "gas")
    if not drive:
        for b in BRANCHES:
            build.link(f"pump.{b}", "burner", b)
        reason = _reason(build.record, f"cycle.kick_pump_flow.{FUEL}", "the rich side is open")
        build.notes.append("The kick pump and the pump lines to the injector are not drawn. "
                           f"They depend on the side the preburner is rich on: {reason}.")
        return ""
    other = _OTHER[drive]
    if coolant:
        build.jacket()
    build.add("kick", f"{other.capitalize()} kick pump", "pump",
              (("Δp", f"cycle.kick_pump_rise.{other}"),
               ("Flow", f"cycle.kick_pump_flow.{other}"),
               ("Power", f"cycle.kick_pump_power.{other}")))
    build.link("kick", "burner", other)
    build.link(f"pump.{other}", "kick", "shaft")
    build.feed(f"pump.{other}", other, "injector", "kick", cooled=coolant == other)
    build.feed(f"pump.{drive}", drive, "burner", *(("injector",) if choices.direct else ()),
               cooled=coolant == drive)
    if choices.direct is None:
        build.notes.append(f"A direct {drive} line from the pump to the injector is not drawn: "
                           "the share through the preburner is open ("
                           + _reason(build.record, "cycle.preburner_share", "not recorded")
                           + ").")
    return drive


def open_values(top: Topology) -> list[dict[str, str]]:
    """Every Unresolved or missing value on the drawing, one row per reason (§5)."""
    found: dict[str, list[str]] = {}
    for c in top.components:
        for v in c.values:
            if not v.known and v.mark != MARKS[RowState.NOT_APPLICABLE]:
                found.setdefault(v.reason, []).append(f"{c.title} {v.short}")
    return [{"openNames": ", ".join(names), "openReason": reason}
            for reason, names in found.items()]


_KIND_WORDS: Final = {"oxidiser": "oxidiser", "fuel": "fuel", "gas": "drive gas",
                      "shaft": "shaft", "heat": "heat"}


def describe(top: Topology) -> str:
    """The drawing as text, for a screen reader (§6)."""
    names = {c.key: c.title for c in top.components}
    streams = [f"{names[k.source]} to {names[k.target]} ({_KIND_WORDS[k.kind]})"
               for k in top.links]
    text = f"Cycle schematic, {top.title}. Components: " + ", ".join(names.values()) + "."
    if streams:
        text += " Connections: " + "; ".join(streams) + "."
    return " ".join([text, *top.notes])


# =============================================================================
# layout (§6): pixels only
# =============================================================================

TITLE_H, ROW_H, PAD = 22.0, 16.0, 5.0
ROW_GAP, COLUMN_GAP, RADIUS = 26.0, 32.0, 6.0
W_SOURCE, W_PUMP, W_MIDDLE, W_CHAMBER = 172.0, 172.0, 162.0, 178.0
LANE, ARROW, MARGIN = 12.0, 7.0, 2.0
OUTER = 14.0                # the heat line that runs round the outside
#: A component's picture: small beside the title where the box holds values, large
#: and in their place where it holds none (a lesson).
FIGURE_SMALL, FIGURE_LARGE = 16.0, 56.0
#: One distance between marks for every stream, so that all run at one speed
#: (ENGINE_CONCEPT_ANIMATION.md §4.2).
MARK_SPACING = 26.0
#: Half a shaft symbol and half a mark.
SYMBOL_ROOM = 13.0
_THRUST_CHAMBER: Final = ("injector", "chamber", "nozzle")

Point = tuple[float, float]


@dataclass(slots=True)
class _Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h


def _has_figure(component: Component) -> bool:
    return component.kind != "supply"


def _height(component: Component) -> float:
    if component.values or not _has_figure(component):
        return TITLE_H + ROW_H * len(component.values) + PAD
    return TITLE_H + FIGURE_LARGE + PAD


def _figure(component: Component, b: "_Box") -> tuple[float, float, float]:
    """The picture's corner inside its box, and its size; size 0 for none."""
    if not _has_figure(component):
        return 0.0, 0.0, 0.0
    if component.values:
        return b.w - FIGURE_SMALL - 6.0, 4.0, FIGURE_SMALL
    return (b.w - FIGURE_LARGE) / 2.0, TITLE_H, FIGURE_LARGE


#: kind -> its symbol in a unit square, as straight or curved runs of SVG commands.
#: A sign for the kind of part, as the glyphs of Engine Design are: no shape of a
#: real part is claimed.
_SYMBOLS: Final = {
    "turbine": "M .2 .34 L .84 .1 L .84 .9 L .2 .66 Z",
    "burner": "M .28 .24 L .72 .24 L .72 .62 L .58 .78 L .58 .94 M .28 .24 L .28 .62 L .42 .78 "
              "L .42 .94 M .38 .06 L .38 .24 M .62 .06 L .62 .24",
    "jacket": "M .22 .08 L .22 .92 M .4 .08 L .4 .92 M .6 .08 L .6 .92 M .78 .08 L .78 .92 "
              "M .22 .3 L .4 .3 M .22 .7 L .4 .7 M .6 .3 L .78 .3 M .6 .7 L .78 .7",
    "injector": "M .12 .3 L .88 .3 L .88 .46 L .12 .46 Z M .28 .46 L .28 .72 M .5 .46 L .5 .72 "
                "M .72 .46 L .72 .72",
    "chamber": "M .2 .1 L .8 .1 M .2 .1 L .2 .58 L .4 .84 L .4 .94 M .8 .1 L .8 .58 L .6 .84 "
               "L .6 .94",
    "nozzle": "M .28 .06 L .42 .28 L .12 .94 M .72 .06 L .58 .28 L .88 .94",
    "exhaust": "M .1 .36 L .5 .36 M .1 .64 L .5 .64 M .5 .5 L .9 .5 M .74 .34 L .9 .5 L .74 .66",
}


def _scaled(path: str, size: float) -> str:
    return " ".join(t if t.isalpha() else f"{float(t) * size:.2f}" for t in path.split())


def wheel(radius: float, centre: float, blades: int = 8) -> str:
    """A wheel's curved blades round ``centre``. It has no blade count to claim."""
    out = []
    for i in range(blades):
        a = 2.0 * math.pi * i / blades
        ends = [(radius * k, a + turn) for k, turn in ((0.3, 0.0), (0.62, 0.42), (1.0, 0.5))]
        (x0, y0), (x1, y1), (x2, y2) = [(centre + r * math.cos(t), centre + r * math.sin(t))
                                        for r, t in ends]
        out.append(f"M {x0:.2f} {y0:.2f} Q {x1:.2f} {y1:.2f} {x2:.2f} {y2:.2f}")
    return " ".join(out)


def circle(x: float, y: float, radius: float) -> str:
    return (f"M {x - radius:.2f} {y:.2f} A {radius:.2f} {radius:.2f} 0 1 1 {x + radius:.2f} {y:.2f} "
            f"A {radius:.2f} {radius:.2f} 0 1 1 {x - radius:.2f} {y:.2f} Z")


def symbol(kind: str, size: float) -> tuple[str, str]:
    """(outline, wheel) of a component's sign, in a square of ``size`` pixels."""
    blades = 8 if size > 30.0 else 4
    if kind == "pump":
        return circle(size / 2, size / 2, size * 0.46), wheel(size * 0.38, size / 2, blades)
    if kind not in _SYMBOLS:
        return "", ""
    turning = wheel(size * 0.2, size / 2, blades) if kind == "turbine" else ""
    return _scaled(_SYMBOLS[kind], size), turning


def polyline_length(points: list[Point]) -> float:
    return sum(abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(points, points[1:]))


def _along(points: list[Point], share: float) -> Point:
    """The point at a share of the length of right-angled segments."""
    left = polyline_length(points) * share
    for a, b in zip(points, points[1:]):
        step = abs(b[0] - a[0]) + abs(b[1] - a[1])
        if step >= left:
            f = left / step if step else 0.0
            return a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])
        left -= step
    return points[-1]


def _distance(p: Point, points: list[Point]) -> float:
    """From a point to right-angled segments, the larger of the two offsets."""
    return min(max(max(min(a[0], b[0]) - p[0], 0.0, p[0] - max(a[0], b[0])),
                   max(min(a[1], b[1]) - p[1], 0.0, p[1] - max(a[1], b[1])))
               for a, b in zip(points, points[1:]))


def _symbol_place(points: list[Point], others: list[list[Point]]) -> Point:
    """Where a shaft's symbol stands: its middle, or beside a line that crosses there."""
    places = [_along(points, share) for share in (0.5, 0.7, 0.3)]
    room = [min((_distance(p, o) for o in others), default=math.inf) for p in places]
    clear = [p for p, r in zip(places, room) if r >= SYMBOL_ROOM]
    return clear[0] if clear else places[room.index(max(room))]


def mark_count(kind: str, length: float) -> int:
    """How many marks run along a line: its length over the one spacing. None on a shaft."""
    return 0 if kind == "shaft" else max(1, round(length / MARK_SPACING))


def _path(points: list[Point]) -> str:
    """An SVG path through right-angled points, its corners rounded."""
    out = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
    for a, b, c in zip(points, points[1:], points[2:]):
        first = abs(b[0] - a[0]) + abs(b[1] - a[1])
        second = abs(c[0] - b[0]) + abs(c[1] - b[1])
        r = min(RADIUS, first / 2.0, second / 2.0)
        enter = (b[0] - r * (b[0] - a[0]) / first, b[1] - r * (b[1] - a[1]) / first)
        leave = (b[0] + r * (c[0] - b[0]) / second, b[1] + r * (c[1] - b[1]) / second)
        out.append(f"L {enter[0]:.1f} {enter[1]:.1f} Q {b[0]:.1f} {b[1]:.1f} "
                   f"{leave[0]:.1f} {leave[1]:.1f}")
    out.append(f"L {points[-1][0]:.1f} {points[-1][1]:.1f}")
    return " ".join(out)


def _arrow(points: list[Point]) -> tuple[list[Point], str]:
    """The line, stopped at the arrowhead's base, and the arrowhead as a closed path."""
    (ax, ay), (bx, by) = points[-2], points[-1]
    length = abs(bx - ax) + abs(by - ay)
    ux, uy = (bx - ax) / length, (by - ay) / length
    base = (bx - ux * ARROW, by - uy * ARROW)
    half = ARROW * 0.55
    head = (f"M {bx:.1f} {by:.1f} L {base[0] - uy * half:.1f} {base[1] + ux * half:.1f} "
            f"L {base[0] + uy * half:.1f} {base[1] - ux * half:.1f} Z")
    return [*points[:-1], base], head


def stream_row(key: str, kind: str, points: list[Point], middle: Point | None = None,
               head: bool = True) -> dict[str, Any]:
    """One line through right-angled points as a row: its paths, its symbol and its marks."""
    body, arrow = _arrow(points) if head and kind != "shaft" else (points, "")
    x, y = _along(points, 0.5) if middle is None else middle
    return {"lineKey": key, "lineKind": kind, "linePath": _path(body), "headPath": arrow,
            "points": points, "midX": x, "midY": y,
            "markCount": mark_count(kind, polyline_length(body))}


@dataclass(slots=True)
class _Layout:
    top: Topology
    boxes: dict[str, _Box] = field(default_factory=dict)
    routes: list[tuple[Link, list[Point]]] = field(default_factory=list)

    def place(self, key: str, x: float, w: float, *, top: float = 0.0,
              centre: float | None = None) -> _Box:
        component = self.top.component(key)
        assert component is not None, key
        h = _height(component)
        box = self.boxes[key] = _Box(x, top if centre is None else centre - h / 2.0, w, h)
        return box

    def route(self, source: str, target: str, points: list[Point], kind: str = "") -> None:
        link = next(k for k in self.top.links if k.source == source and k.target == target
                    and (not kind or k.kind == kind))
        self.routes.append((link, points))


_PUMP_ORDER: Final = ("supply.oxidiser", "pump.oxidiser", "turbine", "turbine.oxidiser",
                      "turbine.fuel", "pump.fuel", "supply.fuel")


def _pump_column(lay: _Layout, x: float) -> float:
    """Supplies, pumps and turbines in one column, the oxidiser at the top. Returns its height."""
    y = 0.0
    for key in _PUMP_ORDER:
        if lay.top.component(key) is None:
            continue
        box = lay.place(key, x, W_PUMP, top=y)
        y = box.bottom + ROW_GAP
        if lay.top.cycle == PRESSURE_FED and key == "supply.oxidiser":
            y += 80.0                              # no pumps between: room for a jacket's height
    boxes = lay.boxes
    for b in BRANCHES:
        supply, pump, down = boxes[f"supply.{b}"], boxes.get(f"pump.{b}"), b == OX
        if pump is None:
            continue
        lay.route(f"supply.{b}", f"pump.{b}",
                  [(supply.cx, supply.bottom if down else supply.y),
                   (pump.cx, pump.y if down else pump.bottom)])
        for key in ("turbine", f"turbine.{b}"):
            if key in boxes:
                turbine = boxes[key]
                lay.route(key, f"pump.{b}", [(pump.cx, turbine.y if down else turbine.bottom),
                                             (pump.cx, pump.bottom if down else pump.y)])
    return y - ROW_GAP


def _source_column(lay: _Layout, x: float) -> None:
    """Left of the pumps: gas generator or preburners, the kick pump, a full-flow jacket."""
    boxes, top = lay.boxes, lay.top
    full_flow = top.cycle == FULL_FLOW
    for tail in (".oxidiser", ".fuel") if full_flow else ("",):
        turbine = boxes[f"turbine{tail}"]
        burner = lay.place(f"burner{tail}", x, W_SOURCE, centre=turbine.cy)
        lay.route(f"burner{tail}", f"turbine{tail}",
                  [(burner.right, burner.cy), (turbine.x, turbine.cy)])
    for b in BRANCHES:
        pump, down = boxes[f"pump.{b}"], b == OX
        near_key = f"burner.{b}" if full_flow else "burner"
        near = boxes[near_key]
        entry = (near.cx, near.y if down else near.bottom)
        source, source_key = pump, f"pump.{b}"
        if top.linked(f"pump.{b}", "kick", "shaft"):
            kick = lay.place("kick", x, W_SOURCE, centre=pump.cy)
            lay.route(f"pump.{b}", "kick", [(pump.x, pump.cy - 14.0),
                                            (kick.right, pump.cy - 14.0)], "shaft")
            if top.linked(f"pump.{b}", "kick", b):
                lay.route(f"pump.{b}", "kick", [(pump.x, pump.cy + 14.0),
                                                (kick.right, pump.cy + 14.0)], b)
            source, source_key = kick, "kick"
        elif top.linked(f"pump.{b}", "jacket") and not full_flow:
            continue                               # its streams leave from _middle_jacket
        elif top.linked(f"pump.{b}", "jacket"):
            jacket = lay.place("jacket", x, W_SOURCE, centre=pump.cy)
            lay.route(f"pump.{b}", "jacket", [(pump.x, pump.cy), (jacket.right, pump.cy)])
            source, source_key = jacket, "jacket"
        if source is pump:
            y = pump.cy + ((-12.0 if down else 12.0) if full_flow else 0.0)
            lay.route(source_key, near_key, [(pump.x, y), (near.cx, y), entry])
        else:
            lay.route(source_key, near_key, [(source.cx, source.bottom if down else source.y),
                                             entry])
        if full_flow:                              # the small stream to the other preburner
            far_key = f"burner.{_OTHER[b]}"
            far, sign = boxes[far_key], 1.0 if down else -1.0
            lane = x + W_SOURCE + (30.0 if down else 17.0)
            y = pump.cy + sign * (12.0 if source is pump else 26.0)
            end = far.cy - sign * 20.0
            lay.route(source_key, far_key, [(pump.x if source is pump else source.right, y),
                                            (lane, y), (lane, end), (far.right, end)])


def _middle_jacket(lay: _Layout, x: float) -> None:
    """The jacket right of its pump or supply. A stream for the left side turns back past it."""
    b, boxes = lay.top.coolant, lay.boxes
    key = f"{'supply' if lay.top.cycle == PRESSURE_FED else 'pump'}.{b}"
    source, down = boxes[key], b == OX
    jacket = lay.place("jacket", x, W_MIDDLE, centre=source.cy)
    lay.route(key, "jacket", [(source.right, source.cy), (jacket.x, source.cy)])
    start = (jacket.x + 24.0, jacket.bottom if down else jacket.y)
    back = jacket.bottom + 9.0 if down else jacket.y - 9.0       # between pump and turbine
    if lay.top.linked("jacket", "burner"):
        burner = boxes["burner"]
        lay.route("jacket", "burner", [start, (start[0], back), (burner.cx, back),
                                       (burner.cx, burner.y if down else burner.bottom)])
    elif lay.top.linked("jacket", "kick"):
        kick = boxes["kick"]
        lane, port = source.x - 9.0, kick.cy + 14.0    # beside the shaft symbol
        lay.route("jacket", "kick", [start, (start[0], back), (lane, back), (lane, port),
                                     (kick.right, port)])


def _expander_jacket(lay: _Layout, x: float) -> None:
    """The jacket between the turbine and the chamber; its gas turns back to the turbine."""
    boxes, turbine = lay.boxes, lay.boxes["turbine"]
    ox_cooled = lay.top.coolant == OX
    jacket = lay.place("jacket", x, W_MIDDLE)
    jacket.y = turbine.bottom - 34.0 - jacket.h if ox_cooled else turbine.y + 34.0
    y = turbine.y + 34.0 if ox_cooled else turbine.bottom - 34.0
    lay.route("jacket", "turbine", [(jacket.x, y), (turbine.right, y)])
    if lay.top.coolant:
        key = f"pump.{lay.top.coolant}"
        pump = boxes[key]
        lay.route(key, "jacket", [(pump.right, pump.cy), (jacket.cx, pump.cy),
                                  (jacket.cx, jacket.y if ox_cooled else jacket.bottom)])


def _injector_sources(lay: _Layout) -> list[tuple[str, float, float]]:
    """(source, x, y) where each line to the injector starts, from the top down."""
    out = []
    expander, ox_cooled = lay.top.cycle == EXPANDER, lay.top.coolant == OX
    for link in lay.top.links:
        if link.target != "injector":
            continue
        box = lay.boxes[link.source]
        y = box.cy
        if link.source == "jacket":
            y = box.y + 18.0 if expander else box.cy + (-12.0 if ox_cooled else 12.0)
        elif link.source == "turbine" and expander:
            y = box.bottom - 14.0 if ox_cooled else box.y + 14.0
        out.append((link.source, box.right, y))
    return sorted(out, key=lambda s: s[2])


def _thrust_chamber(lay: _Layout, left: float, height: float) -> None:
    """Injector, chamber and nozzle as one block, and every line into them."""
    sources = _injector_sources(lay)
    jacket = lay.boxes.get("jacket")
    beside = jacket is not None and lay.top.cycle != FULL_FLOW
    lanes = len(sources) + (1 if beside else 0)
    x = left + (20.0 + LANE * lanes if sources else COLUMN_GAP) if left else 0.0
    heights = {}
    for key in _THRUST_CHAMBER:
        heights[key] = lay.place(key, x, W_CHAMBER).h
    stack = sum(heights.values())
    step = heights["injector"] / (len(sources) + 1)
    top = sources[0][2] - step if sources else (height - stack) / 2.0
    top = max(0.0, min(top, height - stack))
    cursor = top
    for key in _THRUST_CHAMBER:
        lay.boxes[key].y = cursor
        cursor += heights[key]
    height = max(height, cursor)

    first = left + 12.0 + (LANE if beside else 0.0)
    for i, (key, sx, sy) in enumerate(sources):
        port = top + step * (i + 1)
        # A line that rises to its port keeps left of the ones below it; one that falls, right.
        slot = i if sy > port else len(sources) - 1 - i
        lane = first + slot * LANE
        straight = abs(sy - port) <= 1.0
        lay.route(key, "injector", [(sx, port), (x, port)] if straight else
                  [(sx, sy), (lane, sy), (lane, port), (x, port)])
    if jacket is None:
        return
    chamber = lay.boxes["chamber"]
    if beside:
        into = (jacket.bottom - 18.0 if lay.top.cycle == EXPANDER
                else jacket.cy + (14.0 if lay.top.coolant == OX else -14.0))
        lane = left + 12.0             # and off the height of every line that passes it
        leave = next(y for y in (chamber.bottom - 10.0, chamber.cy, chamber.y + 10.0)
                     if all(abs(y - sy) > 8.0 for _key, _sx, sy in sources))
        points = [(chamber.x, leave), (lane, leave), (lane, into), (jacket.right, into)]
    else:                              # a jacket before a preburner: round the outside
        below = lay.top.coolant == FUEL
        edge, lane = height + OUTER if below else -OUTER, chamber.right + OUTER
        points = [(chamber.right, chamber.cy), (lane, chamber.cy), (lane, edge),
                  (jacket.cx, edge), (jacket.cx, jacket.bottom if below else jacket.y)]
    lay.route("chamber", "jacket", points)


def _arrange(top: Topology) -> _Layout:
    """Columns from the left; one that this cycle does not use is closed up."""
    lay = _Layout(top)
    if top.component("supply.oxidiser") is None:
        _thrust_chamber(lay, 0.0, 0.0)
        return lay
    burner = any(c.kind == "burner" for c in top.components)
    x = W_SOURCE + (50.0 if top.cycle == FULL_FLOW else COLUMN_GAP) if burner else 0.0
    height = _pump_column(lay, x)
    right = x + W_PUMP
    if burner:
        _source_column(lay, 0.0)
    middle = right + COLUMN_GAP
    used = False
    if top.cycle == EXPANDER:
        _expander_jacket(lay, middle)
        used = True
    elif top.component("jacket") is not None and top.cycle != FULL_FLOW:
        _middle_jacket(lay, middle)
        used = True
    if top.component("exhaust") is not None:
        turbine = lay.boxes["turbine"]
        exhaust = lay.place("exhaust", middle, W_MIDDLE, centre=turbine.cy)
        lay.route("turbine", "exhaust", [(turbine.right, turbine.cy), (exhaust.x, turbine.cy)])
        used = True
    _thrust_chamber(lay, middle + W_MIDDLE if used else right, height)
    return lay


def _detail(component: Component, v: ValueRow) -> str:
    value = f"{v.text} {v.unit}".rstrip() + f" · {v.state}" if v.known else v.text
    lines = [f"{component.title}: {v.label}", value + (f" · {v.source}" if v.source else "")]
    return "\n".join(lines + [t for t in (v.reason, v.note) if t])


#: kind -> its words in the legend
_LEGEND: Final = (("oxidiser", "Oxidiser"), ("fuel", "Fuel"), ("gas", "Drive gas"),
                  ("shaft", "Shaft"), ("heat", "Heat into the coolant"))


def layout(top: Topology) -> dict[str, Any]:
    """Boxes, values and lines in pixels, as rows for the page's models."""
    lay = _arrange(top)
    corners = ([(b.x, b.y) for b in lay.boxes.values()]
               + [(b.right, b.bottom) for b in lay.boxes.values()]
               + [p for _link, points in lay.routes for p in points])
    dx = MARGIN - min(p[0] for p in corners)
    dy = MARGIN - min(p[1] for p in corners)
    boxes, values, lines = [], [], []
    for c in top.components:
        b = lay.boxes[c.key]
        place = {"boxKey": c.key, "bx": b.x + dx, "by": b.y + dy, "bw": b.w, "bh": b.h}
        fx, fy, size = _figure(c, b)
        outline, turning = symbol(c.kind, size) if size else ("", "")
        boxes.append({**place, "boxTitle": c.title, "boxKind": c.kind,
                      "boxBoundary": c.boundary, "figureX": fx, "figureY": fy,
                      "figureSize": size, "figurePath": outline, "wheelPath": turning})
        for i, v in enumerate(c.values):
            values.append({**place, "by": b.y + dy + TITLE_H + ROW_H * i, "bh": ROW_H,
                           "rowId": v.row_id, "shortLabel": v.short, "valueText": v.text,
                           "valueUnit": v.unit, "valueMark": v.mark,
                           "valueState": v.state or MISSING, "valueKnown": v.known,
                           "fullLabel": v.label, "valueSource": v.source,
                           "valueWhy": " ".join(t for t in (v.reason, v.note) if t),
                           "detail": _detail(c, v)})
    for link, points in lay.routes:
        moved = [(px + dx, py + dy) for px, py in points]
        others = [[(px + dx, py + dy) for px, py in p] for k, p in lay.routes if k is not link]
        lines.append(stream_row(link.key, link.kind, moved,
                                _symbol_place(moved, others) if link.kind == "shaft" else None))
    drawn = {link.kind for link in top.links}
    return {"title": top.title, "boxes": boxes, "values": values, "lines": lines,
            "kinds": [{"kindKey": k, "kindWord": word} for k, word in _LEGEND if k in drawn],
            "width": max(p[0] for p in corners) + dx + MARGIN,
            "height": max(p[1] for p in corners) + dy + MARGIN}
