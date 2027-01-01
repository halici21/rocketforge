"""LIQ-14: the nozzle contour as concept ledger rows. Qt-free.

``build_contour`` makes one gas-side wall from LIQ-4's throat and area ratio,
LIQ-5's chamber, LIQ-11's nozzle shape and the stated LIQ-14 inputs. The cooling
estimate takes its heat over that wall and the envelope its lengths.
``contour_rows`` gives the **Nozzle contour** rows, with the divergence
efficiency from a two-dimensional flow along the wall. Each row stands on its
own; nothing has a fallback.

The efficiency is shown and never multiplied into anything: LIQ-4's sizing and
the stated η_CF stay as they are
(``docs/engineering/design/LIQ14_NOZZLE_CONTOUR.md`` §5.3).

It runs only from the page's Record action, through
``engine_concept_service.record_concept``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from rocketforge.engine.concept import (
    CONTOUR_GATE,
    CONTOUR_ROWS,
    ConceptInputs,
    ConceptRecord,
    ConceptRow,
    RowState,
)
from rocketforge.engine.envelope import NozzleShape
from rocketforge.engineering.nozzle_contour import (
    AxisymmetricFlow,
    ContourError,
    ConvergingWall,
    DivergingWall,
    FlowError,
    bell_wall,
    conical_wall,
    converging_wall,
    march_nozzle,
)
from rocketforge.engineering.nozzle_contour.axisymmetric import CELLS
from rocketforge.physics.compressible import PerfectGas

from .engine_power_service import ConceptWarning, Ledger

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis

__all__ = ["CONTOUR_FIELD_DISPLAY", "CONTOUR_NOTE_ROWS", "Contour", "build_contour",
           "contour_field_display", "contour_rows", "contour_warnings", "nozzle_flow"]

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
_TABLE = tuple((key, label, unit, False) for key, label, unit in CONTOUR_ROWS)

NO_SHAPE = "nozzle shape not stated"
NO_UPSTREAM = "wall radius ahead of the throat not stated"
#: A refusal is a sentence. One row says it and the others point there.
NO_CHAMBER_WALL = "no such wall ahead of the throat; the contour's cylinder-length row says why"
NO_NOZZLE_WALL = "no such nozzle wall; the contour's nozzle wall-area row says why"
#: NASA SP-8120 p. 10: no effect on the aerodynamic efficiency between these R_u/R_t.
EFFICIENCY_RADII = (0.6, 1.5)
#: The wall pressure's resolution on the solver's grid (§7).
PRESSURE_RISE = 0.01
#: A wall pressure on half the cells may differ by this much; beyond it the row is Unresolved. Unflagged
#: pressures of 100 cones drawn afterwards were within 0.8 % of a grid twice as fine (``V4_NUMERICS.md``).
PRESSURE_AGREEMENT = 0.005
#: Two statements of one radius; a smaller difference is rounding.
RADIUS_TOLERANCE = 1.0e-9

#: Rows whose notes the page shows at all times.
CONTOUR_NOTE_ROWS = frozenset({"divergence_efficiency", "other_cf_efficiency",
                               "lowest_wall_pressure"})

#: input field -> (page label, display unit, SI per display unit, step). Page order.
CONTOUR_FIELD_DISPLAY: tuple[tuple[str, str, str, float, float], ...] = (
    ("upstream_radius", "Throat R<sub>u</sub>/R<sub>t</sub>, ahead", "", 1.0, 0.1),
    ("downstream_radius", "Throat R<sub>d</sub>/R<sub>t</sub>, behind", "", 1.0, 0.1),
    ("initial_angle", "Initial wall angle", "°", math.pi / 180.0, 1.0),
    ("exit_angle", "Exit wall angle", "°", math.pi / 180.0, 1.0),
)


def contour_field_display(shape: NozzleShape | None
                          ) -> tuple[tuple[str, str, str, float, float], ...]:
    """The fields the page shows: the wall angles for a bell only."""
    return CONTOUR_FIELD_DISPLAY if shape is NozzleShape.BELL else CONTOUR_FIELD_DISPLAY[:2]


@dataclass(frozen=True, slots=True)
class Contour:
    """One wall in its two halves. A half that is not there says why.

    ``converging_refusal`` and ``diverging_refusal`` are the geometry's own words
    when the stated numbers have no wall.
    """

    converging: ConvergingWall | None
    diverging: DivergingWall | None
    converging_why: str = ""
    diverging_why: str = ""
    converging_refusal: str = ""
    diverging_refusal: str = ""


def _converging(basis: "ConceptBasis", inputs: ConceptInputs
                ) -> tuple[ConvergingWall | None, str, str]:
    """The wall, or why there is none and the geometry's own refusal."""
    radius = inputs.contour.upstream_radius
    if radius is None:
        return None, NO_UPSTREAM, ""
    throat, geometry = basis.sizing.value("throat_diameter"), basis.geometry
    volume, ratio, angle = (geometry.value(key) for key in (
        "chamber_volume", "contraction_ratio", "converging_half_angle"))
    if None in (throat, volume, ratio, angle):
        return None, "no throat diameter from LIQ-4 or no chamber from LIQ-5", ""
    try:
        return converging_wall(throat / 2.0, volume, ratio, angle, radius), "", ""
    except ContourError as error:
        return None, NO_CHAMBER_WALL, str(error)


