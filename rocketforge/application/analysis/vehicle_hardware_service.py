"""HW-2: a stated vehicle as solid hardware, its liquids and its flight loads. Qt-free.

``build_vehicle`` sizes a vehicle (:mod:`rocketforge.engine.vehicle_hardware`) and gives a
:class:`VehicleModel`: the shapes the 3D view draws, the tables beside it and the readings under
the pointer. The example vehicle is built around the engine that Engine Hardware ships.

Design record: ``docs/engineering/design/HW2_VEHICLE_HARDWARE.md``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from typing import Any, Final

import numpy as np

from rocketforge.application.visualization.scales import USE, colour_scale, paint
from rocketforge.application.visualization.solids import MeshData, Sheets
from rocketforge.application.visualization.vehicle_solids import VehicleSolids
from rocketforge.engine.concept_motor import ThrustBasis, concept_motor, read_concept
from rocketforge.engine.vehicle_hardware import (
    VehicleHardware,
    VehicleHardwareInputs,
    newtons,
    size_vehicle_hardware,
)
from rocketforge.engineering.vehicle import (
    BodyTube,
    FinSet,
    MassItem,
    Motor,
    NoseCone,
    Vehicle,
    burn_time,
    mass_properties,
)
from rocketforge.engineering.vehicle.stability import aero_components
from rocketforge.physics.aerodynamics import NoseShape

from . import engine_hardware_service as engines

__all__ = ["EXAMPLE_INPUTS", "FIELD_DISPLAY", "VehicleModel", "build_vehicle", "example_vehicle",
           "with_field"]

MPA, GPA, MM, BAR, DEGREE = 1.0e6, 1.0e9, 1.0e-3, 1.0e5, math.pi / 180.0
#: input field -> (group, page label, display unit, SI per display unit, step). Page order.
FIELD_DISPLAY: Final = (
    ("mach", "Flight condition", "Mach number", "", 1.0, 0.05),
    ("altitude", "Flight condition", "Altitude", "m", 1.0, 100.0),
    ("angle_of_attack", "Flight condition", "Angle of attack", "°", DEGREE, 0.5),
    ("time", "Flight condition", "Time of the burn", "s", 1.0, 1.0),
    ("safety_factor", "Skin", "Safety factor", "", 1.0, 0.1),
    ("skin_strength", "Skin", "Strength", "MPa", MPA, 10.0),
    ("skin_modulus", "Skin", "Elastic modulus", "GPa", GPA, 1.0),
    ("skin_poisson", "Skin", "Poisson's ratio", "", 1.0, 0.01),
    ("skin_density", "Skin", "Density", "kg/m³", 1.0, 50.0),
    ("least_wall", "Skin", "Least wall", "mm", MM, 0.1),
    ("roughness", "Skin", "Surface roughness", "µm", 1.0e-6, 5.0),
    ("fin_strength", "Fins", "Strength", "MPa", MPA, 10.0),
    ("flutter_margin", "Fins", "Flutter over flight speed", "", 1.0, 0.1),
    ("propellant_density", "Propellant", "Propellant density", "kg/m³", 1.0, 10.0),
    ("oxidiser_density", "Propellant", "Oxidiser density", "kg/m³", 1.0, 10.0),
    ("fuel_density", "Propellant", "Fuel density", "kg/m³", 1.0, 10.0),
    ("mixture_ratio", "Propellant", "Mixture ratio", "", 1.0, 0.1),
    ("ullage", "Propellant", "Ullage", "%", 0.01, 1.0),
    ("tank_pressure", "Propellant", "Tank pressure", "bar", BAR, 0.5),
    ("tank_gap", "Propellant", "Gap between tanks", "mm", MM, 10.0),
)
#: What the example states. Illustrative values, not a material specification.
EXAMPLE_INPUTS: Final = VehicleHardwareInputs(
    mach=0.80, altitude=1600.0, angle_of_attack=4.0 * DEGREE, time=12.5, safety_factor=1.5,
    skin_strength=240.0 * MPA, skin_modulus=69.0 * GPA, skin_poisson=0.33, skin_density=2700.0,
    least_wall=0.8 * MM, roughness=20.0e-6, fin_strength=240.0 * MPA, flutter_margin=1.5,
    oxidiser_density=1141.0, fuel_density=422.0, mixture_ratio=2.8, ullage=0.05,
    tank_pressure=3.0 * BAR, tank_gap=40.0 * MM)
TONES: Final = {"oxidiser": "oxidiserTank", "fuel": "fuelTank", "grain": "grain"}


@lru_cache(maxsize=1)
def example_vehicle() -> Vehicle:
    """An illustrative rocket around the shipped 20 kN engine. Its thrust, burn time and
    propellant mass are the engine record's; the other masses and places are round numbers."""
    d = 0.42
    rod = lambda m, l: m * l * l / 12.0                                             # noqa: E731
    place = Motor("engine", ((0.0, 1.0), (1.0, 1.0)), 1.0, 4.18)
    motor = concept_motor(read_concept(engines.example_record().to_dict()), ThrustBasis.IDEAL, place).motor
    return Vehicle(
        "20 kN rocket",
        NoseCone(NoseShape.TANGENT_OGIVE, 1.30, d), (BodyTube(6.20, d, "Body"),),
        (FinSet("Fins", 4, 0.70, 0.30, 0.30, 0.40, 6.78, 0.007, 2700.0, 26.0e9),),
        (MassItem("Payload", 40.0, 0.95, rod(40.0, 0.5)), MassItem("Avionics", 18.0, 1.60, rod(18.0, 0.3)),
         MassItem("Skin, tanks and frames", 85.0, 4.30, rod(85.0, 6.2)),
         MassItem("Pressurant and valves", 22.0, 2.02, rod(22.0, 0.2)),
         MassItem("Engine, pumps and lines", 48.0, 7.05, rod(48.0, 0.8))),
        motor)


