"""Two tanks side by side, each under its gas bottle, as solid parts. Qt-free.

Positions are in *scene units*: 1000 to the height of the taller column, +y up, the liquid lines' open
ends at y = 0, the oxidiser at x < 0 and the section on z = 0. Every wall and bore comes from
:mod:`rocketforge.engine.tank_hardware`. The distances between the parts are chosen for the picture.

Design record: ``docs/engineering/design/HW3_TANK_HARDWARE.md`` section 5.
"""

from __future__ import annotations

import math
from typing import Final

import numpy as np

from rocketforge.engine.tank_hardware import SizedTank, TankDuty, TankHardware

from .scales import USE, paint
from .solids import TAU, MeshData, Sheets, Solid, around

__all__ = ["SPREAD", "TankSolids"]

#: Distance between two parts of the exploded view, in scene units.
SPREAD: Final = 45.0
#: Points along a curved profile.
CURVE: Final = 60
#: Chosen lengths, in radii of the wider tank: a piece of line, the regulator's place, half the gap between the tanks.
LINE, REGULATOR, GAP = 0.35, 0.22, 0.18


def _across(d: TankDuty, a: np.ndarray) -> np.ndarray:
    """Unit (radius, height) steps out of an end's wall: with them the wall is equally thick everywhere."""
    n = np.stack([d.end * np.cos(a), d.radius * np.sin(a)], 1)
    return n / np.hypot(*n.T)[:, None]


