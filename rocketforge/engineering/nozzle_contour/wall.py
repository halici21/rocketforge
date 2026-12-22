"""The gas-side wall: throat arcs, cone or canted parabola, converging section.

NASA SP-8120 (1976) pp. 9-12: an upstream circular arc tangent to a downstream
one at the geometric throat. Behind them either a straight cone or, p. 15, one
canted parabola with a stated initial and exit angle. That parabola is the
quadratic Bezier curve whose middle point is where the two end tangents meet.

Ahead of the throat the converging cone and the cylinder are LIQ-5's, with the
same volume; the upstream arc only rounds the throat's edge.

Each wall gives quadrature stations, ``(A/At, wall area)`` pairs. They are placed
in the square root of the distance from the throat, because ``M - 1`` grows with
that root on a sharp throat, so a heat flux is smooth between them. ``cells``
gives the same points with their axial position, in order along the wall, for a
channel that is marched from one to the next (LIQ-15 section 3.6).

Design record: ``docs/engineering/design/LIQ14_NOZZLE_CONTOUR.md`` section 3.
SI units, radians. Radii of the arcs are in throat radii.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Final, NamedTuple

import numpy as np

from rocketforge.core._scimeta import scientific_method, source
from rocketforge.engineering.chamber_geometry.nozzle_length import bell_nozzle_length
from rocketforge.engineering.chamber_geometry.relations import conical_frustum_volume

__all__ = ["ContourError", "ConvergingWall", "DivergingWall", "Station", "WallCell", "bell_wall",
           "conical_wall", "converging_wall"]

#: ``(A/At, wall area in m^2)`` of one quadrature point.
Station = tuple[float, float]

#: Gauss points per arc, cone or parabola.
_NODES: Final = 48


class WallCell(NamedTuple):
    """One quadrature point as a piece of wall."""

    x: float                         # m from the throat plane, negative ahead of it
    area_ratio: float
    area: float                      # m^2, around the whole circumference


class ContourError(ValueError):
    """The stated numbers are valid but no wall has them all."""


@lru_cache(maxsize=None)
def _rule(nodes: int) -> tuple[tuple[float, float], ...]:
    points, weights = np.polynomial.legendre.leggauss(nodes)
    return tuple((float(p), float(w)) for p, w in zip(points, weights))


def _quadrature(start: float, end: float, nodes: int,
                cell: Callable[[float], tuple[float, float, float]]) -> list[WallCell]:
    """Gauss points of ``cell(u) -> (x, A/At, dS/du)`` for ``u`` from ``start`` to ``end``."""
    if end <= start:
        return []
    half, out = 0.5 * (end - start), []
    for node, weight in _rule(nodes):
        x, ratio, density = cell(start + half * (node + 1.0))
        out.append(WallCell(x, ratio, half * weight * density))
    return out


def _stations(cells: list[WallCell]) -> tuple[Station, ...]:
    return tuple((cell.area_ratio, cell.area) for cell in cells)


def _check(**values: tuple[float, bool]) -> None:
    for name, (value, inside) in values.items():
        if not (math.isfinite(value) and inside):
            raise ValueError(f"{name.replace('_', ' ')} is out of its domain: {value!r}")


def _arc_area(radius: float, angle: float) -> float:
    """Swept area of a throat arc, in squared throat radii."""
    return 2.0 * math.pi * radius * ((1.0 + radius) * angle - radius * math.sin(angle))


def _arc_cells(throat_radius: float, radius: float, start: float, end: float,
               nodes: int) -> list[WallCell]:
    """A throat arc between two of its angles; x is counted from the throat, positive."""
    def cell(phi: float) -> tuple[float, float, float]:
        r = 1.0 + radius * (1.0 - math.cos(phi))
        return (throat_radius * radius * math.sin(phi), r * r,
                2.0 * math.pi * r * radius * throat_radius ** 2)

    return _quadrature(start, end, nodes, cell) if radius > 0.0 else []


def _cone_cells(throat_radius: float, start: float, end: float, half_angle: float,
                apex: float, nodes: int) -> list[WallCell]:
    """A cone from radius ``start`` to ``end``, in throat radii; its radius is 1 at ``apex``.

    In w = sqrt(A/At - 1) the area element is 2 pi w dw / sin(half_angle).
    """
    first, last = (math.sqrt(max(r * r - 1.0, 0.0)) for r in (start, end))

    def cell(u: float) -> tuple[float, float, float]:
        w = first + u
        ratio = 1.0 + w * w
        return (throat_radius * (apex + (math.sqrt(ratio) - 1.0) / math.tan(half_angle)), ratio,
                2.0 * math.pi * w / math.sin(half_angle) * throat_radius ** 2)

    return _quadrature(0.0, last - first, nodes, cell)


# =============================================================================
# throat to exit
# =============================================================================

@dataclass(frozen=True, slots=True)
class DivergingWall:
    """Throat to exit. ``exit_angle`` equals ``initial_angle`` for a cone."""

    throat_radius: float             # m
    area_ratio: float
    arc: float                       # downstream arc, in throat radii; 0 is a sharp edge
    initial_angle: float             # where the arc ends
    exit_angle: float
    length: float                    # m, throat plane to exit plane
    #: The parabola's middle control point (x, r), in throat radii; None for a cone.
    control: tuple[float, float] | None = None

    @property
    def _joint(self) -> tuple[float, float]:
        """Where the arc ends, in throat radii."""
        return (self.arc * math.sin(self.initial_angle),
                1.0 + self.arc * (1.0 - math.cos(self.initial_angle)))

    def _bezier(self) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
        assert self.control is not None
        return (self._joint, self.control,
                (self.length / self.throat_radius, math.sqrt(self.area_ratio)))

    def _parameter(self, axis: int, value: float) -> float:
        """The parabola's parameter at this x (axis 0) or r (axis 1), in throat radii."""
        a, b, c = (point[axis] for point in self._bezier())
        second, first, zero = a - 2.0 * b + c, 2.0 * (b - a), a - value
        root = math.sqrt(max(first * first - 4.0 * second * zero, 0.0))
        return min(max(-2.0 * zero / (first + root), 0.0), 1.0)

    def radius(self, x: float) -> float:
        """Wall radius at this distance behind the throat plane, m."""
        s, (x_n, r_n) = x / self.throat_radius, self._joint
        if s < x_n:
            return self.throat_radius * (
                1.0 + self.arc - math.sqrt(self.arc ** 2 - s * s))
        if self.control is None:
            return self.throat_radius * (r_n + (s - x_n) * math.tan(self.initial_angle))
        t, ((_xa, a), (_xb, b), (_xc, c)) = self._parameter(0, s), self._bezier()
        return self.throat_radius * ((1.0 - t) ** 2 * a + 2.0 * t * (1.0 - t) * b + t * t * c)

    def position(self, area_ratio: float) -> float:
        """Distance behind the throat plane of this area ratio, m."""
        r, (x_n, r_n) = math.sqrt(area_ratio), self._joint
        if r < r_n:
            return self.throat_radius * self.arc * math.sin(self._arc_angle(r))
        if self.control is None:
            return self.throat_radius * (x_n + (r - r_n) / math.tan(self.initial_angle))
        t, ((a, _ra), (b, _rb), (c, _rc)) = self._parameter(1, r), self._bezier()
        return self.throat_radius * ((1.0 - t) ** 2 * a + 2.0 * t * (1.0 - t) * b + t * t * c)

    def slope(self, x: float) -> float:
        """dr/dx of the wall at this distance behind the throat plane."""
        s, (x_n, _r) = x / self.throat_radius, self._joint
        if s < x_n:
            return s / math.sqrt(self.arc ** 2 - s * s)
        if self.control is None:
            return math.tan(self.initial_angle)
        t = self._parameter(0, s)
        (xa, ra), (xb, rb), (xc, rc) = self._bezier()
        return (((1.0 - t) * (rb - ra) + t * (rc - rb))
                / ((1.0 - t) * (xb - xa) + t * (xc - xb)))

    def _arc_angle(self, radius: float) -> float:
        """The arc's angle at this radius, in throat radii; its end beyond it."""
        if self.arc == 0.0 or radius >= self._joint[1]:
            return self.initial_angle
        return math.acos(1.0 - (radius - 1.0) / self.arc)

    def cells(self, start: float, end: float, nodes: int = _NODES) -> list[WallCell]:
        """The wall between two area ratios, from the throat outwards."""
        if not 1.0 <= start <= end <= self.area_ratio:
            raise ValueError(f"area ratios {start!r} to {end!r} are not on this wall")
        first, last, (x_n, r_n) = math.sqrt(start), math.sqrt(end), self._joint
        out = _arc_cells(self.throat_radius, self.arc, self._arc_angle(first),
                         self._arc_angle(last), nodes)
        if last < r_n:
            return out
        first = max(first, r_n)
        if self.control is None:
            apex = x_n - (r_n - 1.0) / math.tan(self.initial_angle)
            return out + _cone_cells(self.throat_radius, first, last, self.initial_angle, apex,
                                     nodes)
        (xa, ra), (xb, rb), (xc, rc) = self._bezier()

        def cell(u: float) -> tuple[float, float, float]:
            t = u * u
            x = (1.0 - t) ** 2 * xa + 2.0 * t * (1.0 - t) * xb + t * t * xc
            r = (1.0 - t) ** 2 * ra + 2.0 * t * (1.0 - t) * rb + t * t * rc
            speed = 2.0 * math.hypot((1.0 - t) * (xb - xa) + t * (xc - xb),
                                     (1.0 - t) * (rb - ra) + t * (rc - rb))
            return (self.throat_radius * x, r * r,
                    2.0 * math.pi * r * speed * 2.0 * u * self.throat_radius ** 2)

        return out + _quadrature(math.sqrt(self._parameter(1, first)),
                                 math.sqrt(self._parameter(1, last)), nodes, cell)

    def stations(self, area_ratio: float | None = None) -> tuple[Station, ...]:
        """Quadrature stations from the throat to ``area_ratio``, by default the exit."""
        end = self.area_ratio if area_ratio is None else area_ratio
        return _stations(self.cells(1.0, end))

    def wall_area(self, area_ratio: float | None = None) -> float:
        """Wall area from the throat to ``area_ratio``, m^2."""
        return math.fsum(area for _ratio, area in self.stations(area_ratio))


