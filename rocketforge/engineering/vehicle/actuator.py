"""Fin actuators: a DC servo and a hybrid stepper motor against the hinge load (AER-10).

AER-4 states an actuator as three numbers (torque, rate, bandwidth) and AER-5
flies it as a first-order lag with limits. This module puts a motor behind
those numbers, for one all-moving panel at the AER-4 flight condition:

* **Load** (A1-A3): the AER-4 panel force at the stated angle of attack, taken
  at the hinge as ``H = H_0 + H_delta delta``, and the panel's own inertia
  about the hinge line, ``J_p = t rho integral (x - x_h)^2 dA``.
* **DC servo** (A4-A6): a permanent-magnet DC motor behind a gear train,
  stated at the output shaft by its stall torque ``T_s`` and no-load speed
  ``omega_0`` at the supply voltage, with a proportional-derivative position
  loop on a duty ``u`` in ``[-1, 1]``::

      T = T_s (u - omega / omega_0),   i = I_s (u - omega / omega_0),
      I_s = T_s omega_0 / (eta V)

  The winding inductance is neglected (``L/R`` far below the mechanical time).
* **Hybrid stepper** (A7-A9): ``N_r = steps/4`` rotor teeth, a sinusoidal
  torque-angle law ``T = T_a(omega) sin(N_r (theta_c - theta))`` about the
  commanded microstep, and the torque amplitude ``T_a = k_m I`` from the
  current a chopper drive can force through ``R + j omega_e L`` against the
  back-EMF ``k_m omega`` at the supply voltage (quasi-steady phasor).
  Commands follow a trapezoidal step-rate profile; the drive has no feedback,
  so a load angle beyond half an electrical cycle loses steps for good.
* **Equivalent actuator** (A10): the torque, rate and bandwidth AER-4 and
  AER-5 read, formed from each motor so the page can hand them back.

Design record: ``docs/engineering/design/AER10_ACTUATORS.md``.
Pure, Qt-free, SI, angles in radians.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.result import Diagnostic, Severity, Solution, Status

from .control import Actuator, ControlAnalysis
from .geometry import Vehicle

__all__ = [
    "RESPONSE_SAMPLES",
    "SETTLE_BAND",
    "ActuatorAnalysis",
    "PanelLoad",
    "ResponseMetrics",
    "ServoResult",
    "ServoSpec",
    "StepperResult",
    "StepperSpec",
    "analyse_actuators",
    "check_motors",
    "panel_inertia",
    "panel_load",
    "servo_bandwidth",
    "servo_torque",
    "stepper_current",
    "stepper_torque",
]

RESPONSE_SAMPLES = 400          # stored samples per response
SETTLE_BAND = 0.02              # settled within 2 % of the step about the final angle
CURVE_POINTS = 61               # torque-speed points per curve
PANEL_INTERVALS = 200           # Simpson intervals over the span
MAX_DURATION = 3.0              # s, the longest response shown


@dataclass(frozen=True, slots=True)
class PanelLoad:
    """What one panel asks of its actuator at the AER-4 flight condition."""

    label: str
    hinge_offset: float          # N m, H at delta = 0 (the stated alpha)
    hinge_rate: float            # N m/rad, dH/d(delta); negative when overbalanced
    arm: float                   # m, panel CP aft of the hinge in the case used
    arm_case: str
    design_moment: float         # N m, the AER-4 design hinge moment
    panel_inertia: float         # kg m^2 about the hinge line
    max_deflection: float        # rad
    stated: Actuator             # what Control Surfaces states


@dataclass(frozen=True, slots=True)
class ServoSpec:
    """A DC servo stated at its output shaft; ``current_limit`` None means none."""

    supply_voltage: float        # V
    stall_torque: float          # N m at the output
    no_load_speed: float         # rad/s at the output
    efficiency: float            # motor and gears, (0, 1]; sets the current only
    output_inertia: float        # kg m^2, rotor and gears referred to the output
    kp: float                    # duty per rad of error
    kd: float                    # duty per rad/s of rate
    deadband: float              # rad
    current_limit: float | None = None   # A


@dataclass(frozen=True, slots=True)
class StepperSpec:
    """A two-phase hybrid stepper with a chopper drive and a gearbox."""

    full_steps: int              # per motor revolution (200 for 1.8 deg)
    microsteps: int              # per full step
    holding_torque: float        # N m at the motor at the drive current
    drive_current: float         # A, peak phase current
    phase_resistance: float      # ohm
    phase_inductance: float      # H
    supply_voltage: float        # V
    rotor_inertia: float         # kg m^2
    gear_ratio: float            # motor turns per output turn
    efficiency: float            # gears, (0, 1]
    damping: float               # N m s/rad at the motor
    max_step_rate: float         # full steps/s
    step_acceleration: float     # full steps/s^2


@dataclass(frozen=True, slots=True)
class ResponseMetrics:
    rise_time: float | None      # s, 10 % to 90 % of the step
    overshoot: float | None      # fraction of the step
    settling_time: float | None  # s, last exit from the 2 % band
    final_error: float           # rad, command minus the last angle
    peak_rate: float             # rad/s at the output


@dataclass(frozen=True, slots=True)
class ServoResult:
    spec: ServoSpec
    max_torque: float            # N m, stall torque or the current limit's torque
    stall_current: float         # A
    rate_at_load: float          # rad/s at the design hinge moment; 0 when stalled
    stiffness: float             # N m/rad, T_s Kp + H_delta
    natural_frequency: float | None   # rad/s, small-signal loop
    damping_ratio: float | None
    bandwidth: float | None      # Hz, -3 dB of the small-signal loop
    steady_error: float | None   # rad, small-signal offset from the hinge load
    times: tuple[float, ...]
    angles: tuple[float, ...]
    currents: tuple[float, ...]
    metrics: ResponseMetrics
    peak_current: float
    curve: tuple[tuple[float, float], ...]   # (output rad/s, output N m)
    equivalent: Actuator


@dataclass(frozen=True, slots=True)
class StepperResult:
    spec: StepperSpec
    rotor_teeth: int
    step_angle: float            # rad at the output, one full step
    microstep_angle: float       # rad at the output
    holding_torque: float        # N m at the output
    torque_constant: float       # N m/A at the motor
    natural_frequency: float     # rad/s, small oscillation about a step
    static_error: float | None   # rad at the output, command minus angle at rest; None when it slips
    rate_at_load: float          # rad/s at the output where pull-out meets the design moment
    max_rate: float              # rad/s at the output from the stated step rate
    times: tuple[float, ...]
    angles: tuple[float, ...]
    commands: tuple[float, ...]
    load_angles: tuple[float, ...]   # electrical rad, N_r (theta_c - theta)
    metrics: ResponseMetrics
    peak_load_angle: float
    lost_steps: int              # full steps, signed; positive means short of the command
    commanded_steps: int         # microsteps
    curve: tuple[tuple[float, float], ...]
    equivalent: Actuator


@dataclass(frozen=True, slots=True)
class ActuatorAnalysis:
    load: PanelLoad
    step: float                  # rad, the commanded step
    duration: float              # s
    servo: ServoResult | None
    stepper: StepperResult | None


def _error(code: str, message: str, field: str) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, field)


# -- load -------------------------------------------------------------------


def panel_inertia(vehicle: Vehicle, fin_index: int, hinge_from_root_le: float) -> float:
    """``t rho integral (x - x_h)^2 dA`` over one flat panel, by Simpson's rule (A2).

    The hinge line is perpendicular to the body axis, ``x_h`` aft of the root
    leading edge; the panel turns about it, so each point moves on a circle of
    radius ``|x - x_h|``. The plate's thickness term ``t^2/12`` is dropped.
    """
    fins = vehicle.fin_sets[fin_index]
    sigma = fins.thickness * fins.material_density
    n = PANEL_INTERVALS
    h = fins.span / n
    total = 0.0
    for i in range(n + 1):
        y = i * h
        w = 1.0 if i in (0, n) else (4.0 if i % 2 else 2.0)
        chord = fins.root_chord + (fins.tip_chord - fins.root_chord) * y / fins.span
        x_le = fins.sweep_distance * y / fins.span
        a, b = x_le - hinge_from_root_le, x_le + chord - hinge_from_root_le
        total += w * (b ** 3 - a ** 3) / 3.0
    return sigma * total * h / 3.0


def panel_load(vehicle: Vehicle, control: ControlAnalysis, alpha: float,
               stated: Actuator = Actuator()) -> PanelLoad:
    """The hinge moment as a line in ``delta`` and the panel inertia (A1-A3).

    ``N_p = q A_ref (C_Na)_1 [K_W(B) alpha + k_W(B) delta]`` acts at the panel
    CP, ``arm`` aft of the hinge; the arm is the one (M 0 or the stated Mach)
    whose AER-4 hinge moment is the larger, the case AER-4 sizes to.
    """
    hinge, power, surface = control.hinge, control.power, control.surface
    qa = control.state.dynamic_pressure * control.reference_area * power.single_fin_cn_alpha
    low = max(abs(m) for c, m in hinge.moments if c.startswith("M 0 "))
    here = max(abs(m) for c, m in hinge.moments if not c.startswith("M 0 "))
    if low > here:
        arm, case = hinge.arm_low, "M 0 CP"
    else:
        arm, case = hinge.arm, f"M {control.state.mach:g} CP"
    return PanelLoad(power.label, qa * power.panel_alpha * alpha * arm,
                     qa * power.panel_deflection * arm, arm, case, hinge.design_moment,
                     panel_inertia(vehicle, surface.fin_index, surface.hinge_from_root_le),
                     surface.max_deflection, stated)


# -- DC servo ---------------------------------------------------------------


def servo_torque(spec: ServoSpec, duty: float, speed: float) -> tuple[float, float]:
    """Output torque and motor current at a duty and an output speed (A4).

    The winding sees ``u V`` and the back-EMF ``k_e N omega``, so
    ``i = (u V - k_e N omega) / R``, and the output torque is ``eta N k_t i``.
    With ``T_s = eta N k_t V / R``, ``omega_0 = V / (k_e N)`` and ``k_t = k_e``
    (SI) these become ``T = T_s (u - omega/omega_0)`` and
    ``i = I_s (u - omega/omega_0)``, ``I_s = V/R = T_s omega_0 / (eta V)``.
    A current limit clips both.
    """
    stall_current = spec.stall_torque * spec.no_load_speed / (spec.efficiency
                                                             * spec.supply_voltage)
    current = stall_current * (duty - speed / spec.no_load_speed)
    if spec.current_limit is not None and abs(current) > spec.current_limit:
        current = math.copysign(spec.current_limit, current)
    return spec.stall_torque * current / stall_current, current


def servo_bandwidth(stiffness: float, damping: float, inertia: float) -> float | None:
    """-3 dB frequency (rad/s) of ``k / (J s^2 + c s + k)`` relative to its DC gain.

    ``|G(j w)|^2 = 1/2`` gives ``J^2 x^2 + (c^2 - 2 k J) x - k^2 = 0`` in
    ``x = w^2``; its positive root. None when the loop has no positive stiffness.
    """
    if stiffness <= 0.0 or inertia <= 0.0:
        return None
    b = damping * damping - 2.0 * stiffness * inertia
    x = (-b + math.sqrt(b * b + 4.0 * inertia * inertia * stiffness * stiffness)) / (
        2.0 * inertia * inertia)
    return math.sqrt(x)


def _servo(spec: ServoSpec, load: PanelLoad, step: float, duration: float) -> ServoResult:
    j = spec.output_inertia + load.panel_inertia
    t_s, w0 = spec.stall_torque, spec.no_load_speed
    stall_current = t_s * w0 / (spec.efficiency * spec.supply_voltage)
    max_torque = t_s if spec.current_limit is None else min(
        t_s, t_s * spec.current_limit / stall_current)
    h = load.design_moment
    rate = w0 * (1.0 - h / t_s) if h < max_torque else 0.0
    # Small signal (A5): J d'' = T_s Kp (d_c - d) - T_s (Kd + 1/w0) d' - H_d d - H_0.
    k = t_s * spec.kp + load.hinge_rate
    c = t_s * (spec.kd + 1.0 / w0)
    wn = math.sqrt(k / j) if k > 0.0 else None
    zeta = None if wn is None else c / (2.0 * j * wn)
    bw = servo_bandwidth(k, c, j)
    steady = None if k <= 0.0 else step - (t_s * spec.kp * step - load.hinge_offset) / k

    limit = load.max_deflection
    dt = min(duration / 4000.0, 0.05 * j / max(c, 1e-12),
             (2.0 * math.pi / wn) / 40.0 if wn else math.inf)
    steps = max(1, int(math.ceil(duration / dt)))
    dt = duration / steps

    def deriv(d, w):
        e = step - d
        u = 0.0 if abs(e) < spec.deadband else spec.kp * e - spec.kd * w
        u = max(-1.0, min(1.0, u))
        torque, current = servo_torque(spec, u, w)
        acc = (torque - load.hinge_offset - load.hinge_rate * d) / j
        if (d >= limit and acc > 0.0 and w >= 0.0) or (d <= -limit and acc < 0.0 and w <= 0.0):
            acc = 0.0
        return w, acc, current

    every = max(1, steps // RESPONSE_SAMPLES)
    d = w = 0.0
    ts, ds, cs = [0.0], [0.0], [deriv(0.0, 0.0)[2]]
    peak_i = abs(cs[0])
    peak_w = 0.0
    for n in range(1, steps + 1):
        k1 = deriv(d, w)
        k2 = deriv(d + 0.5 * dt * k1[0], w + 0.5 * dt * k1[1])
        k3 = deriv(d + 0.5 * dt * k2[0], w + 0.5 * dt * k2[1])
        k4 = deriv(d + dt * k3[0], w + dt * k3[1])
        d += dt / 6.0 * (k1[0] + 2.0 * k2[0] + 2.0 * k3[0] + k4[0])
        w += dt / 6.0 * (k1[1] + 2.0 * k2[1] + 2.0 * k3[1] + k4[1])
        if abs(d) > limit:
            d, w = math.copysign(limit, d), 0.0
        peak_i = max(peak_i, abs(k1[2]))
        peak_w = max(peak_w, abs(w))
        if n % every == 0 or n == steps:
            ts.append(n * dt)
            ds.append(d)
            cs.append(deriv(d, w)[2])
    metrics = _metrics(ts, ds, step, peak_w)
    eq = Actuator(max_torque, rate if rate > 0.0 else None,
                  None if bw is None else bw / (2.0 * math.pi))
    return ServoResult(spec, max_torque, stall_current, rate, k, wn, zeta,
                       None if bw is None else bw / (2.0 * math.pi), steady, tuple(ts),
                       tuple(ds), tuple(cs), metrics, peak_i, _servo_curve(spec), eq)


def _servo_curve(spec: ServoSpec) -> tuple[tuple[float, float], ...]:
    out = []
    for i in range(CURVE_POINTS):
        w = spec.no_load_speed * i / (CURVE_POINTS - 1)
        out.append((w, servo_torque(spec, 1.0, w)[0]))
    return tuple(out)


# -- stepper ----------------------------------------------------------------


def stepper_current(spec: StepperSpec, motor_speed: float) -> float:
    """Phase current amplitude the drive can hold at a motor speed (A8).

    With the current in phase with the back-EMF (the load angle of the
    largest torque), ``|V|^2 = (I R + k_m omega)^2 + (I omega_e L)^2`` with
    ``omega_e = N_r omega`` and ``k_m = T_H / I_d``. The positive root,
    capped at the drive current.
    """
    w = abs(motor_speed)
    k_m = spec.holding_torque / spec.drive_current
    we = spec.full_steps / 4.0 * w
    a = spec.phase_resistance ** 2 + (we * spec.phase_inductance) ** 2
    b = 2.0 * spec.phase_resistance * k_m * w
    c = (k_m * w) ** 2 - spec.supply_voltage ** 2
    if c >= 0.0:
        return 0.0
    current = (-b + math.sqrt(b * b - 4.0 * a * c)) / (2.0 * a)
    return min(spec.drive_current, current)


def stepper_torque(spec: StepperSpec, motor_speed: float) -> float:
    """Torque amplitude ``T_a = k_m I`` at the motor, N m (A8)."""
    return spec.holding_torque / spec.drive_current * stepper_current(spec, motor_speed)


def _profile(target: int, rate: float, accel: float):
    """Trapezoidal microstep position ``p(t)`` from 0 to ``target`` (A9)."""
    distance = abs(target)
    sign = 1 if target >= 0 else -1
    if distance == 0:
        return (lambda t: 0.0), 0.0
    t_acc = rate / accel
    d_acc = 0.5 * accel * t_acc * t_acc
    if 2.0 * d_acc >= distance:
        t_acc = math.sqrt(distance / accel)
        t_flat = 0.0
        top = accel * t_acc
    else:
        t_flat = (distance - 2.0 * d_acc) / rate
        top = rate
    total = 2.0 * t_acc + t_flat

    def position(t: float) -> float:
        if t <= 0.0:
            p = 0.0
        elif t < t_acc:
            p = 0.5 * accel * t * t
        elif t < t_acc + t_flat:
            p = 0.5 * accel * t_acc * t_acc + top * (t - t_acc)
        elif t < total:
            r = total - t
            p = distance - 0.5 * accel * r * r
        else:
            p = distance
        return sign * p

    return position, total


def _stepper(spec: StepperSpec, load: PanelLoad, step: float, duration: float) -> StepperResult:
    n_r = int(spec.full_steps) // 4
    ratio = spec.gear_ratio
    full = 2.0 * math.pi / spec.full_steps           # motor rad per full step
    micro = full / spec.microsteps
    j = spec.rotor_inertia + load.panel_inertia / (ratio * ratio)   # at the motor
    hold_out = spec.efficiency * ratio * spec.holding_torque
    k_m = spec.holding_torque / spec.drive_current
    t0 = stepper_torque(spec, 0.0)
    wn = math.sqrt(n_r * t0 / j)

    target = round(step * ratio / micro)
    position, profile_time = _profile(target, spec.max_step_rate * spec.microsteps,
                                      spec.step_acceleration * spec.microsteps)
    commanded = target * micro                        # motor rad

    def load_motor(theta: float) -> float:
        return (load.hinge_offset + load.hinge_rate * theta / ratio) / (spec.efficiency * ratio)

    static = _rest_lag(t0, n_r, commanded, load_motor)
    static = None if static is None else static / ratio

    def command(t: float) -> float:
        p = position(t)
        return (math.floor(p) if p >= 0.0 else math.ceil(p)) * micro

    def deriv(theta, w, theta_c):
        amp = stepper_torque(spec, w)
        torque = amp * math.sin(n_r * (theta_c - theta))
        return w, (torque - spec.damping * w - load_motor(theta)) / j

    interval = 1.0 / (spec.max_step_rate * spec.microsteps)
    dt = min(duration / 4000.0, (2.0 * math.pi / wn) / 40.0, interval / 2.0)
    steps = max(1, int(math.ceil(duration / dt)))
    dt = duration / steps
    every = max(1, steps // RESPONSE_SAMPLES)
    limit = load.max_deflection * ratio
    theta = w = 0.0
    ts, ds, cs, ls = [0.0], [0.0], [0.0], [0.0]
    peak_angle = peak_w = 0.0
    for n in range(1, steps + 1):
        t = (n - 1) * dt
        tc = command(t + 0.5 * dt)
        k1 = deriv(theta, w, tc)
        k2 = deriv(theta + 0.5 * dt * k1[0], w + 0.5 * dt * k1[1], tc)
        k3 = deriv(theta + 0.5 * dt * k2[0], w + 0.5 * dt * k2[1], tc)
        k4 = deriv(theta + dt * k3[0], w + dt * k3[1], tc)
        theta += dt / 6.0 * (k1[0] + 2.0 * k2[0] + 2.0 * k3[0] + k4[0])
        w += dt / 6.0 * (k1[1] + 2.0 * k2[1] + 2.0 * k3[1] + k4[1])
        if abs(theta) > limit:
            theta, w = math.copysign(limit, theta), 0.0
        angle = n_r * (tc - theta)
        peak_angle = max(peak_angle, abs(angle))
        peak_w = max(peak_w, abs(w) / ratio)
        if n % every == 0 or n == steps:
            ts.append(n * dt)
            ds.append(theta / ratio)
            cs.append(tc / ratio)
            ls.append(angle)
    lost = lost_full_steps(n_r * (command(duration) - theta))
    metrics = _metrics(ts, ds, commanded / ratio, peak_w)
    max_rate = spec.max_step_rate * full / ratio
    rate_at_load = _pullout_speed(spec, load.design_moment) / ratio
    rate = min(max_rate, rate_at_load)
    eq_bw = None
    if metrics.rise_time is not None and metrics.rise_time > 0.0:
        eq_bw = 0.35 / metrics.rise_time
    eq = Actuator(hold_out, rate if rate > 0.0 else None, eq_bw)
    return StepperResult(spec, n_r, full / ratio, micro / ratio, hold_out, k_m, wn, static,
                         rate_at_load, max_rate, tuple(ts), tuple(ds), tuple(cs), tuple(ls),
                         metrics, peak_angle, lost, target, _stepper_curve(spec, max_rate), eq)


def lost_full_steps(load_angle: float) -> int:
    """Full steps a rotor this many electrical radians behind has lost for good.

    The rotor rests only once per electrical cycle, four full steps (A9): an
    angle inside the stable half cycle is the load's lag, not a loss.
    """
    return 4 * round(load_angle / math.tau)


def _rest_lag(t0: float, n_r: int, commanded: float, load_motor) -> float | None:
    """Motor lag ``e`` at rest: ``T_0 sin(N_r e) = T_load(theta_c - e)`` (A9).

    Bisection over the stable half of the torque-angle curve, ``|N_r e| <=
    pi/2``; None when the load exceeds the curve there, so the rotor slips.
    """
    def f(e: float) -> float:
        return t0 * math.sin(n_r * e) - load_motor(commanded - e)

    lo, hi = -0.5 * math.pi / n_r, 0.5 * math.pi / n_r
    if f(lo) * f(hi) > 0.0:
        return None
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if f(lo) * f(mid) <= 0.0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


def _pullout_speed(spec: StepperSpec, load: float) -> float:
    """Motor speed (rad/s) where ``eta N T_a(omega)`` falls to ``load``; 0 when it never reaches it."""
    need = load / (spec.efficiency * spec.gear_ratio)
    if stepper_torque(spec, 0.0) <= need:
        return 0.0
    lo, hi = 0.0, 1.0
    while stepper_torque(spec, hi) > need:
        lo, hi = hi, 2.0 * hi
        if hi > 1e7:
            return hi
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if stepper_torque(spec, mid) > need:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _stepper_curve(spec: StepperSpec, max_rate: float) -> tuple[tuple[float, float], ...]:
    """Pull-out torque at the output against output speed, to the zero-torque speed."""
    top = _pullout_speed(spec, 0.0) / spec.gear_ratio
    end = top if top > 0.0 else max_rate
    end = min(end, 3.0 * max_rate) if max_rate > 0.0 else end
    out = []
    for i in range(CURVE_POINTS):
        w = end * i / (CURVE_POINTS - 1)
        out.append((w, spec.efficiency * spec.gear_ratio
                    * stepper_torque(spec, w * spec.gear_ratio)))
    return tuple(out)


# -- shared -----------------------------------------------------------------


def _metrics(ts, ds, step: float, peak_rate: float) -> ResponseMetrics:
    """Rise, overshoot and settling about the angle the panel ends at (A11).

    The final angle, not the command, is the reference: a hinge load leaves a
    steady offset, reported apart as the final error (command minus angle).
    """
    final = ds[-1]
    if final == 0.0 or final * step < 0.0:
        return ResponseMetrics(None, None, None, step - final, peak_rate)
    norm = [d / final for d in ds]
    t10 = next((t for t, v in zip(ts, norm) if v >= 0.1), None)
    t90 = next((t for t, v in zip(ts, norm) if v >= 0.9), None)
    rise = None if t10 is None or t90 is None else t90 - t10
    over = max(0.0, max(norm) - 1.0)
    band = SETTLE_BAND * abs(step / final)
    settle = 0.0
    for t, v in zip(reversed(ts), reversed(norm)):
        if abs(v - 1.0) > band:
            settle = t
            break
    if settle >= ts[-1]:
        settle = None
    return ResponseMetrics(rise, over, settle, step - final, peak_rate)


def _check(load: PanelLoad, step: float, servo: ServoSpec | None,
           stepper: StepperSpec | None) -> list[Diagnostic]:
    errors = []
    if servo is None and stepper is None:
        errors.append(_error("ACTUATOR_NONE_STATED",
                             "State a DC servo, a stepper motor or both.", "actuator"))
    if not (math.isfinite(step) and 0.0 < abs(step) <= load.max_deflection):
        errors.append(_error(
            "ACTUATOR_INPUT_INVALID",
            f"State a step above 0° and up to the {math.degrees(load.max_deflection):.4g}° "
            "deflection limit.", "step"))
    return errors + check_motors(servo, stepper)


def check_motors(servo: ServoSpec | None, stepper: StepperSpec | None) -> list[Diagnostic]:
    """Every stated field outside its range, whatever the load (AER-11 asks this alone)."""
    errors = []
    if servo is not None:
        positive = (("supply_voltage", "supply voltage"), ("stall_torque", "stall torque"),
                    ("no_load_speed", "no-load speed"), ("output_inertia", "output inertia"),
                    ("kp", "Kp"))
        for name, text in positive:
            v = getattr(servo, name)
            if not (math.isfinite(v) and v > 0.0):
                errors.append(_error("ACTUATOR_INPUT_INVALID",
                                     f"State the servo's {text} above zero.", f"servo.{name}"))
        if not (math.isfinite(servo.efficiency) and 0.0 < servo.efficiency <= 1.0):
            errors.append(_error("ACTUATOR_INPUT_INVALID",
                                 "State the servo's efficiency above 0 and up to 1.",
                                 "servo.efficiency"))
        for name, text in (("kd", "Kd"), ("deadband", "deadband")):
            v = getattr(servo, name)
            if not (math.isfinite(v) and v >= 0.0):
                errors.append(_error("ACTUATOR_INPUT_INVALID",
                                     f"State the servo's {text} at zero or above.",
                                     f"servo.{name}"))
        if servo.current_limit is not None and not (math.isfinite(servo.current_limit)
                                                    and servo.current_limit > 0.0):
            errors.append(_error("ACTUATOR_INPUT_INVALID",
                                 "State the current limit above zero, or leave it empty.",
                                 "servo.current_limit"))
    if stepper is not None:
        if not (float(stepper.full_steps).is_integer() and stepper.full_steps >= 4
                and int(stepper.full_steps) % 4 == 0):
            errors.append(_error(
                "ACTUATOR_INPUT_INVALID",
                "State the full steps per revolution as a multiple of 4: a two-phase hybrid "
                "motor has steps/4 rotor teeth.", "stepper.full_steps"))
        if not (float(stepper.microsteps).is_integer() and stepper.microsteps >= 1):
            errors.append(_error("ACTUATOR_INPUT_INVALID",
                                 "State 1 or more microsteps per full step.",
                                 "stepper.microsteps"))
        positive = (("holding_torque", "holding torque"), ("drive_current", "drive current"),
                    ("phase_resistance", "phase resistance"),
                    ("phase_inductance", "phase inductance"),
                    ("supply_voltage", "supply voltage"), ("rotor_inertia", "rotor inertia"),
                    ("gear_ratio", "gear ratio"), ("max_step_rate", "step rate"),
                    ("step_acceleration", "step acceleration"))
        for name, text in positive:
            v = getattr(stepper, name)
            if not (math.isfinite(v) and v > 0.0):
                errors.append(_error("ACTUATOR_INPUT_INVALID",
                                     f"State the stepper's {text} above zero.",
                                     f"stepper.{name}"))
        if not (math.isfinite(stepper.efficiency) and 0.0 < stepper.efficiency <= 1.0):
            errors.append(_error("ACTUATOR_INPUT_INVALID",
                                 "State the gearbox efficiency above 0 and up to 1.",
                                 "stepper.efficiency"))
        if not (math.isfinite(stepper.damping) and stepper.damping >= 0.0):
            errors.append(_error("ACTUATOR_INPUT_INVALID",
                                 "State the stepper's damping at zero or above.",
                                 "stepper.damping"))
    return errors


def _duration(load: PanelLoad, step: float, servo: ServoSpec | None,
              stepper: StepperSpec | None) -> float:
    """Long enough for both motors to arrive and settle; 0.1 s to 3 s (A11)."""
    longest = 0.0
    if servo is not None:
        j = servo.output_inertia + load.panel_inertia
        k = servo.stall_torque * servo.kp + load.hinge_rate
        c = servo.stall_torque * (servo.kd + 1.0 / servo.no_load_speed)
        slew = abs(step) / servo.no_load_speed
        if k <= 0.0:
            decay = MAX_DURATION
        elif c * c < 4.0 * k * j:
            decay = 8.0 * 2.0 * j / c                  # underdamped envelope
        else:
            decay = 8.0 * 2.0 * j / (c - math.sqrt(c * c - 4.0 * k * j))   # slow real pole
        longest = max(longest, 3.0 * slew + decay)
    if stepper is not None:
        micro = 2.0 * math.pi / stepper.full_steps / stepper.microsteps
        target = round(abs(step) * stepper.gear_ratio / micro)
        _, profile = _profile(target, stepper.max_step_rate * stepper.microsteps,
                              stepper.step_acceleration * stepper.microsteps)
        j = stepper.rotor_inertia + load.panel_inertia / stepper.gear_ratio ** 2
        n_r = int(stepper.full_steps) // 4
        t0 = stepper_torque(stepper, 0.0)
        ring = 0.0
        if t0 > 0.0:
            wn = math.sqrt(n_r * t0 / j)
            ring = 60.0 / wn                           # about ten periods
            if stepper.damping > 0.0:
                ring = min(ring, 8.0 * 2.0 * j / stepper.damping)
        longest = max(longest, 1.2 * profile + ring)
    return min(MAX_DURATION, max(0.1, longest))


def analyse_actuators(vehicle: Vehicle, control: ControlAnalysis, alpha: float, step: float,
                      servo: ServoSpec | None, stepper: StepperSpec | None,
                      stated: Actuator = Actuator()) -> Solution[ActuatorAnalysis]:
    """Both motors against one panel's hinge load, a step response each (AER-10)."""
    load = panel_load(vehicle, control, alpha, stated)
    errors = _check(load, step, servo, stepper)
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    duration = _duration(load, step, servo, stepper)
    notes: list[Diagnostic] = []
    s = None if servo is None else _servo(servo, load, step, duration)
    m = None if stepper is None else _stepper(stepper, load, step, duration)
    if load.hinge_rate < 0.0:
        notes.append(Diagnostic(
            "HINGE_OVERBALANCED", Severity.WARNING,
            f"{load.label}: the panel CP is ahead of the hinge in the {load.arm_case} case, so "
            "the air pushes the panel further from zero and the motor must hold it back.",
            "hinge"))
    if s is not None:
        if s.max_torque < load.design_moment:
            notes.append(Diagnostic(
                "SERVO_TORQUE_SHORT", Severity.WARNING,
                f"The servo's largest torque {s.max_torque:.3g} N·m is below the design hinge "
                f"moment {load.design_moment:.3g} N·m: it stalls before full deflection.",
                "servo.stall_torque"))
        if s.stiffness <= 0.0:
            notes.append(Diagnostic(
                "SERVO_LOOP_UNSTABLE", Severity.WARNING,
                "T_s·Kp + H_δ ≤ 0: the position loop is weaker than the overbalanced hinge "
                "load, so the panel runs to its stop.", "servo.kp"))
        if (servo.current_limit is not None
                and s.peak_current >= servo.current_limit * (1.0 - 1e-9)):
            notes.append(Diagnostic(
                "SERVO_CURRENT_LIMITED", Severity.INFO,
                f"The current reached its {servo.current_limit:.3g} A limit during the step; "
                "the torque was clipped there.", "servo.current_limit"))
    if m is not None:
        if m.holding_torque < load.design_moment:
            notes.append(Diagnostic(
                "STEPPER_HOLD_SHORT", Severity.WARNING,
                f"The stepper holds {m.holding_torque:.3g} N·m at the panel, below the design "
                f"hinge moment {load.design_moment:.3g} N·m: the load can pull it off its step.",
                "stepper.holding_torque"))
        if m.lost_steps != 0:
            notes.append(Diagnostic(
                "STEPPER_STEPS_LOST", Severity.WARNING,
                f"The rotor fell {abs(m.lost_steps)} full step(s) behind the command and stays "
                "there: the drive has no position feedback.", "stepper.max_step_rate"))
        if stepper.supply_voltage < stepper.phase_resistance * stepper.drive_current:
            notes.append(Diagnostic(
                "STEPPER_VOLTAGE_LOW", Severity.WARNING,
                "The supply voltage is below R·I: the drive cannot reach its current even at "
                "rest, so the holding torque is below the stated value.",
                "stepper.supply_voltage"))
        if m.rate_at_load < m.max_rate:
            notes.append(Diagnostic(
                "STEPPER_RATE_ABOVE_PULLOUT", Severity.INFO,
                f"Above {math.degrees(m.rate_at_load):.4g}°/s at the panel the pull-out torque "
                "is below the design hinge moment; the stated step rate goes beyond that.",
                "stepper.max_step_rate"))
    result = ActuatorAnalysis(load, step, duration, s, m)
    status = Status.OK_WITH_WARNINGS if any(n.severity is Severity.WARNING for n in notes) \
        else Status.OK
    return Solution(result, status, tuple(notes))
