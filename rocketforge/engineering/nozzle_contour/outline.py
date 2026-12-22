"""The wall of ``wall`` as exact plane curves, and as points on them (LIQ-18 section 3).

Each half becomes its segments in order from the injector face to the exit: a
line, a circular arc, or a quadratic Bezier curve for the canted parabola. A
segment without length (a sharp throat edge, a chamber without a cylinder) is
left out. The segments are the wall's own geometry, not a fit to it.

``x`` is on the engine axis, zero at the throat plane and positive towards the
exit; ``r`` is the distance from the axis. SI.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, NamedTuple

from .wall import ConvergingWall, DivergingWall

__all__ = ["Curve", "WallPoint", "WallSegment", "wall_points", "wall_segments"]

#: The longest step between two points, in throat radii, and the largest turn of the wall in it.
STEP: Final = 0.1
TURN: Final = math.radians(1.0)
#: A segment shorter than this many throat radii is not there.
_NOTHING: Final = 1.0e-12

Point = tuple[float, float]


class Curve(StrEnum):
    LINE = "line"
    ARC = "arc"
    PARABOLA = "parabola"


@dataclass(frozen=True, slots=True)
class WallSegment:
    """One curve, from ``start`` to ``end``.

    ``middle`` is the arc's centre, the parabola's middle control point, and
    ``None`` for a line. ``radius`` is the arc's.
    """

    name: str
    curve: Curve
    start: Point                     # (x, r), m
    end: Point
    middle: Point | None = None
    radius: float | None = None

    def _angle(self, point: Point) -> float:
        """The wall's angle where an arc passes this point."""
        assert self.middle is not None and self.radius is not None
        return math.asin((point[0] - self.middle[0]) / self.radius)

    def _tangent(self, t: float) -> Point:
        if self.curve is not Curve.PARABOLA:
            return self.end[0] - self.start[0], self.end[1] - self.start[1]
        assert self.middle is not None
        return tuple((1.0 - t) * (b - a) + t * (c - b)                      # type: ignore
                     for a, b, c in zip(self.start, self.middle, self.end))

    def at(self, t: float) -> tuple[float, float, float]:
        """``(x, r, dr/dx)`` at the parameter ``t`` from 0 to 1."""
        if self.curve is Curve.ARC:
            assert self.middle is not None and self.radius is not None
            first, last = self._angle(self.start), self._angle(self.end)
            angle = first + t * (last - first)
            x = self.middle[0] + self.radius * math.sin(angle)
            r = self.middle[1] - self.radius * math.cos(angle)
            slope = math.tan(angle)
        else:
            run, rise = self._tangent(t)
            slope = rise / run
            if self.curve is Curve.LINE:
                x, r = (a + t * (b - a) for a, b in zip(self.start, self.end))
            else:
                assert self.middle is not None
                x, r = ((1.0 - t) ** 2 * a + 2.0 * t * (1.0 - t) * b + t * t * c
                        for a, b, c in zip(self.start, self.middle, self.end))
        if t in (0.0, 1.0):          # an end is the stated point, not its rounding
            x, r = self.start if t == 0.0 else self.end
        return x, r, slope

    def steps(self, throat_radius: float) -> int:
        """Equal steps of the parameter that keep to :data:`STEP` and :data:`TURN`."""
        if self.curve is Curve.LINE:
            length, turn = math.dist(self.start, self.end), 0.0
        elif self.curve is Curve.ARC:
            assert self.radius is not None
            turn = abs(self._angle(self.end) - self._angle(self.start))
            length = self.radius * turn
        else:                        # the largest speed and the largest turning rate along it
            ends = [self._tangent(t) for t in (0.0, 1.0)]
            length = 2.0 * max(math.hypot(*v) for v in ends)
            (x0, r0), (x1, r1) = ends
            cross = abs(x0 * r1 - r0 * x1)
            # d(angle)/dt = cross/|v|^2, and |v| is smallest at an end or between them
            along = (x1 - x0, r1 - r0)
            square = along[0] ** 2 + along[1] ** 2
            t = min(max(-(x0 * along[0] + r0 * along[1]) / square, 0.0), 1.0) if square else 0.0
            turn = cross / math.hypot(*self._tangent(t)) ** 2
        return max(1, math.ceil(length / (STEP * throat_radius) - 1.0e-9),
                   math.ceil(turn / TURN - 1.0e-9))


class WallPoint(NamedTuple):
    segment: str
    x: float                         # m
    r: float                         # m
    slope: float                     # dr/dx, of the segment that starts here


def _ahead(wall: ConvergingWall) -> list[WallSegment]:
    rt, chamber = wall.throat_radius, wall.throat_radius * math.sqrt(wall.contraction_ratio)
    arc, angle = wall.arc * rt, wall.half_angle
    face, shoulder = -wall.length, -(wall.length - wall.cylinder_length)
    joint = (-arc * math.sin(angle), rt + arc * (1.0 - math.cos(angle)))
    return [WallSegment("cylinder", Curve.LINE, (face, chamber), (shoulder, chamber)),
            WallSegment("converging cone", Curve.LINE, (shoulder, chamber), joint),
            WallSegment("throat arc, ahead", Curve.ARC, joint, (0.0, rt), (0.0, rt + arc), arc)]


def _behind(wall: DivergingWall) -> list[WallSegment]:
    rt, arc, angle = wall.throat_radius, wall.arc * wall.throat_radius, wall.initial_angle
    joint = (arc * math.sin(angle), rt + arc * (1.0 - math.cos(angle)))
    exit_ = (wall.length, rt * math.sqrt(wall.area_ratio))
    out = [WallSegment("throat arc, behind", Curve.ARC, (0.0, rt), joint, (0.0, rt + arc), arc)]
    if wall.control is None:
        return out + [WallSegment("nozzle cone", Curve.LINE, joint, exit_)]
    return out + [WallSegment("nozzle parabola", Curve.PARABOLA, joint, exit_,
                              (rt * wall.control[0], rt * wall.control[1]))]


def wall_segments(ahead: ConvergingWall | None, behind: DivergingWall | None
                  ) -> tuple[WallSegment, ...]:
    """The segments of the halves that are there, from the injector face to the exit."""
    out: list[WallSegment] = []
    for wall, segments in ((ahead, _ahead), (behind, _behind)):
        if wall is not None:
            least = _NOTHING * wall.throat_radius
            out += [s for s in segments(wall) if math.dist(s.start, s.end) > least]  # type: ignore
    return tuple(out)


def wall_points(segments: Iterable[WallSegment], throat_radius: float) -> tuple[WallPoint, ...]:
    """Points along the segments. A joint is one point and belongs to the segment behind it."""
    out: list[WallPoint] = []
    for segment in segments:
        if out:
            out.pop()
        count = segment.steps(throat_radius)
        out += [WallPoint(segment.name, *segment.at(i / count)) for i in range(count + 1)]
    return tuple(out)
