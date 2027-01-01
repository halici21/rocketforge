"""Turbine expansion of a real fluid, from density and enthalpy only (LIQ-10 §3.7).

Along an isentrope ``dh = dp/rho``, so the isentropic work is the integral of
``1/rho`` from the exit pressure to the inlet pressure, and::

    w = eta_t w_s,   h(T_out, p_out) = h(T_in, p_in) - w

The path is integrated in ln p with the classical fourth-order Runge-Kutta
rule on h; the temperature at each (h, p) comes from Newton steps on the
provider's own enthalpy and cp. A liquid inlet, a state in the two-phase region
and one without data are refused. Kinetic energy is neglected. SI.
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

__all__ = ["ExpansionError", "FluidExpansion", "fluid_expansion"]

_STEPS = 24
_NEWTON_STEPS = 80
_ENTHALPY_TOLERANCE = 1.0e-9           # relative to cp T
_PROPERTIES = (FluidProperty.SPECIFIC_ENTHALPY, FluidProperty.DENSITY,
               FluidProperty.SPECIFIC_HEAT_CP)


class ExpansionError(ValueError):
    """The fluid cannot drive a turbine between these states, or has no data there."""


@dataclass(frozen=True, slots=True)
class FluidExpansion:
    specific_work: float                 # J/kg, at the stated efficiency
    exit_temperature: float              # K
    inlet_phase: str
    exit_phase: str
    model: str


def fluid_expansion(provider: FluidPropertyProvider, fluid: FluidDefinition, *,
                    inlet_temperature: float, inlet_pressure: float, exit_pressure: float,
                    efficiency: float) -> FluidExpansion:
    """The work a kilogram gives the turbine, and the state it leaves in."""
    if not (math.isfinite(inlet_pressure) and 0.0 < exit_pressure < inlet_pressure):
        raise ValueError("the turbine exit pressure must be above zero and below its inlet")
    if not (math.isfinite(efficiency) and 0.0 < efficiency <= 1.0):
        raise ValueError(f"turbine efficiency must be above 0 and at most 1, got {efficiency!r}")

    def state(temperature: float, pressure: float) -> FluidState:
        solution = provider.evaluate(FluidStateRequest(
            fluid=fluid, temperature=temperature, pressure=pressure, properties=_PROPERTIES))
        found = solution.value
        if found is None or found.phase is FluidPhase.TWO_PHASE or any(
                found.values.get(p) is None for p in _PROPERTIES):
            why = "; ".join(d.message for d in solution.diagnostics)
            raise ExpansionError(f"no single-phase state at {temperature:,.1f} K and "
                                 f"{pressure / 1.0e5:.4g} bar{': ' + why if why else ''}")
        return found

    def at(enthalpy: float, pressure: float, guess: float) -> tuple[float, FluidState]:
        temperature, low, high = guess, 0.0, math.inf
        for _ in range(_NEWTON_STEPS):
            try:
                found = state(temperature, pressure)
            except ExpansionError:
                if low > 0.0 and math.isfinite(high):
                    break                # closed in on the saturation line
                raise
            cp = found.values[FluidProperty.SPECIFIC_HEAT_CP]
            miss = enthalpy - found.values[FluidProperty.SPECIFIC_ENTHALPY]
            if abs(miss) <= _ENTHALPY_TOLERANCE * cp * temperature:
                return temperature, found
            if miss > 0.0:
                low = temperature
            else:
                high = temperature
            # at most a fifth of the temperature a step: a saturation jump cannot throw it away
            temperature += max(-0.2 * temperature, min(0.2 * temperature, miss / cp))
            # near the critical pressure cp peaks between two steps and Newton goes to and fro across it
            if not low < temperature < high:
                temperature = 0.5 * (low + high)
        raise ExpansionError(f"the expansion crosses the two-phase region near "
                             f"{temperature:,.1f} K at {pressure / 1.0e5:.4g} bar")

    inlet = state(inlet_temperature, inlet_pressure)
    if inlet.phase is FluidPhase.LIQUID:
        raise ExpansionError(f"the coolant reaches the turbine as a liquid, at "
                             f"{inlet_temperature:,.1f} K and {inlet_pressure / 1.0e5:.4g} bar")
    start = inlet.values[FluidProperty.SPECIFIC_ENTHALPY]
    step = math.log(exit_pressure / inlet_pressure) / _STEPS
    h, temperature = start, inlet_temperature

    def slope(position: float, enthalpy: float) -> float:
        """dh/d(ln p) = p/rho."""
        nonlocal temperature
        pressure = inlet_pressure * math.exp(position)
        temperature, found = at(enthalpy, pressure, temperature)
        return pressure / found.values[FluidProperty.DENSITY]

    for i in range(_STEPS):
        x = i * step
        k1 = slope(x, h)
        k2 = slope(x + 0.5 * step, h + 0.5 * step * k1)
        k3 = slope(x + 0.5 * step, h + 0.5 * step * k2)
        k4 = slope(x + step, h + step * k3)
        h += step * (k1 + 2.0 * k2 + 2.0 * k3 + k4) / 6.0
    work = efficiency * (start - h)
    exit_temperature, outlet = at(start - work, exit_pressure, temperature)
    provenance = outlet.provenance
    return FluidExpansion(
        specific_work=work, exit_temperature=exit_temperature,
        inlet_phase=inlet.phase.value if inlet.phase is not None else "unknown",
        exit_phase=outlet.phase.value if outlet.phase is not None else "unknown",
        model=f"{provenance.provider_label} {provenance.library_version}".strip())
