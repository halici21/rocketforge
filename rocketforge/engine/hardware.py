"""HW-1: the solid parts of a thrust chamber, sized from a recorded concept. Qt-free.

``size_hardware`` takes the lengths, pressures and flows of a :class:`ConceptRecord` and the
designer's stated strengths and speeds, and gives every part of the chamber its size: the jacket,
the injector's two plates and cavity, the dome, the bolted flange and the two propellant lines.
A size is *needed* (the relation's own number) and *made* (the next half millimetre, and at least
the stated least wall). Nothing has a default. A missing input or an engine that cannot be built
says why.

Design record: ``docs/engineering/design/HW1_ENGINE_HARDWARE.md``. SI units.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Final

from rocketforge.engineering import structure as st

from .concept import ConceptRecord
from .injector import Branch

__all__ = ["HARDWARE_FIELDS", "HardwareError", "HardwareInputs", "HardwareSpec", "PartSize",
           "element_rings", "size_hardware"]

MM: Final = 1.0e-3
#: Sizes are made in half millimetres.
STEP: Final = 0.5 * MM
#: Places around the bolt, in bolt diameters: rib to seal, seal to bolt circle, bolt to rim.
SEAL_OFFSET: Final = 0.75
BOLT_OFFSET: Final = 1.5
EDGE: Final = 1.5
#: The clearance hole, and the closest two bolts, in bolt diameters.
CLEARANCE: Final = 1.1
BOLT_SPACING: Final = 2.5
#: Dome: radius over height.
DOME_ASPECT: Final = 2.0
#: The cavity is at least this many feed holes high.
CAVITY_HOLES: Final = 1.4
#: Least metal between two elements or an element and the wall, in post diameters.
ELEMENT_GAP: Final = 0.5


class HardwareError(ValueError):
    """The stated numbers are valid but no such part can be made."""


_above = (lambda v: v > 0.0, "above zero")
#: (field, name in messages, domain, domain in words). Page order.
HARDWARE_FIELDS: Final = (
    ("safety_factor", "safety factor", lambda v: v >= 1.0, "1 or above"),
    ("jacket_strength", "strength of the jacket", *_above),
    ("body_strength", "strength of the injector and flanges", *_above),
    ("least_wall", "least wall", *_above),
    ("elements", "number of injector elements",
     lambda v: v >= 1.0 and float(v).is_integer(), "a whole number, 1 or above"),
    ("post_wall", "wall of an injector post", *_above),
    ("feed_holes", "number of feed holes",
     lambda v: v >= 4.0 and float(v).is_integer(), "a whole number, 4 or above"),
    ("liquid_velocity", "velocity in the propellant lines", *_above),
    ("cavity_velocity", "velocity into the injector cavity", *_above),
    ("bolt_diameter", "bolt diameter",
     lambda v: round(v / MM, 6) in st.BOLT_PITCHES, "an ISO coarse size, M4 to M30"),
    ("bolt_proof", "proof stress of the bolts", *_above),
    ("bolt_preload", "preload, share of the proof stress", lambda v: 0.0 < v <= 1.0,
     "above 0 and at most 1"),
    ("separation_factor", "factor against opening of the joint", lambda v: v >= 1.0,
     "1 or above"),
)
_NAMES: Final = {key: name for key, name, _accepts, _words in HARDWARE_FIELDS}


@dataclass(frozen=True, slots=True)
class HardwareInputs:
    """SI: Pa, m, m/s. ``None`` is "not stated"."""

    safety_factor: float | None = None
    jacket_strength: float | None = None         # yield strength at the wall's temperature
    body_strength: float | None = None
    least_wall: float | None = None              # what can be made and handled
    elements: float | None = None                # coaxial, a post inside a sleeve
    post_wall: float | None = None
    feed_holes: float | None = None              # collector to cavity
    liquid_velocity: float | None = None
    cavity_velocity: float | None = None
    bolt_diameter: float | None = None
    bolt_proof: float | None = None
    bolt_preload: float | None = None
    separation_factor: float | None = None

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that is out of its domain."""
        out = []
        for key, name, accepts, words in HARDWARE_FIELDS:
            value = getattr(self, key)
            if value is not None and not (math.isfinite(value) and accepts(value)):
                out.append(("HARDWARE_INPUT_INVALID", key, f"The {name} must be {words}."))
        return tuple(out)

    @property
    def missing(self) -> tuple[str, ...]:
        return tuple(_NAMES[f.name] for f in fields(self) if getattr(self, f.name) is None)


@dataclass(frozen=True, slots=True)
class PartSize:
    """One size of one part. ``needed`` is None when the size is chosen, not calculated."""

    part: str
    label: str
    made: float
    needed: float | None = None
    rule: str = ""


