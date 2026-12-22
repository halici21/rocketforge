"""PID design from the loop's distance to instability (AER-12).

AER-5 answers what stated gains do. This module answers which gains to state,
for the same frozen pitch model with the actuator that moves the panel: the
stated lag, or the DC servo of AER-10 with its own dynamics and hinge load.

The loop is cut at the controller's output. With ``G(s)`` from a nose-up
command to the attitude, actuator included, and the derivative on the measured
rate (AER-5 P6)::

    L(s) = (Kp + Ki/s + Kd s) G(s),       S(s) = 1 / (1 + L(s))

The **maximum sensitivity** ``M_s = max |S(i omega)|`` is the reciprocal of the
shortest distance from the Nyquist curve to -1 (Astrom & Murray, *Feedback
Systems*, sections 9.3 and 11.3). An airframe rings, so ``|L|`` can pass 1 more
than once, and then a gain margin and a phase margin read at one crossing can
both look good beside a poor ``M_s`` (their Example 9.8). The design therefore
limits ``M_s``; the classical margins are reported over **all** crossings.

The rule is Astrom and Hagglund's (*Advanced PID Control*, section 6.8): the
largest integral gain that keeps ``M_s`` under a stated limit. Here the
integral time ``Ti = Kp/Ki`` is stated, so that is the largest ``Kp``: with
``Ti`` free the rule picks almost pure integral action on an airframe that
rings (AER-12 D4). The first command of the step,
``Kp theta_step``, must also stay within the deflection limit. At that ``Kp``
the ``Kd`` with the lowest ``M_s`` is taken, up to ``Td = Kd/Kp = Ti/4``.

Everything here is linear: rate and deflection limits, a servo's deadband and a
stepper's ramp are left to the responses of AER-5/AER-11 and the flight of
AER-8. Design record: ``docs/engineering/design/AER12_PID_DESIGN.md``.
Pure, Qt-free, SI, angles in radians, frequencies in rad/s.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np

from rocketforge.core.result import Diagnostic, Severity, Solution, Status

from .actuator import ServoSpec, StepperSpec
from .control import Actuator, ControlAnalysis
from .pitch_control import (
    EFFECTORS,
    LqrWeights,
    PidGains,
    PitchModel,
    _duration,
    _error,
    check_motor_for,
    closed_loop_matrix,
    lqr_gain,
    panel_drive,
    pitch_model,
    servo_loop_matrix,
)
from .stability import analyse_vehicle

__all__ = [
    "GainMap",
    "LoopReport",
    "Margins",
    "PidDesign",
    "PitchDesign",
    "Plant",
    "design_pitch_pid",
    "design_pid",
    "evaluate_pid",
    "evaluate_state_feedback",
    "gain_map",
    "margins_of",
    "plant_with_lag",
    "plant_with_servo",
    "restate",
    "search_gains",
    "transfer",
    "ziegler_nichols",
]

MAP_KP, MAP_KD = 72, 48          # cells of the gain map
MAP_FREQUENCIES = 320
FINE_FREQUENCIES = 2000          # for the grids around the best cell, which set the gains
RIDGE_FRAMES, RIDGE_KD = 48, 160  # the walk up the map: frames, and Kd tried at each
CURVE_POINTS = 700               # frequencies of a Nyquist curve
POLE_STEP = 0.3                  # response samples: this over the fastest pole apart
RUNAWAY = 6.0                    # an unstable response is cut at this many commands
REFINEMENTS = 3                  # finer grids around the best cell
REFINE_CELLS = 25
SEARCH_KP, SEARCH_TD = 72, 56    # gains tried first, in ratio over SEARCH_SPAN of their limits
SEARCH_SPAN = 1e-4
DERIVATIVE_SHARE = 0.25          # largest Td/Ti: a PID of two real zeros
#: How far the map reaches past the largest stable Kp, and past the stated gains.
MAP_MARGIN = 1.25
SETTLED = 0.02


@dataclass(frozen=True, slots=True)
class Plant:
    """``x' = A x + B u``, ``u`` a nose-up command; states start [theta, alpha, omega, delta]."""

    a: np.ndarray
    b: np.ndarray
    sign: float                    # of M_delta: deflection = sign * u

    @property
    def order(self) -> int:
        return len(self.b)


