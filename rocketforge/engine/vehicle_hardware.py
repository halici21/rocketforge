"""HW-2: a stated vehicle as solid hardware, sized by its flight loads and its tanks. Qt-free.

``size_vehicle_hardware`` takes a :class:`Vehicle` (Vehicle Stability's) and the designer's stated
flight condition, materials and propellants, and gives the skin, the tanks and the fins their
thickness. A liquid vehicle's tanks are part of its skin: their length comes from the propellant
mass, their place from the propellant's stated centre of gravity, and their level falls during the
burn. A size is *needed* (the relation's number) and *made* (the next tenth of a millimetre, and at
least the stated least wall). Nothing has a default.

Design record: ``docs/engineering/design/HW2_VEHICLE_HARDWARE.md``. SI; positions are aft from the
nose tip.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields, replace
from functools import cached_property
from typing import Final

import numpy as np

from rocketforge.engineering import structure as st
from rocketforge.engineering.vehicle import (
    DragInputs,
    FlightCondition,
    Vehicle,
    burn_time,
    drag_model,
    fin_load,
    flight_state,
    flutter_screen,
    layout,
    mass_properties,
    thrust_at,
    validate,
)
from rocketforge.engineering.vehicle.body_loads import BodyLoads, MassColumn, body_loads
from rocketforge.engineering.vehicle.geometry import body_radius_at
from rocketforge.physics.aerodynamics import FinProfile
from rocketforge.physics.atmosphere import standard_atmosphere

from .hardware import HardwareError, PartSize

__all__ = ["LIQUID_FIELDS", "VEHICLE_HARDWARE_FIELDS", "FinSize", "SkinZone", "Tank",
           "VehicleHardwareInputs", "VehicleHardware", "newtons", "size_vehicle_hardware"]

MM: Final = 1.0e-3
#: The skin is made in tenths of a millimetre.
STEP: Final = 0.1 * MM
#: A tank end is half as high as it is wide in radius (the 2:1 ellipse).
DOME_SHARE: Final = 0.5
#: Where the nose is thinner than this share of its base, its wall is the base's.
NOSE_SHARE: Final = 0.5
#: SP-8007 has no test of a longer unsupported cylinder, in radii.
LONGEST: Final = 5.0

_above = (lambda v: v > 0.0, "above zero")
_factor = (lambda v: v >= 1.0, "1 or above")
#: (field, name in messages, domain, domain in words). Page order.
VEHICLE_HARDWARE_FIELDS: Final = (
    ("mach", "Mach number", lambda v: 0.0 < v < 1.0, "above 0 and below 1"),
    ("altitude", "altitude", lambda v: 0.0 <= v <= 86000.0, "from 0 to 86 km"),
    ("angle_of_attack", "angle of attack", lambda v: 0.0 <= v <= math.radians(10.0),
     "from 0 to 10 degrees"),
    ("time", "time of the burn", lambda v: v >= 0.0, "0 or above"),
    ("safety_factor", "safety factor", *_factor),
    ("skin_strength", "strength of the skin", *_above),
    ("skin_modulus", "elastic modulus of the skin", *_above),
    ("skin_poisson", "Poisson's ratio of the skin", lambda v: 0.0 <= v < 0.5,
     "from 0 to below 0.5"),
    ("skin_density", "density of the skin", *_above),
    ("least_wall", "least wall", *_above),
    ("roughness", "surface roughness", *_above),
    ("fin_strength", "strength of the fins", *_above),
    ("flutter_margin", "flutter speed over flight speed", *_factor),
    ("propellant_density", "density of the propellant", *_above),
    ("oxidiser_density", "density of the oxidiser", *_above),
    ("fuel_density", "density of the fuel", *_above),
    ("mixture_ratio", "mixture ratio", *_above),
    ("ullage", "ullage, share of the tank", lambda v: 0.0 < v < 0.5, "above 0 and below 50 %"),
    ("tank_pressure", "tank pressure above the outside", *_above),
    ("tank_gap", "gap between the tanks", lambda v: v >= 0.0, "0 or above"),
)
_NAMES: Final = {key: name for key, name, _accepts, _words in VEHICLE_HARDWARE_FIELDS}
#: Only a vehicle with two liquid tanks needs these; only a solid one the propellant's density.
LIQUID_FIELDS: Final = ("oxidiser_density", "fuel_density", "mixture_ratio", "ullage",
                        "tank_pressure", "tank_gap")


@dataclass(frozen=True, slots=True)
class VehicleHardwareInputs:
    """SI. ``None`` is "not stated"."""

    mach: float | None = None
    altitude: float | None = None
    angle_of_attack: float | None = None          # rad
    time: float | None = None                     # s of the burn
    safety_factor: float | None = None
    skin_strength: float | None = None            # yield
    skin_modulus: float | None = None
    skin_poisson: float | None = None
    skin_density: float | None = None
    least_wall: float | None = None
    roughness: float | None = None
    fin_strength: float | None = None
    flutter_margin: float | None = None
    propellant_density: float | None = None
    oxidiser_density: float | None = None
    fuel_density: float | None = None
    mixture_ratio: float | None = None            # by mass
    ullage: float | None = None                   # of each tank's volume, at liftoff
    tank_pressure: float | None = None            # above the outside
    tank_gap: float | None = None                 # between the two tank ends

    def issues(self) -> tuple[tuple[str, str, str], ...]:
        """``(code, field, message)`` for every input that is out of its domain."""
        out = []
        for key, name, accepts, words in VEHICLE_HARDWARE_FIELDS:
            value = getattr(self, key)
            if value is not None and not (math.isfinite(value) and accepts(value)):
                out.append(("HARDWARE_INPUT_INVALID", key, f"The {name} must be {words}."))
        return tuple(out)

    def missing(self, liquid: bool) -> tuple[str, ...]:
        skip = ("propellant_density",) if liquid else LIQUID_FIELDS
        return tuple(_NAMES[f.name] for f in fields(self)
                     if f.name not in skip and getattr(self, f.name) is None)


@dataclass(frozen=True, slots=True)
class Tank:
    """An integral tank: a barrel that is the skin, and two half ellipsoids inside it."""

    key: str                         # "oxidiser", "fuel"
    label: str
    density: float
    liquid: float                    # kg at liftoff
    radius: float                    # inside
    front: float                     # the barrel's front and aft ends
    aft: float
    dome: float                      # height of an end
    end_wall: float                  # made
    pressure: float                  # at the lowest point, above the outside
    volume: float

    def _table(self) -> tuple[np.ndarray, np.ndarray]:
        """Volume below each station, from the aft end up."""
        h, a = self.dome, self.radius
        z = np.concatenate([np.linspace(0.0, h, 60), np.linspace(h, h + self.aft - self.front, 3)[1:],
                            np.linspace(0.0, h, 60)[1:] + h + self.aft - self.front])
        barrel = self.aft - self.front
        base = 2.0 * math.pi * a * a * h / 3.0
        low = np.minimum(z, h)
        up = np.clip(z - h - barrel, 0.0, h)
        v = (math.pi * a * a * (low ** 2 / h - low ** 3 / (3.0 * h * h))
             + math.pi * a * a * np.clip(z - h, 0.0, barrel)
             + math.pi * a * a * (up - up ** 3 / (3.0 * h * h)))
        assert abs(v[-1] - (2.0 * base + math.pi * a * a * barrel)) < 1.0e-9 * v[-1]
        return z, v

    def surface(self, share: float) -> float:
        """Station of the liquid's surface with ``share`` of the liftoff load left."""
        z, v = self._table()
        return self.aft + self.dome - float(np.interp(share * self.liquid / self.density, v, z))

    def centre(self, share: float) -> float:
        """Station of the liquid's centre of gravity."""
        z, v = self._table()
        full = share * self.liquid / self.density
        fine = np.linspace(0.0, float(np.interp(full, v, z)), 400)
        below = np.interp(fine, z, v)
        if below[-1] <= 0.0:
            return self.aft + self.dome
        return self.aft + self.dome - float(
            np.sum(0.5 * (fine[1:] + fine[:-1]) * np.diff(below)) / below[-1])

    def column(self, share: float) -> MassColumn:
        """The liquid as an even column with its own mass and centre of gravity."""
        centre = self.centre(share)
        half = min(0.5 * (self.aft + self.dome - self.surface(share)), self.aft + self.dome - centre)
        return MassColumn(self.label, share * self.liquid, centre - half, centre + half)


