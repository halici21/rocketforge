"""The component scenes of the engine concept, as data. Qt-free.

``scene(key, topology, record)`` gives one scene (``ENGINE_CONCEPT_ANIMATION.md``
§6): outlines, streams, wheels and texts in pixels, and the steps that walk
through it. One QML file draws them all, so the geometry is tested here.

Three lengths are scaled by a value: the power bars, the O/F bars and the two
heat arrows (§4.3). The section of chamber, nozzle and envelope is drawn from the
recorded lengths on one scale for both axes, along the LIQ-14 wall when the
record has one. Everything else is placed for
reading. A length that the record lacks is not filled in: the drawing ends there
and gives the ledger's reason. Without a record the section is a fixed outline
and no value is shown.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Final

from rocketforge.engine.concept import ConceptRecord
from rocketforge.engineering.nozzle_contour import (
    ConvergingWall,
    DivergingWall,
    bell_wall,
    conical_wall,
)

from . import engine_schematic_service as schematic
from . import engine_tour_service as tours
from .engine_schematic_service import (
    EXPANDER,
    FULL_FLOW,
    GAS_GENERATOR,
    OPEN,
    PRESSURE_FED,
    Topology,
)
from .engine_tour_service import Stop, Tour

__all__ = ["OUTLINE", "SCENES", "Scene", "Section", "scene", "section_of"]

#: (key, tab title) in the order of the page.
SCENES: Final = (("turbopump", "Turbopump"), ("drive", "Drive gas"), ("cooling", "Cooling"),
                 ("chamber", "Injector and chamber"), ("nozzle", "Nozzle"),
                 ("envelope", "Envelope"))
WIDTH: Final = 880.0
ROW_H, TITLE_H = 16.0, 20.0
BAR_LENGTH, FLUX_LENGTH, RATIO_LENGTH = 520.0, 78.0, 170.0
_OTHER: Final = {"oxidiser": "fuel", "fuel": "oxidiser"}
#: Points on each arc, cone or parabola of a contour.
WALL_NODES: Final = 24
Point = tuple[float, float]
Rows = Iterable[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class Scene:
    key: str
    title: str
    honesty: str
    plan: dict[str, Any]
    tour: Tour
    missing: str = ""                       # why there is no drawing, "" when there is one


# =============================================================================
# the section: recorded lengths, one scale
# =============================================================================

@dataclass(frozen=True, slots=True)
class Section:
    """Diameters and lengths along the axis, in metres (or in throat diameters: the outline)."""

    throat: float
    chamber: float
    cylinder: float
    converging: float
    exit: float
    nozzle: float | None = None             # throat plane to exit, None when not stated
    bell: bool = False
    forward: float | None = None            # ahead of the injector face
    envelope: float | None = None           # diameter
    cooled_diameter: float | None = None    # where the cooled wall ends, past the throat
    cooled_length: float | None = None
    ahead: ConvergingWall | None = None     # the recorded contour, None when there is none
    behind: DivergingWall | None = None

    @property
    def face_to_throat(self) -> float:
        return self.cylinder + self.converging

    @property
    def dashed(self) -> bool:
        """A bell that has a length and no wall."""
        return self.bell and self.nozzle is not None and self.behind is None

    def chamber_wall(self) -> list[Point]:
        """(distance behind the throat plane, radius), from the injector face to the throat."""
        cells = () if self.ahead is None else reversed(self.ahead.converging_cells(WALL_NODES))
        return [(-self.face_to_throat, self.chamber / 2), (-self.converging, self.chamber / 2),
                *_on_wall(cells, self.throat), (0.0, self.throat / 2)]

    def nozzle_wall(self, end: float, diameter: float) -> list[Point]:
        """The same from the throat to a station: along the contour, or straight without one."""
        cells = () if self.behind is None else self.behind.cells(
            1.0, min((diameter / self.throat) ** 2, self.behind.area_ratio), WALL_NODES)
        return [(0.0, self.throat / 2), *_on_wall(cells, self.throat), (end, diameter / 2)]


def _on_wall(cells: Iterable[Any], throat: float) -> list[Point]:
    """A contour's own stations as points."""
    return [(cell.x, throat / 2 * math.sqrt(cell.area_ratio)) for cell in cells]


#: The fixed outline of a lesson, in throat diameters. No record can reach it.
OUTLINE: Final = Section(throat=1.0, chamber=1.8, cylinder=1.5, converging=0.9, exit=3.6,
                         nozzle=3.4, forward=0.9, envelope=4.4, cooled_diameter=1.9,
                         cooled_length=1.4)


def _number(record: ConceptRecord, row_id: str) -> float | None:
    row = record.row(row_id)
    return None if row is None or not row.known else row.value


def _contour_ahead(record: ConceptRecord) -> ConvergingWall | None:
    """The recorded wall from the injector face to the throat (LIQ-14 §3)."""
    needed = [_number(record, key) for key in (
        "chamber.throat_diameter", "chamber.contraction_ratio", "chamber.converging_half_angle",
        "contour.upstream_radius", "contour.cylinder_length", "contour.injector_to_throat_length")]
    if any(v is None for v in needed):
        return None
    return ConvergingWall(needed[0] / 2.0, *needed[1:])


def _contour_behind(record: ConceptRecord) -> DivergingWall | None:
    """The recorded wall from the throat to the exit. The ledger has its area when it exists."""
    if _number(record, "contour.nozzle_wall_area") is None:
        return None
    bell = record.row("mass.nozzle_shape").text == "bell"
    throat, *stated = (_number(record, key) for key in (
        "chamber.throat_diameter", "chamber.area_ratio",
        "mass.bell_fraction" if bell else "mass.nozzle_half_angle", "contour.downstream_radius",
        *(("contour.initial_angle", "contour.exit_angle") if bell else ())))
    return (bell_wall if bell else conical_wall)(throat / 2.0, *stated)


def section_of(record: ConceptRecord) -> Section | None:
    """The record's own lengths. None when the chamber has no full geometry.

    A LIQ-14 contour has its own cylinder and its own length to the throat, because the
    rounded edge takes its volume from the cylinder. A half without one is LIQ-5's or LIQ-11's.
    """
    needed = [_number(record, f"chamber.{k}") for k in (
        "throat_diameter", "chamber_diameter", "cylinder_length", "converging_length",
        "exit_diameter")]
    if any(v is None for v in needed):
        return None
    throat, ahead, behind = needed[0], _contour_ahead(record), _contour_behind(record)
    if ahead is not None:
        needed[2:4] = ahead.cylinder_length, ahead.length - ahead.cylinder_length
    ratio, angle = (_number(record, f"cooling.{k}") for k in ("cooled_area_ratio",
                                                              "diverging_half_angle"))
    end = length = None
    if ratio is not None and ratio > 1.0 and (angle or behind is not None):
        end = throat * math.sqrt(ratio)                     # a circle's diameter from its area
        length = (behind.position(ratio) if behind is not None
                  else (end - throat) / (2.0 * math.tan(angle)))
    shape = record.row("mass.nozzle_shape")
    return Section(*needed, nozzle=_number(record, "mass.nozzle_length"),
                   bell=shape is not None and shape.text == "bell",
                   forward=_number(record, "mass.forward_length"),
                   envelope=_number(record, "mass.envelope_diameter"),
                   cooled_diameter=end, cooled_length=length, ahead=ahead, behind=behind)


def _why(record: ConceptRecord | None, *row_ids: str) -> str:
    """The ledger's reason for the first of these rows that is open."""
    for row_id in row_ids:
        row = None if record is None else record.row(row_id)
        if row is not None and not row.known and row.reason:
            return row.reason
    return "not in this record"


# =============================================================================
# the stage: what a scene puts down
# =============================================================================