@dataclass(frozen=True, slots=True)
class Margins:
    """How far a stable loop is from instability; the four margins are None when it is not."""

    stable: bool
    sensitivity: float             # M_s; it is no margin when the loop is unstable
    sensitivity_at: float          # rad/s
    crossovers: tuple[float, ...]  # rad/s, every |L| = 1
    gain_up: float | None          # factor on all gains that makes the loop unstable; inf: none
    gain_down: float | None        # the same below 1; 0: none
    phase: float | None            # rad of extra lag, over all crossovers; None without one
    delay: float | None            # s of extra delay


@dataclass(frozen=True, slots=True)
class LoopReport:
    """One set of gains on one plant."""

    gains: PidGains | None         # None: a state feedback
    margins: Margins
    poles: tuple[complex, ...]
    frequency: tuple[float, ...]
    loop: tuple[complex, ...]      # L(i omega)
    time: tuple[float, ...]        # attitude step
    theta: tuple[float, ...]       # per radian of command
    delta: tuple[float, ...]       # deflection per radian of command
    overshoot: float | None
    settling_time: float | None
    peak_delta: float              # rad per rad of command
    peak_rate: float               # rad/s per rad of command


@dataclass(frozen=True, slots=True)
class GainMap:
    kp: tuple[float, ...]
    kd: tuple[float, ...]
    #: [kp][kd]: the distance from the Nyquist curve to -1, 1/M_s; minus it where unstable
    distance: tuple[tuple[float, ...], ...]


@dataclass(frozen=True, slots=True)
class PidDesign:
    plant: Plant
    integral_time: float
    sensitivity_limit: float
    kp_limit: float                        # deflection limit / step
    map: GainMap
    gains: PidGains | None                 # None: no gains on the map keep the limit
    limited_by: str                        # "sensitivity", "deflection" or ""
    #: from a small Kp to the map's edge, each with its best Kd (or the last that held)
    ridge: tuple[PidGains, ...]


@dataclass(frozen=True, slots=True)
class PitchDesign:
    """The PID design of one vehicle at one burn instant."""

    model: PitchModel
    motor: str                       # "", "servo" or "stepper": what Pitch Control has chosen
    design: PidDesign
    stated_plant: Plant              # behind the stated actuator; the same one without a servo
    stated_map: GainMap | None       # with a servo: the map of the stated actuator, same axes
    duration: float                  # s, of the responses
    window: float                    # s, ten periods of the airframe: what a chart should show
    step: float                      # rad
    deflection_limit: float
    rate_limit: float                # rad/s, of the stated actuator or the servo unloaded
    lag: float
    stated: LoopReport | None        # the gains of Pitch Control
    designed: LoopReport | None
    nichols: LoopReport | None       # Ziegler-Nichols
    critical: tuple[float, float] | None    # its critical gain and period
    lqr: LoopReport | None


# -- plants and loops --------------------------------------------------------------------------


def plant_with_lag(model: PitchModel, lag: float) -> Plant:
    """The airframe behind the stated first-order actuator (AER-5 P5)."""
    sign = math.copysign(1.0, model.m_delta)
    a = closed_loop_matrix(model, lag, k=np.zeros(4))
    b = np.zeros(4)
    b[3] = sign / lag
    return Plant(a, b, sign)


def plant_with_servo(model: PitchModel, spec, inertia: float, load) -> Plant:
    """The airframe behind the DC servo's own linear loop and its hinge load (AER-11 M7)."""
    sign = math.copysign(1.0, model.m_delta)
    a = servo_loop_matrix(model, spec, inertia, load, k=np.zeros(4))
    b = np.zeros(5)
    b[4] = sign * spec.stall_torque * spec.kp / inertia
    return Plant(a, b, sign)


def transfer(plant: Plant, frequency) -> np.ndarray:
    """``x(i omega) / u``: one row per frequency, one column per state."""
    w = np.atleast_1d(np.asarray(frequency, dtype=float))
    n = plant.order
    left = 1j * w[:, None, None] * np.eye(n) - plant.a
    return np.linalg.solve(left, np.broadcast_to(plant.b, (len(w), n))[..., None])[..., 0]


