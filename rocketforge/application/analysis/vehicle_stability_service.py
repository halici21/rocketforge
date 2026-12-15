"""Vehicle Stability (AER-1/AER-2): the page's rows, equations and frames.

Qt-free. Every number the page shows is formatted here from the engineering
result; the page lays it out and animates between backend frames, and never
computes a quantity itself.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass

from rocketforge.core.result import Severity, Solution
from rocketforge.engine.concept_motor import (
    ConceptCarried,
    ConceptMotor,
    ConceptMotorError,
    ThrustBasis,
    concept_motor,
)
from rocketforge.engine.vehicle import EXAMPLE_VEHICLES
from rocketforge.engineering.vehicle import (
    BodyTube,
    MassItem,
    Motor,
    NoseCone,
    Vehicle,
    VehicleAnalysis,
    analyse_vehicle,
    body_outline,
    fin_outline,
)
from rocketforge.physics.aerodynamics import FIN_CP_MACH_ADVISORY, NoseShape

__all__ = [
    "EXAMPLES",
    "NOSE_SHAPES",
    "Edits",
    "apply_edits",
    "evaluate",
    "THRUST_BASES",
    "build_concept_motor",
    "motor_rows",
    "concept_equations",
    "concept_diagnostics",
    "parameter_groups",
    "summary_rows",
    "component_rows",
    "drawing",
    "frames",
    "equations",
    "assumptions",
    "validity",
    "diagnostics",
]

#: The example keys offered, in display order, with their labels.
EXAMPLES = (("small", "Small rocket · 54 mm"), ("large", "Sounding rocket · 0.4 m"))

#: Nose shapes offered, with their parameter where the family needs one.
NOSE_SHAPES = (
    (NoseShape.CONE, "Cone", 0.0),
    (NoseShape.TANGENT_OGIVE, "Ogive", 0.0),
    (NoseShape.HAACK, "Von Kármán", 0.0),
    (NoseShape.POWER, "Power ½", 0.5),
    (NoseShape.PARABOLIC, "Parabolic", 1.0),
)

BALLAST_LABEL = "Nose ballast"


@dataclass(frozen=True, slots=True)
class Edits:
    """What the user changed on top of the chosen example; empty means none."""

    nose_shape: int | None = None
    nose_length: float | None = None
    fins: tuple[tuple[int, str, float], ...] = ()      # (fin set index, field, value)
    ballast_mass: float | None = None
    ballast_x: float | None = None


FIN_FIELDS = (
    ("span", "Span  s", "m", 0.005),
    ("root_chord", "Root chord  C_r", "m", 0.005),
    ("tip_chord", "Tip chord  C_t", "m", 0.005),
    ("sweep_distance", "Sweep distance  X_t", "m", 0.005),
    ("root_leading_edge", "Root leading edge  x", "m", 0.01),
)


def apply_edits(base: Vehicle, edits: Edits) -> Vehicle:
    nose = base.nose
    if edits.nose_shape is not None:
        shape, _, parameter = NOSE_SHAPES[edits.nose_shape]
        nose = dataclasses.replace(nose, shape=shape, parameter=parameter)
    if edits.nose_length is not None:
        nose = dataclasses.replace(nose, length=edits.nose_length)
    shift = nose.length - base.nose.length
    # Lengthening the nose moves everything aft of it; a stated fin edit is
    # then applied to the shifted set, so the value typed is the value used.
    fin_sets = [dataclasses.replace(f, root_leading_edge=f.root_leading_edge + shift)
                for f in base.fin_sets]
    for index, name, value in edits.fins:
        if 0 <= index < len(fin_sets):
            fin_sets[index] = dataclasses.replace(fin_sets[index], **{name: value})
    items = [dataclasses.replace(i, x_cg=i.x_cg + (shift if i.x_cg > base.nose.length else 0.0))
             for i in base.mass_items]
    motor = base.motor
    if motor is not None and shift:
        motor = dataclasses.replace(motor, propellant_x_cg=motor.propellant_x_cg + shift)
    if edits.ballast_mass:
        x = edits.ballast_x if edits.ballast_x is not None else 0.6 * nose.length
        items.append(MassItem(BALLAST_LABEL, edits.ballast_mass, x, 0.0))
    return dataclasses.replace(base, nose=nose, fin_sets=tuple(fin_sets),
                               mass_items=tuple(items), motor=motor)


def evaluate(example: str, edits: Edits, mach: float,
             motor: Motor | None = None) -> tuple[Vehicle, Solution[VehicleAnalysis]]:
    """The example with the edits; ``motor`` replaces the example's motor (AER-6d M4)."""
    base = EXAMPLE_VEHICLES[example]()
    if motor is not None:
        base = dataclasses.replace(base, motor=motor)
    vehicle = apply_edits(base, edits)
    return vehicle, analyse_vehicle(vehicle, mach)


