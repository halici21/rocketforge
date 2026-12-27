"""The thrust chamber as solid parts, fluids and a gas field, from a record and its hardware. Qt-free.

Positions are in *scene units*: 1000 to the height of the whole engine, +y towards the injector,
the throat plane at y = 0 and the section on z = 0. ``EngineSolids.scale`` is scene units per metre.

Two kinds of number meet here. What carries load, heat or flow comes from the record and from
:mod:`rocketforge.engine.hardware`. What only gives a part its outline (the length of a pipe stub,
the size of a coupling nut, a bolt head) is a stated share of a calculated one, in :data:`CHOSEN`.

Design record: ``docs/engineering/design/HW1_ENGINE_HARDWARE.md`` section 4.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

import numpy as np

from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.engine.hardware import DOME_ASPECT, HardwareSpec

from .solids import AROUND, HATCH, TAU, MeshData, Sheets, Solid, arc, around

__all__ = ["CHOSEN", "ChannelLine", "EngineSolids", "PARTS", "Wall"]

#: Part key -> (name, how far it moves in the exploded view, in scene units).
PARTS: Final = {
    "liner": ("Liner", -430.0), "jacket": ("Jacket", 0.0), "extension": ("Uncooled nozzle", -60.0),
    "ring": ("Inlet ring", 0.0), "side_line": ("Side line", 0.0), "side_nut": ("Coupling nut", 0.0),
    "flange": ("Chamber flange", 0.0), "seals": ("Seals", 40.0), "block": ("Injector body", 80.0),
    "posts": ("Injector posts", 140.0), "dome": ("Dome", 200.0), "dome_nut": ("Coupling nut", 260.0),
    "dome_line": ("Dome line", 300.0), "bolts": ("Flange bolts", 370.0)}

#: Shares that give an outline only. No calculation stands behind them.
CHOSEN: Final = {
    "neck": 0.7,             # the dome's neck, in line bores
    "stub": 2.4,             # a line that ends in the open, in bores
    "nut_flats": 1.55,       # a coupling nut across its flats, in line outer diameters
    "nut_height": 0.9,
    "head": 0.65,            # a bolt head and a nut, in bolt diameters (close to ISO 4014, 4032)
    "bolt_nut": 0.8,
    "bolt_flats": 1.6,
    "seal": 0.36,            # a seal's own thickness, in bolt diameters
    "post_rise": 0.6,        # a post above its plate, in post diameters
}


#: Moving marks along one channel and along one streamline.
COOLANT_MARKS: Final = 12
GAS_MARKS: Final = 16


@dataclass(frozen=True, slots=True)
class Wall:
    """The hot-gas wall from the injector face to the exit. Metres, x behind the throat."""

    x: np.ndarray
    r: np.ndarray
    cooled_to: float                 # where the channels end
    face: float                      # x of the injector face, negative


@dataclass(frozen=True, slots=True)
class ChannelLine:
    """The recorded cooling channel. Metres and kelvin; ``x`` rises."""

    count: int
    rib: float
    wall: float
    depth: Callable[[np.ndarray, np.ndarray], np.ndarray]        # (x, r) -> depth
    route: ChannelRoute
    split: float | None              # x where the channels double, one and a half passes
    inlet: float                     # x where the coolant enters
    x: np.ndarray
    gas_wall: np.ndarray
    coolant: np.ndarray
    speed: np.ndarray | None         # None when the coolant's density is not known


def _outward(x: np.ndarray, r: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Unit normal away from the gas, as (along y, along r)."""
    dx, dr = np.gradient(x), np.gradient(r)
    size = np.hypot(dx, dr)
    return dr / size, dx / size


