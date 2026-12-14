"""Zero-angle drag build-up of a vehicle (AER-6a).

C_D0 = friction (3.85) + sum of (A_T / A_ref) C_D•,T over the nose pressure,
transition, base and fin pressure terms (3.97), each relation from
``physics.aerodynamics.drag``. The geometry is reduced once; a coefficient
then costs a handful of arithmetic operations, so the trajectory can call it
at every integration stage.

Where the source has no relation the coefficient is ``None``, never zero:
the pressure drag of a power, parabolic or Haack nose above M 0.8 needs data
the source cites but does not print (Stoney), so ``DragModel.mach_limit`` is
0.8 for those shapes. Below it their nose pressure drag is 0.8 sin^2 phi
alone, which the source's own high-subsonic interpolation can only raise:
``DragBreakdown.nose_lower_bound`` says so.

Design record: ``docs/engineering/design/AER6_FLIGHT_SIMULATION.md`` §3 F5.
Pure, Qt-free, SI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.result import Diagnostic, Severity, Solution, Status
from rocketforge.physics.aerodynamics import (
    FinProfile,
    NoseShape,
    base_drag,
    boattail_pressure_drag,
    conical_pressure_drag,
    conical_transonic_anchor,
    fin_pressure_drag,
    friction_drag_coefficient,
    interpolated_pressure_drag,
    nose_radius,
    skin_friction_coefficient,
    subsonic_pressure_drag,
    trapezoidal_fin_mac,
)

from .geometry import Vehicle, layout, validate

__all__ = [
    "NOSE_DATA_MACH_LIMIT",
    "ROUGHNESS_TABLE",
    "DragInputs",
    "DragBreakdown",
    "DragModel",
    "drag_model",
]

#: §3.4.3: the semi-empirical nose method starts at M 0.8; without Stoney's
#: data a power, parabolic or Haack nose has no pressure drag above it.
NOSE_DATA_MACH_LIMIT = 0.8
#: Shapes whose transonic and supersonic pressure drag the source gives.
_CONICAL_CHAIN = (NoseShape.CONE, NoseShape.TANGENT_OGIVE)
#: Polyline segments for the nose's wetted area.
_NOSE_SEGMENTS = 400
#: Table 3.2 (p. 44), after Hoerner p. 5-3: approximate roughness heights, m.
ROUGHNESS_TABLE = (
    ("Average glass", 0.1e-6),
    ("Finished and polished surface", 0.5e-6),
    ("Optimum paint-sprayed surface", 5e-6),
    ("Planed wooden boards", 15e-6),
    ("Paint in aircraft mass production", 20e-6),
    ("Smooth cement surface", 50e-6),
    ("Dip-galvanized metal surface", 150e-6),
    ("Incorrectly sprayed aircraft paint", 200e-6),
    ("Raw wooden boards", 500e-6),
    ("Average concrete surface", 1000e-6),
)


@dataclass(frozen=True, slots=True)
class DragInputs:
    roughness: float                       # m, R_s
    fin_profile: FinProfile
    nozzle_exit_diameter: float | None = None   # m; subtracted from the base while thrusting


@dataclass(frozen=True, slots=True)
class DragBreakdown:
    """C_D0 and its terms, all on the vehicle reference area."""

    mach: float
    reynolds: float
    skin_friction: float        # C_f, on the wetted area
    friction: float
    nose_pressure: float
    transitions: float
    base: float
    fin_pressure: float
    nose_lower_bound: bool

    @property
    def total(self) -> float:
        return (self.friction + self.nose_pressure + self.transitions + self.base
                + self.fin_pressure)


def _nose_joint_angle(vehicle: Vehicle) -> float:
    """The profile's slope at the base, by a backward difference."""
    nose = vehicle.nose
    r = nose.diameter / 2.0
    h = nose.length * 1e-7
    slope = (r - nose_radius(nose.shape, nose.length, r, nose.length - h, nose.parameter)) / h
    return math.atan(max(slope, 0.0))


def _nose_wetted_area(vehicle: Vehicle) -> float:
    nose = vehicle.nose
    r_base = nose.diameter / 2.0
    total = 0.0
    x0, r0 = 0.0, 0.0
    for i in range(1, _NOSE_SEGMENTS + 1):
        x1 = nose.length * i / _NOSE_SEGMENTS
        r1 = nose_radius(nose.shape, nose.length, r_base, x1, nose.parameter)
        total += math.pi * (r0 + r1) * math.hypot(x1 - x0, r1 - r0)
        x0, r0 = x1, r1
    return total


