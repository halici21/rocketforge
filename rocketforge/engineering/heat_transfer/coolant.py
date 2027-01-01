"""The coolant's outlet temperature from its enthalpy balance (LIQ-9 §3.4).

    h(T_out, p_out) = h(T_in, p_in) + Q/mdot

The enthalpy comes from a fluid-property provider that answers at a
temperature and a pressure, so the outlet temperature is the root of a
monotonic function. An outlet inside the two-phase region, where temperature
does not fix the state, and one beyond the equation of state's range are
refused. Kinetic energy is neglected. SI.

:func:`coolant_fluid` names the fluid behind a cooling propellant. Liquid
hydrogen is stored as parahydrogen (J. Res. NBS 60(3), 1958, p. 221) and
nothing in a jacket converts it, so that is what the jacket heats (LIQ-13 §2).

:func:`coolant_heat_ceiling` is the most heat a wall can give the coolant: heat
flows from the hotter side, so the coolant cannot leave hotter than the wall.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.numerics.roots import brent
from rocketforge.engineering.propellants import PRODUCTION_FLUID_MAPPING
from rocketforge.physics.fluids import (
    PARAHYDROGEN,
    FluidDefinition,
    FluidProperty,
    FluidPropertyProvider,
    FluidState,
    FluidStateRequest,
)

from .channel import CoolantEquation

__all__ = ["CoolantError", "CoolantOutlet", "coolant_equation", "coolant_fluid", "coolant_heat_ceiling",
           "coolant_outlet"]

#: First step of the upward search, and the smallest before the range is the limit, K.
_STEP, _SMALLEST_STEP = 20.0, 0.1
#: How closely the root must return the enthalpy asked for, J/kg. A jump across
#: saturation misses by the latent heat, which is far larger.
_ENTHALPY_TOLERANCE = 10.0


class CoolantError(ValueError):
    """No single-phase outlet state with this heat, or no data for it."""


@dataclass(frozen=True, slots=True)
class CoolantOutlet:
    temperature: float                   # K
    phase: str
    inlet_phase: str
    enthalpy_rise: float                 # J/kg
    model: str                           # provider and version


#: Where the jacket's fluid is not the one the frozen propellant table names.
_JACKET_FLUIDS = {"LH2": PARAHYDROGEN}
#: Coolants with measurements behind the heated-tube equation.
_HEATED_TUBE = frozenset({"LH2", "LCH4"})


def coolant_fluid(propellant: str) -> FluidDefinition | None:
    """The fluid a cooling jacket heats, or ``None`` without a fluid model."""
    if propellant in _JACKET_FLUIDS:
        return _JACKET_FLUIDS[propellant]
    if not PRODUCTION_FLUID_MAPPING.has(propellant):
        return None
    return PRODUCTION_FLUID_MAPPING.require(propellant).fluid


def coolant_equation(propellant: str) -> CoolantEquation:
    """The coolant-side equation of a cooling propellant (``LIQ15_COOLING_CHANNEL.md`` section 3.3)."""
    return CoolantEquation.HEATED_TUBE if propellant in _HEATED_TUBE else CoolantEquation.FILM


def _state(provider: FluidPropertyProvider, fluid: FluidDefinition, temperature: float,
           pressure: float) -> tuple[FluidState | None, str]:
    solution = provider.evaluate(FluidStateRequest(
        fluid=fluid, temperature=temperature, pressure=pressure,
        properties=(FluidProperty.SPECIFIC_ENTHALPY,)))
    return solution.value, "; ".join(d.message for d in solution.diagnostics)


def _enthalpy(state: FluidState) -> float | None:
    return state.values.get(FluidProperty.SPECIFIC_ENTHALPY)


def coolant_heat_ceiling(provider: FluidPropertyProvider, fluid: FluidDefinition, *,
                         inlet_temperature: float, inlet_pressure: float, outlet_pressure: float,
                         wall_temperature: float) -> tuple[float, float]:
    """``(J/kg, K)``: the heat that brings the coolant to the wall temperature, and that temperature.

    Where the fluid model ends below the wall temperature, both are taken at its
    end, to :data:`_SMALLEST_STEP`: the coolant can take at least that much, and
    the model cannot show that it takes more.
    """
    inlet, why = _state(provider, fluid, inlet_temperature, inlet_pressure)
    start = None if inlet is None else _enthalpy(inlet)
    if start is None:
        raise CoolantError(f"no coolant enthalpy at the inlet: {why or 'two-phase or no data'}")

    def enthalpy(temperature: float) -> float | None:
        state, _why = _state(provider, fluid, temperature, outlet_pressure)
        return None if state is None else _enthalpy(state)

    reached, end = wall_temperature, enthalpy(wall_temperature)
    if end is None:
        reached, end, beyond = inlet_temperature, enthalpy(inlet_temperature), wall_temperature
        if end is None:
            raise CoolantError("no coolant enthalpy at the inlet temperature and outlet pressure")
        while beyond - reached > _SMALLEST_STEP:
            middle = 0.5 * (reached + beyond)
            found = enthalpy(middle)
            if found is None:
                beyond = middle
            else:
                reached, end = middle, found
    return max(end - start, 0.0), reached


def coolant_outlet(provider: FluidPropertyProvider, fluid: FluidDefinition, *,
                   inlet_temperature: float, inlet_pressure: float, outlet_pressure: float,
                   heat_per_mass: float) -> CoolantOutlet:
    """The outlet state after ``heat_per_mass`` [J/kg] is added."""
    if not (math.isfinite(heat_per_mass) and heat_per_mass > 0.0):
        raise ValueError("the heat per unit of coolant must be finite and above zero")
    inlet, why = _state(provider, fluid, inlet_temperature, inlet_pressure)
    start = None if inlet is None else _enthalpy(inlet)
    if inlet is None or start is None:
        raise CoolantError(f"no coolant enthalpy at the inlet: {why or 'two-phase or no data'}")
    target = start + heat_per_mass

    def excess(temperature: float) -> float | None:
        """h - target at the outlet pressure; None beyond the range or on saturation."""
        state, _why = _state(provider, fluid, temperature, outlet_pressure)
        value = None if state is None else _enthalpy(state)
        return None if value is None else value - target

    low, below = inlet_temperature, excess(inlet_temperature)
    if below is None:
        raise CoolantError("no coolant enthalpy at the inlet temperature and outlet pressure")
    if below >= 0.0:
        raise CoolantError("the pressure loss alone raises the coolant above the heated state")
    step = _STEP
    while True:
        high = low + step
        above = excess(high)
        if above is None:
            step *= 0.5
            if step < _SMALLEST_STEP:
                raise CoolantError(
                    f"the coolant outlet is above {low:,.0f} K, beyond the range of the fluid "
                    "model")
        elif above >= 0.0:
            break
        else:
            low = high

    def objective(temperature: float) -> float:
        value = excess(temperature)
        if value is None:
            raise CoolantError(
                f"the coolant leaves in the two-phase region, near {temperature:,.1f} K at "
                f"{outlet_pressure / 1.0e5:.4g} bar")
        return value

    root, _report = brent(objective, low, high, xtol=1.0e-9, rtol=1.0e-12, max_iter=200)
    if abs(objective(root)) > _ENTHALPY_TOLERANCE:
        raise CoolantError(f"the coolant leaves in the two-phase region, near {root:,.1f} K at "
                           f"{outlet_pressure / 1.0e5:.4g} bar")
    outlet, _why = _state(provider, fluid, root, outlet_pressure)
    assert outlet is not None
    provenance = outlet.provenance
    return CoolantOutlet(
        temperature=root, phase=outlet.phase.value if outlet.phase is not None else "unknown",
        inlet_phase=inlet.phase.value if inlet.phase is not None else "unknown",
        enthalpy_rise=heat_per_mass,
        model=f"{provenance.provider_label} {provenance.library_version}".strip())
