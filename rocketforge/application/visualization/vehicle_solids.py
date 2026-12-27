"""A vehicle as solid parts: its skin, tank ends, liquids, fins and the loads on it. Qt-free.

Positions are in *scene units*: 1000 to the length of the vehicle, +y towards the nose, the aft end
at y = 0 and the section on z = 0. Every size comes from :mod:`rocketforge.engine.vehicle_hardware`.
What the vehicle model does not know (the shape of the payload, avionics, frames, joints, pipes)
is not drawn.

Design record: ``docs/engineering/design/HW2_VEHICLE_HARDWARE.md`` section 4.
"""

from __future__ import annotations

import math
from typing import Final

import numpy as np

from rocketforge.engine.vehicle_hardware import Tank, VehicleHardware
from rocketforge.engineering.vehicle import layout
from rocketforge.engineering.vehicle.geometry import body_radius_at

from .solids import TAU, MeshData, Sheets, Solid, around

__all__ = ["SPREAD", "VehicleSolids", "fin_angles"]

#: Distance between two parts of the exploded view, in scene units.
SPREAD: Final = 55.0
#: Points along a curved profile.
CURVE: Final = 60


def fin_angles(count: int) -> np.ndarray:
    """Evenly spaced, and never on the section plane: a cut along a plate would hide it."""
    first = 0.5 * math.pi if count % 2 else math.pi / count
    return first + TAU * np.arange(count) / count