def _pid_loop(plant: Plant, g: PidGains) -> Callable[[np.ndarray], np.ndarray]:
    def loop(w):
        x = transfer(plant, w)
        return (g.kp + g.ki / (1j * w)) * x[:, 0] + g.kd * x[:, 2]
    return loop


def _pid_matrix(plant: Plant, kp, ki, kd) -> np.ndarray:
    """Closed loop with the integral of the error as last state; gains may be arrays."""
    kp, ki, kd = (np.asarray(v, dtype=float) for v in (kp, ki, kd))
    n = plant.order
    m = np.zeros(kp.shape + (n + 1, n + 1))
    m[..., :n, :n] = plant.a
    m[..., :n, 0] -= kp[..., None] * plant.b
    m[..., :n, 2] -= kd[..., None] * plant.b
    m[..., :n, n] += ki[..., None] * plant.b
    m[..., n, 0] = -1.0
    return m


def _stable(eigenvalues, integral) -> np.ndarray:
    """Every pole in the left half-plane; a loop without Ki keeps its idle integral at zero."""
    ev = np.sort(np.asarray(eigenvalues).real, axis=-1)
    idle = np.asarray(integral) == 0.0
    return np.where(idle, (ev[..., -2] < 0.0) & (ev[..., -1] < 1e-9), ev[..., -1] < 0.0)


# -- margins -----------------------------------------------------------------------------------


def _frequencies(eigenvalues, points: int) -> np.ndarray:
    """A logarithmic grid over the loop's modes, dense around each lightly damped one."""
    sizes = [abs(v) for v in eigenvalues if abs(v) > 1e-9]
    low, high = min(sizes) / 100.0, max(sizes) * 30.0
    parts = [np.geomspace(low, high, points)]
    for v in eigenvalues:
        if abs(v.imag) > 1e-9:
            wide = max(abs(v.real), 1e-4 * abs(v))
            near = abs(v.imag) + wide * np.sinh(np.linspace(-4.0, 4.0, 61))
            parts.append(near[(near > low) & (near < high)])
    return np.unique(np.concatenate(parts))


def _root(f, a: float, b: float) -> float:
    """Bisection on a logarithmic axis; ``f`` changes sign between ``a`` and ``b``."""
    fa = f(a)
    for _ in range(60):
        mid = math.sqrt(a * b)
        fm = f(mid)
        if (fm > 0.0) == (fa > 0.0):
            a = mid
        else:
            b = mid
    return math.sqrt(a * b)


def margins_of(loop: Callable[[np.ndarray], np.ndarray], stable: bool, eigenvalues) -> Margins:
    """The margins of ``L(i omega)``; ``eigenvalues`` say where its features are.

    With several crossings the nearest one counts: the gain factor closest to 1
    on either side, the smallest extra lag, the smallest extra delay.
    """
    w = _frequencies(eigenvalues, 2400)
    values = loop(w)

    def one(x: float) -> complex:
        return complex(loop(np.array([x]))[0])

    distance = np.abs(1.0 + values)
    i = int(np.argmin(distance))
    near = np.geomspace(w[max(i - 1, 0)], w[min(i + 1, len(w) - 1)], 400)
    fine = np.abs(1.0 + loop(near))
    j = int(np.argmin(fine))
    s_m, s_at = float(fine[j]), float(near[j])

    size = np.log(np.abs(values))
    crossings = tuple(_root(lambda x: math.log(abs(one(x))), w[k], w[k + 1])
                      for k in np.flatnonzero(size[:-1] * size[1:] < 0.0))
    if not stable:
        return Margins(False, 1.0 / s_m, s_at, crossings, None, None, None, None)
    up, down = math.inf, 0.0
    imag = values.imag
    for k in np.flatnonzero(imag[:-1] * imag[1:] < 0.0):
        if values.real[k] >= 0.0 and values.real[k + 1] >= 0.0:
            continue
        real = one(_root(lambda x: one(x).imag, w[k], w[k + 1])).real
        if real >= 0.0:
            continue
        factor = -1.0 / real
        if factor > 1.0:
            up = min(up, factor)
        else:
            down = max(down, factor)
    lags = [((math.atan2(v.imag, v.real) + math.pi) % math.tau, x)
            for x in crossings for v in (one(x),)]
    phase = min((lag for lag, _ in lags), default=None)
    delay = min((lag / x for lag, x in lags), default=None)
    return Margins(True, 1.0 / s_m, s_at, crossings, up, down, phase, delay)


