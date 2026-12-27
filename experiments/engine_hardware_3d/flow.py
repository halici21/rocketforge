"""The gas on the section plane of the engine in ``engine.json``; writes ``field.npz``.

Injector to throat: one-dimensional isentropic flow. Throat to exit: the LIQ-14 march with every
station kept. Behind the exit: the same march with a constant-pressure boundary (new, prototype).
The jet has no mixing and no friction. Mass and axial momentum are checked at its end.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import numpy as np  # noqa: E402

from rocketforge.engineering.nozzle_contour import axisymmetric as ax  # noqa: E402
from rocketforge.engineering.nozzle_contour import bell_wall  # noqa: E402
from rocketforge.physics.compressible import FlowBranch, PerfectGas  # noqa: E402
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio, pressure_ratio  # noqa: E402

E = json.loads((HERE / "engine.json").read_text(encoding="utf-8"))
S, DEG, JET = E["stated"], math.pi / 180.0, 9.0                      # jet length in throat radii
g, rt, pc, t0 = E["gamma"], E["throat_radius"], S["chamber_pressure"], E["chamber_temperature"]
gas = PerfectGas(g)
R = g * (2 / (g + 1)) ** ((g + 1) / (g - 1)) * E["cstar"] ** 2 / t0  # c* closes R at this gamma
a0 = math.sqrt(g * R * t0)
wall = bell_wall(1.0, S["area_ratio"], S["bell_fraction"], S["downstream_radius"],
                 S["initial_angle"] * DEG, S["exit_angle"] * DEG)
m = ax._March(gas, ax._uniform, wall.radius, wall.slope, ax.CELLS)
state, x, rows = m.state, 0.0, []


def keep(x: float, edge: float, state: np.ndarray) -> None:
    u, t, p = m.primitive(m.faces * edge, state)
    q = u * u * (1 + t * t)
    temperature = 1 - (g - 1) * q / 2
    rows.append((x, edge, np.sqrt(q) * a0, temperature * t0, p / m.total_pressure * pc, np.sqrt(q / temperature), np.arctan(t)))


while x < wall.length:
    keep(x, wall.radius(x), state)
    k1, h, _ = m.rate(x, state, wall.slope(x))
    ahead = min(x + h, wall.length)
    h = ahead - x
    k2, _, _ = m.rate(ahead, state + h * k1, wall.slope(ahead))
    state, x = state + h / 2 * (k1 + k2), ahead
exit_row, edge = len(rows), wall.radius(x)
mass, impulse, area = state[0].sum(), state[1].sum(), edge ** 2
ambient = S["ambient"] / pc * m.total_pressure


def turned(state: np.ndarray, edge: float) -> float:
    """Slope of the jet's edge: the outer gas after it turns to the ambient pressure."""
    u, t, p = (float(v[-1]) for v in m.primitive(m.faces * edge, state))
    q = u * u * (1 + t * t)
    temperature = 1 - (g - 1) * q / 2
    mach, total = math.sqrt(q / temperature), p * temperature ** (-g / (g - 1))
    after = math.sqrt(max(2 / (g - 1) * ((ambient / total) ** ((1 - g) / g) - 1), 1.0001))
    return math.tan(math.atan(t) + float(ax.nu(after, gas)) - float(ax.nu(mach, gas)))


m._wall_pressure = lambda *_: ambient
while x < wall.length + JET:
    keep(x, edge, state)
    s1 = turned(state, edge)
    m.radius = lambda _x, r=edge: r
    k1, h, _ = m.rate(x, state, s1)
    h *= 0.8
    guess, wide = state + h * k1, edge + h * s1
    s2 = turned(guess, wide)
    m.radius = lambda _x, r=wide: r
    k2, _, _ = m.rate(x + h, guess, s2)
    edge, state, x = edge + h / 2 * (s1 + s2), state + h / 2 * (k1 + k2), x + h
lost = state[0].sum() / mass - 1
drift = state[1].sum() / (impulse + ambient * 0.5 * (edge ** 2 - area)) - 1
assert abs(lost) < 1e-9 and abs(drift) < 1e-6, (lost, drift)

n = ax.CELLS
ahead_x = np.array([-p[0] for p in E["wall"] if p[0] <= 0]) * -1.0
ahead_x = np.unique(np.concatenate([np.linspace(ahead_x[0], ahead_x[2], 30), np.linspace(ahead_x[2], 0, 70)]))[:-1]
radius = np.interp(ahead_x, [p[0] for p in E["wall"]], [p[1] for p in E["wall"]])
mach = np.array([mach_from_area_ratio((r / rt) ** 2, gas, FlowBranch.SUBSONIC).value for r in radius])
temp = 1 / (1 + (g - 1) / 2 * mach ** 2)
spread = lambda q: np.repeat(np.asarray(q, float)[:, None], n, 1)    # noqa: E731
pick = np.unique(np.concatenate([np.linspace(0, exit_row - 1, 120).astype(int),
                                 np.linspace(exit_row, len(rows) - 1, 220).astype(int)]))
col = lambda k: np.array([rows[i][k] for i in pick])                 # noqa: E731
slope = np.gradient(radius, ahead_x)
heights = (np.arange(n) + 0.5) / n
out = dict(x=np.concatenate([ahead_x, col(0) * rt]), edge=np.concatenate([radius, col(1) * rt]),
           speed=np.vstack([spread(mach * np.sqrt(temp) * a0), col(2)]),
           temperature=np.vstack([spread(temp * t0), col(3)]),
           pressure=np.vstack([spread(np.asarray(pressure_ratio(mach, gas)) * pc), col(4)]),
           mach=np.vstack([spread(mach), col(5)]),
           angle=np.vstack([np.arctan(slope[:, None] * heights), col(6)]))
axis, back = out["mach"][:, 0], out["x"] > wall.length * rt
fall = np.where(back[1:], np.diff(axis), 0.0)
out["shock_x"] = float(out["x"][int(np.argmin(fall))]) if fall.min() < -0.05 else float("nan")
np.savez_compressed(HERE / "field.npz", **out)
print(f"exit Mach on the axis {rows[exit_row - 1][5][0]:.3f}, exit pressure {rows[exit_row - 1][4].mean() / 1e5:.2f} bar, first axis shock at "
      f"{1e3 * out['shock_x']:.0f} mm, jet mass error {lost:.1e}, momentum error {drift:.1e}")
