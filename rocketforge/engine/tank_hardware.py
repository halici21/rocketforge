"""HW-3: two propellant tanks and their gas bottles as solid hardware, sized by pressure. Qt-free.

``duties_of_records`` reads what the Propulsion System pages computed (SYS-1, SYS-2, SYS-4) into one
:class:`TankDuty` per branch. ``size_tank_hardware`` takes the duties and the designer's stated
material and gives each wall and each line a size: *needed* (the relation's number) and *made* (the
next tenth of a millimetre, and at least the stated least wall). Nothing has a default.

Design record: ``docs/engineering/design/HW3_TANK_HARDWARE.md``. SI; absolute pressures, and the
outside is a vacuum.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from typing import Final

import numpy as np

from rocketforge.engineering import structure as st
from rocketforge.engineering.propulsion_system.tank_geometry import dome_area, liquid_level

from .hardware import HardwareError, PartSize
from .propulsion_system.pressurization import PressurizationMode, UllageSource
from .propulsion_system.records import Branch, StudyResult

__all__ = ["BOTTLE_FIELDS", "TANK_HARDWARE_FIELDS", "Bottle", "GasDuty", "SizedTank", "TankDuty", "TankHardware",
           "TankHardwareInputs", "duties_of_records", "size_tank_hardware"]

MM: Final = 1.0e-3
G0: Final = 9.80665
#: Walls are made in tenths of a millimetre.
STEP: Final = 0.1 * MM
#: Lines are made in half millimetres of bore.
BORE_STEP: Final = 0.5 * MM

_above = (lambda v: v > 0.0, "above zero")
_factor = (lambda v: v >= 1.0, "1 or above")
#: (field, name in messages, domain, domain in words). Page order.
TANK_HARDWARE_FIELDS: Final = (
    ("overpressure", "highest over stated pressure", *_factor),
    ("acceleration", "acceleration along the tanks", lambda v: v >= 0.0, "0 or above"),
    ("safety_factor", "safety factor", *_factor),
    ("strength", "strength of the tanks", *_above),
    ("weld_efficiency", "weld efficiency", lambda v: 0.0 < v <= 1.0, "above 0 and at most 1"),
    ("modulus", "elastic modulus of the tanks", *_above),
    ("poisson", "Poisson's ratio of the tanks", lambda v: 0.0 <= v < 0.5, "from 0 to below 0.5"),
    ("density", "density of the tanks", *_above),
    ("least_wall", "least wall", *_above),
    ("bottle_factor", "safety factor of the gas bottles", *_factor),
    ("bottle_strength", "strength of the gas bottles", *_above),
    ("bottle_density", "density of the gas bottles", *_above),
    ("liquid_velocity", "velocity in the liquid lines", *_above),
    ("gas_velocity", "velocity in the gas lines", *_above),
)
_NAMES: Final = {key: name for key, name, _accepts, _words in TANK_HARDWARE_FIELDS}
#: Only a tank that a bottle feeds needs these.
BOTTLE_FIELDS: Final = ("bottle_factor", "bottle_strength", "bottle_density", "gas_velocity")


@dataclass(frozen=True, slots=True)
class TankHardwareInputs:
    """SI. ``None`` is "not stated"."""

    overpressure: float | None = None             # relief setting over the stated pressure
    acceleration: float | None = None             # m/s^2, the largest; it presses the liquid down
    safety_factor: float | None = None
    strength: float | None = None
    weld_efficiency: float | None = None
    modulus: float | None = None
    poisson: float | None = None
    density: float | None = None
    least_wall: float | None = None
    bottle_factor: float | None = None
    bottle_strength: float | None = None
    bottle_density: float | None = None
    liquid_velocity: float | None = None
    gas_velocity: float | None = None

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that is out of its domain."""
        out = []
        for key, name, accepts, words in TANK_HARDWARE_FIELDS:
            value = getattr(self, key)
            if value is not None and not (math.isfinite(value) and accepts(value)):
                out.append(("HARDWARE_INPUT_INVALID", key, f"The {name} must be {words}."))
        return tuple(out)

    def missing(self, bottles: bool) -> tuple[str, ...]:
        return tuple(_NAMES[f.name] for f in fields(self)
                     if (bottles or f.name not in BOTTLE_FIELDS) and getattr(self, f.name) is None)