@dataclass(frozen=True, slots=True)
class SkinZone:
    """A length of skin with one thickness."""

    key: str
    label: str
    front: float
    aft: float
    made: float
    buckling: float                  # needed for each
    strength: float
    hoop: float                      # 0 where no tank is behind it
    ruled_by: str                    # what set the size, in words


@dataclass(frozen=True, slots=True)
class FinSize:
    label: str
    stated: float | None
    made: float
    bending: float | None            # needed; None with the reason in ``note``
    flutter: float | None
    moment: float | None             # at one fin's root, N m
    force: float | None
    note: str = ""

    @property
    def needed(self) -> float:
        return max(self.bending or 0.0, self.flutter or 0.0)


@dataclass(frozen=True)
class VehicleHardware:
    vehicle: Vehicle
    inputs: VehicleHardwareInputs
    loads: BodyLoads
    dynamic_pressure: float
    drag: float
    thrust: float
    zones: tuple[SkinZone, ...]
    tanks: tuple[Tank, ...]
    grain: tuple[float, float] | None             # a solid propellant's ends
    fins: tuple[FinSize, ...]
    skin_mass: float
    ends_mass: float
    sizes: tuple[PartSize, ...]
    notes: tuple[str, ...]

    @cached_property
    def stations(self) -> dict[str, np.ndarray]:
        """Along the body: the radius, the wall, the stress and the share of what may be used."""
        x = self.loads.x
        r = np.array([body_radius_at(self.vehicle, float(v)) for v in x])
        t = np.zeros_like(x)
        for zone in self.zones:
            t[(x >= zone.front - 1.0e-9) & (x <= zone.aft + 1.0e-9)] = zone.made
        base = NOSE_SHARE * self.vehicle.nose.diameter / 2.0
        ok = r >= base
        sf, i = self.inputs.safety_factor, self.inputs
        stress, buckled = np.zeros_like(x), np.zeros_like(x)
        for k in np.flatnonzero(ok):
            n = self.loads.compression[k] / (2.0 * math.pi * r[k] * t[k])
            m = abs(self.loads.moment[k]) / (math.pi * r[k] ** 2 * t[k])
            stress[k] = n + m
            buckled[k] = sf * (n / st.buckling_stress(i.skin_modulus, i.skin_poisson, r[k], t[k], bending=False)
                               + m / st.buckling_stress(i.skin_modulus, i.skin_poisson, r[k], t[k], bending=True))
        used = np.maximum(buckled, sf * stress / i.skin_strength)
        return {"x": x, "radius": r, "wall": t, "stress": stress, "used": used, "valid": ok}

    def share_left(self, time: float) -> float:
        """The share of the propellant that is left."""
        return left_share(self.vehicle, time)


