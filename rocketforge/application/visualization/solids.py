"""Solid parts as triangle meshes: shells of revolution, drilled plates, tubes and hexagons. Qt-free.

A part is a :class:`Solid`. Its surfaces are laid down whole; :meth:`Solid.mesh` can cut away the
front half (``z > 0``), and :meth:`Solid.cap` is the cut face itself, which each primitive knows
exactly. So a section needs no boolean operation and no CAD kernel, and a whole engine is built in
well under a second.

The axis of revolution is +y. A vertex is ``x y z  nx ny nz  r g b a  u v`` (:data:`STRIDE` floats).
Every size comes from the caller; the only choices here are how many flat facets stand for a curve.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

import numpy as np

__all__ = ["STRIDE", "MeshData", "Sheets", "Solid", "arc", "around", "cut", "cut_lines"]

STRIDE: Final = 12
TAU: Final = 2.0 * math.pi
#: Facets around a large circle and around a small hole.
AROUND, SMALL = 144, 20
#: A corner sharper than this is an edge: it is drawn, and the shading breaks there.
CREASE: Final = math.radians(28.0)
#: Hatch lines of a cut face repeat after this length.
HATCH: Final = 4.0


@dataclass(frozen=True, slots=True)
class MeshData:
    """``vertices`` (n, STRIDE) float32; ``indices`` flat uint32, three to a triangle or two to a line."""

    vertices: np.ndarray
    indices: np.ndarray
    lines: bool = False

    @property
    def triangles(self) -> int:
        return 0 if self.lines else len(self.indices) // 3

    @property
    def low(self) -> tuple[float, ...]:
        return tuple(float(v) for v in self.vertices[:, :3].min(0))

    @property
    def high(self) -> tuple[float, ...]:
        return tuple(float(v) for v in self.vertices[:, :3].max(0))


def around(r, y, angles) -> np.ndarray:
    """(stations, angles, 3): circles about the axis. An angle in (0, pi) is behind the section."""
    r, y = np.broadcast_arrays(np.asarray(r, float), np.asarray(y, float))
    a = np.asarray(angles, float)
    a = np.broadcast_to(a, (len(r), a.shape[-1]))
    return np.stack([r[:, None] * np.cos(a), np.repeat(y[:, None], a.shape[1], 1),
                     -r[:, None] * np.sin(a)], -1)


def arc(cx: float, cy: float, radius: float, start: float, end: float, count: int) -> np.ndarray:
    """Points of a circular arc in a profile's (r, y) plane."""
    a = np.linspace(start, end, count)
    return np.stack([cx + radius * np.cos(a), cy + radius * np.sin(a)], 1)


