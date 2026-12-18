"""Presentation of the AER-9 three-axis flights: views, rows, curves, teaching text.

Everything numeric comes from ``engineering.vehicle.three_axis``; this module
formats it, turns it into the two drawing frames (seen from behind, and seen
along the command) and thins it. A run becomes an :class:`AxisView` as soon as
it lands and its samples are dropped. Degrees appear here and above only.

Screen convention of both drawings: the viewer stands behind the vehicle and
looks forward, so right on the screen is body ``-y``, up is body ``+z`` and a
positive roll turns clockwise.
"""

from __future__ import annotations

import bisect
import dataclasses
import math
from collections.abc import Iterator
from dataclasses import dataclass, field

from rocketforge.core.result import Severity
from rocketforge.engineering.vehicle import AxisRun, ThreeAxisInputs, Vehicle, fly_axes, roll_loop
from rocketforge.engineering.vehicle.controlled_flight import LAG_STEPS, LQR, PID, PID_SCHEDULED
from rocketforge.engineering.vehicle.three_axis import (
    AIRFRAME,
    COUPLING_POINTS,
    PANEL_ANGLES,
    PITCH,
    PITCH_YAW,
    SEARCH_CORNERS,
    THREE_AXIS,
    coupled_growth,
    critical_roll_rate,
    design_plane,
    unmix,
    used_roll_inertia,
)

from .controlled_flight_service import FRAME_COUNT, _deg, _envelope, _row, _text

__all__ = [
    "AxisCase",
    "AxisView",
    "CURVE_KEYS",
    "DesignLoop",
    "FRAME_COUNT",
    "LABELS",
    "LAW_LABELS",
    "assumptions",
    "comparison_rows",
    "command_curves",
    "coupling_curves",
    "curves",
    "design_loop",
    "diagnostics",
    "drawing",
    "effector_curves",
    "duration",
    "equations",
    "fly",
    "frame_at",
    "guides",
    "outcome",
    "roll_mode",
    "run_rows",
    "trajectory",
    "view",
]

LABELS = {AIRFRAME: "Airframe alone", PITCH: "Pitch", PITCH_YAW: "Pitch and yaw",
          THREE_AXIS: "Pitch, yaw and roll"}
LAW_LABELS = {PID: "PID", PID_SCHEDULED: "PID, scheduled", LQR: "LQR"}
#: Charts with one line per flight; the other charts follow the selected flight.
CURVE_KEYS = ("pointing", "rollRate")
GROWTH_POINTS = 120


@dataclass(frozen=True, slots=True)
class AxisCase:
    """Everything the flights were asked."""

    question: tuple
    vehicle: Vehicle
    inputs: object                     # FlightInputs with this page's disturbances
    control_result: object
    pitch_result: object
    axes: ThreeAxisInputs

    @property
    def control(self):
        return self.control_result.solution.value

    @property
    def pitch(self):
        return self.pitch_result.solution.value

    @property
    def actuator(self):
        return self.control_result.inputs.actuator

    @property
    def fins(self) -> bool:
        return self.pitch.model.effector == "fins"


@dataclass(frozen=True, slots=True)
class DesignLoop:
    """The coupled and the roll loop at the Pitch Control design point."""

    critical: float | None
    growth: tuple[dict, ...]
    roll: object | None                # RollLoop
    inertia_ratio: float


@dataclass(frozen=True, slots=True)
class AxisView:
    """A landed flight without its samples."""

    key: str
    run: AxisRun
    frames: tuple[dict, ...] = ()
    times: tuple[float, ...] = ()
    path: tuple[dict, ...] = ()
    trail: tuple[dict, ...] = ()       # the nose seen along the command, degrees
    curves: dict = field(default_factory=dict)

    @property
    def flown(self) -> bool:
        return self.run.flight is not None


def fly(case: AxisCase) -> Iterator[AxisView]:
    for run in fly_axes(case.vehicle, case.inputs, case.control, case.pitch, case.actuator,
                        case.axes):
        yield view(run, case)