# -- AER-6d: a motor from an engine concept ------------------------------------

#: The thrust bases as the page offers them; index 0 is "not chosen" (M3).
THRUST_BASES = (("", "Not chosen"), (ThrustBasis.IDEAL.value, "Ideal design point"),
                (ThrustBasis.CORRECTED.value, "With the stated corrections"))


def build_concept_motor(example: str, concept: ConceptCarried | None,
                        basis: ThrustBasis | None) -> tuple[ConceptMotor | None, str]:
    """The concept motor for this example, or None with the reason it is not in use."""
    if concept is None:
        return None, ""
    if basis is None:
        return None, "Choose a thrust basis to fly the concept; until then the example's " \
                     "motor is in use."
    try:
        return concept_motor(concept, basis, EXAMPLE_VEHICLES[example]().motor), ""
    except ConceptMotorError as error:
        return None, f"{error.code}: {error} The example's motor is in use."


def _aft_diameter(vehicle: Vehicle) -> float:
    last = vehicle.sections[-1] if vehicle.sections else None
    if last is None:
        return vehicle.nose.diameter
    return last.diameter if isinstance(last, BodyTube) else last.diameter_aft


def motor_rows(concept: ConceptCarried | None, cm: ConceptMotor | None) -> list[dict]:
    """The concept's carried values and the motor made from them (M6)."""
    if concept is None:
        return []
    c = concept

    def row(key, label, value, unit, note=""):
        return {"key": key, "label": label, "rowValue": value, "unit": unit, "note": note}

    rows = [
        row("record", "Concept record", c.fingerprint[:12], "",
            "SHA-256 of the record body; it changes with any recorded value"),
        row("pair", "Propellant pair", c.pair or "—", ""),
        row("thrust_d", "Design thrust  F_d", _g(c.thrust / 1e3), "kN",
            "requirement.target_thrust, at the design ambient"),
        row("burn", "Burn time  t_b", _g(c.burn_time), "s", "requirement.burn_time"),
        row("flow", "Chamber mass flow  ṁ", _g(c.mass_flow), "kg/s", "chamber.mass_flow (LIQ-4)"),
        row("drive", "Turbine-drive flow  ṁ_g", _g(c.drive_flow), "kg/s",
            "cycle.turbine_flow (LIQ-8); it counts in the propellant mass" if c.drive_flow
            is not None else f"Not counted in the propellant mass: {c.drive_flow_reason}"
            if c.drive_flow_reason else "The turbine flow is part of the chamber flow (LIQ-10)"
            if c.closed_cycle else "This engine has no turbine drive"),
        row("exit", "Nozzle exit diameter  D_e", _g(c.exit_diameter * 1e3), "mm",
            "chamber.exit_diameter (LIQ-4)"),
        row("p_d", "Design ambient  p_d", _g(c.design_ambient / 1e3), "kPa",
            "requirement.design_ambient_pressure: the pressure term's reference"),
        row("isp", "Isp, ideal / corrected",
            f"{_g(c.isp_ideal)} / {_g(c.isp_corrected)}" if c.isp_corrected is not None
            else f"{_g(c.isp_ideal)} / —", "s",
            "" if c.isp_corrected is not None else c.corrected_reason),
        row("engine_mass", "Engine mass (shown only)", _g(c.engine_mass), "kg",
            "Not put in place of the vehicle's mass items (M4)"),
    ]
    if cm is not None:
        rows += [
            row("thrust", "Motor thrust at p_d  F", _g(cm.thrust / 1e3), "kN",
                "Ideal: F = F_d" if cm.basis is ThrustBasis.IDEAL
                else "Corrected: F = F_d · Isp_corr / Isp_ideal"),
            row("prop", "Propellant mass  m_p", _g(cm.propellant_mass), "kg",
                "m_p = (ṁ + ṁ_g) t_b" if c.drive_flow is not None else "m_p = ṁ t_b"),
        ]
    return rows