def left_share(vehicle: Vehicle, time: float) -> float:
    motor = vehicle.motor
    if motor is None or motor.propellant_mass <= 0.0:
        return 0.0
    return mass_properties(vehicle, time).propellant_mass / motor.propellant_mass


def _made(needed: float, least: float) -> float:
    return math.ceil(max(needed, least) / STEP * (1.0 - 1.0e-9)) * STEP


def newtons(value: float, figures: int = 3, per: str = "") -> str:
    """A force, or a moment with ``per=" m"``, in N below one kilonewton and in kN above."""
    small = abs(value) < 999.5
    return f"{value if small else value / 1e3:.{figures}g} {'N' if small else 'kN'}{per}"


def _mm(value: float) -> str:
    return f"{value / MM:.2f} mm"


def _end_area(radius: float) -> float:
    """Outside of one 2:1 half ellipsoid."""
    e = math.sqrt(1.0 - DOME_SHARE ** 2)
    return math.pi * radius ** 2 * (1.0 + (1.0 - e * e) / e * math.atanh(e))


def _lay_tanks(vehicle: Vehicle, inputs: VehicleHardwareInputs, wall: dict[str, float],
               axial: float) -> tuple[Tank, ...]:
    motor = vehicle.motor
    tube = max((p for p in layout(vehicle) if p.kind == "tube"), key=lambda p: p.length)
    outside = tube.diameter_fore / 2.0
    of = inputs.mixture_ratio
    plan = (("oxidiser", "Oxidiser tank", inputs.oxidiser_density, motor.propellant_mass * of / (1.0 + of)),
            ("fuel", "Fuel tank", inputs.fuel_density, motor.propellant_mass / (1.0 + of)))
    stress = inputs.skin_strength / inputs.safety_factor
    tanks, x = [], 0.0
    for key, label, density, mass in plan:
        a = outside - wall.get(key, 0.0)
        h = DOME_SHARE * a
        volume = mass / density / (1.0 - inputs.ullage)
        barrel = volume / (math.pi * a * a) - 4.0 * h / 3.0
        if barrel <= 0.0:
            raise HardwareError(f"The {label.lower()} needs {volume * 1e3:.3g} L, less than its two "
                                "ends hold. The body is too wide for this propellant load.")
        depth = barrel + 2.0 * h
        pressure = inputs.tank_pressure + density * max(axial, 0.0) * depth
        end = _made(st.ellipsoidal_dome_thickness(pressure, a, stress), inputs.least_wall)
        tanks.append(Tank(key, label, density, mass, a, x + h, x + h + barrel, h, end, pressure, volume))
        x += depth + inputs.tank_gap
    centre = sum(t.liquid * t.centre(1.0) for t in tanks) / motor.propellant_mass
    shift = motor.propellant_x_cg - centre
    tanks = [replace(t, front=t.front + shift, aft=t.aft + shift) for t in tanks]
    first, last = tanks[0].front - tanks[0].dome, tanks[-1].aft + tanks[-1].dome
    if tanks[0].front < tube.x_front - 1.0e-9 or tanks[-1].aft > tube.x_aft + 1.0e-9:
        raise HardwareError(
            f"The tanks need the body from {first:.2f} m to {last:.2f} m, and the {tube.label.lower()} "
            f"runs from {tube.x_front:.2f} m to {tube.x_aft:.2f} m. Move the propellant's centre of "
            "gravity, or make the body longer or wider.")
    return tuple(tanks)