@dataclass(frozen=True, slots=True)
class GasDuty:
    """The gas that pushes one tank's liquid out: from a bottle, or stored in the tank (``volume`` 0)."""

    name: str
    constant: float                  # J/(kg K)
    exponent: float
    pressure: float                  # in the tank at the start
    temperature: float               # of the gas in the tank, at the start for a blowdown
    volume: float = 0.0              # of the bottle
    bottle_pressure: float = 0.0     # at the start
    bottle_temperature: float = 0.0
    bottle_end: float = 0.0          # the lowest pressure the regulator may see
    fills_ullage: bool = False       # the bottle also fills the start ullage

    @property
    def bottled(self) -> bool:
        return self.volume > 0.0

    @property
    def loaded(self) -> float:
        """Gas in the bottle at the start, kg."""
        return self.bottle_pressure * self.volume / (self.constant * self.bottle_temperature) if self.bottled else 0.0


@dataclass(frozen=True, slots=True)
class TankDuty:
    """What one tank has to hold and deliver."""

    key: str                         # "oxidiser", "fuel"
    propellant: str
    density: float
    radius: float                    # inside
    barrel: float                    # 0 for a sphere
    end: float                       # height of an end
    volume: float
    liquid: float                    # m^3 at the start of the burn
    expelled: float                  # m^3
    mass_flow: float
    gas: GasDuty
    sphere: bool = False

    @property
    def height(self) -> float:
        return self.barrel + 2.0 * self.end

    @property
    def ratio(self) -> float:
        """Radius over height of an end."""
        return self.radius / self.end

    def liquid_left(self, share: float) -> float:
        """Volume with ``share`` of the expulsion done."""
        return self.liquid - share * self.expelled

    def level(self, share: float) -> float:
        """The liquid's surface above the tank's lowest inside point."""
        return liquid_level(self.liquid_left(share), self.radius, self.end, self.barrel)

    def gas_state(self, share: float) -> dict[str, float]:
        """Pressures and the bottle's temperature with ``share`` of the expulsion done.

        The bottle gives ``m = p V / (R T)`` to the space the liquid leaves; what stays in it expands
        with ``p ~ m^n`` (SYS-4's relations, which this meets at both ends).
        """
        g = self.gas
        start = self.volume - self.liquid
        if not g.bottled:
            shrunk = start / (start + share * self.expelled)
            return {"tank": g.pressure * shrunk ** g.exponent, "gas": g.temperature * shrunk ** (g.exponent - 1.0)}
        given = g.pressure * (share * self.expelled + (start if g.fills_ullage else 0.0)) / (g.constant * g.temperature)
        left = 1.0 - given / g.loaded
        return {"tank": g.pressure, "gas": g.temperature, "bottle": g.bottle_pressure * left ** g.exponent,
                "bottle_gas": g.bottle_temperature * left ** (g.exponent - 1.0), "left": left * g.loaded}


@dataclass(frozen=True, slots=True)
class Bottle:
    inside: float                    # radius
    wall: float
    line: float                      # bore ahead of the regulator
    line_wall: float
    mass: float


@dataclass(frozen=True, slots=True)
class SizedTank:
    duty: TankDuty
    wall: float                      # of the barrel; the ends' where there is no barrel
    end_wall: float
    outlet: float                    # bore of the liquid line
    outlet_wall: float
    gas_line: float                  # bore behind the regulator; 0 without a bottle
    gas_line_wall: float
    bottle: Bottle | None
    lowest_pressure: float           # at the lowest point, at the start
    shell_mass: float
    crushed_at: float                # outside pressure over inside pressure
    dry_mass: float                  # shell and bottle


@dataclass(frozen=True, slots=True)
class TankHardware:
    inputs: TankHardwareInputs
    tanks: tuple[SizedTank, SizedTank]
    sizes: tuple[PartSize, ...]
    notes: tuple[str, ...]

    def used(self, tank: SizedTank, share: float, height: np.ndarray) -> np.ndarray:
        """Membrane stress over the allowed stress at heights above the tank's lowest inside point."""
        d = tank.duty
        z = np.asarray(height, float)
        pressure = self.pressure_at(tank, share, z)
        above = np.where(z < d.end, (d.end - z) / d.end, np.clip((z - d.end - d.barrel) / d.end, 0.0, 1.0))
        in_end = (z < d.end) | (z > d.end + d.barrel) | (d.barrel == 0.0)
        factor = np.where(in_end, st.end_membrane_factor(d.ratio, above), 1.0)
        wall = np.where(in_end, tank.end_wall, tank.wall)
        return factor * pressure * d.radius / wall / self.allowed

    def pressure_at(self, tank: SizedTank, share: float, height: np.ndarray) -> np.ndarray:
        """The highest pressure at heights above the tank's lowest inside point."""
        i, d = self.inputs, tank.duty
        depth = np.maximum(d.level(share) - np.asarray(height, float), 0.0)
        return i.overpressure * d.gas_state(share)["tank"] + d.density * i.acceleration * depth

    def bottle_used(self, tank: SizedTank, share: float) -> float:
        b = tank.bottle
        return st.sphere_stress(tank.duty.gas_state(share)["bottle"], b.inside, b.wall) / self.bottle_allowed

    @property
    def allowed(self) -> float:
        return self.inputs.strength * self.inputs.weld_efficiency / self.inputs.safety_factor

    @property
    def bottle_allowed(self) -> float:
        return self.inputs.bottle_strength * self.inputs.weld_efficiency / self.inputs.bottle_factor


