"""The coolant's way along a LIQ-14 wall: which channels, in which order (LIQ-15 §3.5).

NASA SP-8087 Table I (p. 5) lists one pass, one and a half and two in production
chambers. ``channel_passes`` lays them on the wall's own quadrature cells, so
the channels together heat exactly the contour's area.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from rocketforge.engineering.nozzle_contour import ConvergingWall, DivergingWall
from rocketforge.engineering.nozzle_contour.wall import WallCell
from rocketforge.physics.compressible import FlowBranch

from .channel import ChannelCell, ChannelError, ChannelPass

__all__ = ["CHANNEL_NODES", "ChannelDepths", "ChannelRoute", "channel_passes"]

#: Gauss points per arc, cone, parabola and cylinder (§3.6).
CHANNEL_NODES: Final = 32


class ChannelRoute(StrEnum):
    FROM_NOZZLE = "from_nozzle"
    FROM_INJECTOR = "from_injector"
    PASS_AND_A_HALF = "pass_and_a_half"
    TWO_PASS = "two_pass"


@dataclass(frozen=True, slots=True)
class ChannelDepths:
    """m. Linear in wall radius between the throat and the two ends."""

    chamber: float
    throat: float
    end: float | None = None             # at the cooled end; None when that is the throat

    def __post_init__(self) -> None:
        for name in ("chamber", "throat", "end"):
            value = getattr(self, name)
            if value is not None and not (math.isfinite(value) and value > 0.0):
                raise ValueError(f"the channel depth at the {name} must be finite and above zero")


def channel_passes(ahead: ConvergingWall, behind: DivergingWall | None, *, route: ChannelRoute,
                   channels: int, depths: ChannelDepths, cooled_area_ratio: float,
                   inlet_area_ratio: float | None = None,
                   nodes: int = CHANNEL_NODES) -> tuple[ChannelPass, ...]:
    """``channels`` are those around the throat; two passes share them."""
    if channels < 1 or not 1.0 <= cooled_area_ratio < math.inf:
        raise ValueError("a channel count of 1 or above and a cooled area ratio of 1 or above")
    if cooled_area_ratio > 1.0 and (behind is None or depths.end is None):
        raise ValueError("a wall cooled behind the throat needs that wall and a depth at its end")
    half = route is ChannelRoute.PASS_AND_A_HALF
    if route is ChannelRoute.TWO_PASS and channels % 2:
        raise ChannelError(f"two passes cannot share {channels} channels around the throat: state an "
                           "even number")
    if half and (inlet_area_ratio is None or not 1.0 < inlet_area_ratio < cooled_area_ratio):
        raise ChannelError("one and a half passes enter behind the throat and ahead of the cooled "
                           f"end (A/At {cooled_area_ratio:g})")

    chamber, end = math.sqrt(ahead.contraction_ratio), math.sqrt(cooled_area_ratio)

    def depth(ratio: float, outer: float, at_outer: float) -> float:
        return depths.throat + (at_outer - depths.throat) * (math.sqrt(ratio) - 1.0) / (outer - 1.0)

    def upstream(cell: WallCell) -> ChannelCell:
        return ChannelCell(cell.x, cell.area_ratio, FlowBranch.SUBSONIC, cell.area, channels,
                           depth(cell.area_ratio, chamber, depths.chamber))

    def downstream(cell: WallCell, around: int) -> ChannelCell:
        assert depths.end is not None
        return ChannelCell(cell.x, cell.area_ratio, FlowBranch.SUPERSONIC, cell.area, around,
                           depth(cell.area_ratio, end, depths.end))

    # Stations without area: at both ends of a pass, so the velocity there is the channel's and not
    # its last cell's, and at the throat and the cylinder's end, where LIQ-9's flux rows are read.
    throat = ChannelCell(0.0, 1.0, FlowBranch.SUBSONIC, 0.0, channels, depths.throat)
    shoulder = WallCell(-(ahead.length - ahead.cylinder_length), ahead.contraction_ratio, 0.0)
    face = WallCell(-ahead.length, ahead.contraction_ratio, 0.0)
    forward = [throat, *map(upstream, (*ahead.converging_cells(nodes), shoulder,
                                       *ahead.cylinder_cells(nodes), face))]
    # cooled end to throat
    nozzle: list[ChannelCell] = []
    if cooled_area_ratio > 1.0:
        assert behind is not None
        split = inlet_area_ratio if half else cooled_area_ratio
        assert split is not None
        near = [downstream(c, channels) for c in behind.cells(1.0, split, nodes)]
        rim = WallCell(behind.position(cooled_area_ratio), cooled_area_ratio, 0.0)
        far = [downstream(c, 2 * channels) for c in behind.cells(split, cooled_area_ratio, nodes)]
        far.append(downstream(rim, 2 * channels if half else channels))
        nozzle = [*reversed(far), *reversed(near)]
        if half:
            entry = downstream(WallCell(behind.position(split), split, 0.0), 2 * channels)
            return (ChannelPass(channels, (entry, *far)),
                    ChannelPass(channels, (*nozzle, *forward)))
    back = (*nozzle, *forward)
    if route is ChannelRoute.FROM_NOZZLE:
        return (ChannelPass(channels, back),)
    if route is ChannelRoute.FROM_INJECTOR:
        return (ChannelPass(channels, tuple(reversed(back))),)
    return (ChannelPass(channels // 2, tuple(reversed(back))), ChannelPass(channels // 2, back))
