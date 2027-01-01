"""Wall temperature, coolant and pressure along a cooling channel (LIQ-15 §3).

Three resistances in series at each station: Bartz's gas side (``bartz``), the
metal, and the coolant side. Hydrogen and methane have NASA's equation for heated
tubes (TN D-4332), with bulk properties::

    h_c = 0.023 (k/D) (cp mu/k)^0.4 (G D/mu)^0.8 (Twc/Tc)^-(0.57 - 1.59/(x/D))

Any other coolant has Colburn's equation with properties at the film
temperature, as NASA TM-107318 pp. 120-121 uses it for the RL10A-3-3A::

    h_c = 0.023 (k/D) (cp mu/k)^0.4 (G D/mu)^0.8      at Tf = (Tc + Twc)/2

The channel is rectangular and its two ribs are fins with an insulated outer
end. The coolant is marched from cell to cell::

    mdot d(h + u^2/2) = q dS,      dp = -G du - f G^2/(2 rho D) ds

with Colebrook-White's Darcy factor at the bulk state. One-dimensional and
steady. Refused: boiling, a two-phase coolant, a state beyond the fluid model,
a Reynolds number below the turbulent range, and a channel that takes the whole
pressure. Not modelled: curvature, entrance effect, manifolds, turns.

Design record: ``docs/engineering/design/LIQ15_COOLING_CHANNEL.md``. SI.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final, Protocol

from rocketforge.core._scimeta import scientific_method, source
from rocketforge.core.numerics.roots import brent
from rocketforge.engineering.line.friction import colebrook_darcy_friction_factor
from rocketforge.engineering.line.types import (
    COLEBROOK_REYNOLDS_MAX,
    MAX_RELATIVE_ROUGHNESS,
    REYNOLDS_TURBULENT_ONSET,
)
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio
from rocketforge.physics.fluids import (
    FluidDefinition,
    FluidPhase,
    FluidProperty,
    FluidPropertyProvider,
    FluidStateRequest,
)

from .bartz import HotGas, Throat, adiabatic_wall_temperature, heat_transfer_coefficient

__all__ = [
    "COLBURN_CONSTANT",
    "ChannelCell",
    "ChannelError",
    "ChannelPass",
    "ChannelResult",
    "ChannelStation",
    "ChannelWall",
    "ConstantCoolant",
    "CoolantEquation",
    "Coolant",
    "CoolantState",
    "FluidCoolant",
    "channel_width",
    "colburn_coefficient",
    "fin_efficiency",
    "heated_tube_coefficient",
    "march_channel",
    "sound_speed",
]

COLBURN_CONSTANT: Final = 0.023
#: TN D-4332 p. 12, Eq. (19) and Fig. 2: the exponent far from the inlet, its entrance term, the lowest x/D.
_RATIO_EXPONENT, _RATIO_ENTRANCE, _SHORTEST_ENTRANCE = 0.57, 1.59, 3.4
#: How closely the station's pressure, coolant temperature and wall repeat.
_PRESSURE_AGREEMENT, _TEMPERATURE_AGREEMENT, _WALL_AGREEMENT = 1.0e-7, 1.0e-7, 1.0e-7
_PASSES = 60
#: Smallest step of the wall search before the fluid model's range is the limit, K.
_SMALLEST_STEP = 1.0e-3
#: Ratio of two walls in the search for a second, hotter wall temperature.
_HOTTER_STEP = 1.03
#: Film over bulk density. Below it the film is a gas already, and a hotter wall only takes more heat.
_GAS_FILM = 0.1
#: Relative steps of the two density derivatives in the speed of sound.
_SOUND_STEP = 1.0e-3


class ChannelError(ValueError):
    """The stated channel has no steady state this model can give."""


# =============================================================================
# the coolant
# =============================================================================

class CoolantEquation(StrEnum):
    """Which equation gives the coolant-side coefficient."""

    FILM = "film"                        # Colburn, properties at the film temperature
    HEATED_TUBE = "heated_tube"          # NASA TN D-4332, bulk properties and the wall-to-bulk ratio


@dataclass(frozen=True, slots=True)
class CoolantState:
    density: float                       # kg/m^3
    enthalpy: float                      # J/kg
    cp: float                            # J/(kg K)
    viscosity: float                     # Pa s
    conductivity: float                  # W/(m K)
    phase: FluidPhase | None = None


class Coolant(Protocol):
    def state(self, temperature: float, pressure: float) -> CoolantState | None:
        """One single-phase state, or ``None`` where there is no data."""


@dataclass(frozen=True, slots=True)
class ConstantCoolant:
    """An incompressible liquid with stated mean properties: h = cp T + p/rho.

    The pressure term keeps the temperature where the liquid merely speeds up,
    and turns the friction loss into heat.
    """

    density: float
    cp: float
    viscosity: float
    conductivity: float

    def __post_init__(self) -> None:
        for name in ("density", "cp", "viscosity", "conductivity"):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0.0):
                raise ValueError(f"the coolant {name} must be finite and above zero")

    def state(self, temperature: float, pressure: float) -> CoolantState | None:
        return CoolantState(self.density, self.cp * temperature + pressure / self.density, self.cp,
                            self.viscosity, self.conductivity)


@dataclass(frozen=True, slots=True)
class FluidCoolant:
    """A fluid of the property provider."""

    provider: FluidPropertyProvider
    fluid: FluidDefinition

    def state(self, temperature: float, pressure: float) -> CoolantState | None:
        found = self.provider.evaluate(FluidStateRequest(
            fluid=self.fluid, temperature=temperature, pressure=pressure,
            properties=tuple(FluidProperty))).value
        if found is None:
            return None
        values = [found.values.get(p) for p in (
            FluidProperty.DENSITY, FluidProperty.SPECIFIC_ENTHALPY, FluidProperty.SPECIFIC_HEAT_CP,
            FluidProperty.DYNAMIC_VISCOSITY, FluidProperty.THERMAL_CONDUCTIVITY)]
        if any(v is None for v in values):
            return None
        return CoolantState(*values, found.phase)


def sound_speed(coolant: Coolant, temperature: float, pressure: float) -> float | None:
    """From the density's two slopes: 1/a^2 = rho_p - T rho_T^2/(rho^2 cp). ``None`` without data."""
    here = coolant.state(temperature, pressure)
    dt, dp = _SOUND_STEP * temperature, _SOUND_STEP * pressure
    around = [coolant.state(t, p) for t, p in (
        (temperature + dt, pressure), (temperature - dt, pressure),
        (temperature, pressure + dp), (temperature, pressure - dp))]
    if here is None or any(s is None for s in around):
        return None
    hot, cold, high, low = (s.density for s in around)      # type: ignore[union-attr]
    slope_t, slope_p = (hot - cold) / (2.0 * dt), (high - low) / (2.0 * dp)
    inverse = slope_p - temperature * slope_t ** 2 / (here.density ** 2 * here.cp)
    return 1.0 / math.sqrt(inverse) if inverse > 0.0 else None


