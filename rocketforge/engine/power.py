"""LIQ-8: what the concept page states for a gas-generator engine's power balance.

Nothing has a default (``docs/engineering/design/LIQ8_POWER_BALANCE.md`` §2.2).
A missing input leaves the ledger rows that need it Unresolved; a value
outside its domain cannot be recorded. SI.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any, Final

__all__ = ["GAS_FIELDS", "POWER_FIELDS", "PowerInputs"]


def _above_zero(v: float) -> bool:
    return v > 0.0


def _efficiency(v: float) -> bool:
    return 0.0 < v <= 1.0


#: (field, name in messages, domain, domain in words). Page order.
POWER_FIELDS: Final = (
    ("oxidiser_inlet_pressure", "oxidiser pump inlet pressure", _above_zero, "above zero"),
    ("fuel_inlet_pressure", "fuel pump inlet pressure", _above_zero, "above zero"),
    ("oxidiser_pump_efficiency", "oxidiser pump efficiency", _efficiency, "above 0 and at most 1"),
    ("fuel_pump_efficiency", "fuel pump efficiency", _efficiency, "above 0 and at most 1"),
    ("mechanical_efficiency", "mechanical efficiency", _efficiency, "above 0 and at most 1"),
    ("turbine_efficiency", "turbine efficiency", _efficiency, "above 0 and at most 1"),
    ("turbine_pressure_ratio", "turbine pressure ratio", lambda v: v > 1.0, "above 1"),
    ("drive_mixture_ratio", "gas-generator O/F", _above_zero, "above zero"),
    ("drive_pressure", "gas-generator pressure", _above_zero, "above zero"),
    ("temperature_limit", "turbine-inlet temperature limit", _above_zero, "above zero"),
    ("exhaust_impulse", "exhaust specific impulse", lambda v: v >= 0.0, "zero or above"),
    ("gas_temperature", "stated drive-gas temperature", _above_zero, "above zero"),
    ("gas_cp", "stated drive-gas cp", _above_zero, "above zero"),
    ("gas_gamma", "stated drive-gas γ", lambda v: v > 1.0, "above 1"),
)
#: The stated gas comes as a set, or not at all (§9 P10).
GAS_FIELDS: Final = ("gas_temperature", "gas_cp", "gas_gamma")
_NAMES: Final = {key: name for key, name, _test, _words in POWER_FIELDS}


@dataclass(frozen=True, slots=True)
class PowerInputs:
    """SI: Pa, K, J/(kg K), s. ``None`` is "not stated"."""

    oxidiser_inlet_pressure: float | None = None
    fuel_inlet_pressure: float | None = None
    oxidiser_pump_efficiency: float | None = None
    fuel_pump_efficiency: float | None = None
    mechanical_efficiency: float | None = None
    turbine_efficiency: float | None = None
    turbine_pressure_ratio: float | None = None
    drive_mixture_ratio: float | None = None
    drive_pressure: float | None = None
    temperature_limit: float | None = None
    exhaust_impulse: float | None = None
    gas_temperature: float | None = None
    gas_cp: float | None = None
    gas_gamma: float | None = None

    @property
    def empty(self) -> bool:
        return all(getattr(self, f.name) is None for f in fields(self))

    @property
    def gas_stated(self) -> bool:
        return all(getattr(self, key) is not None for key in GAS_FIELDS)

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that cannot be recorded."""
        out = []
        for key, name, accepts, words in POWER_FIELDS:
            value = getattr(self, key)
            if value is not None and not (math.isfinite(value) and accepts(value)):
                out.append(("POWER_INPUT_INVALID", key, f"The {name} must be {words}."))
        stated = [key for key in GAS_FIELDS if getattr(self, key) is not None]
        if stated and len(stated) < len(GAS_FIELDS):
            missing = " and ".join(_NAMES[k] for k in GAS_FIELDS if k not in stated)
            out.append(("DRIVE_GAS_INCOMPLETE", GAS_FIELDS[0],
                        "State the drive gas as T, cp and γ together, or leave all three "
                        f"empty to take it from NASA CEA. Missing: {missing}."))
        return tuple(out)

    def to_dict(self) -> dict[str, float]:
        """Only what is stated, so an empty set writes nothing."""
        return {f.name: getattr(self, f.name) for f in fields(self)
                if getattr(self, f.name) is not None}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "PowerInputs":
        known = {f.name for f in fields(cls)}
        unknown = set(payload) - known
        if unknown:
            raise ValueError(f"unknown power inputs {sorted(unknown)}")
        return cls(**{str(k): float(v) for k, v in payload.items()})
