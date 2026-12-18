"""Presentation of the AER-10 actuator analysis: rows, curves, frames, teaching text.

Everything numeric comes from ``engineering.vehicle.actuator``; this module
only formats it (degrees and milliseconds here, radians and seconds below).
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass

from rocketforge.core.result import Severity, Solution
from rocketforge.engineering.vehicle import (
    Actuator,
    ActuatorAnalysis,
    ControlAnalysis,
    ServoSpec,
    StepperSpec,
    Vehicle,
    analyse_actuators,
)

__all__ = [
    "ActuatorInputs",
    "ActuatorResult",
    "FRAME_COUNT",
    "assumptions",
    "compare_rows",
    "compute",
    "diagnostics",
    "equations",
    "frames",
    "load_rows",
    "response_curves",
    "servo_rows",
    "stepper_rows",
    "torque_curves",
]

FRAME_COUNT = 121    # animation frames over the response


@dataclass(frozen=True, slots=True)
class ActuatorInputs:
    step: float                       # rad
    servo: ServoSpec | None
    stepper: StepperSpec | None


@dataclass(frozen=True, slots=True)
class ActuatorResult:
    question: tuple
    inputs: ActuatorInputs
    solution: Solution[ActuatorAnalysis]


def compute(vehicle: Vehicle, control: ControlAnalysis, alpha: float, stated: Actuator,
            inputs: ActuatorInputs, question: tuple) -> ActuatorResult:
    solution = analyse_actuators(vehicle, control, alpha, inputs.step, inputs.servo,
                                 inputs.stepper, stated)
    return ActuatorResult(question, inputs, solution)


def _row(key, label, value, unit="", note="", digits=4):
    if value is None:
        text = "Unresolved"
    elif isinstance(value, str):
        text = value
    else:
        text = f"{value:.{digits}g}"
    return {"key": key, "label": label, "rowValue": text, "unit": unit, "note": note}


def _deg(value):
    return None if value is None else math.degrees(value)


def _ms(value):
    return None if value is None else 1000.0 * value


def load_rows(r: ActuatorResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    ld = a.load
    return [
        _row("design", "Design hinge moment  |H|_max", ld.design_moment, "N·m", "AER-4"),
        _row("h0", "Hinge moment at δ = 0  H_0", ld.hinge_offset, "N·m",
             "from the stated angle of attack"),
        _row("hd", "Air spring  H_δ = dH/dδ", ld.hinge_rate, "N·m/rad",
             "negative: the air pushes the panel further out"),
        _row("arm", "CP aft of the hinge", 1000.0 * ld.arm, "mm", f"{ld.arm_case}, the case "
             "with the larger hinge moment"),
        _row("jp", "Panel inertia about the hinge  J_p", ld.panel_inertia, "kg·m²",
             "one flat panel, t ρ ∫(x − x_h)² dA"),
        _row("step", "Commanded step", math.degrees(a.step), "°"),
        _row("duration", "Response shown", 1000.0 * a.duration, "ms"),
    ]


def _metric_rows(prefix: str, m, step: float) -> list[dict]:
    return [
        _row(f"{prefix}_rise", "Rise time 10–90 %", _ms(m.rise_time), "ms",
             "about the angle the panel ends at"),
        _row(f"{prefix}_over", "Overshoot", None if m.overshoot is None
             else 100.0 * m.overshoot, "%"),
        _row(f"{prefix}_settle", "Settling time (2 % of the step)", _ms(m.settling_time), "ms",
             "Unresolved: still moving at the end of the response"),
        _row(f"{prefix}_final", "Final error (command − angle)", math.degrees(m.final_error), "°",
             "the hinge load holds the panel short"),
        _row(f"{prefix}_rate", "Largest rate", math.degrees(m.peak_rate), "°/s"),
    ]


def servo_rows(r: ActuatorResult) -> list[dict]:
    a = r.solution.value
    if a is None or a.servo is None:
        return []
    s, spec = a.servo, a.servo.spec
    rows = [
        _row("servo_tmax", "Largest torque", s.max_torque, "N·m",
             "stall torque, or the torque of the current limit"),
        _row("servo_margin", "Largest torque / design hinge moment",
             s.max_torque / a.load.design_moment),
        _row("servo_is", "Stall current  I_s", s.stall_current, "A", "T_s ω_0 / (η V)"),
        _row("servo_rate", "Speed at the design hinge moment", math.degrees(s.rate_at_load),
             "°/s", "ω_0 (1 − |H|_max / T_s)"),
        _row("servo_k", "Loop stiffness  T_s K_p + H_δ", s.stiffness, "N·m/rad"),
        _row("servo_fn", "Loop natural frequency", None if s.natural_frequency is None
             else s.natural_frequency / (2.0 * math.pi), "Hz", "small signal, no saturation"),
        _row("servo_zeta", "Loop damping ratio  ζ", s.damping_ratio, "",
             "back-EMF and K_d both damp"),
        _row("servo_bw", "Bandwidth (−3 dB)", s.bandwidth, "Hz", "small signal; a large step "
             "is slower, because the duty saturates"),
        _row("servo_ss", "Small-signal offset", _deg(s.steady_error), "°",
             "(H_0 + H_δ δ_c) / (T_s K_p + H_δ)"),
        _row("servo_ipk", "Peak current", s.peak_current, "A",
             "" if spec.current_limit is None else f"limit {spec.current_limit:g} A"),
    ]
    return rows + _metric_rows("servo", s.metrics, a.step)


def stepper_rows(r: ActuatorResult) -> list[dict]:
    a = r.solution.value
    if a is None or a.stepper is None:
        return []
    m = a.stepper
    return [
        _row("st_teeth", "Rotor teeth  N_r = steps / 4", str(m.rotor_teeth)),
        _row("st_step", "One full step at the panel", math.degrees(m.step_angle), "°"),
        _row("st_micro", "One microstep at the panel", math.degrees(m.microstep_angle), "°"),
        _row("st_cmd", "Commanded microsteps", str(m.commanded_steps)),
        _row("st_hold", "Holding torque at the panel  η N T_H", m.holding_torque, "N·m"),
        _row("st_margin", "Holding torque / design hinge moment",
             m.holding_torque / a.load.design_moment),
        _row("st_km", "Torque constant  k_m = T_H / I", m.torque_constant, "N·m/A",
             "also the back-EMF constant, V per rad/s"),
        _row("st_fn", "Natural frequency about a step", m.natural_frequency / (2.0 * math.pi),
             "Hz", "√(N_r T_H / J) / 2π, rotor and panel"),
        _row("st_static", "Lag at rest under the load", _deg(m.static_error), "°",
             "Unresolved: the load is above the torque-angle curve, the rotor slips"),
        _row("st_rate_load", "Speed where pull-out = |H|_max", math.degrees(m.rate_at_load),
             "°/s", "at the panel"),
        _row("st_rate_max", "Speed of the stated step rate", math.degrees(m.max_rate), "°/s"),
        _row("st_angle", "Largest load angle", math.degrees(m.peak_load_angle), "° el.",
             "above 180° the rotor drops to the next stable point"),
        _row("st_lost", "Full steps lost", str(m.lost_steps), "",
             "positive: short of the command; whole electrical cycles of 4 steps"),
    ] + _metric_rows("st", m.metrics, a.step)


def compare_rows(r: ActuatorResult) -> list[dict]:
    """The three numbers AER-4 and AER-5 read: as stated, and as each motor gives them."""
    a = r.solution.value
    if a is None:
        return []
    stated = a.load.stated
    servo = None if a.servo is None else a.servo.equivalent
    stepper = None if a.stepper is None else a.stepper.equivalent

    def text(act, name, scale=1.0):
        if act is None:
            return "—"
        v = getattr(act, name)
        return "Unresolved" if v is None else f"{scale * v:.4g}"

    rows = []
    for key, label, unit, name, scale in (
            ("torque", "Torque", "N·m", "torque", 1.0),
            ("rate", "Rate", "°/s", "rate", 180.0 / math.pi),
            ("bandwidth", "Bandwidth", "Hz", "bandwidth", 1.0)):
        rows.append({"key": key, "label": label, "unit": unit,
                     "stated": text(stated, name, scale), "servo": text(servo, name, scale),
                     "stepper": text(stepper, name, scale)})
    return rows


def torque_curves(r: ActuatorResult) -> dict:
    """Torque against speed at the panel (°/s, N·m) and the design load."""
    a = r.solution.value
    if a is None:
        return {"servo": [], "stepper": [], "load": 0.0}
    def pts(curve):
        return [{"x": math.degrees(w), "y": t} for w, t in curve]
    return {"servo": [] if a.servo is None else pts(a.servo.curve),
            "stepper": [] if a.stepper is None else pts(a.stepper.curve),
            "load": a.load.design_moment}


def response_curves(r: ActuatorResult) -> dict:
    """Panel angle against time (ms, °) for both motors and the stepper's command."""
    a = r.solution.value
    if a is None:
        return {"servo": [], "stepper": [], "command": []}
    out = {"servo": [], "stepper": [], "command": []}
    if a.servo is not None:
        out["servo"] = [{"x": 1000.0 * t, "y": math.degrees(d)}
                        for t, d in zip(a.servo.times, a.servo.angles)]
    if a.stepper is not None:
        m = a.stepper
        out["stepper"] = [{"x": 1000.0 * t, "y": math.degrees(d)}
                          for t, d in zip(m.times, m.angles)]
        out["command"] = [{"x": 1000.0 * t, "y": math.degrees(c)}
                          for t, c in zip(m.times, m.commands)]
    return out