# -- one set of gains --------------------------------------------------------------------------


def _exponential(m: np.ndarray) -> np.ndarray:
    """``e^M`` by scaling, a Taylor series and squaring."""
    size = float(np.max(np.sum(np.abs(m), axis=1)))
    halvings = max(0, math.ceil(math.log2(size)) + 3) if size > 0.0 else 0
    x = m / 2.0 ** halvings
    out = term = np.eye(len(m))
    for i in range(1, 16):
        term = term @ x / i
        out = out + term
    for _ in range(halvings):
        out = out @ out
    return out


def _step(m: np.ndarray, drive: np.ndarray, poles,
          duration: float) -> tuple[np.ndarray, np.ndarray]:
    """The exact response of ``x' = M x + drive`` from rest at equal instants."""
    fastest = max(abs(p) for p in poles)
    points = int(min(8000.0, max(600.0, duration * fastest / POLE_STEP)))
    n = len(m)
    big = np.zeros((n + 1, n + 1))
    big[:n, :n], big[:n, n] = m, drive
    advance = _exponential(big * duration / points)
    x = np.zeros(n + 1)
    x[n] = 1.0
    states = [x]
    for _ in range(points):
        x = advance @ x
        states.append(x)
        if abs(x[0]) > RUNAWAY:
            break
    return np.arange(len(states)) * (duration / points), np.array(states)[:, :n]


def _report(plant, gains, loop, m, drive, stable, poles, duration) -> LoopReport:
    features = np.concatenate([np.linalg.eigvals(plant.a), poles])
    margins = margins_of(loop, stable, features)
    w = _frequencies(features, CURVE_POINTS)
    t, x = _step(m, drive, poles, duration)
    theta, delta = x[:, 0], x[:, 3]
    overshoot = settling = None
    if stable:
        overshoot = max(0.0, float(theta.max()) - 1.0)
        outside = np.flatnonzero(np.abs(theta - 1.0) > SETTLED)
        if len(outside) == 0 or outside[-1] < len(t) - 1:
            settling = 0.0 if len(outside) == 0 else float(t[outside[-1] + 1])
    rate = (x @ m.T)[:, 3] + drive[3]
    return LoopReport(gains, margins, tuple(complex(v) for v in poles),
                      tuple(w.tolist()), tuple(loop(w).tolist()), tuple(t.tolist()),
                      tuple(theta.tolist()), tuple(delta.tolist()), overshoot, settling,
                      float(np.max(np.abs(delta))), float(np.max(np.abs(rate))))


def evaluate_pid(plant: Plant, gains: PidGains, duration: float) -> LoopReport:
    m = _pid_matrix(plant, gains.kp, gains.ki, gains.kd)
    drive = np.append(plant.b * gains.kp, 1.0)
    poles = np.linalg.eigvals(m)
    return _report(plant, gains, _pid_loop(plant, gains), m, drive,
                   bool(_stable(poles, gains.ki)), poles, duration)


def evaluate_state_feedback(plant: Plant, k, duration: float) -> LoopReport:
    """An LQR's ``delta_c = -K [theta - theta_c, alpha, omega, delta]`` cut at the command."""
    gain = np.zeros(plant.order)
    gain[:4] = plant.sign * np.asarray(k, dtype=float)     # on the nose-up command

    def loop(w):
        return transfer(plant, w) @ gain

    m = plant.a - np.outer(plant.b, gain)
    poles = np.linalg.eigvals(m)
    return _report(plant, None, loop, m, plant.b * gain[0],
                   bool(np.all(poles.real < 0.0)), poles, duration)