def _diverging(basis: "ConceptBasis", inputs: ConceptInputs
               ) -> tuple[DivergingWall | None, str, str]:
    contour, envelope = inputs.contour, inputs.envelope
    if envelope.shape is None:
        return None, NO_SHAPE, ""
    bell = envelope.shape is NozzleShape.BELL
    needed = [("wall radius behind the throat", contour.downstream_radius)]
    needed += ([("bell length", envelope.bell_fraction),
                ("initial wall angle", contour.initial_angle),
                ("exit wall angle", contour.exit_angle)] if bell else
               [("nozzle half-angle", envelope.nozzle_half_angle)])
    missing = [f"{name} not stated" for name, value in needed if value is None]
    throat, ratio = basis.sizing.value("throat_diameter"), basis.sizing.value("area_ratio")
    if throat is None or ratio is None:
        missing.append("no throat diameter or area ratio from LIQ-4")
    if missing:
        return None, "; ".join(missing), ""
    try:
        if bell:
            return bell_wall(throat / 2.0, ratio, envelope.bell_fraction,
                             contour.downstream_radius, contour.initial_angle,
                             contour.exit_angle), "", ""
        return conical_wall(throat / 2.0, ratio, envelope.nozzle_half_angle,
                            contour.downstream_radius), "", ""
    except ContourError as error:
        return None, NO_NOZZLE_WALL, str(error)


def build_contour(basis: "ConceptBasis", inputs: ConceptInputs) -> Contour | None:
    """The wall of this concept; ``None`` when no LIQ-14 input is stated."""
    if inputs.contour.empty:
        return None
    (ahead, ahead_why, ahead_refusal) = _converging(basis, inputs)
    (behind, behind_why, behind_refusal) = _diverging(basis, inputs)
    return Contour(ahead, behind, ahead_why, behind_why, ahead_refusal, behind_refusal)


@lru_cache(maxsize=16)
def nozzle_flow(gamma: float, wall: DivergingWall, cells: int = CELLS) -> AxisymmetricFlow:
    """The two-dimensional flow along this wall, in throat radii. Raises ``FlowError``."""
    scale = wall.throat_radius
    return march_nozzle(PerfectGas(gamma), lambda x: wall.radius(x * scale) / scale,
                        lambda x: wall.slope(x * scale), wall.length / scale, cells=cells)


def _flow(basis: "ConceptBasis", wall: DivergingWall) -> tuple[AxisymmetricFlow | None, str]:
    """The flow at LIQ-4's γ, in throat radii."""
    gamma = basis.candidate.metrics.get(f"gamma_{basis.sizing.definition.point.gamma_basis}")
    if gamma is None:
        return None, "no γ from LIQ-3"
    try:
        return nozzle_flow(gamma, wall), ""
    except FlowError as error:
        return None, str(error)


def _unresolved(fine: float, coarse: float, place: str) -> str:
    """Why a wall pressure is not given, or nothing where the two grids agree. Pressures in Pa."""
    if abs(coarse / fine - 1.0) <= PRESSURE_AGREEMENT:
        return ""
    return (f"not resolved: a weak shock meets the wall {place}, and the pressure there follows the grid "
            f"({coarse / 1.0e5:.3g} bar on {CELLS // 2} cells, {fine / 1.0e5:.3g} bar on {CELLS})")


def _efficiency_note(basis: "ConceptBasis", inputs: ConceptInputs, flow: AxisymmetricFlow) -> str:
    point = basis.sizing.definition.point
    gamma = basis.candidate.metrics[f"gamma_{point.gamma_basis}"]
    note = (f"two-dimensional flow without friction at γ {gamma:.4f}, over the ideal Cf of LIQ-4; "
            f"{flow.efficiency:.4f} in vacuum")
    if inputs.envelope.shape is NozzleShape.CONICAL:
        assert inputs.envelope.nozzle_half_angle is not None
        source = 0.5 * (1.0 + math.cos(inputs.envelope.nozzle_half_angle))
        note += f"; a point source gives (1 + cos α)/2 = {source:.4f} for the momentum alone"
    radius = inputs.contour.upstream_radius
    if radius is not None and not EFFICIENCY_RADII[0] <= radius <= EFFICIENCY_RADII[1]:
        note += ("; the wall radius ahead of the throat is outside 0.6 to 1.5, where NASA SP-8120 "
                 "found that it has no effect")
    return note + "; not used in any other row"


