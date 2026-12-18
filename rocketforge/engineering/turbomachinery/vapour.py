"""The vapour pressure of a propellant, from the fluid model's phase alone (LIQ-16 §3.1).

``physics.fluids`` carries five properties and is frozen, and vapour pressure
is not one of them. At a temperature below the critical one a pure fluid is a
gas below its vapour pressure and a liquid above it, so the pressure where the
model's phase changes is found by bisection in ln p. A temperature at or above
the critical one has no such change: the model then reports no gas, or no
liquid next to it, and that refuses. On the line itself the model may report
two phases; that counts as the liquid side. SI.
"""

from __future__ import annotations

import math

from rocketforge.physics.fluids import (
    FluidDefinition,
    FluidPhase,
    FluidProperty,
    FluidPropertyProvider,
    FluidState,
    FluidStateRequest,
)

__all__ = ["VapourError", "vapour_pressure"]

_TOLERANCE = 1.0e-10                   # relative, on the pressure
_HALVINGS = 60
_STEPS = 200
#: Just above the vapour pressure: a liquid, or the two-phase state the model reports on the line itself.
_BOUNDARY = (FluidPhase.LIQUID, FluidPhase.TWO_PHASE)


class VapourError(ValueError):
    """No vapour pressure at this temperature, or the model has no state on the way to it."""


def _state(provider: FluidPropertyProvider, fluid: FluidDefinition, temperature: float,
           pressure: float) -> FluidState:
    solution = provider.evaluate(FluidStateRequest(
        fluid=fluid, temperature=temperature, pressure=pressure, properties=(FluidProperty.DENSITY,)))
    if solution.value is None or solution.value.phase is None:
        why = "; ".join(d.message for d in solution.diagnostics)
        raise VapourError(f"no phase at {temperature:,.2f} K and {pressure / 1.0e5:.4g} bar"
                          + (f": {why}" if why else ""))
    return solution.value


def vapour_pressure(provider: FluidPropertyProvider, fluid: FluidDefinition, temperature: float,
                    liquid_pressure: float) -> float:
    """Pa. ``liquid_pressure`` is one at which the fluid is a liquid at ``temperature``."""
    if not (math.isfinite(temperature) and temperature > 0.0):
        raise ValueError(f"the temperature must be finite and above zero, got {temperature!r}")
    if not (math.isfinite(liquid_pressure) and liquid_pressure > 0.0):
        raise ValueError(f"the pressure must be finite and above zero, got {liquid_pressure!r}")
    high = liquid_pressure
    if _state(provider, fluid, temperature, high).phase is FluidPhase.GAS:
        raise VapourError(f"{fluid.name} is a gas at {temperature:,.2f} K and {high / 1.0e5:.4g} bar")
    low = high
    for _ in range(_HALVINGS):
        low *= 0.5
        if _state(provider, fluid, temperature, low).phase is FluidPhase.GAS:
            break
        high = low
    else:
        raise VapourError(f"{fluid.name} has no gas phase at {temperature:,.2f} K: it is at or above its "
                          "critical temperature, so it has no vapour pressure")
    for _ in range(_STEPS):
        if high / low - 1.0 <= _TOLERANCE:
            break
        middle = math.sqrt(low * high)
        if _state(provider, fluid, temperature, middle).phase is FluidPhase.GAS:
            low = middle
        else:
            high = middle
    above = _state(provider, fluid, temperature, high).phase
    if above not in _BOUNDARY:
        raise VapourError(f"{fluid.name} turns from gas to {above.value} at {temperature:,.2f} K, not to a "
                          "liquid: it has no vapour pressure there")
    return math.sqrt(low * high)