def design_loop(case: AxisCase) -> DesignLoop:
    pitch = case.pitch
    a = design_plane(case.control, pitch, case.axes)
    ratio = used_roll_inertia(case.vehicle, case.inputs) / pitch.model.inertia
    critical = critical_roll_rate(a, ratio, pitch.lag)
    top = SEARCH_CORNERS / pitch.lag
    if critical:
        top = min(top, 2.0 * critical)
    growth = tuple({"x": math.degrees(top * i / GROWTH_POINTS),
                    "y": coupled_growth(a, ratio, top * i / GROWTH_POINTS)}
                   for i in range(GROWTH_POINTS + 1))
    return DesignLoop(critical, growth,
                      roll_loop(case.vehicle, case.inputs, case.control, pitch, case.axes.roll),
                      ratio)


# -- drawing frames -------------------------------------------------------------------


def _nose_in_command(s) -> tuple[float, float]:
    """``(right, up)`` in rad: where the nose points, seen along the command and fixed in space.

    The stored errors are body components; turning them back by the roll angle (the negative
    twist) removes the spin of the body from the picture.
    """
    c, sn = math.cos(s.roll_error), math.sin(s.roll_error)
    up = c * s.pitch_error - sn * s.yaw_error
    left = c * s.yaw_error + sn * s.pitch_error
    return left, -up


def _settled(value: float) -> float:
    """Round-off in a flight that nothing rolls reads as zero."""
    return 0.0 if abs(value) < 1e-6 else value


def _frame(s, top_side: float, full_bar: float) -> dict:
    right, up = _nose_in_command(s)
    fins = len(s.deflections) == 4
    d_pitch, d_yaw, d_roll = (unmix(s.deflections)[:3] if fins
                              else (*s.deflections, 0.0) if s.deflections else (0.0, 0.0, 0.0))
    return {"t": s.time, "drift": -s.crossrange, "z": s.altitude, "x": s.x,
            "right": math.degrees(right), "up": math.degrees(up), "error": s.error,
            "roll": 0.0 - _settled(s.roll_error), "rollRate": _settled(s.roll_rate), "speed": s.airspeed, "mach": s.mach,
            "q": s.dynamic_pressure, "alpha": s.total_alpha, "thrusting": s.thrust > 0.0,
            "active": s.active, "limited": s.limited, "onRail": s.on_rail,
            "fullBar": full_bar, "panels": list(s.deflections), "wanted": list(s.wanted),
            "dPitch": d_pitch, "dYaw": d_yaw, "dRoll": d_roll,
            # the lateral control force in the screen frame of the body, shares of its largest
            "forceRight": -s.control_y / top_side, "forceUp": s.control_z / top_side}


def view(run: AxisRun, case: AxisCase) -> AxisView:
    f = run.flight
    if f is None:
        return AxisView(run.mode, run)
    samples = f.samples
    start, end = run.window or (samples[-1].time, samples[-1].time)
    window = [s for s in samples if start <= s.time <= end and not s.on_rail]
    deg = math.degrees
    out = {"pointing": _envelope([(s.time, deg(s.error)) for s in window]),
           "rollRate": _envelope([(s.time, deg(_settled(s.roll_rate))) for s in window])}
    if run.mode != AIRFRAME and window:
        count = len(window[0].deflections)
        out["effectors"] = [_envelope([(s.time, deg(s.deflections[k])) for s in window])
                            for k in range(count)]
        parts = [(s.time, *(unmix(s.wanted)[:3] if count == 4 else (*s.wanted, 0.0)))
                 for s in window]
        out["commands"] = [_envelope([(p[0], deg(p[k])) for p in parts]) for k in (1, 2, 3)]
    if run.coupling:
        top = SEARCH_CORNERS / case.pitch.lag
        out["flown"] = [{"x": p.time, "y": deg(p.roll_rate)} for p in run.coupling]
        out["critical"] = [{"x": p.time, "y": deg(top if p.critical is None else p.critical)}
                           for p in run.coupling]
    times = [s.time for s in samples]
    picked = sorted({min(bisect.bisect_left(times, times[-1] * i / (FRAME_COUNT - 1)),
                         len(samples) - 1) for i in range(FRAME_COUNT)})
    shown = [samples[i] for i in picked]
    top_side = max([math.hypot(s.control_y, s.control_z) for s in shown] + [1e-12])
    trail = []
    for s in shown:
        if start <= s.time <= end and not s.on_rail:
            right, up = _nose_in_command(s)
            trail.append({"t": s.time, "x": deg(right), "y": deg(up)})
    return AxisView(
        run.mode, dataclasses.replace(run, flight=dataclasses.replace(f, samples=())),
        tuple(_frame(s, top_side, run.peak_deflection) for s in shown), tuple(s.time for s in shown),
        tuple({"x": -s.crossrange, "z": s.altitude} for s in shown), tuple(trail), out)


