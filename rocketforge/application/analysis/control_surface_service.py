"""Presentation of the AER-4 control analysis: rows, frames, drawing, teaching text.

Everything numeric comes from ``engineering.vehicle.control``; this module
only formats it. Labels use plain underscore notation for ``Notation.rich``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.result import Severity, Solution
from rocketforge.engineering.vehicle import (
    Actuator,
    ControlAnalysis,
    ControlSurface,
    FlightCondition,
    ThrustVector,
    Vehicle,
    analyse_control,
    body_outline,
    cp_travel,
    fin_outline,
)

__all__ = [
    "ControlInputs",
    "ControlResult",
    "actuator_rows",
    "assumptions",
    "compute",
    "diagnostics",
    "drawing",
    "equations",
    "frames",
    "hinge_rows",
    "power_rows",
    "trim_rows",
]

CP_MACHS = [0.05 * i for i in range(61)]   # M 0 to 3, for the CP-travel chart


@dataclass(frozen=True, slots=True)
class ControlInputs:
    fin_index: int
    hinge_from_root_le: float      # m
    max_deflection: float          # rad
    condition: FlightCondition
    actuator: Actuator
    thrust_vector: ThrustVector | None


@dataclass(frozen=True, slots=True)
class ControlResult:
    question: tuple
    inputs: ControlInputs
    solution: Solution[ControlAnalysis]
    cp_curve: tuple[tuple[float, float], ...]
    hinge_fraction: float | None   # (x_h - x_MAC,LE)/MAC, for the CP chart


def compute(vehicle: Vehicle, inputs: ControlInputs, question: tuple) -> ControlResult:
    surface = ControlSurface(inputs.fin_index, inputs.hinge_from_root_le, inputs.max_deflection)
    solution = analyse_control(vehicle, surface, inputs.condition, inputs.actuator,
                               inputs.thrust_vector)
    curve: tuple = ()
    fraction = None
    if 0 <= inputs.fin_index < len(vehicle.fin_sets):
        curve = tuple(cp_travel(vehicle, inputs.fin_index, CP_MACHS))
    if solution.value is not None:
        h = solution.value.hinge
        fraction = (h.hinge_from_root_le - h.x_mac_le) / h.mac
    return ControlResult(question, inputs, solution, curve, fraction)


def _row(key, label, value, unit="", note="", digits=4):
    if value is None:
        text = "Unresolved"
    elif isinstance(value, str):
        text = value
    else:
        text = f"{value:.{digits}g}"
    return {"key": key, "label": label, "rowValue": text, "unit": unit, "note": note}


def power_rows(r: ControlResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    p = a.power
    cm = p.cn_delta * (a.liftoff.x_cg - p.x_delta) / a.reference_diameter
    return [
        _row("r_over_s", "Body radius / semispan  r/s", p.r_over_s, "",
             "s from the body axis to the panel tip"),
        _row("k_wb_alpha", "Panel in body, α  K_W(B)", p.panel_alpha, "", "Report 1307 Eq. 14"),
        _row("k_bw_alpha", "Body carry-over, α  K_B(W)", p.body_alpha, "", "Report 1307 Eq. 21"),
        _row("k_tb", "AER-2 factor  K_T(B)", p.barrowman_factor, "",
             "Barrowman's α factor used for the vehicle CNα; shown for comparison"),
        _row("k_wb_delta", "Panel in body, δ  k_W(B)", p.panel_deflection, "",
             "Report 1307 Eq. 19"),
        _row("k_bw_delta", "Body carry-over, δ  k_B(W)", p.body_deflection, "",
             "Report 1307 Eq. 33"),
        _row("cn1", "One-fin slope  (C_Nα)_1", p.single_fin_cn_alpha, "1/rad", "Eq. 3.40"),
        _row("cn_delta", "Control slope  C_Nδ", p.cn_delta, "1/rad",
             "pitch pair, on A_ref, with body carry-over"),
        _row("x_delta", "Control force acts at  x_δ", p.x_delta, "m",
             "panel CP at the stated Mach"),
        _row("cm_delta", "Control moment slope at lift-off  C_mδ", cm, "1/rad",
             "about the lift-off CG, per reference diameter; nose-up positive"),
    ]


def trim_rows(r: ControlResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    rows = []
    for name, f in (("Lift-off", a.liftoff), ("Burnout", a.burnout)):
        key = name.lower().replace("-", "")
        if f.delta_per_alpha is None:
            rows.append(_row(f"{key}_ratio", f"{name}: δ/α", "no moment arm", "",
                             "the control force acts at the CG"))
            continue
        rows += [
            _row(f"{key}_ratio", f"{name}: δ/α", f.delta_per_alpha),
            _row(f"{key}_alpha", f"{name}: trim α", math.degrees(f.trim_alpha), "°",
                 f"limited by the {f.limited_by} limit"),
            _row(f"{key}_delta", f"{name}: trim δ", math.degrees(f.trim_delta), "°"),
            _row(f"{key}_n", f"{name}: load factor  n", f.load_factor, "g",
                 "normal force at that trim over the weight"),
        ]
    return rows


def hinge_rows(r: ControlResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    h = a.hinge
    rows = [
        _row("mac", "Mean aerodynamic chord  c̄", h.mac, "m"),
        _row("aspect", "Two-panel aspect ratio  Æ = 2s²/A_fin", h.aspect_ratio),
        _row("cp_low", "CP at M 0  X_f/c̄", h.cp_fraction_low, "", "Eq. 3.34"),
        _row("cp_here", f"CP at M {a.state.mach:g}  X_f/c̄", h.cp_fraction, "",
             "Eq. 3.36 between M 0.5 and 2"),
        _row("arm_low", "CP aft of the hinge at M 0", 1000.0 * h.arm_low, "mm"),
        _row("arm", f"CP aft of the hinge at M {a.state.mach:g}", 1000.0 * h.arm, "mm"),
        _row("balanced", "Hinge that balances the two CPs", h.balanced_hinge, "m",
             "aft of the root leading edge; a reference line, not a recommendation"),
        _row("panel_force", "One panel at α and +δ_max  N_p", h.panel_force, "N"),
        _row("design_moment", "Design hinge moment  |H|_max", h.design_moment, "N·m",
             "largest of the four cases below"),
    ]
    rows += [_row(f"case_{i}", "  " + name, m, "N·m",
                  "positive: the load turns the panel back to zero")
             for i, (name, m) in enumerate(h.moments)]
    return rows


def actuator_rows(r: ControlResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    c, act = a.actuator, r.inputs.actuator
    bound = c.frequency_is_upper_bound
    rows = [
        _row("torque", "Stated actuator torque", act.torque, "N·m"),
        _row("torque_margin", "Torque / design hinge moment", c.torque_margin),
        _row("rate", "Stated rate", None if act.rate is None else math.degrees(act.rate), "°/s"),
        _row("time_to_full", "Time to full deflection", c.time_to_full, "s"),
        _row("bandwidth", "Stated bandwidth", act.bandwidth, "Hz"),
        _row("f_n", "Weathercock frequency at lift-off  f_n"
             + ("  (upper bound)" if bound else ""), c.airframe_frequency, "Hz",
             ("the known part of the pitch inertia lacks: " + ", ".join(c.lacking_inertia))
             if bound else "√(q A_ref C_Nα (x_cp − x_cg) / I_yy) / 2π"),
        _row("bw_ratio", "Bandwidth / f_n" + ("  (lower bound)" if bound else ""),
             c.bandwidth_ratio, "", "no threshold here; the controller (AER-5) sets it"),
    ]
    tvc = a.thrust_vector
    if tvc is not None:
        peak = max(a.frames, key=lambda f: abs(f.tvc_moment or 0.0))
        rows += [
            _row("gimbal_x", "Gimbal point  x_g", tvc.gimbal_x, "m"),
            _row("gimbal_delta", "Gimbal angle  δ_T", math.degrees(tvc.max_deflection), "°"),
            _row("tvc_peak", "Largest TVC moment", peak.tvc_moment, "N·m",
                 f"at t = {peak.time:.3g} s; zero after burnout"),
        ]
    rows.append(_row("fin_moment", "Fin control moment at δ_max (lift-off)",
                     a.liftoff.fin_moment, "N·m", "at the stated q, about the CG"))
    rows.append(_row("canard_tail", "Canard–tail vortex interference", None, "",
                     "not modelled; Report 1307 line-vortex method, AER-4b"))
    return rows


def frames(r: ControlResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    peak = max((f.thrust for f in a.frames), default=0.0) or 1.0
    out = []
    for f in a.frames:
        out.append({
            "t": f.time, "xcg": f.x_cg, "thrustShare": f.thrust / peak,
            "delta": f.trim_delta or 0.0, "alpha": f.trim_alpha or 0.0,
            "n": f.load_factor or 0.0, "finMoment": f.fin_moment,
            "tvcMoment": f.tvc_moment or 0.0, "ratio": f.delta_per_alpha or 0.0,
            "label": f"t = {f.time:.3g} s · δ/α = "
                     + ("—" if f.delta_per_alpha is None else f"{f.delta_per_alpha:.3g}")})
    return out


def drawing(vehicle: Vehicle, r: ControlResult) -> dict:
    """Side-view outline and the control panel's chord and hinge, in metres."""
    a = r.solution.value
    if a is None:
        return {}
    fins = vehicle.fin_sets[r.inputs.fin_index]
    span = max([y for fs in vehicle.fin_sets for _, y in fin_outline(vehicle, fs)]
               + [vehicle.reference_diameter / 2.0])
    outline = body_outline(vehicle)
    return {
        "length": outline[-1][0],
        "radius": vehicle.reference_diameter / 2.0,
        "halfHeight": span,
        "outline": [{"x": x, "r": y} for x, y in outline],
        "fins": [{"label": fs.label, "control": i == r.inputs.fin_index,
                  "points": [{"x": x, "y": y} for x, y in fin_outline(vehicle, fs)]}
                 for i, fs in enumerate(vehicle.fin_sets)],
        "panelLe": fins.root_leading_edge,
        "panelChord": fins.root_chord,
        "hingeX": fins.root_leading_edge + r.inputs.hinge_from_root_le,
        "xDelta": a.power.x_delta,
        "xcp": a.vehicle_x_cp,
        "gimbalX": None if a.thrust_vector is None else a.thrust_vector.gimbal_x,
        "gimbalAngle": 0.0 if a.thrust_vector is None else a.thrust_vector.max_deflection,
        # one panel in plan, metres from the root leading edge
        "planRoot": fins.root_chord, "planTip": fins.tip_chord, "planSpan": fins.span,
        "planSweep": fins.sweep_distance,
        "planHinge": r.inputs.hinge_from_root_le,
        "planCpLow": a.hinge.x_mac_le + a.hinge.cp_fraction_low * a.hinge.mac,
        "planCp": a.hinge.x_mac_le + a.hinge.cp_fraction * a.hinge.mac,
        "planMacY": _mac_y(fins),
    }


