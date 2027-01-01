"""Divergence loss: a two-dimensional supersonic flow marched along a nozzle wall.

Steady, inviscid, axisymmetric flow of a perfect gas with one total enthalpy::

    d(r F)/dx + d(r G)/dr = (0, 0, p)
    F = (rho u, rho u^2 + p, rho u v),  G = (rho v, rho u v, rho v^2 + p)

While u is supersonic this is hyperbolic in x, so the flow is marched from the
throat plane to the exit. Finite volumes lie between the axis and the wall, their
faces at constant r/r_w, so mass and momentum are kept to rounding. The cells
have van Leer limited slopes, the steps are Heun's, and the side fluxes are HLL
between the two characteristic slopes tan(theta -+ mu). At the wall only the
pressure acts: that of the last cell's gas after it turns isentropically onto
the wall's direction. Weak shocks, which a cone's throat corner can send
downstream (NASA SP-8120 p. 17), are captured.

The flow enters uniform at Mach 1.01. That leaves out the uneven flow of a real
throat; SP-8120 p. 10 found no effect of it on the efficiency for upstream radii
from 1.5 down to 0.6 throat radii. No friction, no chemistry, one gamma.

Lengths in throat radii. Design record:
``docs/engineering/design/LIQ14_NOZZLE_CONTOUR.md`` section 5.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

import numpy as np

from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import (
    mach_from_area_ratio,
    pressure_ratio,
    temperature_ratio,
)
from rocketforge.physics.compressible.prandtl_meyer import mach_from_nu, nu

__all__ = ["CELLS", "START_MACH", "AxisymmetricFlow", "FlowError", "march_nozzle"]

#: A sonic start has vertical characteristics. At this Mach number the flow is 0.008 % below choked.
START_MACH: Final = 1.01
#: Cells from axis to wall. Doubling them moves the efficiency by less than 0.0001 (§9). The wall
#: pressure near a weak shock needs a second grid to show whether it is resolved (``V4_NUMERICS.md``).
CELLS: Final = 120
_COURANT: Final = 0.45

Inlet = Callable[[np.ndarray], tuple[np.ndarray, np.ndarray]]


class FlowError(ValueError):
    """The flow along this wall cannot be marched to the exit."""


@dataclass(frozen=True, slots=True)
class AxisymmetricFlow:
    """The marched flow. Pressures over the chamber total pressure."""

    vacuum_thrust_coefficient: float         # of the choked flow
    ideal_vacuum_thrust_coefficient: float   # one-dimensional, same gamma and area ratio
    wall: tuple[tuple[float, float, float], ...]   # (x, r, p_wall/p0), throat to exit
    mass_defect: float                       # exit over throat mass flow, less 1
    exit_mach: tuple[float, ...]             # in each cell, axis to wall
    exit_angle: tuple[float, ...]

    @property
    def efficiency(self) -> float:
        """Vacuum thrust coefficient over the one-dimensional ideal."""
        return self.vacuum_thrust_coefficient / self.ideal_vacuum_thrust_coefficient

    @property
    def loss(self) -> float:
        """What divergence takes off Cf. The same at every ambient pressure."""
        return self.ideal_vacuum_thrust_coefficient - self.vacuum_thrust_coefficient

    @property
    def exit_wall_pressure(self) -> float:
        return self.wall[-1][2]

    @property
    def lowest_wall_pressure(self) -> tuple[float, float]:
        """``(pressure, area ratio)`` where the wall pressure is lowest."""
        _x, r, p = min(self.wall, key=lambda point: point[2])
        return p, r * r


def _limited(value: np.ndarray, mirror: float) -> np.ndarray:
    """Half the van Leer slope of each cell; ``mirror`` is the sign of the ghost across the axis."""
    steps = np.diff(value, prepend=mirror * value[0])
    ahead = np.append(steps[1:], steps[-1])
    product = steps * ahead
    rising = product > 0.0
    out = np.zeros_like(value)
    out[rising] = product[rising] / (steps[rising] + ahead[rising])
    return out


class _March:
    """One flow. Units: total density, total speed of sound and throat radius are 1."""

    def __init__(self, gas: PerfectGas, inlet: Inlet, radius: Callable[[float], float],
                 slope: Callable[[float], float], cells: int) -> None:
        self.gas, self.gamma = gas, gas.gamma
        self.kappa = (gas.gamma - 1.0) / gas.gamma
        self.enthalpy = 1.0 / (gas.gamma - 1.0)
        self.total_pressure = 1.0 / gas.gamma
        self.radius, self.slope = radius, slope
        self.faces = np.linspace(0.0, 1.0, cells + 1)
        r = self.faces * radius(0.0)
        self.state = np.zeros((3, cells))
        mach, angle = inlet(0.5 * (r[1:] + r[:-1]))
        pressure = self.total_pressure * np.asarray(pressure_ratio(mach, gas))
        speed = mach * np.sqrt(np.asarray(temperature_ratio(mach, gas)))
        self.state[:] = (self._flux(speed * np.cos(angle), np.tan(angle), pressure)[0]
                         * self._areas(r))

    @staticmethod
    def _areas(r: np.ndarray) -> np.ndarray:
        return 0.5 * (r[1:] ** 2 - r[:-1] ** 2)

    def _flux(self, u: np.ndarray, t: np.ndarray, p: np.ndarray):
        """F, G and the two characteristic slopes; ``t`` is v/u."""
        v = u * t
        half = 0.5 * (u * u + v * v)
        density = p / (self.kappa * (self.enthalpy - half))
        sound = self.gamma * p / density
        excess = u * u - sound
        if not np.all(excess > 0.0):
            raise FlowError("the axial flow does not stay supersonic along this wall")
        m = density * u
        root = np.sqrt(sound * (2.0 * half - sound))
        return (np.array((m, m * u + p, m * v)), np.array((m * t, m * v, m * v * t + p)),
                (u * v - root) / excess, (u * v + root) / excess)

    def primitive(self, r: np.ndarray, state: np.ndarray):
        """u, v/u and p of each cell: the supersonic root of F at the one total enthalpy."""
        mass, impulse, radial = state / self._areas(r)
        v = radial / mass
        c = 0.5 * (self.gamma + 1.0) / self.gamma
        inside = impulse ** 2 - 4.0 * mass ** 2 * c * self.kappa * (self.enthalpy - 0.5 * v * v)
        if not np.all(inside > 0.0):
            raise FlowError("the axial flow does not stay supersonic along this wall")
        u = (impulse + np.sqrt(inside)) / (2.0 * mass * c)
        return u, v / u, impulse - mass * u

    def rate(self, x: float, state: np.ndarray, wall_slope: float
             ) -> tuple[np.ndarray, float, float]:
        """d(state)/dx, the longest stable step and the wall pressure over the total pressure."""
        r = self.faces * self.radius(x)
        u, t, p = self.primitive(r, state)
        log_p = np.log(p)
        du, dt, dp = _limited(u, 1.0), _limited(t, -1.0), _limited(log_p, 1.0)
        fa, ga, low_a, high_a = self._flux(u + du, t + dt, np.exp(log_p + dp))       # outer edges
        fb, gb, low_b, high_b = self._flux((u - du)[1:], (t - dt)[1:], np.exp((log_p - dp)[1:]))
        face = (self.faces * wall_slope)[1:-1]
        low = np.minimum(np.minimum(low_a[:-1], low_b) - face, 0.0)
        high = np.maximum(np.maximum(high_a[:-1], high_b) - face, 0.0)
        left, right = ga[:, :-1] - face * fa[:, :-1], gb - face * fb
        flux = np.zeros((3, r.size))
        flux[:, 1:-1] = ((high * left - low * right + high * low * (fb - fa[:, :-1]))
                         / (high - low) * r[1:-1])
        wall = self._wall_pressure(float((u + du)[-1]), float((t + dt)[-1]),
                                   math.exp(float((log_p + dp)[-1])), wall_slope)
        flux[1:, -1] = -wall_slope * wall * r[-1], wall * r[-1]
        out = flux[:, :-1] - flux[:, 1:]
        out[2] += p * np.diff(r)
        fastest = max(float(high.max()), -float(low.min()), float(high_a[-1]) - wall_slope)
        return out, _COURANT * float(r[1]) / fastest, wall / self.total_pressure

    def _wall_pressure(self, u: float, t: float, p: float, wall_slope: float) -> float:
        """The pressure after the gas at the wall's edge turns onto the wall."""
        speed2 = u * u * (1.0 + t * t)
        sound2 = (self.gamma - 1.0) * (self.enthalpy - 0.5 * speed2)
        mach = math.sqrt(speed2 / sound2)
        turned = float(nu(mach, self.gas)) + math.atan(wall_slope) - math.atan(t)
        solution = mach_from_nu(max(turned, 0.0), self.gas)
        if solution.value is None:
            raise FlowError("the gas cannot turn onto this wall")
        return p * float(pressure_ratio(float(solution.value), self.gas)
                         / pressure_ratio(mach, self.gas))