def frame_at(v: AxisView, t: float) -> dict | None:
    """The stored frame nearest to ``t``; after the flight's end, its last one."""
    if not v.frames:
        return None
    i = bisect.bisect_left(v.times, t)
    if i >= len(v.times):
        return v.frames[-1]
    if i > 0 and t - v.times[i - 1] < v.times[i] - t:
        i -= 1
    return v.frames[i]


def duration(views) -> float:
    return max((v.times[-1] for v in views if v.times), default=0.0)


def trajectory(views) -> dict:
    """Height over drift for every flight; positive drift is to the right of the launch."""
    flown = [v for v in views if v.path]
    if not flown:
        return {}
    xs = [p["x"] for v in flown for p in v.path] + [0.0]
    zs = [p["z"] for v in flown for p in v.path] + [1.0]
    return {"paths": [{"runKey": v.key, "points": list(v.path)} for v in flown],
            "xMin": min(xs), "xMax": max(xs), "zMax": max(zs)}


def drawing(case: AxisCase) -> dict:
    """What the two body views need and what does not change in a flight."""
    m = case.pitch.model
    moving = case.vehicle.fin_sets[case.control.surface.fin_index]
    fixed = [f.count for i, f in enumerate(case.vehicle.fin_sets)
             if not case.fins or i != case.control.surface.fin_index]
    return {"effector": m.effector, "fins": case.fins,
            "panelAngles": list(PANEL_ANGLES), "limit": case.pitch.deflection_limit,
            "spanRatio": moving.span / (case.vehicle.reference_diameter / 2.0),
            "fixedFins": max(fixed, default=0)}


# -- rows -------------------------------------------------------------------------------


def _peaks(run: AxisRun):
    """Formats extremes. A flight that ended early gives only a lower bound."""
    bound = "" if run.flight is not None and run.flight.completed else "≥ "
    return lambda text: text if text == "—" else bound + text


def outcome(run: AxisRun) -> tuple[str, str]:
    if run.flight is None:
        return ("not possible here" if any(
            d.code == "ROLL_NOT_CONTROLLABLE" for d in run.diagnostics) else "not modelled",
            "neutral")
    if run.lost_at is not None:
        return f"lost control at {run.lost_at:.3g} s", "error"
    if not run.flight.completed:
        return "stopped: outside the model", "warning"
    if any(d.severity is Severity.WARNING for d in run.diagnostics):
        return "apogee, with warnings", "warning"
    return "apogee", "success"


def comparison_rows(views) -> list[dict]:
    rows = []
    for v in views:
        r, f = v.run, v.run.flight
        words, tone = outcome(r)
        complete = f is not None and f.completed
        steered = v.key != AIRFRAME and f is not None
        peak = _peaks(r)
        rows.append({
            "runKey": v.key, "runLabel": LABELS[v.key], "outcome": words, "tone": tone,
            "apogee": f"{f.apogee:.0f}" if complete else "—",
            "drift": str(round(-f.apogee_crossrange)) if complete else "—",
            "maxError": peak(_deg(r.max_error)),
            "burnoutError": _deg(r.burnout_error, 2),
            "rollRate": peak(_deg(r.max_roll_rate and _settled(r.max_roll_rate))),
            "qAlpha": peak(_text(None if r.max_q_alpha is None
                                 else math.degrees(r.max_q_alpha) / 1000.0)),
            "peakDeflection": peak(_deg(r.peak_deflection)) if steered else "—",
            "limited": f"{100.0 * r.limited_share:.2g}" if steered else "—"})
    return rows


