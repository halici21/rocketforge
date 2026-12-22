"""The pressure loop of a cycle whose turbine exhausts into the chamber (LIQ-10 §3).

The turbine is in series with the main chamber, so its inlet pressure p_j sets
the discharge of the pumps it drives. Each shaft i balances::

    eta_m P_t,i(p_i) = sum over its pumps of k (p_d - p_s)
    P_t,i = mdot_i eta_t cp T [1 - (p_out/p_i)^((gamma-1)/gamma)]
    k = mdot/(rho eta_p),   p_d = max over its demands of (c + a p_j)

or, for a pump with a :class:`~.compression.PumpCurve`, mdot w_s(p_d)/eta_p.

Turbine power is concave in its own inlet pressure and pump power is convex in
all of them, so Newton's method from p = p_out rises monotonically to the
lowest solution. Below a solution the Jacobian is an M-matrix; when it stops
being one, no solution exists, and that refuses with :class:`LoopError`. A real
pump's power is slightly concave; ``T2_REAL_HYDROGEN_PUMP_WORK.md`` §4.2 says
why one shaft still behaves so, and what is only tested for two.

Assumptions: constant density through each pump without a curve, an ideal gas with constant cp
and gamma through each turbine, no duct loss around the turbine.

Design record: ``docs/engineering/design/LIQ10_CLOSED_CYCLES.md`` §3, with its
sources (MIT 16.512 Lecture 25, Eqs. 8-16; NASA SP-8107 §2.2.3). SI throughout.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .compression import PumpCurve

__all__ = [
    "Demand",
    "LoopError",
    "LoopTurbine",
    "PreburnerFlows",
    "PumpStage",
    "full_flow_split",
    "solve_loop",
    "staged_split",
]

_MAX_STEPS = 200
_RELATIVE_STEP = 1.0e-12


class LoopError(ValueError):
    """Valid inputs, but no turbine inlet pressure closes the loop."""

    def __init__(self, message: str, pressure_ratios: tuple[float, ...] = ()) -> None:
        super().__init__(message)
        self.pressure_ratios = pressure_ratios


def _positive(value: float, name: str) -> float:
    if not (math.isfinite(value) and value > 0.0):
        raise ValueError(f"{name} must be finite and above zero, got {value!r}")
    return float(value)


def _fraction(value: float, name: str) -> float:
    if not (math.isfinite(value) and 0.0 < value <= 1.0):
        raise ValueError(f"{name} must be above 0 and at most 1, got {value!r}")
    return float(value)


@dataclass(frozen=True, slots=True)
class LoopTurbine:
    """One turbine: its gas, its flow and the pressure it exhausts to."""

    flow: float                # kg/s
    temperature: float         # K, at the inlet
    cp: float                  # J/(kg K)
    gamma: float
    efficiency: float
    exit_pressure: float       # Pa

    def __post_init__(self) -> None:
        for name in ("flow", "temperature", "cp", "exit_pressure"):
            _positive(getattr(self, name), f"turbine {name}")
        if not (math.isfinite(self.gamma) and self.gamma > 1.0):
            raise ValueError(f"gamma must be above 1, got {self.gamma!r}")
        _fraction(self.efficiency, "turbine efficiency")

    def _isentropic(self, inlet_pressure: float) -> float:
        return (self.exit_pressure / inlet_pressure) ** ((self.gamma - 1.0) / self.gamma)

    def specific_work(self, inlet_pressure: float) -> float:
        """J/kg."""
        return self.efficiency * self.cp * self.temperature * (
            1.0 - self._isentropic(inlet_pressure))

    def power(self, inlet_pressure: float) -> float:
        return self.flow * self.specific_work(inlet_pressure)

    def slope(self, inlet_pressure: float) -> float:
        """dP_t/dp_in [W/Pa]."""
        return (self.flow * self.efficiency * self.cp * self.temperature
                * (self.gamma - 1.0) / self.gamma * self._isentropic(inlet_pressure)
                / inlet_pressure)

    def exit_temperature(self, inlet_pressure: float) -> float:
        return self.temperature - self.specific_work(inlet_pressure) / self.cp


@dataclass(frozen=True, slots=True)
class Demand:
    """A discharge pressure a pump must reach: ``constant + factor * p[turbine]``."""

    constant: float            # Pa
    factor: float = 0.0
    turbine: int = 0

    def pressure(self, inlet_pressures: tuple[float, ...]) -> float:
        return self.constant + self.factor * inlet_pressures[self.turbine]


@dataclass(frozen=True, slots=True)
class PumpStage:
    """One pump: a flow raised from a fixed suction to the highest of its demands."""

    flow: float                # kg/s
    density: float | None      # kg/m^3; None with a curve
    efficiency: float
    suction: float             # Pa
    demands: tuple[Demand, ...]
    curve: PumpCurve | None = None       # the real propellant's work from this suction

    def __post_init__(self) -> None:
        _positive(self.flow, "pump flow")
        if self.curve is None:
            _positive(math.nan if self.density is None else self.density, "density")
        elif self.density is not None or self.curve.pump.inlet_pressure != self.suction:
            raise ValueError("a pump has a density or a curve, and the curve starts at its suction pressure")
        _fraction(self.efficiency, "pump efficiency")
        _positive(self.suction, "pump suction pressure")
        if not self.demands or any(d.factor < 0.0 for d in self.demands):
            raise ValueError("a pump needs a demand, and no demand falls with pressure")

    @property
    def _power_per_pressure(self) -> float:
        assert self.density is not None
        return self.flow / (self.density * self.efficiency)

    def _governing(self, pressures: tuple[float, ...]) -> Demand:
        return max(self.demands, key=lambda d: d.pressure(pressures))

    def discharge(self, pressures: tuple[float, ...]) -> float:
        return self._governing(pressures).pressure(pressures)

    def rise(self, pressures: tuple[float, ...]) -> float:
        """Pa. Zero when the suction already meets the demand."""
        return max(0.0, self.discharge(pressures) - self.suction)

    def power(self, pressures: tuple[float, ...]) -> float:
        rise = self.rise(pressures)
        if self.curve is None:
            return self._power_per_pressure * rise
        return 0.0 if rise <= 0.0 else self.flow * self.curve.work(self.discharge(pressures)) / self.efficiency

    def slope(self, pressures: tuple[float, ...], turbine: int) -> float:
        """dP/dp of that turbine's inlet pressure [W/Pa]."""
        governing = self._governing(pressures)
        if governing.turbine != turbine or self.rise(pressures) <= 0.0:
            return 0.0
        if self.curve is None:
            return self._power_per_pressure * governing.factor
        return self.flow * self.curve.slope(governing.pressure(pressures)) / self.efficiency * governing.factor