def _joint_fits(area_ratio: float, arc: float, angle: float) -> None:
    if 1.0 + arc * (1.0 - math.cos(angle)) >= math.sqrt(area_ratio):
        raise ContourError("the downstream throat arc alone reaches the exit radius: state a "
                           "smaller downstream radius or wall angle")


def conical_wall(throat_radius: float, area_ratio: float, half_angle: float,
                 downstream_radius: float) -> DivergingWall:
    """The arc, then a straight cone to the exit radius."""
    _check(throat_radius=(throat_radius, throat_radius > 0.0),
           area_ratio=(area_ratio, area_ratio > 1.0),
           half_angle=(half_angle, 0.0 < half_angle < math.pi / 2.0),
           downstream_radius=(downstream_radius, downstream_radius >= 0.0))
    _joint_fits(area_ratio, downstream_radius, half_angle)
    length = ((math.sqrt(area_ratio) - 1.0) / math.tan(half_angle)
              + downstream_radius * math.tan(half_angle / 2.0))
    return DivergingWall(throat_radius, area_ratio, downstream_radius, half_angle, half_angle,
                         throat_radius * length)


@scientific_method("rocketforge.nozzle.canted_parabola", operation="nozzle.contour")
@source("REF-NASA-SP-8120", where="p. 15, section 2.1.2.1.2, fig. 5(a)", review="equation_read", relation="adapts",
        note="the figure prints no equation")