@dataclass(slots=True)
class _Stage:
    top: Topology
    record: ConceptRecord | None
    shapes: list[dict] = field(default_factory=list)
    lines: list[dict] = field(default_factory=list)
    wheels: list[dict] = field(default_factory=list)
    texts: list[dict] = field(default_factory=list)
    boxes: list[dict] = field(default_factory=list)
    steps: list[Stop] = field(default_factory=list)
    picks: dict[str, Stop] = field(default_factory=dict)
    height: float = 0.0

    # -- drawing --------------------------------------------------------------

    def shape(self, part: str, points: Iterable[Point] | str, ink: str = "wall", fill: str = "",
              width: float = 2.0, dashed: bool = False, closed: bool = False) -> None:
        if isinstance(points, str):
            path = points
        else:
            path = " ".join(f"{'L' if i else 'M'} {x:.2f} {y:.2f}"
                            for i, (x, y) in enumerate(points)) + (" Z" if closed else "")
        self.shapes.append({"shapeKey": f"{part}#{len(self.shapes)}", "partKey": part,
                            "shapePath": path, "shapeInk": ink, "shapeFill": fill,
                            "shapeWidth": width, "shapeDashed": dashed})

    def rect(self, part: str, x: float, y: float, w: float, h: float, **look: Any) -> None:
        self.shape(part, [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], closed=True, **look)

    def stream(self, part: str, kind: str, points: list[Point], head: bool = True,
               shown: bool = True) -> None:
        """A line with marks. ``shown`` False: the marks alone, where no pipe exists."""
        row = schematic.stream_row(f"{part}#{len(self.lines)}", kind, points, head=head)
        self.lines.append({**row, "partKey": part, "lineShown": shown})

    def wheel(self, part: str, cx: float, cy: float, size: float, kind: str) -> None:
        outline, turning = schematic.symbol(kind, size)
        self.wheels.append({"partKey": part, "wx": cx - size / 2, "wy": cy - size / 2,
                            "wsize": size, "outlinePath": outline, "wheelPath": turning})

    def _text(self, part: str, x: float, y: float, w: float, h: float, role: str, align: str,
              label: str, v: schematic.ValueRow | None = None) -> None:
        self.texts.append({"textKey": f"{part}#{len(self.texts)}", "partKey": part, "tx": x,
                           "ty": y, "tw": w, "th": h, "textRole": role, "textAlign": align,
                           "textLabel": label, "textValue": "" if v is None else v.text,
                           "textUnit": "" if v is None else v.unit,
                           "textMark": "" if v is None else v.mark,
                           "textKnown": v is None or v.known,
                           "rowId": "" if v is None else v.row_id})
        self.height = max(self.height, y + h)

    def text(self, part: str, x: float, y: float, w: float, text: str, role: str = "note",
             align: str = "left", lines: int = 1) -> None:
        self._text(part, x, y, w, TITLE_H if role == "title" else 14.0 * lines + 2.0, role, align,
                   text)

    def value(self, part: str, x: float, y: float, w: float, v: schematic.ValueRow) -> None:
        self._text(part, x, y, w, ROW_H, "value", "left", v.short, v)

    def table(self, part: str, x: float, y: float, w: float, title: str, rows: Rows) -> float:
        """A part's name over its ledger rows. Returns its bottom. A lesson has only the name;
        a record without any of the rows has no table, since a bare name reads as a lost value."""
        values = self.values(rows)
        if self.record is not None and not values:
            return y
        self.text(part, x, y, w, title, role="title")
        y += TITLE_H
        for v in values:
            self.value(part, x, y, w, v)
            y += ROW_H
        return y

    def area(self, part: str, x: float, y: float, w: float, h: float) -> None:
        """Where a press picks this part."""
        self.boxes.append({"boxKey": part, "boxTitle": part, "bx": x, "by": y, "bw": w, "bh": h})
        self.height = max(self.height, y + h)

    # -- words ----------------------------------------------------------------

    def values(self, rows: Rows) -> tuple[schematic.ValueRow, ...]:
        if self.record is None:
            return ()
        return tuple(schematic.value_row(self.record, row_id, short) for short, row_id in rows
                     if self.record.row(row_id) is not None)

    def number(self, row_id: str) -> float | None:
        return None if self.record is None else _number(self.record, row_id)

    def step(self, title: str, text: str, *parts: str, relation: str = "",
             source: str = "") -> None:
        self.steps.append(Stop(title, text, relation, source, tuple(dict.fromkeys(parts))))

    def pick(self, part: str, title: str, text: str, rows: Rows = (),
             also: Iterable[str] = ()) -> None:
        self.picks[part] = Stop(title, text, lit=tuple(dict.fromkeys((part, *also))),
                                values=self.values(rows))

    def done(self, key: str, honesty: str, whole: str) -> Scene:
        title = dict(SCENES)[key]
        for box in self.boxes:
            box["boxTitle"] = self.picks[box["boxKey"]].title
        plan = {"width": WIDTH, "height": self.height + 4.0, "shapes": self.shapes,
                "lines": self.lines, "wheels": self.wheels, "texts": self.texts,
                "boxes": self.boxes}
        return Scene(key, title, honesty, plan,
                     Tour(Stop(title, whole), tuple(self.steps), self.picks))


def _none(key: str, why: str) -> Scene:
    title = dict(SCENES)[key]
    return Scene(key, title, "", {}, Tour(Stop(title, why), ()), missing=why)


def scene(key: str, top: Topology, record: ConceptRecord | None) -> Scene:
    """One component scene of a topology; ``record`` is None for a lesson."""
    return _BUILDERS[key](_Stage(top, record))


def _no_turbine(s: _Stage, key: str) -> Scene | None:
    if s.top.cycle == PRESSURE_FED:
        return _none(key, "A pressure-fed engine has no pump, no turbine and no drive gas. The "
                          "pressure of its supplies does their work.")
    if s.top.cycle == OPEN:
        return _none(key, " ".join(s.top.notes) or "The record leaves the cycle open.")
    return None


def _title(top: Topology, key: str) -> str:
    component = top.component(key)
    assert component is not None, key
    return component.title


def _names(top: Topology, keys: Iterable[str]) -> str:
    return ", ".join(_title(top, k) for k in dict.fromkeys(keys))


# =============================================================================
# turbopump (LIQ-8 §3.1 to §3.3, LIQ-10 §3)
# =============================================================================

def _pump_rows(top: Topology, key: str) -> tuple[tuple[str, str], ...]:
    """A pump's rows; its power is the last one."""
    if key == "kick":
        b = _OTHER[top.drive]
        return (("Δp", f"cycle.kick_pump_rise.{b}"), ("Flow", f"cycle.kick_pump_flow.{b}"),
                ("Power", f"cycle.kick_pump_power.{b}"))
    b = key.partition(".")[2]
    out = ("injector.required_pressure" if top.cycle == GAS_GENERATOR        # LIQ-8 P3
           else "cycle.pump_discharge_pressure")
    return (("p in", f"cycle.pump_inlet_pressure.{b}"), ("p out", f"{out}.{b}"),
            ("Δp", f"cycle.pump_pressure_rise.{b}"), ("Flow", f"cycle.pump_flow.{b}"),
            ("η pump", f"cycle.pump_efficiency.{b}"), ("Power", f"cycle.pump_power.{b}"))


def _turbine_rows(top: Topology, key: str) -> tuple[tuple[str, str], ...]:
    tail = key[len("turbine"):]
    inlet = ("cycle.turbine_inlet_pressure" if top.cycle == EXPANDER
             else f"cycle.drive_pressure{tail}")
    return (("p in", inlet), ("p ratio", f"cycle.turbine_pressure_ratio{tail}"),
            ("T in", f"cycle.turbine_gas_temperature{tail}"),
            ("Flow", f"cycle.turbine_flow{tail}"),
            ("η turbine", f"cycle.turbine_efficiency{tail}"),
            ("Power", f"cycle.turbine_power{tail}"))


def _is_turbine(key: str) -> bool:
    return key.startswith("turbine")


def _shafts(top: Topology) -> list[list[str]]:
    """The wheels of each shaft, in the order drawn. The order is not in the model."""
    if top.cycle == FULL_FLOW:
        return [["pump.oxidiser", "turbine.oxidiser"], ["turbine.fuel", "pump.fuel"]]
    wheels = ["pump.oxidiser", "turbine", "pump.fuel"]
    if top.component("kick") is not None:
        wheels = ["kick", *wheels] if top.drive == "fuel" else [*wheels, "kick"]
    return [wheels]


