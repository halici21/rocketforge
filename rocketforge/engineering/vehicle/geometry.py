"""The vehicle (AER-1): an axisymmetric body with fin sets, masses and a motor.

Positions are measured aft from the nose tip (x = 0), in metres. The body is
a nose cone followed by sections in order; each section's fore diameter must
equal the previous aft diameter. Fin sets are trapezoidal and their roots
lie on one constant-diameter tube. Nothing is defaulted: every number here
is stated by the designer, and an input out of its domain is refused, never
clamped (see ``validate``).

Pure, Qt-free, SI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from rocketforge.core.result import Diagnostic, Severity
from rocketforge.physics.aerodynamics import NoseShape, nose_profile_points, nose_radius

__all__ = [
    "NoseCone",
    "BodyTube",
    "Transition",
    "FinSet",
    "MassItem",
    "Motor",
    "Vehicle",
    "PlacedSection",
    "layout",
    "validate",
    "body_radius_at",
    "body_outline",
    "fin_outline",
    "fin_root_section",
]


@dataclass(frozen=True, slots=True)
class NoseCone:
    shape: NoseShape
    length: float
    diameter: float              # base diameter; the reference diameter
    parameter: float = 0.0       # n (power), K' (parabolic), C (Haack); unused otherwise


@dataclass(frozen=True, slots=True)
class BodyTube:
    length: float
    diameter: float
    label: str = "Body tube"


@dataclass(frozen=True, slots=True)
class Transition:
    """A conical shoulder (aft wider) or boattail (aft narrower)."""

    length: float
    diameter_fore: float
    diameter_aft: float
    label: str = "Transition"


@dataclass(frozen=True, slots=True)
class FinSet:
    """``count`` equally spaced trapezoidal fins.

    ``span`` is root to tip; ``sweep_distance`` is the axial distance from the
    root leading edge to the tip leading edge; ``root_leading_edge`` is the
    root leading edge's x. ``thickness`` and ``material_density``, both or
    neither, give the fins' own mass. ``thickness`` and ``shear_modulus`` give
    the AER-3 flutter screen.
    """

    label: str
    count: int
    root_chord: float
    tip_chord: float
    span: float
    sweep_distance: float
    root_leading_edge: float
    thickness: float | None = None
    material_density: float | None = None
    shear_modulus: float | None = None   # Pa; solid G or effective G_E (TN 4197 Eq. 12)

    @property
    def fin_area(self) -> float:
        return self.span * (self.root_chord + self.tip_chord) / 2.0

    @property
    def has_mass(self) -> bool:
        return self.thickness is not None and self.material_density is not None


@dataclass(frozen=True, slots=True)
class MassItem:
    label: str
    mass: float
    x_cg: float
    pitch_inertia: float | None = None   # about the item's own CG, kg m^2


@dataclass(frozen=True, slots=True)
class Motor:
    """A stated thrust curve and the propellant it burns.

    ``thrust_curve`` is ``((t0=0, F0), (t1, F1), ...)``, times strictly
    increasing. Propellant is taken to deplete in proportion to the impulse
    delivered, with its CG fixed at ``propellant_x_cg``; its own pitch
    inertia, when stated, scales with the remaining mass.
    """

    label: str
    thrust_curve: tuple[tuple[float, float], ...]
    propellant_mass: float
    propellant_x_cg: float
    propellant_pitch_inertia: float | None = None


@dataclass(frozen=True, slots=True)
class Vehicle:
    name: str
    nose: NoseCone
    sections: tuple[BodyTube | Transition, ...]
    fin_sets: tuple[FinSet, ...] = ()
    mass_items: tuple[MassItem, ...] = ()
    motor: Motor | None = None
    notes: tuple[str, ...] = field(default=())

    @property
    def reference_diameter(self) -> float:
        return self.nose.diameter

    @property
    def reference_area(self) -> float:
        return math.pi * self.nose.diameter ** 2 / 4.0


@dataclass(frozen=True, slots=True)
class PlacedSection:
    """A body component with its axial extent."""

    label: str
    kind: str                 # "nose", "tube", "transition"
    x_front: float
    length: float
    diameter_fore: float
    diameter_aft: float

    @property
    def x_aft(self) -> float:
        return self.x_front + self.length


def layout(vehicle: Vehicle) -> tuple[PlacedSection, ...]:
    """The nose and sections placed end to end from the tip."""
    placed = [PlacedSection("Nose cone", "nose", 0.0, vehicle.nose.length, 0.0,
                            vehicle.nose.diameter)]
    x = vehicle.nose.length
    for section in vehicle.sections:
        if isinstance(section, BodyTube):
            placed.append(PlacedSection(section.label, "tube", x, section.length,
                                        section.diameter, section.diameter))
        else:
            placed.append(PlacedSection(section.label, "transition", x, section.length,
                                        section.diameter_fore, section.diameter_aft))
        x += section.length
    return tuple(placed)


def _positive(value) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value) and value > 0.0


def _finite(value) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value)


def _error(code: str, message: str, field_name: str) -> Diagnostic:
    return Diagnostic(code=code, severity=Severity.ERROR, message=message, field=field_name)


def fin_root_section(vehicle: Vehicle, fins: FinSet) -> PlacedSection | None:
    """The tube that carries the whole fin root, or None."""
    lo, hi = fins.root_leading_edge, fins.root_leading_edge + fins.root_chord
    for placed in layout(vehicle):
        if placed.kind == "tube" and placed.x_front - 1e-9 <= lo and hi <= placed.x_aft + 1e-9:
            return placed
    return None


def validate(vehicle: Vehicle) -> tuple[Diagnostic, ...]:
    """Every refusal the definition earns; empty when it can be analysed."""
    errors: list[Diagnostic] = []
    nose = vehicle.nose
    if not (_positive(nose.length) and _positive(nose.diameter)):
        errors.append(_error("NOSE_INVALID", "The nose length and base diameter must be above zero.",
                             "nose"))
    if nose.shape is NoseShape.POWER and not (0.0 < nose.parameter <= 1.0):
        errors.append(_error("NOSE_PARAMETER_INVALID",
                             "A power-series nose needs an exponent n in (0, 1].", "nose.parameter"))
    if nose.shape is NoseShape.PARABOLIC and not (0.0 <= nose.parameter <= 1.0):
        errors.append(_error("NOSE_PARAMETER_INVALID",
                             "A parabolic-series nose needs K' in [0, 1].", "nose.parameter"))
    if nose.shape is NoseShape.HAACK and not (0.0 <= nose.parameter <= 1.0 / 3.0 + 1e-12):
        errors.append(_error("NOSE_PARAMETER_INVALID",
                             "A Haack-series nose needs C in [0, 1/3].", "nose.parameter"))
    if not vehicle.sections:
        errors.append(_error("BODY_EMPTY", "The body needs at least one section after the nose.",
                             "sections"))
    previous = nose.diameter
    for index, section in enumerate(vehicle.sections):
        if isinstance(section, BodyTube):
            ok = _positive(section.length) and _positive(section.diameter)
            fore = section.diameter
        else:
            ok = (_positive(section.length) and _positive(section.diameter_fore)
                  and _positive(section.diameter_aft))
            fore = section.diameter_fore
        if not ok:
            errors.append(_error("SECTION_INVALID",
                                 f"Section {index + 1} needs a length and diameters above zero.",
                                 f"sections[{index}]"))
            continue
        if _positive(previous) and abs(fore - previous) > 1e-9 * previous:
            errors.append(_error(
                "BODY_DISCONTINUOUS",
                f"Section {index + 1} starts at diameter {fore:g} m but the body before it ends "
                f"at {previous:g} m. A step in diameter is not a modelled component.",
                f"sections[{index}]"))
        previous = section.diameter if isinstance(section, BodyTube) else section.diameter_aft
    for index, fins in enumerate(vehicle.fin_sets):
        where = f"fin_sets[{index}]"
        if not 3 <= fins.count <= 8:
            errors.append(_error("FIN_COUNT_OUTSIDE_MODEL",
                                 f"{fins.label}: {fins.count} fins. The model covers 3 to 8 "
                                 "equally spaced fins (Eqs. 3.53, 3.54).", where))
        if not (_positive(fins.root_chord) and _finite(fins.tip_chord) and fins.tip_chord >= 0.0
                and _positive(fins.span) and _finite(fins.sweep_distance)
                and _finite(fins.root_leading_edge)):
            errors.append(_error("FIN_GEOMETRY_INVALID",
                                 f"{fins.label}: root chord and span must be above zero, the tip "
                                 "chord at least zero, and every length finite.", where))
            continue
        if (fins.thickness is None) != (fins.material_density is None):
            errors.append(_error("FIN_MASS_PARTIAL",
                                 f"{fins.label}: state both thickness and material density for "
                                 "the fins' own mass, or neither.", where))
        elif fins.has_mass and not (_positive(fins.thickness) and _positive(fins.material_density)):
            errors.append(_error("FIN_MASS_INVALID",
                                 f"{fins.label}: thickness and material density must be above "
                                 "zero.", where))
        if fins.shear_modulus is not None and not _positive(fins.shear_modulus):
            errors.append(_error("FIN_MASS_INVALID",
                                 f"{fins.label}: a stated shear modulus must be above zero.",
                                 where))
        if not errors and fin_root_section(vehicle, fins) is None:
            errors.append(_error("FIN_ROOT_NOT_ON_TUBE",
                                 f"{fins.label}: the fin root from x = {fins.root_leading_edge:g} m "
                                 f"to {fins.root_leading_edge + fins.root_chord:g} m must lie on "
                                 "one constant-diameter body tube.", where))
    for index, item in enumerate(vehicle.mass_items):
        if not (_positive(item.mass) and _finite(item.x_cg)):
            errors.append(_error("MASS_ITEM_INVALID",
                                 f"{item.label or f'Mass item {index + 1}'}: the mass must be above "
                                 "zero and the position finite.", f"mass_items[{index}]"))
        if item.pitch_inertia is not None and not (_finite(item.pitch_inertia)
                                                   and item.pitch_inertia >= 0.0):
            errors.append(_error("MASS_ITEM_INVALID",
                                 f"{item.label}: a stated own inertia must be at least zero.",
                                 f"mass_items[{index}]"))
    motor = vehicle.motor
    if motor is not None:
        curve = motor.thrust_curve
        if (len(curve) < 2 or curve[0][0] != 0.0
                or any(not (_finite(t) and _finite(f) and f >= 0.0) for t, f in curve)
                or any(b[0] <= a[0] for a, b in zip(curve, curve[1:]))):
            errors.append(_error("THRUST_CURVE_INVALID",
                                 "The thrust curve needs at least two points, starting at t = 0, "
                                 "with strictly increasing times and thrust at least zero.",
                                 "motor.thrust_curve"))
        elif sum((b[0] - a[0]) * (a[1] + b[1]) / 2.0 for a, b in zip(curve, curve[1:])) <= 0.0:
            errors.append(_error("THRUST_CURVE_INVALID", "The thrust curve delivers no impulse.",
                                 "motor.thrust_curve"))
        if not (_positive(motor.propellant_mass) and _finite(motor.propellant_x_cg)):
            errors.append(_error("PROPELLANT_INVALID",
                                 "The propellant mass must be above zero and its position finite.",
                                 "motor.propellant_mass"))
        own = motor.propellant_pitch_inertia
        if own is not None and not (_finite(own) and own >= 0.0):
            errors.append(_error("PROPELLANT_INVALID",
                                 "The propellant's own pitch inertia, when stated, must be at "
                                 "least zero.", "motor.propellant_pitch_inertia"))
    if not vehicle.mass_items and motor is None and not any(f.has_mass for f in vehicle.fin_sets):
        errors.append(_error("NO_MASS", "The vehicle has no stated mass.", "mass_items"))
    return tuple(errors)


def body_radius_at(vehicle: Vehicle, x: float) -> float:
    """The body radius at station ``x`` (0 beyond the body)."""
    nose = vehicle.nose
    if x <= nose.length:
        return nose_radius(nose.shape, nose.length, nose.diameter / 2.0, x, nose.parameter)
    for placed in layout(vehicle)[1:]:
        if placed.x_front <= x <= placed.x_aft:
            f = (x - placed.x_front) / placed.length
            return (placed.diameter_fore + f * (placed.diameter_aft - placed.diameter_fore)) / 2.0
    return 0.0


def body_outline(vehicle: Vehicle, nose_points: int = 48) -> list[tuple[float, float]]:
    """Upper profile points (x, r) from the tip to the base, for drawing."""
    nose = vehicle.nose
    points = nose_profile_points(nose.shape, nose.length, nose.diameter / 2.0, nose.parameter,
                                 nose_points)
    for placed in layout(vehicle)[1:]:
        points.append((placed.x_front, placed.diameter_fore / 2.0))
        points.append((placed.x_aft, placed.diameter_aft / 2.0))
    return points


def fin_outline(vehicle: Vehicle, fins: FinSet) -> list[tuple[float, float]]:
    """The upper fin's planform corners (x, y), y measured from the axis."""
    r = body_radius_at(vehicle, fins.root_leading_edge + fins.root_chord / 2.0)
    x0 = fins.root_leading_edge
    return [(x0, r), (x0 + fins.sweep_distance, r + fins.span),
            (x0 + fins.sweep_distance + fins.tip_chord, r + fins.span),
            (x0 + fins.root_chord, r)]