def ziegler_nichols(plant: Plant) -> tuple[PidGains, float, float] | None:
    """``(gains, critical gain, critical period)`` by the frequency-response rule, or None.

    The proportional gain that first makes the loop oscillate gives ``Kp = 0.6
    k_c``, ``Ti = 0.5 T_c``, ``Td = 0.125 T_c`` (*Feedback Systems*, Table 10.1b).
    """
    own = np.linalg.eigvals(plant.a)
    small = PidGains(1e-6 / max(1e-12, float(np.max(np.abs(transfer(plant, [max(
        abs(v) for v in own)])[:, 0])))), 0.0, 0.0)
    if not _stable(np.linalg.eigvals(_pid_matrix(plant, small.kp, 0.0, 0.0)), 0.0):
        return None                                # the airframe needs more than a small gain
    w = _frequencies(own, 2400)

    def attitude(x):
        return transfer(plant, np.atleast_1d(x))[:, 0]

    g = attitude(w)
    best = None
    for k in np.flatnonzero(g.imag[:-1] * g.imag[1:] < 0.0):
        x = _root(lambda f: float(attitude(f)[0].imag), w[k], w[k + 1])
        real = float(attitude(x)[0].real)
        if real < 0.0 and (best is None or -1.0 / real < best[0]):
            best = (-1.0 / real, math.tau / x)
    if best is None:
        return None
    k_c, t_c = best
    kp = 0.6 * k_c
    return PidGains(kp, kp / (0.5 * t_c), kp * 0.125 * t_c), k_c, t_c


# -- the gain map and the design rule ----------------------------------------------------------


def gain_map(plant: Plant, kp, kd, integral_time: float,
             frequencies: int = MAP_FREQUENCIES) -> np.ndarray:
    """``1/M_s`` over a ``Kp`` by ``Kd`` grid with ``Ki = Kp/Ti``; negative where unstable.

    The distance to -1 passes zero where the loop does, so the sign makes the
    edge of the stable region an ordinary contour of the map.
    """
    kp, kd = np.meshgrid(np.asarray(kp, float), np.asarray(kd, float), indexing="ij")
    return _distances(plant, kp, kd, integral_time, frequencies)


def _distances(plant: Plant, kp, kd, integral_time: float, frequencies: int) -> np.ndarray:
    """The signed distance to -1 for each pair of two equal arrays."""
    stable = _stable(np.linalg.eigvals(_pid_matrix(plant, kp, kp / integral_time, kd)), kp)
    w = _frequencies(np.linalg.eigvals(plant.a), frequencies)
    x = transfer(plant, w)
    c_p = (1.0 + 1.0 / (1j * w * integral_time)) * x[:, 0]
    loops = kp[..., None] * c_p + kd[..., None] * x[:, 2]
    return np.where(stable, 1.0, -1.0) * _chord_distance(1.0 + loops)


def _chord_distance(z: np.ndarray) -> np.ndarray:
    """Shortest distance from 0 to the polyline through the last axis of ``z``.

    The nearest sample alone misses the curve by a part of its spacing, which
    shows as steps along the edge of the stable region, where the distance is 0.
    """
    start, along = z[..., :-1], np.diff(z, axis=-1)
    size = np.maximum(along.real ** 2 + along.imag ** 2, 1e-300)
    t = np.clip(-(start.real * along.real + start.imag * along.imag) / size, 0.0, 1.0)
    return np.min(np.abs(start + t * along), axis=-1)


def _extent(plant: Plant, shown, integral_time: float, kp_limit: float):
    """``(largest Kp, largest Kd)`` of the map: the stable region, the limit, the shown gains."""
    own_kp = max((g.kp for g in shown), default=0.0)
    own_kd = max((g.kd for g in shown), default=0.0)
    # a rate loop alone, Kd omega/u: past the gain that makes it oscillate no Kp helps
    w = _frequencies(np.linalg.eigvals(plant.a), 1200)
    rate = transfer(plant, w)[:, 2]
    turn = [-1.0 / v.real for a, v in zip(rate[:-1], rate[1:])
            if a.imag * v.imag < 0.0 and v.real < 0.0]
    if turn:
        kd_top = max(turn)
    else:
        # behind a first-order lag it never does: go to the crossover at the fastest pole
        fastest = max(abs(v) for v in np.linalg.eigvals(plant.a))
        kd_top = 1.0 / abs(transfer(plant, [fastest])[0, 2])
    kp = np.linspace(0.0, max(kp_limit, own_kp), 60)
    stable = gain_map(plant, kp, np.linspace(0.0, kd_top, 24), integral_time) > 0.0
    held = np.flatnonzero(stable.any(axis=1))
    kp_top = min(kp_limit, float(kp[held[-1]]) + kp[1]) if len(held) else kp_limit
    held = np.flatnonzero(stable.any(axis=0))
    kd_grid = np.linspace(0.0, kd_top, 24)
    kd_top = float(kd_grid[min(held[-1] + 1, 23)]) if len(held) else kd_top
    kp_top = MAP_MARGIN * max(kp_top, own_kp)
    kd_top = min(kd_top, DERIVATIVE_SHARE * integral_time * kp_top)
    return kp_top, MAP_MARGIN * max(kd_top, own_kd)