# =============================================================================
# the channel
# =============================================================================

@dataclass(frozen=True, slots=True)
class ChannelWall:
    """The metal. ``rib`` is between two channels, ``thickness`` is the hot wall."""

    rib: float                           # m
    thickness: float                     # m
    conductivity: float                  # W/(m K)
    roughness: float                     # m, absolute; 0 is smooth

    def __post_init__(self) -> None:
        for name in ("rib", "thickness", "conductivity"):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0.0):
                raise ValueError(f"the wall's {name} must be finite and above zero")
        if not (math.isfinite(self.roughness) and self.roughness >= 0.0):
            raise ValueError("the roughness must be zero or above")


@dataclass(frozen=True, slots=True)
class ChannelCell:
    """A piece of the hot wall with the channel behind it."""

    x: float                             # m from the throat plane, negative ahead of it
    area_ratio: float
    branch: FlowBranch
    area: float                          # m^2 around the whole circumference; 0 is a mere station
    channels_around: int                 # of every pass, at this station
    depth: float                         # m


@dataclass(frozen=True, slots=True)
class ChannelPass:
    """``channels`` side by side that carry the whole coolant flow; cells in flow order."""

    channels: int
    cells: tuple[ChannelCell, ...]


@dataclass(frozen=True, slots=True)
class ChannelStation:
    passage: int                         # 1 is the first pass
    x: float                             # m
    area_ratio: float
    area: float                          # m^2, this pass's share of the wall
    heat_flux: float                     # W/m^2 into the gas-side wall
    gas_wall: float                      # K
    coolant_wall: float                  # K
    coolant_temperature: float           # K, static
    pressure: float                      # Pa, static
    velocity: float                      # m/s
    density: float                       # kg/m^3
    reynolds: float                      # at the bulk state
    coefficient: float                   # W/(m^2 K), coolant side
    width: float                         # m
    other_wall: float | None = None      # K, gas side: a cooler balance the search met