class DragModel:
    """A vehicle's geometry reduced for the build-up. Make it with :func:`drag_model`."""

    __slots__ = ("reference_area", "length", "fineness", "body_wetted_area", "fin_terms",
                 "fin_pressure_terms", "nose_shape", "nose_area", "nose_joint_angle",
                 "nose_half_angle", "shoulders", "boattails", "base_area", "exit_area",
                 "roughness", "fin_profile", "mach_limit")

    def __init__(self, vehicle: Vehicle, inputs: DragInputs):
        placed = layout(vehicle)
        self.reference_area = vehicle.reference_area
        self.length = placed[-1].x_aft
        widest = max(max(p.diameter_fore, p.diameter_aft) for p in placed)
        self.fineness = self.length / widest
        wetted = _nose_wetted_area(vehicle)
        self.shoulders: list[tuple[float, float]] = []      # (area, half angle)
        self.boattails: list[tuple[float, float, float, float]] = []  # (area, l, d1, d2)
        for p in placed[1:]:
            r1, r2 = p.diameter_fore / 2.0, p.diameter_aft / 2.0
            wetted += math.pi * (r1 + r2) * math.hypot(p.length, r1 - r2)
            if p.kind != "transition" or r1 == r2:
                continue
            if r2 > r1:
                self.shoulders.append((math.pi * (r2 * r2 - r1 * r1),
                                       math.atan((r2 - r1) / p.length)))
            else:
                self.boattails.append((math.pi * (r1 * r1 - r2 * r2), p.length,
                                       p.diameter_fore, p.diameter_aft))
        self.body_wetted_area = wetted
        self.fin_terms = []
        self.fin_pressure_terms = []
        for fins in vehicle.fin_sets:
            c_bar, _, _ = trapezoidal_fin_mac(fins.root_chord, fins.tip_chord, fins.span,
                                              fins.sweep_distance)
            self.fin_terms.append((fins.thickness, c_bar, 2.0 * fins.count * fins.fin_area))
            self.fin_pressure_terms.append((fins.count * fins.thickness * fins.span,
                                            math.atan(fins.sweep_distance / fins.span)))
        self.fin_terms = tuple(self.fin_terms)
        nose = vehicle.nose
        self.nose_shape = nose.shape
        self.nose_area = math.pi * nose.diameter ** 2 / 4.0
        self.nose_joint_angle = _nose_joint_angle(vehicle)
        self.nose_half_angle = math.atan(nose.diameter / 2.0 / nose.length)
        self.base_area = math.pi * placed[-1].diameter_aft ** 2 / 4.0
        d_e = inputs.nozzle_exit_diameter
        self.exit_area = None if d_e is None else math.pi * d_e * d_e / 4.0
        self.roughness = inputs.roughness
        self.fin_profile = inputs.fin_profile
        self.mach_limit = (math.inf if nose.shape in _CONICAL_CHAIN
                           else NOSE_DATA_MACH_LIMIT)

    def _conical(self, mach: float, low_speed: float, half_angle: float) -> float:
        """The cone chain: 3.87 below M 1, then the bridge and B.4."""
        if mach < 1.0:
            v, s = conical_transonic_anchor(half_angle)
            return interpolated_pressure_drag(mach, low_speed, v, s)
        return conical_pressure_drag(mach, half_angle)

    def nose_pressure(self, mach: float) -> float | None:
        """The nose's C_D• on its frontal area, or None where unresolved."""
        low = subsonic_pressure_drag(self.nose_joint_angle)
        if self.nose_shape in _CONICAL_CHAIN:
            # A tangent ogive is its cone of equal length and diameter with the
            # B.8 shape factor, which is 1 at kappa = 1 (p. 112).
            return self._conical(mach, low, self.nose_half_angle)
        return low if mach <= NOSE_DATA_MACH_LIMIT else None

    def coefficient(self, mach: float, reynolds: float,
                    thrusting: bool) -> DragBreakdown | None:
        nose = self.nose_pressure(mach)
        if nose is None:
            return None
        a_ref = self.reference_area
        cf = skin_friction_coefficient(reynolds, mach, self.roughness, self.length)
        friction = friction_drag_coefficient(cf, self.fineness, self.body_wetted_area,
                                             self.fin_terms, a_ref)
        transitions = 0.0
        for area, half_angle in self.shoulders:
            low = subsonic_pressure_drag(half_angle)
            transitions += area / a_ref * self._conical(mach, low, half_angle)
        for area, length, d1, d2 in self.boattails:
            transitions += area / a_ref * boattail_pressure_drag(mach, length, d1, d2)
        base_area = self.base_area
        if thrusting and self.exit_area is not None:
            base_area = max(0.0, base_area - self.exit_area)
        fins = sum(area / a_ref * fin_pressure_drag(mach, self.fin_profile, sweep)
                   for area, sweep in self.fin_pressure_terms)
        return DragBreakdown(mach, reynolds, cf, friction, self.nose_area / a_ref * nose,
                             transitions, base_area / a_ref * base_drag(mach), fins,
                             self.nose_shape not in _CONICAL_CHAIN)


def _error(code: str, message: str, field: str) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, field)


def drag_model(vehicle: Vehicle, inputs: DragInputs) -> Solution[DragModel]:
    """The reduced geometry, or the inputs the build-up still needs."""
    errors = list(validate(vehicle))
    r_s = inputs.roughness
    if not (isinstance(r_s, (int, float)) and math.isfinite(r_s) and r_s > 0.0):
        errors.append(_error("DRAG_INPUT_MISSING",
                             "State the surface roughness height R_s (Table 3.2 lists "
                             "typical surfaces).", "roughness"))
    if not isinstance(inputs.fin_profile, FinProfile):
        errors.append(_error("DRAG_INPUT_MISSING", "State the fin profile: square, rounded "
                             "or airfoil.", "fin_profile"))
    for fins in vehicle.fin_sets:
        if fins.thickness is None:
            errors.append(_error("DRAG_INPUT_MISSING",
                                 f"{fins.label}: state the fin thickness; the friction (3.85) "
                                 "and fin pressure (3.93) terms need it.", "fin_sets"))
    d_e = inputs.nozzle_exit_diameter
    if d_e is not None and not (isinstance(d_e, (int, float)) and math.isfinite(d_e)
                                and d_e > 0.0):
        errors.append(_error("FLIGHT_INPUT_INVALID",
                             "The nozzle exit diameter, when stated, must be above zero.",
                             "nozzle_exit_diameter"))
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    return Solution(DragModel(vehicle, inputs), Status.OK, ())