def bell_wall(throat_radius: float, area_ratio: float, fraction: float, downstream_radius: float,
              initial_angle: float, exit_angle: float) -> DivergingWall:
    """The arc, then the canted parabola. ``fraction`` is of the 15 degree cone."""
    _check(throat_radius=(throat_radius, throat_radius > 0.0),
           area_ratio=(area_ratio, area_ratio > 1.0), bell_length=(fraction, fraction > 0.0),
           downstream_radius=(downstream_radius, downstream_radius >= 0.0),
           initial_angle=(initial_angle, 0.0 < initial_angle < math.pi / 2.0),
           exit_angle=(exit_angle, 0.0 <= exit_angle < math.pi / 2.0))
    _joint_fits(area_ratio, downstream_radius, initial_angle)
    length = bell_nozzle_length(throat_radius, area_ratio, fraction)
    x_e, r_e = length / throat_radius, math.sqrt(area_ratio)
    x_n = downstream_radius * math.sin(initial_angle)
    r_n = 1.0 + downstream_radius * (1.0 - math.cos(initial_angle))
    if x_n >= x_e:
        raise ContourError("the downstream throat arc alone is longer than the nozzle: state a "
                           "smaller downstream radius or a longer bell")
    chord = math.atan((r_e - r_n) / (x_e - x_n))
    if not exit_angle < chord < initial_angle:
        raise ContourError(
            "no canted parabola has these angles in this length: the straight line from the "
            f"throat arc to the exit is at {math.degrees(chord):.1f}°, and it must lie between "
            f"the exit angle ({math.degrees(exit_angle):.4g}°) and the initial angle "
            f"({math.degrees(initial_angle):.4g}°)")
    steep, flat = math.tan(initial_angle), math.tan(exit_angle)
    x_q = (r_e - r_n + steep * x_n - flat * x_e) / (steep - flat)
    return DivergingWall(throat_radius, area_ratio, downstream_radius, initial_angle, exit_angle,
                         length, (x_q, r_n + steep * (x_q - x_n)))


