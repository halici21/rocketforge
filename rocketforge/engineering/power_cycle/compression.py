"""Pump compression of a real liquid, from density and enthalpy only (LIQ-16 §3.3).

Along an isentrope ``dh = dp/rho``, so the isentropic work is the integral of
``1/rho`` from the inlet pressure to the discharge pressure, and::

    w = w_s / eta_p,   h(T_d, p_d) = h(T_in, p_in) + w

A pump of z stages shares the pressure rise equally: each stage is compressed
from where the one before it ended, at the same efficiency, and the pump's
isentropic work is the sum of its stages'. The heat of one stage's losses so
enters the next, as in the machine. Each path is integrated in p with the
classical fourth-order Runge-Kutta rule on h; the temperature at each (h, p)
comes from Newton steps on the provider's own enthalpy and cp, as
``expansion`` does for a turbine. A gas or
two-phase inlet, a state in the two-phase region and one without data are
refused. Kinetic energy is neglected. SI.

:class:`RealPump` is one such pump with its inlet and efficiency fixed, and
:class:`PumpCurve` its isentropic work as a smooth function of the discharge
pressure, for a pressure loop that needs the work and its slope at every step
(``docs/engineering/design/T2_REAL_HYDROGEN_PUMP_WORK.md`` §4.1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.errors import InputError
from rocketforge.physics.fluids import (
    FluidDefinition,
    FluidError,
    FluidPhase,
    FluidProperty,
    FluidPropertyProvider,
    FluidState,
    FluidStateRequest,
)

__all__ = ["NOT_PUMPED", "CompressionError", "FluidCompression", "PumpCurve", "RealPump", "fluid_compression"]

#: How the refusal of a propellant that is not a liquid at the inlet begins.
NOT_PUMPED = "the propellant reaches the pump as"

_STEPS = 24
_NEWTON_STEPS = 80
_ENTHALPY_TOLERANCE = 1.0e-10          # relative to cp T
_PROPERTIES = (FluidProperty.SPECIFIC_ENTHALPY, FluidProperty.DENSITY,
               FluidProperty.SPECIFIC_HEAT_CP)
_PUMPED = (FluidPhase.LIQUID, FluidPhase.SUPERCRITICAL)


class CompressionError(ValueError):
    """The fluid cannot be pumped between these states, or has no data there."""


@dataclass(frozen=True, slots=True)
class FluidCompression:
    isentropic_work: float               # J/kg, g0 times the isentropic head
    specific_work: float                 # J/kg, at the stated efficiency
    discharge_temperature: float         # K
    inlet_density: float                 # kg/m^3
    model: str


def fluid_compression(provider: FluidPropertyProvider, fluid: FluidDefinition, *,
                      inlet_temperature: float, inlet_pressure: float, discharge_pressure: float,
                      efficiency: float, stages: int = 1) -> FluidCompression:
    """The work a kilogram takes from the pump, and the state it leaves in."""
    if not (math.isfinite(discharge_pressure) and 0.0 < inlet_pressure < discharge_pressure):
        raise ValueError("the pump discharge pressure must be above its inlet pressure, which is above zero")
    if not (math.isfinite(efficiency) and 0.0 < efficiency <= 1.0):
        raise ValueError(f"pump efficiency must be above 0 and at most 1, got {efficiency!r}")
    if isinstance(stages, bool) or not isinstance(stages, int) or stages < 1:
        raise ValueError(f"a pump has a whole number of stages, 1 or more, got {stages!r}")

    def state(temperature: float, pressure: float) -> FluidState:
        solution = provider.evaluate(FluidStateRequest(
            fluid=fluid, temperature=temperature, pressure=pressure, properties=_PROPERTIES))
        found = solution.value
        if found is None or found.phase is FluidPhase.TWO_PHASE or any(
                found.values.get(p) is None for p in _PROPERTIES):
            why = "; ".join(d.message for d in solution.diagnostics)
            raise CompressionError(f"no single-phase state at {temperature:,.2f} K and "
                                   f"{pressure / 1.0e5:.4g} bar{': ' + why if why else ''}")
        return found

    def at(enthalpy: float, pressure: float, guess: float) -> tuple[float, FluidState]:
        temperature, low, high = guess, 0.0, math.inf
        for _ in range(_NEWTON_STEPS):
            found = state(temperature, pressure)
            cp = found.values[FluidProperty.SPECIFIC_HEAT_CP]
            miss = enthalpy - found.values[FluidProperty.SPECIFIC_ENTHALPY]
            if abs(miss) <= _ENTHALPY_TOLERANCE * cp * temperature:
                return temperature, found
            if miss > 0.0:
                low = temperature
            else:
                high = temperature
            temperature += max(-0.2 * temperature, min(0.2 * temperature, miss / cp))
            if not low < temperature < high:     # as in ``expansion``: cp peaks near the critical pressure
                temperature = 0.5 * (low + high)
        raise CompressionError(f"no temperature found for the pumped state near {temperature:,.2f} K "
                               f"at {pressure / 1.0e5:.4g} bar")

    inlet = state(inlet_temperature, inlet_pressure)
    if inlet.phase not in _PUMPED:
        phase = "an unknown phase" if inlet.phase is None else f"a {inlet.phase.value.replace('_', ' ')}"
        raise CompressionError(f"{NOT_PUMPED} {phase}, at {inlet_temperature:,.2f} K "
                               f"and {inlet_pressure / 1.0e5:.4g} bar")
    h = inlet.values[FluidProperty.SPECIFIC_ENTHALPY]
    temperature, outlet = inlet_temperature, inlet
    ideal = work = 0.0
    rise = (discharge_pressure - inlet_pressure) / stages
    step = rise / _STEPS

    def slope(pressure: float, enthalpy: float) -> float:
        """dh/dp = 1/rho."""
        nonlocal temperature
        temperature, found = at(enthalpy, pressure, temperature)
        return 1.0 / found.values[FluidProperty.DENSITY]

    for stage in range(stages):
        low = inlet_pressure + stage * rise
        entry, s = h, h
        for i in range(_STEPS):
            p = low + i * step
            k1 = slope(p, s)
            k2 = slope(p + 0.5 * step, s + 0.5 * step * k1)
            k3 = slope(p + 0.5 * step, s + 0.5 * step * k2)
            k4 = slope(p + step, s + step * k3)
            s += step * (k1 + 2.0 * k2 + 2.0 * k3 + k4) / 6.0
        ideal += s - entry
        work += (s - entry) / efficiency
        h = entry + (s - entry) / efficiency
        temperature, outlet = at(h, low + rise, temperature)   # from the isentropic end
    discharge = temperature
    provenance = outlet.provenance
    return FluidCompression(
        isentropic_work=ideal, specific_work=work, discharge_temperature=discharge,
        inlet_density=inlet.values[FluidProperty.DENSITY],
        model=f"{provenance.provider_label} {provenance.library_version}".strip())


@dataclass(frozen=True, slots=True)
class RealPump:
    """One pump of a real propellant: everything but its discharge pressure.

    ``efficiency`` is each stage's; with one stage, the whole pump's.
    """

    provider: FluidPropertyProvider
    fluid: FluidDefinition
    inlet_temperature: float             # K
    inlet_pressure: float                # Pa
    efficiency: float
    stages: int = 1

    def compression(self, discharge_pressure: float) -> FluidCompression:
        """:func:`fluid_compression` to this discharge; every refusal is a :class:`CompressionError`."""
        try:
            return fluid_compression(
                self.provider, self.fluid, inlet_temperature=self.inlet_temperature,
                inlet_pressure=self.inlet_pressure, discharge_pressure=discharge_pressure,
                efficiency=self.efficiency, stages=self.stages)
        except (FluidError, InputError) as error:
            raise CompressionError(str(error)) from error


#: Chebyshev-Lobatto points on [-1, 1]: both ends are nodes, so neighbouring intervals meet.
_NODES = tuple(math.cos(math.pi * i / 5.0) for i in range(6))


class PumpCurve:
    """A :class:`RealPump`'s isentropic work [J/kg] over discharge pressure, interpolated.

    The interpolated quantity is ``w_s / rise``, the mean specific volume, on
    intervals over which the rise doubles. An interval is computed when it is
    first needed; ``first_discharge`` only places them.
    """

    def __init__(self, pump: RealPump, first_discharge: float) -> None:
        self.pump = pump
        rise = first_discharge - pump.inlet_pressure
        self._base = 0.9 * (rise if rise > 0.0 else pump.inlet_pressure)
        self._intervals: dict[int, tuple[float, ...]] = {}

    def _at(self, discharge_pressure: float) -> tuple[float, float, float]:
        """``(rise, mean specific volume, its slope over the rise)``."""
        rise = discharge_pressure - self.pump.inlet_pressure
        if not (math.isfinite(rise) and rise > 0.0):
            raise ValueError("the pump discharge pressure must be above its inlet pressure")
        index = math.floor(math.log2(rise / self._base))
        low = self._base * 2.0 ** index                # the interval is [low, 2 low]
        if index not in self._intervals:
            self._intervals[index] = self._differences(low)
        x = 2.0 * (rise - low) / low - 1.0
        value = slope = 0.0
        for node, difference in zip(reversed(_NODES), reversed(self._intervals[index])):
            slope = slope * (x - node) + value
            value = value * (x - node) + difference
        return rise, value, slope * 2.0 / low

    def _differences(self, low: float) -> tuple[float, ...]:
        """Newton's divided differences of the mean specific volume at the nodes."""
        column = []
        for node in _NODES:
            rise = low * (1.5 + 0.5 * node)
            column.append(self.pump.compression(self.pump.inlet_pressure + rise).isentropic_work / rise)
        out = [column[0]]
        for order in range(1, len(_NODES)):
            column = [(column[i + 1] - column[i]) / (_NODES[i + order] - _NODES[i])
                      for i in range(len(column) - 1)]
            out.append(column[0])
        return tuple(out)

    def work(self, discharge_pressure: float) -> float:
        """J/kg, before the efficiency."""
        rise, volume, _slope = self._at(discharge_pressure)
        return volume * rise

    def slope(self, discharge_pressure: float) -> float:
        """d(work)/d(discharge pressure) [m^3/kg]."""
        rise, volume, slope = self._at(discharge_pressure)
        return volume + rise * slope
