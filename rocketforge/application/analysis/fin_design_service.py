"""Fin Sizing & Flutter (AER-3): the page's rows, curves and equations.

Qt-free. Every number the page shows is formatted here; the page lays it
out and draws the planform from the chords and spans given here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.result import Severity, Solution
from rocketforge.engineering.vehicle import (
    FinLoad,
    FlightCondition,
    FlutterScreen,
    SpanSizing,
    Vehicle,
    fin_load,
    flutter_screen,
    flutter_versus_altitude,
    flutter_versus_span,
    margin_versus_span,
    size_span,
)
from rocketforge.physics.aerodynamics import FLUTTER_EPSILON, FLUTTER_GAMMA, flutter_constant

__all__ = ["FinDesignResult", "compute", "sizing_rows", "flutter_rows", "load_rows",
           "equations", "assumptions", "diagnostics"]


@dataclass(frozen=True, slots=True)
class FinDesignResult:
    fin_index: int
    fin_label: str
    condition: FlightCondition
    target_margin: float | None
    sizing: Solution[SpanSizing] | None
    flutter: Solution[FlutterScreen]
    load: Solution[FinLoad]
    margin_curve: tuple[tuple[float, float], ...]
    flutter_span_curve: tuple[tuple[float, float], ...]
    flutter_altitude_curve: tuple[tuple[float, float], ...]
    root_chord: float
    tip_chord: float
    sweep_distance: float
    stated_span: float
    body_radius: float
    question: tuple


def compute(vehicle: Vehicle, index: int, condition: FlightCondition,
            target_margin: float | None, mach: float, question: tuple) -> FinDesignResult:
    fins = vehicle.fin_sets[index]
    sizing = None if target_margin is None else size_span(vehicle, index, target_margin, mach)
    return FinDesignResult(
        index, fins.label, condition, target_margin, sizing,
        flutter_screen(vehicle, index, condition), fin_load(vehicle, index, condition),
        tuple(margin_versus_span(vehicle, index, mach)),
        tuple(flutter_versus_span(vehicle, index, condition)),
        tuple(flutter_versus_altitude(vehicle, index, condition)),
        fins.root_chord, fins.tip_chord, fins.sweep_distance, fins.span,
        vehicle.reference_diameter / 2.0, question)


def _row(key, label, value, unit, note=""):
    return {"key": key, "label": label, "rowValue": value, "unit": unit, "note": note}


def sizing_rows(r: FinDesignResult) -> list[dict]:
    if r.sizing is None or r.sizing.value is None:
        return []
    s = r.sizing.value
    return [
        _row("target", "Target lowest margin", f"{s.target_margin:.3f}", "cal",
             "Stated by the designer; RocketForge encodes no margin rule"),
        _row("stated_span", "Stated span  s", f"{s.stated_span:.4g}", "m"),
        _row("stated_margin", "Lowest margin with the stated span", f"{s.stated_margin:.3f}",
             "cal"),
        _row("sized_span", "Sized span  s", f"{s.sized_span:.4g}", "m",
             "Smallest span reaching the target (first crossing)"),
        _row("sized_margin", "Lowest margin with the sized span", f"{s.sized_margin:.3f}", "cal",
             f"At t = {s.worst_time:.3g} s of the burn"),
        _row("change", "Span change", f"{100 * (s.sized_span / s.stated_span - 1):+.1f}", "%"),
        _row("evaluations", "Vehicle evaluations", f"{s.evaluations}", "—",
             "41-span scan plus brent() on the crossing"),
    ]


def flutter_rows(r: FinDesignResult) -> list[dict]:
    f = r.flutter.value
    if f is None:
        return []
    s = f.state
    return [
        _row("speed", "Flight speed  V", f"{s.speed:.4g}", "m/s",
             f"M {s.mach:g} at {s.altitude:g} m"),
        _row("vf", "Flutter-speed index  V_f", f"{f.flutter_speed:.4g}", "m/s",
             "NACA TN 4197 Eq. 18, read as a speed"),
        _row("mf", "Flutter-index Mach number", f"{f.flutter_mach:.3g}", "—"),
        _row("ratio", "V_f / V", f"{f.ratio:.3g}", "—", "A screen, never a clearance"),
        _row("A", "Panel aspect ratio  A", f"{f.aspect_ratio:.3g}", "—", "s² / A_fin"),
        _row("lambda", "Taper ratio  λ", f"{f.taper_ratio:.3g}", "—", "C_t / C_r"),
        _row("tc", "Thickness ratio  t/c", f"{f.thickness_ratio:.4g}", "—",
             "t / C_r: the smallest t/c of a flat fin"),
        _row("G", "Shear modulus  G_E", f"{f.shear_modulus / 1e9:.4g}", "GPa"),
        _row("p", "Static pressure  p", f"{s.pressure / 1000:.4g}", "kPa", "ENV-1, USSA 1976"),
        _row("a", "Speed of sound  a", f"{s.speed_of_sound:.4g}", "m/s"),
    ]


def load_rows(r: FinDesignResult) -> list[dict]:
    load = r.load.value
    if load is None:
        return []
    return [
        _row("q", "Dynamic pressure  q", f"{load.state.dynamic_pressure / 1000:.4g}", "kPa"),
        _row("alpha", "Angle of attack  α", f"{math.degrees(r.condition.angle_of_attack):.3g}",
             "°"),
        _row("cn1", "One-fin slope  (C_Nα)_1", f"{load.single_fin_cn_alpha:.4g}", "1/rad",
             "Eq. 3.40, on A_ref"),
        _row("k", "Fin-body interference  K_T(B)", f"{load.body_interference:.4g}", "—"),
        _row("n1", "Normal force on one fin  N_1", f"{load.normal_force:.4g}", "N"),
        _row("ymac", "Spanwise centre of pressure  y_MAC", f"{load.y_mac:.4g}", "m",
             "Eq. 3.33, from the root"),
        _row("mroot", "Root bending moment", f"{load.root_moment:.4g}", "N·m"),
    ]


def equations(r: FinDesignResult) -> list[dict]:
    c = flutter_constant()
    out = [{
        "title": "Flutter-speed index (bending-torsion)",
        "equation": "(<i>V</i><sub>f</sub>/<i>a</i>)² = <i>G</i><sub>E</sub> / [ 39.3 "
                    "<i>A</i>³ / ((<i>t</i>/<i>c</i>)³ (<i>A</i> + 2)) · (λ + 1)/2 · "
                    "<i>p</i>/<i>p</i><sub>0</sub> ]",
        "source": "NACA TN 4197 (Martin, 1958), appendix Eq. 18, p. 14",
        "substituted": f"39.3 psi = (24ε γ/π) p₀ = {c:.4f} × 14.7 psi, ε = {FLUTTER_EPSILON}, "
                       f"γ = {FLUTTER_GAMMA}. RocketForge uses {c:.4f} · p with p in Pa."}]
    f = r.flutter.value
    if f is not None:
        out[0]["substituted"] += (
            f" Here: A = {f.aspect_ratio:.3g}, t/c = {f.thickness_ratio:.4g}, λ = "
            f"{f.taper_ratio:.3g}, p = {f.state.pressure:.5g} Pa, a = "
            f"{f.state.speed_of_sound:.4g} m/s, G_E = {f.shear_modulus:.3g} Pa → V_f = "
            f"{f.flutter_speed:.4g} m/s.")
    out.append({
        "title": "Effective shear modulus of a built-up fin",
        "equation": "<i>G</i><sub>E</sub> = 6 (<i>JG</i>)<sub>measured</sub> / (<i>c t</i>³)",
        "source": "TN 4197 Eq. 12, p. 13",
        "substituted": "A solid fin uses its material's G. A fabricated or laminated fin "
                       "needs a measured torsional stiffness JG."})
    load = r.load.value
    out.append({
        "title": "Normal force on one fin",
        "equation": "<i>N</i><sub>1</sub> = <i>q A</i><sub>ref</sub> <i>K</i><sub>T(B)</sub> "
                    "(<i>C</i><sub><i>N</i>α</sub>)<sub>1</sub> α,   <i>M</i><sub>root</sub> = "
                    "<i>N</i><sub>1</sub> <i>y</i><sub>MAC</sub>",
        "source": "OpenRocket techdoc Eqs. 3.40, 3.56, 3.33",
        "substituted": (f"N₁ = {load.normal_force:.4g} N at y_MAC = {load.y_mac:.4g} m → "
                        f"M_root = {load.root_moment:.4g} N·m") if load is not None else
                       (r.load.diagnostics[0].message if r.load.diagnostics else "")})
    if r.sizing is not None and r.sizing.value is not None:
        s = r.sizing.value
        out.append({
            "title": "Span for a target margin",
            "equation": "min<sub><i>t</i></sub> SM(<i>s</i>, <i>t</i>) = SM<sub>target</sub>",
            "source": "AER-2 margin over the burn; brent() on the first crossing",
            "substituted": f"s = {s.sized_span:.4g} m gives {s.sized_margin:.3f} cal "
                           f"(target {s.target_margin:.3f}); stated s = {s.stated_span:.4g} m "
                           f"gives {s.stated_margin:.3f} cal."})
    return out


ASSUMPTIONS = (
    ("Bending-torsion flutter only.",
     "Stall flutter (high α) and pitch-bending flutter are other criteria in the report."),
    ("The report calls the criterion crude and not perfectly general.",
     "It brackets flight and tunnel data on an empirical chart (Fig. 3); this page reads it as a speed."),
    ("ε = 0.25: section CG a quarter chord behind the quarter chord.",
     "A fin with its CG far from mid-chord needs a correction."),
    ("γ = 1.4: air.", "Another gas changes the constant."),
    ("Geometrically similar sections, constant thickness ratio.",
     "A flat plate has a larger t/c at the tip; RocketForge uses the root t/c."),
    ("Solid section, or a measured G_E.", "A built-up fin's stiffness must be measured (Eq. 12)."),
    ("The flight condition is stated, not flown.",
     "The worst speed-altitude pair comes from a trajectory (AER-6)."),
)


def assumptions() -> list[dict]:
    return [{"text": t, "consequence": c} for t, c in ASSUMPTIONS]


def diagnostics(r: FinDesignResult) -> list[dict]:
    out = []
    for part in (r.sizing, r.flutter, r.load):
        if part is None:
            continue
        for d in part.diagnostics:
            out.append({"code": d.code, "message": d.message,
                        "tone": {Severity.ERROR: "error", Severity.WARNING: "warning"}
                        .get(d.severity, "info")})
    return out
