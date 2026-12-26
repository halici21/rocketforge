"""LIQ-7: the engine concept record.

A concept is the Liquid Engine chain read as one engine at its design point.
It keeps one ledger in which every row is Computed, Stated, Unresolved or Not
applicable, with its unit, its source gate and, when it has no value, the
reason. The concept adds no physics: every value already exists in an
upstream record, or the designer states it on the concept page, or it is
Unresolved. The declared exceptions are the specific impulse with stated
corrections, a product of three recorded operands
(``docs/engineering/design/LIQ7_ENGINE_CONCEPT_RECORD.md`` §5.4), the
power balances (``LIQ8_POWER_BALANCE.md``, ``LIQ10_CLOSED_CYCLES.md``), the
regenerative cooling estimate (``LIQ9_REGENERATIVE_COOLING.md``), the engine
length and envelope (``LIQ11_MASS_ENVELOPE.md``), the energy and pressure at the
injector (``LIQ13_ENERGY_CLOSURE.md``), the nozzle contour
(``LIQ14_NOZZLE_CONTOUR.md``), the cooling channel
(``LIQ15_COOLING_CHANNEL.md``) and the turbopump (``LIQ16_TURBOPUMP.md``).

This module holds the shapes: the row, the stated inputs, the cycle table
that needs no upstream value, and the record with its versioned JSON. The
application service resolves the upstream results, checks that they
describe one design point, and builds the rows.

SI units throughout; angles in radians.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final

from .contour import ContourInputs
from .cooling import CoolingInputs
from .cooling_channel import ChannelInputs, ProfilePoint, profile_from_dict, profile_to_dict
from .envelope import EnvelopeInputs
from .power import CYCLE_FIELDS, PowerInputs
from .propulsion_system.records import Upstream, fingerprint
from .requirement import CyclePreference, FeedArchitecture, RequirementFormatError
from .turbopump import TurbopumpInputs

__all__ = [
    "BARTZ_FACTOR_ROW",
    "CHANNEL_GATE",
    "CHANNEL_ROWS",
    "CLOSED_CYCLE_GATE",
    "CLOSED_CYCLE_ROWS",
    "CLOSURE_GATE",
    "CLOSURE_ROWS",
    "CONCEPT_SCHEMA",
    "CONCEPT_SCHEMA_VERSION",
    "CONCEPT_SCHEMA_VERSIONS",
    "CONTOUR_GATE",
    "CONTOUR_ROWS",
    "COOLING_GATE",
    "COOLING_ROWS",
    "CYCLE_ROWS",
    "ENVELOPE_GATE",
    "ENVELOPE_ROWS",
    "ConceptInputs",
    "ConceptRecord",
    "ConceptRow",
    "FeedState",
    "GATES",
    "GROUPS",
    "MassBasis",
    "POWER_GATE",
    "RowState",
    "TURBOPUMP_GATE",
    "TURBOPUMP_ROWS",
    "cycle_state",
    "power_balance_applies",
    "turbine_size_rows",
]

CONCEPT_SCHEMA: Final = "rocketforge.engine-concept"
#: Version 1 is the LIQ-7 record. Version 2 is written only when the record
#: holds power inputs (LIQ-8 §6), so a record without them stays version 1.
#: Version 3 is written only when it holds cooling inputs (LIQ-9 §6),
#: version 4 only when it holds rows of a closed cycle (LIQ-10 §6), version 5
#: only when it holds LIQ-11 rows (LIQ-11 §7), version 6 only when it holds
#: LIQ-13 rows, which every record made since then does (LIQ-13 §6), version 7
#: only when it holds LIQ-14 rows (LIQ-14 §6), version 8 only when it holds
#: a cooling channel or a factor on Bartz's constant (LIQ-15 §7), and version 9
#: only when it holds turbopump inputs (LIQ-16 §7).
CONCEPT_SCHEMA_VERSION: Final = 1
POWER_SCHEMA_VERSION: Final = 2
COOLING_SCHEMA_VERSION: Final = 3
CLOSED_CYCLE_SCHEMA_VERSION: Final = 4
ENVELOPE_SCHEMA_VERSION: Final = 5
CLOSURE_SCHEMA_VERSION: Final = 6
CONTOUR_SCHEMA_VERSION: Final = 7
CHANNEL_SCHEMA_VERSION: Final = 8
TURBOPUMP_SCHEMA_VERSION: Final = 9
CONCEPT_SCHEMA_VERSIONS: Final = (CONCEPT_SCHEMA_VERSION, POWER_SCHEMA_VERSION,
                                  COOLING_SCHEMA_VERSION, CLOSED_CYCLE_SCHEMA_VERSION,
                                  ENVELOPE_SCHEMA_VERSION, CLOSURE_SCHEMA_VERSION,
                                  CONTOUR_SCHEMA_VERSION, CHANNEL_SCHEMA_VERSION,
                                  TURBOPUMP_SCHEMA_VERSION)

#: The gates a concept reads, in chain order. SYS-5 is optional.
GATES: Final = ("LIQ-2", "LIQ-3", "LIQ-4", "LIQ-5", "LIQ-6", "SYS-5")
#: The source of a value stated on the concept page itself.
OWN_GATE: Final = "LIQ-7"
#: The source of a gas-generator power-balance row (LIQ-8).
POWER_GATE: Final = "LIQ-8"
#: The source of a regenerative-cooling row (LIQ-9).
COOLING_GATE: Final = "LIQ-9"
#: The source of a power-balance row of a cycle that dumps nothing (LIQ-10).
CLOSED_CYCLE_GATE: Final = "LIQ-10"
#: The source of a length or envelope row (LIQ-11).
ENVELOPE_GATE: Final = "LIQ-11"
#: The source of a row of the energy and pressure at the injector (LIQ-13).
CLOSURE_GATE: Final = "LIQ-13"
#: The source of a nozzle-contour row (LIQ-14).
CONTOUR_GATE: Final = "LIQ-14"
#: The source of a cooling-channel row (LIQ-15).
CHANNEL_GATE: Final = "LIQ-15"
#: The source of a turbopump row (LIQ-16).
TURBOPUMP_GATE: Final = "LIQ-16"


class RowState(StrEnum):
    COMPUTED = "computed"            # an upstream model produced it
    STATED = "stated"                # a designer stated it, upstream or here
    UNRESOLVED = "unresolved"        # not known; the reason says why. Never zero
    NOT_APPLICABLE = "not_applicable"  # does not exist for this engine; the reason says why


class MassBasis(StrEnum):
    """What a stated engine mass includes (scope D6: the basis is mandatory)."""

    DRY = "dry"
    WET = "wet"
    DRY_WITH_ACCESSORIES = "dry_with_accessories"


class FeedState(StrEnum):
    """The optional SYS-5 feed network, as the concept found it (§3)."""

    NONE = "none"
    STALE = "stale"
    REFUSED = "refused"
    OTHER_POINT = "other_point"      # built on another sizing or injector
    CURRENT = "current"


#: (key, title). The ledger's groups, in page order (§4.1-§4.6; LIQ-13 §6). A
#: record made before LIQ-13 has no ``closure`` rows, one without a LIQ-14
#: input has no ``contour`` rows, one without a channel route no ``channel``
#: rows, and one without a turbopump input no ``turbopump`` rows.
GROUPS: Final[tuple[tuple[str, str], ...]] = (
    ("requirement", "Requirement and choice"),
    ("chamber", "Thrust chamber and nozzle"),
    ("injector", "Injector and feed pressure"),
    ("cycle", "Cycle and power"),
    ("turbopump", "Turbopump"),
    ("contour", "Nozzle contour"),
    ("cooling", "Cooling"),
    ("channel", "Cooling channel"),
    ("closure", "Energy and pressure at the injector"),
    ("mass", "Mass and envelope"),
)
_GROUP_KEYS = frozenset(key for key, _title in GROUPS)
_BRANCHES = ("", "oxidiser", "fuel")

#: (key, label, SI unit, per branch). Filled by LIQ-8 (§4) for a gas generator;
#: also the rows of an engine whose cycle is open or that has none.
CYCLE_ROWS: Final[tuple[tuple[str, str, str, bool], ...]] = (
    ("pump_inlet_pressure", "Pump inlet pressure", "Pa", True),
    ("pump_pressure_rise", "Pump pressure rise", "Pa", True),
    ("pump_head", "Pump head", "m", True),
    ("pump_efficiency", "Pump efficiency", "", True),
    ("pump_flow", "Pump flow", "kg/s", True),
    ("pump_power", "Pump power", "W", True),
    ("mechanical_efficiency", "Mechanical efficiency, turbine to pumps", "", False),
    ("drive_mixture_ratio", "Gas-generator O/F", "", False),
    ("drive_pressure", "Gas-generator pressure", "Pa", False),
    ("turbine_gas_temperature", "Turbine-drive gas temperature", "K", False),
    ("turbine_gas_cp", "Turbine-drive gas cp", "J/(kg·K)", False),
    ("turbine_gas_gamma", "Turbine-drive gas γ", "", False),
    ("turbine_gas_condensed", "Turbine-drive gas, condensed mass fraction", "", False),
    ("turbine_temperature_limit", "Turbine-inlet temperature limit", "K", False),
    ("turbine_efficiency", "Turbine efficiency", "", False),
    ("turbine_pressure_ratio", "Turbine pressure ratio", "", False),
    ("turbine_exit_pressure", "Turbine exit pressure", "Pa", False),
    ("turbine_exit_temperature", "Turbine exit temperature", "K", False),
    ("turbine_power", "Turbine power", "W", False),
    ("turbine_flow", "Turbine-drive flow", "kg/s", False),
    ("turbine_flow_share", "Turbine-drive flow, share of the total", "", False),
    ("engine_flow", "Engine flow, chamber and turbine drive", "kg/s", False),
    ("exhaust_impulse", "Isp of the dumped exhaust", "s", False),
    ("engine_impulse", "Isp with the dumped exhaust (ideal)", "s", False),
    ("dumped_exhaust_penalty", "Isp penalty of dumped turbine exhaust", "s", False),
)
_PUMP_ROWS: Final[tuple[tuple[str, str, str, bool], ...]] = (
    ("pump_inlet_pressure", "Pump inlet pressure", "Pa", True),
    ("pump_discharge_pressure", "Pump discharge pressure", "Pa", True),
    ("pump_pressure_rise", "Pump pressure rise", "Pa", True),
    ("pump_head", "Pump head", "m", True),
    ("pump_efficiency", "Pump efficiency", "", True),
    ("pump_flow", "Pump flow", "kg/s", True),
    ("pump_power", "Pump power", "W", True),
)


def _turbine_rows(branched: bool) -> tuple[tuple[str, str, str, bool], ...]:
    return (
        ("turbine_pressure_ratio", "Turbine pressure ratio", "", branched),
        ("turbine_exit_pressure", "Turbine exit pressure, at the main injector", "Pa", branched),
        ("turbine_exit_temperature", "Turbine exit temperature", "K", branched),
        ("turbine_power", "Turbine power", "W", branched),
        ("turbine_flow", "Turbine flow", "kg/s", branched),
        ("turbine_flow_share", "Turbine flow, share of the engine flow", "", branched),
    )


_NO_DUMP: Final = (
    ("engine_flow", "Engine flow", "kg/s", False),
    ("dumped_exhaust_penalty", "Isp penalty of dumped turbine exhaust", "s", False),
)

#: The rows of the cycles whose turbine exhausts into the chamber (LIQ-10 §4).
CLOSED_CYCLE_ROWS: Final[Mapping[CyclePreference, tuple[tuple[str, str, str, bool], ...]]] = {
    CyclePreference.EXPANDER: (
        *_PUMP_ROWS,
        ("mechanical_efficiency", "Mechanical efficiency, turbine to pumps", "", False),
        ("turbine_inlet_pressure", "Turbine inlet pressure, at the jacket outlet", "Pa", False),
        ("turbine_gas_temperature", "Turbine inlet temperature, at the jacket outlet", "K",
         False),
        ("turbine_temperature_limit", "Turbine-inlet temperature limit", "K", False),
        ("turbine_efficiency", "Turbine efficiency", "", False),
        *_turbine_rows(False),
        ("turbine_bypass", "Coolant that bypasses the turbine", "", False),
        *_NO_DUMP),
    CyclePreference.STAGED_COMBUSTION: (
        *_PUMP_ROWS,
        ("kick_pump_flow", "Kick pump flow, to the preburner", "kg/s", True),
        ("kick_pump_rise", "Kick pump pressure rise", "Pa", True),
        ("kick_pump_power", "Kick pump power", "W", True),
        ("mechanical_efficiency", "Mechanical efficiency, turbine to pumps", "", False),
        ("drive_mixture_ratio", "Preburner O/F", "", False),
        ("preburner_share", "Share of the rich branch through the preburner", "", False),
        ("preburner_drop", "Preburner injector drop / preburner pressure", "", False),
        ("drive_pressure", "Preburner pressure, at the turbine inlet", "Pa", False),
        ("turbine_gas_temperature", "Preburner gas temperature", "K", False),
        ("turbine_gas_cp", "Preburner gas cp", "J/(kg·K)", False),
        ("turbine_gas_gamma", "Preburner gas γ", "", False),
        ("turbine_gas_condensed", "Preburner gas, condensed mass fraction", "", False),
        ("turbine_temperature_limit", "Turbine-inlet temperature limit", "K", False),
        ("turbine_efficiency", "Turbine efficiency", "", False),
        *_turbine_rows(False),
        *_NO_DUMP),
    CyclePreference.FULL_FLOW_STAGED_COMBUSTION: (
        *_PUMP_ROWS,
        ("mechanical_efficiency", "Mechanical efficiency, each turbine to its pump", "", False),
        ("drive_mixture_ratio", "Preburner O/F", "", True),
        ("preburner_drop", "Preburner injector drop / preburner pressure", "", False),
        ("drive_pressure", "Preburner pressure, at the turbine inlet", "Pa", True),
        ("turbine_gas_temperature", "Preburner gas temperature", "K", True),
        ("turbine_gas_cp", "Preburner gas cp", "J/(kg·K)", True),
        ("turbine_gas_gamma", "Preburner gas γ", "", True),
        ("turbine_gas_condensed", "Preburner gas, condensed mass fraction", "", True),
        ("turbine_temperature_limit", "Turbine-inlet temperature limit", "K", False),
        ("turbine_efficiency", "Turbine efficiency", "", True),
        *_turbine_rows(True),
        *_NO_DUMP),
}

#: (key, label, SI unit). Filled by LIQ-14 (LIQ-14 §6).
CONTOUR_ROWS: Final[tuple[tuple[str, str, str], ...]] = (
    ("upstream_radius", "Wall radius ahead of the throat / throat radius", ""),
    ("downstream_radius", "Wall radius behind the throat / throat radius", ""),
    ("initial_angle", "Initial wall angle of the bell", "rad"),
    ("exit_angle", "Exit wall angle of the bell", "rad"),
    ("cylinder_length", "Cylinder length, with the rounded throat", "m"),
    ("injector_to_throat_length", "Injector face to throat, with the rounded throat", "m"),
    ("chamber_wall_area", "Wall area, injector face to throat", "m²"),
    ("nozzle_wall_area", "Wall area, throat to exit", "m²"),
    ("divergence_efficiency", "Divergence efficiency", ""),
    ("other_cf_efficiency", "η_CF left for friction, chemistry and the rest", ""),
    ("lowest_wall_pressure", "Lowest nozzle wall pressure", "Pa"),
    ("exit_wall_pressure", "Wall pressure at the exit", "Pa"),
)

#: (key, label, SI unit). Filled by LIQ-9 (LIQ-9 §4).
COOLING_ROWS: Final[tuple[tuple[str, str, str], ...]] = (
    ("wall_temperature", "Gas-side wall temperature", "K"),
    ("throat_curvature", "Throat curvature radius / throat radius", ""),
    ("gas_viscosity", "Hot-gas viscosity at the chamber", "Pa·s"),
    ("gas_cp", "Hot-gas cp at the chamber", "J/(kg·K)"),
    ("gas_prandtl", "Hot-gas Prandtl number at the chamber", ""),
    ("throat_recovery_temperature", "Adiabatic wall temperature at the throat", "K"),
    ("throat_heat_transfer_coefficient", "Throat heat-transfer coefficient", "W/(m²·K)"),
    ("throat_heat_flux", "Throat heat flux", "W/m²"),
    ("chamber_heat_flux", "Chamber-cylinder heat flux", "W/m²"),
    ("cooled_area_ratio", "Cooled to area ratio", ""),
    ("diverging_half_angle", "Half-angle of the cooled diverging cone", "rad"),
    ("cooled_wall_area", "Cooled wall area", "m²"),
    ("heat_load", "Total heat load", "W"),
    ("coolant", "Coolant", ""),
    ("coolant_share", "Coolant, share of its branch flow", ""),
    ("coolant_flow", "Coolant flow", "kg/s"),
    ("coolant_inlet_temperature", "Coolant inlet temperature", "K"),
    ("coolant_inlet_pressure", "Coolant inlet pressure", "Pa"),
    ("coolant_outlet_pressure", "Coolant outlet pressure", "Pa"),
    ("coolant_cp", "Coolant mean cp", "J/(kg·K)"),
    ("coolant_heat_ceiling", "Most heat the coolant can take", "W"),
    ("coolant_outlet_temperature", "Coolant outlet temperature", "K"),
    ("coolant_temperature_rise", "Coolant temperature rise", "K"),
    ("coolant_temperature_limit", "Coolant outlet temperature limit", "K"),
)
#: After the Prandtl number, and only in a record that states it (LIQ-15 §3.1).
BARTZ_FACTOR_ROW: Final = ("bartz_factor", "Factor on Bartz's constant", "")

#: (key, label, SI unit). Filled by LIQ-15 (LIQ-15 §6).
CHANNEL_ROWS: Final[tuple[tuple[str, str, str], ...]] = (
    ("route", "Coolant route", ""),
    ("inlet_area_ratio", "Coolant enters at area ratio", ""),
    ("channels", "Channels around the throat", ""),
    ("rib", "Rib thickness", "m"),
    ("chamber_depth", "Channel depth at the chamber", "m"),
    ("throat_depth", "Channel depth at the throat", "m"),
    ("end_depth", "Channel depth at the cooled end", "m"),
    ("throat_width", "Channel width at the throat", "m"),
    ("wall_thickness", "Hot-wall thickness", "m"),
    ("wall_conductivity", "Wall conductivity", "W/(m·K)"),
    ("roughness", "Channel roughness", "m"),
    ("coolant_density", "Coolant mean density", "kg/m³"),
    ("coolant_viscosity", "Coolant mean viscosity", "Pa·s"),
    ("coolant_conductivity", "Coolant mean conductivity", "W/(m·K)"),
    ("highest_gas_wall", "Highest wall temperature, gas side", "K"),
    ("wall_limit", "Gas-side wall temperature limit", "K"),
    ("highest_coolant_wall", "Highest wall temperature, coolant side", "K"),
    ("throat_gas_wall", "Wall temperature at the throat, gas side", "K"),
    ("throat_coolant_wall", "Wall temperature at the throat, coolant side", "K"),
    ("throat_coefficient", "Coolant-side coefficient at the throat", "W/(m²·K)"),
    ("pressure_loss", "Pressure loss of the channel", "Pa"),
    ("stated_loss", "Cooling-jacket loss in LIQ-6, for comparison", "Pa"),
    ("highest_velocity", "Highest coolant velocity", "m/s"),
    ("highest_mach", "Coolant Mach number there", ""),
    ("lowest_reynolds", "Lowest coolant Reynolds number", ""),
)

#: (key, label, SI unit, per branch). Filled by LIQ-16 (LIQ-16 §6), for each pump.
TURBOPUMP_ROWS: Final[tuple[tuple[str, str, str, bool], ...]] = (
    ("pump_speed", "Pump shaft speed", "rad/s", True),
    ("pump_stages", "Pump stages", "", True),
    ("pump_inlet_temperature", "Pump inlet temperature", "K", True),
    ("inlet_density", "Density at the pump inlet", "kg/m³", True),
    ("vapour_pressure", "Vapour pressure at the pump inlet", "Pa", True),
    ("suction_head", "NPSH available", "m", True),
    ("volume_flow", "Volume flow at the pump inlet", "m³/s", True),
    ("isentropic_head", "Pump head of the real propellant, isentropic", "m", True),
    ("head_ratio", "Real-propellant head / power-balance head", "", True),
    ("discharge_temperature", "Pump discharge temperature", "K", True),
    ("stage_head", "Head per stage", "m", True),
    ("specific_speed", "Specific speed per stage (rpm, gpm, ft)", "", True),
    ("specific_speed_si", "Specific speed per stage, without units", "", True),
    ("head_coefficient", "Head coefficient", "", True),
    ("tip_speed", "Impeller tip speed", "m/s", True),
    ("impeller_diameter", "Impeller tip diameter", "m", True),
    ("suction_specific_speed", "Suction specific speed (rpm, gpm, ft)", "", True),
    ("suction_limit", "Suction specific speed limit (rpm, gpm, ft)", "", True),
    ("speed_limit", "Highest speed within the suction limit", "rad/s", True),
    ("pump_torque", "Pump torque", "N·m", True),
    ("gear_ratio", "Turbine speed / pump speed", "", True),
)


def turbine_size_rows(branched: bool) -> tuple[tuple[str, str, str, bool], ...]:
    """The turbine's LIQ-16 rows; per branch in the full-flow cycle, which has one turbine a branch."""
    return (
        ("turbine_speed", "Turbine speed", "rad/s", branched),
        ("turbine_diameter", "Turbine mean diameter", "m", branched),
        ("pitch_line_velocity", "Turbine pitch-line velocity", "m/s", branched),
        ("spouting_velocity", "Turbine isentropic spouting velocity", "m/s", branched),
        ("velocity_ratio", "Turbine velocity ratio U/C₀", "", branched),
        ("turbine_torque", "Turbine torque", "N·m", branched),
    )