def _at(times, values, t):
    i = bisect.bisect_left(times, t)
    if i <= 0:
        return values[0]
    if i >= len(times):
        return values[-1]
    t0, t1 = times[i - 1], times[i]
    w = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
    return values[i - 1] + w * (values[i] - values[i - 1])


def frames(r: ActuatorResult) -> list[dict]:
    """Evenly spaced instants of the response for the player; the drawing reads them."""
    a = r.solution.value
    if a is None:
        return []
    out = []
    for n in range(FRAME_COUNT):
        t = a.duration * n / (FRAME_COUNT - 1)
        f = {"t": t, "command": a.step, "servo": 0.0, "servoCurrent": 0.0, "stepper": 0.0,
             "stepperCommand": 0.0, "loadAngle": 0.0, "rotor": 0.0}
        if a.servo is not None:
            s = a.servo
            f["servo"] = _at(s.times, s.angles, t)
            f["servoCurrent"] = _at(s.times, s.currents, t)
        if a.stepper is not None:
            m = a.stepper
            f["stepper"] = _at(m.times, m.angles, t)
            f["stepperCommand"] = _at(m.times, m.commands, t)
            f["loadAngle"] = _at(m.times, m.load_angles, t)
            f["rotor"] = f["stepper"] * m.spec.gear_ratio
        out.append(f)
    return out


