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
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.physics.fluids import (
    FluidDefinition,
    FluidPhase,
    FluidProperty,
    FluidPropertyProvider,
    FluidState,
    FluidStateRequest,
)

__all__ = ["CompressionError", "FluidCompression", "fluid_compression"]

_STEPS = 24
_NEWTON_STEPS = 40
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
        temperature = guess
        for _ in range(_NEWTON_STEPS):
            found = state(temperature, pressure)
            cp = found.values[FluidProperty.SPECIFIC_HEAT_CP]
            miss = enthalpy - found.values[FluidProperty.SPECIFIC_ENTHALPY]
            if abs(miss) <= _ENTHALPY_TOLERANCE * cp * temperature:
                return temperature, found
            temperature += max(-0.2 * temperature, min(0.2 * temperature, miss / cp))
        raise CompressionError(f"no temperature found for the pumped state near {temperature:,.2f} K "
                               f"at {pressure / 1.0e5:.4g} bar")

    inlet = state(inlet_temperature, inlet_pressure)
    if inlet.phase not in _PUMPED:
        phase = "an unknown phase" if inlet.phase is None else f"a {inlet.phase.value.replace('_', ' ')}"
        raise CompressionError(f"the propellant reaches the pump as {phase}, at {inlet_temperature:,.2f} K "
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
