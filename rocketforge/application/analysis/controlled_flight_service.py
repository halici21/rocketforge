"""Presentation of the AER-8 controlled flights: views, rows, curves, teaching text.

Everything numeric comes from ``engineering.vehicle.controlled_flight``; this
module formats it and thins it for drawing. A flight of the large example holds
about 15 000 samples, so a run is turned into a :class:`RunView` as soon as it
lands and its samples are dropped. Labels use plain underscore notation for
``Notation.rich``. Degrees appear here and above only.
"""

from __future__ import annotations

import bisect
import dataclasses
import math
from collections.abc import Iterator
from dataclasses import dataclass, field

from rocketforge.core.result import Severity
from rocketforge.engineering.vehicle import (
    AutopilotInputs,
    ControlledRun,
    Vehicle,
    fly_controllers,
)
from rocketforge.engineering.vehicle.controlled_flight import (
    CONTROLLERS,
    LAG_STEPS,
    LOOP_POINTS,
    LQR,
    LQR_SCHEDULED,
    PID,
    PID_SCHEDULED,
    TABLE_ROWS,
    THRUST_FRACTION,
    UNCONTROLLED,
)
from rocketforge.engineering.vehicle.flight import ALPHA_CHECK_Q_FRACTION

from . import pitch_control_service
from .motor_choice import motor_note

__all__ = [
    "CURVE_KEYS",
    "ControlledCase",
    "FRAME_COUNT",
    "LABELS",
    "RunView",
    "assumptions",
    "comparison_rows",
    "curves",
    "diagnostics",
    "drawing",
    "duration",
    "equations",
    "fly",
    "frame_at",
    "guides",
    "motor_rows",
    "motor_text",
    "outcome",
    "run_rows",
    "trajectory",
    "view",
]

LABELS = {UNCONTROLLED: "Airframe alone", PID: "PID", PID_SCHEDULED: "PID, scheduled",
          LQR: "LQR", LQR_SCHEDULED: "LQR, gain table"}
CURVE_KEYS = ("attitude", "error", "deflection", "schedule", "damping", "authority")
#: Time buckets of a chart; each keeps its first, lowest, highest and last point.
BUCKETS = 120
#: Frames the player keeps of one flight.
FRAME_COUNT = 600


@dataclass(frozen=True, slots=True)
class ControlledCase:
    """Everything the flights were asked: the upstream results and the stated autopilot."""

    question: tuple
    vehicle: Vehicle
    inputs: object                     # FlightInputs
    control_result: object             # Control Surfaces: .solution, .inputs
    pitch_result: object               # Pitch Control: .solution, .inputs
    autopilot: AutopilotInputs
    motor: object = None               # ServoSpec or StepperSpec of AER-10 (AER-11)

    @property
    def control(self):
        return self.control_result.solution.value

    @property
    def pitch(self):
        return self.pitch_result.solution.value

    @property
    def actuator(self):
        return self.control_result.inputs.actuator


@dataclass(frozen=True, slots=True)
class RunView:
    """A landed flight without its samples: its numbers, its curves and its frames."""

    key: str
    run: ControlledRun                 # its flight holds no samples
    frames: tuple[dict, ...] = ()
    times: tuple[float, ...] = ()      # of the frames
    path: tuple[dict, ...] = ()
    curves: dict = field(default_factory=dict)  # key -> points
    mu_ratio: tuple[float, float] | None = None  # least and largest mu / mu_design

    @property
    def flown(self) -> bool:
        return self.run.flight is not None


def fly(case: ControlledCase) -> Iterator[RunView]:
    """One view per flight, in the engineering order."""
    for run in fly_controllers(case.vehicle, case.inputs, case.control, case.pitch,
                               case.actuator, case.autopilot, case.motor):
        yield view(run, case)


def _envelope(points: list[tuple[float, float]]) -> list[dict]:
    """The curve thinned without losing a peak: per time bucket the first, least, greatest, last."""
    if len(points) <= 4 * BUCKETS:
        return [{"x": x, "y": y} for x, y in points]
    start, width = points[0][0], (points[-1][0] - points[0][0]) / BUCKETS
    out, i = [], 0
    for b in range(BUCKETS):
        end = start + width * (b + 1)
        j = i
        while j < len(points) and (points[j][0] < end or b == BUCKETS - 1):
            j += 1
        if j > i:
            span = range(i, j)
            keep = {i, j - 1, min(span, key=lambda k: points[k][1]),
                    max(span, key=lambda k: points[k][1])}
            out += [{"x": points[k][0], "y": points[k][1]} for k in sorted(keep)]
        i = j
    return out