_HIGH, _LOW, _SHAFT_Y, _WHEEL = 6.0, 212.0, 109.0, 100.0


def _wheel_column(s: _Stage, key: str, cx: float, column: float) -> float:
    """One wheel, its streams up or down through it, and its rows. Returns the bottom."""
    top, turbine = s.top, _is_turbine(key)
    into = [k for k in top.links if k.target == key and k.kind not in ("shaft", "heat")]
    out = [k for k in top.links if k.source == key and k.kind not in ("shaft", "heat")]
    kind = (into or out)[0].kind if into or out else "gas"
    # the rim of the sign on the wheel's vertical centre line
    rim = _WHEEL * (0.28 if turbine else 0.46)
    sources, targets = _names(top, (k.source for k in into)), _names(top, (k.target for k in out))
    if turbine:
        s.stream(key, kind, [(cx, _HIGH), (cx, _SHAFT_Y - rim)])
        s.stream(key, kind, [(cx, _SHAFT_Y + rim), (cx, _LOW)])
    else:
        s.stream(key, kind, [(cx, _LOW), (cx, _SHAFT_Y + rim)])
        s.stream(key, kind, [(cx, _SHAFT_Y - rim), (cx, _HIGH)])
    s.wheel(key, cx, _SHAFT_Y, _WHEEL, "turbine" if turbine else "pump")
    wide = column / 2.0 - 14.0
    above = f"from {sources}" if turbine else f"to {targets}" if targets else ""
    below = (f"to {targets}" if targets else "") if turbine else f"from {sources}"
    for words, y, lines in ((above, _HIGH, 3), (below, _LOW - 42.0, 3)):
        if words:
            s.text(key, cx + 10.0, y, wide, words, lines=lines)
    rows = _turbine_rows(top, key) if turbine else _pump_rows(top, key)
    bottom = s.table(key, cx - column / 2.0 + 12.0, _LOW + 14.0, column - 24.0, _title(top, key),
                     rows)
    s.area(key, cx - column / 2.0 + 4.0, 0.0, column - 8.0, _LOW + 10.0)
    s.pick(key, _title(top, key), tours.component_text(top, key), rows)
    return bottom


def _turbopump(s: _Stage) -> Scene:
    none = _no_turbine(s, "turbopump")
    if none is not None:
        return none
    top, shafts = s.top, _shafts(s.top)
    wheels = [k for w in shafts for k in w]
    column = WIDTH / len(wheels)
    centres = {k: column * (i + 0.5) for i, k in enumerate(wheels)}
    for shaft in shafts:
        for a, b in zip(shaft, shaft[1:]):
            s.stream("shaft", "shaft", [(centres[a] + _WHEEL * (0.34 if _is_turbine(a) else 0.46),
                                         _SHAFT_Y),
                                        (centres[b] - _WHEEL * (0.3 if _is_turbine(b) else 0.46),
                                         _SHAFT_Y)], head=False)
    bottom = max(_wheel_column(s, k, centres[k], column) for k in wheels)
    pumps = [k for k in wheels if not _is_turbine(k)]
    turbines = [k for k in wheels if _is_turbine(k)]
    expander = top.cycle == EXPANDER
    s.pick("shaft", "Shaft", "It carries the turbine's power to the pumps. Nothing flows along it, "
                             "and the drawing shows no speed.",
           (("η_m", "cycle.mechanical_efficiency"),), also=wheels)
    s.step("Each pump lifts its propellant",
           "In the drawing a stream climbs through a pump, from the low pressure at the bottom to "
           "the high pressure at the top.", *pumps,
           relation="P = ṁ · Δp / (ρ · η_pump)", source="LIQ-8 §3.1")
    s.step("The warm coolant falls through the turbine" if expander
           else "The drive gas falls through the turbine",
           "It enters at a high pressure and leaves at a low one. What it loses on the way turns "
           "the wheel.", *turbines,
           relation="P = ṁ_turbine · w" if expander
           else "w = η_turbine · cp · T · (1 − π^((1−γ)/γ))",
           source="LIQ-10 §3.7" if expander else "LIQ-8 §3.2")
    s.step("The shaft joins them",
           "The power goes from the turbine to the pumps along the shaft, less the mechanical "
           "loss.", "shaft", *wheels)
    _power_bars(s, shafts, bottom + 16.0)
    return s.done("turbopump",
                  "SCHEMATIC — EVERY WHEEL TURNED TO FACE YOU; THE ORDER ON THE SHAFT, THE SIZES "
                  "AND THE SPEED CARRY NO MEANING",
                  "Pumps and turbines share a shaft. The pressure grows from the bottom of the "
                  "drawing to its top: a pump lifts its stream, and a turbine lets its stream down.")


def _power_bars(s: _Stage, shafts: list[list[str]], y: float) -> None:
    """Turbine power, with its mechanical loss, against the pump powers on that shaft (§4.3)."""
    if s.record is None:
        return
    wheels = [w for shaft in shafts for w in shaft]
    power_row = {w: (_turbine_rows if _is_turbine(w) else _pump_rows)(s.top, w)[-1][1]
                 for w in wheels}
    power = {w: s.number(row) for w, row in power_row.items()}
    efficiency = s.number("cycle.mechanical_efficiency")
    if efficiency is None or any(v is None for v in power.values()):
        # a turbine's inlet and flow first: the power row only points at them
        roots = [row for w in wheels if _is_turbine(w)
                 for label, row in _turbine_rows(s.top, w) if label in ("p in", "Flow")]
        why = _why(s.record, "cycle.mechanical_efficiency", *roots, *power_row.values())
        s.text("balance", 12.0, y, WIDTH - 24.0, f"No power bars are drawn: {why}.", lines=2)
        s.pick("balance", "Power balance", "The bars need the power of every wheel on the shaft, "
                                           "and the record does not have all of them.")
        return
    scale = BAR_LENGTH / max(power[w] for w in wheels if _is_turbine(w))
    s.text("balance", 12.0, y, WIDTH - 24.0, "Power on the shaft, all bars on one scale",
           role="title")
    first = y
    y += TITLE_H + 2.0
    for shaft in shafts:
        turbine, x0 = next(w for w in shaft if _is_turbine(w)), 172.0
        full = power[turbine] * scale
        net = full * efficiency
        s.text("balance", 12.0, y - 1.0, 156.0, _title(s.top, turbine))
        s.rect("balance", x0, y, net, 13.0, ink="gas", fill="gas", width=1.0)
        s.rect("balance", x0 + net, y, full - net, 13.0, ink="thin", width=1.0, dashed=True)
        s.text("balance", x0 + full + 8.0, y - 1.0, 150.0, "dashed: mechanical loss")
        y += 18.0
        pumps, x = [w for w in shaft if not _is_turbine(w)], x0
        s.text("balance", 12.0, y - 1.0, 156.0, "Pumps on its shaft" if len(pumps) > 1
               else _title(s.top, pumps[0]))
        for wheel in pumps:
            branch = _OTHER[s.top.drive] if wheel == "kick" else wheel.partition(".")[2]
            s.rect("balance", x, y, power[wheel] * scale, 13.0, ink=branch,
                   fill="" if wheel == "kick" else branch, width=1.5)
            x += power[wheel] * scale
        if len(pumps) > 1:
            names = {"pump.oxidiser": "oxidiser", "pump.fuel": "fuel", "kick": "kick pump"}
            s.text("balance", x0 + full + 8.0, y - 1.0, 170.0, ", ".join(names[w] for w in pumps))
        y += 24.0
    s.area("balance", 0.0, first, WIDTH, y - first - 6.0)
    s.step("The power balances",
           "The bar of the turbine without its loss is as long as the bars of its pumps together. "
           "This condition fixes the flow through the turbine.", "balance",
           relation="η_m · P_turbine = ΣP_pump", source="LIQ-8 §3.3")
    s.pick("balance", "Power balance",
           "All bars have one scale. The solid bar of a turbine is its power times the mechanical "
           "efficiency, and the dashed end is the loss.",
           (("η_m", "cycle.mechanical_efficiency"),
            *((_title(s.top, w), row) for w, row in power_row.items())), also=wheels)


