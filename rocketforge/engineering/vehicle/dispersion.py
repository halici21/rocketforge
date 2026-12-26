"""Flight dispersion by Monte Carlo (AER-6c).

The nominal flight of AER-6a/AER-6b, flown again with stated inputs drawn
from independent normal distributions (H1), on the SplitMix64 + Box-Muller
stream of the turbulence model (H3). Each run draws its values in a fixed
order whether or not a deviation is zero, so changing one deviation does not
reshuffle the others. A run is one step of a generator (H6), so a caller can
interleave runs with other work and stop early.

Statistics (H5): mean, sample deviation, the inclusive quantiles (linear
interpolation between order statistics), the standard error of the mean,
binomial standard errors for fractions, and the 95 % ellipse of the apogee
position from its 2x2 covariance (k = sqrt(-2 ln 0.05)).

Design record: ``docs/engineering/design/AER6C_DISPERSION.md``.
Pure, Qt-free, SI. Angles in radians.
"""

from __future__ import annotations

import dataclasses
import math
import statistics
from dataclasses import dataclass
from typing import Iterator

from rocketforge.core.result import Diagnostic, Severity, Solution, Status
from rocketforge.physics.flight import GaussianStream

from .flight import Flight, FlightInputs, simulate_flight
from .flight6 import simulate_flight_6dof
from .geometry import Vehicle, layout

__all__ = [
    "COARSE_QUANTILE_RUNS",
    "ELLIPSE_95",
    "MAX_RUNS",
    "MAX_SCALE_SIGMA",
    "PATH_POINTS",
    "QUANTITIES",
    "Dispersion",
    "DispersionRun",
    "DispersionSummary",
    "Draw",
    "Spread",
    "binomial_error",
    "check_dispersion",
    "draws",
    "ellipse",
    "quantile",
    "run_dispersion",
    "summarise",
]

#: H5: the 95 % ellipse of a bivariate normal, sqrt(-2 ln 0.05) deviations.
ELLIPSE_95 = math.sqrt(-2.0 * math.log(0.05))
#: H2: a scale deviation keeps (1 + sigma z) positive for |z| < 5.
MAX_SCALE_SIGMA = 0.2
#: H2: the CG shift deviation, as a fraction of the body length.
MAX_CG_SIGMA_FRACTION = 0.1
MAX_RUNS = 1000
#: H6: the points kept of each run's path; the samples themselves are dropped
#: (one flight of the small example holds about 2.8 MB of samples).
PATH_POINTS = 40
#: H5: below this many runs the 5 % and 95 % quantiles rest on one or two values.
COARSE_QUANTILE_RUNS = 20


@dataclass(frozen=True, slots=True)
class Dispersion:
    """One standard deviation per input; zero holds the input at its nominal value."""

    runs: int = 50
    seed: int = 1
    thrust_sigma: float = 0.0          # fraction of the curve
    drag_sigma: float = 0.0            # fraction of C_D0
    dry_mass_sigma: float = 0.0        # fraction of the dry mass
    dry_cg_sigma: float = 0.0          # m
    elevation_sigma: float = 0.0       # rad
    azimuth_sigma: float = 0.0         # rad, 6-DOF
    wind_speed_sigma: float = 0.0      # m/s
    wind_direction_sigma: float = 0.0  # rad, 6-DOF with a stated direction
    vary_gusts: bool = True
    min_rail_speed: float | None = None  # m/s, for the fraction below it


@dataclass(frozen=True, slots=True)
class Draw:
    """The standard normal values of one run, in H3's order, and the gust seed."""

    thrust: float
    drag: float
    dry_mass: float
    dry_cg: float
    elevation: float
    azimuth: float
    wind_speed: float
    wind_direction: float
    gust_seed: int


@dataclass(frozen=True, slots=True)
class DispersionRun:
    index: int
    draw: Draw
    inputs: FlightInputs
    clipped: bool                      # the drawn elevation was above 90 degrees
    solution: Solution[Flight]         # the flight without its samples and drag curve
    path: tuple[tuple[float, float, float], ...]   # (downrange, crossrange, altitude)

    @property
    def flight(self) -> Flight | None:
        return self.solution.value

    @property
    def reached_apogee(self) -> bool:
        f = self.solution.value
        return f is not None and f.completed


@dataclass(frozen=True, slots=True)
class Spread:
    """One quantity over the runs that reached apogee."""

    key: str
    count: int
    mean: float
    deviation: float                   # sample, n - 1
    standard_error: float              # deviation / sqrt(n)
    minimum: float
    maximum: float
    p05: float
    p50: float
    p95: float
    nominal: float | None


@dataclass(frozen=True, slots=True)
class DispersionSummary:
    runs: int                          # flown
    reached: int                       # reached apogee
    stopped: int                       # stopped at the domain edge
    refused: int
    clipped: int
    spreads: tuple[Spread, ...]
    low_margin: float | None           # fraction with least margin below 1 calibre
    low_rail_speed: float | None       # fraction below the stated minimum
    margin_runs: int                   # the runs low_margin is a fraction of
    rail_runs: int                     # the runs low_rail_speed is a fraction of
    covariance: tuple[float, float, float] | None   # var(downrange), cov, var(cross)
    coarse: bool

    def spread(self, key: str) -> Spread | None:
        return next((s for s in self.spreads if s.key == key), None)


