"""A turbopump at its design point: similarity, suction and the turbine's velocity ratio (LIQ-16).

``similarity`` holds NASA SP-8109's specific speed, head coefficient and
suction specific speed, and SP-8107's turbine velocity ratio; ``vapour``
finds a propellant's vapour pressure from the fluid model's phase. Nothing
here chooses a speed, a stage count or a machine type, and nothing predicts
an efficiency. Design record: ``docs/engineering/design/LIQ16_TURBOPUMP.md``.
"""

from __future__ import annotations

from .similarity import (
    FOOT,
    GALLON_PER_MINUTE,
    RPM,
    SuctionError,
    impeller_diameter,
    net_positive_suction_head,
    pitch_line_velocity,
    specific_speed,
    specific_speed_si,
    speed_at_suction_limit,
    spouting_velocity,
    suction_specific_speed,
    tip_speed,
)
from .vapour import VapourError, vapour_pressure

__all__ = [
    "FOOT",
    "GALLON_PER_MINUTE",
    "RPM",
    "SuctionError",
    "VapourError",
    "impeller_diameter",
    "net_positive_suction_head",
    "pitch_line_velocity",
    "specific_speed",
    "specific_speed_si",
    "speed_at_suction_limit",
    "spouting_velocity",
    "suction_specific_speed",
    "tip_speed",
    "vapour_pressure",
]