# =============================================================================
# drive gas (LIQ-8 §3.2, LIQ-10 §3.3 to §3.7)
# =============================================================================

def _vessel(x: float, y: float, w: float, h: float) -> list[Point]:
    """A burner: a body with a neck to the right. A sign, not a shape of one."""
    return [(x, y), (x + w * 0.72, y), (x + w * 0.88, y + h * 0.3), (x + w, y + h * 0.3),
            (x + w, y + h * 0.7), (x + w * 0.88, y + h * 0.7), (x + w * 0.72, y + h), (x, y + h)]


def _burner_row(s: _Stage, tail: str, y: float) -> float:
    """One burner with its two feeds, its turbine and its rows. Returns the bottom."""
    top, burner, turbine = s.top, f"burner{tail}", f"turbine{tail}"
    bx, by, bw, bh = 300.0, y + 20.0, 150.0, 96.0
    s.shape(burner, _vessel(bx, by, bw, bh), fill="part", closed=True)
    for branch, at in (("oxidiser", by + 22.0), ("fuel", by + bh - 22.0)):
        part = f"feed.{branch}"
        link = next(k for k in top.links if k.target == burner and k.kind == branch)
        s.stream(part, branch, [(20.0, at), (bx, at)])
        s.text(part, 20.0, at - 20.0, 270.0, f"{branch.capitalize()} from "
                                             f"{_names(top, [link.source])}")
        for v in s.values(r for r in tours.stream_rows(top, link)[0] if r[0] == "Flow"):
            s.value(part, 20.0, at + 5.0, 180.0, v)
    middle = by + bh / 2.0
    s.stream(burner, "gas", [(bx + 14.0, middle), (bx + bw, middle)], head=False, shown=False)
    s.stream("gas", "gas", [(bx + bw, middle), (625.0, middle)])
    s.wheel(turbine, 660.0, middle, 100.0, "turbine")
    s.stream("gas", "gas", [(694.0, middle), (862.0, middle)])
    s.text("gas", 722.0, middle - 20.0, 156.0, "to " + _names(
        top, (k.target for k in top.links if k.source == turbine and k.kind != "shaft")))
    rows = [("O/F", f"cycle.drive_mixture_ratio{tail}"), ("p", f"cycle.drive_pressure{tail}"),
            ("T gas", f"cycle.turbine_gas_temperature{tail}"),
            ("T limit", "cycle.turbine_temperature_limit")]
    if not tail:
        rows.append(("Share y", "cycle.preburner_share"))
    turbine_rows = (("Flow", f"cycle.turbine_flow{tail}"),
                    ("Share", f"cycle.turbine_flow_share{tail}"),
                    ("p out", f"cycle.turbine_exit_pressure{tail}"),
                    ("T out", f"cycle.turbine_exit_temperature{tail}"))
    under = by + bh + 10.0
    low = max(s.table(burner, 300.0, under, 190.0, _title(top, burner), rows),
              s.table(turbine, 570.0, under, 200.0, _title(top, turbine), turbine_rows),
              _ratio_bars(s, f"cycle.drive_mixture_ratio{tail}", under))
    s.area(burner, bx, by, bw, bh)
    s.area(turbine, 610.0, middle - 46.0, 100.0, 92.0)
    s.pick(burner, _title(top, burner), tours.component_text(top, burner), rows)
    s.pick(turbine, _title(top, turbine), tours.component_text(top, turbine), turbine_rows)
    return low


def _ratio_bars(s: _Stage, row_id: str, y: float) -> float:
    """O/F of the burner and the chamber: an oxidiser bar of O/F units over a fuel bar of one."""
    ratios = (("Burner", s.number(row_id)),
              ("Chamber", s.number("requirement.oxidiser_fuel_ratio")))
    if any(v is None for _word, v in ratios):
        return y
    unit = RATIO_LENGTH / max(1.0, *(v for _word, v in ratios))
    s.text("ratio", 20.0, y, 250.0, "Oxidiser over fuel, by mass", role="title")
    y += TITLE_H + 2.0
    for word, ratio in ratios:
        s.text("ratio", 20.0, y + 2.0, 54.0, word)
        s.rect("ratio", 78.0, y, ratio * unit, 8.0, ink="oxidiser", fill="oxidiser", width=1.0)
        s.rect("ratio", 78.0, y + 10.0, unit, 8.0, ink="fuel", width=1.5)
        y += 26.0
    return y


def _drive(s: _Stage) -> Scene:
    none = _no_turbine(s, "drive")
    if none is not None:
        return none
    if s.top.cycle == EXPANDER:
        return _drive_expander(s)
    top = s.top
    tails = (".oxidiser", ".fuel") if top.cycle == FULL_FLOW else ("",)
    burners, turbines = [f"burner{t}" for t in tails], [f"turbine{t}" for t in tails]
    y = 0.0
    for tail in tails:
        y = _burner_row(s, tail, y) + 12.0
    feeds = ("feed.oxidiser", "feed.fuel")
    for branch, part in zip(("oxidiser", "fuel"), feeds):
        links = [k for k in top.links if k.target in burners and k.kind == branch]
        rows = dict.fromkeys(r for k in links for r in tours.stream_rows(top, k)[0])
        s.pick(part, f"{branch.capitalize()} for the burner",
               f"The {branch} that burns before the chamber. It comes from: "
               f"{_names(top, (k.source for k in links))}.", rows, also=burners)
    generator = top.cycle == GAS_GENERATOR
    s.pick("gas", "Drive gas", "The gas of the burner. It goes through the turbine" + (
        " and leaves the engine." if generator else " and then burns again in the chamber."),
        [row for t in tails for row in (("Flow", f"cycle.turbine_flow{t}"),
                                        ("T", f"cycle.turbine_gas_temperature{t}"))],
        also=(*burners, *turbines))
    word = "Both preburners get" if len(tails) == 2 else (
        "The gas generator gets" if generator else "The preburner gets")
    s.step(f"{word} oxidiser and fuel",
           "The two streams meet at a mixture ratio far from the chamber's. One of them is in "
           "large excess, so a part of it stays unburned.", *feeds, *burners)
    if any(t["partKey"] == "ratio" for t in s.texts):
        s.step("The mixture ratio sets the gas temperature",
               "The bars show oxidiser over fuel by mass, for the burner and for the chamber. The "
               "two pairs differ because a turbine stands less heat than a cooled chamber.",
               "ratio", *burners)
        s.pick("ratio", "Mixture ratios", "In each pair the fuel bar is one unit long, and the "
               "oxidiser bar is O/F units long.",
               [*(("O/F", f"cycle.drive_mixture_ratio{t}") for t in tails),
                ("O/F", "requirement.oxidiser_fuel_ratio")], also=burners)
    s.step("The gas drives the turbine",
           "It expands through the turbine and cools. How much of it is needed follows from the "
           "power that the pumps take.", "gas", *burners, *turbines,
           relation="η_m · P_turbine = ΣP_pump",
           source="LIQ-8 §3.3" if generator else "LIQ-10 §3.4" if len(tails) == 2
           else "LIQ-10 §3.3")
    return s.done("drive", "SCHEMATIC — A CHEMICAL EQUILIBRIUM AT ONE PRESSURE, NOT A FLAME; "
                           "SHAPES AND SIZES CARRY NO MEANING",
                  "A part of the propellant burns here only to make gas for the turbine."
                  if generator else "Propellant burns here first, to make gas for the turbine, and "
                                    "again in the chamber.")