def size_vehicle_hardware(vehicle: Vehicle, inputs: VehicleHardwareInputs, *,
                          liquid: bool) -> VehicleHardware:
    """Size the skin, the tanks and the fins of ``vehicle``."""
    problems = inputs.issues()
    if problems:
        raise HardwareError(problems[0][2])
    missing = inputs.missing(liquid)
    if missing:
        raise HardwareError("Not stated: " + ", ".join(missing) + ".")
    faults = validate(vehicle)
    if faults:
        raise HardwareError(faults[0].message)
    motor = vehicle.motor
    if motor is None or motor.propellant_mass <= 0.0:
        raise HardwareError("The vehicle has no propellant to size its tanks for.")
    if inputs.time > burn_time(motor):
        raise HardwareError(f"The time must lie in the burn, which ends at {burn_time(motor):g} s.")

    condition = FlightCondition(inputs.mach, inputs.altitude, inputs.angle_of_attack)
    state = flight_state(condition)
    if state.value is None:
        raise HardwareError(state.diagnostics[0].message)
    state = state.value
    air = standard_atmosphere("ussa1976", inputs.altitude).value
    model = drag_model(vehicle, DragInputs(inputs.roughness, FinProfile.SQUARE))
    if model.value is None:
        raise HardwareError(model.diagnostics[0].message)
    placed = layout(vehicle)
    length = placed[-1].x_aft
    thrust = thrust_at(motor, inputs.time)
    built = model.value.coefficient(inputs.mach, state.speed * length * air.density / air.dynamic_viscosity,
                                    thrust > 0.0)
    if built is None:
        raise HardwareError("No drag is known for this nose shape above M 0.8. State a lower Mach number.")
    drag = built.total * state.dynamic_pressure * vehicle.reference_area
    axial = (thrust - drag) / mass_properties(vehicle, inputs.time).mass
    sf = inputs.safety_factor
    stress = inputs.skin_strength / sf

    # the wall narrows the tank, which lengthens it: three passes settle the last tenth
    wall: dict[str, float] = {}
    tanks: tuple[Tank, ...] = ()
    share = left_share(vehicle, inputs.time)
    for _pass in range(4):
        tanks = _lay_tanks(vehicle, inputs, wall, axial) if liquid else ()
        columns = tuple(t.column(share) for t in tanks) or None
        loads = body_loads(vehicle, mach=inputs.mach, dynamic_pressure=state.dynamic_pressure,
                           angle_of_attack=inputs.angle_of_attack, time=inputs.time, drag=drag,
                           columns=columns)
        zones = _skin(vehicle, inputs, loads, tanks, stress)
        new = {z.key: z.made for z in zones if z.hoop > 0.0}
        if new == wall:
            break
        wall = new

    grain = None
    if not liquid:
        tube = max((p for p in placed if p.kind == "tube"), key=lambda p: p.length)
        half = motor.propellant_mass / inputs.propellant_density / (math.pi * tube.diameter_fore ** 2 / 4.0) / 2.0
        grain = (motor.propellant_x_cg - half, motor.propellant_x_cg + half)
        if grain[0] < tube.x_front or grain[1] > length:
            raise HardwareError("The propellant does not fit in the body around its centre of gravity.")

    fins = tuple(_fin(vehicle, i, condition, inputs) for i in range(len(vehicle.fin_sets)))
    sizes = [PartSize(z.key, z.label, z.made, max(z.buckling, z.strength, z.hoop), z.ruled_by)
             for z in zones]
    for t in tanks:
        sizes.append(PartSize(t.key, f"{t.label}, ends", t.end_wall,
                              st.ellipsoidal_dome_thickness(t.pressure, t.radius, stress),
                              f"t = 1.2 p a / σ at {t.pressure / 1e5:.2f} bar, liquid column included"))
    for i, (fin, f) in enumerate(zip(vehicle.fin_sets, fins)):
        sizes.append(PartSize(f"fins{i}", f.label, f.made, f.needed or None, f.note))

    skin = _skin_mass(vehicle, zones) * inputs.skin_density
    ends = sum(2.0 * _end_area(t.radius) * t.end_wall for t in tanks) * inputs.skin_density
    return VehicleHardware(vehicle, inputs, loads, state.dynamic_pressure, drag, thrust, zones, tanks,
                           grain, fins, skin, ends, tuple(sizes), _notes(vehicle, inputs, zones, fins))