#: (key, label, SI unit, per branch). Filled by LIQ-13 (LIQ-13 §6).
CLOSURE_ROWS: Final[tuple[tuple[str, str, str, bool], ...]] = (
    ("stored_vapour_pressure", "Vapour pressure of the propellant as stored", "Pa", True),
    ("stored_density", "Density of the propellant as stored", "kg/m³", True),
    ("jacket_heat_returned", "Heat the coolant brings to the injector", "W", False),
    ("shaft_power_retained", "Shaft work left in the chamber propellants", "W", False),
    ("enthalpy_gain", "Enthalpy gain, storage to injector", "J/kg", False),
    ("injection_temperature", "Temperature at the injector", "K", True),
    ("injection_density", "Density at the injector", "kg/m³", True),
    ("injection_area", "Orifice area at that density", "m²", True),
    ("combustion_pressure_ratio", "Nozzle total pressure / injector-face pressure", "", False),
    ("injector_face_pressure", "Injector-face pressure", "Pa", False),
    ("stored_cstar", "c*, propellants as stored", "m/s", False),
    ("stored_impulse_equilibrium", "Isp, as stored, equilibrium expansion", "s", False),
    ("stored_impulse_frozen", "Isp, as stored, frozen expansion", "s", False),
    ("injected_temperature", "Chamber temperature, propellants as injected", "K", False),
    ("injected_cstar", "c*, propellants as injected", "m/s", False),
    ("injected_impulse", "Isp, as injected, equilibrium expansion", "s", False),
)