def _drive_expander(s: _Stage) -> Scene:
    top, kind = s.top, s.top.coolant
    if not kind:
        return _none("drive", "The drive gas of an expander is its coolant, and the record does "
                              "not state the coolant.")
    flow = 62.0
    s.text("jacket", 250.0, 8.0, 220.0, "Cooling jacket", role="title", align="center")
    s.shape("jacket", [(250.0, 34.0), (470.0, 34.0)], width=2.0)
    s.shape("jacket", [(250.0, 90.0), (470.0, 90.0)], width=5.0)
    s.text("coolant", 20.0, flow - 20.0, 220.0, f"{kind.capitalize()} from its pump")
    s.stream("coolant", kind, [(20.0, flow), (250.0, flow)])
    s.stream("jacket", kind, [(250.0, flow), (470.0, flow)], head=False, shown=False)
    for x in (290.0, 360.0, 430.0):
        s.stream("heat", "heat", [(x, 148.0), (x, 95.0)])
    s.text("heat", 250.0, 152.0, 220.0, "heat from the chamber wall", align="center")
    s.stream("gas", kind, [(470.0, flow), (625.0, flow)])
    s.wheel("turbine", 660.0, flow, 100.0, "turbine")
    s.stream("gas", kind, [(694.0, flow), (862.0, flow)])
    s.text("gas", 722.0, flow - 20.0, 156.0, "to Main injector")
    s.stream("bypass", kind, [(540.0, flow), (540.0, 140.0), (862.0, 140.0)])
    s.text("bypass", 560.0, 146.0, 300.0, "past the turbine, to the same injector")
    cold = (("Flow", "cooling.coolant_flow"), ("T in", "cooling.coolant_inlet_temperature"),
            ("p in", "cooling.coolant_inlet_pressure"))
    warm = (("Heat", "cooling.heat_load"), ("T out", "cooling.coolant_outlet_temperature"),
            ("p out", "cooling.coolant_outlet_pressure"))
    drive = (("Flow", "cycle.turbine_flow"), ("Bypass", "cycle.turbine_bypass"),
             ("p in", "cycle.turbine_inlet_pressure"),
             ("p ratio", "cycle.turbine_pressure_ratio"),
             ("T out", "cycle.turbine_exit_temperature"))
    s.table("coolant", 20.0, 182.0, 200.0, "Coolant, cold", cold)
    s.table("jacket", 262.0, 182.0, 200.0, "Coolant, warm", warm)
    s.table("turbine", 570.0, 182.0, 200.0, _title(top, "turbine"), drive)
    s.area("turbine", 610.0, flow - 46.0, 100.0, 92.0)
    s.area("jacket", 250.0, 8.0, 220.0, 84.0)
    s.pick("coolant", "Cold coolant", "The whole coolant flow leaves its pump for the jacket.",
           cold)
    s.pick("jacket", "Cooling jacket", tours.component_text(top, "jacket"), warm,
           also=("heat", "coolant"))
    s.pick("heat", "Heat of the wall", "The heat that crosses the wall into the coolant is all the "
                                       "energy that the turbine can use.", warm[:1],
           also=("jacket",))
    s.pick("turbine", "Turbine", tours.component_text(top, "turbine"), drive, also=("gas",))
    s.pick("gas", "Warm coolant", "It drives the turbine and goes on to the injector. Nothing has "
                                  "burned.", drive[:1], also=("jacket", "turbine"))
    s.pick("bypass", "Past the turbine", "The flow that the turbine does not need. It joins the "
                                         "turbine exhaust at the injector.", drive[1:2])
    s.step("The coolant comes cold and at high pressure",
           "Its pump gives the pressure for the jacket, the turbine and the injector together.",
           "coolant", relation="p_pump out → jacket → turbine → injector", source="LIQ-10 §3.7")
    s.step("The wall warms it",
           "The heat of the chamber wall is the only energy that the cycle takes up.", "heat",
           "jacket", relation="h_out = h_in + Q / ṁ_coolant", source="LIQ-9 §3.4")
    s.step("It drives the turbine",
           "The turbine takes as much flow as the power of the pumps asks for.", "gas", "turbine",
           relation="ṁ_turbine = ΣP_pump / (η_m · w)", source="LIQ-10 §3.7")
    s.step("The rest goes past",
           "If the turbine needed more than the whole flow, the cycle would not close.", "bypass",
           relation="bypass = 1 − ṁ_turbine / ṁ_coolant", source="LIQ-10 §3.7")
    return s.done("drive", "SCHEMATIC — THE ENERGY OF THE COOLANT, NOT A JACKET DESIGN; SHAPES "
                           "AND SIZES CARRY NO MEANING",
                  "An expander has no burner. Its drive gas is the coolant, warmed by the wall.")


# =============================================================================
# scenes on the section: cooling, chamber, nozzle, envelope
# =============================================================================

@dataclass(frozen=True, slots=True)
class _Axis:
    """Lengths to pixels: one scale, the axis at ``y``, the throat plane at ``x``."""

    x: float
    y: float
    scale: float

    def at(self, along: float, radius: float = 0.0) -> Point:
        """``along`` from the throat plane, positive to the exit. Positive radius: upwards."""
        return self.x + along * self.scale, self.y - radius * self.scale


def _fit(ahead: float, behind: float, diameter: float, x: float, y: float, w: float,
         h: float) -> _Axis:
    """The largest scale at which the section fits the window, set in its middle."""
    scale = min(w / (ahead + behind), h / diameter)
    left = x + (w - (ahead + behind) * scale) / 2.0
    return _Axis(left + ahead * scale, y + h / 2.0, scale)


def _walls(s: _Stage, part: str, axis: _Axis, points: list[Point], **look: Any) -> None:
    """A wall and its mirror image."""
    s.shape(part, [axis.at(a, r) for a, r in points], **look)
    s.shape(part, [axis.at(a, -r) for a, r in points], **look)


def _centre_line(s: _Stage, axis: _Axis, start: float, end: float) -> None:
    s.shape("", [axis.at(start), axis.at(end)], ink="thin", width=1.0, dashed=True)


def _gas(s: _Stage, part: str, axis: _Axis, g: Section, start: float, end: float) -> None:
    """Straight marks inside the throat radius: a direction, no velocity field (§6)."""
    lane = 0.3 * g.throat
    for r in (0.0, lane, -lane) if lane * axis.scale >= 13.0 else (0.0,):
        s.stream(part, "gas", [axis.at(start, r), axis.at(end, r)], head=False, shown=False)


def _dim_v(s: _Stage, part: str, axis: _Axis, along: float, diameter: float, name: str) -> None:
    """A diameter with its short name. The table under the drawing has the value.

    The name stands at the upper end, clear of the axis and its marks: beside the line, or
    above the wall when the diameter is small.
    """
    (x, top), (_x, low) = axis.at(along, diameter / 2), axis.at(along, -diameter / 2)
    s.shape(part, f"M {x - 4:.2f} {top:.2f} L {x + 4:.2f} {top:.2f} M {x:.2f} {top:.2f} "
                  f"L {x:.2f} {low:.2f} M {x - 4:.2f} {low:.2f} L {x + 4:.2f} {low:.2f}",
            ink="thin", width=1.0)
    tall = low - top >= 150.0
    s.text(part, x + 5.0 if tall else x - 11.0, top + 4.0 if tall else top - 20.0, 22.0, name,
           role="symbol", align="left" if tall else "center")


def _dim_h(s: _Stage, part: str, axis: _Axis, a: float, b: float, y: float, name: str) -> None:
    x0, x1 = axis.at(a)[0], axis.at(b)[0]
    s.shape(part, f"M {x0:.2f} {y - 4:.2f} L {x0:.2f} {y + 4:.2f} M {x0:.2f} {y:.2f} "
                  f"L {x1:.2f} {y:.2f} M {x1:.2f} {y - 4:.2f} L {x1:.2f} {y + 4:.2f}",
            ink="thin", width=1.0)
    s.text(part, (x0 + x1) / 2.0 - 15.0, y + 3.0, 30.0, name, role="symbol", align="center")


#: The letters of the dimension lines, in words.
_SYMBOLS: Final = {"Dc": "chamber diameter", "Dt": "throat diameter", "De": "exit diameter",
                   "D": "envelope diameter", "Lcyl": "cylinder length", "Lcon": "convergent length",
                   "Lf": "length ahead of the injector face", "Lc": "injector face to throat",
                   "Ln": "nozzle length", "L": "engine length"}