def concept_equations(cm: ConceptMotor) -> list[dict]:
    c = cm.carried
    driven = c.drive_flow is not None
    flow = f"({c.mass_flow:.6g} + {c.drive_flow:.6g})" if driven else f"{c.mass_flow:.6g}"
    if cm.basis is ThrustBasis.IDEAL:
        thrust = {"title": "Concept motor thrust (ideal basis)",
                  "equation": "<i>F</i> = <i>F</i><sub>d</sub>",
                  "source": "AER-6d M3: LIQ-4 sized ṁ so that the ideal Isp gives F_d at p_d",
                  "substituted": f"F = {cm.thrust:.6g} N"}
    else:
        thrust = {"title": "Concept motor thrust (corrected basis)",
                  "equation": "<i>F</i> = <i>F</i><sub>d</sub> · <i>I</i><sub>sp,corr</sub> / "
                              "<i>I</i><sub>sp,ideal</sub> = η<sub><i>c</i>*</sub> "
                              "η<sub><i>C</i>F</sub> <i>F</i><sub>d</sub>",
                  "source": "AER-6d M3: the sized flow with the stated efficiencies",
                  "substituted": f"F = {c.thrust:.6g} × {c.isp_corrected:.6g} / "
                                 f"{c.isp_ideal:.6g} = {cm.thrust:.6g} N"}
    return [thrust,
            {"title": "Concept motor propellant",
             "equation": "<i>m</i><sub>p</sub> = "
                         + ("(<i>ṁ</i> + <i>ṁ</i><sub>g</sub>)" if driven else "<i>ṁ</i>")
                         + " <i>t</i><sub>b</sub>",
             "source": "AER-6d M4: constant flow over the burn"
                       + ("; LIQ-8 §7: the turbine drive burns too" if driven else ""),
             "substituted": f"m_p = {flow} × {c.burn_time:.6g} = "
                            f"{cm.propellant_mass:.6g} kg"},
            {"title": "Thrust at altitude (Flight Simulation)",
             "equation": "<i>F</i>(<i>h</i>) = <i>F</i> + (<i>p</i><sub>d</sub> − "
                         "<i>p</i><sub>a</sub>(<i>h</i>)) <i>A</i><sub>e</sub>",
             "source": "AER-6a F9 with A_e and p_d from the concept (M5)",
             "substituted": f"A_e = π × {c.exit_diameter:.6g}² / 4 = {cm.exit_area:.6g} m², "
                            f"p_d = {c.design_ambient:.6g} Pa"}]


def concept_diagnostics(vehicle: Vehicle | None, cm: ConceptMotor | None) -> list[dict]:
    """M5's geometry warning and a missing drive flow (LIQ-8 §7); the over-expansion
    warning is Flight Simulation's."""
    if vehicle is None or cm is None:
        return []
    out = []
    aft = _aft_diameter(vehicle)
    if cm.exit_diameter > aft:
        out.append({"code": "CONCEPT_NOZZLE_WIDER", "tone": "warning",
                    "message": f"The concept's nozzle exit ({cm.exit_diameter * 1e3:.4g} mm) is "
                               f"wider than the vehicle's aft end ({aft * 1e3:.4g} mm). Geometry "
                               "only: no drag or base change is made."})
    if cm.carried.drive_flow_reason:
        out.append({"code": "CONCEPT_DRIVE_FLOW_MISSING", "tone": "warning",
                    "message": "The concept does not give its turbine-drive flow "
                               f"({cm.carried.drive_flow_reason}), so the propellant mass counts "
                               "the chamber flow only (LIQ-8 §7)."})
    return out