#: (key, label, SI unit). The LIQ-11 rows, after the stated engine mass (§4).
ENVELOPE_ROWS: Final[tuple[tuple[str, str, str], ...]] = (
    ("nozzle_shape", "Nozzle shape", ""),
    ("nozzle_half_angle", "Nozzle half-angle", "rad"),
    ("bell_fraction", "Bell length / 15° cone length", ""),
    ("nozzle_length", "Nozzle length, throat to exit", "m"),
    ("thrust_chamber_length", "Injector face to nozzle exit", "m"),
    ("forward_length", "Length ahead of the injector face", "m"),
    ("engine_length", "Engine length", "m"),
    ("hot_gas_diameter", "Largest hot-gas diameter", "m"),
    ("radial_allowance", "Radial allowance", "m"),
    ("envelope_diameter", "Envelope diameter", "m"),
    ("thrust_to_weight", "Thrust to weight", ""),
)

FEED_OPEN: Final = "feed architecture open in LIQ-2"
CYCLE_OPEN: Final = "cycle open in LIQ-2"
NO_BALANCE: Final = "power balance not computed"
PRESSURE_FED: Final = "pressure-fed engine: no pump, turbine or power cycle"
EXHAUST_TO_CHAMBER: Final = "the turbine exhaust enters the main chamber, so none is dumped"