def _uniform(heights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return np.full_like(heights, START_MACH), np.zeros_like(heights)


def march_nozzle(gas: PerfectGas, radius: Callable[[float], float],
                 slope: Callable[[float], float], length: float, *, cells: int = CELLS,
                 inlet: Inlet = _uniform) -> AxisymmetricFlow:
    """The flow from the throat plane to ``length``, and its thrust.

    ``radius(x)`` and ``slope(x)`` are the wall, with ``radius(0) = 1``. ``inlet``
    maps radial positions at x = 0 to ``(mach, flow angle)``; the default is the
    uniform flow of :data:`START_MACH`.
    """
    if not (math.isfinite(length) and length > 0.0):
        raise ValueError("the nozzle length must be finite and above zero")
    flow = _March(gas, inlet, radius, slope, cells)
    state, x = flow.state, 0.0
    mass = float(state[0].sum())
    wall = []
    while x < length:
        here, step, pressure = flow.rate(x, state, slope(x))
        wall.append((x, radius(x), pressure))
        step = min(step, length - x)
        ahead = x + step if x + step < length else length
        there, _step, _pressure = flow.rate(ahead, state + step * here, slope(ahead))
        state, x = state + 0.5 * step * (here + there), ahead
    wall.append((x, radius(x), flow.rate(x, state, slope(x))[2]))
    u, t, p = flow.primitive(flow.faces * radius(x), state)
    speed2 = u * u * (1.0 + t * t)
    mach = np.sqrt(speed2 / ((gas.gamma - 1.0) * (flow.enthalpy - 0.5 * speed2)))
    # thrust per unit of choked flow, so the sub-choked start does not count as a loss
    choked = 0.5 * float(pressure_ratio(1.0, gas)) / math.sqrt(float(temperature_ratio(1.0, gas)))
    thrust = 2.0 * float(state[1].sum()) / flow.total_pressure * choked / mass
    expansion = radius(x) ** 2
    one_d = mach_from_area_ratio(expansion, gas, FlowBranch.SUPERSONIC).value
    ideal = (expansion * float(pressure_ratio(one_d, gas)) * (1.0 + gas.gamma * one_d ** 2))
    return AxisymmetricFlow(thrust, ideal, tuple(wall), float(state[0].sum()) / mass - 1.0,
                            tuple(float(m) for m in mach), tuple(float(a) for a in np.arctan(t)))
