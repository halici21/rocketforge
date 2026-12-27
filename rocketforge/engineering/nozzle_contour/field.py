"""The gas inside the nozzle and in the free jet behind it, point by point (HW-1).

:func:`nozzle_field` runs the march of :mod:`.axisymmetric` and keeps its stations. Behind the
exit the same scheme goes on with a free edge in place of the wall: the pressure there is the
ambient pressure, and the edge follows the gas. The edge's angle comes from the simple wave that
takes the outermost gas to the ambient pressure (Prandtl-Meyer), so it also bends a slightly
overexpanded jet inward.

The jet has no friction, no mixing with the air and no burning in it. A jet whose shocks leave a
subsonic pocket behind them (a Mach disc) has no solution here: the field then ends ahead of the
pocket and ``stopped`` says why.

Design record: ``docs/engineering/design/HW1_ENGINE_HARDWARE.md`` section 5. Lengths in throat
radii, pressure and temperature over their stagnation values, speed over the stagnation speed of
sound.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from rocketforge.physics.compressible import PerfectGas

from .axisymmetric import CELLS, FlowError, _March, _uniform, nu

__all__ = ["GasField", "nozzle_field"]

#: The jet's step over the wall-bounded one: the free edge moves with the gas.
_JET_STEP = 0.8


@dataclass(frozen=True, slots=True)
class GasField:
    """Station by station from the throat. The arrays are (stations, cells), axis first."""

    x: np.ndarray                    # stations
    edge: np.ndarray                 # the wall's or the jet's radius there
    mach: np.ndarray
    angle: np.ndarray                # rad, away from the axis
    pressure: np.ndarray
    temperature: np.ndarray
    speed: np.ndarray
    exit_station: int                # the last station at the nozzle's exit
    mass_error: float                # of the last station against the throat
    momentum_error: float            # of the jet's end against the exit; 0 without a jet
    stopped: str = ""                # why the jet ends early

    def shock_station(self) -> int | None:
        """Where the jet's shock first meets the axis, or None when the jet has none."""
        axis = self.mach[self.exit_station:, 0]
        if len(axis) < 3:
            return None
        fall = np.diff(axis)
        worst = int(np.argmin(fall))
        return self.exit_station + worst if fall[worst] < -0.02 * axis[worst] else None


def _rows(march: _March, state: np.ndarray, edge: float) -> tuple[np.ndarray, ...]:
    u, t, p = march.primitive(march.faces * edge, state)
    square = u * u * (1.0 + t * t) / (march.gamma - 1.0) / march.enthalpy    # (V / a0)^2
    temperature = 1.0 - 0.5 * (march.gamma - 1.0) * square
    return (np.sqrt(square / temperature), np.arctan(t), p / march.total_pressure, temperature,
            np.sqrt(square))


def _edge_slope(march: _March, state: np.ndarray, edge: float, ambient: float) -> float:
    """The free edge's slope: the outermost gas after the wave that brings it to ``ambient``."""
    mach, angle, pressure, temperature, _speed = (float(v[-1]) for v in _rows(march, state, edge))
    exponent = (march.gamma - 1.0) / march.gamma
    total = pressure / temperature ** (1.0 / exponent)
    square = 2.0 / (march.gamma - 1.0) * ((total / ambient) ** exponent - 1.0)
    if square <= 1.0:
        raise FlowError("the ambient pressure would slow the jet's edge below Mach 1")
    return math.tan(angle + float(nu(math.sqrt(square), march.gas)) - float(nu(mach, march.gas)))


def nozzle_field(gas: PerfectGas, radius: Callable[[float], float],
                 slope: Callable[[float], float], length: float, *,
                 ambient: float | None = None, jet_length: float = 0.0, cells: int = CELLS,
                 stations: int = 160) -> GasField:
    """The field from the throat to ``jet_length`` behind the exit.

    ``ambient`` is the outside pressure over the stagnation pressure; without it, or with a
    ``jet_length`` of zero, the field ends at the exit. At most ``stations`` stations are kept
    on each side of the exit; the march itself uses all of its own.
    """
    if not (math.isfinite(length) and length > 0.0):
        raise ValueError("the nozzle length must be finite and above zero")
    if ambient is not None and not (math.isfinite(ambient) and 0.0 < ambient < 1.0):
        raise ValueError("the ambient pressure must be between zero and the stagnation pressure")
    march = _March(gas, _uniform, radius, slope, cells)
    state, x, rows = march.state, 0.0, []
    mass = float(state[0].sum())
    while x < length:
        rows.append((x, radius(x), *_rows(march, state, radius(x))))
        here, step, _wall = march.rate(x, state, slope(x))
        ahead = min(x + step, length)
        step = ahead - x
        there, _step, _wall = march.rate(ahead, state + step * here, slope(ahead))
        state, x = state + 0.5 * step * (here + there), ahead
    edge = radius(x)
    rows.append((x, edge, *_rows(march, state, edge)))
    last, stopped, drift = len(rows) - 1, "", 0.0
    if ambient is not None and jet_length > 0.0:
        outside = ambient * march.total_pressure
        impulse, area = float(state[1].sum()), edge ** 2
        march._wall_pressure = lambda *_args: outside                # noqa: SLF001 - the free edge
        end = x + jet_length
        try:
            while x < end:
                first = _edge_slope(march, state, edge, ambient)
                march.radius = lambda _x, r=edge: r
                here, step, _wall = march.rate(x, state, first)
                step *= _JET_STEP
                guess, wide = state + step * here, edge + step * first
                second = _edge_slope(march, guess, wide, ambient)
                march.radius = lambda _x, r=wide: r
                there, _step, _wall = march.rate(x + step, guess, second)
                new_state = state + 0.5 * step * (here + there)
                new_edge = edge + 0.5 * step * (first + second)
                row = (x + step, new_edge, *_rows(march, new_state, new_edge))
                state, edge, x = new_state, new_edge, x + step
                rows.append(row)
        except FlowError as error:
            stopped = str(error)
        balance = impulse + outside * 0.5 * (edge ** 2 - area)
        drift = float(state[1].sum()) / balance - 1.0
    pick = np.unique(np.concatenate([
        np.linspace(0, last, min(stations, last + 1)).round().astype(int),
        np.linspace(last, len(rows) - 1, min(stations, len(rows) - last)).round().astype(int)]))
    columns = [np.array([rows[i][k] for i in pick]) for k in range(7)]
    return GasField(*columns, exit_station=int(np.searchsorted(pick, last)),
                    mass_error=float(state[0].sum()) / mass - 1.0, momentum_error=drift,
                    stopped=stopped)