def _ridge(plant: Plant, integral_time: float, kp_top: float, kd_top: float):
    """The walk up the map: each Kp with the Kd that keeps -1 farthest away (Td <= Ti/4)."""
    kps = np.linspace(kp_top / RIDGE_FRAMES, kp_top, RIDGE_FRAMES)
    kds = np.linspace(0.0, kd_top, RIDGE_KD)
    walk, kd = [], 0.0
    for kp, row in zip(kps, gain_map(plant, kps, kds, integral_time)):
        j = int(np.argmax(np.where(kds <= DERIVATIVE_SHARE * integral_time * kp, row, -np.inf)))
        if row[j] > 0.0:
            kd = float(kds[j])
        walk.append(PidGains(float(kp), float(kp) / integral_time, kd))
    return tuple(walk)


def search_gains(plant: Plant, integral_time: float, sensitivity_limit: float,
                 kp_limit: float) -> PidGains | None:
    """The largest Kp whose loop keeps ``M_s`` at the limit, with its best Kd; None without one.

    The search covers every ``Kp`` up to its limit and every ``Td`` up to
    ``Ti/4`` and does not know the map, so what the map shows cannot change it.
    ``Kp`` at its limit is a point of the grid: a design held by it meets it.
    """
    td_limit, closest = DERIVATIVE_SHARE * integral_time, 1.0 / sensitivity_limit
    kps = np.geomspace(SEARCH_SPAN * kp_limit, kp_limit, SEARCH_KP)
    tds = np.append(0.0, np.geomspace(SEARCH_SPAN * td_limit, td_limit, SEARCH_TD))
    kps[-1], tds[-1] = kp_limit, td_limit
    gains, frequencies = None, MAP_FREQUENCIES
    for _ in range(REFINEMENTS + 1):
        kp, td = np.meshgrid(kps, tds, indexing="ij")
        distance = _distances(plant, kp, kp * td, integral_time, frequencies)
        rows = np.flatnonzero((distance >= closest).any(axis=1))
        if len(rows) == 0:
            break
        i, j = int(rows[-1]), int(np.argmax(distance[rows[-1]]))
        gains = PidGains(float(kps[i]), float(kps[i]) / integral_time, float(kps[i] * tds[j]))
        # one cell back too: the finer frequencies can find a peak the coarse ones missed
        kps = np.linspace(kps[max(i - 1, 0)], kps[min(i + 1, len(kps) - 1)], REFINE_CELLS)
        tds = np.linspace(tds[max(j - 1, 0)], tds[min(j + 1, len(tds) - 1)], REFINE_CELLS)
        frequencies = FINE_FREQUENCIES
    return gains


def design_pid(plant: Plant, integral_time: float, sensitivity_limit: float, step: float,
               deflection_limit: float, stated: PidGains | None = None,
               axes_of: Plant | None = None) -> PidDesign:
    """The gains the rule picks on one plant, and the map around them.

    ``axes_of`` is the plant whose stable region sets the axes of the map.
    """
    kp_limit = deflection_limit / abs(step)
    gains = search_gains(plant, integral_time, sensitivity_limit, kp_limit)
    kp_top, kd_top = _extent(axes_of or plant, [g for g in (stated, gains) if g is not None],
                             integral_time, kp_limit)
    kps, kds = np.linspace(0.0, kp_top, MAP_KP), np.linspace(0.0, kd_top, MAP_KD)
    distance = gain_map(plant, kps, kds, integral_time)
    limited = "" if gains is None else (
        "deflection" if gains.kp >= kp_limit * (1.0 - 1e-9) else "sensitivity")
    return PidDesign(plant, integral_time, sensitivity_limit, kp_limit,
                     GainMap(tuple(kps.tolist()), tuple(kds.tolist()),
                             tuple(tuple(row) for row in distance.tolist())),
                     gains, limited, _ridge(plant, integral_time, kp_top, kd_top))