@dataclass
class VehicleModel:
    """One vehicle, ready to be drawn. Shapes are built when they are first asked for."""

    hardware: VehicleHardware
    solids: VehicleSolids
    engine: engines.EngineModel | None
    engine_note: str = ""

    # -- shapes -----------------------------------------------------------------

    def shape(self, key: str) -> MeshData | None:
        """``part:<name>:<how>``, ``engine:<name>:<how>``, ``load:skin`` or ``load:forces``."""
        kind, name, *rest = key.split(":")
        if kind == "engine":
            return None if self.engine is None else self.engine.shape(f"part:{name}:{rest[0]}")
        if kind == "part":
            return self.solids.part(name).shape(rest[0]) if name in self.solids.names else None
        return {"skin": self.painted, "forces": self.forces}[name]

    def liquid(self, key: str, share: float) -> MeshData | None:
        """``<tank>:<how>`` with ``share`` of the liftoff load left."""
        name, how = key.split(":")
        tank = next((t for t in self.hardware.tanks if t.key == name), None)
        return None if tank is None else self.solids.liquid(tank, share).shape(how)

    @cached_property
    def painted(self) -> MeshData:
        s = self.hardware.stations
        x = s["x"]
        apart = np.concatenate([[True], np.diff(x) > 1.0e-6])                       # two loads at one place
        return self.solids.painted_skin(x[apart], paint(s["used"][apart], 0.0, 1.0, USE))

    @cached_property
    def air(self) -> list[tuple[str, float, float]]:
        """(name, station, side force) of each component."""
        h = self.hardware
        i, v = h.inputs, h.vehicle
        return [(c.label, c.x_cp, h.dynamic_pressure * v.reference_area * c.cn_alpha * i.angle_of_attack)
                for c in aero_components(v, i.mach) if c.cn_alpha != 0.0]

    @cached_property
    def forces(self) -> MeshData | None:
        largest = max((abs(f) for _n, _x, f in self.air), default=0.0)
        if largest <= 0.0:
            return None
        sheets = Sheets()
        for _name, x, force in self.air:
            if abs(force) > 0.01 * largest:
                sheets.join(self.solids.arrow(x, 150.0 * force / largest).skin)
        return sheets.mesh()

    # -- words and numbers ----------------------------------------------------------

    @property
    def title(self) -> str:
        return self.hardware.vehicle.name

    def parts(self) -> list[dict[str, Any]]:
        out = []
        h = self.hardware
        for name in self.solids.names:
            sizes = [f"{s.label}: {self.size_text(s)}" for s in h.sizes if s.part == name]
            label = next((z.label.replace(", barrel", "") for z in h.zones if z.key == name), "Propellant")
            if name.startswith("fins"):
                label = h.fins[int(name[4:])].label
            tank = next((t for t in h.tanks if t.key == name), None)
            if tank is not None:
                sizes.append(f"{tank.volume * 1e3:.0f} L, {tank.liquid:.0f} kg at liftoff")
                sizes.append(f"barrel {tank.aft - tank.front:.2f} m, ends {tank.dome / MM:.0f} mm high")
            if name == "grain":
                sizes = [f"{h.vehicle.motor.propellant_mass:.3g} kg, {h.grain[1] - h.grain[0]:.2f} m long"]
            out.append({"partKey": name, "partName": label, "partLift": self.solids.lift(name),
                        "partTone": TONES.get(name, "skin"), "partText": "\n".join(sizes)})
        return out

    def engine_parts(self) -> list[dict[str, Any]]:
        return [] if self.engine is None else self.engine.parts()

    @staticmethod
    def size_text(size) -> str:
        if size.needed is None:
            return f"{size.made / MM:.1f} mm"
        return f"{size.needed / MM:.2f} → {size.made / MM:.1f} mm"

    def tables(self) -> list[dict[str, str]]:
        """Rows for the side panel; ``rowView`` says in which views a row is shown."""
        rows: list[dict[str, str]] = []
        h = self.hardware
        v, i, loads = h.vehicle, h.inputs, h.loads
        peak = int(np.argmax(np.abs(loads.moment)))

        def add(view: str, title: str, items: list[tuple[str, str, str]]) -> None:
            for k, (label, text, why) in enumerate(items):
                rows.append({"rowView": view, "rowTitle": title if k == 0 else "", "rowLabel": label,
                             "rowText": text, "rowWhy": why})

        add("body burn", "Vehicle", [
            ("Length", f"{self.solids.length:.2f} m", ""),
            ("Diameter", f"{v.reference_diameter / MM:.0f} mm", ""),
            ("Mass at liftoff", f"{mass_properties(v, 0.0).mass:.4g} kg", ""),
            ("Propellant", f"{v.motor.propellant_mass:.4g} kg", "")])
        add("body", "Parts: needed → made", [
            (s.label, self.size_text(s), s.rule) for s in h.sizes if not s.part.startswith("fins")])
        add("body", "Fins: needed → stated", [
            (f.label, f"{f.needed / MM:.2f} → {f.made / MM:.1f} mm", f.note) for f in h.fins])
        add("body", "Mass", [
            ("Skin", f"{h.skin_mass:.3g} kg", "without joints, frames and cut-outs"),
            *([("Tank ends", f"{h.ends_mass:.3g} kg", "")] if h.tanks else [])])
        add("loads", "Flight condition", [
            ("Speed", f"Mach {i.mach:g} at {i.altitude / 1e3:.3g} km", ""),
            ("Dynamic pressure", f"{h.dynamic_pressure / 1e3:.1f} kPa", ""),
            ("Angle of attack", f"{i.angle_of_attack / DEGREE:.3g}°", ""),
            ("Thrust", newtons(h.thrust), ""),
            ("Drag", newtons(h.drag), "taken to act at the nose, which is on the safe side")])
        add("loads", "Loads", [
            ("Side force of the air", newtons(loads.normal_force), ""),
            ("Sideways acceleration", f"{loads.side_acceleration:.3g} m/s²", ""),
            ("Turning acceleration", f"{loads.turn_acceleration:.3g} rad/s²",
             "nose up: unstable" if loads.turn_acceleration > 0.0 else "nose down: the fins turn it back"),
            ("Largest bending moment", newtons(abs(loads.moment[peak]), per=" m"), f"at {loads.x[peak]:.2f} m"),
            ("Largest compression", newtons(loads.compression.max()), "at the aft end"),
            ("Moment left at the aft end", f"{loads.closure:.0e}", "of the largest; zero is exact balance")])
        return rows

    def scales(self) -> dict[str, dict[str, Any]]:
        return {"loads": colour_scale("Share of the allowed load", "%", 0.0, 100.0, USE)}

    def curves(self) -> dict[str, Any]:
        """Bending moment and compression along the body, against metres from the nose tip."""
        s = self.hardware.loads
        line = lambda y: [{"x": float(a), "y": float(b)} for a, b in zip(s.x, y)]       # noqa: E731
        out = {}
        for key, name, values, per in (("moment", "Bending moment", np.abs(s.moment), " m"),
                                       ("compression", "Compression", s.compression, "")):
            kilo = values.max() >= 999.5
            out[key] = line(values / (1e3 if kilo else 1.0))
            out[key + "Label"] = f"{name}, {'kN' if kilo else 'N'}{per}"
        return out

    def places(self) -> dict[str, float]:
        """Where the camera looks, in scene units."""
        s, h = self.solids, self.hardware
        lifts = [s.lift(n) for n in s.names]
        out = {"top": 1000.0, "bottom": 0.0, "wide": s.widest, "radius": s.widest,
               "apartLow": -90.0 if self.engine else 0.0, "apartHigh": 1000.0 + max(lifts),
               "engineScale": 1.0, "engineLift": 0.0, "engineTop": 0.0,
               "body": s.radius(h.vehicle.nose.length)}
        if self.engine is not None:
            e = self.engine.places()
            k = s.scale / self.engine.solids.scale
            out |= {"engineScale": k, "engineLift": -e["bottom"] * k, "engineTop": (e["top"] - e["bottom"]) * k}
        if h.tanks:
            out |= {"tankTop": float(s.y(h.tanks[0].front - h.tanks[0].dome)),
                    "tankMiddle": float(s.y(0.5 * (h.tanks[0].aft + h.tanks[1].front)))}
        return {name: float(value) for name, value in out.items()}

    # -- the burn -------------------------------------------------------------------------

    @property
    def burn(self) -> float:
        return float(burn_time(self.hardware.vehicle.motor))

    def at_time(self, time: float) -> dict[str, float]:
        """Mass, centre of gravity and margin with the liquids where they are."""
        h, v = self.hardware, self.hardware.vehicle
        share = h.share_left(time)
        whole = mass_properties(v, time)
        left = share * v.motor.propellant_mass
        moment = whole.mass * whole.x_cg
        if h.tanks:
            moment += sum(share * t.liquid * t.centre(share) for t in h.tanks) - left * v.motor.propellant_x_cg
        x_cg = moment / whole.mass
        return {"share": float(share), "mass": float(whole.mass), "cg": float(x_cg),
                "margin": float((self.x_cp - x_cg) / v.reference_diameter)}

    @cached_property
    def x_cp(self) -> float:
        parts = aero_components(self.hardware.vehicle, self.hardware.inputs.mach)
        total = sum(c.cn_alpha for c in parts)
        return sum(c.cn_alpha * c.x_cp for c in parts) / total

    def pins(self) -> list[dict[str, Any]]:
        """Labels that stay on the vehicle."""
        s, out = self.solids, []

        def pin(view: str, x: float, y: float, text: str, dx: float, dy: float) -> None:
            out.append({"pinView": view, "pinX": float(x), "pinY": float(y), "pinText": text, "pinDx": dx, "pinDy": dy})

        largest = max((abs(f) for _n, _x, f in self.air), default=0.0)
        for name, x, force in self.air:
            if largest and abs(force) > 0.01 * largest:
                long = 150.0 * force / largest
                pin("loads", -math.copysign(s.radius(x) + abs(long), force), float(s.y(x)),
                    f"{name}  {newtons(force, 2)}", -26.0, -30.0)
        return out

    # -- readings ---------------------------------------------------------------------

    def read_loads(self, y: float) -> tuple[float, str]:
        """(metres from the nose tip, words) at a height of the scene."""
        x = self.solids.length - y / self.solids.scale
        if not 0.0 <= x <= self.solids.length:
            return -1.0, ""
        s = self.hardware.stations
        n, _v, m = self.hardware.loads.at(x)
        i = int(np.argmin(np.abs(s["x"] - x)))
        words = f"{x:.2f} m from the nose\ncompression {newtons(n)}, bending {newtons(abs(m), per=' m')}"
        if s["valid"][i]:
            words += (f"\n{s['stress'][i] / MPA:.0f} MPa in the {s['wall'][i] / MM:.1f} mm wall, "
                      f"{100.0 * s['used'][i]:.0f} % of what is allowed")
        return float(x), words