def _no_solution(turbines: tuple[LoopTurbine, ...], pressures: list[float]) -> LoopError:
    ratios = tuple(p / t.exit_pressure for p, t in zip(pressures, turbines))
    return LoopError(
        "no turbine pressure ratio closes the loop: the turbine is still short of power at "
        + " and ".join(f"{r:.3g}" for r in ratios)
        + ", and a higher ratio costs the pumps more than it gives the turbine", ratios)


def solve_loop(turbines: tuple[LoopTurbine, ...], shafts: tuple[tuple[PumpStage, ...], ...],
               mechanical_efficiency: float) -> tuple[float, ...]:
    """The lowest turbine inlet pressures at which every shaft balances.

    ``shafts[i]`` are the pumps that ``turbines[i]`` drives. One or two shafts.

    Raises:
        ValueError: an input is outside its domain.
        LoopError: no solution exists.
    """
    count = len(turbines)
    if count not in (1, 2) or len(shafts) != count:
        raise ValueError("the loop has one or two turbines, each with its pumps")
    eta = _fraction(mechanical_efficiency, "mechanical efficiency")
    p = [t.exit_pressure for t in turbines]
    for _ in range(_MAX_STEPS):
        at = tuple(p)
        g = [eta * t.power(x) - sum(s.power(at) for s in pumps)
             for t, x, pumps in zip(turbines, p, shafts)]
        jac = [[(eta * turbines[i].slope(p[i]) if i == j else 0.0)
                - sum(s.slope(at, j) for s in shafts[i]) for j in range(count)]
               for i in range(count)]
        if count == 1:
            if jac[0][0] <= 0.0:
                raise _no_solution(turbines, p)
            step = [-g[0] / jac[0][0]]
        else:
            det = jac[0][0] * jac[1][1] - jac[0][1] * jac[1][0]
            if jac[0][0] <= 0.0 or jac[1][1] <= 0.0 or det <= 0.0:
                raise _no_solution(turbines, p)
            step = [(-g[0] * jac[1][1] + g[1] * jac[0][1]) / det,
                    (-g[1] * jac[0][0] + g[0] * jac[1][0]) / det]
        p = [x + d for x, d in zip(p, step)]
        if all(abs(d) <= _RELATIVE_STEP * x for d, x in zip(step, p)):
            return tuple(p)
    raise _no_solution(turbines, p)


# =============================================================================
# preburner flows (§3.3, §3.4)
# =============================================================================

@dataclass(frozen=True, slots=True)
class PreburnerFlows:
    """What enters one preburner [kg/s]."""

    oxidiser: float
    fuel: float

    @property
    def total(self) -> float:
        return self.oxidiser + self.fuel


def staged_split(oxidiser_flow: float, fuel_flow: float, mixture_ratio: float,
                 share: float) -> tuple[str, PreburnerFlows]:
    """``(drive branch, flows)`` of a single preburner.

    The drive branch is the one the preburner is rich in, by comparison with
    the chamber; ``share`` of it goes through the preburner.
    """
    ratio = _positive(mixture_ratio, "preburner O/F")
    _fraction(share, "share through the preburner")
    chamber = _positive(oxidiser_flow, "oxidiser flow") / _positive(fuel_flow, "fuel flow")
    if math.isclose(ratio, chamber, rel_tol=1.0e-9):
        raise LoopError("the preburner O/F equals the chamber O/F, so neither side is rich")
    if ratio < chamber:
        fuel = share * fuel_flow
        return "fuel", PreburnerFlows(ratio * fuel, fuel)
    oxidiser = share * oxidiser_flow
    return "oxidiser", PreburnerFlows(oxidiser, oxidiser / ratio)


def full_flow_split(oxidiser_flow: float, fuel_flow: float, fuel_rich_ratio: float,
                    oxidiser_rich_ratio: float) -> tuple[PreburnerFlows, PreburnerFlows]:
    """``(fuel-rich, oxidiser-rich)`` preburner flows that use all the propellant."""
    low = _positive(fuel_rich_ratio, "fuel-rich preburner O/F")
    high = _positive(oxidiser_rich_ratio, "oxidiser-rich preburner O/F")
    chamber = _positive(oxidiser_flow, "oxidiser flow") / _positive(fuel_flow, "fuel flow")
    if not low < chamber < high:
        raise LoopError(f"the chamber O/F ({chamber:.4g}) must lie between the fuel-rich "
                        f"({low:.4g}) and the oxidiser-rich ({high:.4g}) preburner O/F")
    fuel = (fuel_flow - oxidiser_flow / high) / (1.0 - low / high)
    oxidiser = oxidiser_flow - low * fuel
    return (PreburnerFlows(low * fuel, fuel), PreburnerFlows(oxidiser, oxidiser / high))