@dataclass(frozen=True, slots=True)
class HardwareSpec:
    """Everything the solid model needs beyond the hot-gas wall. SI."""

    dome_branch: Branch                          # through the dome and the posts
    side_branch: Branch                          # through the jacket or the injector's rim
    cooled: bool
    chamber_radius: float
    liner_radius: float                          # over the ribs, or the plain wall's inside
    jacket: float                                # the pressure wall around the liner, or the plain wall
    flange: float
    seal_radius: float
    bolt_circle: float
    rim_radius: float
    bolt_diameter: float
    bolts: int
    load: float                                  # N, that tries to open the joint
    face_plate: float
    middle_plate: float
    cavity: float
    room_radius: float                           # of the cavity
    dome: float
    dome_height: float
    element_places: tuple[tuple[float, float], ...]
    element_pitch: float
    post_bore: float                             # diameters
    post_outer: float
    sleeve_bore: float
    feed_holes: int
    feed_hole: float
    dome_line: float                             # bores
    side_line: float
    ring_bore: float                             # the inlet manifold ring; 0 without a jacket
    dome_line_wall: float
    side_line_wall: float
    ring_wall: float
    sizes: tuple[PartSize, ...]
    notes: tuple[str, ...] = ()

    def of(self, part: str) -> tuple[PartSize, ...]:
        return tuple(size for size in self.sizes if size.part == part)


def element_rings(count: int) -> tuple[int, ...]:
    """Elements on the axis and on each ring. A full pattern of k rings holds 1 + 3k(k + 1)."""
    if count < 1:
        raise ValueError("an injector has at least one element")
    rings = 0
    while 1 + 3 * rings * (rings + 1) < count:
        rings += 1
    if rings == 0:
        return (1,)
    full = 3 * rings * (rings + 1)
    out = [1] + [round((count - 1) * 6 * k / full) for k in range(1, rings)]
    return (*out, count - sum(out))


def _places(rings: tuple[int, ...], pitch: float) -> tuple[tuple[float, float], ...]:
    out = [(0.0, 0.0)]
    for k, n in enumerate(rings[1:], start=1):
        for j in range(n):
            a = 2.0 * math.pi * (j + 0.5 * (k % 2)) / n
            out.append((k * pitch * math.cos(a), k * pitch * math.sin(a)))
    return tuple(out)


def _mm(value: float) -> str:
    return f"{value / MM:.2f} mm"


def _bar(value: float) -> str:
    return f"{value / 1.0e5:.0f} bar"


@dataclass(slots=True)
class _Bench:
    """Collects the sizes with the sentence that explains each."""

    least: float
    sizes: list[PartSize]

    def make(self, part: str, label: str, needed: float, rule: str) -> float:
        made = math.ceil(max(needed, self.least) / STEP * (1.0 - 1.0e-9)) * STEP
        self.sizes.append(PartSize(part, label, made, needed, rule))
        return made

    def note(self, part: str, label: str, value: float, rule: str = "",
             needed: float | None = None) -> float:
        self.sizes.append(PartSize(part, label, value, needed, rule))
        return value