def _skin(vehicle: Vehicle, inputs: VehicleHardwareInputs, loads: BodyLoads,
          tanks: tuple[Tank, ...], stress: float) -> tuple[SkinZone, ...]:
    placed = layout(vehicle)
    marks = sorted({p.x_front for p in placed} | {placed[-1].x_aft}
                   | {x for t in tanks for x in (t.front, t.aft)})
    marks = [x for i, x in enumerate(marks) if i == 0 or x - marks[i - 1] > 1.0e-6]
    sf = inputs.safety_factor
    base = NOSE_SHARE * vehicle.nose.diameter / 2.0
    zones: list[SkinZone] = []
    for front, aft in zip(marks, marks[1:]):
        middle = 0.5 * (front + aft)
        section = next(p for p in placed if p.x_front <= middle <= p.x_aft)
        tank = next((t for t in tanks if t.front <= middle <= t.aft), None)
        if tank is not None:
            key, label = tank.key, f"{tank.label}, barrel"
        elif section.kind == "nose":
            key, label = "nose", "Nose"
        elif not tanks or section.kind == "transition":
            key, label = f"body{placed.index(section)}", section.label
        elif aft <= tanks[0].front + 1.0e-6:
            key, label = f"fore{placed.index(section)}", "Body ahead of the tanks"
        elif front >= tanks[-1].aft - 1.0e-6:
            key, label = f"aft{placed.index(section)}", "Body behind the tanks"
        else:
            key, label = "between", "Between the tanks"
        inside = np.flatnonzero((loads.x >= front - 1.0e-9) & (loads.x <= aft + 1.0e-9))
        worst = (0.0, 0.0, front)
        for k in inside:
            r = body_radius_at(vehicle, float(loads.x[k]))
            if r < base:
                continue
            try:
                need = st.body_wall_thickness(sf * float(loads.compression[k]), sf * abs(float(loads.moment[k])),
                                              r, modulus=inputs.skin_modulus, poisson=inputs.skin_poisson,
                                              stress=inputs.skin_strength)
            except ValueError as fault:
                raise HardwareError(f"{label}: {fault}.") from fault
            if max(need) > max(worst[:2]):
                worst = (*need, float(loads.x[k]))
        hoop = st.cylinder_thickness(tank.pressure, tank.radius, stress) if tank else 0.0
        needed = max(worst[0], worst[1], hoop)
        n, _v, m = loads.at(worst[2])
        if hoop == needed and tank:
            why = f"t = p r / σ at {tank.pressure / 1e5:.2f} bar, liquid column included"
        else:
            why = (f"{'buckling' if worst[0] >= worst[1] else 'yield'} at {worst[2]:.2f} m under "
                   f"{newtons(n)} and {newtons(abs(m), per=' m')}")
        if needed < inputs.least_wall:
            why += "; the least wall sets the size"
        zones.append(SkinZone(key, label, front, aft, _made(needed, inputs.least_wall), worst[0],
                              worst[1], hoop, why))
    return tuple(zones)