def build_vehicle(vehicle: Vehicle, inputs: VehicleHardwareInputs, *, liquid: bool,
                  engine: engines.EngineModel | None = None, engine_note: str = "") -> VehicleModel:
    """The solid vehicle. :class:`HardwareError` says why there is none."""
    hardware = size_vehicle_hardware(vehicle, inputs, liquid=liquid)
    solids = VehicleSolids(hardware)
    if engine is not None:
        e = engine.places()
        long, wide = (e["top"] - e["bottom"]) / engine.solids.scale, e["wide"] / engine.solids.scale
        behind = hardware.tanks[-1].aft + hardware.tanks[-1].dome if hardware.tanks else hardware.grain[1]
        room = solids.length - behind
        inside = solids.radius(solids.length) / solids.scale - hardware.zones[-1].made
        if long > room or wide > inside:
            engine_note = (f"The engine is {long:.2f} m long and reaches {wide / MM:.0f} mm from its axis. The body "
                           f"leaves {room:.2f} m and {inside / MM:.0f} mm, so it does not fit and is not drawn.")
            engine = None
        else:
            engine_note = (f"The engine is {long:.2f} m long; {(room - long) / MM:.0f} mm are left between it and "
                           "the tank. Its exit is placed at the body's end.")
    return VehicleModel(hardware, solids, engine, engine_note)


def with_field(inputs: VehicleHardwareInputs, key: str, value: float | None) -> VehicleHardwareInputs:
    """``value`` in the page's unit."""
    per = {f[0]: f[4] for f in FIELD_DISPLAY}[key]
    return replace(inputs, **{key: None if value is None else value * per})