def equations(r: ActuatorResult) -> list[dict]:
    a = r.solution.value
    if a is None:
        return []
    ld = a.load
    out = [{"title": "Hinge load on one panel, a line in δ",
            "equation": "H = H_0 + H_δ δ,   H_δ = q A_ref (C_Nα)_1 k_W(B) (x_p − x_h)",
            "source": "AER-4 decision C6 at the stated α; AER-10 decision A1",
            "substituted": f"H_0 = {ld.hinge_offset:.4g} N·m, H_δ = {ld.hinge_rate:.4g} N·m/rad "
                           f"({ld.arm_case})"},
           {"title": "Panel inertia about the hinge",
            "equation": "J_p = t ρ ∫ (x − x_h)² dA",
            "source": "flat plate, Simpson's rule over the span (A2)",
            "substituted": f"J_p = {ld.panel_inertia:.4g} kg·m²"}]
    if a.servo is not None:
        s, spec = a.servo, a.servo.spec
        out += [
            {"title": "DC motor behind a gear train",
             "equation": "T = T_s (u − ω/ω_0),   i = I_s (u − ω/ω_0),   I_s = T_s ω_0 / (η V)",
             "source": "V = R i + k_e ω, T = k_t i, k_t = k_e in SI (UPenn MEAM 510 L03.1; "
                       "maxon key information p. 36); gears T η N, ω/N (Purdue ME588 Unit 9)",
             "substituted": f"T_s = {spec.stall_torque:.4g} N·m, ω_0 = "
                            f"{math.degrees(spec.no_load_speed):.4g}°/s, I_s = "
                            f"{s.stall_current:.3g} A"},
            {"title": "Position loop, small signal",
             "equation": "J δ'' + T_s (K_d + 1/ω_0) δ' + (T_s K_p + H_δ) δ = T_s K_p δ_c − H_0",
             "source": "AER-10 decision A5; u = K_p e − K_d δ' below saturation",
             "substituted": f"J = {spec.output_inertia + ld.panel_inertia:.4g} kg·m², "
                            f"k = {s.stiffness:.4g} N·m/rad"
                            + ("" if s.damping_ratio is None else
                               f", ζ = {s.damping_ratio:.3g}")},
            {"title": "Bandwidth: |G(jω)| = |G(0)|/√2",
             "equation": "J² x² + (c² − 2kJ) x − k² = 0,   x = ω²",
             "source": "from G = k/(J s² + c s + k)",
             "substituted": "not formed: the loop has no positive stiffness"
                            if s.bandwidth is None else f"f_bw = {s.bandwidth:.3g} Hz"},
        ]
    if a.stepper is not None:
        m, spec = a.stepper, a.stepper.spec
        out += [
            {"title": "Stepper torque against rotor angle",
             "equation": "T = T_a(ω) sin(N_r (θ_c − θ)),   N_r = steps/4",
             "source": "Jones, Control of Stepping Motors §2 (T = −h sin(N_r θ)); "
                       "Microchip AN907 Eq. 1; one tooth holds within half a tooth pitch "
                       "(Oriental Motor F-33)",
             "substituted": f"N_r = {m.rotor_teeth}, T_H = {spec.holding_torque:.4g} N·m"},
            {"title": "Current the drive can force at speed",
             "equation": "V² = (I R + k_m ω)² + (I N_r ω L)²,   T_a = k_m I ≤ T_H",
             "source": "phase equation v = R i + L di/dt + e, e = k_m ω sin(N_r θ) "
                       "(MathWorks Stepper Motor block; Jones §2), quasi-steady phasors (A8)",
             "substituted": f"k_m = {m.torque_constant:.4g} N·m/A; pull-out meets |H|_max at "
                            f"{math.degrees(m.rate_at_load):.4g}°/s at the panel"},
            {"title": "Ringing about a step",
             "equation": "ω_n = √(N_r T_H / J)",
             "source": "Jones §2 (resonance, k = (π/2) h/S); smd.ee stepper resonance",
             "substituted": f"f_n = {m.natural_frequency / (2.0 * math.pi):.4g} Hz"},
            {"title": "Microstepping",
             "equation": "θ_c = n · 2π / (steps · μ),   ΔT per microstep = T_H sin(π / 2μ)",
             "source": "Jones §5; Microchip AN907 Eqs. 3–4; TI SLOA293A Table 2-1",
             "substituted": f"μ = {spec.microsteps}: one microstep is "
                            f"{math.degrees(m.microstep_angle):.3g}° at the panel and needs "
                            f"{spec.holding_torque * math.sin(math.pi / (2 * spec.microsteps)):.3g}"
                            " N·m to move"},
        ]
    return out