def _mac_y(fins) -> float:
    return fins.span / 3.0 * (fins.root_chord + 2.0 * fins.tip_chord) / (
        fins.root_chord + fins.tip_chord)


def equations(r: ControlResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    p, h, f = a.power, a.hinge, a.liftoff
    q = a.state.dynamic_pressure
    out = [
        {"title": "Control slope of the pitch pair",
         "equation": "C_Nδ = 2 (C_Nα)_1 [k_W(B) + k_B(W)]",
         "source": "NACA Report 1307, Eqs. 19 and 33 (slender-body); Eq. 3.40 for (C_Nα)_1",
         "substituted": f"= 2 × {p.single_fin_cn_alpha:.4g} × ({p.panel_deflection:.4g} + "
                        f"{p.body_deflection:.4g}) = {p.cn_delta:.4g} /rad"},
    ]
    if f.delta_per_alpha is not None:
        out.append({
            "title": "Trim: moment balance about the CG",
            "equation": "δ/α = −C_Nα (x_cg − x_cp) / [C_Nδ (x_cg − x_δ)]",
            "source": "AER-4 decision C5 (nose-up positive)",
            "substituted": f"lift-off: −{a.vehicle_cn_alpha:.4g} × ({f.x_cg:.4g} − "
                           f"{a.vehicle_x_cp:.4g}) / [{p.cn_delta:.4g} × ({f.x_cg:.4g} − "
                           f"{p.x_delta:.4g})] = {f.delta_per_alpha:.4g}"})
    out += [
        {"title": "Hinge moment of one panel",
         "equation": "H = q A_ref (C_Nα)_1 [K_W(B) α + k_W(B) δ] (x_p − x_h)",
         "source": "AER-4 decision C6; positive turns the panel back to zero",
         "substituted": f"N_p = {h.panel_force:.4g} N at +δ_max; arm {1000 * h.arm_low:.3g} mm "
                        f"(M 0) and {1000 * h.arm:.3g} mm (M {a.state.mach:g}); "
                        f"|H|_max = {h.design_moment:.4g} N·m"},
        {"title": "Fin CP travel with Mach",
         "equation": "X_f/c̄ = (Æβ − 0.67)/(2Æβ − 1),  β = √(M² − 1),  M > 2",
         "source": "OpenRocket techdoc Eq. 3.35; 0.25 below M 0.5 (Eq. 3.34); "
                   "polynomial between (Eq. 3.36)",
         "substituted": f"Æ = {h.aspect_ratio:.4g}: X_f/c̄ = {h.cp_fraction_low:.3g} at M 0, "
                        f"{h.cp_fraction:.3g} at M {a.state.mach:g}"},
        {"title": "Weathercock frequency",
         "equation": "f_n = √(q A_ref C_Nα (x_cp − x_cg) / I_yy) / 2π",
         "source": "static pitch stiffness over pitch inertia; no damping (AER-5)",
         "substituted": ("not formed: the vehicle is not statically stable"
                         if a.actuator.airframe_frequency is None else
                         f"q = {q:.4g} Pa → f_n = {a.actuator.airframe_frequency:.3g} Hz"
                         + (" (upper bound: part of I_yy lacking)"
                            if a.actuator.frequency_is_upper_bound else ""))},
    ]
    if a.thrust_vector is not None:
        peak = max(a.frames, key=lambda fr: abs(fr.tvc_moment or 0.0))
        out.append({
            "title": "Thrust-vector moment",
            "equation": "M_T = T sin δ_T (x_g − x_cg)",
            "source": "AER-4 decision C8",
            "substituted": f"t = {peak.time:.3g} s: {peak.thrust:.4g} N × "
                           f"sin {math.degrees(a.thrust_vector.max_deflection):.3g}° × "
                           f"({a.thrust_vector.gimbal_x:.4g} − {peak.x_cg:.4g}) = "
                           f"{peak.tvc_moment:.4g} N·m"})
    return out


def assumptions() -> list[dict]:
    return [
        {"text": "All-moving panels; the pitch pair of a four-fin '+' set deflects together.",
         "consequence": "Flaps, tabs and other fin counts are not modelled."},
        {"text": "Slender-body interference factors (Report 1307) for the deflection.",
         "consequence": "The report finds them good for slender combinations; large panels on "
                        "a thin body sit at the edge of that theory."},
        {"text": "The body carry-over of the deflection acts at the panel CP.",
         "consequence": "The control moment arm is that of the panel; the report gives the "
                        "carry-over its own CP, which is not used here."},
        {"text": "The vehicle's α slope and CP are AER-2's (Barrowman, K_T(B)).",
         "consequence": "The α and δ parts use different interference factors; both are "
                        "shown in the results."},
        {"text": "Linear aerodynamics up to 10° on the body and on each panel (α + δ).",
         "consequence": "Stall and non-linear lift are not modelled; the trim angle stops "
                        "at that limit."},
        {"text": "Subsonic only (M < 1).",
         "consequence": "Control power and hinge moments at M ≥ 1 are refused."},
        {"text": "One stated flight condition; q does not follow a trajectory.",
         "consequence": "Over the burn only the CG and mass change; AER-6 brings q(t)."},
        {"text": "Canard–tail vortex interference is not modelled.",
         "consequence": "A canard's effect on the tail's lift is missing; it can reduce the "
                        "net control force."},
    ]


def diagnostics(solution: Solution) -> list[dict]:
    tone = {Severity.ERROR: "error", Severity.WARNING: "warning"}
    return [{"code": d.code, "message": d.message, "tone": tone.get(d.severity, "info")}
            for d in solution.diagnostics]
