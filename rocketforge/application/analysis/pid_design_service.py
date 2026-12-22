"""Presentation of the AER-12 PID design: map drawing, curves, rows, teaching text.

Everything numeric comes from ``engineering.vehicle.pid_design``; this module
formats it. The map's regions are cut from the stored distances by linear
interpolation, which is drawing and not a second analysis. Degrees appear here
and above only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.result import Severity, Solution
from rocketforge.engineering.vehicle import (
    LoopReport,
    PidGains,
    PitchDesign,
    bryson_weights,
    design_pitch_pid,
    evaluate_pid,
)
from rocketforge.engineering.vehicle import pid_design as engineering

__all__ = [
    "DesignInputs",
    "DesignResult",
    "assumptions",
    "compute",
    "diagnostics",
    "equations",
    "evaluate",
    "gains_text",
    "loop_rows",
    "map_drawing",
    "nyquist",
    "response",
    "restate",
    "result_rows",
]

CHART_POINTS = 400
#: M_s of 1.25, stability margin 0.8: the calm end of the reasonable range.
CALM = 1.25


@dataclass(frozen=True, slots=True)
class DesignInputs:
    integral_time: float       # s
    sensitivity_limit: float


@dataclass(frozen=True, slots=True)
class DesignResult:
    question: tuple
    inputs: DesignInputs
    solution: Solution[PitchDesign]


def compute(case: dict, inputs: DesignInputs, question: tuple) -> DesignResult:
    weights = None
    if case["maxima"] is not None:
        weights = bryson_weights(*case["maxima"])
    control = case["control"]
    return DesignResult(question, inputs, design_pitch_pid(
        case["vehicle"], control.solution.value, control.inputs.actuator, case["effector"],
        case["time"], case["step"], inputs.integral_time, inputs.sensitivity_limit,
        case["stated"], weights, case["jet_damping"], case["motor"]))


def evaluate(r: DesignResult, gains: PidGains) -> LoopReport:
    """One more set of gains on the plant of a result."""
    d = r.solution.value
    return evaluate_pid(d.design.plant, gains, d.duration)


def restate(r: DesignResult, gains: PidGains, question: tuple) -> DesignResult:
    """The result with other gains in the place of the stated ones."""
    return DesignResult(question, r.inputs, engineering.restate(r.solution.value, gains))


# -- the map -----------------------------------------------------------------------------------


def _cut(corners, level: float) -> list[tuple[float, float]]:
    """The part of one cell where the value is at least ``level``: a polygon."""
    out = []
    for (x0, y0, v0), (x1, y1, v1) in zip(corners, corners[1:] + corners[:1]):
        if v0 >= level:
            out.append((x0, y0))
        if (v0 >= level) != (v1 >= level):
            t = (level - v0) / (v1 - v0)
            out.append((x0 + t * (x1 - x0), y0 + t * (y1 - y0)))
    return out


def _region(kp, kd, distance, level: float) -> list[list[float]]:
    """Polygons ``[x0, y0, x1, y1, ...]`` that cover the region; whole cells are merged."""
    out = []
    for i in range(len(kp) - 1):
        start = None
        for j in range(len(kd) - 1):
            values = (distance[i][j], distance[i + 1][j], distance[i + 1][j + 1],
                      distance[i][j + 1])
            if min(values) >= level:
                start = kd[j] if start is None else start
                continue
            if start is not None:
                out.append([kp[i], start, kp[i + 1], start, kp[i + 1], kd[j], kp[i], kd[j]])
                start = None
            if max(values) >= level:
                corners = [(kp[i], kd[j], values[0]), (kp[i + 1], kd[j], values[1]),
                           (kp[i + 1], kd[j + 1], values[2]), (kp[i], kd[j + 1], values[3])]
                out.append([v for point in _cut(corners, level) for v in point])
        if start is not None:
            out.append([kp[i], start, kp[i + 1], start, kp[i + 1], kd[-1], kp[i], kd[-1]])
    return out


def _edge(kp, kd, distance, level: float) -> list[list[float]]:
    """Segments ``[x0, y0, x1, y1]`` of the contour."""
    out = []
    for i in range(len(kp) - 1):
        for j in range(len(kd) - 1):
            corners = [(kp[i], kd[j], distance[i][j]), (kp[i + 1], kd[j], distance[i + 1][j]),
                       (kp[i + 1], kd[j + 1], distance[i + 1][j + 1]),
                       (kp[i], kd[j + 1], distance[i][j + 1])]
            points = []
            for (x0, y0, v0), (x1, y1, v1) in zip(corners, corners[1:] + corners[:1]):
                if (v0 >= level) != (v1 >= level):
                    t = (level - v0) / (v1 - v0)
                    points += [x0 + t * (x1 - x0), y0 + t * (y1 - y0)]
            out += [points[k:k + 4] for k in range(0, len(points) - 3, 4)]
    return out


def map_drawing(r: DesignResult) -> dict:
    """Regions and edges of the gain map in gain units."""
    d = r.solution.value
    if d is None:
        return {}
    m, limit = d.design.map, d.design.sensitivity_limit
    out = {
        "kpMax": m.kp[-1], "kdMax": m.kd[-1],
        "stable": _region(m.kp, m.kd, m.distance, 0.0),
        "within": _region(m.kp, m.kd, m.distance, 1.0 / limit),
        "calm": _region(m.kp, m.kd, m.distance, 1.0 / CALM) if limit > CALM else [],
        "statedEdge": [], "kpLimit": d.design.kp_limit,
        "derivativeSlope": 0.25 * d.design.integral_time,
        "ridge": [{"x": g.kp, "y": g.kd} for g in d.design.ridge],
    }
    if d.stated_map is not None:
        out["statedEdge"] = _edge(m.kp, m.kd, d.stated_map.distance, 0.0)
    return out


# -- curves ------------------------------------------------------------------------------------


def nyquist(report: LoopReport | None) -> list[dict]:
    """``L(i omega)`` for the positive frequencies, thinned where it hardly moves."""
    if report is None:
        return []
    out, last = [], None
    for z in report.loop:
        size = abs(z)
        if size > 12.0:
            z = z / size * 12.0               # far outside the drawing: only its direction counts
        if last is None or abs(z - last) > 0.012 * max(1.0, abs(z)):
            out.append({"x": z.real, "y": z.imag})
            last = z
    return out


def response(d: PitchDesign, report: LoopReport | None) -> dict:
    """The step response inside the chart's window, in degrees."""
    if report is None:
        return {"theta": [], "delta": []}
    inside = [i for i, t in enumerate(report.time) if t <= d.window * (1.0 + 1e-9)]
    # the start is where a fast loop does everything: keep it in full
    keep, stride = [], max(1, len(inside) // CHART_POINTS)
    for i in inside:
        if i < 60 or i % stride == 0 or i == inside[-1]:
            keep.append(i)
    scale = math.degrees(d.step)
    return {"theta": [{"x": report.time[i], "y": scale * report.theta[i]} for i in keep],
            "delta": [{"x": report.time[i], "y": scale * report.delta[i]} for i in keep]}


# -- rows --------------------------------------------------------------------------------------


def _factor(v: float | None) -> str:
    return "—" if v is None else ("none" if math.isinf(v) else f"{v:.3g}")


def loop_row(key: str, label: str, report: LoopReport | None) -> dict:
    """One line of the comparison table; every cell is text."""
    row = {"key": key, "label": label, "stable": report is None or report.margins.stable}
    if report is None:
        return row | dict.fromkeys(("kp", "ki", "kd", "ms", "gm", "pm", "delay", "overshoot",
                                    "settles"), "—")
    g, m = report.gains, report.margins
    return row | {
        "kp": "—" if g is None else f"{g.kp:.3g}",
        "ki": "—" if g is None else f"{g.ki:.3g}",
        "kd": "—" if g is None else f"{g.kd:.3g}",
        "ms": f"{m.sensitivity:.2f}" if m.stable else "unstable",
        # an airframe that needs the loop also has a smallest gain
        "gm": (f"{m.gain_down:.2g}–" if m.gain_down else "") + _factor(m.gain_up),
        "pm": "—" if m.phase is None else f"{math.degrees(m.phase):.0f}",
        "delay": "—" if m.delay is None else f"{1000.0 * m.delay:.3g}",
        "overshoot": "—" if report.overshoot is None else f"{100.0 * report.overshoot:.0f}",
        "settles": "—" if not m.stable else (
            "later" if report.settling_time is None else f"{report.settling_time:.3g}")}


def loop_rows(r: DesignResult, picked: LoopReport | None) -> list[dict]:
    d = r.solution.value
    if d is None:
        return []
    rows = [loop_row("stated", "Gains of Pitch Control", d.stated),
            loop_row("design", "This design", d.designed)]
    if picked is not None:
        rows.append(loop_row("picked", "Picked on the map", picked))
    return rows + [loop_row("nichols", "Ziegler–Nichols rule", d.nichols),
                   loop_row("lqr", "LQR of Pitch Control", d.lqr)]


def gains_text(g: PidGains | None) -> str:
    return "" if g is None else f"K_p {g.kp:.3g} · K_i {g.ki:.3g} /s · K_d {g.kd:.3g} s"


def _row(key, label, value, unit="", note=""):
    text = value if isinstance(value, str) else (
        "Unresolved" if value is None else f"{value:.4g}")
    return {"key": key, "label": label, "rowValue": text, "unit": unit, "note": note}


def result_rows(r: DesignResult) -> list[dict]:
    d = r.solution.value
    if d is None:
        return []
    own = max(d.design.plant.a.shape)
    rows = [
        _row("behind", "The loop is closed through",
             "DC servo" if d.motor == "servo" else "stated actuator", "",
             f"{own} states with the airframe"),
        _row("integral_time", "Integral time  T_i", d.design.integral_time, "s", "stated"),
        _row("limit", "Largest sensitivity allowed  M_s", d.design.sensitivity_limit, "",
             "the Nyquist curve stays 1/M_s away from −1"),
        _row("kp_limit", "K_p that fills the deflection limit", d.design.kp_limit, "°/°",
             "δ_max divided by the attitude step"),
    ]
    if d.critical is not None:
        rows += [_row("critical_gain", "Critical gain  k_c", d.critical[0], "°/°",
                      "K_p alone, with no K_i or K_d, oscillates here"),
                 _row("critical_period", "Critical period  T_c", d.critical[1], "s")]
    if d.designed is not None:
        g, m = d.designed.gains, d.designed.margins
        guaranteed = math.degrees(2.0 * math.asin(0.5 / m.sensitivity))
        rows += [
            _row("kp", "Designed  K_p", g.kp, "°/°"),
            _row("ki", "Designed  K_i", g.ki, "1/s"),
            _row("kd", "Designed  K_d", g.kd, "s"),
            _row("ms", "Its sensitivity  M_s", m.sensitivity, "",
                 f"largest at {m.sensitivity_at / math.tau:.3g} Hz"),
            _row("phase_floor", "Phase margin M_s guarantees", guaranteed, "°",
                 "2 asin(1/(2 M_s)); the margin found can only be larger"),
            _row("first_command", "First command of the step",
                 math.degrees(g.kp * d.step), "°", "K_p times the attitude step"),
            _row("rate", "Largest panel rate, linear", math.degrees(d.designed.peak_rate * d.step),
                 "°/s", f"the actuator gives {math.degrees(d.rate_limit):.0f}°/s at most"),
        ]
    return rows


# -- teaching text -----------------------------------------------------------------------------


def equations(r: DesignResult) -> list[dict]:
    d = r.solution.value
    if d is None:
        return []
    g = None if d.designed is None else d.designed.gains
    m = None if d.designed is None else d.designed.margins
    out = [
        {"title": "The loop, cut at the controller's output",
         "equation": "L(s) = (K_p + K_i/s + K_d s) G(s),   K_i = K_p/T_i",
         "source": "G: from the nose-up command to the attitude, actuator included; the "
                   "derivative acts on the measured rate, which is s θ",
         "substituted": "no gains keep the limit" if g is None else gains_text(g)},
        {"title": "How close to instability",
         "equation": "M_s = max |1/(1 + L(iω))| = 1 / (shortest distance from L to −1)",
         "source": "Åström & Murray, Feedback Systems v2.10b, §9.3 and §11.3; a distance of "
                   "0.5–0.8 (M_s 2–1.25) is called reasonable there",
         "substituted": "—" if m is None else f"M_s = {m.sensitivity:.3g}, distance "
                        f"{1.0 / m.sensitivity:.3g}, at {m.sensitivity_at / math.tau:.3g} Hz"},
        {"title": "What a sensitivity limit guarantees",
         "equation": "g_m ≥ M_s/(M_s − 1),   φ_m ≥ 2 asin(1/(2 M_s))",
         "source": "the Nyquist curve stays outside a circle of radius 1/M_s about −1 "
                   "(M_s = 2 gives 30°: Feedback Systems, exercise 12.5)",
         "substituted": "—" if m is None else
                        f"g_m ≥ {m.sensitivity / max(1e-9, m.sensitivity - 1.0):.3g}, φ_m ≥ "
                        f"{math.degrees(2.0 * math.asin(0.5 / m.sensitivity)):.3g}°; found: "
                        f"{_factor(m.gain_up)}, "
                        + ("—" if m.phase is None else f"{math.degrees(m.phase):.3g}°")},
        {"title": "The design rule",
         "equation": "maximise K_i   subject to   M_s ≤ limit,  K_p θ_step ≤ δ_max,  T_d ≤ T_i/4",
         "source": "Åström & Hägglund, Advanced PID Control, §6.8 (integral gain under an M_s "
                   "limit); T_i is stated, so the largest K_i is the largest K_p; at that K_p "
                   "the K_d with the lowest M_s",
         "substituted": "—" if g is None else f"K_p held by the {d.design.limited_by} limit"},
    ]
    if d.critical is not None:
        k, t = d.critical
        out.append({
            "title": "The Ziegler–Nichols rule beside it",
            "equation": "K_p = 0.6 k_c,   T_i = 0.5 T_c,   T_d = 0.125 T_c",
            "source": "Feedback Systems, Table 10.1b; the book warns that these loops lack "
                      "robustness",
            "substituted": f"k_c = {k:.3g}, T_c = {t:.3g} s; "
                           + gains_text(d.nichols.gains)})
    if d.motor == "servo":
        out.append({
            "title": "What the servo adds to G",
            "equation": "J δ″ = T_s [K (δ_c − δ) − K_v δ′ − δ′/ω₀] − H_α α − H_δ δ",
            "source": "the DC servo of Actuators without its limits and deadband (AER-11 M7)",
            "substituted": "dashed line on the map: the stable region behind the stated actuator"})
    return out


def assumptions() -> list[dict]:
    return [
        {"text": "One flight condition and one burn instant.",
         "consequence": "Speed and mass change in flight and move the map. Check the gains on "
                        "Controlled Flight, where the scheduled PID follows the change."},
        {"text": "A linear loop: no rate, deflection or current limit and no deadband.",
         "consequence": "A large step can saturate the actuator and then the loop is slower or "
                        "unstable. Pitch Control plays the response with the limits."},
        {"text": "M_s has a limit that you choose.",
         "consequence": "A small limit gives a calm, slow loop; a large one a fast loop with "
                        "little room for errors in the model."},
        {"text": "The integral time is stated.",
         "consequence": "A long one leaves a slow tail in the attitude; a short one raises the "
                        "overshoot. The rule does not choose it."},
        {"text": "Rigid airframe, perfect sensors, no computing delay.",
         "consequence": "The delay margin says how much delay the loop would bear; bending modes "
                        "would need their own check."},
    ]


def diagnostics(solution: Solution) -> list[dict]:
    tone = {Severity.ERROR: "error", Severity.WARNING: "warning"}
    return [{"code": d.code, "message": d.message, "tone": tone.get(d.severity, "info")}
            for d in solution.diagnostics]