# -- from the pages of the Propulsion System ---------------------------------------------


def duties_of_records(inventory: StudyResult, tanks: StudyResult, gas: StudyResult) -> tuple[TankDuty, TankDuty]:
    """The two duties, from one chain of results."""
    basis = inventory.definition.basis
    out = []
    for branch in (Branch.OXIDISER, Branch.FUEL):
        t = (tanks.oxidiser if branch is Branch.OXIDISER else tanks.fuel).quantities
        p = gas.oxidiser if branch is Branch.OXIDISER else gas.fuel
        stated, volumes = gas.definition.branch(branch), gas.definition.basis.gas_of(branch)
        word = f"{branch.value} tank"
        if not stated.mode.executable:
            raise HardwareError(f"Tank Pressurization records only an intent for the {word}, so its pressure is not known.")
        if abs(volumes.tank_volume / t["tank_volume"] - 1.0) > 1.0e-9:
            raise HardwareError("Tank Geometry and Tank Pressurization are not about the same tanks. Compute them again.")
        q = p.quantities
        if stated.mode is PressurizationMode.REGULATED:
            duty = GasDuty(stated.gas_name, stated.gas_constant, stated.exponent, q["tank_pressure"],
                           q["tank_gas_temperature"], q.get("bottle_volume_with_reserve", q["bottle_volume"]),
                           q["bottle_initial_pressure"], q["bottle_initial_temperature"], q["bottle_final_pressure"],
                           stated.ullage_source is UllageSource.BOTTLE)
        else:
            duty = GasDuty(stated.gas_name, stated.gas_constant, stated.exponent, q["initial_pressure"],
                           q["initial_temperature"])
        radius = 0.5 * t["diameter"]
        out.append(TankDuty(
            branch.value, gas.definition.basis.propellant_of(branch), t["density"], radius,
            t.get("barrel_length", 0.0), t.get("dome_height", radius), t["tank_volume"],
            volumes.tank_volume - volumes.gas_volume_start, volumes.expelled_volume, basis.mass_flow_of(branch), duty,
            sphere="barrel_length" not in t))
    return out[0], out[1]


# -- sizes ---------------------------------------------------------------------------------


def _made(needed: float, least: float, step: float = STEP) -> float:
    return math.ceil(max(needed, least) / step * (1.0 - 1.0e-9)) * step


def _end_mass(radius: float, end: float, wall: float, density: float) -> float:
    """One end: the ellipsoid through the middle of its wall, times the wall."""
    return dome_area(radius + 0.5 * wall, (end + 0.5 * wall) / (radius + 0.5 * wall)) * wall * density


def size_tank_hardware(duties: tuple[TankDuty, TankDuty], inputs: TankHardwareInputs) -> TankHardware:
    """Size the tanks, the bottles and their lines."""
    problems = inputs.issues()
    if problems:
        raise HardwareError(problems[0][2])
    missing = inputs.missing(any(d.gas.bottled for d in duties))
    if missing:
        raise HardwareError("Not stated: " + ", ".join(missing) + ".")
    sizes: list[PartSize] = []
    notes: list[str] = []
    tanks = tuple(_size(d, inputs, sizes, notes) for d in duties)
    return TankHardware(inputs, tanks, tuple(sizes), tuple(notes))