def run_rows(v: AxisView) -> list[dict]:
    r, f = v.run, v.run.flight
    if f is None:
        return []
    peak = _peaks(r)

    def at(t):
        return "" if t is None else f"at t = {t:.3g} s"

    unresolved = "Unresolved"
    rows = [
        _row("outcome", "How the flight ended", outcome(r)[0]),
        _row("apogee", "Apogee above the site", f.apogee if f.completed else unresolved, "m",
             "" if f.completed else "partial flight: not reported"),
        _row("downrange", "Downrange at apogee",
             f.apogee_downrange if f.completed else unresolved, "m"),
        _row("drift", "Drift at apogee",
             -f.apogee_crossrange if f.completed else unresolved, "m",
             "positive: right of the launch direction"),
        _row("window", "Control window", "none" if r.window is None
             else f"{r.window[0]:.3g} – {r.window[1]:.3g}", "s",
             "off the rail, q at least 1 % of its peak; for a thrust vector also thrust at "
             "least 10 % of its peak"),
        _row("max_error", "Largest pointing error", peak(_deg(r.max_error, 4)), "°",
             at(r.max_error_time)),
        _row("burnout_error", "Pointing error at burnout", _deg(r.burnout_error, 4), "°"),
        _row("roll_rate", "Largest roll rate  |p|", peak(_deg(r.max_roll_rate and _settled(r.max_roll_rate))), "°/s"),
        _row("turned", "Turned about its axis", "—" if r.turned is None
             else f"{round(r.turned / math.tau, 2) + 0.0:.2f}", "turns", "over the control window; positive clockwise seen from behind"),
        _row("q_alpha", "Largest  q α", peak(_text(None if r.max_q_alpha is None
             else math.degrees(r.max_q_alpha) / 1000.0, 4)), "kPa·°",
             "measures the bending load, with the total angle of attack; "
             + at(r.max_q_alpha_time)),
    ]
    if r.max_roll_error is not None:
        rows.insert(8, _row("roll_error", "Largest roll error", peak(_deg(r.max_roll_error, 4)),
                            "°"))
    if v.key == AIRFRAME:
        return rows
    critical = [p.critical for p in r.coupling if p.critical is not None]
    if r.coupling:
        rows.append(_row("critical", "Least critical roll rate", _deg(min(critical), 4)
                         if critical else "none found", "°/s" if critical else "",
                         f"over {len(r.coupling)} instants of this flight"))
    if r.roll_damping is not None:
        rows.append(_row("roll_damping", "Least damping of the roll loop  ζ", r.roll_damping, "",
                         at(r.roll_damping_time)))
    rows += [
        _row("deflection", "Largest deflection, any effector",
             peak(_deg(r.peak_deflection, 4)), "°"),
        _row("travel", "Travel of all effectors  Σ|Δδ|", peak(_deg(r.travel, 4)), "°"),
        _row("limited", "Time at an actuator limit", 100.0 * r.limited_share, "%",
             "of the time the controllers act"),
    ]
    if r.peak_hinge is not None:
        rows += [
            _row("hinge", "Largest hinge moment, one panel", peak(_text(r.peak_hinge, 4)), "N·m"),
            _row("panel_angle", "Largest angle on a panel  |α + δ|",
                 peak(_deg(r.peak_panel_angle, 4)), "°")]
    return rows


def diagnostics(v: AxisView) -> list[dict]:
    tone = {Severity.ERROR: "error", Severity.WARNING: "warning"}
    return [{"code": d.code, "message": d.message, "tone": tone.get(d.severity, "info")}
            for d in v.run.diagnostics]


# -- charts -----------------------------------------------------------------------------


def curves(views) -> dict:
    """One line per flight: pointing error and roll rate."""
    return {key: [{"runKey": v.key, "label": LABELS[v.key], "points": v.curves[key]}
                  for v in views if v.flown and v.curves[key]] for key in CURVE_KEYS}