def _tables(s: _Stage, y: float, tables: Iterable[tuple[str, str, Rows]]) -> None:
    """The letters in words, then up to four tables side by side. A lesson has no tables."""
    used = dict.fromkeys(t["textLabel"] for t in s.texts if t["textRole"] == "symbol")
    if used:
        words = " · ".join(f"{name} {_SYMBOLS[name]}" for name in used)
        s.text("", 12.0, y, WIDTH - 24.0, words)
        y += 22.0
    if s.record is None:
        return
    tables = tuple(tables)
    column = WIDTH / len(tables)
    for i, (part, title, rows) in enumerate(tables):
        s.table(part, column * i + 12.0, y, min(column - 24.0, 220.0), title, rows)


def _section(s: _Stage, key: str) -> tuple[Section, Scene | None]:
    """The recorded section or the lesson's outline, and a scene that says why there is none."""
    g = OUTLINE if s.record is None else section_of(s.record)
    if g is not None:
        return g, None
    return OUTLINE, _none(key, "No section is drawn: " + _why(
        s.record, *(f"chamber.{k}" for k in ("throat_diameter", "chamber_diameter",
                                             "cylinder_length", "converging_length"))) + ".")


def _scale_words(s: _Stage) -> str:
    return ("SECTION FROM THE RECORDED DIAMETERS AND LENGTHS, ONE SCALE ON BOTH AXES"
            if s.record is not None else
            "ILLUSTRATIVE OUTLINE — NO RECORD, SO THESE ARE NOT THE PROPORTIONS OF AN ENGINE")


def _contour_words(g: Section, behind: bool = True) -> str:
    """Which drawn half is the recorded contour. ``behind``: the scene draws the nozzle wall."""
    if g.ahead is not None and (g.behind is not None or not behind):
        return "; THE WALL IS THE RECORDED CONTOUR"
    if g.ahead is not None:
        return "; AHEAD OF THE THROAT THE WALL IS THE RECORDED CONTOUR"
    if g.behind is not None and behind:
        return ("; BEHIND THE THROAT THE WALL IS THE RECORDED CONTOUR, AHEAD OF IT THE SHARP EDGE "
                "OF LIQ-5")
    return ""


def _chamber_length(g: Section) -> tuple[tuple[str, str], tuple[str, str]]:
    """The rows of the cylinder and of the length to the throat, for the wall that is drawn."""
    group = "chamber" if g.ahead is None else "contour"
    return (("Lcyl", f"{group}.cylinder_length"), ("Lc", f"{group}.injector_to_throat_length"))


def _cooling(s: _Stage) -> Scene:
    branch = s.top.coolant
    if not branch:
        return _none("cooling", "This lesson has no cooling jacket. Choose a cooled branch above."
                     if s.record is None else
                     "The record does not state a coolant, so no cooling is drawn.")
    g, none = _section(s, "cooling")
    if none is not None:
        return none
    ends = g.cooled_length is not None and g.cooled_diameter is not None
    behind = g.cooled_length if ends else g.converging * 0.35
    widest = max(g.chamber, g.cooled_diameter) if ends else g.chamber
    flux = [s.number("cooling.chamber_heat_flux"), s.number("cooling.throat_heat_flux")]
    known = None not in flux and max(flux) > 0.0
    arrows = [(part, words, along, radius, FLUX_LENGTH * (q / max(flux) if known else 0.5))
              for part, words, along, radius, q in (
                  ("flux.cylinder", "at the cylinder", -g.converging - g.cylinder / 2,
                   g.chamber / 2, flux[0]), ("flux.throat", "at the throat", 0.0, g.throat / 2,
                                             flux[1]))]
    axis = _fit(g.face_to_throat, behind, widest, 60.0, 0.0, 760.0, 190.0)
    highest = max(widest / 2 * axis.scale, *(r * axis.scale + 5.0 + n for *_a, r, n in arrows))
    axis = _Axis(axis.x, highest + 6.0, axis.scale)
    face = -g.face_to_throat
    _centre_line(s, axis, face, behind)
    s.shape("chamber", [axis.at(face, g.chamber / 2), axis.at(face, -g.chamber / 2)])
    wall = g.chamber_wall()
    if ends:
        wall += g.nozzle_wall(g.cooled_length, g.cooled_diameter)[1:]
    _walls(s, "wall", axis, wall, ink=branch, width=5.0)
    _gas(s, "chamber", axis, g, face * 0.8, behind)

    for part, words, along, radius, length in arrows:
        x, y = axis.at(along, radius)
        s.stream(part, "heat", [(x, y - 5.0), (x, y - 5.0 - length)])
        left = part == "flux.cylinder"                  # away from the arrow at the throat
        s.text(part, x - 105.0 if left else x + 9.0, y - 5.0 - length, 96.0, words,
               align="right" if left else "left")
    strip = axis.y + widest / 2 * axis.scale + 34.0
    for y in (strip, strip + 34.0):
        s.shape("coolant", [(250.0, y), (630.0, y)])
    s.stream("coolant", branch, [(150.0, strip + 17.0), (250.0, strip + 17.0)])
    s.stream("coolant", branch, [(250.0, strip + 17.0), (630.0, strip + 17.0)], head=False,
             shown=False)
    s.stream("coolant", branch, [(630.0, strip + 17.0), (730.0, strip + 17.0)])
    s.text("coolant", 40.0, strip + 9.0, 104.0, "coolant in", align="right")
    s.text("coolant", 738.0, strip + 9.0, 104.0, "coolant out")
    for x in (330.0, 440.0, 550.0):
        s.stream("heat", "heat", [(x, strip - 24.0), (x, strip - 3.0)])
    inlet = (("T in", "cooling.coolant_inlet_temperature"),
             ("p in", "cooling.coolant_inlet_pressure"), ("Flow", "cooling.coolant_flow"))
    outlet = (("T out", "cooling.coolant_outlet_temperature"),
              ("p out", "cooling.coolant_outlet_pressure"),
              ("T limit", "cooling.coolant_temperature_limit"))
    heat = (("Heat", "cooling.heat_load"), ("Wall area", "cooling.cooled_wall_area"),
            ("Cooled to", "cooling.cooled_area_ratio"))
    flux_rows = (("q cylinder", "cooling.chamber_heat_flux"),
                 ("q throat", "cooling.throat_heat_flux"), ("T wall", "cooling.wall_temperature"),
                 ("T wall max", "channel.highest_gas_wall"))
    _tables(s, strip + 48.0, (("coolant", "Coolant in", inlet), ("heat", "Heat balance", heat),
                              ("wall", "Heat flux at the wall", flux_rows),
                              ("coolant", "Coolant out", outlet)))
    left, high = axis.at(face, widest / 2)
    s.area("wall", left, high, axis.at(behind)[0] - left, widest * axis.scale)
    s.area("coolant", 150.0, strip, 580.0, 34.0)
    s.pick("wall", "Cooled wall", "The wall from the injector face to the end of the cooling. Its "
           "temperature on the gas side is stated, or it follows from a cooling channel. Its "
           "thickness is not drawn.", flux_rows,
           also=("flux.cylinder", "flux.throat", "chamber"))
    s.pick("heat", "Heat into the coolant", "The sum over the whole cooled wall. The coolant takes "
           "up all of it.", heat, also=("wall", "coolant"))
    s.pick("coolant", "Coolant", f"The {branch} goes in cold and comes out warm. The strip is its "
           "energy balance only and does not show which way it runs along the wall.",
           (*inlet, *outlet), also=("heat",))
    s.step("The hot gas heats the wall",
           "The gas gives heat to the wall all the way from the injector face. The heat flux is "
           "largest at the throat, where the most gas passes each unit of area.", "wall",
           "chamber", "flux.cylinder", "flux.throat", relation="q = h_g · (T_aw − T_wall)",
           source="LIQ-9 §3.1")
    s.step("The heat adds up along the cooled wall",
           "Each ring of the wall passes its heat on. The sum over the cooled length is the heat "
           "load.", "wall", "heat", relation="Q = ∫ q dA", source="LIQ-9 §3.3")
    s.step("The coolant carries it away",
           "The whole heat load goes into the coolant and raises its enthalpy. The coolant goes on "
           "into the engine, so the heat is not lost.", "coolant", "heat",
           relation="h_out = h_in + Q / ṁ_coolant", source="LIQ-9 §3.4")
    return s.done("cooling", _scale_words(s) + _contour_words(g, behind=ends)
                  + "; CHANNELS, WALL THICKNESS AND COOLANT DIRECTION ARE NOT DRAWN"
                  + ("" if known else "; THE LENGTHS OF THE HEAT ARROWS CARRY NO MEANING"),
                  f"The {branch} cools the chamber wall before it goes on." + (
                      " The two arrows on the wall are in the ratio of the recorded heat fluxes."
                      if known else ""))