def power_balance_applies(feed: FeedArchitecture, cycle: CyclePreference | None) -> bool:
    """Whether this engine's cycle has a power balance: LIQ-8 or LIQ-10."""
    return feed is FeedArchitecture.PUMP_FED and cycle in CYCLE_FIELDS


def cycle_state(feed: FeedArchitecture, cycle: CyclePreference | None) -> tuple[RowState, str]:
    """The state and reason of every cycle row that no model fills (§4.4).

    The rows of a pump-fed engine with a stated cycle come from LIQ-8 or
    LIQ-10; this never says a row is Computed.
    """
    if feed is FeedArchitecture.PRESSURE_FED:
        return RowState.NOT_APPLICABLE, PRESSURE_FED
    if feed is FeedArchitecture.AUTO:
        return RowState.UNRESOLVED, FEED_OPEN
    if cycle is None or cycle is CyclePreference.AUTO:
        return RowState.UNRESOLVED, CYCLE_OPEN
    return RowState.UNRESOLVED, NO_BALANCE


@dataclass(frozen=True, slots=True)
class ConceptRow:
    """One ledger row.

    ``value`` is a number in ``unit`` (SI); ``text`` is a value that is a word
    (a pair, an architecture, a flow regime) and is used when ``value`` is
    not. A Computed or Stated row has one of them; an Unresolved or Not
    applicable row has neither, and says why in ``reason``. ``note`` names the
    value's own source inside its gate ("catalogue", "fluid model").
    """

    key: str
    label: str
    group: str
    state: RowState
    value: float | None = None
    text: str = ""
    unit: str = ""
    source: str = ""
    branch: str = ""
    reason: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        if self.group not in _GROUP_KEYS:
            raise ValueError(f"{self.key}: unknown group {self.group!r}")
        if self.branch not in _BRANCHES:
            raise ValueError(f"{self.key}: unknown branch {self.branch!r}")
        if self.source not in (*GATES, OWN_GATE, POWER_GATE, COOLING_GATE, CLOSED_CYCLE_GATE,
                               ENVELOPE_GATE, CLOSURE_GATE, CONTOUR_GATE, CHANNEL_GATE,
                               TURBOPUMP_GATE):
            raise ValueError(f"{self.key}: unknown source gate {self.source!r}")
        if self.value is not None and not math.isfinite(self.value):
            raise ValueError(f"{self.key}: a value is finite")
        if self.state in (RowState.COMPUTED, RowState.STATED):
            if self.value is None and not self.text:
                raise ValueError(f"{self.key}: a {self.state.value} row has a value")
        else:
            if self.value is not None or self.text:
                raise ValueError(f"{self.key}: a {self.state.value} row has no value")
            if not self.reason.strip():
                raise ValueError(f"{self.key}: a {self.state.value} row says why")

    @property
    def id(self) -> str:
        return f"{self.group}.{self.key}" + (f".{self.branch}" if self.branch else "")

    @property
    def known(self) -> bool:
        return self.state in (RowState.COMPUTED, RowState.STATED)

    def to_dict(self) -> dict[str, Any]:
        return {"key": self.key, "label": self.label, "group": self.group,
                "state": self.state.value, "value": self.value, "text": self.text,
                "unit": self.unit, "source": self.source, "branch": self.branch,
                "reason": self.reason, "note": self.note}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ConceptRow":
        value = payload.get("value")
        return cls(key=str(payload["key"]), label=str(payload["label"]),
                   group=str(payload["group"]), state=RowState(payload["state"]),
                   value=None if value is None else float(value),
                   text=str(payload.get("text", "")), unit=str(payload.get("unit", "")),
                   source=str(payload.get("source", "")), branch=str(payload.get("branch", "")),
                   reason=str(payload.get("reason", "")), note=str(payload.get("note", "")))


