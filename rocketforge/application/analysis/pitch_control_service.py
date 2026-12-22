"""Presentation of the AER-5 pitch analysis: rows, curves, frames, teaching text.

Everything numeric comes from ``engineering.vehicle.pitch_control``; this
module only formats it. Labels use plain underscore notation for
``Notation.rich``. Degrees appear here and above only.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

from rocketforge.core.result import Severity, Solution
from rocketforge.engineering.vehicle import (
    PidGains,
    PitchAnalysis,
    ServoSpec,
    StepperSpec,
    Vehicle,
    bryson_weights,
)
from rocketforge.engineering.vehicle.pitch_control import mode_of, pitch_steps

from . import control_surface_service
from .motor_choice import motor_note

__all__ = [
    "PitchInputs",
    "PitchResult",
    "RUNS",
    "assumptions",
    "burn_curves",
    "compute",
    "compute_steps",
    "controller_rows",
    "diagnostics",
    "drawing",
    "equations",
    "frames",
    "model_rows",
    "poles",
    "response_curves",
    "response_rows",
    "run_labels",
]

# (controller, scenario) of the six runs, in the engineering order, with page labels. With a
# motor in the loop four more follow; run_labels() names those that were computed.
RUNS = (("PID", "step", "Step · PID"), ("LQR", "step", "Step · LQR"),
        ("PID, ideal actuator", "step", "Step · PID, ideal actuator"),
        ("open loop", "gust", "Gust · open loop"), ("PID", "gust", "Gust · PID"),
        ("LQR", "gust", "Gust · LQR"))
ZETA_GUIDE = 0.2   # the damping ratio drawn as rays on the pole map


@dataclass(frozen=True, slots=True)
class PitchInputs:
    effector: str
    time: float                       # s
    pid: PidGains
    theta_max: float | None           # rad, LQR acceptable maxima
    alpha_max: float | None
    rate_max: float | None            # rad/s
    delta_max: float | None
    step: float                       # rad
    gust: float                       # m/s
    jet_damping: float | None         # N m s/rad
    motor: ServoSpec | StepperSpec | None = None   # of AER-10, in the loop (AER-11)


@dataclass(frozen=True, slots=True)
class PitchResult:
    question: tuple
    inputs: PitchInputs
    solution: Solution[PitchAnalysis]


def compute(vehicle: Vehicle, control_result, inputs: PitchInputs,
            question: tuple) -> PitchResult:
    steps = compute_steps(vehicle, control_result, inputs, question)
    while True:
        try:
            next(steps)
        except StopIteration as end:
            return end.value


def compute_steps(vehicle: Vehicle, control_result, inputs: PitchInputs,
                  question: tuple) -> Iterator[None]:
    """:func:`compute` with pauses, for a caller that keeps the page alive meanwhile."""
    control = control_result.solution.value
    actuator = control_result.inputs.actuator
    weights = bryson_weights(inputs.theta_max if inputs.theta_max else math.inf,
                             inputs.alpha_max, inputs.rate_max,
                             inputs.delta_max if inputs.delta_max else math.inf)
    solution = yield from pitch_steps(
        vehicle, control, actuator, inputs.effector, inputs.time, inputs.pid, weights,
        inputs.step, inputs.gust, inputs.jet_damping, inputs.motor)
    return PitchResult(question, inputs, solution)


def run_labels(r: PitchResult | None) -> list[str]:
    """The names of the responses, in their order."""
    a = None if r is None else r.solution.value
    if a is None:
        return [label for _, _, label in RUNS]
    return [f"{resp.scenario.capitalize()} · {resp.controller}" for resp in a.responses]


def _row(key, label, value, unit="", note="", digits=4):
    if value is None:
        text = "Unresolved"
    elif isinstance(value, str):
        text = value
    else:
        text = f"{value:.{digits}g}"
    return {"key": key, "label": label, "rowValue": text, "unit": unit, "note": note}


def _mode_text(mode) -> str:
    if mode is None:
        return "—"
    wn, zeta = mode
    return f"{wn:.3g} rad/s ({wn / (2 * math.pi):.3g} Hz), ζ {zeta:.3f}"


def model_rows(r: PitchResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    m = a.model
    ol = mode_of(a.open_loop_poles)
    effector = "fins" if m.effector == "fins" else "thrust vector"
    rows = [
        _row("time", "Burn instant  t", m.time, "s", "the burn frame nearest the stated time"),
        _row("speed", "Speed  V", m.speed, "m/s", "stated flight condition"),
        _row("q", "Dynamic pressure  q", m.dynamic_pressure, "Pa"),
        _row("mass", "Mass  m", m.mass, "kg"),
        _row("inertia", "Pitch inertia  I", m.inertia, "kg·m²",
             "complete" if m.inertia_complete else "known part only: the vehicle is slower"),
        _row("x_cg", "CG  x_cg", m.x_cg, "m"),
        _row("thrust", "Thrust  T", m.thrust, "N"),
        _row("z_alpha", "Normal force slope  Z_α = q A C_Nα + T", m.z_alpha, "N/rad"),
        _row("m_alpha", "Restoring moment slope  M_α", m.m_alpha, "N·m/rad",
             "negative: statically stable"),
        _row("z_delta", f"Control force slope  Z_δ ({effector})", m.z_delta, "N/rad"),
        _row("m_delta", "Control moment slope  M_δ", m.m_delta, "N·m/rad",
             "negative: the control acts aft of the CG"),
        _row("x_delta", "Control force acts at  x_δ", m.x_delta, "m"),
        _row("d_aero", "Aerodynamic damping  D_aero", m.damping_aero, "N·m·s/rad",
             "sum over components of q A C_Nα,i (x_i − x_cg)² / V"),
        _row("d_cp", "Same at the vehicle CP only", m.damping_aero_cp, "N·m·s/rad",
             "Box et al. Eq. 13 applied once; never larger than the component sum"),
        _row("d_jet", "Thrust damping  C_da", m.damping_jet, "N·m·s/rad",
             "stated; no formula is used"),
        _row("tau_path", "Flight path follows attitude in  mV/Z_α", m.path_time_constant, "s"),
        _row("open_mode", "Open-loop mode  ω_n, ζ", _mode_text(ol), "",
             "the weathercock oscillation of the airframe alone"),
    ]
    return rows


def controller_rows(r: PitchResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    p, w, k = a.pid, a.lqr_weights, a.lqr_gain

    def maximum(weight):
        return None if weight == 0.0 else 1.0 / math.sqrt(weight)

    alpha_max, rate_max = maximum(w.alpha), maximum(w.rate)
    return [
        _row("lag", "Actuator time constant  τ = 1/(2π f_bw)", 1000.0 * a.lag, "ms"),
        _row("rate_limit", "Actuator rate limit", math.degrees(a.rate_limit), "°/s"),
        _row("limit", "Deflection limit", math.degrees(a.deflection_limit), "°"),
        _row("kp", "PID  K_p", p.kp, "°/°"),
        _row("ki", "PID  K_i", p.ki, "1/s"),
        _row("kd", "PID  K_d", p.kd, "s"),
        _row("pid_mode", "PID least-damped mode", _mode_text(mode_of(a.pid_poles)), "",
             "linear, actuator lag included, no limits"),
        _row("q_theta", "LQR  θ_max", math.degrees(maximum(w.theta)), "°",
             "Bryson's rule: weight 1/θ_max²"),
        _row("q_alpha", "LQR  α_max", "no weight" if alpha_max is None
             else f"{math.degrees(alpha_max):.4g}", "°"),
        _row("q_rate", "LQR  ω_max", "no weight" if rate_max is None
             else f"{math.degrees(rate_max):.4g}", "°/s"),
        _row("r_delta", "LQR  δ_max (command weight)", math.degrees(maximum(w.control)), "°"),
        _row("k_theta", "LQR gain on θ − θ_c", k[0], "°/°"),
        _row("k_alpha", "LQR gain on α", k[1], "°/°"),
        _row("k_rate", "LQR gain on ω", k[2], "s"),
        _row("k_delta", "LQR gain on δ", k[3], "°/°", "the actuator state is fed back too"),
        _row("lqr_mode", "LQR least-damped mode", _mode_text(mode_of(a.lqr_poles)), ""),
    ] + _motor_rows(a)


def _motor_rows(a: PitchAnalysis) -> list[dict]:
    m = a.motor
    if m is None:
        return []
    servo = m.kind == "servo"
    rows = [
        _row("motor_torque", "Motor's largest torque at the panel", m.torque, "N·m"),
        _row("motor_hinge_alpha", "Hinge moment per α, one panel  H_α", m.hinge_alpha, "N·m/rad",
             "at the stated flight condition; the wind reaches the motor through it"),
        _row("motor_hinge_delta", "Hinge moment per δ, one panel  H_δ", m.hinge_delta, "N·m/rad"),
        _row("motor_resolution", "Servo deadband" if servo else "One microstep at the panel",
             math.degrees(m.resolution), "°"),
    ]
    if a.pid.kp > 0.0:
        rows.append(_row("motor_attitude", "Attitude error the PID's K_p cannot see",
                         math.degrees((1.0 if servo else 0.5) * m.resolution / a.pid.kp), "°",
                         "deadband / K_p: a smaller command does not move the servo" if servo
                         else "half a microstep / K_p: a smaller command rounds to no step"))
    if servo:
        rows += [_row("motor_pid_mode", "PID least-damped mode, DC servo",
                      _mode_text(mode_of(m.pid_poles)), "",
                      "linear, with the servo's own dynamics; ζ below 0 grows"),
                 _row("motor_lqr_mode", "LQR least-damped mode, DC servo",
                      _mode_text(mode_of(m.lqr_poles)), "")]
    return rows


def response_rows(r: PitchResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    rows = []
    for i, (resp, label) in enumerate(zip(a.responses, run_labels(r))):
        if resp.stopped_at is not None:
            summary = (f"diverged at {resp.stopped_at:.3g} s" if resp.motor is not None
                       else f"diverged: |α| > 30° at {resp.stopped_at:.3g} s")
        elif resp.scenario == "step":
            settle = "not settled" if resp.settling_time is None \
                else f"settles {resp.settling_time:.3g} s"
            summary = f"overshoot {100 * resp.overshoot:.1f} %, {settle}"
        else:
            summary = f"peak θ {math.degrees(resp.peak_theta):.3g}°, end θ " \
                      f"{math.degrees(resp.theta[-1]):.3g}°"
        rows.append(_row(f"run_{i}", label, summary, "",
                         f"peak α {math.degrees(resp.peak_alpha):.3g}°, peak δ "
                         f"{math.degrees(resp.peak_delta):.3g}°, n {resp.peak_load_factor:.3g} g, "
                         f"at a limit {100 * resp.limited_fraction:.1f} % of the run"
                         + ("" if resp.motor is None else ", " + motor_note(resp.motor))))
    return rows


def response_curves(r: PitchResult, scenario: str) -> dict:
    """{theta: [series], delta: [series]} for one scenario, in degrees."""
    a = r.solution.value
    if a is None:
        return {"theta": [], "delta": []}
    theta, delta = [], []
    for resp in a.responses:
        if resp.scenario != scenario:
            continue
        name, motor = resp.controller, resp.motor is not None
        theta.append({"label": name, "dashed": "ideal" in name, "motor": motor,
                      "points": [{"x": t, "y": math.degrees(v)}
                                 for t, v in zip(resp.time, resp.theta)]})
        delta.append({"label": name, "dashed": "ideal" in name, "motor": motor,
                      "points": [{"x": t, "y": math.degrees(v)}
                                 for t, v in zip(resp.time, resp.delta)]})
    return {"theta": theta, "delta": delta}


def frames(r: PitchResult, run: int) -> list[dict]:
    """Animation frames of one run: angles in rad, force shares in [-1, 1]."""
    a = r.solution.value
    if a is None:
        return []
    resp, m = a.responses[run], a.model
    aero = [m.z_alpha * al for al in resp.alpha]
    ctrl = [m.z_delta * de for de in resp.delta]
    top = max([abs(v) for v in aero + ctrl] + [1e-12])
    peak = max([abs(v) for v in resp.theta] + [1e-12])
    return [{"t": t, "theta": th, "alpha": al, "delta": de, "rate": om,
             "aeroShare": fa / top, "controlShare": fc / top, "thetaShare": th / peak}
            for t, th, al, de, om, fa, fc in zip(resp.time, resp.theta, resp.alpha,
                                                  resp.delta, resp.rate, aero, ctrl)]


def poles(r: PitchResult) -> list[dict]:
    """Every pole for the pole map: real and imaginary parts in rad/s."""
    a = r.solution.value
    if a is None:
        return []
    out = []
    for kind, group in (("open loop", a.open_loop_poles), ("PID", a.pid_poles),
                        ("LQR", a.lqr_poles)):
        for p in group:
            out.append({"kind": kind, "re": p.real, "im": p.imag})
    return out


def burn_curves(r: PitchResult) -> list[dict]:
    """Least damping ratio over the burn: open loop, fixed PID, scheduled PID, LQR."""
    a = r.solution.value
    if a is None:
        return []
    out = []
    for key, label in (("open_loop", "open loop"), ("pid", "PID, fixed gains"),
                       ("scheduled", "PID, gain-scheduled"), ("lqr", "LQR, fixed gain")):
        pts = [{"x": f.time, "y": getattr(f, key)[1]} for f in a.poles
               if getattr(f, key) is not None]
        out.append({"label": label, "points": pts})
    return out


def drawing(vehicle: Vehicle, control_result, r: PitchResult) -> dict:
    """The AER-4 side view plus the pitch model's CG, CP and control station."""
    a = r.solution.value
    if a is None:
        return {}
    base = control_surface_service.drawing(vehicle, control_result)
    base.update({
        "xcg": a.model.x_cg,
        "effector": a.model.effector,
        "xControl": a.model.x_delta,
        "deflectionLimit": a.deflection_limit,
        "zetaRay": {"re": -ZETA_GUIDE, "im": math.sqrt(1.0 - ZETA_GUIDE ** 2)},
        "duration": a.duration,
        "step": a.step,
    })
    return base