def _chamber(s: _Stage) -> Scene:
    g, none = _section(s, "chamber")
    if none is not None:
        return none
    behind = g.converging * 0.2
    axis = _fit(g.face_to_throat, behind, g.chamber, 250.0, 22.0, 500.0, 190.0)
    face, burned = -g.face_to_throat, -g.face_to_throat * 0.76
    _centre_line(s, axis, face, behind)
    _walls(s, "chamber", axis, g.chamber_wall())
    (x, top), height = axis.at(face, g.chamber / 2), g.chamber * axis.scale
    s.rect("injector", x - 12.0, top, 12.0, height, fill="part")
    for branch, sign in (("oxidiser", 1.0), ("fuel", -1.0)):
        y, part = axis.at(face, sign * g.chamber * 0.28)[1], f"feed.{branch}"
        s.stream(part, branch, [(90.0, y), (x - 12.0, y)])
        s.stream(part, branch, [(x, y), (axis.at(burned)[0], y)], head=False, shown=False)
        s.text(part, 12.0, y - 8.0, 72.0, branch.capitalize(), align="right")
    s.shape("chamber", [axis.at(burned, g.chamber / 2), axis.at(burned, -g.chamber / 2)],
            ink="thin", width=1.0, dashed=True)
    _gas(s, "chamber", axis, g, burned, behind)
    low = top + height
    _dim_v(s, "chamber", axis, -g.converging - g.cylinder * 0.15, g.chamber, "Dc")
    _dim_v(s, "chamber", axis, 0.0, g.throat, "Dt")
    _dim_h(s, "chamber", axis, face, -g.converging, low + 14.0, "Lcyl")
    cylinder, whole = _chamber_length(g)
    if g.ahead is None:
        _dim_h(s, "chamber", axis, -g.converging, 0.0, low + 14.0, "Lcon")
        lengths, below = (cylinder, ("Lcon", "chamber.converging_length")), low + 42.0
    else:                                   # the ledger has no row for the rounded part alone
        _dim_h(s, "chamber", axis, face, 0.0, low + 38.0, "Lc")
        lengths, below = (cylinder, whole), low + 66.0

    def orifice(b: str) -> tuple[tuple[str, str], ...]:
        return (("Flow", f"chamber.{b}_mass_flow"), ("Δp", f"injector.pressure_drop.{b}"),
                ("Velocity", f"injector.injection_velocity.{b}"),
                ("Orifice area", f"injector.flow_area.{b}"),
                ("Cd", f"injector.discharge_coefficient.{b}"))
    gas = (("p1", "requirement.chamber_pressure"), ("T0", "requirement.chamber_temperature"),
           ("O/F", "requirement.oxidiser_fuel_ratio"), ("Flow", "chamber.mass_flow"),
           ("c* ideal", "chamber.characteristic_velocity"))
    size = (("Dc", "chamber.chamber_diameter"), ("Dt", "chamber.throat_diameter"),
            *lengths, ("L*", "chamber.characteristic_length"))
    _tables(s, below, (("feed.oxidiser", "Oxidiser orifices", orifice("oxidiser")),
                    ("feed.fuel", "Fuel orifices", orifice("fuel")),
                    ("chamber", "Gas in the chamber", gas), ("chamber", "Chamber size", size)))
    s.area("injector", x - 16.0, top, 20.0, height)
    s.area("chamber", x + 4.0, top, axis.at(0.0)[0] - x, height)
    for b in ("oxidiser", "fuel"):
        s.pick(f"feed.{b}", f"{b.capitalize()} injection", f"The {b} passes its orifices with a "
               "stated pressure drop. The drop and the density give the velocity, and the flow "
               "gives the area.", orifice(b), also=("injector",))
    s.pick("injector", "Injector face", tours.component_text(s.top, "injector"),
           (("Ox Δp", "injector.pressure_drop.oxidiser"),
            ("Fuel Δp", "injector.pressure_drop.fuel")), also=("feed.oxidiser", "feed.fuel"))
    s.pick("chamber", "Combustion chamber", tours.component_text(s.top, "chamber"), (*gas, *size))
    s.step("Each propellant passes its orifices",
           "The pressure drop of the injector speeds the propellant up. The flow then needs a "
           "certain orifice area.", "injector", "feed.oxidiser", "feed.fuel",
           relation="ṁ = C_d · A · √(2 · ρ · Δp)", source="LIQ-6")
    s.step("They burn to hot gas",
           "The model takes a chemical equilibrium at the chamber pressure. Where the burning ends "
           "is not in it: the dashed line marks only where this picture changes its marks.",
           "chamber")
    s.step("The throat sets the flow",
           "The chamber narrows to the throat, where the gas reaches the speed of sound. At a given "
           "chamber pressure the throat area fixes the mass flow.", "chamber",
           relation="ṁ = p_c · A_t / c*", source="LIQ-4")
    return s.done("chamber", _scale_words(s) + _contour_words(g, behind=False)
                  + "; NO FLAME POSITION, NO ORIFICE PATTERN",
                  "The injector lets both propellants into the chamber, where they burn. The gas "
                  "leaves through the throat.")