@dataclass(frozen=True, slots=True)
class ConceptInputs:
    """What the concept page itself states (§4.6, §5.2; LIQ-8 §2.2; LIQ-9 §2.2; LIQ-11 §2; LIQ-14 §2;
    LIQ-15 §2; LIQ-16 §2).

    No defaults.
    """

    engine_mass: float | None = None            # kg
    mass_basis: MassBasis | None = None
    eta_cstar: float | None = None              # c*_real / c*_ideal
    eta_cf: float | None = None                 # CF_real / CF_ideal
    power: PowerInputs = PowerInputs()          # LIQ-8 and LIQ-10, a pump-fed engine
    cooling: CoolingInputs = CoolingInputs()    # LIQ-9, any engine
    envelope: EnvelopeInputs = EnvelopeInputs() # LIQ-11, any engine
    contour: ContourInputs = ContourInputs()    # LIQ-14, any engine
    channel: ChannelInputs = ChannelInputs()    # LIQ-15, any engine
    turbopump: TurbopumpInputs = TurbopumpInputs()  # LIQ-16, a pump-fed engine with a modelled cycle

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that cannot be recorded."""
        out: list[tuple[str, str, str]] = []
        if self.engine_mass is not None:
            if not (math.isfinite(self.engine_mass) and self.engine_mass > 0.0):
                out.append(("ENGINE_MASS_INVALID", "engine_mass",
                            "The engine mass must be finite and above zero."))
            elif self.mass_basis is None:
                out.append(("MASS_BASIS_UNRESOLVED", "mass_basis",
                            "State what the engine mass includes: dry, wet, or dry with "
                            "accessories. A mass without its basis is not recorded."))
        for name, code, label in (("eta_cstar", "ETA_CSTAR_INVALID", "η_c*"),
                                  ("eta_cf", "ETA_CF_INVALID", "η_CF")):
            value = getattr(self, name)
            if value is not None and not (math.isfinite(value) and 0.0 < value <= 1.0):
                out.append((code, name, f"{label} must be above 0 and at most 1."))
        return (tuple(out) + self.power.issues() + self.cooling.issues()
                + self.envelope.issues() + self.contour.issues() + self.channel.issues()
                + self.turbopump.issues())

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "engine_mass_kg": self.engine_mass,
            "mass_basis": None if self.mass_basis is None else self.mass_basis.value,
            "eta_cstar": self.eta_cstar, "eta_cf": self.eta_cf}
        if not self.power.empty:
            out["power"] = self.power.to_dict()
        if not self.cooling.empty:
            out["cooling"] = self.cooling.to_dict()
        if not self.envelope.empty:
            out["envelope"] = self.envelope.to_dict()
        if not self.contour.empty:
            out["contour"] = self.contour.to_dict()
        if not self.channel.empty:
            out["channel"] = self.channel.to_dict()
        if not self.turbopump.empty:
            out["turbopump"] = self.turbopump.to_dict()
        return out

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ConceptInputs":
        def number(key: str) -> float | None:
            value = payload.get(key)
            return None if value is None else float(value)

        basis = payload.get("mass_basis")
        return cls(engine_mass=number("engine_mass_kg"),
                   mass_basis=None if basis is None else MassBasis(basis),
                   eta_cstar=number("eta_cstar"), eta_cf=number("eta_cf"),
                   power=PowerInputs.from_dict(payload.get("power") or {}),
                   cooling=CoolingInputs.from_dict(payload.get("cooling") or {}),
                   envelope=EnvelopeInputs.from_dict(payload.get("envelope") or {}),
                   contour=ContourInputs.from_dict(payload.get("contour") or {}),
                   channel=ChannelInputs.from_dict(payload.get("channel") or {}),
                   turbopump=TurbopumpInputs.from_dict(payload.get("turbopump") or {}))

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.to_dict())


@dataclass(frozen=True, slots=True)
class ConceptRecord:
    """One recorded engine concept.

    ``upstream`` holds the identity of every result read, in gate order: LIQ-2
    (the requirement snapshot the trade answered), LIQ-3 to LIQ-6, and SYS-5
    only when it was current and consistent. ``feed_state`` and
    ``feed_reason`` say what became of SYS-5 otherwise. ``operands`` are the
    three factors of the corrected specific impulse, when it was computed.
    ``profile`` is the cooling channel station by station (LIQ-15 §6), when it
    was solved.
    """

    upstream: tuple[Upstream, ...]
    feed_state: FeedState
    inputs: ConceptInputs
    rows: tuple[ConceptRow, ...]
    feed_reason: str = ""
    operands: Mapping[str, float] = field(default_factory=dict)
    provenance: Mapping[str, str] = field(default_factory=dict)
    profile: tuple[ProfilePoint, ...] = ()

    def __post_init__(self) -> None:
        gates = [u.gate for u in self.upstream]
        required = list(GATES[:-1])
        if gates[:5] != required or gates[5:] not in ([], ["SYS-5"]):
            raise ValueError(f"the upstream identities are {gates}, not {required} [+ SYS-5]")
        if (self.feed_state is FeedState.CURRENT) != (gates[5:] == ["SYS-5"]):
            raise ValueError("SYS-5 is recorded exactly when it was current")
        if self.feed_state is not FeedState.CURRENT and not self.feed_reason.strip():
            raise ValueError("a SYS-5 network that was not used says why")
        ids = [row.id for row in self.rows]
        if len(ids) != len(set(ids)):
            raise ValueError("every ledger row is recorded once")
        if self.profile and self.inputs.channel.empty:
            raise ValueError("a channel profile belongs to a channel")
        for value in self.operands.values():
            if not math.isfinite(value):
                raise ValueError("an operand is finite")

    def upstream_of(self, gate: str) -> Upstream | None:
        return next((u for u in self.upstream if u.gate == gate), None)

    def row(self, row_id: str) -> ConceptRow | None:
        return next((r for r in self.rows if r.id == row_id), None)

    def rows_of(self, group: str) -> tuple[ConceptRow, ...]:
        return tuple(r for r in self.rows if r.group == group)

    @property
    def open_count(self) -> int:
        """Rows that are Unresolved. A concept is expected to have some (§7.4, L6)."""
        return sum(1 for r in self.rows if r.state is RowState.UNRESOLVED)

    def _body(self) -> dict[str, Any]:
        body = {"upstream": [u.to_dict() for u in self.upstream],
                "feed": {"state": self.feed_state.value, "reason": self.feed_reason},
                "inputs": self.inputs.to_dict(),
                "rows": [r.to_dict() for r in self.rows],
                "operands": dict(self.operands),
                "provenance": dict(self.provenance)}
        if self.profile:
            body["channel_profile"] = profile_to_dict(self.profile)
        return body

    @property
    def fingerprint(self) -> str:
        return fingerprint(self._body())

    @property
    def schema_version(self) -> int:
        if not self.inputs.turbopump.empty:
            return TURBOPUMP_SCHEMA_VERSION
        if not self.inputs.channel.empty or self.inputs.cooling.bartz_factor is not None:
            return CHANNEL_SCHEMA_VERSION
        if not self.inputs.contour.empty:
            return CONTOUR_SCHEMA_VERSION
        if any(row.source == CLOSURE_GATE for row in self.rows):
            return CLOSURE_SCHEMA_VERSION
        if not self.inputs.envelope.empty:
            return ENVELOPE_SCHEMA_VERSION
        if any(row.source == CLOSED_CYCLE_GATE for row in self.rows):
            return CLOSED_CYCLE_SCHEMA_VERSION
        if not self.inputs.cooling.empty:
            return COOLING_SCHEMA_VERSION
        return CONCEPT_SCHEMA_VERSION if self.inputs.power.empty else POWER_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {"schema": CONCEPT_SCHEMA, "version": self.schema_version,
                "fingerprint": self.fingerprint, **self._body()}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ConceptRecord":
        if payload.get("schema") != CONCEPT_SCHEMA:
            raise RequirementFormatError(f"not an engine concept record: {payload.get('schema')!r}")
        if payload.get("version") not in CONCEPT_SCHEMA_VERSIONS:
            raise RequirementFormatError(
                f"engine concept record version {payload.get('version')!r} is not supported")
        try:
            feed = payload["feed"]
            record = cls(
                upstream=tuple(Upstream.from_dict(u) for u in payload["upstream"]),
                feed_state=FeedState(feed["state"]), feed_reason=str(feed.get("reason", "")),
                inputs=ConceptInputs.from_dict(payload["inputs"]),
                rows=tuple(ConceptRow.from_dict(r) for r in payload["rows"]),
                operands={str(k): float(v) for k, v in dict(payload.get("operands", {})).items()},
                provenance={str(k): str(v)
                            for k, v in dict(payload.get("provenance", {})).items()},
                profile=(profile_from_dict(payload["channel_profile"])
                         if "channel_profile" in payload else ()))
        except (KeyError, TypeError, ValueError) as error:
            raise RequirementFormatError(f"malformed engine concept record: {error}") from error
        if payload["version"] != record.schema_version:
            raise RequirementFormatError(
                f"malformed engine concept record: its content is version "
                f"{record.schema_version}, not {payload['version']}")
        if payload.get("fingerprint") != record.fingerprint:
            raise RequirementFormatError("the engine concept record does not match its fingerprint")
        return record

    @classmethod
    def from_json(cls, text: str) -> "ConceptRecord":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as error:
            raise RequirementFormatError(f"not JSON: {error}") from error
        if not isinstance(payload, dict):
            raise RequirementFormatError("an engine concept record is a JSON object")
        return cls.from_dict(payload)