class VehicleSolids:
    """Builds each part once, when it is first asked for."""

    def __init__(self, hardware: VehicleHardware) -> None:
        self.hw = hardware
        self.length = layout(hardware.vehicle)[-1].x_aft
        self.scale = 1000.0 / self.length
        self._solids: dict[str, Solid] = {}
        zones = [z.key for z in hardware.zones]
        self.names = (*zones, *(("grain",) if hardware.grain else ()),
                      *(f"fins{i}" for i in range(len(hardware.vehicle.fin_sets))))
        self._lift = {key: SPREAD * (len(zones) - 1 - i) for i, key in enumerate(zones)}
        self.widest = self.scale * max(
            [max(p.diameter_fore, p.diameter_aft) / 2.0 for p in layout(hardware.vehicle)]
            + [body_radius_at(hardware.vehicle, f.root_leading_edge + 0.5 * f.root_chord) + f.span
               for f in hardware.vehicle.fin_sets])

    def y(self, x):
        """Scene height of a station behind the nose tip."""
        return (self.length - np.asarray(x, float)) * self.scale

    def radius(self, x: float) -> float:
        return body_radius_at(self.hw.vehicle, float(x)) * self.scale

    def lift(self, name: str) -> float:
        """How far a part moves in the exploded view."""
        if name in self._lift:
            return self._lift[name]
        if name.startswith("fins"):
            fins = self.hw.vehicle.fin_sets[int(name[4:])]
            middle = fins.root_leading_edge + 0.5 * fins.root_chord
        else:
            middle = 0.5 * sum(self.hw.grain)
        return next(self._lift[z.key] for z in self.hw.zones if z.front <= middle <= z.aft)

    def part(self, name: str) -> Solid:
        if name not in self._solids:
            if name == "grain":
                self._solids[name] = self._grain()
            elif name.startswith("fins"):
                self._solids[name] = self._fins(int(name[4:]))
            else:
                self._solids[name] = self._zone(name)
        return self._solids[name]

    # -- the body ------------------------------------------------------------------

    def _profile(self, front: float, aft: float, count: int = CURVE) -> np.ndarray:
        """(radius, height) of the outside."""
        # closer together at the front, where a nose curves most
        x = front + (aft - front) * np.linspace(0.0, 1.0, count) ** 2
        return np.stack([[self.radius(v) for v in x], self.y(x)], 1)

    def _zone(self, key: str) -> Solid:
        zone = next(z for z in self.hw.zones if z.key == key)
        k, wall = self.scale, zone.made * self.scale
        solid = Solid(key)
        straight = self.radius(zone.front) == self.radius(zone.aft)
        outer = self._profile(zone.front, zone.aft, 2 if straight else CURVE)
        inner = outer.copy()
        inner[:, 0] = np.maximum(outer[:, 0] - wall, 0.0)
        solid.shell(inner, outer)
        for tank in (t for t in self.hw.tanks if t.key == key):
            a, h, e = tank.radius * k, tank.dome * k, tank.end_wall * k
            t = np.linspace(0.0, 0.5 * math.pi, CURVE)
            for place, up in ((float(self.y(tank.front)), 1.0), (float(self.y(tank.aft)), -1.0)):
                solid.shell(np.stack([(a - e) * np.cos(t), place + up * (h - e) * np.sin(t)], 1),
                            np.stack([a * np.cos(t), place + up * h * np.sin(t)], 1))
        return solid

    def _grain(self) -> Solid:
        front, aft = self.hw.grain
        solid = Solid("grain")
        wall = next(z.made for z in self.hw.zones if z.front <= 0.5 * (front + aft) <= z.aft)
        r = self.radius(0.5 * (front + aft)) - wall * self.scale
        y = self.y([aft, front])
        solid.shell(np.stack([[0.0, 0.0], y], 1), np.stack([[r, r], y], 1))
        return solid

    def _fins(self, index: int) -> Solid:
        """Flat plates. Their edges are square: the vehicle model states no edge shape."""
        f, size = self.hw.vehicle.fin_sets[index], self.hw.fins[index]
        k = self.scale
        half = 0.5 * size.made * k
        root = self.radius(f.root_leading_edge + 0.5 * f.root_chord)
        foot = math.sqrt(max(root ** 2 - half ** 2, 0.0))
        lead, tip = f.root_leading_edge, f.root_leading_edge + f.sweep_distance
        outline = np.array([[foot, lead], [root + f.span * k, tip], [root + f.span * k, tip + f.tip_chord],
                            [foot, lead + f.root_chord]])
        outline[:, 1] = self.y(outline[:, 1])
        solid = Solid(f"fins{index}")
        for a in fin_angles(f.count):
            along, across = np.array([math.cos(a), 0.0, -math.sin(a)]), np.array([math.sin(a), 0.0, math.cos(a)])
            at = lambda p, s: p[..., :1] * along + p[..., 1:] * np.array([0.0, 1.0, 0.0]) + s * half * across   # noqa: E731
            for s in (1.0, -1.0):
                solid.skin.add(np.stack([at(outline[[0, 1]], s), at(outline[[3, 2]], s)], 0), s * across)
                solid.line(at(np.vstack([outline, outline[:1]]), s))
            middle = outline.mean(0)
            for p, q in zip(outline, np.roll(outline, -1, 0)):
                step = q - p
                out = np.array([step[1], -step[0]]) / np.hypot(*step)
                out *= np.sign(out @ (0.5 * (p + q) - middle))
                edge = np.stack([p, q], 0)
                solid.skin.add(np.stack([at(edge, 1.0), at(edge, -1.0)], 0),
                               out[0] * along + out[1] * np.array([0.0, 1.0, 0.0]))
                solid.line(np.stack([at(p, 1.0), at(p, -1.0)], 0))
        return solid

    # -- what is inside ---------------------------------------------------------------

    def liquid(self, tank: Tank, share: float) -> Solid:
        """The liquid that is left, from the tank's aft end to its surface."""
        k = self.scale
        low, surface = tank.aft + tank.dome - tank.end_wall, tank.surface(share)
        solid = Solid(tank.key)
        if surface >= low - 1.0e-4:
            return solid
        e = tank.end_wall
        a, h = tank.radius - e, tank.dome - e
        x = np.concatenate([tank.aft + h * np.cos(np.linspace(0.0, 0.5 * math.pi, CURVE)),
                            tank.front - h * np.sin(np.linspace(0.0, 0.5 * math.pi, CURVE))])
        beyond = np.maximum(np.maximum(x - tank.aft, tank.front - x), 0.0) / h
        r = a * np.sqrt(np.maximum(1.0 - beyond ** 2, 0.0))
        keep = x > surface
        top = float(np.interp(-surface, -x, r))
        x, r = np.append(x[keep], surface), np.append(r[keep], top)
        y = self.y(x)
        solid.shell(np.stack([0.0 * r, y], 1), np.stack([r * k, y], 1))
        return solid

    # -- the loads --------------------------------------------------------------------

    def painted_skin(self, x: np.ndarray, colour: np.ndarray) -> MeshData:
        """The outside, with one colour at each station."""
        r = np.array([self.radius(v) for v in x])
        sheets = Sheets()
        a = np.linspace(0.0, TAU, 97)
        slope = np.gradient(r, self.y(x))
        size = np.hypot(1.0, slope)
        sheets.add(around(r, self.y(x), a), around(1.0 / size, -slope / size, a), colour=colour[:, None, :])
        return sheets.mesh()

    def arrow(self, x: float, size: float) -> Solid:
        """A force of ``size`` scene units on the body at a station, towards +x or -x."""
        solid = Solid("arrow")
        side = 1.0 if size >= 0.0 else -1.0
        long, thick = abs(size), 1.6
        head = min(12.0, 0.5 * long)
        # it ends on the body
        end = -side * self.radius(x)
        height = float(self.y(x))
        profile = np.array([[thick, 0.0], [thick, long - head], [3.2 * thick, long - head], [0.0, long]])
        origin = (end - side * long, height)
        axis = np.zeros_like(profile)
        axis[:, 1] = profile[:, 1]
        solid.shell(axis, profile, axis="x", origin=(0.0, 0.0), segments=24)

        def place(v: np.ndarray) -> None:
            v[:, 0] = origin[0] + side * v[:, 0]
            v[:, 3] *= side
            v[:, 1] += origin[1]

        solid.skin.move(place)
        return solid