@dataclass(frozen=True, slots=True)
class ChannelResult:
    stations: tuple[ChannelStation, ...]
    heat: float                          # W
    enthalpy_rise: float                 # J/kg
    inlet_pressure: float                # Pa, inlet manifold
    outlet_pressure: float               # Pa, outlet manifold

    @property
    def pressure_loss(self) -> float:
        return self.inlet_pressure - self.outlet_pressure

    @property
    def area(self) -> float:
        return math.fsum(s.area for s in self.stations)


def channel_width(radius: float, channels_around: int, wall: ChannelWall) -> float:
    """What the rib leaves of the pitch at the channel's floor, m. May be negative."""
    return 2.0 * math.pi * (radius + wall.thickness) / channels_around - wall.rib


def fin_efficiency(coefficient: float, depth: float, wall: ChannelWall) -> float:
    """A rib cooled on both faces with an insulated end: tanh(md)/(md)."""
    md = math.sqrt(2.0 * coefficient / (wall.conductivity * wall.rib)) * depth
    return math.tanh(md) / md


@scientific_method("rocketforge.heat_transfer.colburn_coefficient", operation="coolant_side.heat_transfer_coefficient")
@source("REF-NASA-TM-107318", where="pp. 120-121, section D.3.2", review="equation_read", relation="adapts",
        note="without the curvature factor")
@source("REF-SUTTON-BIBLARZ-9", where="p. 318, eq. (8-24)", review="equation_read", relation="adapts",
        note="the book has Pr^(1/3), which is Pr^(1/15) away")
@source("REF-NASA-TN-D-4332", where="p. 1, the correlation; p. 3, Re_f; p. 6", review="equation_read",
        relation="background", note="hydrogen data do not support this form for a wall much hotter than the coolant")
def colburn_coefficient(film: CoolantState, mass_flux: float, diameter: float) -> float:
    """h_c, W/(m^2 K), with properties at the film temperature.

    High for a cold gas on a hot wall: NASA's hydrogen data ask for the film's density in the Reynolds
    number, not the mass flux (``V3_SOURCES.md`` section 4). Hydrogen and methane have
    :func:`heated_tube_coefficient`.
    """
    return (COLBURN_CONSTANT * film.conductivity / diameter
            * (film.cp * film.viscosity / film.conductivity) ** 0.4
            * (mass_flux * diameter / film.viscosity) ** 0.8)


@scientific_method("rocketforge.heat_transfer.heated_tube_coefficient",
                   operation="coolant_side.heated_tube_heat_transfer_coefficient")
@source("REF-NASA-TN-D-4332", where="p. 12, eqs. (19), (20)", review="equation_read",
        note="below x/D = 3.4, the lowest of its range in fig. 2, the value at 3.4")
@source("REF-NASA-CR-171051", where="appendix, 19 runs", review="equation_read", relation="background",
        note="methane at 196 to 334 bar: 95 measured points, none more than 16 % from this equation")