def _g(value: float | None, digits: int = 4) -> str:
    if value is None:
        return "—"
    return f"{value:.{digits}g}"


def nose_shape_index(nose: NoseCone) -> int:
    for i, (shape, _, parameter) in enumerate(NOSE_SHAPES):
        if shape is nose.shape and (shape not in (NoseShape.POWER, NoseShape.PARABOLIC)
                                    or parameter == nose.parameter):
            return i
    return -1


def parameter_groups(vehicle: Vehicle, edits: Edits) -> list[dict]:
    """Editable inputs, grouped, with their current text."""
    groups = [{"title": "Nose", "rows": [
        {"key": "nose_length", "label": "Nose length  L_n", "unit": "m",
         "text": f"{vehicle.nose.length:.6g}", "step": 0.01}]}]
    for index, fins in enumerate(vehicle.fin_sets):
        groups.append({"title": f"{fins.label} · {fins.count} fins", "rows": [
            {"key": f"fin:{index}:{name}", "label": label, "unit": unit,
             "text": f"{getattr(fins, name):.6g}", "step": step}
            for name, label, unit, step in FIN_FIELDS]})
    groups.append({"title": "Ballast", "rows": [
        {"key": "ballast_mass", "label": "Ballast mass", "unit": "kg",
         "text": "" if not edits.ballast_mass else f"{edits.ballast_mass:.6g}",
         "step": 0.01 if vehicle.reference_diameter < 0.1 else 1.0},
        {"key": "ballast_x", "label": "Ballast position x", "unit": "m",
         "text": "" if edits.ballast_x is None else f"{edits.ballast_x:.6g}", "step": 0.01}]})
    return groups


def summary_rows(a: VehicleAnalysis) -> list[dict]:
    worst = a.minimum_margin
    rows = [
        {"key": "xcp", "label": "Centre of pressure  X_CP", "value": _g(a.x_cp),
         "unit": "m", "note": "From the nose tip, Eq. 3.29"},
        {"key": "cna", "label": "Normal-force slope  C_Nα", "value": _g(a.cn_alpha),
         "unit": "1/rad", "note": f"On A_ref = {a.reference_area:.4g} m²"},
        {"key": "xcg0", "label": "CG at liftoff", "value": _g(a.liftoff.x_cg), "unit": "m",
         "note": ""},
        {"key": "xcg1", "label": "CG at burnout", "value": _g(a.burnout.x_cg), "unit": "m",
         "note": ""},
        {"key": "sm0", "label": "Static margin at liftoff", "value": f"{a.liftoff_margin:.3f}",
         "unit": "cal", "note": "(X_CP − X_CG)/d_ref"},
        {"key": "sm1", "label": "Static margin at burnout", "value": f"{a.burnout_margin:.3f}",
         "unit": "cal", "note": ""},
        {"key": "smmin", "label": "Lowest margin in the burn", "value": f"{worst.margin:.3f}",
         "unit": "cal", "note": f"at t = {worst.time:.3g} s"},
        {"key": "m0", "label": "Mass at liftoff", "value": _g(a.liftoff.mass), "unit": "kg",
         "note": ""},
        {"key": "m1", "label": "Mass at burnout", "value": _g(a.burnout.mass), "unit": "kg",
         "note": ""},
    ]
    inertia = a.liftoff.pitch_inertia
    rows.append({"key": "iyy", "label": "Pitch inertia at liftoff",
                 "value": _g(inertia if inertia is not None else a.liftoff.pitch_inertia_known),
                 "unit": "kg·m²",
                 "note": "" if inertia is not None else
                 "Minimum known: no own inertia for " + ", ".join(a.liftoff.lacking_inertia)})
    if a.total_impulse is not None:
        rows += [
            {"key": "it", "label": "Total impulse", "value": _g(a.total_impulse), "unit": "N·s",
             "note": "Trapezoidal integral of the stated curve"},
            {"key": "tb", "label": "Burn time", "value": _g(a.burn_time), "unit": "s", "note": ""},
            {"key": "tw", "label": "Peak thrust / liftoff weight",
             "value": _g(a.liftoff_thrust_to_weight, 3), "unit": "—", "note": "g₀ = 9.80665 m/s²"},
        ]
    return rows


