"""LIQ-16: what the concept page states for the turbopump.

Nothing has a default (``docs/engineering/design/LIQ16_TURBOPUMP.md`` §2).
The inputs apply to a pump-fed engine whose cycle has a power balance; the
oxidiser-side turbine is the full-flow cycle's only. A missing input leaves
the ledger rows that need it Unresolved; a value outside its domain cannot be
recorded. SI: rad/s, K, m.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from typing import Any, Final

from .requirement import CyclePreference

__all__ = ["OXIDISER_TURBINE_FIELDS", "TURBOPUMP_FIELDS", "TurbopumpInputs"]


def _above_zero(v: float) -> bool:
    return v > 0.0


def _whole(v: float) -> bool:
    return v >= 1.0 and v == int(v)


_PUMP: Final = (
    ("speed", "shaft speed", _above_zero, "above zero"),
    ("stages", "number of stages", _whole, "a whole number, 1 or above"),
    ("head_coefficient", "head coefficient", _above_zero, "above zero"),
    ("inlet_temperature", "pump inlet temperature", _above_zero, "above zero"),
    ("suction_limit", "suction specific speed limit", _above_zero, "above zero"),
)
#: (field, name in messages, domain, domain in words). Page order.
TURBOPUMP_FIELDS: Final = (
    *((f"{branch}_{key}", f"{branch} pump {name}", test, words)
      for branch in ("oxidiser", "fuel") for key, name, test, words in _PUMP),
    ("turbine_speed", "turbine speed", _above_zero, "above zero"),
    ("turbine_diameter", "turbine mean diameter", _above_zero, "above zero"),
    ("oxidiser_turbine_speed", "oxidiser-side turbine speed", _above_zero, "above zero"),
    ("oxidiser_turbine_diameter", "oxidiser-side turbine mean diameter", _above_zero, "above zero"),
)
#: The full-flow cycle's second turbine.
OXIDISER_TURBINE_FIELDS: Final = ("oxidiser_turbine_speed", "oxidiser_turbine_diameter")


@dataclass(frozen=True, slots=True)
class TurbopumpInputs:
    """SI: rad/s, K, m. ``None`` is "not stated". The suction limit is in rpm, gpm and ft."""

    oxidiser_speed: float | None = None
    oxidiser_stages: float | None = None
    oxidiser_head_coefficient: float | None = None
    oxidiser_inlet_temperature: float | None = None
    oxidiser_suction_limit: float | None = None
    fuel_speed: float | None = None
    fuel_stages: float | None = None
    fuel_head_coefficient: float | None = None
    fuel_inlet_temperature: float | None = None
    fuel_suction_limit: float | None = None
    turbine_speed: float | None = None
    turbine_diameter: float | None = None
    oxidiser_turbine_speed: float | None = None
    oxidiser_turbine_diameter: float | None = None

    @property
    def empty(self) -> bool:
        return all(getattr(self, f.name) is None for f in fields(self))

    def used_by(self, cycle: CyclePreference | None) -> "TurbopumpInputs":
        """Nothing without a modelled cycle; the second turbine only in the full-flow cycle."""
        if cycle is None:
            return TurbopumpInputs()
        if cycle is CyclePreference.FULL_FLOW_STAGED_COMBUSTION:
            return self
        return replace(self, **dict.fromkeys(OXIDISER_TURBINE_FIELDS))

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that cannot be recorded."""
        out = []
        for key, name, accepts, words in TURBOPUMP_FIELDS:
            value = getattr(self, key)
            if value is not None and not (math.isfinite(value) and accepts(value)):
                out.append(("TURBOPUMP_INPUT_INVALID", key, f"The {name} must be {words}."))
        return tuple(out)

    def to_dict(self) -> dict[str, float]:
        """Only what is stated, so an empty set writes nothing."""
        return {f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) is not None}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "TurbopumpInputs":
        unknown = set(payload) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"unknown turbopump inputs {sorted(unknown)}")
        return cls(**{str(k): float(v) for k, v in payload.items()})