def heated_tube_coefficient(bulk: CoolantState, mass_flux: float, diameter: float,
                         wall_to_bulk: float, lengths_from_inlet: float) -> float:
    """h_c of hydrogen or methane, W/(m^2 K). ``wall_to_bulk`` is Twc/Tc, ``lengths_from_inlet`` x/D.

    Fitted to hydrogen. Methane was measured against it afterwards (``METHANE_COOLANT_SIDE.md``).
    """
    exponent = _RATIO_EXPONENT - _RATIO_ENTRANCE / max(lengths_from_inlet, _SHORTEST_ENTRANCE)
    # one and the same Dittus-Boelter form, here with the bulk state
    return colburn_coefficient(bulk, mass_flux, diameter) * wall_to_bulk ** -exponent


def _where(cell: ChannelCell) -> str:
    side = " ahead of the throat" if cell.branch is FlowBranch.SUBSONIC else ""
    return f"at A/At {cell.area_ratio:.3g}{side}"


@dataclass(frozen=True, slots=True)
class _Section:
    """One cell's geometry and gas, before the coolant is known."""

    cell: ChannelCell
    mach: float
    recovery: float                      # K
    pitch: float                         # m, on the gas side
    width: float
    diameter: float                      # hydraulic, m
    mass_flux: float                     # kg/(m^2 s)
    length: float                        # m along the wall


def _section(cell: ChannelCell, gas: HotGas, throat: Throat, wall: ChannelWall,
             flow_per_channel: float) -> _Section:
    radius = 0.5 * throat.diameter * math.sqrt(cell.area_ratio)
    width = channel_width(radius, cell.channels_around, wall)
    mach = float(mach_from_area_ratio(cell.area_ratio, PerfectGas(gas.gamma), cell.branch).value)
    around = 2.0 * math.pi * radius
    return _Section(cell, mach, adiabatic_wall_temperature(mach, gas),
                    around / cell.channels_around, width,
                    2.0 * width * cell.depth / (width + cell.depth),
                    flow_per_channel / (width * cell.depth), cell.area / around)


def _check_room(passes: Sequence[ChannelPass], throat: Throat, wall: ChannelWall) -> None:
    """The narrowest station first, before anything is marched."""
    cells = [cell for passage in passes for cell in passage.cells]
    if any(not (math.isfinite(c.depth) and c.depth > 0.0) for c in cells):
        raise ValueError("the channel depth must be finite and above zero")
    width, tight = min(((channel_width(0.5 * throat.diameter * math.sqrt(c.area_ratio),
                                       c.channels_around, wall), c) for c in cells),
                       key=lambda pair: pair[0])
    if not width > 0.0:
        raise ChannelError(
            f"no room for {tight.channels_around} channels {_where(tight)}: the pitch is "
            f"{1.0e3 * (width + wall.rib):.3g} mm and the rib {1.0e3 * wall.rib:.3g} mm")


def _bulk(coolant: Coolant, total_enthalpy: float, mass_flux: float, pressure: float,
          guess: float, where: str) -> tuple[float, CoolantState]:
    """The static state with this total enthalpy: Newton inside a closing bracket."""
    temperature, low, high = guess, 0.0, math.inf
    for _ in range(_PASSES):
        state = coolant.state(temperature, pressure)
        if state is None:
            raise ChannelError(f"no single-phase coolant state {where}, near {temperature:,.1f} K "
                               f"and {pressure / 1.0e5:.4g} bar")
        gap = total_enthalpy - state.enthalpy - 0.5 * (mass_flux / state.density) ** 2
        step = gap / state.cp
        if abs(step) <= _TEMPERATURE_AGREEMENT * temperature:
            return temperature, state
        if gap > 0.0:
            low = temperature
        else:
            high = temperature
        temperature += step
        if not low < temperature < high:
            temperature = 0.5 * (low + high) if math.isfinite(high) else 2.0 * low
        if math.isfinite(high) and high - low <= _TEMPERATURE_AGREEMENT * high:
            break
    raise ChannelError(f"the coolant passes through its two-phase region {where}, near "
                       f"{temperature:,.1f} K and {pressure / 1.0e5:.4g} bar")