def effector_curves(v: AxisView | None) -> list[dict]:
    if v is None or "effectors" not in v.curves:
        return []
    names = ([f"panel {k + 1}" for k in range(4)] if len(v.curves["effectors"]) == 4
             else ["gimbal, pitch", "gimbal, yaw"])
    return [{"label": n, "points": p} for n, p in zip(names, v.curves["effectors"])]


def command_curves(v: AxisView | None) -> list[dict]:
    if v is None or "commands" not in v.curves:
        return []
    shown = {PITCH: 1, PITCH_YAW: 2, THREE_AXIS: 3}[v.key]
    return [{"label": n, "points": p}
            for n, p in list(zip(("pitch", "yaw", "roll"), v.curves["commands"]))[:shown]]


def coupling_curves(v: AxisView | None) -> list[dict]:
    if v is None or "flown" not in v.curves:
        return []
    return [{"label": "critical", "points": v.curves["critical"]},
            {"label": "flown  |p|", "points": v.curves["flown"]}]


def guides(views) -> list[dict]:
    for v in views:
        if v.flown:
            for e in v.run.flight.events:
                if e.key == "burnout":
                    return [{"value": e.time, "axis": "x", "label": "burnout"}]
    return []


# -- teaching text ------------------------------------------------------------------------


def roll_mode(loop) -> str:
    """The frozen roll loop in words: its oscillation, or its slowest decay without one."""
    if loop.ratio is None or loop.ratio > 0.9999:
        return f"no oscillation, slowest pole {loop.growth:.3g} /s"
    return f"least damped mode ζ = {loop.ratio:.2g} at {loop.frequency:.3g} rad/s"


def equations(case: AxisCase | None, loop: DesignLoop | None, views) -> list[dict]:
    if case is None or loop is None:
        return []
    a, axes = case.pitch, case.axes
    m, deg = a.model, math.degrees
    roll = loop.roll
    gains = axes.roll
    rows = [
        {"title": "Four panels, three commands" if case.fins else "One gimbal, two commands",
         "equation": ("δ_k = δ_roll + cos φ_k δ_pitch − sin φ_k δ_yaw" if case.fins else
                      "F = T (cos δ_p cos δ_y, cos δ_p sin δ_y, sin δ_p)"),
         "source": ("the panels sit at φ_k = 0°, 90°, 180°, 270°. Pitch moves panels 1 and 3, "
                    "yaw 2 and 4, roll all four (decision T4; the same sharing as US 5,088,658)"
                    if case.fins else "the thrust line passes through the axis, so no gimbal "
                                      "angle rolls the vehicle (decision T3)"),
         "substituted": f"limit of each {'panel' if case.fins else 'gimbal angle'} "
                        f"±{deg(a.deflection_limit):.3g}°"},
        {"title": "The pointing error does not see roll",
         "equation": "e = angle(nose, command),  split on the body's y and z",
         "source": "swing and twist: the rest of the rotation is a turn about the axis, the roll "
                   "error (Dobrowolski, arXiv:1506.05481, §2.2)",
         "substituted": "the command turns from the rail to "
                        f"{deg(axes.autopilot.program.final):.4g}°, always in the launch plane"},
        {"title": "Pitch and yaw use one law",
         "equation": ("δ_c = −K [θ − θ_c, α, ω, δ]" if axes.law == LQR else
                      "u = s (K_p e − K_d ω) + i" if axes.law == PID_SCHEDULED else
                      "u = K_p e − K_d ω + i"),
         "source": "the law of Pitch Control, twice: the vehicle is the same in both planes",
         "substituted": ("K = [" + ", ".join(f"{k:.3g}" for k in a.lqr_gain) + "]"
                         if axes.law == LQR else
                         f"K_p = {a.pid.kp:g}, K_i = {a.pid.ki:g} /s, K_d = {a.pid.kd:g} s")},
    ]
    if roll is not None and gains is not None:
        rows += [
            {"title": "The roll equation",
             "equation": "p′ = L_δ δ_roll − L_p p",
             "source": "the canted-fin moment and the roll damping of AER-6b, over I_x",
             "substituted": f"at the design point L_δ = {roll.effectiveness:.0f} /s², "
                            f"L_p = {roll.damping:.4g} /s"},
            {"title": "Roll control",
             "equation": "u = s_φ (K_φ e_φ − K_ω p) + i,  |δ_roll| ≤ its limit",
             "source": "stated gains. Roll takes its deflection first; pitch and yaw share the "
                       "rest (decision T6)",
             "substituted": f"K_φ = {gains.kp:g}, K_i = {gains.ki:g} /s, K_ω = {gains.kd:g} s, "
                            f"limit {deg(axes.roll_limit):.3g}°; {roll_mode(roll)}"},
        ]
    critical = "none found" if loop.critical is None else f"{deg(loop.critical):.4g}°/s"
    rows += [
        {"title": "Roll couples pitch and yaw",
         "equation": "z′ = (A − i p D) z,  z = z_y + i z_z",
         "source": "A is one closed plane of Pitch Control. D is 1 for attitude and angle of "
                   "attack, 1 − I_x/I for the rate and 0 for panel and integral, which turn with "
                   "the body (decision T9)",
         "substituted": f"I_x/I = {loop.inertia_ratio:.3g}; critical roll rate at the design "
                        f"point: {critical}"},
        {"title": "Why a lag turns pitch into yaw",
         "equation": "lag angle ≈ arctan(|p| τ)",
         "source": "while the panel moves, the body turns on: the force points where the panel "
                   "was asked to push a moment ago",
         "substituted": f"τ = {1000.0 * a.lag:.3g} ms"
                        + "".join(
                            f"; {LABELS[v.key].lower()}: up to "
                            f"{deg(math.atan(v.run.max_roll_rate * a.lag)):.3g}°"
                            for v in views if v.flown and v.run.max_roll_rate is not None
                            and v.key in (PITCH_YAW, THREE_AXIS))},
        {"title": "Integration",
         "equation": "RK4 with  Δt ≤ min(20 ms, 0.15/ω_fast, 0.15/|p|, τ/5)",
         "source": f"AER-6b's integrator; {LAG_STEPS:g} steps per actuator time constant τ",
         "substituted": "steps: " + (", ".join(
             f"{LABELS[v.key].lower()} {v.run.flight.steps}" for v in views if v.flown) or "—")},
    ]
    return rows