def component_rows(a: VehicleAnalysis) -> list[dict]:
    total = a.cn_alpha
    return [{"label": c.label, "kind": c.kind, "cna": f"{c.cn_alpha:.4g}",
             "xcp": "—" if c.cn_alpha == 0.0 else f"{c.x_cp:.4g}",
             "share": f"{100.0 * c.cn_alpha / total:.1f} %",
             "shareValue": c.cn_alpha / total,
             "note": ("A constant-area tube adds no normal force in Barrowman's theory (Eq. 3.19)."
                      if c.kind == "tube" else
                      "A narrowing body adds a negative slope." if c.cn_alpha < 0 else "")}
            for c in a.components]


def drawing(vehicle: Vehicle, a: VehicleAnalysis) -> dict:
    """Outline and markers in metres from the nose tip, for the side view."""
    outline = [{"x": x, "r": r} for x, r in body_outline(vehicle)]
    fins = []
    for fs in vehicle.fin_sets:
        canard = fs.root_leading_edge + fs.root_chord < a.liftoff.x_cg
        fins.append({"label": fs.label, "canard": canard, "count": fs.count,
                     "points": [{"x": x, "y": y} for x, y in fin_outline(vehicle, fs)]})
    span = max([p["y"] for f in fins for p in f["points"]] + [vehicle.reference_diameter / 2])
    components = [{"label": c.label, "x": c.x_cp, "share": c.cn_alpha / a.cn_alpha}
                  for c in a.components if c.cn_alpha != 0.0]
    return {"length": a.length, "radius": vehicle.reference_diameter / 2.0,
            "halfHeight": span, "outline": outline, "fins": fins, "xcp": a.x_cp,
            "dref": a.reference_diameter, "components": components}


def frames(a: VehicleAnalysis) -> list[dict]:
    peak = max((f.thrust for f in a.frames), default=0.0) or 1.0
    return [{"t": f.time, "thrust": f.thrust, "thrustShare": f.thrust / peak, "mass": f.mass,
             "xcg": f.x_cg, "margin": f.margin,
             "label": f"t = {f.time:.3g} s · m = {f.mass:.4g} kg · X_CG = {f.x_cg:.4g} m · "
                      f"margin {f.margin:.3f} cal"} for f in a.frames]