def _boils(coolant: Coolant, temperature: float, wall: float, pressure: float) -> bool:
    """Whether a liquid at ``temperature`` turns to vapour on its way to ``wall``.

    Above its critical pressure it turns supercritical, which is not boiling. A wall beyond the fluid
    model is judged by the hottest state halfway back that the model has.
    """
    found = coolant.state(wall, pressure)
    while found is None and wall - temperature > _SMALLEST_STEP:
        wall = 0.5 * (temperature + wall)
        found = coolant.state(wall, pressure)
    return found is None or found.phase not in (FluidPhase.LIQUID, FluidPhase.SUPERCRITICAL)


def _wall(section: _Section, gas: HotGas, throat: Throat, wall: ChannelWall, coolant: Coolant,
          factor: float, temperature: float, bulk: CoolantState, pressure: float,
          guess: float | None, equation: CoolantEquation,
          lengths_from_inlet: float) -> tuple[float, float, float, float, float | None]:
    """``(flux, gas-side wall, coolant-side wall, coolant-side coefficient, other gas-side wall)``.

    With properties at the film temperature a near-critical coolant can take less heat from a hotter
    wall, and then more than one wall balances the heat. The hottest is given. A cooler one is named
    when the search meets it; that it meets none does not show that there is none.
    """
    cell, where = section.cell, _where(section.cell)
    if temperature >= section.recovery:
        raise ChannelError(f"the coolant ({temperature:,.0f} K) is not below the adiabatic wall "
                           f"temperature ({section.recovery:,.0f} K) {where}")

    def sides(coolant_wall: float) -> tuple[float, float, float, float] | None:
        """``(flux, gas-side wall, coefficient, film density)``: what the coolant takes from this wall."""
        density = bulk.density
        if equation is CoolantEquation.HEATED_TUBE:
            h = heated_tube_coefficient(bulk, section.mass_flux, section.diameter,
                                     coolant_wall / temperature, lengths_from_inlet)
        else:
            film = coolant.state(0.5 * (temperature + coolant_wall), pressure)
            if film is None:
                return None
            h, density = colburn_coefficient(film, section.mass_flux, section.diameter), film.density
        wetted = section.width + 2.0 * cell.depth * fin_efficiency(h, cell.depth, wall)
        flux = h * (coolant_wall - temperature) * wetted / section.pitch
        return flux, coolant_wall + flux * wall.thickness / wall.conductivity, h, density

    def given(gas_wall: float) -> float:
        return (factor * heat_transfer_coefficient(section.mach, gas, throat, gas_wall)
                * (section.recovery - gas_wall))

    def excess(coolant_wall: float) -> float | None:
        """What the gas gives beyond what the coolant takes. Falls with the wall temperature."""
        found = sides(coolant_wall)
        return None if found is None else given(found[1]) - found[0]

    low, high = temperature, None
    start = guess if guess is not None and guess > temperature else temperature + 50.0
    step = max(0.02 * start, 1.0)
    trial = start
    while high is None:
        value = excess(trial)
        if value is None:                # beyond the fluid model: come closer
            step *= 0.5
            if step < _SMALLEST_STEP:
                raise ChannelError(f"the coolant-side wall would be above {low:,.0f} K {where}, "
                                   "beyond the range of the fluid model")
            trial = low + min(step, 0.5 * (trial - low))
        elif value > 0.0:
            low, trial = trial, trial + step
            step *= 2.0
        else:
            high = trial
            if low == temperature:       # the first trial was already too hot: close in from below
                near = max(temperature, trial - step)
                while near > temperature:
                    below = excess(near)
                    if below is None or below > 0.0:
                        break
                    high, step = near, 2.0 * step
                    near = max(temperature, near - step)
                low = near

    def objective(coolant_wall: float) -> float:
        value = excess(coolant_wall)
        if value is None:
            raise ChannelError(f"no coolant film state {where}, with the wall near "
                               f"{coolant_wall:,.0f} K")
        return value

    root, _report = brent(objective, low, high, xtol=_WALL_AGREEMENT * high, rtol=1.0e-12,
                          max_iter=200)
    cooler = None
    if equation is CoolantEquation.FILM and bulk.phase is not None:
        def probe(coolant_wall: float) -> tuple[float, bool] | None:
            """The excess, and whether the film is a gas already."""
            side = sides(coolant_wall)
            return None if side is None else (given(side[1]) - side[0],
                                              side[3] <= _GAS_FILM * bulk.density)

        hottest = _hottest(probe, objective, root, section.recovery)
        # a hotter wall behind a vapour film is not an answer of this model
        if hottest > root and not (bulk.phase is FluidPhase.LIQUID
                                   and _boils(coolant, temperature, hottest, pressure)):
            cooler, root = sides(root), hottest
    found = sides(root)
    assert found is not None
    _taken, gas_wall, h, _density = found
    if bulk.phase is FluidPhase.LIQUID and _boils(coolant, temperature, root, pressure):
        raise ChannelError(
            f"the coolant would boil on its wall {where}: it is a liquid at "
            f"{pressure / 1.0e5:.4g} bar and the wall is at {root:,.0f} K. There is no "
            "boiling model")
    # the gas side: the weaker resistance is the one that magnifies a temperature's last digit
    return given(gas_wall), gas_wall, root, h, None if cooler is None else cooler[1]


