"""The gas-side wall from the injector face to the nozzle exit, and the flow's divergence loss (LIQ-14).

``wall`` gives the two throat arcs, the cone or the canted parabola behind them
and the converging section ahead of them. ``axisymmetric`` marches a
two-dimensional supersonic flow along that wall and compares its thrust with the
one-dimensional ideal. ``outline`` gives the wall as exact curves and as points for
other programs (LIQ-18). The ``nozzle`` package beside this one is frozen and holds
the one-dimensional performance.

Design record: ``docs/engineering/design/LIQ14_NOZZLE_CONTOUR.md``.
"""

from __future__ import annotations

from .axisymmetric import AxisymmetricFlow, FlowError, march_nozzle
from .outline import Curve, WallPoint, WallSegment, wall_points, wall_segments
from .wall import (
    ContourError,
    ConvergingWall,
    DivergingWall,
    bell_wall,
    conical_wall,
    converging_wall,
)

__all__ = [
    "AxisymmetricFlow",
    "ContourError",
    "ConvergingWall",
    "Curve",
    "DivergingWall",
    "FlowError",
    "WallPoint",
    "WallSegment",
    "bell_wall",
    "conical_wall",
    "converging_wall",
    "march_nozzle",
    "wall_points",
    "wall_segments",
]