def contour_rows(basis: "ConceptBasis", inputs: ConceptInputs,
                 contour: Contour | None) -> list[ConceptRow]:
    """The "Nozzle contour" group, or nothing without a LIQ-14 input."""
    if contour is None:
        return []
    ledger = Ledger(_TABLE, "contour", CONTOUR_GATE)
    stated, shape = inputs.contour, inputs.envelope.shape
    ledger.stated("upstream_radius", stated.upstream_radius)
    ledger.stated("downstream_radius", stated.downstream_radius)
    for key in ("initial_angle", "exit_angle"):
        if shape is NozzleShape.BELL:
            ledger.stated(key, getattr(stated, key))
        elif shape is None:
            ledger.put(key, U, reason=NO_SHAPE)
        else:
            ledger.put(key, NA, reason="conical nozzle")

    ahead, why = contour.converging, contour.converging_why
    ledger.computed("cylinder_length", None if ahead is None else ahead.cylinder_length,
                    contour.converging_refusal or why,
                    note="the chamber keeps the volume of LIQ-5, so the arc shortens the cylinder")
    ledger.computed("injector_to_throat_length", None if ahead is None else ahead.length, why)
    ledger.computed("chamber_wall_area", None if ahead is None else ahead.wall_area, why,
                    note="without the injector face")

    behind, why = contour.diverging, contour.diverging_why
    ledger.computed("nozzle_wall_area", None if behind is None else behind.wall_area(),
                    contour.diverging_refusal or why)
    flow = None
    if behind is not None:
        flow, why = _flow(basis, behind)
    ideal = basis.sizing.value("thrust_coefficient")
    efficiency = None if flow is None or ideal is None else 1.0 - flow.loss / ideal
    ledger.computed("divergence_efficiency", efficiency, why or "no ideal Cf from LIQ-4",
                    note="" if flow is None else _efficiency_note(basis, inputs, flow))
    missing = ["η_CF not stated"] if inputs.eta_cf is None else []
    if efficiency is None:
        missing.append(why or "no ideal Cf from LIQ-4")
    ledger.computed("other_cf_efficiency", None if missing else inputs.eta_cf / efficiency,
                    "; ".join(missing), note="stated η_CF over the divergence efficiency")
    pressure = basis.sizing.definition.point.chamber_pressure
    if flow is None or behind is None:
        ledger.computed("lowest_wall_pressure", None, why)
        ledger.computed("exit_wall_pressure", None, why)
        return ledger.rows()
    half = nozzle_flow(basis.candidate.metrics[f"gamma_{basis.sizing.definition.point.gamma_basis}"],
                       behind, CELLS // 2)
    for key, fine, coarse, place, note in (
            ("lowest_wall_pressure", flow.lowest_wall_pressure[0], half.lowest_wall_pressure[0],
             "where it is lowest", f"at A/At {flow.lowest_wall_pressure[1]:.4g}"),
            ("exit_wall_pressure", flow.exit_wall_pressure, half.exit_wall_pressure, "near the lip",
             "at the lip; the exit pressure of LIQ-4 is a mean over the exit")):
        open_ = _unresolved(fine * pressure, coarse * pressure, place)
        ledger.computed(key, None if open_ else fine * pressure, open_, note=note)
    return ledger.rows()


def contour_warnings(record: ConceptRecord) -> tuple[ConceptWarning, ...]:
    """What the designer should look at. Nothing here stops a record."""
    def value(row_id: str) -> float | None:
        row = record.row(row_id)
        return row.value if row is not None and row.known else None

    out = []
    efficiency, stated = value("contour.divergence_efficiency"), value("chamber.eta_cf")
    if efficiency is not None and stated is not None and stated > efficiency:
        out.append(ConceptWarning("ETA_CF_ABOVE_DIVERGENCE",
                                  f"The stated η_CF ({stated:.4g}) is above the divergence "
                                  f"efficiency of this contour ({efficiency:.4f}), so it leaves "
                                  "nothing for friction and chemistry."))
    lowest, exit_ = value("contour.lowest_wall_pressure"), value("contour.exit_wall_pressure")
    if lowest is not None and exit_ is not None and exit_ > (1.0 + PRESSURE_RISE) * lowest:
        out.append(ConceptWarning("WALL_PRESSURE_RISES",
                                  f"The wall pressure rises by {100.0 * (exit_ / lowest - 1.0):.3g} % "
                                  "between its lowest point and the exit. NASA SP-8120 (p. 68) asks "
                                  "for a smaller initial wall angle or a larger exit angle."))
    ahead, behind, cooled = (value("contour.upstream_radius"), value("contour.downstream_radius"),
                             value("cooling.throat_curvature"))
    if ahead is not None and behind is not None and cooled is not None:
        low, high = sorted((ahead, behind))
        if not low * (1.0 - RADIUS_TOLERANCE) <= cooled <= high * (1.0 + RADIUS_TOLERANCE):
            out.append(ConceptWarning("THROAT_RADIUS_DIFFERS_FROM_COOLING",
                                      f"The cooling estimate takes a throat curvature of {cooled:.4g} "
                                      "throat radii. The contour's two wall radii there are "
                                      f"{ahead:.4g} and {behind:.4g}."))
    return tuple(out)