#: H5: the quantities summarised, with how to read each from a flight.
QUANTITIES = {
    "apogee": lambda f: f.apogee,
    "apogee_downrange": lambda f: f.apogee_downrange,
    "apogee_crossrange": lambda f: f.apogee_crossrange if f.six_dof else None,
    "apogee_time": lambda f: f.apogee_time,
    "max_q": lambda f: f.max_q,
    "max_mach": lambda f: f.max_mach,
    "rail_exit_speed": lambda f: f.rail_exit_speed,
    "min_margin": lambda f: f.min_margin,
    "max_alpha": lambda f: f.max_alpha,
}


def _finite(x) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)


def check_dispersion(vehicle: Vehicle, nominal: FlightInputs, d: Dispersion,
                     six_dof: bool) -> list[Diagnostic]:
    bad = []
    if not (isinstance(d.runs, int) and 2 <= d.runs <= MAX_RUNS):
        bad.append(f"a run count from 2 to {MAX_RUNS}")
    if not isinstance(d.seed, int):
        bad.append("a whole-number seed")
    for name in ("thrust_sigma", "drag_sigma", "dry_mass_sigma"):
        v = getattr(d, name)
        if not (_finite(v) and 0.0 <= v <= MAX_SCALE_SIGMA):
            bad.append(f"a {name.replace('_', ' ')} from 0 to {MAX_SCALE_SIGMA:g}")
    length = layout(vehicle)[-1].x_aft
    if not (_finite(d.dry_cg_sigma) and 0.0 <= d.dry_cg_sigma <= MAX_CG_SIGMA_FRACTION * length):
        bad.append(f"a dry CG deviation from 0 to {MAX_CG_SIGMA_FRACTION:g} of the length")
    for name in ("elevation_sigma", "azimuth_sigma", "wind_direction_sigma"):
        v = getattr(d, name)
        if not (_finite(v) and 0.0 <= v <= math.radians(30.0)):
            bad.append(f"a {name.replace('_', ' ')} from 0 to 30°")
    if not (_finite(d.wind_speed_sigma) and d.wind_speed_sigma >= 0.0):
        bad.append("a wind speed deviation of zero or more")
    if d.min_rail_speed is not None and not (_finite(d.min_rail_speed) and d.min_rail_speed > 0):
        bad.append("a minimum rail exit speed above zero, when stated")
    if not six_dof and (d.azimuth_sigma > 0.0 or d.wind_direction_sigma > 0.0):
        bad.append("no azimuth or wind direction deviation in the pitch plane (use 6-DOF)")
    if six_dof and d.wind_direction_sigma > 0.0 and nominal.wind_from is None:
        bad.append("a stated wind direction before its deviation")
    if not bad:
        return []
    return [Diagnostic("DISPERSION_INPUT_INVALID", Severity.ERROR,
                       "The dispersion needs " + "; ".join(bad) + ".", "dispersion")]


def draws(d: Dispersion) -> Iterator[Draw]:
    """H3: the standard normal values of every run, in a fixed order."""
    stream = GaussianStream(d.seed)
    while True:
        values = [stream.gauss() for _ in range(8)]
        yield Draw(*values, gust_seed=stream.next_uint64() >> 33)


def _apply(nominal: FlightInputs, d: Dispersion, z: Draw) -> tuple[FlightInputs, bool]:
    elevation = nominal.rail_elevation + d.elevation_sigma * z.elevation
    clipped = elevation > math.pi / 2.0
    changes = dict(
        thrust_scale=nominal.thrust_scale * (1.0 + d.thrust_sigma * z.thrust),
        drag_scale=nominal.drag_scale * (1.0 + d.drag_sigma * z.drag),
        dry_mass_scale=nominal.dry_mass_scale * (1.0 + d.dry_mass_sigma * z.dry_mass),
        dry_cg_shift=nominal.dry_cg_shift + d.dry_cg_sigma * z.dry_cg,
        rail_elevation=min(elevation, math.pi / 2.0),
        launch_azimuth=nominal.launch_azimuth + d.azimuth_sigma * z.azimuth,
        wind_speed=nominal.wind_speed + d.wind_speed_sigma * z.wind_speed,
    )
    if nominal.wind_from is not None:
        changes["wind_from"] = nominal.wind_from + d.wind_direction_sigma * z.wind_direction
        # a stated direction carries a speed of zero or more
        changes["wind_speed"] = max(0.0, changes["wind_speed"])
    if d.vary_gusts:
        changes["seed"] = z.gust_seed
    return dataclasses.replace(nominal, **changes), clipped


def _path(flight: Flight | None) -> tuple:
    if flight is None or not flight.samples:
        return ()
    samples = flight.samples
    end = samples[-1].time
    out, j = [], 0
    for i in range(PATH_POINTS):
        t = end * i / (PATH_POINTS - 1)
        while j < len(samples) - 1 and samples[j].time < t:
            j += 1
        s = samples[j]
        out.append((s.x, s.crossrange, s.altitude))
    return tuple(out)