def cut(vertices: np.ndarray, triangles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Only what lies at ``z <= 0``. A triangle across the plane is divided on it."""
    z = vertices[:, 2]
    inside = z[triangles] <= 1.0e-9
    count = inside.sum(1)
    whole = triangles[count == 3]
    new_v, new_t, base = [vertices], [whole], len(vertices)
    for wanted, alone in ((1, True), (2, False)):
        t = triangles[count == wanted]
        if not len(t):
            continue
        lone = np.argmax(inside[count == wanted] == alone, axis=1)       # the odd one of three
        row = np.arange(len(t))
        a, b, c = (t[row, (lone + k) % 3] for k in range(3))
        ab, ac = (vertices[a] + ((z[a]) / (z[a] - z[q]))[:, None] * (vertices[q] - vertices[a])
                  for q in (b, c))
        ab[:, 2] = ac[:, 2] = 0.0
        new_v += [ab, ac]
        i, j = base + row, base + len(t) + row
        base += 2 * len(t)
        if alone:
            new_t.append(np.stack([a, i, j], 1))
        else:
            new_t += [np.stack([i, b, c], 1), np.stack([i, c, j], 1)]
    v, t = np.vstack(new_v), np.vstack(new_t)
    used = np.unique(t)
    where = np.zeros(len(v), np.int64)
    where[used] = np.arange(len(used))
    return v[used], where[t]


def cut_lines(segments: np.ndarray) -> np.ndarray:
    """(n, 2, 3) segments at ``z <= 0``."""
    a, b = segments[:, 0], segments[:, 1]
    za, zb = a[:, 2], b[:, 2]
    keep = np.minimum(za, zb) < -1.0e-9
    a, b, za, zb = a[keep], b[keep], za[keep], zb[keep]
    share = np.clip(np.divide(za, za - zb, out=np.zeros_like(za), where=za != zb), 0.0, 1.0)
    point = a + share[:, None] * (b - a)
    return np.stack([np.where((za > 0)[:, None], point, a), np.where((zb > 0)[:, None], point, b)], 1)


class Sheets:
    """Grids of points gathered into one mesh."""

    def __init__(self) -> None:
        self._v: list[np.ndarray] = []
        self._t: list[np.ndarray] = []
        self._count = 0

    def __bool__(self) -> bool:
        return bool(self._v)

    def add(self, points: np.ndarray, normals=None, *, away=None, colour=None, uv=None) -> None:
        """``points`` is (rows, columns, 3). ``away`` picks the side of a computed normal."""
        rows, columns = points.shape[:2]
        if normals is None:
            normals = np.cross(np.gradient(points, axis=0), np.gradient(points, axis=1))
            normals /= np.linalg.norm(normals, axis=-1, keepdims=True) + 1.0e-12
            if away is not None and float((normals * away).sum()) < 0.0:
                normals = -normals
        v = np.ones((rows * columns, STRIDE), np.float64)
        v[:, :3] = points.reshape(-1, 3)
        v[:, 3:6] = np.broadcast_to(normals, points.shape).reshape(-1, 3)
        if colour is not None:
            v[:, 6:10] = np.broadcast_to(colour, (rows, columns, 4)).reshape(-1, 4)
        v[:, 10:] = 0.0 if uv is None else np.broadcast_to(uv, (rows, columns, 2)).reshape(-1, 2)
        i = (np.arange(rows - 1)[:, None] * columns + np.arange(columns - 1)).ravel()
        t = np.concatenate([np.stack([i, i + columns, i + 1], 1),
                            np.stack([i + 1, i + columns, i + columns + 1], 1)])
        p = v[:, :3]
        face = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
        size = np.einsum("ij,ij->i", face, face)
        keep = size > 1.0e-18                                    # a triangle that ends in a point
        back = np.einsum("ij,ij->i", face, v[t, 3:6].sum(1)) < 0.0
        t[back] = t[back][:, [0, 2, 1]]
        self._v.append(v)
        self._t.append(t[keep] + self._count)
        self._count += len(v)

    def turned(self, one: "Sheets", angles: np.ndarray, shift: np.ndarray | None = None) -> None:
        """Copies of ``one`` turned about the axis. ``shift`` is added to each copy's ``u``."""
        v, t = one.arrays()
        a = np.asarray(angles, float)
        c, s = np.cos(a)[:, None], np.sin(a)[:, None]
        copies = np.repeat(v[None], len(a), 0)
        for x, z in ((0, 2), (3, 5)):                            # the place and the normal
            copies[..., x] = c * v[:, x] + s * v[:, z]
            copies[..., z] = c * v[:, z] - s * v[:, x]
        if shift is not None:
            copies[..., 10] += np.asarray(shift, float)[:, None]
        self._v.append(copies.reshape(-1, STRIDE))
        self._t.append((t[None] + (np.arange(len(a)) * len(v))[:, None, None]).reshape(-1, 3) + self._count)
        self._count += len(a) * len(v)

    def join(self, other: "Sheets") -> None:
        """Takes over the sheets of ``other``."""
        for v, t in zip(other._v, other._t):
            self._v.append(v)
            self._t.append(t + self._count)
        self._count += other._count

    def drop(self, where: Callable[[np.ndarray], np.ndarray]) -> None:
        """Leaves out the triangles whose middle is ``where``: an opening cut to the nearest facet."""
        base = 0
        for i, (v, t) in enumerate(zip(self._v, self._t)):
            if len(t):
                self._t[i] = t[~where(v[t - base, :3].mean(1))]
            base += len(v)

    def move(self, change: Callable[[np.ndarray], None]) -> None:
        """``change`` edits the (n, STRIDE) vertices of each sheet in place."""
        for v in self._v:
            change(v)

    def arrays(self) -> tuple[np.ndarray, np.ndarray]:
        return np.vstack(self._v), np.vstack(self._t)

    def mesh(self, half: bool = False) -> MeshData | None:
        if not self._v:
            return None
        v, t = self.arrays()
        if half:
            v, t = cut(v, t)
        return MeshData(v.astype(np.float32), t.astype(np.uint32).ravel())


@dataclass(slots=True)
class Solid:
    """One part. ``name`` is what a click reports."""

    name: str
    skin: Sheets = field(default_factory=Sheets)
    face: Sheets = field(default_factory=Sheets)            # the cut face, on z = 0
    edges: list[np.ndarray] = field(default_factory=list)   # (n, 2, 3)
    face_edges: list[np.ndarray] = field(default_factory=list)

    # -- output ---------------------------------------------------------------

    def mesh(self, half: bool = False) -> MeshData | None:
        return self.skin.mesh(half)

    def cap(self) -> MeshData | None:
        return self.face.mesh()

    def shape(self, how: str) -> MeshData | None:
        """``whole``, ``half``, ``cap``, ``edges`` or ``half_edges``."""
        return {"whole": self.mesh, "half": lambda: self.mesh(True), "cap": self.cap, "edges": self.lines,
                "half_edges": lambda: self.lines(True)}[how]()

    def lines(self, half: bool = False) -> MeshData | None:
        parts = [cut_lines(e) for e in self.edges] + self.face_edges if half else self.edges
        segments = np.concatenate(parts) if parts else np.zeros((0, 2, 3))
        if not len(segments):
            return None
        v = np.ones((2 * len(segments), STRIDE), np.float32)
        v[:, :3], v[:, 3:6], v[:, 10:] = segments.reshape(-1, 3), 0.0, 0.0
        return MeshData(v, np.arange(len(v), dtype=np.uint32), lines=True)

    # -- pieces -----------------------------------------------------------------

    def line(self, points: np.ndarray, *, on_face: bool = False) -> None:
        (self.face_edges if on_face else self.edges).append(np.stack([points[:-1], points[1:]], 1))

    def strip(self, first: np.ndarray, second: np.ndarray) -> None:
        """A strip of the cut face between two lines of (x, y) points."""
        grid = np.stack([first, second], 0)
        points = np.concatenate([grid, np.zeros(grid.shape[:2] + (1,))], -1)
        self.face.add(points, np.array([0.0, 0.0, 1.0]), uv=grid / HATCH)

    def _outline(self, points: np.ndarray) -> None:
        closed = np.vstack([points, points[:1]])
        self.line(np.column_stack([closed, np.zeros(len(closed))]), on_face=True)

    def rectangle(self, x0: float, x1: float, y0: float, y1: float) -> None:
        """A rectangle of the cut face."""
        if x1 > x0 and y1 > y0:
            self.strip(np.array([[x0, y0], [x1, y0]]), np.array([[x0, y1], [x1, y1]]))
            self._outline(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]))

    def shell(self, inner: np.ndarray, outer: np.ndarray, *, axis: str = "y",
              origin: tuple[float, float] = (0.0, 0.0), segments: int = AROUND,
              sides: tuple[int, ...] = (1, -1)) -> None:
        """A wall between two profiles of (radius, height) points, one to one, turned about the axis.

        ``axis="x"`` lays it down along +x from ``origin``. ``sides`` are the halves of the cut face
        that are drawn: the right one, the left one, or both.
        """
        inner, outer = np.asarray(inner, float), np.asarray(outer, float)
        loop = np.vstack([inner, outer[::-1], inner[:1]])
        loop = loop[np.concatenate([[True], np.hypot(*np.diff(loop, axis=0).T) > 1.0e-9])]
        area = 0.5 * float(np.sum(loop[:-1, 0] * loop[1:, 1] - loop[1:, 0] * loop[:-1, 1]))
        step = np.diff(loop, axis=0)
        step /= np.hypot(*step.T)[:, None]
        out = np.stack([step[:, 1], -step[:, 0]], 1) * (1.0 if area > 0.0 else -1.0)
        turn = np.abs(np.arctan2(step[:, 0] * np.roll(step, -1, 0)[:, 1]
                                 - step[:, 1] * np.roll(step, -1, 0)[:, 0],
                                 np.sum(step * np.roll(step, -1, 0), 1)))
        ends = np.flatnonzero(turn > CREASE)                     # the edge after which a corner stands
        order = np.arange(len(step))
        if len(ends):
            order = np.roll(order, -(ends[0] + 1))
            breaks = np.flatnonzero(turn[order] > CREASE)
        else:
            breaks = np.array([len(step) - 1])
        a = np.linspace(0.0, TAU, segments + 1)
        first = 0
        for last in breaks:
            run = order[first:last + 1]
            first = last + 1
            points = np.vstack([loop[run], loop[run[-1] + 1]])
            normal = np.vstack([out[run[:1]], out[run[:-1]] + out[run[1:]], out[run[-1:]]])
            normal /= np.hypot(*normal.T)[:, None]
            grid = around(points[:, 0], points[:, 1], a)
            tilt = around(normal[:, 0], normal[:, 1], a)
            self.skin.add(self._laid(grid, axis, origin), self._laid(tilt, axis))
            if len(ends):
                self.line(self._laid(grid[-1], axis, origin))
        for side in sides:
            strips = [self._laid(np.column_stack([side * line[:, 0], line[:, 1],
                                                  np.zeros(len(line))]), axis, origin)[:, :2]
                      for line in (inner, outer)]
            self.strip(*strips)
            self._outline(np.vstack([strips[0], strips[1][::-1]]))

    @staticmethod
    def _laid(points: np.ndarray, axis: str, origin: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
        """From "about +y" to "about +x from origin"."""
        if axis == "y":
            return points + np.array([origin[0], origin[1], 0.0])
        x, y, z = points[..., 0], points[..., 1], points[..., 2]
        return np.stack([y + origin[0], -x + origin[1], z], -1)

    def tube(self, bore: float, wall: float, start: float, end: float, *, axis: str = "y",
             origin: tuple[float, float] = (0.0, 0.0), segments: int = AROUND) -> None:
        """A straight pipe. ``bore`` is a diameter."""
        r = 0.5 * bore
        self.shell(np.array([[r, start], [r, end]]), np.array([[r + wall, start], [r + wall, end]]),
                   axis=axis, origin=origin, segments=segments)

    def _drilled(self, y: float, up: float, centre: tuple[float, float], hole: float,
                 rim: np.ndarray) -> None:
        """One flat cell from a hole's edge to ``rim``, which runs once around it. (x, z) points."""
        seen = rim - np.asarray(centre)
        seen = seen / np.maximum(np.hypot(*seen.T), 1.0e-12)[:, None] * hole + np.asarray(centre)
        strip = np.stack([seen, rim], 0)
        points = np.stack([strip[..., 0], np.full(strip.shape[:2], y), strip[..., 1]], -1)
        self.skin.add(points, np.array([0.0, up, 0.0]))

    def _round(self, centre: tuple[float, float], radius: float, y0: float, y1: float,
               inward: bool, segments: int) -> None:
        a = np.linspace(0.0, TAU, segments + 1)
        flat = np.stack([np.cos(a), 0.0 * a, -np.sin(a)], 1)
        base = np.array([centre[0], 0.0, centre[1]]) + radius * flat
        lower, upper = base + np.array([0.0, y0, 0.0]), base + np.array([0.0, y1, 0.0])
        self.skin.add(np.stack([lower, upper], 0), (-flat if inward else flat)[None])
        self.line(lower)
        self.line(upper)

    def plate(self, r0: float, r1: float, y0: float, y1: float,
              rings: tuple[tuple[float, int, float, float], ...] = (), *, inner_wall: bool = True,
              outer_wall: bool = True) -> None:
        """A flat ring (or a disc, ``r0 = 0``) with rings of holes.

        Each ring of holes is ``(radius, count, angle of the first, hole radius)``. A ring of radius
        zero is one hole on the axis. Cells between the rings each hold one hole.
        """
        spots: list[tuple[float, float, float]] = []
        radii = [ring[0] for ring in rings]
        walls = [r0] + [0.5 * (a + b) for a, b in zip(radii, radii[1:])] + [r1]
        if len(radii) > 1:                                       # keep the outer cells near square
            walls[-1] = min(r1, radii[-1] + (radii[-1] - walls[-2]))
        levels = ((y0, -1.0), (y1, 1.0))
        for k, (radius, count, phase, hole) in enumerate(rings):
            inside, outside = walls[k], walls[k + 1]
            for j in range(count):
                a = phase + TAU * j / count
                centre = (radius * math.cos(a), -radius * math.sin(a))
                if radius == 0.0:
                    t = np.linspace(0.0, TAU, 49)
                    rim = np.stack([outside * np.cos(t), -outside * np.sin(t)], 1)
                else:
                    n = max(4, round(AROUND / count / 2))
                    t = np.linspace(a - math.pi / count, a + math.pi / count, n + 1)
                    near = np.stack([inside * np.cos(t), -inside * np.sin(t)], 1)
                    far = np.stack([outside * np.cos(t), -outside * np.sin(t)], 1)[::-1]
                    side = np.linspace(0.0, 1.0, 6)[1:-1, None]
                    rim = np.vstack([near, near[-1] + side * (far[0] - near[-1]), far,
                                     far[-1] + side * (near[0] - far[-1]), near[:1]])
                for y, up in levels:
                    self._drilled(y, up, centre, hole, rim)
                self._round(centre, hole, y0, y1, True, SMALL)
                spots.append((*centre, hole))
        start = walls[-1] if rings else r0
        if r1 - start > 1.0e-9:
            for y, up in levels:
                self.skin.add(around(np.array([start, r1]), np.array([y, y]),
                                     np.linspace(0.0, TAU, AROUND + 1)), np.array([0.0, up, 0.0]))
        if outer_wall:
            self._round((0.0, 0.0), r1, y0, y1, False, AROUND)
        if r0 > 0.0 and inner_wall:
            self._round((0.0, 0.0), r0, y0, y1, True, AROUND)
        gaps = [(-r0, r0)] if r0 > 0.0 else []
        gaps += [(x - w, x + w) for x, z, hole in spots if abs(z) < hole
                 for w in (math.sqrt(hole ** 2 - z ** 2),)]
        x = -r1
        for low, high in [*sorted(gaps), (r1, r1)]:
            self.rectangle(x, low, y0, y1)
            x = max(x, high)

    def drilled_web(self, r0: float, r1: float, y0: float, y1: float, count: int, phase: float,
                    hole: float) -> None:
        """A cylinder wall with ``count`` round radial holes at mid height. No hole is on the cut."""
        middle, half = 0.5 * (y0 + y1), 0.5 * (y1 - y0)
        t = np.linspace(0.0, TAU, SMALL + 1)
        u, h = hole * np.cos(t), hole * np.sin(t)
        for r, sign in ((r0, -1.0), (r1, 1.0)):
            # a rectangle in (angle, height), seen from the hole's axis
            width = math.pi / count
            reach = np.minimum(width / np.maximum(np.abs(np.cos(t)), 1e-9) / (1.0 / r),
                               half / np.maximum(np.abs(np.sin(t)), 1e-9))
            corner = np.stack([np.clip(reach * np.cos(t) / r, -width, width),
                               np.clip(reach * np.sin(t), -half, half)], 1)
            for j in range(count):
                a = phase + TAU * j / count
                angle = np.stack([a + np.arcsin(np.clip(u / r, -1.0, 1.0)), a + corner[:, 0]], 0)
                height = np.stack([middle + h, middle + corner[:, 1]], 0)
                flat = np.stack([np.cos(angle), 0.0 * angle, -np.sin(angle)], -1)
                self.skin.add(r * flat + height[..., None] * np.array([0.0, 1.0, 0.0]), sign * flat)
                rim = r * flat[0] + height[0][:, None] * np.array([0.0, 1.0, 0.0])
                self.line(rim)
        for j in range(count):
            a = phase + TAU * j / count
            ends = [np.stack([r * np.cos(b), middle + h, -r * np.sin(b)], 1)
                    for r in (r0, r1) for b in (a + np.arcsin(np.clip(u / r, -1.0, 1.0)),)]
            across = np.array([-math.sin(a), 0.0, -math.cos(a)])
            self.skin.add(np.stack(ends, 0),
                          -(np.cos(t)[:, None] * across + np.sin(t)[:, None] * np.array([0., 1., 0.])))
        for side in (1.0, -1.0):
            self.rectangle(*sorted((side * r0, side * r1)), y0, y1)

    def hexagon(self, flats: float, y0: float, y1: float, *, bore: float = 0.0, axis: str = "y",
                origin: tuple[float, float] = (0.0, 0.0), centre: tuple[float, float] = (0.0, 0.0),
                turn: float = 0.0, sectioned: bool = True) -> None:
        """A hexagonal prism, ``flats`` across. ``centre`` is its (x, z) place."""
        corner = turn + TAU * np.arange(7) / 6.0
        reach = flats / math.sqrt(3.0)
        points = np.stack([centre[0] + reach * np.cos(corner), centre[1] - reach * np.sin(corner)], 1)
        fine = np.concatenate([p + np.linspace(0.0, 1.0, 5)[:-1, None] * (q - p)
                               for p, q in zip(points, points[1:])] + [points[:1]])
        hole = fine - np.asarray(centre)
        hole = np.asarray(centre) + hole / np.hypot(*hole.T)[:, None] * 0.5 * bore
        lay = lambda q, y: self._laid(np.stack(                          # noqa: E731
            [q[..., 0], np.full(q.shape[:-1], y), q[..., 1]], -1), axis, origin)
        for y, up in ((y0, -1.0), (y1, 1.0)):
            self.skin.add(lay(np.stack([hole, fine], 0), y), self._laid(np.array([0.0, up, 0.0]), axis))
            self.line(lay(points, y))
        for p, q in zip(points, points[1:]):
            middle = 0.5 * (p + q) - np.asarray(centre)
            normal = np.array([middle[0], 0.0, middle[1]]) / np.hypot(*middle)
            side = np.stack([p, q], 0)
            self.skin.add(np.stack([lay(side, y0), lay(side, y1)], 0), self._laid(normal, axis))
            self.line(np.vstack([lay(p, y0), lay(p, y1)]))
        if bore > 0.0:
            wall = np.stack([lay(hole, y0), lay(hole, y1)], 0)
            back = hole - np.asarray(centre)
            back = -back / np.hypot(*back.T)[:, None]
            self.skin.add(wall, self._laid(np.stack([back[:, 0], 0.0 * back[:, 0], back[:, 1]], 1),
                                           axis)[None])
        if sectioned:
            cos = np.abs(np.cos(corner[:6]))
            wide = reach * (1.0 if np.isclose(cos.max(), 1.0) else math.cos(math.pi / 6.0))
            for side in (1.0, -1.0):
                x = sorted((side * 0.5 * bore, side * wide))
                a, b = (self._laid(np.array([[x[k], y, 0.0] for y in (y0, y1)]), axis, origin)[:, :2]
                        for k in (0, 1))
                self.strip(a, b)
                self._outline(np.vstack([a, b[::-1]]))

    def rod(self, radius: float, y0: float, y1: float, centre: tuple[float, float]) -> None:
        """A round bar that the section does not cut."""
        self._round(centre, radius, y0, y1, False, SMALL)
        t = np.linspace(0.0, TAU, SMALL + 1)
        rim = np.stack([centre[0] + radius * np.cos(t), centre[1] - radius * np.sin(t)], 1)
        for y, up in ((y0, -1.0), (y1, 1.0)):
            self._drilled(y, up, centre, 0.0, rim)

    def post(self, bore: float, outer: float, y0: float, y1: float,
             centre: tuple[float, float]) -> None:
        """A thin tube at any place of the plate; the cut face is exact where the plane meets it."""
        a = np.linspace(0.0, TAU, SMALL + 1)
        rim = np.stack([centre[0] + outer * np.cos(a), centre[1] - outer * np.sin(a)], 1)
        for y, up in ((y0, -1.0), (y1, 1.0)):
            self._drilled(y, up, centre, bore, rim)
        self._round(centre, bore, y0, y1, True, SMALL)
        self._round(centre, outer, y0, y1, False, SMALL)
        x, z = centre
        if abs(z) < outer:
            wide = math.sqrt(outer ** 2 - z ** 2)
            narrow = math.sqrt(max(bore ** 2 - z ** 2, 0.0))
            self.rectangle(x - wide, x - narrow, y0, y1)
            self.rectangle(x + narrow, x + wide, y0, y1)