def equations(vehicle: Vehicle, a: VehicleAnalysis) -> list[dict]:
    """The relations used, each with this vehicle's numbers substituted."""
    nose = next(c for c in a.components if c.kind == "nose")
    out = [
        {"title": "Body component normal-force slope",
         "equation": "<i>C</i><sub><i>N</i>α</sub> = (2 / <i>A</i><sub>ref</sub>) "
                     "[<i>A</i>(<i>l</i>) − <i>A</i>(0)]",
         "source": "Eq. 3.19 (Barrowman; OpenRocket techdoc p. 22)",
         "substituted": f"Nose: 2 × ({a.reference_area:.4g} − 0) / {a.reference_area:.4g} = "
                        f"{nose.cn_alpha:.4g}. Any sharp nose gives 2; a tube gives 0."},
        {"title": "Body component centre of pressure",
         "equation": "<i>X</i><sub>B</sub> = [<i>l A</i>(<i>l</i>) − <i>V</i>] / "
                     "[<i>A</i>(<i>l</i>) − <i>A</i>(0)]",
         "source": "Eq. 3.28 (p. 24)",
         "substituted": f"Nose ({vehicle.nose.shape.value.replace('_', ' ')}, "
                        f"L = {vehicle.nose.length:.4g} m): X = {nose.x_cp:.4g} m "
                        f"= {nose.x_cp / vehicle.nose.length:.3f} L. A fuller nose has more "
                        "volume, so its CP is further forward."},
    ]
    for fs, detail in zip(vehicle.fin_sets, a.fin_details):
        comp = next(c for c in a.components if c.label == fs.label)
        out.append({
            "title": f"{fs.label}: one fin",
            "equation": "(<i>C</i><sub><i>N</i>α</sub>)<sub>1</sub> = 2π (<i>s</i>²/<i>A</i>"
                        "<sub>ref</sub>) / [1 + √(1 + (β <i>s</i>² / (<i>A</i><sub>fin</sub> "
                        "cos Γ<sub>c</sub>))²)],  β = √(1 − <i>M</i>²)",
            "source": "Eq. 3.40 (p. 29)",
            "substituted": f"s = {fs.span:.4g} m, A_fin = {detail.fin_area:.4g} m², "
                           f"Γc = {math.degrees(detail.midchord_sweep):.3g}°, M = {a.mach:.3g}: "
                           f"(CNα)₁ = {detail.single_fin_cn_alpha:.4g}"})
        out.append({
            "title": f"{fs.label}: the set in the presence of the body",
            "equation": "(<i>C</i><sub><i>N</i>α</sub>)<sub>T(B)</sub> = <i>K</i><sub>T(B)</sub>"
                        " · (<i>N</i>/2) · <i>f</i><sub>N</sub> · (<i>C</i><sub><i>N</i>α</sub>)"
                        "<sub>1</sub>,  <i>K</i><sub>T(B)</sub> = 1 + <i>r</i><sub>t</sub> / "
                        "(<i>s</i> + <i>r</i><sub>t</sub>)",
            "source": "Eqs. 3.53, 3.54, 3.55, 3.56 (pp. 32–34)",
            "substituted": f"K = 1 + {detail.body_radius:.4g}/({fs.span:.4g} + "
                           f"{detail.body_radius:.4g}) = {detail.body_interference:.4g}; "
                           f"N/2 = {fs.count / 2:g}; f_N = {detail.fin_fin_factor:g}: "
                           f"CNα = {comp.cn_alpha:.4g}"})
        out.append({
            "title": f"{fs.label}: centre of pressure",
            "equation": "<i>X</i><sub>f</sub> = (<i>X</i><sub>t</sub>/3)(<i>C</i><sub>r</sub> + "
                        "2<i>C</i><sub>t</sub>)/(<i>C</i><sub>r</sub> + <i>C</i><sub>t</sub>) + "
                        "(1/6)(<i>C</i><sub>r</sub>² + <i>C</i><sub>t</sub>² + <i>C</i><sub>r</sub>"
                        "<i>C</i><sub>t</sub>)/(<i>C</i><sub>r</sub> + <i>C</i><sub>t</sub>)",
            "source": "Eq. 3.34 (p. 27): the quarter chord of the mean aerodynamic chord",
            "substituted": f"X_f = {detail.cp_from_root_le:.4g} m aft of the root leading edge "
                           f"at {fs.root_leading_edge:.4g} m: X = {comp.x_cp:.4g} m"})
    out += [
        {"title": "Vehicle centre of pressure",
         "equation": "<i>X</i><sub>CP</sub> = Σ <i>X</i><sub><i>i</i></sub> (<i>C</i><sub><i>N"
                     "</i>α</sub>)<sub><i>i</i></sub> / Σ (<i>C</i><sub><i>N</i>α</sub>)<sub><i>i"
                     "</i></sub>",
         "source": "Eq. 3.29 (p. 25)",
         "substituted": f"X_CP = {a.x_cp:.4g} m with ΣCNα = {a.cn_alpha:.4g}"},
        {"title": "Centre of gravity and pitch inertia",
         "equation": "<i>X</i><sub>CG</sub> = Σ <i>m</i><sub><i>i</i></sub> <i>x</i><sub><i>i"
                     "</i></sub> / Σ <i>m</i><sub><i>i</i></sub>,   <i>I</i> = Σ [<i>I</i><sub><i>i"
                     "</i></sub> + <i>m</i><sub><i>i</i></sub> (<i>x</i><sub><i>i</i></sub> − "
                     "<i>X</i><sub>CG</sub>)²]",
         "source": "Mass moments; parallel-axis theorem",
         "substituted": f"Liftoff: m = {a.liftoff.mass:.4g} kg, X_CG = {a.liftoff.x_cg:.4g} m"},
        {"title": "Static margin",
         "equation": "SM = (<i>X</i><sub>CP</sub> − <i>X</i><sub>CG</sub>) / <i>d</i><sub>ref"
                     "</sub>",
         "source": "In calibers; positive when the CP is aft of the CG",
         "substituted": f"({a.x_cp:.4g} − {a.liftoff.x_cg:.4g}) / {a.reference_diameter:.4g} = "
                        f"{a.liftoff_margin:.3f} cal at liftoff"},
    ]
    if a.total_impulse is not None:
        out.append({
            "title": "Propellant over the burn",
            "equation": "<i>m</i><sub>p</sub>(<i>t</i>) = <i>m</i><sub>p</sub> [1 − "
                        "<i>I</i>(<i>t</i>) / <i>I</i><sub>tot</sub>],  <i>I</i>(<i>t</i>) = "
                        "∫<sub>0</sub><sup><i>t</i></sup> <i>F</i> d<i>t</i>",
            "source": "Stated assumption: propellant leaves in proportion to impulse",
            "substituted": f"I_tot = {a.total_impulse:.4g} N·s over {a.burn_time:.3g} s; "
                           f"m: {a.liftoff.mass:.4g} → {a.burnout.mass:.4g} kg"})
    return out


