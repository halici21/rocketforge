"""LIQ-11: what the concept page states for the engine's length and envelope.

Nothing has a default (``docs/engineering/design/LIQ11_MASS_ENVELOPE.md`` §2).
A missing input leaves the ledger rows that need it Unresolved; a value
outside its domain cannot be recorded. SI, angles in radians.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields
from enum import StrEnum
from typing import Any, Final

__all__ = ["ENVELOPE_FIELDS", "SHAPE_FIELDS", "EnvelopeInputs", "NozzleShape"]


class NozzleShape(StrEnum):
    CONICAL = "conical"
    BELL = "bell"


#: (field, name in messages, domain, domain in words). Page order.
ENVELOPE_FIELDS: Final = (
    ("nozzle_half_angle", "nozzle half-angle", lambda v: 0.0 < v < math.pi / 2.0,
     "between 0 and 90 degrees"),
    ("bell_fraction", "bell length", lambda v: v > 0.0, "above zero"),
    ("forward_length", "length ahead of the injector face", lambda v: v >= 0.0, "zero or above"),
    ("radial_allowance", "radial allowance", lambda v: v >= 0.0, "zero or above"),
)

#: The length input of each shape. The other one does not apply to it.
SHAPE_FIELDS: Final[Mapping[NozzleShape, str]] = {
    NozzleShape.CONICAL: "nozzle_half_angle", NozzleShape.BELL: "bell_fraction"}


@dataclass(frozen=True, slots=True)
class EnvelopeInputs:
    """SI: m, rad. ``None`` is "not stated"."""

    shape: NozzleShape | None = None
    nozzle_half_angle: float | None = None       # conical, from the axis
    bell_fraction: float | None = None           # bell, of the 15 degree reference cone
    forward_length: float | None = None          # injector face to the attachment plane
    radial_allowance: float | None = None        # outside the largest hot-gas diameter

    @property
    def empty(self) -> bool:
        return all(getattr(self, f.name) is None for f in fields(self))

    def used(self) -> "EnvelopeInputs":
        """Only what the stated shape uses."""
        own = None if self.shape is None else SHAPE_FIELDS[self.shape]
        return EnvelopeInputs(**{f.name: getattr(self, f.name) for f in fields(self)
                                 if f.name not in SHAPE_FIELDS.values() or f.name == own})

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that cannot be recorded."""
        out = []
        for key, name, accepts, words in ENVELOPE_FIELDS:
            value = getattr(self, key)
            if value is not None and not (math.isfinite(value) and accepts(value)):
                out.append(("ENVELOPE_INPUT_INVALID", key, f"The {name} must be {words}."))
        return tuple(out)

    def to_dict(self) -> dict[str, Any]:
        """Only what is stated, so an empty set writes nothing."""
        out = {f.name: getattr(self, f.name) for f in fields(self)
               if getattr(self, f.name) is not None}
        if self.shape is not None:
            out["shape"] = self.shape.value
        return out

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "EnvelopeInputs":
        unknown = set(payload) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"unknown envelope inputs {sorted(unknown)}")
        return cls(**{str(k): NozzleShape(v) if k == "shape" else float(v)
                      for k, v in payload.items()})