# -- the vehicle -------------------------------------------------------------------------------


def _check(control, actuator, effector, t, step, integral_time, sensitivity_limit, motor):
    errors = []
    if effector not in EFFECTORS or (effector == "tvc" and control.thrust_vector is None):
        errors.append(_error("DESIGN_INPUT_INVALID",
                             "Choose fins, or state the gimbal angle on Control Surfaces for "
                             "thrust-vector control.", "effector"))
    if not all(v is not None and v > 0.0 for v in (actuator.bandwidth, actuator.rate)):
        errors.append(_error("ACTUATOR_NOT_STATED",
                             "State the actuator bandwidth and rate on Control Surfaces; the "
                             "design needs the actuator model.", "actuator"))
    if not (math.isfinite(t) and math.isfinite(step) and step != 0.0):
        errors.append(_error("DESIGN_INPUT_INVALID",
                             "State the burn instant and an attitude step other than 0.", "step"))
    if not (math.isfinite(integral_time) and integral_time > 0.0):
        errors.append(_error("DESIGN_INPUT_INVALID", "The integral time is > 0.",
                             "integral_time"))
    if not (math.isfinite(sensitivity_limit) and sensitivity_limit > 1.0):
        errors.append(_error("DESIGN_INPUT_INVALID",
                             "The sensitivity limit is > 1: the loop fades at high frequency, "
                             "where S is 1.", "sensitivity_limit"))
    if motor is not None:
        errors += check_motor_for(effector, motor)
    return errors


def design_pitch_pid(vehicle, control: ControlAnalysis, actuator: Actuator, effector: str,
                     t: float, step: float, integral_time: float, sensitivity_limit: float,
                     stated: PidGains | None = None, weights: LqrWeights | None = None,
                     jet_damping: float | None = None,
                     motor: ServoSpec | StepperSpec | None = None) -> Solution[PitchDesign]:
    """The gain map, the designed gains and the loops beside them, at one burn instant.

    ``motor`` is what moves the panel on Pitch Control. A servo's own linear
    loop takes the place of the stated lag. A stepper has none (AER-11 M7): the
    design then uses the stated actuator and says so.
    """
    errors = _check(control, actuator, effector, t, step, integral_time, sensitivity_limit, motor)
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    aero = analyse_vehicle(vehicle, control.state.mach).value
    model = pitch_model(vehicle, control, effector, t, jet_damping, aero)
    if model.m_delta == 0.0:
        return Solution(None, Status.NO_SOLUTION, (_error(
            "NO_CONTROL_MOMENT",
            "The chosen effector gives no pitching moment at this instant (no thrust for "
            "TVC, or the control force acts at the CG).", "effector"),))
    lag = 1.0 / (2.0 * math.pi * actuator.bandwidth)
    limit = (control.surface if effector == "fins" else control.thrust_vector).max_deflection
    lagged = plant = plant_with_lag(model, lag)
    rate_limit, kind = actuator.rate, ""
    if isinstance(motor, ServoSpec):
        drive, load = panel_drive(vehicle, control, motor)
        plant = plant_with_servo(model, motor, drive.inertia, load)
        rate_limit, kind = motor.no_load_speed, "servo"
    elif motor is not None:
        kind = "stepper"
    usable = stated if stated is not None and stated.kp > 0.0 else None
    design = design_pid(plant, integral_time, sensitivity_limit, step, limit, usable, lagged)
    stated_map = None
    if kind == "servo":
        m = design.map
        stated_map = GainMap(m.kp, m.kd, tuple(tuple(r) for r in gain_map(
            lagged, m.kp, m.kd, integral_time).tolist()))

    own = np.linalg.eigvals(model.matrices()[0])
    rings = max((abs(v.imag) for v in own), default=0.0)
    window = 10.0 * math.tau / rings if rings > 1e-9 else 6.0 * model.path_time_constant
    slow = [] if design.gains is None else [complex(v) for v in np.linalg.eigvals(_pid_matrix(
        plant, design.gains.kp, design.gains.ki, design.gains.kd))]
    duration = max(window, _duration(model, own, slow))

    def report(gains):
        return None if gains is None else evaluate_pid(plant, gains, duration)

    nichols = ziegler_nichols(plant)
    k = None if weights is None else lqr_gain(model, lag, weights)
    result = PitchDesign(
        model, kind, design, lagged, stated_map, duration, window, abs(step), limit, rate_limit,
        lag, report(usable), report(design.gains), report(nichols and nichols[0]),
        nichols and nichols[1:],
        None if k is None else evaluate_state_feedback(plant, k, duration))
    return _solution(result)