def _slim(solution: Solution[Flight]) -> Solution[Flight]:
    f = solution.value
    if f is None:
        return solution
    return Solution(dataclasses.replace(f, samples=(), drag_curve=()), solution.status,
                    solution.diagnostics)


def run_dispersion(vehicle: Vehicle, nominal: FlightInputs, d: Dispersion,
                   six_dof: bool = False) -> Iterator[DispersionRun]:
    """H6: one run per step, ``d.runs`` steps; the caller may stop early."""
    fly = simulate_flight_6dof if six_dof else simulate_flight
    source = draws(d)
    for index in range(d.runs):
        z = next(source)
        inputs, clipped = _apply(nominal, d, z)
        solution = fly(vehicle, inputs)
        yield DispersionRun(index, z, inputs, clipped, _slim(solution), _path(solution.value))


def quantile(sorted_values: list[float], p: float) -> float:
    """H5: the inclusive quantile, linear between order statistics (type 7)."""
    n = len(sorted_values)
    if n == 1:
        return sorted_values[0]
    h = (n - 1) * p
    lo = math.floor(h)
    hi = min(lo + 1, n - 1)
    return sorted_values[lo] + (h - lo) * (sorted_values[hi] - sorted_values[lo])


def _spread(key: str, values: list[float], nominal: float | None) -> Spread:
    n = len(values)
    s = sorted(values)
    mean = statistics.fmean(values)
    dev = statistics.stdev(values) if n > 1 else 0.0
    return Spread(key, n, mean, dev, dev / math.sqrt(n), s[0], s[-1],
                  quantile(s, 0.05), quantile(s, 0.5), quantile(s, 0.95), nominal)


def summarise(runs: list[DispersionRun], nominal: Flight | None,
              d: Dispersion) -> DispersionSummary:
    reached = [r.flight for r in runs if r.reached_apogee]
    stopped = sum(1 for r in runs if r.flight is not None and not r.flight.completed)
    refused = sum(1 for r in runs if r.flight is None)
    spreads = []
    for key, read in QUANTITIES.items():
        values = [read(f) for f in reached]
        values = [v for v in values if v is not None]
        if values:
            spreads.append(_spread(key, values,
                                   None if nominal is None else read(nominal)))
    n = len(reached)
    # A stopped run has met these risks as well: its rail exit is known, and its least
    # margin is the one up to its stop.
    flown = [r.flight for r in runs if r.flight is not None]
    margins = [f.min_margin for f in flown if f.min_margin is not None]
    low_margin = sum(1 for m in margins if m < 1.0) / len(margins) if margins else None
    speeds = [f.rail_exit_speed for f in flown if f.rail_exit_speed is not None]
    low_rail = None
    if d.min_rail_speed is not None and speeds:
        low_rail = sum(1 for v in speeds if v < d.min_rail_speed) / len(speeds)
    covariance = None
    if n > 1 and reached[0].six_dof:
        xs = [f.apogee_downrange for f in reached]
        ys = [f.apogee_crossrange for f in reached]
        mx, my = statistics.fmean(xs), statistics.fmean(ys)
        cxx = sum((x - mx) ** 2 for x in xs) / (n - 1)
        cyy = sum((y - my) ** 2 for y in ys) / (n - 1)
        cxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (n - 1)
        covariance = (cxx, cxy, cyy)
    return DispersionSummary(len(runs), n, stopped, refused, sum(r.clipped for r in runs),
                             tuple(spreads), low_margin, low_rail, len(margins), len(speeds),
                             covariance,
                             n < COARSE_QUANTILE_RUNS)


def binomial_error(fraction: float, n: int) -> float:
    return math.sqrt(fraction * (1.0 - fraction) / n) if n > 0 else math.nan


def ellipse(covariance: tuple[float, float, float], k: float = ELLIPSE_95,
            points: int = 73) -> tuple[tuple[float, float, float], list[tuple[float, float]]]:
    """H5: ``((a, b, angle), outline)`` of the k-deviation ellipse, centred at zero.

    ``a`` and ``b`` are the semi-axes (k times the square roots of the
    covariance's eigenvalues) and ``angle`` turns the first axis from x.
    """
    cxx, cxy, cyy = covariance
    mid = 0.5 * (cxx + cyy)
    rad = math.sqrt(max(0.0, 0.25 * (cxx - cyy) ** 2 + cxy * cxy))
    l1, l2 = mid + rad, max(0.0, mid - rad)
    angle = 0.5 * math.atan2(2.0 * cxy, cxx - cyy)
    a, b = k * math.sqrt(l1), k * math.sqrt(l2)
    c, s = math.cos(angle), math.sin(angle)
    outline = []
    for i in range(points):
        t = 2.0 * math.pi * i / (points - 1)
        u, v = a * math.cos(t), b * math.sin(t)
        outline.append((c * u - s * v, s * u + c * v))
    return (a, b, angle), outline