def _size(d: TankDuty, i: TankHardwareInputs, sizes: list[PartSize], notes: list[str]) -> SizedTank:
    word = d.key
    flattest = st.FLATTEST
    if not d.sphere and not 1.0 - 1.0e-9 <= d.ratio <= flattest * (1.0 + 1.0e-9):
        raise HardwareError(f"The ends of the {word} tank are {1.0 / d.ratio:.2g} of the radius high. The strength rule "
                            f"covers {1.0 / flattest:g} to 1.")
    ratio = min(max(d.ratio, 1.0), flattest)
    allowed = i.strength * i.weld_efficiency / i.safety_factor
    highest = i.overpressure * d.gas.pressure
    column = d.density * i.acceleration * d.level(0.0)
    lowest = highest + column
    at = f"at {lowest / 1e5:.2f} bar, {column / 1e5:.2f} bar of it from the liquid column"

    def wall(part: str, label: str, needed: float, rule: str) -> float:
        made = _made(needed, i.least_wall)
        sizes.append(PartSize(part, label, made, needed, rule))
        return made

    def bore(part: str, label: str, flow: float, density: float, velocity: float, pressure: float) -> tuple[float, float]:
        needed = st.bore_diameter(flow, density, velocity)
        made = _made(needed, BORE_STEP, BORE_STEP)
        sizes.append(PartSize(part, f"{label}, bore", made, needed, f"{flow:.3g} kg/s at {velocity:g} m/s"))
        return made, wall(part, f"{label}, wall", st.cylinder_thickness(pressure, 0.5 * made, allowed), "t = p r / σ")

    if d.sphere:
        end = wall(f"{word}.lower", "Shell", st.thin_sphere_thickness(lowest, d.radius, allowed), "t = p a / 2σ " + at)
        side = end
    else:
        side = end = 0.0
        if d.barrel > 0.0:
            side = wall(f"{word}.barrel", "Barrel", st.cylinder_thickness(lowest, d.radius, allowed), "t = p r / σ " + at)
        end = wall(f"{word}.lower", "Ends", st.tank_end_thickness(lowest, d.radius, ratio, allowed),
                   f"t = {st.end_stress_factor(ratio):.2f} p a / σ, bending at the rim included")
        side = side or end
    if max(side, end) > 0.1 * d.radius:
        notes.append(f"The wall of the {word} tank is more than a tenth of its radius: the thin-wall rules do not hold.")
    outlet, outlet_wall = bore(f"{word}.outlet", "Outlet", d.mass_flow, d.density, i.liquid_velocity, lowest)

    shell = 2.0 * _end_mass(d.radius, d.end, end, i.density)
    shell += math.pi * ((d.radius + side) ** 2 - d.radius ** 2) * d.barrel * i.density
    crushed = st.crushing_pressure_end(i.modulus, d.radius, ratio, end)
    if d.barrel > 0.0:
        crushed = min(crushed, st.crushing_pressure_barrel(i.modulus, i.poisson, d.radius, d.barrel, side))
    if crushed < 101325.0:
        notes.append(f"The {word} tank is crushed when the outside pressure is {crushed / 1e5:.2g} bar above the inside. "
                     "Keep it under pressure: never draw a vacuum in it on the ground.")

    bottle, line, line_wall = None, 0.0, 0.0
    g = d.gas
    if g.bottled:
        try:
            needed = st.sphere_thickness(g.bottle_pressure, math.cbrt(0.75 * g.volume / math.pi),
                                         i.bottle_strength * i.weld_efficiency / i.bottle_factor)
        except ValueError as error:
            raise HardwareError(f"The {word} tank's gas bottle cannot be made: {error}.") from error
        inside = math.cbrt(0.75 * g.volume / math.pi)
        thick = wall(f"{word}.bottle", "Gas bottle", needed,
                     f"thick sphere at {g.bottle_pressure / 1e5:.0f} bar")
        behind = g.pressure / (g.constant * g.temperature)
        flow = behind * d.mass_flow / d.density                  # the gas takes the liquid's place
        line, line_wall = bore(f"{word}.gas", "Gas line behind the regulator", flow, behind, i.gas_velocity, highest)
        end_state = d.gas_state(1.0)
        ahead = end_state["bottle"] / (g.constant * end_state["bottle_gas"])
        high, high_wall = bore(f"{word}.feed", "Gas line ahead of it", flow, ahead, i.gas_velocity, g.bottle_pressure)
        mass = 4.0 / 3.0 * math.pi * ((inside + thick) ** 3 - inside ** 3) * i.bottle_density
        bottle = Bottle(inside, thick, high, high_wall, mass)
    return SizedTank(d, side, end, outlet, outlet_wall, line, line_wall, bottle, lowest, shell, crushed,
                     shell + (bottle.mass if bottle else 0.0))