class EngineSolids:
    """Builds each part once, when it is first asked for."""

    def __init__(self, wall: Wall, spec: HardwareSpec, channel: ChannelLine | None) -> None:
        self.wall, self.spec, self.channel = wall, spec, channel
        s = spec
        head = s.face_plate + s.cavity + s.middle_plate + s.flange + s.dome_height
        above = head + (CHOSEN["neck"] + CHOSEN["stub"]) * s.dome_line
        self.scale = 1000.0 / (wall.x[-1] - wall.x[0] + above)
        k = self.scale
        self.y_face = -wall.face * k
        self.y_cavity = self.y_face + s.face_plate * k
        self.y_plate = self.y_cavity + s.cavity * k
        self.y_top = self.y_plate + s.middle_plate * k           # the block's top
        self.y_dome = self.y_top + s.flange * k
        self.y_exit = -float(wall.x[-1]) * k
        self.top = self.y_face + above * k
        self.rc = s.chamber_radius * k
        self.liner = s.liner_radius * k
        self.floor = self.rc if channel is None else self.rc + channel.wall * k
        self.exit_radius = float(wall.r[-1]) * k
        self._solids: dict[str, Solid] = {}
        self._outer = self._profile()
        self.reach = 0.0
        self.side_height = 0.0
        self._ring = None if channel is None else self._place_ring()
        self._place_side()
        #: Seconds between two moving marks; the travel time decides, so a small engine and a large
        #: one show about as many.
        self.coolant_period = self.gas_period = 1.0

    # =========================================================================
    # curves
    # =========================================================================

    def _stations(self, start: float, end: float, count: int) -> np.ndarray:
        """Stations between two heights x, closer together near the throat."""
        even = np.linspace(start, end, count)
        near = np.linspace(max(start, -1.2 * self.wall.r.min()), min(end, 1.8 * self.wall.r.min()), count // 2)
        x = np.unique(np.concatenate([even, near[(near >= start) & (near <= end)]]))
        return x[np.concatenate([[True], np.diff(x) > 1.0e-7])]

    def _gas_wall(self, x: np.ndarray) -> np.ndarray:
        return np.interp(x, self.wall.x, self.wall.r)

    def _layers(self, x: np.ndarray, *offsets: np.ndarray | float) -> list[np.ndarray]:
        """(r, y) points at each distance outside the gas wall, in scene units."""
        r = self._gas_wall(x)
        up, out = _outward(x, r)
        k = self.scale
        return [np.stack([(r + out * d) * k, (-x + up * d) * k], 1) for d in offsets]

    def _depth(self, x: np.ndarray) -> np.ndarray:
        """From the gas wall to the top of the ribs."""
        c = self.channel
        assert c is not None
        return c.wall + c.depth(x, self._gas_wall(x))

    def _profile(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Stations and the two sides of the pressure wall, injector to its end."""
        wall = self.wall
        end = wall.x[-1] if self.channel is None else self.wall.cooled_to
        x = self._stations(wall.face, end, 90)
        base = 0.0 * x if self.channel is None else self._depth(x)
        inner, outer = self._layers(x, base, base + self.spec.jacket)
        return x, inner, outer

    # =========================================================================
    # where the coolant comes in
    # =========================================================================

    def _place_ring(self) -> dict[str, float | np.ndarray]:
        """The inlet ring sits on the jacket; its open side covers a slot in it."""
        c, s, k = self.channel, self.spec, self.scale
        assert c is not None
        _x, _inner, outer = self._outer
        step = np.hypot(*np.diff(outer, axis=0).T)
        along = np.concatenate([[0.0], np.cumsum(step)])
        bore, t = 0.5 * s.ring_bore * k, s.jacket * k
        gap = bore * math.sin(math.radians(120.0))               # half the slot
        first, last = 0.0, along[-1]
        flange = np.interp(-(self.y_face - s.flange * k), -outer[:, 1], along)
        if c.route in (ChannelRoute.FROM_INJECTOR, ChannelRoute.TWO_PASS):
            place = flange + gap + 1.5 * t + s.ring_wall * k
        else:
            place = np.interp(c.inlet, self._outer[0], along)
        place = float(np.clip(place, flange + gap + t, last - gap - t))
        at = np.array([np.interp(place, along, outer[:, j]) for j in (0, 1)])
        ahead = np.array([np.interp(min(place + 1.0, last), along, outer[:, j]) for j in (0, 1)])
        tangent = (ahead - at) / np.hypot(*(ahead - at))
        normal = np.array([-tangent[1], tangent[0]])
        normal = normal if normal[0] > 0.0 else -normal
        return dict(place=place, gap=gap, along=along, centre=at + 0.5 * bore * normal,
                    lean=math.atan2(normal[1], normal[0]), first=first)

    def _place_side(self) -> None:
        s, k = self.spec, self.scale
        widest = max(float(self._outer[2][:, 0].max()), self.exit_radius)
        outer = (0.5 * s.side_line + s.side_line_wall) * k
        if self._ring is not None:
            x, y = self._ring["centre"]
            self.side_height, self.side_start = float(y), float(x) - 0.5 * s.side_line * k
        else:
            self.side_height = 0.5 * (self.y_cavity + self.y_plate)
            self.side_start = s.room_radius * k
            widest = s.rim_radius * k
        self.reach = widest + (CHOSEN["stub"] + 1.6) * s.side_line * k + outer

    def _jacket_radius(self, y: np.ndarray) -> np.ndarray:
        outer = self._outer[2]
        return np.interp(-np.asarray(y, float), -outer[:, 1], outer[:, 0])

    # =========================================================================
    # parts
    # =========================================================================

    def part(self, name: str) -> Solid:
        solid = self._solids.get(name)
        if solid is None:
            solid = Solid(name)
            getattr(self, f"_make_{name}")(solid)
            self._solids[name] = solid
        return solid

    @property
    def names(self) -> tuple[str, ...]:
        out = [n for n in PARTS if n not in ("liner", "ring", "extension")]
        if self.channel is not None:
            out = ["liner", "ring", *out]
        if self._extension_from is not None:
            out.append("extension")
        return tuple(out)

    @property
    def _extension_from(self) -> float | None:
        if self.channel is None or self.wall.x[-1] - self.wall.cooled_to < 1.0e-6:
            return None
        return self.wall.cooled_to

    def _make_jacket(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        x, inner, outer = self._outer
        top = self.y_face - s.flange * k
        if self._ring is None:
            keep = outer[:, 1] < top
            joint = np.array([[self.liner, top]])
            solid.shell(np.vstack([joint, inner[keep]]),
                        np.vstack([joint + [s.jacket * k, 0.0], outer[keep]]))
            return
        along, place, gap = (self._ring[q] for q in ("along", "place", "gap"))
        start = np.interp(-top, -outer[:, 1], along)
        for low, high in ((start, place - gap), (place + gap, along[-1])):
            a = np.unique(np.concatenate([[low], along[(along > low) & (along < high)], [high]]))
            sides = [np.stack([np.interp(a, along, line[:, j]) for j in (0, 1)], 1)
                     for line in (inner, outer)]
            solid.shell(*sides)
        # the end of the channels is closed by a ring as thick as the jacket
        t = s.jacket * k
        gas = float(self._gas_wall(np.array([self.wall.cooled_to]))[0]) * k
        y, r = -self.wall.cooled_to * k, float(outer[-1, 0])
        if self._extension_from is None:
            solid.shell(np.array([[gas, y - t], [gas, y]]), np.array([[r, y - t], [r, y]]))

    def _make_extension(self, solid: Solid) -> None:
        """Behind the last channel. Its thickness is the least wall: nothing sizes it."""
        x = self._stations(self.wall.cooled_to, float(self.wall.x[-1]), 60)
        solid.shell(*self._layers(x, 0.0, min(self.spec.jacket, self.spec.ring_wall or self.spec.jacket)))

    def _make_liner(self, solid: Solid) -> None:
        """The hot wall with its milled channels. One channel's middle is on the section."""
        c, k = self.channel, self.scale
        assert c is not None
        x = self._stations(self.wall.face, self.wall.cooled_to, 80)
        skin, ribs = self._layers(x, c.wall, self._depth(x))
        gas, = self._layers(x, 0.0)
        a = np.linspace(0.0, TAU, 2 * AROUND + 1)
        up, out = _outward(x, self._gas_wall(x))
        solid.skin.add(around(gas[:, 0], gas[:, 1], a), -around(out, up, a))
        for i, side in ((0, 1.0), (-1, -1.0)):
            solid.skin.add(around(np.array([gas[i, 0], skin[i, 0]]), np.full(2, gas[i, 1]), a),
                           np.array([0.0, side, 0.0]))
        for start, end, count in self._runs(x):
            floor, top = skin[start:end], ribs[start:end]
            slot = self._half_slot(floor[:, 0], count)
            one, wide = Sheets(), np.linspace(0.0, 1.0, 2)
            bed = around(floor[:, 0], floor[:, 1], slot[:, None] * (2.0 * wide - 1.0))
            one.add(bed, away=bed * [1.0, 0.0, 1.0])
            for angle, sign in ((-slot, 1.0), (slot, -1.0)):
                side = np.stack([around(q[:, 0], q[:, 1], angle[:, None])[:, 0]
                                 for q in (floor, top)], 1)
                one.add(side, away=sign * np.stack(
                    [-np.sin(angle), 0.0 * angle, -np.cos(angle)], 1)[:, None])
            crest = around(top[:, 0], top[:, 1], slot[:, None] + (TAU / count - 2.0 * slot)[:, None] * wide)
            one.add(crest, away=crest * [1.0, 0.0, 1.0])
            solid.skin.turned(one, TAU * np.arange(count) / count)
            for side in (1.0, -1.0):
                rib = side < 0.0 and count % 2                   # an odd count has a rib there
                solid.strip(gas[start:end] * [side, 1.0], (top if rib else floor) * [side, 1.0])
        for line in (gas, skin):
            for i in (0, len(x) - 1):
                solid.line(around(line[[i], 0], line[[i], 1], a)[0])

    def _runs(self, x: np.ndarray) -> list[tuple[int, int, int]]:
        """(first, last + 1, channels) of the stations with one count."""
        c = self.channel
        assert c is not None
        if c.split is None or not x[0] < c.split < x[-1]:
            return [(0, len(x), c.count)]
        at = int(np.searchsorted(x, c.split))
        return [(0, at + 1, c.count), (at, len(x), 2 * c.count)]

    def _half_slot(self, floor: np.ndarray, count: int) -> np.ndarray:
        """Half a channel's width, as an angle."""
        assert self.channel is not None
        return np.maximum(math.pi / count - 0.5 * self.channel.rib * self.scale / floor, 1.0e-4)

    def _make_ring(self, solid: Solid) -> None:
        s, k, ring = self.spec, self.scale, self._ring
        assert ring is not None
        x, y = ring["centre"]
        a, lean = 0.5 * s.ring_bore * k, ring["lean"]
        b = a + s.ring_wall * k
        inner = arc(x, y, a, lean - math.radians(120.0), lean + math.radians(120.0), 40)
        wide = math.acos(max(-1.0, -(0.5 * a + 0.4 * s.jacket * k) / b))
        outer = arc(x, y, b, lean - wide, lean + wide, 40)
        solid.shell(inner, outer, segments=2 * AROUND, sides=(-1,))
        solid.skin.drop(self._in_side_line)

    def _make_side_line(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        bore, t, y = s.side_line * k, s.side_line_wall * k, self.side_height
        solid.tube(bore, t, self.side_start, self.reach, axis="x", origin=(0.0, y), segments=72)
        on_wall = self._ring is not None
        limit = s.rim_radius * k

        def fit(v: np.ndarray, face: bool = False) -> None:
            """The pipe ends on the wall it is welded to."""
            near = np.abs(v[:, 0] - self.side_start) < 1.0e-6
            if on_wall:
                r = self._jacket_radius(v[near, 1])
                v[near, 0] = np.sqrt(np.maximum(r ** 2 - v[near, 2] ** 2, 0.0))
            elif face:
                v[near, 0] = limit                               # the block's own cut face is there
            if face:
                v[:, 10:] = v[:, :2] / HATCH

        solid.skin.move(fit)
        solid.face.move(lambda v: fit(v, True))
        solid.edges = [e for e in solid.edges if e[:, :, 0].min() > self.side_start + 1.0]
        solid.face_edges = [e for e in solid.face_edges if e[:, :, 0].min() > self.side_start + 1.0]

    @property
    def side_joint(self) -> float:
        """Where the coupling nut of the side line sits."""
        s, k = self.spec, self.scale
        start = s.rim_radius * k if self._ring is None else float(self._ring["centre"][0]) + 0.5 * s.ring_bore * k
        return start + 0.55 * (self.reach - start)

    def _make_side_nut(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        outer = (s.side_line + 2.0 * s.side_line_wall) * k
        x, h = self.side_joint, CHOSEN["nut_height"] * outer
        solid.hexagon(CHOSEN["nut_flats"] * outer, x - 0.5 * h, x + 0.5 * h, bore=outer, axis="x",
                      origin=(0.0, self.side_height), turn=math.pi / 6.0)

    @property
    def _bolt_ring(self) -> tuple[float, int, float, float]:
        s, k = self.spec, self.scale
        return (s.bolt_circle * k, s.bolts, math.pi / s.bolts, 0.55 * s.bolt_diameter * k)

    def _make_flange(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        solid.plate(self.liner, s.rim_radius * k, self.y_face - s.flange * k, self.y_face,
                    (self._bolt_ring,))

    @property
    def _elements(self) -> tuple[tuple[float, int, float], ...]:
        """(radius, count, angle of the first) of each ring of elements, in scene units."""
        places = np.array(self.spec.element_places) * self.scale
        r = np.hypot(*places.T)
        rings: list[tuple[float, int, float]] = []
        for radius in np.unique(np.round(r, 6)):
            on = places[np.abs(r - radius) < 1.0e-5]
            rings.append((float(radius), len(on), math.atan2(on[0, 1], on[0, 0])))
        return tuple(rings)

    def _make_block(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        rim, bolts = s.rim_radius * k, (self._bolt_ring,)
        sleeves = tuple((*ring, 0.5 * s.sleeve_bore * k) for ring in self._elements)
        posts = tuple((*ring, 0.5 * s.post_outer * k) for ring in self._elements)
        room = s.room_radius * k
        if self.channel is None:
            solid.plate(0.0, rim, self.y_face, self.y_cavity, (*sleeves, *bolts))
            solid.plate(room, rim, self.y_cavity, self.y_plate, bolts)
            solid.skin.drop(self._in_side_line)
        else:
            # a groove above the channels gathers the coolant; radial holes lead it to the posts
            solid.plate(0.0, self.floor, self.y_face, self.y_cavity, sleeves)
            solid.plate(self.liner, rim, self.y_face, self.y_cavity, bolts)
            solid.plate(self.liner, rim, self.y_cavity, self.y_plate, bolts)
            solid.drilled_web(room, self.floor, self.y_cavity, self.y_plate, s.feed_holes,
                              math.pi / s.feed_holes, 0.5 * s.feed_hole * k)
        solid.plate(0.0, rim, self.y_plate, self.y_top, (*posts, *bolts))

    def _in_side_line(self, points: np.ndarray) -> np.ndarray:
        """The part that the side line opens is left out there."""
        return (points[:, 0] > 0.0) & (np.hypot(points[:, 1] - self.side_height, points[:, 2])
                                       < 0.5 * self.spec.side_line * self.scale)

    def _make_posts(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        top = self.y_top + CHOSEN["post_rise"] * s.post_outer * k
        for x, z in np.array(s.element_places) * k:
            solid.post(0.5 * s.post_bore * k, 0.5 * s.post_outer * k, self.y_face, top, (x, -z))

    def _make_seals(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        radius = 0.5 * CHOSEN["seal"] * s.bolt_diameter * k
        for y in (self.y_face, self.y_top):
            left = arc(s.seal_radius * k, y, radius, 1.5 * math.pi, 0.5 * math.pi, 9)
            right = arc(s.seal_radius * k, y, radius, -0.5 * math.pi, 0.5 * math.pi, 9)
            solid.shell(left, right)
        solid.edges.clear()

        def forward(v: np.ndarray) -> None:
            v[:, 2] = 0.12                                       # in front of the metal's cut face

        solid.face.move(forward)

    @property
    def _crown(self) -> tuple[np.ndarray, np.ndarray, float]:
        """The dome's two sides, then the top of its neck."""
        s, k = self.spec, self.scale
        a, b, t = self.rc, s.dome_height * k, s.dome * k
        assert abs(a / b - DOME_ASPECT) < 1.0e-9
        r = 0.5 * s.dome_line * k
        neck = s.dome_line_wall * k
        q = np.linspace(0.0, math.acos(r / a), 40)
        inner = np.stack([a * np.cos(q), self.y_dome + b * np.sin(q)], 1)
        end = math.acos(min(1.0, (r + neck) / (a + t)))
        q = np.linspace(0.0, end, 40)
        outer = np.stack([(a + t) * np.cos(q), self.y_dome + (b + t) * np.sin(q)], 1)
        top = self.y_dome + b + t + CHOSEN["neck"] * s.dome_line * k
        return (np.vstack([inner, [r, top]]), np.vstack([outer, [r + neck, top]]), top)

    def _make_dome(self, solid: Solid) -> None:
        solid.plate(self.rc, self.spec.rim_radius * self.scale, self.y_top, self.y_dome,
                    (self._bolt_ring,))
        inner, outer, _top = self._crown
        solid.shell(inner, outer)

    def _make_dome_line(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        solid.tube(s.dome_line * k, s.dome_line_wall * k, self._crown[2], self.top, segments=72)

    def _make_dome_nut(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        outer, y = (s.dome_line + 2.0 * s.dome_line_wall) * k, self._crown[2]
        h = CHOSEN["nut_height"] * outer
        solid.hexagon(CHOSEN["nut_flats"] * outer, y - 0.5 * h, y + 0.5 * h, bore=outer)

    def _make_bolts(self, solid: Solid) -> None:
        s, k = self.spec, self.scale
        d = s.bolt_diameter * k
        low, high = self.y_face - s.flange * k, self.y_dome
        flats = CHOSEN["bolt_flats"] * d
        radius, count, phase, _hole = self._bolt_ring
        for j in range(count):
            a = phase + TAU * j / count
            centre = (radius * math.cos(a), -radius * math.sin(a))
            solid.rod(0.5 * d, low - (CHOSEN["bolt_nut"] + 0.3) * d, high, centre)
            for y0, y1 in ((high, high + CHOSEN["head"] * d), (low - CHOSEN["bolt_nut"] * d, low)):
                solid.hexagon(flats, y0, y1, centre=centre, turn=a, sectioned=False)

    # =========================================================================
    # fluids
    # =========================================================================

    def fluids(self, side_colour: Callable[[np.ndarray], np.ndarray], dome_colour: np.ndarray,
               ) -> dict[str, MeshData | None]:
        """The propellants as volumes: ``side``, ``dome`` and the moving ``marks`` of the coolant."""
        s, k, c = self.spec, self.scale, self.channel
        side, dome, marks = Sheets(), Sheets(), Sheets()
        hours = np.linspace(0.0, TAU, AROUND + 1)
        out = lambda grid: grid * [1.0, 0.0, 1.0]                                   # noqa: E731
        inlet = outlet = None
        if c is not None:
            inlet, outlet = side_colour(c.coolant[[self._first]])[0], side_colour(c.coolant[[self._last]])[0]
            x = self._stations(self.wall.face, self.wall.cooled_to, 80)
            skin, ribs = self._layers(x, c.wall, self._depth(x))
            tint = side_colour(np.interp(x, c.x, c.coolant))
            travel = None
            if c.speed is not None:
                v = np.interp(x, c.x, c.speed)
                length = np.hypot(np.diff(x), np.diff(self._gas_wall(x)))
                travel = np.concatenate([[0.0], np.cumsum(2.0 * length / (v[1:] + v[:-1]))])
                if c.route in (ChannelRoute.FROM_NOZZLE, ChannelRoute.PASS_AND_A_HALF):
                    travel = -travel
                self.coolant_period = float(np.ptp(travel)) / COOLANT_MARKS
            chance = np.random.default_rng(4)                    # only where a mark starts
            for start, end, count in self._runs(x):
                floor, top = skin[start:end], ribs[start:end]
                crest = floor + 0.92 * (top - floor)
                slot = self._half_slot(floor[:, 0], count)
                places = TAU * np.arange(count) / count
                a = np.linspace(-0.96, 0.96, 3) * slot[:, None]
                grid = around(crest[:, 0], crest[:, 1], a)
                one = Sheets()
                one.add(grid, away=out(grid), colour=tint[start:end, None, :])
                side.turned(one, places)
                # two passes run in opposite directions in neighbouring channels
                ways = (1.0, -1.0) if c.route is ChannelRoute.TWO_PASS else (1.0,)
                for j, sign in enumerate(ways if travel is not None else ()):
                    way = sign * travel[start:end]
                    uv = np.stack([np.repeat(way[:, None], 3, 1),
                                   np.repeat([[0.0, 0.5, 1.0]], len(way), 0)], -1)
                    one, some = Sheets(), places[j::len(ways)]
                    one.add(around(top[:, 0] + 0.1, top[:, 1], a), away=out(grid),
                            colour=np.array([1.0, 1.0, 1.0, 0.85]), uv=uv)
                    marks.turned(one, some, chance.random(len(some)) * self.coolant_period)
            ring = self._ring
            assert ring is not None
            t = np.linspace(0.0, TAU, 33)
            r = 0.5 * s.ring_bore * k
            x0, y0 = ring["centre"]
            side.add(around(x0 + r * np.cos(t), y0 + r * np.sin(t), hours), colour=inlet,
                     away=self._torus_out(x0, y0, r, t, hours))
            groove = 0.5 * (self.floor + self.liner)
            for wall_r in (self.floor + 0.05, self.liner - 0.05):
                grid = around(np.full(2, wall_r), np.array([self.y_face, self.y_plate]), hours)
                side.add(grid, away=out(grid) * (1.0 if wall_r > groove else -1.0), colour=outlet)
            side.add(around(np.array([self.floor, self.liner]), np.full(2, self.y_plate - 0.05), hours),
                     np.array([0.0, 1.0, 0.0]), colour=outlet)
            for j in range(s.feed_holes):
                a = math.pi / s.feed_holes + TAU * j / s.feed_holes
                self._pin(side, a, s.room_radius * k, self.floor, 0.5 * (self.y_cavity + self.y_plate),
                          0.48 * s.feed_hole * k, outlet)
        else:
            inlet = outlet = side_colour(np.array([0.0]))[0]
        y = self.side_height
        r = 0.5 * s.side_line * k * 0.985
        a = np.linspace(0.0, TAU, 33)
        start = float(self._ring["centre"][0]) if self._ring is not None else self.side_start
        pipe = np.stack([np.stack([np.full(33, x), y + r * np.cos(a), r * np.sin(a)], 1)
                         for x in (start, self.reach)], 0)
        side.add(pipe, np.stack([0.0 * a, np.cos(a), np.sin(a)], 1)[None], colour=inlet)
        room = s.room_radius * k * 0.995
        grid = around(np.full(2, room), np.array([self.y_cavity, self.y_plate]), hours)
        side.add(grid, away=out(grid), colour=outlet)
        for level, up in ((self.y_cavity + 0.05, -1.0), (self.y_plate - 0.05, 1.0)):
            side.add(around(np.array([0.0, room]), np.full(2, level), hours), np.array([0.0, up, 0.0]),
                     colour=outlet)
        a = np.linspace(0.0, TAU, 17)
        for px, pz in np.array(s.element_places) * k:
            for q, low, high, sheet, colour in (
                    (0.5 * s.sleeve_bore * k * 0.98, self.y_face, self.y_cavity, side, outlet),
                    (0.5 * s.post_bore * k, self.y_face, self.y_top, dome, dome_colour)):
                grid = around(np.full(2, q), np.array([low, high]), a)
                sheet.add(grid + [px, 0.0, -pz], away=out(grid), colour=colour)
        inner, _outer, _top = self._crown
        profile = np.vstack([[0.0, self.y_top + 0.1], [self.rc * 0.995, self.y_top + 0.1],
                             inner * [0.995, 1.0], [0.4975 * s.dome_line * k, self.top]])
        grid = around(profile[:, 0], profile[:, 1], hours)
        dome.add(grid, away=grid - [0.0, self.y_dome, 0.0], colour=dome_colour)
        return {"side": side.mesh(), "dome": dome.mesh(), "marks": marks.mesh() if marks else None}

    @property
    def _first(self) -> int:
        """The station where the coolant enters: the coldest end."""
        assert self.channel is not None
        return int(np.argmin(np.abs(self.channel.x - self.channel.inlet)))

    @property
    def _last(self) -> int:
        assert self.channel is not None
        return int(np.argmax(self.channel.coolant))

    @staticmethod
    def _torus_out(x: float, y: float, r: float, t: np.ndarray, hours: np.ndarray) -> np.ndarray:
        return around(x + r * np.cos(t), y + r * np.sin(t), hours) - around(np.full(len(t), x),
                                                                              np.full(len(t), y), hours)

    @staticmethod
    def _pin(sheet: Sheets, angle: float, r0: float, r1: float, y: float, radius: float,
             colour: np.ndarray) -> None:
        """A radial cylinder between two radii."""
        t = np.linspace(0.0, TAU, 17)
        way = np.array([math.cos(angle), 0.0, -math.sin(angle)])
        side = np.array([-math.sin(angle), 0.0, -math.cos(angle)])
        rim = np.cos(t)[:, None] * side + np.sin(t)[:, None] * np.array([0.0, 1.0, 0.0])
        base = np.array([0.0, y, 0.0]) + radius * rim
        sheet.add(np.stack([base + r0 * way, base + r1 * way], 0), rim[None], colour=colour)

    # =========================================================================
    # the gas on the section
    # =========================================================================

    def gas_sheet(self, x: np.ndarray, edge: np.ndarray, colour: np.ndarray, side: float) -> MeshData | None:
        """One half of the section plane. ``colour`` is (stations, cells, 4); ``x``, ``edge`` in m."""
        cells = colour.shape[1]
        share = np.concatenate([[0.0], (np.arange(cells) + 0.5) / cells, [1.0]])
        tint = np.concatenate([colour[:, :1], colour, colour[:, -1:]], 1)
        k = self.scale
        grid = np.stack([side * edge[:, None] * k * share,
                         np.repeat(-x[:, None] * k, cells + 2, 1), np.zeros((len(x), cells + 2))], -1)
        sheet = Sheets()
        sheet.add(grid, np.array([0.0, 0.0, 1.0]), colour=tint)
        return sheet.mesh()

    def streamlines(self, x: np.ndarray, edge: np.ndarray, speed: np.ndarray, flux: np.ndarray,
                    count: int = 11) -> tuple[MeshData | None, MeshData | None]:
        """Lines with the same flow between neighbours: moving marks, and the faint lines below them.

        ``uv.x`` is the gas's own travel time in seconds, so a mark moves at the local speed.
        """
        cells, k = speed.shape[1], self.scale
        faces, middle = np.linspace(0.0, 1.0, cells + 1), (np.arange(cells) + 0.5) / cells
        inside = np.concatenate([np.zeros((len(x), 1)), np.cumsum(flux * np.diff(faces ** 2), 1)], 1)
        inside /= inside[:, -1:]
        marks, faint, rng = Sheets(), Solid("lines"), np.random.default_rng(2)
        width = 0.55
        for j in range(count):
            share = np.array([np.interp((j + 0.5) / count, row, faces) for row in inside])
            r = share * edge
            v = np.array([np.interp(h, middle, row) for h, row in zip(share, speed)])
            step = np.hypot(np.diff(x), np.diff(r))
            time = np.concatenate([[0.0], np.cumsum(2.0 * step / (v[1:] + v[:-1]))])
            for side in (1.0, -1.0):
                line = np.stack([side * r * k, -x * k, np.full(len(x), 0.35)], 1)
                across = np.stack([np.gradient(line[:, 1]), -np.gradient(line[:, 0]), 0.0 * r], 1)
                across /= np.linalg.norm(across, axis=1, keepdims=True) + 1.0e-12
                grid = np.stack([line - width * across, line, line + width * across], 1)
                if side > 0.0 and j == 0:
                    self.gas_period = float(time[-1]) / GAS_MARKS
                way = time + rng.random() * self.gas_period
                marks.add(grid, np.array([0.0, 0.0, 1.0]), colour=np.array([1.0, 1.0, 1.0, 0.95]),
                          uv=np.stack([np.repeat(way[:, None], 3, 1),
                                       np.repeat([[0.0, 0.5, 1.0]], len(x), 0)], -1))
                faint.line(line)
        return marks.mesh(), faint.lines()
