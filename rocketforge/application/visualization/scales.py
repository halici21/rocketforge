"""Colour scales of the 3D views: round ends, linear-light vertex colours, and the bar beside them. Qt-free."""

from __future__ import annotations

import math
from typing import Any, Final

import numpy as np

__all__ = ["COLD", "HEAT", "SPEED", "USE", "colour_scale", "paint", "round_end"]

SPEED: Final = ((24, 32, 92), (40, 98, 200), (38, 170, 205), (110, 214, 130), (240, 220, 70), (246, 140, 40),
                (205, 40, 30))
HEAT: Final = ((30, 12, 60), (110, 24, 108), (188, 55, 84), (240, 110, 32), (252, 180, 30), (252, 250, 170))
COLD: Final = ((34, 70, 200), (40, 150, 225), (60, 200, 170), (200, 215, 80), (248, 150, 50))
#: How much of what may be used is used: calm until it is nearly all.
USE: Final = ((52, 92, 160), (58, 152, 178), (108, 190, 130), (226, 206, 84), (232, 128, 48), (196, 40, 36))


def paint(value: np.ndarray, low: float, high: float, stops: Any, alpha: float = 1.0) -> np.ndarray:
    """Linear-light RGBA on a scale."""
    s = np.asarray(stops, float) / 255.0
    f = np.clip((np.asarray(value, float) - low) / max(high - low, 1.0e-12), 0.0, 1.0) * (len(s) - 1)
    i = np.minimum(f.astype(int), len(s) - 2)
    c = s[i] + (s[i + 1] - s[i]) * (f - i)[..., None]
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return np.concatenate([c, np.full(c.shape[:-1] + (1,), alpha)], -1)


def round_end(value: float, up: bool) -> float:
    """A round number at or beyond ``value``."""
    if value == 0.0:
        return 0.0
    step = 10.0 ** math.floor(math.log10(abs(value))) / 2.0
    return (math.ceil if up else math.floor)(value / step + (-1e-9 if up else 1e-9)) * step


def colour_scale(label: str, unit: str, low: float, high: float, stops: Any) -> dict[str, Any]:
    """What ``ScaleBar.qml`` draws."""
    return {"label": label, "unit": unit, "low": low, "high": high,
            "stops": ["#%02x%02x%02x" % tuple(s) for s in stops]}
