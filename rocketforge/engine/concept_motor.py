"""A vehicle motor from an engine concept record (AER-6d).

The LIQ-7 engine concept record crosses to the vehicle side as its JSON text
(schema ``rocketforge.engine-concept``). :func:`read_concept`
loads it with LIQ-7's own :class:`ConceptRecord` (schema, version,
fingerprint and every row checked there), then reads the rows the motor
needs by id; a row that is not Computed or Stated refuses, carrying the
record's own reason. :func:`concept_motor` builds a constant-thrust
motor at the concept's design point (M3, M4). A gas-generator engine also
burns its turbine-drive flow, so that flow counts in the propellant mass when
the record knows it (LIQ-8 §7). A closed cycle's turbine flow is already part of
the chamber flow and is not counted again (LIQ-10 §7). Nothing has a fallback.

Design record: ``docs/engineering/design/AER6D_CONCEPT_MOTOR.md``.
Pure, Qt-free, SI.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

from rocketforge.engineering.vehicle import Motor

from .concept import (
    CLOSED_CYCLE_GATE,
    CONCEPT_SCHEMA,
    CONCEPT_SCHEMA_VERSION,
    ConceptRecord,
    RowState,
)
from .requirement import RequirementFormatError

__all__ = [
    "CONCEPT_SCHEMA",
    "CONCEPT_SCHEMA_VERSION",
    "MOTOR_ROWS",
    "ConceptCarried",
    "ConceptMotor",
    "ConceptMotorError",
    "ThrustBasis",
    "concept_motor",
    "read_concept",
    "read_concept_json",
]

#: The rows a motor needs (M2): (row id, what it is used for).
MOTOR_ROWS = (
    ("requirement.target_thrust", "design thrust"),
    ("requirement.burn_time", "burn time"),
    ("requirement.design_ambient_pressure", "reference pressure of the pressure term"),
    ("chamber.mass_flow", "propellant mass flow"),
    ("chamber.exit_diameter", "nozzle exit diameter"),
)
_KNOWN = (RowState.COMPUTED, RowState.STATED)


class ConceptMotorError(ValueError):
    """A refusal: ``code`` is CONCEPT_FILE_INVALID, CONCEPT_ROW_UNRESOLVED or
    CONCEPT_BASIS_UNAVAILABLE; ``row`` names the row, when one is at fault."""

    def __init__(self, code: str, message: str, row: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.row = row


class ThrustBasis(Enum):
    """Which thrust the motor gives at the design ambient (M3)."""

    IDEAL = "ideal"
    CORRECTED = "corrected"


@dataclass(frozen=True, slots=True)
class ConceptCarried:
    """What the vehicle side reads from one record, in SI."""

    fingerprint: str
    pair: str
    thrust: float                    # F_d at the design ambient, N
    burn_time: float                 # s
    design_ambient: float            # p_d, Pa
    mass_flow: float                 # kg/s, through the chamber
    drive_flow: float | None         # kg/s, dumped turbine drive; None: none, or not known
    drive_flow_reason: str           # why it is missing from an engine that has one
    closed_cycle: bool               # the turbine flow is inside mass_flow (LIQ-10)
    exit_diameter: float             # m
    exit_pressure: float | None      # Pa, for the over-expansion warning only
    isp_ideal: float | None          # s
    isp_corrected: float | None      # s, when both factors were stated
    corrected_reason: str            # why the corrected Isp is not known
    engine_mass: float | None        # kg, shown only (M4)
    upstream: tuple[tuple[str, str, str], ...]   # (gate, fingerprint, status)


def _invalid(message: str) -> ConceptMotorError:
    return ConceptMotorError("CONCEPT_FILE_INVALID", message)


def read_concept(payload: Mapping[str, Any]) -> ConceptCarried:
    """The motor's rows from a record payload, or a refusal (M1, M2)."""
    if not isinstance(payload, Mapping):
        raise _invalid("An engine concept record is a JSON object.")
    try:
        record = ConceptRecord.from_dict(payload)
    except RequirementFormatError as error:
        text = str(error)
        raise _invalid(text[:1].upper() + text[1:] + ".") from error

    def known(row_id: str):
        row = record.row(row_id)
        return row if row is not None and row.state in _KNOWN else None

    def number(row_id: str) -> float | None:
        row = known(row_id)
        if row is None or row.value is None:
            return None
        return row.value if math.isfinite(row.value) else None

    def required(row_id: str, use: str) -> float:
        value = number(row_id)
        if value is None:
            row = record.row(row_id)
            why = "the record has no such row" if row is None else (
                row.reason or f"it is {row.state.value}")
            raise ConceptMotorError("CONCEPT_ROW_UNRESOLVED",
                                    f"The concept does not give the {use} "
                                    f"({row_id}): {why}.", row_id)
        return value

    values = {row_id: required(row_id, use) for row_id, use in MOTOR_ROWS}
    for row_id, _ in MOTOR_ROWS:
        if values[row_id] <= 0.0 and row_id != "requirement.design_ambient_pressure":
            raise ConceptMotorError("CONCEPT_ROW_UNRESOLVED",
                                    f"The concept's {row_id} is not positive.", row_id)
    if values["requirement.design_ambient_pressure"] < 0.0:
        raise ConceptMotorError("CONCEPT_ROW_UNRESOLVED",
                                "The concept's design ambient pressure is negative.",
                                "requirement.design_ambient_pressure")
    pair = known("requirement.propellant_pair")
    corrected = record.row("chamber.corrected_specific_impulse")
    corrected_value = number("chamber.corrected_specific_impulse")
    reason = "" if corrected_value is not None else (
        "the record has no corrected Isp row" if corrected is None
        else corrected.reason or "the corrected Isp is not known")
    # Turbine drive (LIQ-8): Not applicable means the engine has none; a row that
    # is Unresolved, or a pump-fed record without one, means it is missing.
    drive, drive_value = record.row("cycle.turbine_flow"), number("cycle.turbine_flow")
    drive_reason = ""
    closed = any(row.source == CLOSED_CYCLE_GATE for row in record.rows_of("cycle"))
    if closed:
        drive_value = None
    elif drive is None:
        drive_reason = "the record has no turbine-drive flow row"
    elif drive_value is None and drive.state is not RowState.NOT_APPLICABLE:
        drive_reason = drive.reason or f"it is {drive.state.value}"
    return ConceptCarried(
        fingerprint=record.fingerprint,
        pair="" if pair is None else pair.text,
        thrust=values["requirement.target_thrust"],
        burn_time=values["requirement.burn_time"],
        design_ambient=values["requirement.design_ambient_pressure"],
        mass_flow=values["chamber.mass_flow"],
        drive_flow=drive_value,
        drive_flow_reason=drive_reason,
        closed_cycle=closed,
        exit_diameter=values["chamber.exit_diameter"],
        exit_pressure=number("chamber.exit_pressure"),
        isp_ideal=number("chamber.specific_impulse"),
        isp_corrected=corrected_value,
        corrected_reason=reason,
        engine_mass=number("mass.engine_mass"),
        upstream=tuple((u.gate, u.fingerprint, u.status) for u in record.upstream))