def _hottest(probe: Callable[[float], tuple[float, bool] | None], objective: Callable[[float], float],
             root: float, recovery: float) -> float:
    """The highest wall temperature with a balance, looked for from ``root`` up.

    The heat that the coolant takes falls only while the film turns from liquid-like to gas-like. Behind
    that the gas's excess falls for good, so the search ends at the first gas film without one.
    """
    below, rising = root, False
    wall = root * _HOTTER_STEP
    while wall < recovery:
        found = probe(wall)
        if found is None:                # beyond the fluid model
            break
        value, gas_film = found
        if value > 0.0:
            rising = True
        else:
            if rising:
                root, _report = brent(objective, below, wall, xtol=_WALL_AGREEMENT * wall, rtol=1.0e-12,
                                      max_iter=200)
                rising = False
            if gas_film:
                break
        below, wall = wall, wall * _HOTTER_STEP
    return root


def _friction(section: _Section, wall: ChannelWall, bulk: CoolantState) -> tuple[float, float]:
    """``(pressure gradient in Pa/m, Reynolds number)``."""
    reynolds = section.mass_flux * section.diameter / bulk.viscosity
    where = _where(section.cell)
    if not REYNOLDS_TURBULENT_ONSET <= reynolds <= COLEBROOK_REYNOLDS_MAX:
        raise ChannelError(f"the coolant's Reynolds number is {reynolds:,.3g} {where}, outside the "
                           f"turbulent range of the friction relation ({REYNOLDS_TURBULENT_ONSET:g} "
                           f"to {COLEBROOK_REYNOLDS_MAX:g})")
    relative = wall.roughness / section.diameter
    if relative > MAX_RELATIVE_ROUGHNESS:
        raise ChannelError(f"the roughness is {100.0 * relative:.3g} % of the hydraulic diameter "
                           f"{where}, above the {100.0 * MAX_RELATIVE_ROUGHNESS:g} % the friction "
                           "relation covers")
    factor, _report = colebrook_darcy_friction_factor(reynolds, relative)
    return (factor * section.mass_flux ** 2 / (2.0 * bulk.density * section.diameter), reynolds)


