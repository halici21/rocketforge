"""HW-3: the propulsion system's tanks as solid hardware, their expulsion and their stress. Qt-free.

``build_tanks`` sizes two tanks (:mod:`rocketforge.engine.tank_hardware`) and gives a :class:`TankModel`:
the shapes the 3D view draws, the tables beside it and the readings under the pointer. The example's
tanks feed the 20 kN engine that Engine Hardware ships.

Design record: ``docs/engineering/design/HW3_TANK_HARDWARE.md``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from typing import Any, Final

import numpy as np

from rocketforge.application.visualization.scales import USE, colour_scale
from rocketforge.application.visualization.solids import MeshData
from rocketforge.application.visualization.tank_solids import TankSolids
from rocketforge.engine.tank_hardware import (
    G0,
    GasDuty,
    SizedTank,
    TankDuty,
    TankHardware,
    TankHardwareInputs,
    size_tank_hardware,
)
from rocketforge.engineering.propulsion_system import pressurization as gas
from rocketforge.engineering.propulsion_system import tank_geometry as geometry

from . import engine_hardware_service as engines

__all__ = ["EXAMPLE_INPUTS", "FIELD_DISPLAY", "TankModel", "build_tanks", "example_duties", "with_field"]

MPA, GPA, MM, BAR = 1.0e6, 1.0e9, 1.0e-3, 1.0e5
#: input field -> (group, page label, display unit, SI per display unit, step). Page order.
FIELD_DISPLAY: Final = (
    ("overpressure", "Loads", "Highest over stated pressure", "", 1.0, 0.05),
    ("acceleration", "Loads", "Largest acceleration", "g", G0, 0.5),
    ("safety_factor", "Tanks", "Safety factor", "", 1.0, 0.1),
    ("strength", "Tanks", "Strength", "MPa", MPA, 10.0),
    ("weld_efficiency", "Tanks", "Weld efficiency", "%", 0.01, 5.0),
    ("modulus", "Tanks", "Elastic modulus", "GPa", GPA, 1.0),
    ("poisson", "Tanks", "Poisson's ratio", "", 1.0, 0.01),
    ("density", "Tanks", "Density", "kg/m³", 1.0, 50.0),
    ("least_wall", "Tanks", "Least wall", "mm", MM, 0.1),
    ("bottle_factor", "Gas bottles", "Safety factor", "", 1.0, 0.1),
    ("bottle_strength", "Gas bottles", "Strength", "MPa", MPA, 10.0),
    ("bottle_density", "Gas bottles", "Density", "kg/m³", 1.0, 50.0),
    ("liquid_velocity", "Lines", "Liquid velocity", "m/s", 1.0, 0.5),
    ("gas_velocity", "Lines", "Gas velocity", "m/s", 1.0, 5.0),
)
#: What the example states. Illustrative values, not a material specification.
EXAMPLE_INPUTS: Final = TankHardwareInputs(
    overpressure=1.1, acceleration=4.0 * G0, safety_factor=1.5, strength=240.0 * MPA, weld_efficiency=0.9,
    modulus=69.0 * GPA, poisson=0.33, density=2700.0, least_wall=0.8 * MM, bottle_factor=2.0,
    bottle_strength=830.0 * MPA, bottle_density=4430.0, liquid_velocity=4.0, gas_velocity=30.0)
WORDS: Final = {"oxidiser": "Oxidiser", "fuel": "Fuel"}
PIECES: Final = {"outlet": "outlet line", "lower": "tank, lower end", "barrel": "tank, barrel", "upper": "tank, upper end",
                 "gas": "gas line behind the regulator", "feed": "gas line ahead of it", "bottle": "gas bottle"}


def plain(value: float, figures: int = 4) -> str:
    """At least ``figures`` figures, never as a power of ten."""
    if value <= 0.0:
        return f"{value:.0f}"
    return f"{value:,.{max(0, figures - 1 - math.floor(math.log10(value)))}f}"


def litres(value: float, figures: int = 4) -> str:
    """A volume in L, and in m³ from ten on."""
    return f"{plain(value, figures)} m³" if value >= 10.0 else f"{plain(1e3 * value, figures)} L"


@lru_cache(maxsize=1)
def example_duties() -> tuple[TankDuty, TankDuty]:
    """Tanks for the shipped 20 kN engine. The flows and the burn time are the engine record's; the
    volumes, the gas and the bottles come from the relations of the Propulsion System pages."""
    record = engines.example_record()
    row = {r.key: r.value for r in record.rows if r.key.endswith(("mass_flow", "burn_time"))}
    find = lambda end: next(v for k, v in row.items() if k.endswith(end))                # noqa: E731
    out = []
    for key, name, density in (("oxidiser", "LOX", 1141.0), ("fuel", "LCH4", 422.0)):
        flow = find(f"{key}_mass_flow")
        usable = flow * find("burn_time")
        volumes = geometry.tank_volumes(1.015 * usable, density, ullage_fraction=0.05).value
        g = geometry.solve_tank_geometry(volumes.tank_volume, geometry.TankShape.CYLINDER_ELLIPSOIDAL,
                                         geometry.SizingMode.STATED_DIAMETER, diameter=0.55, dome_ratio=0.7).value
        expelled = usable / density
        helium = 2077.1
        b = gas.regulated_stored_gas(3.0 * BAR, expelled, 220.0, 300.0 * BAR, 290.0, 20.0 * BAR, helium, 1.3).value
        out.append(TankDuty(
            key, name, density, g.radius, g.barrel_length, g.dome_height, g.volume, volumes.liquid_volume, expelled, flow,
            GasDuty("helium", helium, 1.3, 3.0 * BAR, 220.0, b.bottle_volume, b.bottle_initial_pressure,
                    b.bottle_initial_temperature, b.bottle_final_pressure)))
    return out[0], out[1]


@dataclass
class TankModel:
    """Two sized tanks, ready to be drawn. Shapes are built when they are first asked for."""

    hardware: TankHardware
    solids: TankSolids
    title: str

    # -- shapes -----------------------------------------------------------------

    def shape(self, key: str) -> MeshData | None:
        """``part:<name>:<how>``."""
        _kind, name, how = key.split(":")
        return self.solids.part(name).shape(how) if name in self.solids.names else None

    def moving(self, key: str, share: float) -> MeshData | None:
        """``stress``, or ``<tank>:<how>`` for its liquid, with ``share`` of the expulsion done."""
        if key == "stress":
            return self.solids.stress(share)
        name, how = key.split(":")
        return self.solids.liquid(name, share).shape(how)

    # -- words and numbers ----------------------------------------------------------

    @staticmethod
    def size_text(size) -> str:
        return f"{size.needed / MM:.2f} → {size.made / MM:.1f} mm"

    def _sizes(self, name: str) -> list:
        key, piece = name.split(".")
        return [s for s in self.hardware.sizes if s.part == (f"{key}.lower" if piece == "upper" else name)]

    def parts(self) -> list[dict[str, Any]]:
        out = []
        for name in self.solids.names:
            key, piece = name.split(".")
            t = self.solids.tank(key)
            d, b = t.duty, t.bottle
            words = [f"{s.label}: {self.size_text(s)}" for s in self._sizes(name)]
            if piece == "barrel":
                words.append(f"{2.0 * d.radius:.3f} m inside, {d.barrel:.2f} m long")
            elif piece in ("lower", "upper"):
                words.append(f"{2.0 * d.radius:.3f} m inside, {d.end / MM:.0f} mm high")
            elif piece == "bottle":
                words.append(f"{litres(d.gas.volume, 2)} of {d.gas.name or 'gas'} at {d.gas.bottle_pressure / BAR:.0f} bar, "
                             f"{2.0 * b.inside / MM:.0f} mm inside")
                words.append(f"{plain(b.mass, 3)} kg empty")
            out.append({"partKey": name, "partName": f"{WORDS[key]} {PIECES[piece]}", "partLift": self.solids.lift(name),
                        "partTone": {"lower": f"{key}Tank", "upper": f"{key}Tank", "barrel": f"{key}Tank",
                                     "bottle": "bolt"}.get(piece, "steel"), "partText": "\n".join(words)})
        return out

    def tables(self) -> list[dict[str, str]]:
        """Rows for the side panel; ``rowView`` says in which views a row is shown."""
        rows: list[dict[str, str]] = []

        def add(view: str, title: str, items: list[tuple[str, str, str]]) -> None:
            for k, (label, text, why) in enumerate(items):
                rows.append({"rowView": view, "rowTitle": title if k == 0 else "", "rowLabel": label,
                             "rowText": text, "rowWhy": why})

        for t in self.hardware.tanks:
            d = t.duty
            add("parts", f"{WORDS[d.key]} tank" + (f", {d.propellant}" if d.propellant else ""), [
                ("Inside volume", litres(d.volume), ""),
                ("Liquid at the start", f"{plain(d.liquid * d.density)} kg", ""),
                ("Inside", f"{2.0 * d.radius:.3f} × {d.height:.2f} m", ""),
                ("Pressure", f"{d.gas.pressure / BAR:.3g} bar",
                 "held by a gas bottle" if d.gas.bottled else "at the start; it falls as the gas expands")])
            add("parts", f"{WORDS[d.key]}: needed → made", [
                (s.label, self.size_text(s), s.rule) for s in self.hardware.sizes if s.part.startswith(d.key + ".")])
        add("parts", "Mass", [row for t in self.hardware.tanks for row in self._masses(t)])
        add("stress", "Design", [
            ("Allowed stress, tanks", f"{self.hardware.allowed / MPA:.0f} MPa", "strength × weld efficiency / safety factor"),
            *([("Allowed stress, bottles", f"{self.hardware.bottle_allowed / MPA:.0f} MPa", "")]
              if any(t.bottle for t in self.hardware.tanks) else [])])
        add("stress", "Crushed by outside pressure", [
            (f"{WORDS[t.duty.key]} tank", f"{t.crushed_at / BAR:.2g} bar",
             "above the inside" if t.crushed_at > 1.01325 * BAR else "above the inside: no vacuum in it on the ground")
            for t in self.hardware.tanks])
        return rows

    @staticmethod
    def _masses(t: SizedTank) -> list[tuple[str, str, str]]:
        word, d = WORDS[t.duty.key], t.duty
        rows = [(f"{word} tank", f"{plain(t.shell_mass, 3)} kg", "walls only")]
        if t.bottle:
            rows.append((f"{word} gas bottle", f"{plain(t.bottle.mass, 3)} kg", f"and {plain(d.gas.loaded, 3)} kg of gas in it"))
        rows.append((f"{word} total over liquid", f"{100.0 * t.dry_mass / (d.liquid * d.density):.1f} %", ""))
        return rows

    def scales(self) -> dict[str, dict[str, Any]]:
        return {"stress": colour_scale("Share of the allowed stress", "%", 0.0, 100.0, USE)}

    def now(self, share: float) -> list[dict[str, str]]:
        """The two tanks with ``share`` of the expulsion done, as rows."""
        rows = []
        for t in self.hardware.tanks:
            d, s = t.duty, t.duty.gas_state(share)
            items = [("Liquid left", f"{d.liquid_left(share) * d.density:,.1f} kg"),
                     ("Tank pressure", f"{s['tank'] / BAR:.2f} bar"),
                     ("Gas in the tank", litres(d.volume - d.liquid_left(share), 3))]
            if d.gas.bottled:
                items += [("Bottle pressure", f"{s['bottle'] / BAR:.0f} bar"), ("Bottle temperature", f"{s['bottle_gas']:.0f} K"),
                          ("Gas left in the bottle", f"{s['left']:,.2f} kg")]
            rows += [{"rowView": "expulsion", "rowTitle": f"{WORDS[d.key]} tank" if k == 0 else "", "rowLabel": label,
                      "rowText": text, "rowWhy": ""} for k, (label, text) in enumerate(items)]
        return rows

    @cached_property
    def _curves(self) -> dict[str, Any]:
        share = np.linspace(0.0, 1.0, 41)
        out: dict[str, Any] = {}
        for name in ("tank", "bottle"):
            out[name] = [{"key": t.duty.key, "label": WORDS[t.duty.key],
                          "points": [{"x": float(100.0 * s), "y": float(t.duty.gas_state(s)[name] / BAR)} for s in share]}
                         for t in self.hardware.tanks if name == "tank" or t.duty.gas.bottled]
        return out

    def curves(self) -> dict[str, Any]:
        """Pressures against the expelled share, in per cent and bar."""
        return self._curves

    def places(self) -> dict[str, float]:
        """Where the camera looks, in scene units."""
        s = self.solids
        lifts = [s.lift(n) for n in s.names]
        tops = [float(s.y(t.duty.key, t.duty.height + t.end_wall)) for t in self.hardware.tanks]
        out = {"top": 1000.0, "bottom": 0.0, "wide": 2.0 * s.half_width, "tankTop": max(tops),
               "apartLow": min(lifts), "apartHigh": 1000.0 + max(lifts)}
        for t in self.hardware.tanks:
            out[t.duty.key + "X"] = s.x[t.duty.key]
        if any(t.bottle for t in self.hardware.tanks):
            out["bottles"] = min(s.at[t.duty.key]["feed"] * s.scale for t in self.hardware.tanks if t.bottle)
        return {name: float(value) for name, value in out.items()}

    def pins(self) -> list[dict[str, Any]]:
        """Labels that stay on the tanks."""
        s, out = self.solids, []
        for t, side in zip(self.hardware.tanks, (-1.0, 1.0)):
            key = t.duty.key
            if t.bottle:
                at = s.at[key]
                out += [{"pinView": view, "pinX": float(s.x[key]), "pinY": float(0.5 * (at["regulator"] + at["feed"]) * s.scale),
                         "pinText": "Regulator: not sized", "pinDx": side * 60.0, "pinDy": -8.0} for view in ("parts", "expulsion")]
        return out

    # -- readings ---------------------------------------------------------------------

    def read_stress(self, x: float, y: float, share: float) -> str:
        """Words for a point of the coloured walls."""
        s = self.solids
        t = min(self.hardware.tanks, key=lambda tank: abs(s.x[tank.duty.key] - x))
        d, at = t.duty, s.at[t.duty.key]
        height = y / s.scale - at["low"]
        if t.bottle and y / s.scale > at["feed"]:
            used = self.hardware.bottle_used(t, share)
            return (f"{WORDS[d.key]} gas bottle\n{d.gas_state(share)['bottle'] / BAR:.0f} bar inside\n"
                    f"{used * self.hardware.bottle_allowed / MPA:.0f} MPa, {100.0 * used:.0f} % of what is allowed")
        height = min(max(height, 0.0), d.height)
        used = float(self.hardware.used(t, share, height))
        pressure = float(self.hardware.pressure_at(t, share, height))
        return (f"{WORDS[d.key]} tank, {height:.2f} m above its lowest point\n{pressure / BAR:.2f} bar at the highest pressure\n"
                f"{used * self.hardware.allowed / MPA:.0f} MPa, {100.0 * used:.0f} % of what is allowed")


def build_tanks(duties: tuple[TankDuty, TankDuty], inputs: TankHardwareInputs, title: str) -> TankModel:
    """The solid tanks. :class:`HardwareError` says why there are none."""
    hardware = size_tank_hardware(duties, inputs)
    return TankModel(hardware, TankSolids(hardware), title)


def with_field(inputs: TankHardwareInputs, key: str, value: float | None) -> TankHardwareInputs:
    """``value`` in the page's unit."""
    per = {f[0]: f[4] for f in FIELD_DISPLAY}[key]
    return replace(inputs, **{key: None if value is None else value * per})