def _nozzle(s: _Stage) -> Scene:
    g, none = _section(s, "nozzle")
    if none is not None:
        return none
    known = g.nozzle is not None
    start, behind = -g.converging * 1.25, g.nozzle if known else g.converging * 0.15
    widest = max(g.exit, g.chamber) if known else g.chamber
    axis = _fit(-start, behind, widest, 90.0, 10.0, 700.0, 190.0)
    _centre_line(s, axis, start, behind)
    _walls(s, "throat", axis, [(start, g.chamber / 2), *g.chamber_wall()[1:]])
    _gas(s, "throat", axis, g, start, 0.0)
    _dim_v(s, "throat", axis, 0.0, g.throat, "Dt")
    tip, tail = axis.at(start)[0] - 70.0, axis.at(start)[0] - 14.0     # against the gas
    s.shape("thrust", [(tip + 8.0, axis.y), (tail, axis.y)], ink="accent", width=3.0)
    s.shape("thrust", [(tip, axis.y), (tip + 10.0, axis.y - 6.0), (tip + 10.0, axis.y + 6.0)],
            ink="", fill="accent", closed=True)
    s.text("thrust", tip, axis.y - 26.0, 60.0, "thrust")
    high, low = axis.y - widest * axis.scale / 2.0, axis.y + widest * axis.scale / 2.0
    y = low + 14.0
    if known:
        _walls(s, "exit", axis, g.nozzle_wall(g.nozzle, g.exit), dashed=g.dashed)
        _gas(s, "exit", axis, g, 0.0, g.nozzle)
        _dim_v(s, "exit", axis, g.nozzle, g.exit, "De")
        _dim_h(s, "exit", axis, 0.0, g.nozzle, y, "Ln")
        y += 26.0
    else:
        s.text("exit", 12.0, y, WIDTH - 24.0, "The section ends at the throat, because the nozzle "
               f"has no length: {_why(s.record, 'mass.nozzle_length', 'mass.engine_length')}.",
               lines=2)
        y += 38.0
    before = (("p1", "requirement.chamber_pressure"), ("T0", "requirement.chamber_temperature"),
              ("Flow", "chamber.mass_flow"))
    throat = (("Dt", "chamber.throat_diameter"), ("At", "chamber.throat_area"),
              ("Ru/Rt", "contour.upstream_radius"), ("Rd/Rt", "contour.downstream_radius"),
              *((("Initial angle", "contour.initial_angle"), ("Exit angle", "contour.exit_angle"))
                if g.bell else ()))
    out = (("p exit", "chamber.exit_pressure"), ("T exit", "chamber.exit_temperature"),
           ("Mach", "chamber.exit_mach"), ("De", "chamber.exit_diameter"),
           ("Ae/At", "chamber.area_ratio"), ("Ln", "mass.nozzle_length"))
    thrust = (("Target thrust", "requirement.target_thrust"),
              ("p ambient", "requirement.design_ambient_pressure"),
              ("Cf ideal", "chamber.thrust_coefficient"),
              ("Isp ideal", "chamber.specific_impulse"), ("Regime", "chamber.flow_regime"))
    _tables(s, y, (("throat", "Before the throat", before), ("throat", "Throat", throat),
                   ("exit", "Exit", out), ("thrust", "Thrust", thrust)))
    left, zero = axis.at(start)[0], axis.at(0.0)[0]
    s.area("throat", left, high, zero - left + 14.0, low - high)
    if known:
        s.area("exit", zero + 14.0, high, axis.at(g.nozzle)[0] - zero - 8.0, low - high)
    s.pick("throat", "Throat", "The smallest area, where the gas reaches the speed of sound. The "
           "part before it is a cone with a stated angle. A recorded contour rounds the edge on "
           "both sides with a stated radius.", (*before, *throat))
    s.pick("exit", "Exit", "The gas leaves here. The expansion is ideal and one-dimensional, so one "
           "pressure, one temperature and one Mach number stand for the whole plane.", out)
    s.pick("thrust", "Thrust", "The thrust has a momentum part and a pressure part. The pressure "
           "part is negative when the exit pressure is below the ambient pressure. The arrow "
           "shows only the direction.", thrust,
           also=("exit",))
    s.step("The gas speeds up to the throat",
           "As the area shrinks, the gas speeds up until it moves at the speed of sound in the "
           "throat.", "throat")
    s.step("The gas expands behind the throat",
           "Faster than sound, the gas goes on speeding up as the area grows. Its pressure and its "
           "temperature fall.", "exit", "throat",
           relation="A_e / A_t → Mach number → p_e, T_e", source="LIQ-4")
    s.step("The thrust follows",
           "The leaving gas pushes the engine. The pressure at the exit against the ambient "
           "pressure adds to the thrust or takes from it.", "thrust", "exit",
           relation="F = Cf · p_c · A_t", source="LIQ-4")
    shape = ("THE STRAIGHT WALL IS NO CONTOUR" if s.record is None else
             "NO NOZZLE LENGTH IN THE RECORD" if not known else
             "DASHED: A BELL HAS A LENGTH HERE BUT NO CONTOUR" if g.dashed else
             "THE STRAIGHT WALL IS THE CONE OF THE MODEL" if g.behind is None else "")
    return s.done("nozzle", _scale_words(s) + _contour_words(g) + (f"; {shape}" if shape else "")
                  + "; NO MACH FIELD, NO PLUME",
                  "The nozzle turns the pressure and the heat of the gas into speed, and the speed "
                  "into thrust.")


def _envelope(s: _Stage) -> Scene:
    g, none = _section(s, "envelope")
    if none is not None:
        return none
    known = g.nozzle is not None
    # a contour that lacks the radius ahead leaves the ledger without an engine length
    complete = (known and g.forward is not None and g.envelope is not None
                and (s.record is None or s.number("mass.engine_length") is not None))
    behind = g.nozzle if known else g.converging * 0.15
    face = -g.face_to_throat
    front = face - (g.forward or 0.0)
    widest = g.envelope if complete else max(g.exit, g.chamber) if known else g.chamber
    axis = _fit(-front, behind, widest, 60.0, 10.0, 700.0, 180.0)
    half = widest * axis.scale / 2.0
    _centre_line(s, axis, front, behind)
    _walls(s, "gas", axis, g.chamber_wall())
    s.shape("gas", [axis.at(face, g.chamber / 2), axis.at(face, -g.chamber / 2)])
    if known:
        _walls(s, "gas", axis, g.nozzle_wall(g.nozzle, g.exit), dashed=g.dashed)
    _gas(s, "gas", axis, g, face * 0.8, behind)
    if g.forward:
        x, y = axis.at(front, g.chamber / 2)
        s.rect("forward", x, y, g.forward * axis.scale, g.chamber * axis.scale, ink="thin",
               width=1.5, dashed=True)
    y = axis.y + half + 14.0
    if g.forward:
        _dim_h(s, "forward", axis, front, face, y, "Lf")
    _dim_h(s, "gas", axis, face, 0.0, y, "Lc")
    if known:
        _dim_h(s, "gas", axis, 0.0, g.nozzle, y, "Ln")
    y += 24.0
    if complete:
        x, high = axis.at(front, g.envelope / 2)
        s.rect("envelope", x, high, (behind - front) * axis.scale, 2.0 * half, ink="accent")
        _dim_v(s, "envelope", axis, behind + 12.0 / axis.scale, g.envelope, "D")
        _dim_h(s, "envelope", axis, front, behind, y, "L")
        y += 24.0
    else:
        s.text("envelope", 12.0, y, WIDTH - 24.0, "No envelope is drawn: "
               + _why(s.record, "mass.engine_length", "mass.envelope_diameter") + ".", lines=2)
        y += 34.0
    length = (("Lf", "mass.forward_length"), _chamber_length(g)[1],
              ("Ln", "mass.nozzle_length"), ("L", "mass.engine_length"))
    diameter = (("Hot gas", "mass.hot_gas_diameter"), ("Allowance", "mass.radial_allowance"),
                ("D", "mass.envelope_diameter"))
    shape = (("Shape", "mass.nozzle_shape"), ("Half-angle", "mass.nozzle_half_angle"),
             ("Bell length", "mass.bell_fraction"))
    _tables(s, y, (("envelope", "Length", length), ("envelope", "Diameter", diameter),
                   ("gas", "Nozzle", shape)))
    if g.forward:
        s.area("forward", axis.at(front)[0], axis.y - g.chamber * axis.scale / 2.0,
               g.forward * axis.scale, g.chamber * axis.scale)
    inner = max(g.exit, g.chamber) * axis.scale if known else g.chamber * axis.scale
    s.area("gas", axis.at(face)[0], axis.y - inner / 2.0, (behind - face) * axis.scale, inner)
    s.area("envelope", axis.at(front)[0], axis.y - half, (behind - front) * axis.scale, 2.0 * half)
    s.pick("gas", "Hot-gas section", "Chamber and nozzle, measured inside the wall. The nozzle is a "
           "cone or a bell of a stated length.", (*length[1:3], *diameter[:1], *shape))
    if g.forward:
        s.pick("forward", "Ahead of the injector face", "The stated length for the dome and the "
               "mounting, up to the attachment plane. Nothing in it is modelled.", length[:1])
    ahead = ("forward",) if g.forward else ()
    s.pick("envelope", "Envelope", "The box that the engine needs: a length and a diameter, not a "
           "layout. It does not say where a turbopump sits.", (*length, *diameter),
           also=("gas", *ahead))
    s.step("The lengths add up",
           "From the injector face to the throat the length follows from the chamber. Behind the "
           "throat it follows from the area ratio and the nozzle shape.", "gas", *ahead,
           relation="L = L_forward + L_face to throat + L_nozzle", source="LIQ-11 §3.2")
    s.step("The envelope holds everything",
           "The radial allowance covers the wall, the manifolds, the turbopumps and the lines. It "
           "is stated, because no model gives it.", "envelope", "gas",
           relation="D = D_hot gas + 2 · allowance", source="LIQ-11 §3.3")
    bell = "; DASHED NOZZLE: A BELL HAS A LENGTH HERE BUT NO CONTOUR" if g.dashed else ""
    return s.done("envelope", f"{_scale_words(s)}{_contour_words(g)}{bell}; A BOX, NOT A LAYOUT",
                  "The length and the diameter that the engine needs in a vehicle.")


_BUILDERS: Final = {"turbopump": _turbopump, "drive": _drive, "cooling": _cooling,
                    "chamber": _chamber, "nozzle": _nozzle, "envelope": _envelope}