def size_hardware(record: ConceptRecord, inputs: HardwareInputs, *,
                  chamber_radius: float, wall_radius: Mapping[float, float] | None = None,
                  densities: Mapping[str, float] | None = None) -> HardwareSpec:
    """Size the parts around the hot-gas wall of ``record``.

    ``wall_radius`` gives the radius over the ribs at each recorded channel station, by its
    ``x``. ``densities`` may hold ``dome_line``, ``side_line`` and ``cavity``, in kg/m^3; the
    record's own injector densities stand in for the ones that are absent.
    """
    problems = inputs.issues()
    if problems:
        raise HardwareError(problems[0][2])
    if inputs.missing:
        raise HardwareError("Not stated: " + ", ".join(inputs.missing) + ".")

    def need(row_id: str) -> float:
        row = record.row(row_id)
        if row is None or not row.known or row.value is None:
            label = row_id if row is None else row.label.lower()
            raise HardwareError(f"The recorded concept has no {label}"
                                + (f": {row.reason}." if row is not None and row.reason else "."))
        return row.value

    def maybe(row_id: str) -> float | None:
        row = record.row(row_id)
        return None if row is None or not row.known else row.value

    known = dict(densities or {})
    cooled = bool(record.profile)
    side = Branch(record.inputs.cooling.coolant) if cooled else Branch.FUEL
    dome = Branch.OXIDISER if side is Branch.FUEL else Branch.FUEL
    chamber_pressure = maybe("closure.injector_face_pressure") or need("requirement.chamber_pressure")
    drop = {b: need(f"injector.pressure_drop.{b.value}") for b in Branch}
    behind = {b: chamber_pressure + drop[b] for b in Branch}         # the pressure in each manifold
    flow = {b: need(f"chamber.{b.value}_mass_flow") for b in Branch}
    area = {b: maybe(f"closure.injection_area.{b.value}") or need(f"injector.flow_area.{b.value}")
            for b in Branch}
    stored = {b: need(f"injector.density.{b.value}") for b in Branch}
    jacket_stress = inputs.jacket_strength / inputs.safety_factor
    body_stress = inputs.body_strength / inputs.safety_factor
    bench, notes = _Bench(inputs.least_wall, []), []
    d = inputs.bolt_diameter

    if cooled and "side_line" not in known:
        notes.append(f"The density of the {side.value} at the inlet of its channels is not known here: no fluid "
                     "model is installed. Its line and the inlet ring are sized for the warm "
                     f"{side.value} at the injector ({stored[side]:.3g} kg/m³), so they are much larger than needed.")

    # --- the wall that holds the pressure around the chamber
    if cooled:
        wall = need("channel.wall_thickness")
        liner = chamber_radius + wall + need("channel.chamber_depth")
        spans = dict(wall_radius or {})
        station = max(record.profile, key=lambda p: p.pressure * spans.get(p.x, liner))
        reach = spans.get(station.x, liner)
        needed = st.cylinder_thickness(station.pressure, reach, jacket_stress)
        jacket = bench.make("jacket", "Jacket wall", needed,
                            f"t = p r / σ with the coolant at {_bar(station.pressure)} "
                            f"and a radius of {_mm(reach)}")
    else:
        liner = chamber_radius
        jacket = bench.make("jacket", "Chamber wall",
                            st.cylinder_thickness(chamber_pressure, liner, jacket_stress),
                            f"t = p r / σ at the chamber's {_bar(chamber_pressure)}")
        notes.append("No cooling channel is recorded, so the wall is drawn plain. It carries the "
                     "pressure; that it stays cold enough is not checked.")

    # --- the joint
    seal = liner + SEAL_OFFSET * d
    circle = seal + BOLT_OFFSET * d
    rim = circle + EDGE * d
    load, opened = st.separating_load(behind[dome], seal), "between the injector and the dome"
    if cooled:
        # below the injector the gas works on the chamber and the coolant on the ring around it
        end = max((p for p in record.profile), key=lambda p: (-p.x, p.pressure))
        lower = (st.separating_load(chamber_pressure, chamber_radius + wall)
                 + st.separating_load(end.pressure, seal, chamber_radius + wall))
        if lower > load:
            load, opened = lower, "between the chamber and the injector"
        leaving = need("cooling.coolant_outlet_pressure")
        surplus = leaving - behind[side]
        between = (f"The coolant leaves the channels at {_bar(leaving)} and the injector needs "
                   f"{_bar(behind[side])}.")
        if surplus > 0.05 * behind[side]:
            notes.append(f"{between} A valve or an orifice has to take the {_bar(surplus)} between them; "
                         "it is not drawn.")
        elif surplus < 0.0:
            notes.append(f"{between} The coolant cannot reach the chamber.")
    stress_area = st.bolt_stress_area(d, st.BOLT_PITCHES[round(d / MM)] * MM)
    bolts = st.bolt_count(load, stress_area, inputs.bolt_proof, inputs.bolt_preload,
                          inputs.separation_factor)
    bolts += bolts % 2
    if bolts * BOLT_SPACING * d > 2.0 * math.pi * circle:
        raise HardwareError(f"The flange needs {bolts} bolts of M{d / MM:.0f} and they do not fit "
                            "on their circle. Choose a larger or a stronger bolt.")
    bench.note("bolts", f"Bolts, M{d / MM:.0f}", float(bolts),
               f"preload ≥ {inputs.separation_factor:g} × the {load / 1e3:.0f} kN that open the joint "
               f"{opened}")
    flange = bench.make(
        "flange", "Flange", st.ring_flange_thickness(load, circle - seal, liner,
                                                     rim - CLEARANCE * d, body_stress),
        "σ = 3 F e / (π t² r ln(R / r)): the ring turned by the bolts outside the seal")

    # --- the injector
    count = int(inputs.elements)
    post_bore = math.sqrt(4.0 * area[dome] / (count * math.pi))
    post_outer = post_bore + 2.0 * inputs.post_wall
    sleeve = math.sqrt(post_outer ** 2 + 4.0 * area[side] / (count * math.pi))
    rings = element_rings(count)
    room = chamber_radius - max(0.03 * chamber_radius, 1.0 * MM)
    gap = ELEMENT_GAP * post_outer
    pitch = (room - 0.5 * sleeve - gap) / max(len(rings) - 1, 1)
    around = min((2.0 * k * pitch * math.sin(math.pi / n) for k, n in enumerate(rings[1:], start=1)
                  if n > 1), default=pitch)
    closest = min(pitch, around)
    if closest < sleeve + gap:
        raise HardwareError(f"{count} elements with a {_mm(sleeve)} sleeve do not fit on the "
                            "injector face. State another number of elements.")
    bench.note("posts", f"Post bore, {dome.value}", post_bore, "the LIQ-6 area over the elements")
    bench.note("posts", f"Sleeve bore, {side.value}", sleeve,
               "the LIQ-6 area as a gap around the post")
    face = bench.make(
        "block", "Face plate", st.clamped_plate_thickness(
            drop[side], room, body_stress, st.ligament_efficiency(closest, sleeve)),
        f"σ = ¾ p r² / (η t²) with the {_bar(drop[side])} drop across it")
    middle = bench.make(
        "block", "Plate between the propellants", st.clamped_plate_thickness(
            max(behind.values()), room, body_stress, st.ligament_efficiency(closest, post_outer)),
        f"σ = ¾ p r² / (η t²) with one side at {_bar(max(behind.values()))} and the other empty")
    inside = known.get("cavity", stored[side])
    feed_holes = int(inputs.feed_holes)
    feed_hole = st.bore_diameter(flow[side] / feed_holes, inside, inputs.cavity_velocity)
    open_share = 1.0 - rings[-1] * post_outer / (2.0 * math.pi * pitch * max(len(rings) - 1, 1))
    if open_share <= 0.0:
        raise HardwareError("The posts close the injector's cavity. State fewer elements.")
    height = flow[side] / (inside * inputs.cavity_velocity * 2.0 * math.pi * room * open_share)
    cavity = bench.make("block", f"Cavity height, {side.value}",
                        max(height, CAVITY_HOLES * feed_hole),
                        "the flow between the outer posts at the stated velocity, and room for the "
                        "feed holes")
    if cooled:
        bench.note("block", "Feed holes", feed_hole,
                   f"{feed_holes} holes at {inputs.cavity_velocity:g} m/s")
        if feed_holes * 1.2 * feed_hole > 2.0 * math.pi * room:
            raise HardwareError("The feed holes do not fit around the cavity. State more velocity "
                                "or another number of holes.")

    # --- the dome and the lines
    dome_wall = bench.make(
        "dome", "Dome", st.ellipsoidal_dome_thickness(behind[dome], chamber_radius, body_stress),
        f"t = 1.2 p a / σ at the knuckle of a 2:1 ellipse, {_bar(behind[dome])}")
    dome_line = st.bore_diameter(flow[dome], known.get("dome_line", stored[dome]),
                                 inputs.liquid_velocity)
    if dome_line > 1.2 * chamber_radius:
        raise HardwareError("The inlet line is as wide as the dome. State a higher line velocity.")
    side_flow = need("cooling.coolant_flow") if cooled else flow[side]
    side_line = st.bore_diameter(side_flow, known.get("side_line", stored[side]),
                                 inputs.liquid_velocity)
    side_pressure = need("cooling.coolant_inlet_pressure") if cooled else behind[side]
    at_speed = f"the flow at {inputs.liquid_velocity:g} m/s"
    bench.note("dome_line", f"Bore, {dome.value} line", dome_line, at_speed)
    dome_line_wall = bench.make("dome_line", f"Wall, {dome.value} line", st.cylinder_thickness(
        behind[dome], 0.5 * dome_line, body_stress), "t = p r / σ")
    bench.note("side_line", f"Bore, {side.value} line", side_line, at_speed)
    side_line_wall = bench.make("side_line", f"Wall, {side.value} line", st.cylinder_thickness(
        side_pressure, 0.5 * side_line, body_stress), "t = p r / σ")
    ring_bore = ring_wall = 0.0
    if cooled:
        ring_bore = bench.note("ring", "Bore, inlet ring", side_line / math.sqrt(2.0),
                               "each half of the ring carries half the flow")
        ring_wall = bench.make("ring", "Wall, inlet ring", st.cylinder_thickness(
            side_pressure, 0.5 * ring_bore, body_stress), "t = p r / σ")

    return HardwareSpec(
        dome_branch=dome, side_branch=side, cooled=cooled, chamber_radius=chamber_radius,
        liner_radius=liner, jacket=jacket, flange=flange, seal_radius=seal, bolt_circle=circle,
        rim_radius=rim, bolt_diameter=d, bolts=bolts, load=load, face_plate=face,
        middle_plate=middle, cavity=cavity, room_radius=room, dome=dome_wall,
        dome_height=chamber_radius / DOME_ASPECT, element_places=_places(rings, pitch),
        element_pitch=closest, post_bore=post_bore, post_outer=post_outer, sleeve_bore=sleeve,
        feed_holes=feed_holes, feed_hole=feed_hole, dome_line=dome_line, side_line=side_line,
        ring_bore=ring_bore, dome_line_wall=dome_line_wall, side_line_wall=side_line_wall,
        ring_wall=ring_wall, sizes=tuple(bench.sizes), notes=tuple(notes))