def march_channel(gas: HotGas, throat: Throat, passes: Sequence[ChannelPass], wall: ChannelWall,
                  coolant: Coolant, *, coolant_flow: float, inlet_temperature: float,
                  inlet_pressure: float, gas_side_factor: float = 1.0,
                  equation: CoolantEquation = CoolantEquation.FILM) -> ChannelResult:
    """The coolant from the inlet manifold through every pass to the outlet manifold.

    ``inlet_pressure`` is at rest. Each pass starts and ends at rest, and the
    velocity head at its end counts as kept. ``equation`` is the coolant side's;
    ``coolant.coolant_equation`` names the one of a propellant.
    """
    for name, value in (("coolant flow", coolant_flow), ("inlet temperature", inlet_temperature),
                        ("inlet pressure", inlet_pressure), ("gas-side factor", gas_side_factor)):
        if not (math.isfinite(value) and value > 0.0):
            raise ValueError(f"the {name} must be finite and above zero")
    if not passes or any(p.channels < 1 or not p.cells for p in passes):
        raise ValueError("a channel has at least one pass, and a pass one channel and one cell")
    _check_room(passes, throat, wall)
    inlet = coolant.state(inlet_temperature, inlet_pressure)
    if inlet is None:
        raise ChannelError(f"no single-phase coolant state at the inlet ({inlet_temperature:,.1f} K, "
                           f"{inlet_pressure / 1.0e5:.4g} bar)")

    stations: list[ChannelStation] = []
    enthalpy, manifold = inlet.enthalpy, inlet_pressure
    temperature, hot = inlet_temperature, None
    flux: float | None = None
    travelled = 0.0                      # hydraulic diameters from the coolant inlet
    for number, passage in enumerate(passes, 1):
        # at rest in the manifold: no velocity, no mass flux, no friction behind
        pressure, velocity, mass_flux, half_loss = manifold, 0.0, 0.0, 0.0
        for cell in passage.cells:
            section = _section(cell, gas, throat, wall, coolant_flow / passage.channels)
            share = cell.area * passage.channels / cell.channels_around
            lengths = section.length / section.diameter

            def station(half_heat: float) -> tuple[Any, ...]:
                p, t = pressure, temperature
                for _ in range(_PASSES):
                    t, bulk = _bulk(coolant, enthalpy + half_heat / coolant_flow,
                                    section.mass_flux, p, t, _where(cell))
                    u = section.mass_flux / bulk.density
                    gradient, re = _friction(section, wall, bulk)
                    loss = 0.5 * gradient * section.length
                    new = (pressure - half_loss - loss
                           - 0.5 * (mass_flux + section.mass_flux) * (u - velocity))
                    if not new > 0.0:
                        raise ChannelError(f"the channel takes the whole coolant pressure "
                                           f"{_where(cell)}")
                    if abs(new - p) <= _PRESSURE_AGREEMENT * inlet_pressure:
                        return (new, t, u, loss, re, bulk.density,
                                *_wall(section, gas, throat, wall, coolant, gas_side_factor, t,
                                       bulk, new, hot, equation, travelled + 0.5 * lengths))
                    p = new
                raise ChannelError(f"no steady coolant flow {_where(cell)}: it reaches its speed of "
                                   "sound")

            if flux is None:             # the very first cell has no neighbour to learn from
                flux = station(0.0)[6]
            found = station(0.5 * flux * share)
            pressure, temperature, velocity, half_loss, reynolds, density = found[:6]
            flux, gas_wall, hot, coefficient, other = found[6:]
            mass_flux = section.mass_flux
            travelled += lengths
            enthalpy += flux * share / coolant_flow
            stations.append(ChannelStation(
                number, cell.x, cell.area_ratio, share, flux, gas_wall, hot, temperature, pressure,
                velocity, density, reynolds, coefficient, section.width, other))
        manifold = pressure - half_loss + 0.5 * mass_flux * velocity
    heat = math.fsum(s.heat_flux * s.area for s in stations)
    return ChannelResult(tuple(stations), heat, enthalpy - inlet.enthalpy, inlet_pressure, manifold)