def _frames(samples, top_n: float, top_c: float, top_w: float) -> list[dict]:
    return [{"t": s.time, "x": s.x, "z": s.altitude, "theta": s.theta, "gamma": s.flight_path,
             "alpha": s.alpha, "speed": s.airspeed, "mach": s.mach, "q": s.dynamic_pressure,
             "thrusting": s.thrust > 0.0, "command": s.command, "error": s.error,
             "delta": s.deflection, "wanted": s.deflection_command, "active": s.active,
             "limited": s.limited, "reading": s.motor_reading, "counted": s.counted,
             "normalShare": s.normal_force / top_n, "controlShare": s.control_force / top_c,
             "windShare": s.wind / top_w, "wind": s.wind, "xcg": s.x_cg, "xcp": s.x_cp,
             "onRail": s.on_rail} for s in samples]


def view(run: ControlledRun, case: ControlledCase) -> RunView:
    """What the page needs of one flight; the samples are not kept."""
    f = run.flight
    if f is None:
        return RunView(run.controller, run)
    samples = f.samples
    start, end = run.window or (samples[-1].time, samples[-1].time)
    window = [s for s in samples if start <= s.time <= end and not s.on_rail]
    deg = math.degrees
    design = case.pitch.model.effectiveness
    curves = {
        "attitude": _envelope([(s.time, deg(s.theta)) for s in window]),
        "error": _envelope([(s.time, deg(s.error)) for s in window]),
        "deflection": [], "schedule": [], "authority": [],
        "damping": [{"x": p.time, "y": p.damping} for p in run.loop],
        "command": [{"x": s.time, "y": deg(s.command)} for s in window[::max(1, len(window) // 200)]],
    }
    ratios = [abs(s.effectiveness) / design for s in window if s.active and design > 0.0]
    if run.controller != UNCONTROLLED:
        curves["deflection"] = _envelope([(s.time, deg(s.deflection)) for s in window])
        # The share of the full deflection that balances the flown angle of attack.
        curves["authority"] = [{"x": p.time, "y": p.alpha / p.trim_alpha} for p in run.loop
                               if p.trim_alpha]
    if run.controller == PID_SCHEDULED:
        curves["schedule"] = _envelope([(s.time, s.schedule) for s in window if s.active])
        curves["effectiveness"] = _envelope(
            [(s.time, abs(s.effectiveness) / design) for s in window
             if s.active and design > 0.0])
    # Frames evenly spaced in time over this flight, the last sample among them.
    times = [s.time for s in samples]
    picked = sorted({min(bisect.bisect_left(times, times[-1] * i / (FRAME_COUNT - 1)),
                         len(samples) - 1) for i in range(FRAME_COUNT)})
    shown = [samples[i] for i in picked]
    top_n = max([abs(s.normal_force) for s in shown] + [1e-12])
    top_c = max([abs(s.control_force) for s in shown] + [1e-12])
    top_w = max([abs(s.wind) for s in shown] + [1e-12])
    frames = _frames(shown, top_n, top_c, top_w)
    return RunView(
        run.controller, dataclasses.replace(run, flight=dataclasses.replace(f, samples=())),
        tuple(frames), tuple(s.time for s in shown),
        tuple({"x": s.x, "z": s.altitude} for s in shown), curves,
        (min(ratios), max(ratios)) if ratios else None)


def frame_at(v: RunView, t: float) -> dict | None:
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


# -- rows ---------------------------------------------------------------------------


def _text(value, digits=3) -> str:
    """A number for a row. Below 1e-9 in its display unit it is round-off and reads as zero."""
    if value is None:
        return "—"
    if abs(value) < 1e-9:
        return "0"
    return f"{value:.0f}" if abs(value) >= 10 ** digits else f"{value:.{digits}g}"


def _deg(value, digits=3) -> str:
    return _text(None if value is None else math.degrees(value), digits)


def _peaks(run: ControlledRun):
    """Formats the extremes of a flight. One that ended early gives only a lower bound."""
    bound = "" if run.flight is not None and run.flight.completed else "≥ "
    return lambda text: text if text == "—" else bound + text


def _row(key, label, value, unit="", note=""):
    text = value if isinstance(value, str) else _text(value, 4)
    return {"key": key, "label": label, "rowValue": text, "unit": unit, "note": note}


def outcome(run: ControlledRun) -> tuple[str, str]:
    """``(words, tone)`` for how a flight ended."""
    if run.flight is None:
        return "not flown", "warning"
    if run.lost_at is not None:
        return f"lost control at {run.lost_at:.3g} s", "error"
    if not run.flight.completed:
        return "stopped: outside the model", "warning"
    if any(d.severity is Severity.WARNING for d in run.diagnostics):
        return "apogee, with warnings", "warning"
    return "apogee", "success"


def comparison_rows(views) -> list[dict]:
    """One row per controller, in page units."""
    rows = []
    for v in views:
        r, f = v.run, v.run.flight
        words, tone = outcome(r)
        controlled = v.key != UNCONTROLLED
        complete = f is not None and f.completed
        peak = _peaks(r)
        rows.append({
            "runKey": v.key, "runLabel": LABELS[v.key], "outcome": words, "tone": tone,
            "apogee": f"{f.apogee:.0f}" if complete else "—",
            "maxError": peak(_deg(r.max_error)),
            "burnoutError": _deg(r.burnout_error, 2),
            "qAlpha": peak(_text(None if r.max_q_alpha is None
                                 else math.degrees(r.max_q_alpha) / 1000.0)),
            "peakDeflection": peak(_deg(r.peak_deflection)) if controlled and f else "—",
            "travel": peak(_deg(r.travel)) if controlled and f else "—",
            "limited": f"{100.0 * r.limited_share:.2g}" if controlled and f else "—"})
    return rows


def run_rows(v: RunView) -> list[dict]:
    """The numbers of the selected flight."""
    r, f = v.run, v.run.flight
    if f is None:
        return []
    words, _ = outcome(r)
    peak = _peaks(r)

    def at(t):
        return "" if t is None else f"at t = {t:.3g} s"

    rows = [
        _row("outcome", "How the flight ended", words),
        _row("apogee", "Apogee above the site", f.apogee if f.completed else "Unresolved", "m",
             "" if f.completed else "partial flight: not reported"),
        _row("downrange", "Downrange at apogee",
             f.apogee_downrange if f.completed else "Unresolved", "m"),
        _row("max_q", "Maximum dynamic pressure  q_max",
             f.max_q / 1000.0 if f.completed else "Unresolved", "kPa",
             at(f.max_q_time) if f.completed else ""),
        _row("window", "Control window", "none" if r.window is None
             else f"{r.window[0]:.3g} – {r.window[1]:.3g}", "s",
             "off the rail, q at least 1 % of its peak; for a thrust vector also thrust at "
             "least 10 % of its peak"),
        _row("max_error", "Largest attitude error  |θ_c − θ|", peak(_deg(r.max_error, 4)), "°",
             at(r.max_error_time)),
        _row("burnout_error", "Attitude error at burnout", _deg(r.burnout_error, 4), "°"),
        _row("q_alpha", "Largest  q |α|",
             peak(_text(None if r.max_q_alpha is None
                        else math.degrees(r.max_q_alpha) / 1000.0, 4)),
             "kPa·°", "measures the bending load; " + at(r.max_q_alpha_time)),
    ]
    damped = [p for p in r.loop]
    if damped:
        least = min(damped, key=lambda p: p.damping)
        rows.append(_row("damping", "Least damping of the frozen loop  ζ", least.damping, "",
                         at(least.time)))
    if v.key == UNCONTROLLED:
        return rows
    rows += [
        _row("deflection", "Largest deflection  |δ|", peak(_deg(r.peak_deflection, 4)), "°"),
        _row("travel", "Actuator travel  Σ|Δδ|", peak(_deg(r.travel, 4)), "°",
             "what the actuator moves in total: its wear and its energy"
             + ("" if r.motor is None or r.motor.peak_current is not None
                else "; from the step count")),
        _row("limited", "Time at an actuator limit", 100.0 * r.limited_share, "%",
             "of the time the controller acts"),
    ]
    rows += _motor_run_rows(r)
    if v.key == PID_SCHEDULED:
        rows.append(_row("capped", "Time with the schedule at its largest factor",
                         100.0 * r.capped_share, "%"))
    if r.table is not None:
        rows.append(_row("table", "Rows of the gain table", f"{len(r.table.times)}", "",
                         f"t = {r.table.times[0]:.3g} to {r.table.times[-1]:.3g} s"))
    if r.peak_hinge is not None:
        rows += [
            _row("hinge", "Largest hinge moment, one panel", peak(_text(r.peak_hinge, 4)), "N·m"),
            _row("panel_angle", "Largest angle on the panel  |α + δ|",
                 peak(_deg(r.peak_panel_angle, 4)), "°"),
        ]
    return rows


def _motor_run_rows(r: ControlledRun) -> list[dict]:
    m = r.motor
    if m is None:
        return []
    if m.peak_current is not None:
        return [_row("motor_peak", "Largest motor current, one panel", m.peak_current, "A"),
                _row("motor_rms", "Effective motor current (rms)", m.rms_current, "A",
                     "over the time the controller acts; the winding heats with its square")]
    slipped = m.peak_load_angle > math.pi
    return [_row("motor_peak", "Largest load angle",
                 "past 180" if slipped else _deg(m.peak_load_angle), "° el.",
                 "how far the rotor trails its count; at 90° el. its torque is largest, past "
                 "180° el. it slips"),
            _row("motor_lost", "Full steps lost at the end", f"{abs(m.lost_steps)}", "",
                 f"{_deg(abs(m.lost_angle))}° at the panel; the count does not show them")]


def motor_rows(views) -> list[dict]:
    """The same controller with the stated actuator and with the motor, one row each."""
    stated = {v.key: v.run for v in views if v.run.motor is None}
    rows = []
    for v in views:
        m, s = v.run, stated.get(v.key)
        if m.motor is None or s is None:
            continue
        words, tone = outcome(m)

        def pair(value):
            return (_peaks(s)(_deg(value(s))) if s.flight else "—",
                    _peaks(m)(_deg(value(m))) if m.flight else "—")

        error, travel = pair(lambda r: r.max_error), pair(lambda r: r.travel)
        rows.append({"runKey": v.key, "runLabel": LABELS[v.key],
                     "statedOutcome": outcome(s)[0], "motorOutcome": words, "tone": tone,
                     "statedError": error[0], "motorError": error[1],
                     "statedTravel": travel[0], "motorTravel": travel[1],
                     "motorNote": motor_note(m.motor) if m.flight else "—"})
    return rows


def motor_text(v: RunView | None, frame: dict | None) -> str:
    """What the motor of the selected flight does in this frame."""
    if v is None or frame is None or v.run.motor is None:
        return ""
    if v.run.motor.peak_current is not None:
        return f"current {frame['reading']:.2f} A"
    angle = math.degrees(frame["reading"])
    return (f"load angle {angle:.0f}° el." if abs(angle) <= 180.0 else
            f"slipped · count {math.degrees(frame['counted']):.2f}°")


def diagnostics(v: RunView) -> list[dict]:
    tone = {Severity.ERROR: "error", Severity.WARNING: "warning"}
    return [{"code": d.code, "message": d.message, "tone": tone.get(d.severity, "info")}
            for d in v.run.diagnostics]


# -- drawing ------------------------------------------------------------------------


def curves(views) -> dict:
    """``{chart: [series]}``; a series carries its controller's key for the colour."""
    out = {k: [] for k in CURVE_KEYS}
    flown = [v for v in views if v.flown]
    for v in flown:
        for key in ("attitude", "error", "deflection", "damping", "authority"):
            if v.curves[key]:
                out[key].append({"runKey": v.key, "label": LABELS[v.key], "dashed": False,
                                 "points": v.curves[key]})
        if v.key == PID_SCHEDULED:
            out["schedule"] = [
                {"runKey": v.key, "label": "schedule factor s", "dashed": False,
                 "points": v.curves["schedule"]},
                {"runKey": "effectiveness", "label": "effectiveness μ/μ_design", "dashed": True,
                 "points": v.curves["effectiveness"]}]
    if flown:
        longest = max(flown, key=lambda v: v.times[-1])
        out["attitude"].insert(0, {"runKey": "command", "label": "command θ_c", "dashed": True,
                                   "points": longest.curves["command"]})
    return out


def guides(views) -> list[dict]:
    """Burnout as a dashed time guide."""
    for v in views:
        if v.flown:
            for e in v.run.flight.events:
                if e.key == "burnout":
                    return [{"value": e.time, "axis": "x", "label": "burnout"}]
    return []


def trajectory(views) -> dict:
    """Every path in metres, with one extent for all of them."""
    flown = [v for v in views if v.path]
    if not flown:
        return {}
    xs = [p["x"] for v in flown for p in v.path] + [0.0]
    zs = [p["z"] for v in flown for p in v.path] + [1.0]
    return {"paths": [{"runKey": v.key, "points": list(v.path)} for v in flown],
            "xMin": min(xs), "xMax": max(xs), "zMax": max(zs)}


def drawing(case: ControlledCase) -> dict:
    """The AER-5 side view: hull, control panel or gimbal, and the control station.

    The control force is drawn at the station of the Pitch Control design point.
    """
    return pitch_control_service.drawing(case.vehicle, case.control_result, case.pitch_result)


# -- teaching text ------------------------------------------------------------------


def _motor_equation(case: ControlledCase, views) -> list[dict]:
    m = case.motor
    if m is None or case.pitch.model.effector != "fins":
        return []
    flown = [v for v in views if v.run.motor is not None and v.flown]
    servo = hasattr(m, "stall_torque")
    return [{
        "title": "The motor inside the flight step",
        "equation": ("J δ″ = T_s [clip(K (δ_c − δ) − K_v δ′) − δ′/ω₀] − H(q, M, α, δ)" if servo
                     else "J θ″ = T_a(θ′) sin(N_r (θ_count − θ)) − B θ′ − H(q, M, α, δ)/(η N)"),
        "source": "the motor of Actuators with the hinge moment of the flown instant. The motor is "
                  "integrated in short steps of its own inside each step of the flight (AER-11 "
                  "decision M3)",
        "substituted": "; ".join(f"{LABELS[v.key]}: {motor_note(v.run.motor)}" for v in flown)
                       or "not flown yet"}]


def equations(case: ControlledCase | None, views) -> list[dict]:
    if case is None:
        return []
    a, program, pilot = case.pitch, case.autopilot.program, case.autopilot
    m = a.model
    fins = m.effector == "fins"
    by_key = {v.key: v for v in views}
    deg = math.degrees
    scheduled = by_key.get(PID_SCHEDULED)
    table = by_key[LQR_SCHEDULED].run.table if LQR_SCHEDULED in by_key else None
    ratio = None if scheduled is None else scheduled.mu_ratio

    def least(key):
        v = by_key.get(key)
        if v is None or not v.run.loop:
            return None
        return min(p.damping for p in v.run.loop)

    dampings = ", ".join(f"{LABELS[k]} {least(k):.3g}" for k in CONTROLLERS
                         if least(k) is not None)
    gain = "not solved" if table is None else (
        f"{len(table.times)} rows; K_θ from {table.gains[0][0]:.3g} to {table.gains[-1][0]:.3g}, "
        f"design point {a.lqr_gain[0]:.3g}")
    k_t = pilot.tracking_gain
    out = [
        {"title": "The attitude command",
         "equation": "θ_c(t) = θ_rail until t₀, then toward θ_f at the rate r",
         "source": "a stated program, not a guidance law (decision K3)",
         "substituted": f"θ_rail = {deg(case.inputs.rail_elevation):.4g}°, t₀ = {program.start:g} s, "
                        f"r = {deg(program.rate):.4g}°/s, θ_f = {deg(program.final):.4g}°"},
        {"title": "The control force enters the flight",
         "equation": ("m v′ += Z_δ δ e_n,  I ω′ += Z_δ δ (X_CG − X_δ),  Z_δ = q A C_Nδ(M)" if fins
                      else "m v′ += T sin δ e_n + T (cos δ − 1) e_b,  "
                           "I ω′ += T sin δ (X_CG − X_δ)"),
         "source": "AER-6a's equations with one more force; C_Nδ from AER-4 at the Mach flown"
                   if fins else "AER-6a's equations with the thrust turned by δ at the gimbal",
         "substituted": f"at the design point Z_δ = {m.z_delta:.4g} N/rad, X_δ = {m.x_delta:.4g} m, "
                        f"M_δ = {m.m_delta:.4g} N·m/rad"},
        {"title": "How strongly the control turns the vehicle",
         "equation": "μ(t) = M_δ(t) / I(t)",
         "source": "the pitch acceleration of one radian of deflection; fins gain with q, a "
                   "thrust vector with T, and both as the propellant leaves",
         "substituted": f"μ_design = {m.effectiveness:.4g} /s²"
                        + ("" if ratio is None else
                           f"; flown from {ratio[0]:.3g} to {ratio[1]:.3g} times that")},
        {"title": "Gain scheduling of the PID",
         "equation": "s = min(s_max, μ_design / |μ|),  u = s (K_p e − K_d ω) + i",
         "source": "gains chosen by a measured variable: Åström & Murray, Feedback Systems v2.10b "
                   "§12.5; the ratio of μ is this page's choice (decision K5)",
         "substituted": f"s_max = {pilot.schedule_limit:g}; K_p = {a.pid.kp:g}, K_i = {a.pid.ki:g} /s, "
                        f"K_d = {a.pid.kd:g} s from Pitch Control"},
        {"title": "Integral part with tracking anti-windup",
         "equation": "i′ = s K_i e + k_t (sat(u) − u)",
         "source": "Åström & Murray §10.4: when the command saturates, k_t pulls the integral back",
         "substituted": "k_t not stated: no anti-windup, as in AER-5" if k_t is None else
                        f"k_t = {k_t:g} /s; limit ±{deg(a.deflection_limit):.3g}°"},
        {"title": "LQR with a gain table",
         "equation": "δ_c = −K(t) [θ − θ_c, α, ω, δ]",
         "source": "the Riccati equation of AER-5 solved again along the scheduled PID's flight, "
                   "linear between rows; the Orion launch abort control also reads LQR gains "
                   "from a table (McNamara et al.)",
         "substituted": gain},
        {"title": "The frozen loop",
         "equation": "x′ = A_cl(t₁) x,  ζ = least damping of its modes",
         "source": "the flight stopped at one instant; a slowly changing system follows it, a "
                   "fast one need not (Åström & Murray §7.5)",
         "substituted": "least ζ: " + (dampings or "—")},
        {"title": "Control authority",
         "equation": "|α|_trim = |M_δ / M_α| δ_max,  share = |α| / |α|_trim",
         "source": "the moment balance of AER-4 at each instant; above 1 the full deflection "
                   "cannot balance the wind's moment",
         "substituted": f"δ_max = {deg(a.deflection_limit):.3g}°"},
        {"title": "Integration",
         "equation": "RK4 with  Δt ≤ min(20 ms, 0.15/ω_fast, τ/5)",
         "source": f"AER-6a's integrator; {LAG_STEPS:g} steps per actuator time constant τ",
         "substituted": f"τ = {1000.0 * a.lag:.3g} ms; steps: "
                        + ", ".join(f"{LABELS[v.key]} {v.run.flight.steps}" for v in views
                                    if v.flown)},
    ]
    return out[:2] + _motor_equation(case, views) + out[2:]


def assumptions() -> list[dict]:
    return [
        {"text": "Perfect sensors: attitude, rate, angle of attack and flight condition are known "
                 "exactly and without delay.",
         "consequence": "A real LQR estimates α; noise and delay lower the damping shown here."},
        {"text": "Pitch plane only.",
         "consequence": "Yaw, roll and their coupling are absent. A launch set to 6-DOF is refused."},
        {"text": "The drag a deflected panel adds is not modelled.",
         "consequence": "The apogee with fins is an upper bound; the advisory gives its size."},
        {"text": "Linear control power, fins subsonic only; a canard's downwash on the tail is absent.",
         "consequence": "Fin flights stop before M 1. Canard results are optimistic about the "
                        "moment, because the source gives no interference relation."},
        {"text": "The stated actuator is first order with limits, and always strong enough.",
         "consequence": "The page warns when the hinge moment passes the stated torque; the "
                        "flight goes on as if the panel still moved. A chosen motor stalls or "
                        "slips instead."},
        {"text": "A chosen motor flies the same gains; both panels of the pair move alike.",
         "consequence": "Nothing is retuned for the motor. Its backlash, its winding's warming and a "
                        "falling battery voltage are absent."},
        {"text": "The gain table knows the flight in advance.",
         "consequence": "It is solved along one flight and read by time. A different wind or "
                        "thrust moves the flight away from its table."},
        {"text": "The attitude command is a stated turn, not guidance.",
         "consequence": "Nothing steers toward a position, an orbit or a target."},
        {"text": "Rigid body; bending and sloshing are absent.",
         "consequence": "On a long vehicle they can couple with a fast loop and limit its gains."},
        {"text": f"Control ends where it has no force: q below {100 * ALPHA_CHECK_Q_FRACTION:g} % "
                 f"of its peak, or thrust below {100 * THRUST_FRACTION:g} % of its peak.",
         "consequence": "The extremes are measured inside that window. After burnout a thrust "
                        "vector is idle and the airframe flies alone."},
        {"text": f"The loop is examined frozen at about {LOOP_POINTS} instants; the gain table has "
                 f"{TABLE_ROWS} rows at most.",
         "consequence": "A positive damping at every instant is a good sign, not a proof of "
                        "stability."},
    ]