def equations(r: PitchResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    m = a.model
    mv = m.mass * m.speed
    za, d = m.z_alpha / mv, m.damping / m.inertia
    wn2 = za * d - m.m_alpha / m.inertia
    ol = mode_of(a.open_loop_poles)
    out = [
        {"title": "Pitch-plane equations of motion (linear)",
         "equation": "θ′ = ω,  α′ = ω − (Z_α α + Z_δ δ)/(mV),  ω′ = (M_α α + M_δ δ − D ω)/I",
         "source": "small-perturbation form of Box, Bishop & Hunt 2011, Eqs. 4–5 and 24–34",
         "substituted": f"Z_α/(mV) = {za:.4g} /s,  M_α/I = {m.m_alpha / m.inertia:.4g} /s²,  "
                        f"M_δ/I = {m.m_delta / m.inertia:.4g} /s²,  D/I = {d:.4g} /s"},
        {"title": "Pitch damping from the rotation",
         "equation": "D = (q A / V) Σ C_Nα,i (x_i − x_cg)² + C_da",
         "source": "a pitch rate ω adds the local angle ω (x − x_cg)/V (Box et al. Eq. 13, "
                   "per component); C_da as stated (Eq. 34)",
         "substituted": f"D_aero = {m.damping_aero:.4g} N·m·s/rad (CP only: "
                        f"{m.damping_aero_cp:.4g}); C_da = "
                        + ("not stated" if m.damping_jet is None else f"{m.damping_jet:.4g}")},
        {"title": "Short-period mode of the airframe",
         "equation": "ω_n² = (Z_α/mV)(D/I) − M_α/I,   2 ζ ω_n = Z_α/mV + D/I",
         "source": "characteristic polynomial of the [α, ω] block",
         "substituted": ("ω_n² = %.4g /s² → " % wn2)
                        + ("unstable (ω_n² < 0)" if wn2 <= 0 or ol is None
                           else f"ω_n = {ol[0]:.4g} rad/s ({ol[0] / (2 * math.pi):.3g} Hz), "
                                f"ζ = {ol[1]:.3f}")},
        {"title": "Actuator",
         "equation": "δ′ = (δ_c − δ)/τ,  τ = 1/(2π f_bw),  |δ′| ≤ rate,  |δ| ≤ δ_max",
         "source": "AER-5 decision P5; the stated AER-4 actuator",
         "substituted": f"τ = {1000 * a.lag:.3g} ms, rate {math.degrees(a.rate_limit):.4g}°/s, "
                        f"δ_max {math.degrees(a.deflection_limit):.3g}°"},
        {"title": "PID on attitude",
         "equation": "δ_c = sign(M_δ) [K_p (θ_c − θ) + K_i ∫(θ_c − θ) dt − K_d ω]",
         "source": "AER-5 decision P6 (derivative on the measured rate; no anti-windup)",
         "substituted": f"K_p = {a.pid.kp:.4g}, K_i = {a.pid.ki:.4g} /s, K_d = {a.pid.kd:.4g} s; "
                        f"least-damped mode {_mode_text(mode_of(a.pid_poles))}"},
        {"title": "LQR state feedback",
         "equation": "δ_c = −K x,  K = R⁻¹ Bᵀ P,  AᵀP + PA − P B R⁻¹ Bᵀ P + Q = 0",
         "source": "x = [θ − θ_c, α, ω, δ]; Q, R by Bryson's rule; P from the Hamiltonian's "
                   "stable eigenvectors (decision P7)",
         "substituted": "K = [" + ", ".join(f"{v:.4g}" for v in a.lqr_gain) + "]; "
                        f"least-damped mode {_mode_text(mode_of(a.lqr_poles))}"},
        {"title": "Gust as an angle of attack",
         "equation": "α₀ = atan(w / V)",
         "source": "a sharp-edged crosswind turns the relative wind at once (decision P9)",
         "substituted": f"α₀ = {math.degrees(a.gust_alpha):.3g}°"},
    ]
    return out + _motor_equations(a)


def _motor_equations(a: PitchAnalysis) -> list[dict]:
    m = a.motor
    if m is None:
        return []
    if m.kind == "servo":
        s = m.spec
        return [{
            "title": "The DC servo in place of the lag",
            "equation": "J δ″ = T_s [clip(K (δ_c − δ) − K_v δ′) − δ′/ω₀] − H_α α − H_δ δ",
            "source": "the servo of Actuators with a moving command (AER-11 decision M3); its loop "
                      "is of second order, so near its bandwidth it lags more than τ does",
            "substituted": f"J = {m.inertia:.3g} kg·m², T_s = {s.stall_torque:.3g} N·m, "
                           f"K = {s.kp:g} /rad, K_v = {s.kd:g} s; PID "
                           f"{_mode_text(mode_of(m.pid_poles))}; LQR "
                           f"{_mode_text(mode_of(m.lqr_poles))}"}]
    s = m.spec
    return [{
        "title": "The stepper in place of the lag",
        "equation": "J θ″ = T_a(θ′) sin(N_r (θ_count − θ)) − B θ′ − (H_α α + H_δ δ)/(η N)",
        "source": "the stepper of Actuators; its ramp chases a moving target and the controller is "
                  "told the step count, not the panel (AER-11 decisions M3 and M5)",
        "substituted": f"at most {s.max_step_rate * 360.0 / s.full_steps / s.gear_ratio:.3g}°/s and "
                       f"{s.step_acceleration * 360.0 / s.full_steps / s.gear_ratio:.3g}°/s² at the "
                       f"panel, in microsteps of {math.degrees(m.resolution):.3g}°"}]


def assumptions() -> list[dict]:
    return [
        {"text": "Linear pitch plane about straight flight; small angles.",
         "consequence": "Yaw, roll and their coupling are absent; above 10° the coefficients "
                        "are not valid and the page says so."},
        {"text": "Frozen coefficients: one flight condition and one burn instant.",
         "consequence": "q and V do not change during a response; slow responses of a large "
                        "vehicle span tens of seconds in which they would (AER-6)."},
        {"text": "No gravity in the response.",
         "consequence": "The flight path does not curve under gravity; the attitude command "
                        "is relative to the initial path."},
        {"text": "Rigid airframe.",
         "consequence": "Bending modes, which can couple with a fast loop on a long vehicle, "
                        "are not modelled."},
        {"text": "Thrust damping only when C_da is stated.",
         "consequence": "Without it the damping is aerodynamic only — the lower bound while "
                        "the motor burns."},
        {"text": "First-order actuator with rate and deflection limits, unless a motor is chosen.",
         "consequence": "A servo's own loop is of second order and lags more near its bandwidth. "
                        "Choose a motor to see it; backlash stays absent."},
        {"text": "A chosen motor moves the panel under the same gains.",
         "consequence": "The gains were found with the stated actuator. A motor can make that loop "
                        "ring or run away; the page does not retune it."},
        {"text": "Perfect sensors: θ, α and ω measured without noise or delay.",
         "consequence": "LQR feeds back α, which a real vehicle estimates; delay lowers the "
                        "damping shown here."},
        {"text": "Gains stay as stated when the effector or burn instant changes.",
         "consequence": "Gains tuned for fins may be wrong for TVC; the pole chart over the "
                        "burn shows where fixed gains stop working."},
    ]


def diagnostics(solution: Solution) -> list[dict]:
    tone = {Severity.ERROR: "error", Severity.WARNING: "warning"}
    return [{"code": d.code, "message": d.message, "tone": tone.get(d.severity, "info")}
            for d in solution.diagnostics]
