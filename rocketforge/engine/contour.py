"""LIQ-14: what the concept page states for the nozzle contour.

Nothing has a default (``docs/engineering/design/LIQ14_NOZZLE_CONTOUR.md`` §2).
A missing input leaves the ledger rows that need it Unresolved; a value
outside its domain cannot be recorded. The nozzle shape, the cone's half-angle
and the bell's length are LIQ-11's inputs. Radii in throat radii, angles in
radians.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any, Final

from .envelope import NozzleShape

__all__ = ["BELL_FIELDS", "CONTOUR_FIELDS", "ContourInputs"]

#: (field, name in messages, domain, domain in words). Page order.
CONTOUR_FIELDS: Final = (
    ("upstream_radius", "wall radius ahead of the throat", lambda v: v >= 0.0, "zero or above"),
    ("downstream_radius", "wall radius behind the throat", lambda v: v >= 0.0, "zero or above"),
    ("initial_angle", "initial wall angle", lambda v: 0.0 < v < math.pi / 2.0,
     "between 0 and 90 degrees"),
    ("exit_angle", "exit wall angle", lambda v: 0.0 <= v < math.pi / 2.0,
     "0 degrees or above and below 90"),
)

#: A cone has one angle, LIQ-11's. These two belong to a bell.
BELL_FIELDS: Final = frozenset({"initial_angle", "exit_angle"})


@dataclass(frozen=True, slots=True)
class ContourInputs:
    """``None`` is "not stated"."""

    upstream_radius: float | None = None         # Ru/Rt; 0 is a sharp edge
    downstream_radius: float | None = None       # Rd/Rt; 0 is a sharp edge
    initial_angle: float | None = None           # bell, where the arc ends
    exit_angle: float | None = None              # bell

    @property
    def empty(self) -> bool:
        return all(getattr(self, f.name) is None for f in fields(self))

    def used(self, shape: NozzleShape | None) -> "ContourInputs":
        """Only what a nozzle of this shape uses."""
        return ContourInputs(**{f.name: getattr(self, f.name) for f in fields(self)
                                if shape is NozzleShape.BELL or f.name not in BELL_FIELDS})

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that cannot be recorded."""
        out = []
        for key, name, accepts, words in CONTOUR_FIELDS:
            value = getattr(self, key)
            if value is not None and not (math.isfinite(value) and accepts(value)):
                out.append(("CONTOUR_INPUT_INVALID", key, f"The {name} must be {words}."))
        return tuple(out)

    def to_dict(self) -> dict[str, Any]:
        """Only what is stated, so an empty set writes nothing."""
        return {f.name: getattr(self, f.name) for f in fields(self)
                if getattr(self, f.name) is not None}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ContourInputs":
        unknown = set(payload) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"unknown contour inputs {sorted(unknown)}")
        return cls(**{str(k): float(v) for k, v in payload.items()})