# =============================================================================
# injector face to throat
# =============================================================================

@dataclass(frozen=True, slots=True)
class ConvergingWall:
    """Injector face to throat: a cylinder, a cone and the upstream arc."""

    throat_radius: float             # m
    contraction_ratio: float
    half_angle: float
    arc: float                       # upstream arc, in throat radii; 0 is a sharp edge
    cylinder_length: float           # m
    length: float                    # m, injector face to throat plane

    @property
    def cylinder_area(self) -> float:
        return (2.0 * math.pi * self.throat_radius * math.sqrt(self.contraction_ratio)
                * self.cylinder_length)

    def converging_cells(self, nodes: int = _NODES) -> list[WallCell]:
        """The converging section without the cylinder, from the throat towards the injector."""
        joint = 1.0 + self.arc * (1.0 - math.cos(self.half_angle))
        apex = self.arc * math.sin(self.half_angle) - (joint - 1.0) / math.tan(self.half_angle)
        cells = (_arc_cells(self.throat_radius, self.arc, 0.0, self.half_angle, nodes)
                 + _cone_cells(self.throat_radius, joint, math.sqrt(self.contraction_ratio),
                               self.half_angle, apex, nodes))
        return [WallCell(-x, ratio, area) for x, ratio, area in cells]

    def cylinder_cells(self, nodes: int = _NODES) -> list[WallCell]:
        """The cylinder, from the cone to the injector face."""
        around = self.cylinder_area / self.cylinder_length if self.cylinder_length > 0.0 else 0.0
        return _quadrature(self.length - self.cylinder_length, self.length, nodes,
                           lambda u: (-u, self.contraction_ratio, around))

    def stations(self) -> tuple[Station, ...]:
        """Quadrature stations of the converging section, without the cylinder."""
        return _stations(self.converging_cells())

    @property
    def wall_area(self) -> float:
        """Injector face to throat, m^2. The injector face itself is not wall."""
        joint = 1.0 + self.arc * (1.0 - math.cos(self.half_angle))
        cone = math.pi * (self.contraction_ratio - joint ** 2) / math.sin(self.half_angle)
        return (self.cylinder_area
                + (_arc_area(self.arc, self.half_angle) + cone) * self.throat_radius ** 2)


def converging_wall(throat_radius: float, chamber_volume: float, contraction_ratio: float,
                    half_angle: float, upstream_radius: float) -> ConvergingWall:
    """LIQ-5's chamber with its throat edge rounded. Its volume is kept, its cylinder is not."""
    _check(throat_radius=(throat_radius, throat_radius > 0.0),
           chamber_volume=(chamber_volume, chamber_volume > 0.0),
           contraction_ratio=(contraction_ratio, contraction_ratio > 1.0),
           half_angle=(half_angle, 0.0 < half_angle < math.pi / 2.0),
           upstream_radius=(upstream_radius, upstream_radius >= 0.0))
    sine, cosine = math.sin(half_angle), math.cos(half_angle)
    chamber, joint = math.sqrt(contraction_ratio), 1.0 + upstream_radius * (1.0 - cosine)
    if joint > chamber:
        raise ContourError("the upstream throat arc alone is wider than the chamber: state a "
                           "smaller upstream radius")
    cone = (chamber - joint) * cosine / sine
    centre = 1.0 + upstream_radius
    arc_volume = math.pi * upstream_radius * (
        centre ** 2 * sine - centre * upstream_radius * (half_angle + sine * cosine)
        + upstream_radius ** 2 * (sine - sine ** 3 / 3.0))
    converging = arc_volume + conical_frustum_volume(cone, chamber, joint)
    cylinder = (chamber_volume / throat_radius ** 3 - converging) / (math.pi * contraction_ratio)
    if cylinder < -1.0e-12:
        least = converging * throat_radius / math.pi
        raise ContourError("the converging section with its throat arc is larger than L* · At: the "
                           f"smallest L* that holds it is {least:.4g} m")
    cylinder = max(cylinder, 0.0)
    return ConvergingWall(throat_radius, contraction_ratio, half_angle, upstream_radius,
                          throat_radius * cylinder,
                          throat_radius * (cylinder + cone + upstream_radius * sine))
