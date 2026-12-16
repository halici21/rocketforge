"""Mass and envelope rows of the engine concept (LIQ-11). Qt-free.

The nozzle length from a stated shape, the engine length from it and LIQ-5's
chamber, the envelope diameter from the largest hot-gas diameter and a stated
allowance, and the thrust-to-weight ratio of a stated mass
(``docs/engineering/design/LIQ11_MASS_ENVELOPE.md``). No engine mass is
estimated: which published relation to use, if any, is the owner's decision.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from rocketforge.core.constants import STANDARD_GRAVITY
from rocketforge.engine.concept import (
    ENVELOPE_GATE,
    ENVELOPE_ROWS,
    OWN_GATE,
    ConceptInputs,
    ConceptRecord,
    ConceptRow,
    RowState,
)
from rocketforge.engine.envelope import EnvelopeInputs, NozzleShape
from rocketforge.engineering.chamber_geometry.nozzle_length import (
    bell_nozzle_length,
    conical_nozzle_length,
)

from .engine_power_service import ConceptWarning, Ledger

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis
    from .engine_contour_service import Contour

__all__ = ["ENVELOPE_FIELD_DISPLAY", "ENVELOPE_NOTE_ROWS", "envelope_field_display",
           "envelope_warnings", "mass_rows"]

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
_TABLE = tuple((key, label, unit, False) for key, label, unit in ENVELOPE_ROWS)
MM = 1.0e-3

#: Two stated half-angles of one cone; a smaller difference is rounding.
ANGLE_TOLERANCE = math.radians(1.0e-6)

NO_SHAPE = "nozzle shape not stated"
NO_ALLOWANCE = "radial allowance not stated"
NO_FORWARD = "length ahead of the injector face not stated"
LOSS_NOTE = "a length, not a contour: its divergence loss is not in the ideal Cf but in η_CF"
CONTOUR_NOTE = "of the LIQ-14 contour, throat plane to exit plane"
#: Rows whose notes the page shows at all times.
ENVELOPE_NOTE_ROWS = frozenset({"nozzle_length", "hot_gas_diameter", "envelope_diameter",
                                "thrust_to_weight"})

#: input field -> (page label, display unit, SI per display unit, step). Page order.
ENVELOPE_FIELD_DISPLAY: tuple[tuple[str, str, str, float, float], ...] = (
    ("nozzle_half_angle", "Nozzle half-angle", "°", math.pi / 180.0, 1.0),
    ("bell_fraction", "Bell length, of a 15° cone", "%", 0.01, 5.0),
    ("forward_length", "Ahead of injector face", "mm", MM, 10.0),
    ("radial_allowance", "Radial allowance", "mm", MM, 10.0),
)


def envelope_field_display(shape: NozzleShape | None
                           ) -> tuple[tuple[str, str, str, float, float], ...]:
    """The fields the page shows: the length input of the stated shape only."""
    hidden = {NozzleShape.CONICAL: {"bell_fraction"}, NozzleShape.BELL: {"nozzle_half_angle"},
              None: {"bell_fraction", "nozzle_half_angle"}}[shape]
    return tuple(row for row in ENVELOPE_FIELD_DISPLAY if row[0] not in hidden)


def _mass_row(inputs: ConceptInputs) -> ConceptRow:
    if inputs.engine_mass is None:
        return ConceptRow("engine_mass", "Engine mass", "mass", U, unit="kg", source=OWN_GATE,
                          reason="no mass stated")
    assert inputs.mass_basis is not None         # a mass without it is not recordable (D6)
    return ConceptRow("engine_mass", "Engine mass", "mass", S, value=inputs.engine_mass,
                      unit="kg", source=OWN_GATE, note=inputs.mass_basis.value.replace("_", " "))


def _nozzle_length(basis: "ConceptBasis", envelope: EnvelopeInputs) -> tuple[float | None, str]:
    diameter, ratio = basis.sizing.value("throat_diameter"), basis.sizing.value("area_ratio")
    if envelope.shape is None:
        return None, NO_SHAPE
    if diameter is None or ratio is None:
        return None, "no throat diameter or area ratio from LIQ-4"
    if envelope.shape is NozzleShape.CONICAL:
        if envelope.nozzle_half_angle is None:
            return None, "nozzle half-angle not stated"
        return conical_nozzle_length(diameter / 2.0, ratio, envelope.nozzle_half_angle), ""
    if envelope.bell_fraction is None:
        return None, "bell length not stated"
    return bell_nozzle_length(diameter / 2.0, ratio, envelope.bell_fraction), ""


def _hot_gas_diameter(basis: "ConceptBasis") -> tuple[float | None, str]:
    """The larger of exit and chamber, and which one it is, or why there is none."""
    exit_, chamber = basis.sizing.value("exit_diameter"), basis.geometry.value("chamber_diameter")
    if exit_ is None or chamber is None:
        return None, "no exit diameter from LIQ-4 or no chamber diameter from LIQ-5"
    return max(exit_, chamber), "nozzle exit" if exit_ >= chamber else "chamber"


def mass_rows(basis: "ConceptBasis", inputs: ConceptInputs,
              contour: "Contour | None" = None) -> list[ConceptRow]:
    """The whole "Mass and envelope" group.

    With no LIQ-11 input stated it is LIQ-7's three rows, so a record without
    them keeps its version (§7, R7). With a LIQ-14 contour the lengths are its
    own (``LIQ14_NOZZLE_CONTOUR.md`` §3).
    """
    mass, envelope = _mass_row(inputs), inputs.envelope
    if envelope.empty:
        return [mass,
                ConceptRow("engine_length", "Engine length", "mass", U, unit="m", source=OWN_GATE,
                           reason=f"{NO_SHAPE}; {NO_FORWARD}"),
                ConceptRow("envelope_diameter", "Envelope diameter", "mass", U, unit="m",
                           source=OWN_GATE, reason=NO_ALLOWANCE)]
    ledger = Ledger(_TABLE, "mass", ENVELOPE_GATE)
    if envelope.shape is None:
        ledger.put("nozzle_shape", U, reason="not stated")
        ledger.put("nozzle_half_angle", U, reason=NO_SHAPE)
        ledger.put("bell_fraction", U, reason=NO_SHAPE)
    else:
        conical = envelope.shape is NozzleShape.CONICAL
        ledger.put("nozzle_shape", S, text=envelope.shape.value)
        if conical:
            ledger.stated("nozzle_half_angle", envelope.nozzle_half_angle)
            ledger.put("bell_fraction", NA, reason="conical nozzle")
        else:
            ledger.put("nozzle_half_angle", NA, reason="bell nozzle")
            ledger.stated("bell_fraction", envelope.bell_fraction)

    nozzle, why = _nozzle_length(basis, envelope)
    chamber = basis.geometry.value("injector_to_throat_length")
    chamber_why = "no injector-face-to-throat length from LIQ-5"
    if contour is not None:
        wall = contour.diverging
        # a bell's length is stated, whether or not its wall angles fit it
        if envelope.shape is NozzleShape.CONICAL:
            nozzle, why = (None if wall is None else wall.length), contour.diverging_why
        chamber = None if contour.converging is None else contour.converging.length
        chamber_why = contour.converging_why
    ledger.computed("nozzle_length", nozzle, why, note=LOSS_NOTE if contour is None
                    or contour.diverging is None else CONTOUR_NOTE)
    reasons = [why] if why else []
    if chamber is None:
        reasons.append(chamber_why)
    inner = None if nozzle is None or chamber is None else chamber + nozzle
    ledger.computed("thrust_chamber_length", inner, "; ".join(reasons))
    ledger.stated("forward_length", envelope.forward_length)
    if envelope.forward_length is None:
        reasons.append(NO_FORWARD)
    ledger.computed("engine_length",
                    None if inner is None or envelope.forward_length is None
                    else envelope.forward_length + inner, "; ".join(reasons),
                    note="attachment plane to nozzle exit")

    gas, which = _hot_gas_diameter(basis)
    ledger.computed("hot_gas_diameter", gas, which, note=f"{which}; inside the wall")
    allowance = envelope.radial_allowance
    ledger.stated("radial_allowance", allowance)
    ledger.computed("envelope_diameter",
                    None if gas is None or allowance is None else gas + 2.0 * allowance,
                    which if gas is None else NO_ALLOWANCE,
                    note="at rest, as wide as the stated allowance makes it; no gimbal travel")

    thrust = basis.requirement.thrust
    reasons = ([] if mass.known else ["no mass stated"]) + (
        [] if thrust is not None else ["thrust not stated in LIQ-2"])
    ledger.computed("thrust_to_weight",
                    None if reasons else thrust / (mass.value * STANDARD_GRAVITY),
                    "; ".join(reasons),
                    note=f"target thrust at the design ambient over the stated {mass.note} mass; "
                         "g₀ = 9.80665 m/s²")
    return [mass, *ledger.rows()]


def envelope_warnings(record: ConceptRecord) -> tuple[ConceptWarning, ...]:
    """What the designer should look at. Nothing here stops a record."""
    nozzle, cooled = (record.row("mass.nozzle_half_angle"),
                      record.row("cooling.diverging_half_angle"))
    if (nozzle is None or cooled is None or nozzle.value is None or cooled.value is None
            or abs(nozzle.value - cooled.value) <= ANGLE_TOLERANCE):
        return ()
    return (ConceptWarning("NOZZLE_CONE_DIFFERS_FROM_COOLING",
                           "One nozzle has two cones: the engine length takes a half-angle of "
                           f"{math.degrees(nozzle.value):.4g}° and the cooling estimate "
                           f"{math.degrees(cooled.value):.4g}°."),)
