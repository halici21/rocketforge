"""LIQ-15: what the concept page states for the cooling channel, and its profile.

Nothing has a default (``docs/engineering/design/LIQ15_COOLING_CHANNEL.md`` §2).
The route switches the channel on: without one nothing here applies and LIQ-9
keeps its stated wall temperature. A missing input leaves the ledger rows that
need it Unresolved; a value outside its domain cannot be recorded. SI.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from typing import Any, Final, NamedTuple

from rocketforge.engineering.heat_transfer import ChannelRoute

__all__ = ["CHANNEL_FIELDS", "COOLANT_PROPERTY_FIELDS", "ChannelInputs", "ChannelRoute",
           "ProfilePoint", "profile_from_dict", "profile_to_dict"]


def _above_zero(v: float) -> bool:
    return v > 0.0


#: (field, name in messages, domain, domain in words). Page order.
CHANNEL_FIELDS: Final = (
    ("inlet_area_ratio", "area ratio where the coolant enters", lambda v: v > 1.0, "above 1"),
    ("channels", "number of channels around the throat", lambda v: v >= 1.0 and v == int(v),
     "a whole number, 1 or above"),
    ("rib", "rib thickness", _above_zero, "above zero"),
    ("chamber_depth", "channel depth at the chamber", _above_zero, "above zero"),
    ("throat_depth", "channel depth at the throat", _above_zero, "above zero"),
    ("end_depth", "channel depth at the cooled end", _above_zero, "above zero"),
    ("wall_thickness", "hot-wall thickness", _above_zero, "above zero"),
    ("wall_conductivity", "wall conductivity", _above_zero, "above zero"),
    ("roughness", "channel roughness", lambda v: v >= 0.0, "zero or above"),
    ("wall_limit", "gas-side wall temperature limit", _above_zero, "above zero"),
    ("coolant_density", "stated coolant density", _above_zero, "above zero"),
    ("coolant_viscosity", "stated coolant viscosity", _above_zero, "above zero"),
    ("coolant_conductivity", "stated coolant conductivity", _above_zero, "above zero"),
)

#: They belong to a coolant with a stated cp; a fluid model has its own.
COOLANT_PROPERTY_FIELDS: Final = ("coolant_density", "coolant_viscosity", "coolant_conductivity")


@dataclass(frozen=True, slots=True)
class ChannelInputs:
    """SI: m, K, W/(m K), kg/m^3, Pa s. ``None`` is "not stated"."""

    route: ChannelRoute | None = None
    inlet_area_ratio: float | None = None        # A/At, one and a half passes
    channels: float | None = None                # a whole number, around the throat
    rib: float | None = None
    chamber_depth: float | None = None
    throat_depth: float | None = None
    end_depth: float | None = None
    wall_thickness: float | None = None
    wall_conductivity: float | None = None
    roughness: float | None = None               # absolute; 0 is smooth
    wall_limit: float | None = None
    coolant_density: float | None = None
    coolant_viscosity: float | None = None
    coolant_conductivity: float | None = None

    @property
    def empty(self) -> bool:
        return all(getattr(self, f.name) is None for f in fields(self))

    def used(self, *, stated_coolant: bool, cooled_area_ratio: float | None) -> "ChannelInputs":
        """Only what this route, this coolant and this cooled wall use."""
        if self.route is None:
            return ChannelInputs()
        out = self
        if self.route is not ChannelRoute.PASS_AND_A_HALF:
            out = replace(out, inlet_area_ratio=None)
        if cooled_area_ratio == 1.0:
            out = replace(out, end_depth=None)
        if not stated_coolant:
            out = replace(out, **dict.fromkeys(COOLANT_PROPERTY_FIELDS))
        return out

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that cannot be recorded."""
        out = []
        for key, name, accepts, words in CHANNEL_FIELDS:
            value = getattr(self, key)
            if value is not None and not (math.isfinite(value) and accepts(value)):
                out.append(("CHANNEL_INPUT_INVALID", key, f"The {name} must be {words}."))
        return tuple(out)

    def to_dict(self) -> dict[str, Any]:
        """Only what is stated, so an empty set writes nothing."""
        return {f.name: (getattr(self, f.name).value if f.name == "route"
                         else getattr(self, f.name))
                for f in fields(self) if getattr(self, f.name) is not None}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ChannelInputs":
        unknown = set(payload) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"unknown channel inputs {sorted(unknown)}")
        return cls(**{str(k): ChannelRoute(v) if k == "route" else float(v)
                      for k, v in payload.items()})


class ProfilePoint(NamedTuple):
    """One station of the recorded channel, in the order the coolant passes it."""

    passage: int                     # 1 is the first pass
    x: float                         # m from the throat plane, negative ahead of it
    area_ratio: float
    heat_flux: float                 # W/m^2
    gas_wall: float                  # K
    coolant_wall: float              # K
    coolant_temperature: float       # K
    pressure: float                  # Pa, static


def profile_to_dict(profile: tuple[ProfilePoint, ...]) -> dict[str, Any]:
    return {"columns": list(ProfilePoint._fields), "stations": [list(p) for p in profile]}


def profile_from_dict(payload: Mapping[str, Any]) -> tuple[ProfilePoint, ...]:
    if tuple(payload["columns"]) != ProfilePoint._fields:
        raise ValueError(f"unknown channel-profile columns {payload['columns']}")
    out = []
    for passage, *numbers in payload["stations"]:
        values = [float(v) for v in numbers]
        if not all(math.isfinite(v) for v in values):
            raise ValueError("a channel profile is finite")
        out.append(ProfilePoint(int(passage), *values))
    return tuple(out)
