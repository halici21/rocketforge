"""LIQ-9: what the concept page states for regenerative cooling.

Nothing has a default (``docs/engineering/design/LIQ9_REGENERATIVE_COOLING.md``
§2.2). A missing input leaves the ledger rows that need it Unresolved; a value
outside its domain cannot be recorded. SI, angles in radians.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any, Final

__all__ = ["COOLANTS", "COOLING_FIELDS", "CoolingInputs"]

#: The branch whose propellant cools the wall.
COOLANTS: Final = ("fuel", "oxidiser")


def _above_zero(v: float) -> bool:
    return v > 0.0


#: (field, name in messages, domain, domain in words). Page order.
COOLING_FIELDS: Final = (
    ("wall_temperature", "gas-side wall temperature", _above_zero, "above zero"),
    ("throat_curvature", "throat curvature radius over throat radius", _above_zero, "above zero"),
    ("cooled_area_ratio", "area ratio where the cooled wall ends", lambda v: v >= 1.0,
     "1 or above"),
    ("diverging_half_angle", "half-angle of the cooled diverging cone",
     lambda v: 0.0 < v < math.pi / 2.0, "between 0 and 90 degrees"),
    ("coolant_share", "coolant share of its branch flow", lambda v: 0.0 < v <= 1.0,
     "above 0 and at most 1"),
    ("inlet_temperature", "coolant inlet temperature", _above_zero, "above zero"),
    ("inlet_pressure", "coolant inlet pressure", _above_zero, "above zero"),
    ("temperature_limit", "coolant outlet temperature limit", _above_zero, "above zero"),
    ("coolant_cp", "stated coolant cp", _above_zero, "above zero"),
    ("bartz_factor", "factor on Bartz's constant", _above_zero, "above zero"),
)


@dataclass(frozen=True, slots=True)
class CoolingInputs:
    """SI: K, Pa, J/(kg K), rad. ``None`` is "not stated"."""

    wall_temperature: float | None = None
    throat_curvature: float | None = None        # rc/Rt
    cooled_area_ratio: float | None = None       # A/At, 1 is the throat
    diverging_half_angle: float | None = None
    coolant: str | None = None                   # one of COOLANTS
    coolant_share: float | None = None           # of the LIQ-4 branch flow
    inlet_temperature: float | None = None
    inlet_pressure: float | None = None
    temperature_limit: float | None = None
    coolant_cp: float | None = None              # replaces the fluid model
    bartz_factor: float | None = None            # LIQ-15 §3.1; None is the constant as printed

    def __post_init__(self) -> None:
        if self.coolant is not None and self.coolant not in COOLANTS:
            raise ValueError(f"unknown coolant branch {self.coolant!r}")

    @property
    def empty(self) -> bool:
        return all(getattr(self, f.name) is None for f in fields(self))

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that cannot be recorded."""
        out = []
        for key, name, accepts, words in COOLING_FIELDS:
            value = getattr(self, key)
            if value is not None and not (math.isfinite(value) and accepts(value)):
                out.append(("COOLING_INPUT_INVALID", key, f"The {name} must be {words}."))
        return tuple(out)

    def to_dict(self) -> dict[str, Any]:
        """Only what is stated, so an empty set writes nothing."""
        return {f.name: getattr(self, f.name) for f in fields(self)
                if getattr(self, f.name) is not None}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "CoolingInputs":
        unknown = set(payload) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"unknown cooling inputs {sorted(unknown)}")
        return cls(**{str(k): str(v) if k == "coolant" else float(v)
                      for k, v in payload.items()})