def assumptions() -> list[dict]:
    return [
        {"text": "Perfect sensors on all three axes.",
         "consequence": "Noise, bias and delay lower the damping shown here. A delay acts like "
                        "more lag and lowers the critical roll rate."},
        {"text": "The disturbance is a steady side wind with turbulence and one misalignment "
                 "angle, the same on every fin of the aft set.",
         "consequence": "A thrust misalignment or uneven fins would also push pitch and yaw."},
        {"text": "Canards ahead of fixed fins may not roll the vehicle here.",
         "consequence": "Their wake rolls the tail the other way. NASA tested a free-rolling tail "
                        "for this reason (TP-1316); no relation for a fixed tail is available."},
        {"text": "Small angles between panels and flow; no induced roll.",
         "consequence": "At a large angle of attack a cruciform vehicle rolls by itself. That is "
                        "absent."},
        {"text": "Roll moments are subsonic relations.",
         "consequence": "A flight that rolls stops at Mach 1."},
        {"text": "The roll inertia is one stated number.",
         "consequence": "It falls as propellant burns. A smaller inertia makes roll faster and "
                        "its loop quicker."},
        {"text": "The drag a deflected panel adds is not modelled.",
         "consequence": "The apogee with moving fins is an upper bound."},
        {"text": f"The critical roll rate is solved at about {COUPLING_POINTS} frozen instants.",
         "consequence": "A flown rate below it at every instant is a good sign, not a proof."},
        {"text": "The attitude command stays in the launch plane.",
         "consequence": "The vehicle holds its direction but not its track: the wind still "
                        "carries it sideways."},
        {"text": "Rigid body; bending and sloshing are absent.",
         "consequence": "On a long vehicle they can couple with a fast loop and limit its gains."},
    ]