def assumptions() -> list[dict]:
    return [
        {"text": "One actuator per panel; its output shaft is the hinge line (no linkage).",
         "consequence": "A pushrod or bell-crank ratio is folded into the stated torque and "
                        "speed."},
        {"text": "The hinge load is a line in δ at the AER-4 flight condition.",
         "consequence": "q, Mach and α do not change during the step; the CP case with the "
                        "larger hinge moment is used."},
        {"text": "DC servo: winding inductance neglected (L/R far below the mechanical time).",
         "consequence": "The current follows the duty at once; a fast loop on a slow "
                        "winding is faster here than in the hardware."},
        {"text": "DC servo: zero duty brakes the motor through its own back-EMF.",
         "consequence": "Inside the deadband the panel is held by back-EMF braking and the "
                        "air spring, not left free."},
        {"text": "Gear friction is folded into the stated stall torque and efficiency; "
                 "no stiction, backlash or shaft compliance.",
         "consequence": "Limit cycles from backlash and the small-motion sticking of real "
                        "servos do not appear."},
        {"text": "Stepper: a sinusoidal torque-angle curve; detent torque neglected.",
         "consequence": "Microstep positions are taken as exact; real motors place them "
                        "unevenly by a few percent of a step."},
        {"text": "Stepper: the current reaches its quasi-steady amplitude at each speed.",
         "consequence": "Pull-out torque during fast acceleration is somewhat over-stated; "
                        "mid-band resonance from the drive is not modelled."},
        {"text": "Stepper: the load is referred to the motor through η N in both directions.",
         "consequence": "A back-driving load is taken as hard to hold as a driven one, "
                        "which is conservative."},
        {"text": "Mechanical stops at ±δ_max; no thermal limit, supply sag or sensor noise.",
         "consequence": "Continuous duty and heating are a separate check."},
    ]


def diagnostics(solution: Solution) -> list[dict]:
    tone = {Severity.ERROR: "error", Severity.WARNING: "warning"}
    return [{"code": d.code, "message": d.message, "tone": tone.get(d.severity, "info")}
            for d in solution.diagnostics]
