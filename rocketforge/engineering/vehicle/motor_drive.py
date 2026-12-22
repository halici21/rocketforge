"""The AER-10 motors as moving parts of a control loop (AER-11).

AER-5 and AER-8 move the panel as a first-order lag with a rate and a
deflection limit. This module moves it with the motor of AER-10 instead: the
DC servo with its torque-speed line, deadband and current limit, or the hybrid
stepper with its step count, its rotor and its load angle. A drive answers one
question, :meth:`advance`: where is the panel one step of the airframe later,
when the command and the hinge load move like this meanwhile::

    delta_c(tau) = clamp(c0 + (c1 - c0) tau/h
                         - k_s delta_seen - k_w W - k_a A, +/- limit)
    H(tau)       = H_0(tau) + H_delta(tau) delta
    W = integral of (delta - delta(0)),    A = integral of W

``c0`` and ``c1`` are the command at the two ends of the step if the panel
stood still. ``k_s`` is an LQR's gain on the deflection; ``k_w`` and ``k_a``
carry what the panel's motion inside the step does to the pitch rate and the
attitude the controller reads. Without them a step of the airframe would have
to be about four times shorter (M3). ``delta_seen`` is the panel's angle for
the servo, which carries a sensor, and the step count for the stepper, which
has none: a lost step is invisible to the autopilot.

The motor is far faster than the airframe, so the loop is integrated at two
rates (M3): the caller predicts the slow quantities at the end of its step,
the drive takes as many short steps as its own dynamics need, and the caller
then integrates the airframe with the panel's motion known. A stepper's rotor
rings faster than the airframe's step, so the drive returns no sample at half
time but the angle with which Simpson's rule gives the panel's true mean.
A drive holds no state of its own; a state is a tuple the caller keeps,
deflection first, so a step can be tried again with another length.

Design record: ``docs/engineering/design/AER11_MOTOR_IN_THE_LOOP.md``.
Pure, Qt-free, SI, angles in radians.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .actuator import ServoSpec, StepperSpec, _pullout_speed, stepper_torque

__all__ = [
    "MOTOR_LABELS",
    "NO_FEEDBACK",
    "SERVO",
    "STEPPER",
    "MotorFacts",
    "ServoDrive",
    "StepperDrive",
    "make_drive",
    "motor_kind",
]

NO_FEEDBACK = (0.0, 0.0, 0.0)

SERVO = "servo"
STEPPER = "stepper"
MOTOR_LABELS = {SERVO: "DC servo", STEPPER: "stepper"}

#: Short steps per period of the motor's own oscillation.
PERIOD_STEPS = 40.0
#: Largest short step, as a share of the servo's mechanical time J/c.
TIME_SHARE = 0.4
#: A ramp this near its target, in microsteps, has arrived.
ARRIVED = 0.02


@dataclass(frozen=True, slots=True)
class MotorFacts:
    """What the motor did during one response or one flight."""

    kind: str
    peak_current: float | None = None     # A, servo only
    rms_current: float | None = None      # A, over the time the controller acts
    peak_load_angle: float | None = None  # electrical rad, stepper only
    lost_steps: int | None = None         # full steps, signed; positive: short of the count
    lost_angle: float | None = None       # rad at the panel


def _middle(first: float, swept: float, last: float, h: float) -> float:
    """The mid-step angle for which (first + 4 middle + last)/6 is the mean angle."""
    return (6.0 * (first + swept / h) - first - last) / 4.0


def motor_kind(spec) -> str:
    return SERVO if isinstance(spec, ServoSpec) else STEPPER


def make_drive(spec: ServoSpec | StepperSpec, panel_inertia: float, limit: float):
    """The drive of one panel; ``limit`` is the mechanical stop, rad."""
    return (ServoDrive if isinstance(spec, ServoSpec) else StepperDrive)(
        spec, panel_inertia, limit)


class ServoDrive:
    """AER-10 A4-A6 with a moving command. State: (delta, rate, peak |current|)."""

    kind = SERVO

    def __init__(self, spec: ServoSpec, panel_inertia: float, limit: float):
        self.spec = spec
        self.limit = limit
        self.inertia = spec.output_inertia + panel_inertia
        self.stall_current = spec.stall_torque * spec.no_load_speed / (
            spec.efficiency * spec.supply_voltage)
        #: the largest |u - omega/omega_0| the current limit lets through
        self.share = math.inf if spec.current_limit is None else (
            spec.current_limit / self.stall_current)
        self.torque = spec.stall_torque * min(1.0, self.share)
        self.damping = spec.stall_torque * (spec.kd + 1.0 / spec.no_load_speed)

    def initial(self) -> tuple[float, ...]:
        return 0.0, 0.0, 0.0

    def seen(self, state) -> float:
        return state[0]

    def _duty(self, delta: float, rate: float, wanted: float) -> tuple[float, bool]:
        """``(u - omega/omega_0 within the current limit, at a limit)``."""
        spec = self.spec
        e = wanted - delta
        u = 0.0 if abs(e) < spec.deadband else spec.kp * e - spec.kd * rate
        hit = False
        if abs(u) > 1.0:
            u, hit = math.copysign(1.0, u), True
        share = u - rate / spec.no_load_speed
        if abs(share) > self.share:
            share, hit = math.copysign(self.share, share), True
        return share, hit

    def reading(self, state, wanted: float) -> tuple[float, bool]:
        """Motor current (A), and whether the duty, the current or a stop holds the panel."""
        share, hit = self._duty(state[0], state[1], wanted)
        stopped = abs(state[0]) >= self.limit - 1e-12 and share * state[0] > 0.0
        return self.stall_current * share, hit or stopped

    def substeps(self, h: float, load) -> int:
        stiffness = self.spec.stall_torque * self.spec.kp + max(load[1], 0.0)
        dt = min(TIME_SHARE * self.inertia / self.damping,
                 math.tau / math.sqrt(stiffness / self.inertia) / PERIOD_STEPS)
        return max(2, math.ceil(h / dt))

    def advance(self, state, h: float, c0: float, c1: float, feedback, load0, load1):
        """``(mid-step angle, state after h)``; ``feedback`` is ``(k_s, k_w, k_a)`` and a
        load ``(H_0, H_delta)``."""
        n = self.substeps(h, load0)
        dt = h / n
        limit, j, t_s = self.limit, self.inertia, self.spec.stall_torque
        (a0, b0), (a1, b1) = load0, load1
        duty = self._duty
        seen, k_w, k_a = feedback
        first = state[0]
        swept = twice = 0.0

        def deriv(x, d, w):
            r = (tau + x) / h
            wanted = (c0 + (c1 - c0) * r - seen * d - k_w * (swept + x * moved)
                      - k_a * (twice + x * swept))
            wanted = max(-limit, min(limit, wanted))
            share = duty(d, w, wanted)[0]
            acc = (t_s * share - (a0 + (a1 - a0) * r) - (b0 + (b1 - b0) * r) * d) / j
            if (d >= limit and acc > 0.0 and w >= 0.0) or (d <= -limit and acc < 0.0 and w <= 0.0):
                acc = 0.0
            return w, acc, share

        d, w, peak = state
        for i in range(n):
            tau, moved = i * dt, d - first
            k1 = deriv(0.0, d, w)
            k2 = deriv(0.5 * dt, d + 0.5 * dt * k1[0], w + 0.5 * dt * k1[1])
            k3 = deriv(0.5 * dt, d + 0.5 * dt * k2[0], w + 0.5 * dt * k2[1])
            k4 = deriv(dt, d + dt * k3[0], w + dt * k3[1])
            peak = max(peak, self.stall_current * abs(k1[2]))
            d += dt / 6.0 * (k1[0] + 2.0 * k2[0] + 2.0 * k3[0] + k4[0])
            w += dt / 6.0 * (k1[1] + 2.0 * k2[1] + 2.0 * k3[1] + k4[1])
            if abs(d) > limit:
                d, w = math.copysign(limit, d), 0.0
            twice += dt * (swept + 0.5 * dt * moved)
            swept += 0.5 * dt * (moved + d - first)
        return _middle(first, swept, d, h), (d, w, peak)


class StepperDrive:
    """AER-10 A7-A9 with a moving command.

    State: (delta, motor rate, ramp position, ramp speed, step count, peak
    |load angle|). The ramp and the count are in microsteps. The drive's ramp
    generator goes to a target that may move, as fast as the stated step rate
    and acceleration let it arrive at rest; at each whole microstep the ramp
    passes, the count and with it the field take one step.
    """

    kind = STEPPER

    def __init__(self, spec: StepperSpec, panel_inertia: float, limit: float):
        self.spec = spec
        self.limit = limit
        self.teeth = int(spec.full_steps) // 4
        self.full = math.tau / spec.full_steps
        self.micro = self.full / spec.microsteps
        self.inertia = spec.rotor_inertia + panel_inertia / spec.gear_ratio ** 2
        self.top = spec.max_step_rate * spec.microsteps
        self.ramp = spec.step_acceleration * spec.microsteps
        #: the ramp at the panel, rad/s^2
        self.acceleration_limit = spec.step_acceleration * self.full / spec.gear_ratio
        self.standing = stepper_torque(spec, 0.0)
        self.torque = spec.efficiency * spec.gear_ratio * self.standing
        self.frequency = math.sqrt(self.teeth * self.standing / self.inertia)
        #: up to this motor speed the drive holds its standing current
        self.corner = self._corner()

    def _corner(self) -> float:
        """The speed up to which the standing torque lasts (0 on a low supply)."""
        lo, hi = 0.0, _pullout_speed(self.spec, 0.0)
        level = self.standing * (1.0 - 1e-12)
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if stepper_torque(self.spec, mid) >= level:
                lo = mid
            else:
                hi = mid
        return lo

    def initial(self) -> tuple[float, ...]:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0

    def seen(self, state) -> float:
        return state[4] * self.micro / self.spec.gear_ratio

    def load_angle(self, state) -> float:
        """Electrical radians the rotor trails its count."""
        return self.teeth * (state[4] * self.micro - state[0] * self.spec.gear_ratio)

    def reading(self, state, wanted: float) -> tuple[float, bool]:
        """The load angle, and whether the step rate or a stop holds the panel."""
        stopped = abs(state[0]) >= self.limit - 1e-12 and wanted * state[0] > 0.0
        return self.load_angle(state), stopped or abs(state[3]) >= self.top * (1.0 - 1e-9)

    def substeps(self, h: float, _load) -> int:
        return max(2, math.ceil(h * self.frequency * PERIOD_STEPS / math.tau))

    def advance(self, state, h: float, c0: float, c1: float, feedback, load0, load1):
        """``(mid-step angle, state after h)``; ``feedback`` is ``(k_s, k_w, k_a)`` and a
        load ``(H_0, H_delta)``."""
        spec = self.spec
        n = self.substeps(h, load0)
        dt = h / n
        ratio, micro, teeth, limit = spec.gear_ratio, self.micro, self.teeth, self.limit
        gear = spec.efficiency * ratio
        j, damp, standing, corner = self.inertia, spec.damping, self.standing, self.corner
        top, ramp = self.top, self.ramp
        reach = math.floor(limit * ratio / micro + 1e-9)     # whole microsteps inside the stop
        near = 2.0 * math.sqrt(2.0 * ramp * ARRIVED)
        stop = limit * ratio
        sin, sqrt, floor = math.sin, math.sqrt, math.floor
        a0, b0 = load0
        a_rate, b_rate, c_rate = (load1[0] - a0) / h, (load1[1] - b0) / h, (c1 - c0) / h

        def acceleration(tau, theta, w, count):
            speed = abs(w)
            amp = standing if speed <= corner else stepper_torque(spec, speed)
            hinge = a0 + a_rate * tau + (b0 + b_rate * tau) * theta / ratio
            return (amp * sin(teeth * (count * micro - theta)) - damp * w - hinge / gear) / j

        delta, w, p, v, count, peak = state
        theta = delta * ratio
        seen, k_w, k_a = feedback
        first, moved = delta, 0.0
        swept = twice = 0.0
        acc = acceleration(0.0, theta, w, count)
        for i in range(n):
            tau = (i + 0.5) * dt
            # the ramp generator (M5)
            wanted = (c0 + c_rate * tau - seen * count * micro / ratio
                      - k_w * (swept + 0.5 * dt * moved) - k_a * (twice + 0.5 * dt * swept))
            target = floor(max(-limit, min(limit, wanted)) * ratio / micro + 0.5)
            target = max(-reach, min(reach, target))
            gap = target - p
            if gap != 0.0 or v != 0.0:
                aim = min(top, sqrt(2.0 * ramp * abs(gap)))
                change = (aim if gap >= 0.0 else -aim) - v
                most = ramp * dt
                v += max(-most, min(most, change))
                p += v * dt
                if abs(target - p) < ARRIVED and abs(v) <= near:
                    p, v = float(target), 0.0
                if p - count >= 1.0 - 1e-9:
                    count = float(floor(p + 1e-9))
                elif count - p >= 1.0 - 1e-9:
                    count = float(-floor(-p + 1e-9))
            # the rotor: velocity Verlet, one evaluation of the torque per step
            w_half = w + 0.5 * dt * acc
            theta += dt * w_half
            if abs(theta) > stop:
                theta, w_half = math.copysign(stop, theta), 0.0
            acc = acceleration((i + 1) * dt, theta, w_half + 0.5 * dt * acc, count)
            if abs(theta) >= stop and acc * theta > 0.0:
                acc = 0.0
            w = w_half + 0.5 * dt * acc
            peak = max(peak, abs(teeth * (count * micro - theta)))
            now = theta / ratio - first
            twice += dt * (swept + 0.5 * dt * moved)
            swept += 0.5 * dt * (moved + now)
            moved = now
        end = theta / ratio
        return _middle(first, swept, end, h), (end, w, p, v, count, peak)

    def lost(self, load_angle: float) -> tuple[int, float]:
        """``(full steps, rad at the panel)`` a rotor this far behind has lost for good.

        The rotor rests only once per electrical cycle, four full steps (A9).
        """
        steps = 4 * round(load_angle / math.tau)
        return steps, steps * self.full / self.spec.gear_ratio