def restate(design: PitchDesign, gains: PidGains) -> Solution[PitchDesign]:
    """The same design beside other stated gains; the map and the design stay."""
    return _solution(replace(design, stated=evaluate_pid(design.design.plant, gains,
                                                         design.duration)))


def _solution(result: PitchDesign) -> Solution[PitchDesign]:
    notes = _notes(result)
    status = Status.OK_WITH_WARNINGS if any(n.severity is Severity.WARNING for n in notes) \
        else Status.OK
    return Solution(result, status, tuple(notes))


def _notes(r: PitchDesign) -> list[Diagnostic]:
    notes = []

    def note(code, severity, message, field="design"):
        notes.append(Diagnostic(code, severity, message, field))

    behind = "the DC servo" if r.motor == "servo" else "the stated actuator"
    d, limit = r.design, r.design.sensitivity_limit
    if d.gains is None:
        note("NO_GAINS_KEEP_LIMIT", Severity.WARNING,
             f"No PID with this integral time keeps M_s at or below {limit:.3g} behind {behind}. "
             "Allow a larger M_s, state a longer integral time, or change the actuator.")
    elif d.limited_by == "deflection":
        note("DESIGN_HELD_BY_DEFLECTION", Severity.INFO,
             f"The deflection limit holds K_p, not the stability: a {math.degrees(r.step):.3g}° "
             f"step already commands {math.degrees(r.deflection_limit):.3g}°. A smaller step "
             "allows a faster loop.")
    if r.stated is not None and not r.stated.margins.stable:
        note("STATED_GAINS_UNSTABLE", Severity.WARNING,
             f"The gains of Pitch Control are unstable behind {behind}.", "stated")
    elif r.stated is not None and r.stated.margins.sensitivity > limit:
        note("STATED_GAINS_PAST_LIMIT", Severity.INFO,
             f"The gains of Pitch Control hold, with M_s {r.stated.margins.sensitivity:.3g}: "
             "closer to instability than the limit allows.", "stated")
    if r.designed is not None:
        needed = r.designed.peak_rate * r.step
        if needed > r.rate_limit:
            note("DESIGN_RATE_DEMAND", Severity.INFO,
                 f"The linear step response asks the panel for {math.degrees(needed):.0f}°/s; "
                 f"{behind} gives at most {math.degrees(r.rate_limit):.0f}°/s. Pitch Control "
                 "shows the response with that limit.", "actuator")
        settled = r.designed.settling_time
        if settled is None or settled > r.window:
            note("INTEGRAL_TAIL", Severity.INFO,
                 "The attitude settles " + ("later than the response computed here"
                                            if settled is None else f"after {settled:.3g} s")
                 + ": the integral term removes the last part of the error slowly. A shorter "
                 "T_i shortens that tail and leans the loop on its integral term; check such "
                 "gains on Controlled Flight, where the speed changes.", "integral_time")
        if len(r.designed.margins.crossovers) > 1:
            note("SEVERAL_CROSSOVERS", Severity.INFO,
                 f"|L| passes 1 at {len(r.designed.margins.crossovers)} frequencies, because "
                 "the airframe rings. Read M_s; a phase margin taken at one of them can "
                 "mislead.", "margins")
    if r.lqr is not None and not r.lqr.margins.stable:
        note("LQR_UNSTABLE_BEHIND_SERVO", Severity.WARNING,
             "The LQR gain of Pitch Control was solved with the stated actuator; behind the DC "
             "servo that loop is unstable.", "lqr")
    if r.motor == "stepper":
        note("STEPPER_HAS_NO_LINEAR_LOOP", Severity.INFO,
             "A stepper answers a small and a large command differently, so it has no "
             "transfer function. The design uses the stated actuator. Compute Pitch Control "
             "with the stepper before you trust these gains: a step can still outrun its ramp.",
             "motor")
    return notes
