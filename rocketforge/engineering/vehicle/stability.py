"""Static stability of a finned vehicle (AER-2), over its burn.

Each body component and fin set gives a normal-force slope and a CP by
Barrowman's relations (``physics.aerodynamics``); the vehicle CP is their
moment sum (Eq. 3.29). The static margin is ``(X_CP - X_CG) / d_ref`` in
calibers: positive when the CP is aft of the CG. The CP does not change with
mass, so over the burn only the CG moves.

Refusals come from ``geometry.validate``; nothing is clamped or defaulted.

Pure, Qt-free, SI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.result import Diagnostic, Severity, Solution, Status
from rocketforge.physics.aerodynamics import (
    FIN_CP_MACH_ADVISORY,
    ComponentNormalForce,
    body_component,
    combine,
    fin_body_interference,
    fin_fin_interference,
    fin_set_cn_alpha,
    frustum_volume,
    midchord_length,
    nose_volume,
    single_fin_cn_alpha,
    trapezoidal_fin_cp,
)

from .geometry import FinSet, PlacedSection, Vehicle, fin_root_section, layout, validate
from .mass import (
    STANDARD_GRAVITY,
    MassProperties,
    burn_time,
    mass_properties,
    sample_times,
    thrust_at,
    total_impulse,
)

__all__ = [
    "ComponentAero",
    "FinSetDetail",
    "StabilityFrame",
    "VehicleAnalysis",
    "aero_components",
    "analyse_vehicle",
]


@dataclass(frozen=True, slots=True)
class ComponentAero:
    label: str
    kind: str                # "nose", "tube", "transition", "fins"
    cn_alpha: float
    x_cp: float
    x_front: float
    x_aft: float


@dataclass(frozen=True, slots=True)
class FinSetDetail:
    """The intermediate numbers of one fin set, for the equations panel."""

    label: str
    count: int
    single_fin_cn_alpha: float
    fin_fin_factor: float
    body_interference: float
    body_radius: float
    midchord_length: float
    midchord_sweep: float     # rad
    fin_area: float
    cp_from_root_le: float


@dataclass(frozen=True, slots=True)
class StabilityFrame:
    time: float
    thrust: float
    mass: float
    x_cg: float
    margin: float            # calibers


@dataclass(frozen=True, slots=True)
class VehicleAnalysis:
    mach: float
    reference_diameter: float
    reference_area: float
    length: float
    components: tuple[ComponentAero, ...]
    fin_details: tuple[FinSetDetail, ...]
    cn_alpha: float
    x_cp: float
    liftoff: MassProperties
    burnout: MassProperties
    frames: tuple[StabilityFrame, ...]
    total_impulse: float | None
    burn_time: float | None
    liftoff_thrust_to_weight: float | None

    @property
    def liftoff_margin(self) -> float:
        return (self.x_cp - self.liftoff.x_cg) / self.reference_diameter

    @property
    def burnout_margin(self) -> float:
        return (self.x_cp - self.burnout.x_cg) / self.reference_diameter

    @property
    def minimum_margin(self) -> StabilityFrame:
        return min(self.frames, key=lambda f: f.margin)


def _body(vehicle: Vehicle, placed: PlacedSection) -> ComponentAero:
    a_ref = vehicle.reference_area
    area_fore = math.pi * placed.diameter_fore ** 2 / 4.0
    area_aft = math.pi * placed.diameter_aft ** 2 / 4.0
    if placed.kind == "nose":
        nose = vehicle.nose
        volume = nose_volume(nose.shape, nose.length, nose.diameter / 2.0, nose.parameter)
    else:
        volume = frustum_volume(placed.length, placed.diameter_fore / 2.0,
                                placed.diameter_aft / 2.0)
    c = body_component(placed.length, area_fore, area_aft, volume, a_ref, placed.x_front)
    return ComponentAero(placed.label, placed.kind, c.cn_alpha, c.x_cp, placed.x_front,
                         placed.x_aft)


def _fins(vehicle: Vehicle, fins: FinSet, mach: float) -> tuple[ComponentAero, FinSetDetail]:
    tube = fin_root_section(vehicle, fins)
    radius = tube.diameter_fore / 2.0
    a_ref = vehicle.reference_area
    cn = fin_set_cn_alpha(fins.count, fins.root_chord, fins.tip_chord, fins.span,
                          fins.sweep_distance, radius, a_ref, mach)
    x_rel = trapezoidal_fin_cp(fins.root_chord, fins.tip_chord, fins.sweep_distance)
    l_m = midchord_length(fins.root_chord, fins.tip_chord, fins.span, fins.sweep_distance)
    detail = FinSetDetail(
        fins.label, fins.count,
        single_fin_cn_alpha(fins.root_chord, fins.tip_chord, fins.span, fins.sweep_distance,
                            a_ref, mach),
        fin_fin_interference(fins.count), fin_body_interference(fins.span, radius), radius,
        l_m, math.acos(fins.span / l_m), fins.fin_area, x_rel)
    x_aft = fins.root_leading_edge + max(fins.root_chord, fins.sweep_distance + fins.tip_chord)
    return (ComponentAero(fins.label, "fins", cn, fins.root_leading_edge + x_rel,
                          fins.root_leading_edge, x_aft), detail)


def aero_components(vehicle: Vehicle, mach: float) -> tuple[ComponentAero, ...]:
    """Body components then fin sets at ``mach``; the vehicle must already be valid."""
    out = [_body(vehicle, p) for p in layout(vehicle)]
    out += [_fins(vehicle, fins, mach)[0] for fins in vehicle.fin_sets]
    return tuple(out)


def analyse_vehicle(vehicle: Vehicle, mach: float = 0.0) -> Solution[VehicleAnalysis]:
    """Components, vehicle CP, mass properties and margin over the burn.

    ``mach`` is the evaluation Mach number for the fins (Eq. 3.40); 0 is
    Barrowman's incompressible form.
    """
    errors = list(validate(vehicle))
    if not (isinstance(mach, (int, float)) and math.isfinite(mach) and 0.0 <= mach < 1.0):
        errors.append(Diagnostic("MACH_OUTSIDE_MODEL", Severity.ERROR,
                                 "The subsonic relations need an evaluation Mach number in [0, 1).",
                                 "mach"))
    if errors:
        return Solution(value=None, status=Status.NO_SOLUTION, diagnostics=tuple(errors))

    placed = layout(vehicle)
    components = [_body(vehicle, p) for p in placed]
    details = []
    for fins in vehicle.fin_sets:
        component, detail = _fins(vehicle, fins, mach)
        components.append(component)
        details.append(detail)
    total = combine([ComponentNormalForce(c.cn_alpha, c.x_cp) for c in components])

    times = sample_times(vehicle)
    frames = []
    for t in times:
        props = mass_properties(vehicle, t)
        frames.append(StabilityFrame(
            t, thrust_at(vehicle.motor, t) if vehicle.motor else 0.0, props.mass, props.x_cg,
            (total.x_cp - props.x_cg) / vehicle.reference_diameter))
    liftoff = mass_properties(vehicle, 0.0)
    burnout = mass_properties(vehicle, times[-1])

    motor = vehicle.motor
    impulse = total_impulse(motor) if motor else None
    t_burn = burn_time(motor) if motor else None
    tw = None
    if motor:
        peak = max(f for _, f in motor.thrust_curve)
        tw = peak / (liftoff.mass * STANDARD_GRAVITY)

    diagnostics: list[Diagnostic] = []
    if mach >= FIN_CP_MACH_ADVISORY:
        diagnostics.append(Diagnostic(
            "MACH_ABOVE_FIN_CP_ADVISORY", Severity.WARNING,
            f"M = {mach:g}. Above about M 0.5 the fin CP is known to move aft of 25 % MAC "
            "(OpenRocket techdoc p. 27); Barrowman keeps it there, so the margin shown is the "
            "subsonic estimate.", "mach"))
    for fins in vehicle.fin_sets:
        if fins.count > 4:
            diagnostics.append(Diagnostic(
                "FIN_COUNT_BEYOND_BARROWMAN", Severity.INFO,
                f"{fins.label}: {fins.count} fins. Barrowman treated 3 and 4; the fin-fin factor "
                f"{fin_fin_interference(fins.count):g} is the documentation's Eq. 3.54 table.",
                "fin_sets"))
        if fins.root_leading_edge + fins.root_chord < liftoff.x_cg:
            diagnostics.append(Diagnostic(
                "FIN_SET_FORWARD_OF_CG", Severity.INFO,
                f"{fins.label} lies forward of the liftoff CG: it acts as a canard and moves "
                "the CP forward, reducing the margin.", "fin_sets"))
        if not fins.has_mass:
            diagnostics.append(Diagnostic(
                "FIN_MASS_NOT_STATED", Severity.INFO,
                f"{fins.label}: no thickness and material density, so the fins add no mass of "
                "their own. Include them as a mass item if they are not already.", "fin_sets"))
    worst = min(frames, key=lambda f: f.margin)
    if worst.margin < 0.0:
        diagnostics.append(Diagnostic(
            "STATICALLY_UNSTABLE", Severity.WARNING,
            f"The CP is ahead of the CG at t = {worst.time:g} s (margin {worst.margin:.3g} cal): "
            "the vehicle is statically unstable there without active control.", "margin"))
    if liftoff.pitch_inertia is None:
        diagnostics.append(Diagnostic(
            "PITCH_INERTIA_INCOMPLETE", Severity.INFO,
            "The pitch inertia is a minimum: no own inertia is stated for "
            + ", ".join(liftoff.lacking_inertia) + ".", "mass_items"))

    analysis = VehicleAnalysis(
        mach=mach, reference_diameter=vehicle.reference_diameter,
        reference_area=vehicle.reference_area, length=placed[-1].x_aft,
        components=tuple(components), fin_details=tuple(details), cn_alpha=total.cn_alpha,
        x_cp=total.x_cp, liftoff=liftoff, burnout=burnout, frames=tuple(frames),
        total_impulse=impulse, burn_time=t_burn, liftoff_thrust_to_weight=tw)
    status = (Status.OK_WITH_WARNINGS if any(d.severity is Severity.WARNING for d in diagnostics)
              else Status.OK)
    return Solution(value=analysis, status=status, diagnostics=tuple(diagnostics))