def read_concept_json(text: str) -> ConceptCarried:
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, TypeError) as error:
        raise _invalid(f"Not JSON: {error}") from error
    return read_concept(payload)


@dataclass(frozen=True, slots=True)
class ConceptMotor:
    """The motor and the pressure term made from one record (M3-M5)."""

    motor: Motor
    basis: ThrustBasis
    thrust: float                    # F at the design ambient, N
    propellant_mass: float           # kg
    exit_diameter: float             # m
    exit_area: float                 # m²
    reference_pressure: float        # Pa
    carried: ConceptCarried


def concept_motor(carried: ConceptCarried, basis: ThrustBasis,
                  vehicle_motor: Motor | None) -> ConceptMotor:
    """A constant-thrust motor at the design point, placed where the vehicle's
    own motor keeps its propellant (M4). Refuses what the record does not give."""
    if vehicle_motor is None:
        raise ConceptMotorError("CONCEPT_NO_PROPELLANT_PLACE",
                                "The vehicle states no motor, so there is no propellant "
                                "position to put the concept's propellant at.")
    if basis is ThrustBasis.IDEAL:
        thrust = carried.thrust
    else:
        if carried.isp_corrected is None or carried.isp_ideal is None:
            raise ConceptMotorError("CONCEPT_BASIS_UNAVAILABLE",
                                    "The corrected basis needs the corrected Isp: "
                                    f"{carried.corrected_reason or 'the ideal Isp is not known'}.",
                                    "chamber.corrected_specific_impulse")
        thrust = carried.thrust * carried.isp_corrected / carried.isp_ideal
    propellant = (carried.mass_flow + (carried.drive_flow or 0.0)) * carried.burn_time
    inertia = None
    if vehicle_motor.propellant_pitch_inertia is not None and vehicle_motor.propellant_mass > 0:
        inertia = (vehicle_motor.propellant_pitch_inertia
                   * propellant / vehicle_motor.propellant_mass)
    label = f"Engine concept {carried.fingerprint[:10]}" + (
        f" · {carried.pair}" if carried.pair else "")
    motor = Motor(label, ((0.0, thrust), (carried.burn_time, thrust)), propellant,
                  vehicle_motor.propellant_x_cg, inertia)
    return ConceptMotor(motor=motor, basis=basis, thrust=thrust, propellant_mass=propellant,
                        exit_diameter=carried.exit_diameter,
                        exit_area=math.pi * carried.exit_diameter ** 2 / 4.0,
                        reference_pressure=carried.design_ambient, carried=carried)