def _fin(vehicle: Vehicle, index: int, condition: FlightCondition,
         inputs: VehicleHardwareInputs) -> FinSize:
    """A plate held along its root: bending by the air's force, and the flutter criterion."""
    fins = vehicle.fin_sets[index]
    load, screen = fin_load(vehicle, index, condition), flutter_screen(vehicle, index, condition)
    bending = flutter = None
    words = []
    if load.value is not None:
        bending = math.sqrt(6.0 * load.value.root_moment * inputs.safety_factor
                            / (fins.root_chord * inputs.fin_strength))
        words.append(f"bending at the root {_mm(bending)}")
    if screen.value is not None:
        # the flutter speed grows with the thickness to the power 3/2
        flutter = fins.thickness * (inputs.flutter_margin / screen.value.ratio) ** (2.0 / 3.0)
        words.append(f"flutter {_mm(flutter)}")
    else:
        words.append("flutter not checked: no shear modulus is stated")
    needed = max(bending or 0.0, flutter or 0.0)
    made = fins.thickness if fins.thickness is not None else _made(needed, inputs.least_wall)
    return FinSize(fins.label, fins.thickness, made, bending, flutter,
                   load.value.root_moment if load.value else None,
                   load.value.normal_force if load.value else None, ", ".join(words))


def _skin_mass(vehicle: Vehicle, zones: tuple[SkinZone, ...]) -> float:
    """Volume of the skin, m^3."""
    total = 0.0
    for zone in zones:
        x = np.linspace(zone.front, zone.aft, 200)
        r = np.array([body_radius_at(vehicle, float(v)) for v in x])
        total += zone.made * float(np.sum(math.pi * (r[1:] + r[:-1]) * np.hypot(np.diff(x), np.diff(r))))
    return total


def _notes(vehicle: Vehicle, inputs: VehicleHardwareInputs, zones: tuple[SkinZone, ...],
           fins: tuple[FinSize, ...]) -> tuple[str, ...]:
    out = []
    for f in fins:
        if f.stated is not None and f.needed > f.stated:
            out.append(f"{f.label}: the stated {_mm(f.stated)} is less than the {_mm(f.needed)} needed.")
    for z in zones:
        if z.key == "nose":
            continue
        r = body_radius_at(vehicle, 0.5 * (z.front + z.aft))
        if r / z.made > st.SLENDEREST:
            out.append(f"{z.label}: the wall is thinner against its radius than any cylinder that was tested.")
    longest = max((z for z in zones if z.key != "nose"),
                  key=lambda z: (z.aft - z.front) / body_radius_at(vehicle, 0.5 * (z.front + z.aft)))
    slim = (longest.aft - longest.front) / body_radius_at(vehicle, 0.5 * (longest.front + longest.aft))
    if slim > LONGEST:
        out.append(f"The buckling factors were tested on cylinders up to about {LONGEST:g} radii long; the "
                   f"{longest.label.lower()} is {slim:.0f}.")
    return tuple(out)