class TankSolids:
    """Builds each part once, when it is first asked for."""

    def __init__(self, hardware: TankHardware) -> None:
        self.hw = hardware
        self._solids: dict[str, Solid] = {}
        unit = max(t.duty.radius for t in hardware.tanks)
        heights: dict[str, dict[str, float]] = {}
        for t in hardware.tanks:                                 # metres from the open end of the outlet
            low = LINE * unit
            top = low + t.duty.height
            at = {"low": low, "top": top, "end": top + t.end_wall}
            if t.bottle:
                at |= {"regulator": top + LINE * unit, "feed": top + (LINE + REGULATOR) * unit}
                at["bottle"] = at["feed"] + LINE * unit + t.bottle.inside + t.bottle.wall
                at["end"] = at["bottle"] + t.bottle.inside + t.bottle.wall
            heights[t.duty.key] = at
        self.at = heights
        self.scale = 1000.0 / max(at["end"] for at in heights.values())
        wide = {t.duty.key: max(t.duty.radius + t.wall, t.bottle.inside + t.bottle.wall if t.bottle else 0.0)
                for t in hardware.tanks}
        whole = 2.0 * sum(wide.values()) + 2.0 * GAP * unit
        self.half_width = 0.5 * whole * self.scale
        first, second = (t.duty.key for t in hardware.tanks)
        self.x = {first: (-0.5 * whole + wide[first]) * self.scale, second: (0.5 * whole - wide[second]) * self.scale}
        self._lift: dict[str, float] = {}
        for t in hardware.tanks:
            pieces = ["lower", *(["barrel"] if t.duty.barrel > 0.0 else []), "upper",
                      *(["gas", "feed", "bottle"] if t.bottle else [])]
            self._lift[f"{t.duty.key}.outlet"] = -SPREAD
            self._lift |= {f"{t.duty.key}.{piece}": SPREAD * i for i, piece in enumerate(pieces)}
        self.names = tuple(self._lift)

    def tank(self, key: str) -> SizedTank:
        return next(t for t in self.hw.tanks if t.duty.key == key)

    def lift(self, name: str) -> float:
        """How far a part moves in the exploded view."""
        return self._lift[name]

    def y(self, key: str, height):
        """Scene height of a place above the tank's lowest inside point."""
        return (self.at[key]["low"] + np.asarray(height, float)) * self.scale

    def part(self, name: str) -> Solid:
        if name not in self._solids:
            key, piece = name.split(".")
            tank, solid = self.tank(key), Solid(name)
            {"lower": self._end, "upper": self._end, "barrel": self._barrel, "bottle": self._bottle,
             "outlet": self._line, "gas": self._line, "feed": self._line}[piece](solid, tank, piece)
            self._solids[name] = solid
        return self._solids[name]

    # -- parts ------------------------------------------------------------------------

    def _end(self, solid: Solid, t: SizedTank, piece: str) -> None:
        d, k = t.duty, self.scale
        upper = piece == "upper"
        hole = 0.5 * (t.gas_line if upper else t.outlet)
        rim = d.end + d.barrel if upper else d.end
        a = np.linspace(0.0, math.acos(hole / d.radius), CURVE)
        inner = np.stack([d.radius * np.cos(a), d.end * np.sin(a)], 1)
        outer = inner + t.end_wall * _across(d, a)
        outer[-1, 0] = inner[-1, 0]                              # the opening goes straight through
        for line in (inner, outer):
            line[:, 0] *= k
            line[:, 1] = self.y(d.key, rim + (line[:, 1] if upper else -line[:, 1]))
        solid.shell(inner, outer, origin=(self.x[d.key], 0.0))

    def _barrel(self, solid: Solid, t: SizedTank, _piece: str) -> None:
        d, k = t.duty, self.scale
        y = self.y(d.key, [d.end, d.end + d.barrel])
        solid.shell(np.stack([[d.radius * k] * 2, y], 1), np.stack([[(d.radius + t.wall) * k] * 2, y], 1),
                    origin=(self.x[d.key], 0.0))

    def _bottle(self, solid: Solid, t: SizedTank, _piece: str) -> None:
        b, k = t.bottle, self.scale
        hole = 0.5 * b.line
        a = np.linspace(-math.acos(hole / b.inside), 0.5 * math.pi, 2 * CURVE)
        inner, outer = (np.stack([(b.inside + w) * np.cos(a), self.at[t.duty.key]["bottle"] + (b.inside + w) * np.sin(a)], 1)
                        for w in (0.0, b.wall))
        outer[0, 0] = inner[0, 0]
        solid.shell(inner * k, outer * k, origin=(self.x[t.duty.key], 0.0))

    def _line(self, solid: Solid, t: SizedTank, piece: str) -> None:
        at, k = self.at[t.duty.key], self.scale
        b = t.bottle
        bore, wall, low, high = {
            "outlet": lambda: (t.outlet, t.outlet_wall, 0.0, at["low"] - 0.5 * t.end_wall),
            "gas": lambda: (t.gas_line, t.gas_line_wall, at["top"] + 0.5 * t.end_wall, at["regulator"]),
            "feed": lambda: (b.line, b.line_wall, at["feed"], at["bottle"] - b.inside - 0.5 * b.wall)}[piece]()
        solid.tube(bore * k, wall * k, low * k, high * k, origin=(self.x[t.duty.key], 0.0), segments=48)

    # -- what moves --------------------------------------------------------------------

    def liquid(self, key: str, share: float) -> Solid:
        """The liquid with ``share`` of the expulsion done, and what fills its line."""
        t = self.tank(key)
        d, k, solid = t.duty, self.scale, Solid(key)
        level = d.level(share)
        origin = (self.x[key], 0.0)
        if level > 1.0e-6:
            a = np.linspace(0.0, 0.5 * math.pi, CURVE)
            z = np.concatenate([d.end * (1.0 - np.cos(a)), d.end + d.barrel + d.end * np.sin(a)])
            r = np.concatenate([d.radius * np.sin(a), d.radius * np.cos(a)])
            top = float(np.interp(level, z, r))
            keep = z < level
            z, r = np.append(z[keep], level), np.append(r[keep], top)
            y = self.y(key, z)
            solid.shell(np.stack([0.0 * r, y], 1), np.stack([r * k, y], 1), origin=origin)
        r = 0.5 * t.outlet * k
        y = np.array([0.0, self.at[key]["low"] * k])
        solid.shell(np.stack([[0.0, 0.0], y], 1), np.stack([[r, r], y], 1), origin=origin, segments=48)
        return solid

    def stress(self, share: float) -> MeshData:
        """The outside of the tanks and bottles, coloured by the share of the allowed stress."""
        sheets = Sheets()
        turn = np.linspace(0.0, TAU, 97)
        k = self.scale

        def lay(key: str, r, y, nr, ny, used) -> None:
            points = around(np.maximum(r, 1.0e-9) * k, y, turn) + np.array([self.x[key], 0.0, 0.0])
            size = np.hypot(nr, ny)
            sheets.add(points, around(nr / size, ny / size, turn), colour=paint(used, 0.0, 1.0, USE)[:, None, :])

        for t in self.hw.tanks:
            d, key = t.duty, t.duty.key
            a = np.linspace(0.0, 0.5 * math.pi, 41)
            c, s = np.cos(a), np.sin(a)
            for rim, up in ((d.end, -1.0), (d.end + d.barrel, 1.0)):
                n = _across(d, a)
                inside = rim + up * d.end * np.maximum(s, 1.0e-9)            # just inside the end at its rim
                lay(key, d.radius * c + t.end_wall * n[:, 0], self.y(key, rim + up * (d.end * s + t.end_wall * n[:, 1])),
                    n[:, 0], up * n[:, 1], self.hw.used(t, share, inside))
            if d.barrel > 0.0:
                z = np.linspace(d.end, d.end + d.barrel, 41)
                one = np.ones_like(z)
                lay(key, (d.radius + t.wall) * one, self.y(key, z), one, 0.0 * one, self.hw.used(t, share, z))
            if t.bottle:
                b = t.bottle
                a = np.linspace(-0.5 * math.pi, 0.5 * math.pi, 61)
                r = b.inside + b.wall
                lay(key, r * np.cos(a), (self.at[key]["bottle"] + r * np.sin(a)) * k, np.cos(a), np.sin(a),
                    np.full_like(a, self.hw.bottle_used(t, share)))
        return sheets.mesh()