#: Barrowman's assumptions (OpenRocket techdoc §3.2, p. 21), and what follows from each.
ASSUMPTIONS = (
    ("The angle of attack is very close to zero.",
     "Normal force grows linearly with α; above about 10° it does not."),
    ("The flow is steady and irrotational.",
     "No separation, no vortices shed from the body or fins."),
    ("The rocket is a rigid body.", "Fins do not bend or flutter (checked in AER-3)."),
    ("The nose tip is a sharp point.", "A blunt tip changes the nose's normal force."),
    ("The fins are flat plates.", "Airfoil thickness and camber are ignored."),
    ("The body is axially symmetric.", "One pitch plane describes every plane."),
)


def assumptions() -> list[dict]:
    return [{"text": t, "consequence": c} for t, c in ASSUMPTIONS] + [
        {"text": "Body lift is neglected (Eq. 3.26 not applied).",
         "consequence": "Long slender bodies at a few degrees of α carry extra lift forward."},
        {"text": "Only the CG moves during the burn.",
         "consequence": "The CP is computed once, at the evaluation Mach number."},
    ]


def validity(vehicle: Vehicle, a: VehicleAnalysis) -> list[dict]:
    rows = [
        {"label": "Evaluation Mach number below 0.5",
         "state": "ok" if a.mach < FIN_CP_MACH_ADVISORY else "warning",
         "note": f"M = {a.mach:g}. Above about M 0.5 the fin CP moves aft of 25 % MAC."},
        {"label": "Fin count inside Barrowman's own 3–4",
         "state": "ok" if all(f.count <= 4 for f in vehicle.fin_sets) else "info",
         "note": "5–8 fins use the documentation's interference table (Eq. 3.54)."},
        {"label": "Statically stable over the whole burn",
         "state": "ok" if a.minimum_margin.margin > 0 else "warning",
         "note": f"Lowest margin {a.minimum_margin.margin:.3f} cal at t = "
                 f"{a.minimum_margin.time:.3g} s. No margin target is encoded."},
        {"label": "Pitch inertia complete",
         "state": "ok" if a.liftoff.pitch_inertia is not None else "info",
         "note": "Every mass item states its own inertia." if a.liftoff.pitch_inertia is not None
         else "Shown as a minimum: some items state no own inertia."},
    ]
    return rows


def diagnostics(solution: Solution) -> list[dict]:
    return [{"code": d.code, "message": d.message,
             "tone": {Severity.ERROR: "error", Severity.WARNING: "warning"}.get(d.severity, "info")}
            for d in solution.diagnostics]

