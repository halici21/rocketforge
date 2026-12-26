"""HW-1: a recorded engine concept as solid hardware, coolant and gas. Qt-free.

``build_engine`` reads one :class:`ConceptRecord`, sizes the parts around its hot-gas wall
(:mod:`rocketforge.engine.hardware`) and gives an :class:`EngineModel`: the shapes the 3D view
draws, the tables beside it and the readings under the pointer. Nothing here changes a record.

Design record: ``docs/engineering/design/HW1_ENGINE_HARDWARE.md``.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any, Final

import numpy as np

from rocketforge.application.visualization.engine_solids import (
    PARTS,
    ChannelLine,
    EngineSolids,
    Wall,
)
from rocketforge.application.visualization.solids import MeshData
from rocketforge.engine.concept import ConceptRecord
from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.engine.hardware import (
    HardwareError,
    HardwareInputs,
    HardwareSpec,
    size_hardware,
)
from rocketforge.engine.injector import Branch
from rocketforge.engineering.nozzle_contour import DivergingWall, FlowError
from rocketforge.engineering.nozzle_contour.field import GasField, nozzle_field
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio, pressure_ratio

from .engine_scene_service import Section, section_of

__all__ = ["EXAMPLE_INPUTS", "FIELD_DISPLAY", "GAS_SCALES", "EngineModel", "build_engine",
           "example_record"]

MPA, MM, BAR = 1.0e6, 1.0e-3, 1.0e5
R_UNIVERSAL: Final = 8.31446261815324
#: input field -> (page label, display unit, SI per display unit, step). Page order.
FIELD_DISPLAY: Final = (
    ("safety_factor", "Safety factor", "", 1.0, 0.1),
    ("jacket_strength", "Jacket strength", "MPa", MPA, 10.0),
    ("body_strength", "Injector and flange strength", "MPa", MPA, 10.0),
    ("least_wall", "Least wall", "mm", MM, 0.5),
    ("elements", "Injector elements", "", 1.0, 1.0),
    ("post_wall", "Post wall", "mm", MM, 0.1),
    ("feed_holes", "Feed holes", "", 1.0, 2.0),
    ("liquid_velocity", "Line velocity", "m/s", 1.0, 1.0),
    ("cavity_velocity", "Cavity velocity", "m/s", 1.0, 5.0),
    ("bolt_diameter", "Bolt size", "mm", MM, 2.0),
    ("bolt_proof", "Bolt proof stress", "MPa", MPA, 10.0),
    ("bolt_preload", "Preload, of proof", "%", 0.01, 5.0),
    ("separation_factor", "Joint factor", "", 1.0, 0.1),
)
#: What the example engine states. Illustrative values, not a material specification.
EXAMPLE_INPUTS: Final = HardwareInputs(
    safety_factor=1.5, jacket_strength=400.0 * MPA, body_strength=250.0 * MPA, least_wall=2.0 * MM,
    elements=37.0, post_wall=0.6 * MM, feed_holes=24.0, liquid_velocity=8.0, cavity_velocity=60.0,
    bolt_diameter=8.0 * MM, bolt_proof=580.0 * MPA, bolt_preload=0.65, separation_factor=2.0)
EXAMPLE_FILE: Final = Path(__file__).resolve().parents[2] / "data" / "engines" / "example_lox_methane_20kn.json"

SPEED = ((24, 32, 92), (40, 98, 200), (38, 170, 205), (110, 214, 130), (240, 220, 70), (246, 140, 40),
         (205, 40, 30))
HEAT = ((30, 12, 60), (110, 24, 108), (188, 55, 84), (240, 110, 32), (252, 180, 30), (252, 250, 170))
COLD = ((34, 70, 200), (40, 150, 225), (60, 200, 170), (200, 215, 80), (248, 150, 50))
#: gas quantity -> (label, unit, SI per unit, colour stops)
GAS_SCALES: Final = {"speed": ("Flow speed", "m/s", 1.0, SPEED), "temperature": ("Gas temperature", "K", 1.0, HEAT),
                     "mach": ("Mach number", "", 1.0, SPEED), "pressure": ("Gas pressure", "bar", BAR, COLD)}
#: The jet is drawn this many throat radii behind the exit, or half its nozzle's length.
JET_LENGTH: Final = 9.0
#: Cells from the axis to the edge. 60 moves the first shock by less than 1 % (section 5).
GAS_CELLS: Final = 30
#: Look of a part; the page has a metal for each word. A part without one is steel.
TONES: Final = {"liner": "copper", "seals": "seal", "bolts": "bolt", "posts": "brass"}
#: The colour of a liquid whose temperature is not worked out.
_STILL = np.array([(70, 150, 235), (70, 150, 235)])


@lru_cache(maxsize=1)
def example_record() -> ConceptRecord:
    """The shipped example: ``examples/engine_hardware_example.py`` recorded it."""
    return ConceptRecord.from_json(EXAMPLE_FILE.read_text(encoding="utf-8"))


def _paint(value: np.ndarray, low: float, high: float, stops: Any, alpha: float = 1.0) -> np.ndarray:
    """Linear-light RGBA on a scale."""
    s = np.asarray(stops, float) / 255.0
    f = np.clip((np.asarray(value, float) - low) / max(high - low, 1.0e-12), 0.0, 1.0) * (len(s) - 1)
    i = np.minimum(f.astype(int), len(s) - 2)
    c = s[i] + (s[i + 1] - s[i]) * (f - i)[..., None]
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return np.concatenate([c, np.full(c.shape[:-1] + (1,), alpha)], -1)


def _nice(value: float, up: bool) -> float:
    """A round number at or beyond ``value``."""
    if value == 0.0:
        return 0.0
    step = 10.0 ** math.floor(math.log10(abs(value))) / 2.0
    return (math.ceil if up else math.floor)(value / step + (-1e-9 if up else 1e-9)) * step


def _scale(label: str, unit: str, low: float, high: float, stops: Any) -> dict[str, Any]:
    return {"label": label, "unit": unit, "low": low, "high": high,
            "stops": ["#%02x%02x%02x" % tuple(s) for s in stops]}


# =============================================================================
# reading the record
# =============================================================================

def _wall(record: ConceptRecord) -> tuple[Wall, Section, DivergingWall | None]:
    section = section_of(record)
    if section is None:
        raise HardwareError("The recorded concept has no complete chamber geometry (LIQ-5).")
    if section.nozzle is None:
        raise HardwareError("The recorded concept has no nozzle length. State the nozzle shape and its "
                            "length on the Engine Concept page (LIQ-11).")
    if section.dashed:
        raise HardwareError("The recorded bell has a length but no wall. State the throat radii and the "
                            "wall angles on the Engine Concept page (LIQ-14).")
    points = [*section.chamber_wall(), *section.nozzle_wall(section.nozzle, section.exit)]
    x, r = (np.array(q) for q in zip(*points))
    keep = np.concatenate([[True], np.diff(x) > 1.0e-9])
    end = section.nozzle if section.cooled_length is None else section.cooled_length
    if not record.profile:
        end = section.nozzle
    return Wall(x[keep], r[keep], float(min(end, section.nozzle)), -section.face_to_throat), section, section.behind


def _density(record: ConceptRecord) -> Callable[[float, float], float] | None:
    """rho(T, p) of the coolant, when a fluid model or a stated density gives it."""
    from .engine_channel_service import _coolant

    name = record.row("cooling.coolant")
    propellant = "" if name is None or not name.known else (name.text or "").split(" ")[0]
    fluid, _why, _model = _coolant(record.inputs.cooling, record.inputs.channel, propellant)
    return None if fluid is None else lambda t, p: fluid.state(t, p).density


def _value(record: ConceptRecord, row_id: str) -> float:
    row = record.row(row_id)
    if row is None or row.value is None:
        raise HardwareError(f"The recorded concept has no {row_id}.")
    return row.value


def _channel(record: ConceptRecord, wall: Wall, section: Section,
             density: Callable[[float, float], float] | None) -> ChannelLine | None:
    if not record.profile:
        return None
    c = record.inputs.channel
    assert c.route is not None
    throat, chamber, end = (0.5 * d for d in (section.throat, section.chamber,
                                              section.cooled_diameter or section.throat))
    last = c.end_depth if c.end_depth is not None else c.throat_depth

    def depth(x: np.ndarray, r: np.ndarray) -> np.ndarray:
        """Linear in the wall's radius, as LIQ-15 lays it."""
        ahead = np.interp(r, [throat, chamber], [c.throat_depth, c.chamber_depth])
        behind = np.interp(r, [throat, max(end, throat * (1 + 1e-9))], [c.throat_depth, last])
        return np.where(np.asarray(x) <= 0.0, ahead, behind)

    main = [p for p in record.profile if p.passage == record.profile[-1].passage]
    order = np.argsort([p.x for p in main], kind="stable")
    x = np.array([main[i].x for i in order])
    keep = np.concatenate([[True], np.diff(x) > 0.0])
    column = lambda name: np.array([getattr(main[i], name) for i in order])[keep]   # noqa: E731
    x = x[keep]
    split = None
    if c.route is ChannelRoute.PASS_AND_A_HALF and section.behind is not None:
        split = float(section.behind.position(c.inlet_area_ratio))
    speed = None
    if density is not None:
        r = np.interp(x, wall.x, wall.r)
        around = np.where(x > (np.inf if split is None else split), 2 * int(c.channels), int(c.channels))
        width = 2.0 * math.pi * (r + c.wall_thickness) / around - c.rib
        ways = int(c.channels) // (2 if c.route is ChannelRoute.TWO_PASS else 1)
        rho = np.array([density(t, p) for t, p in zip(column("coolant_temperature"), column("pressure"))])
        speed = _value(record, "cooling.coolant_flow") / (rho * width * depth(x, r) * ways)
    return ChannelLine(int(c.channels), c.rib, c.wall_thickness, depth, c.route, split,
                       float(record.profile[0].x), x, column("gas_wall"), column("coolant_temperature"),
                       speed)


# =============================================================================
# the gas
# =============================================================================

@dataclass(frozen=True, slots=True)
class Gas:
    """The gas on the section plane, SI, from the injector to the end of the jet."""

    x: np.ndarray
    edge: np.ndarray
    speed: np.ndarray
    temperature: np.ndarray
    pressure: np.ndarray
    mach: np.ndarray
    angle: np.ndarray
    exit: float
    shock: float | None
    note: str


def _gas(record: ConceptRecord, wall: Wall, behind: DivergingWall | None) -> Gas:
    total, stagnation = _value(record, "requirement.chamber_pressure"), _value(record, "requirement.chamber_temperature")
    exit_mach, exit_temperature = _value(record, "chamber.exit_mach"), _value(record, "chamber.exit_temperature")
    # the record's own isentropic expansion: T0/T = 1 + (gamma - 1)/2 M^2 at its exit
    gamma = 1.0 + 2.0 * (stagnation / exit_temperature - 1.0) / exit_mach ** 2
    gas = PerfectGas(gamma)
    sound = math.sqrt(gamma * R_UNIVERSAL / _value(record, "requirement.molar_mass") * stagnation)
    throat = float(np.interp(0.0, wall.x, wall.r))
    length = float(wall.x[-1]) / throat
    if behind is not None:
        radius = lambda x: behind.radius(min(x * throat, behind.length)) / throat   # noqa: E731
        slope = lambda x: behind.slope(min(x * throat, behind.length))              # noqa: E731
    else:
        rise = (float(wall.r[-1]) / throat - 1.0) / length
        radius, slope = (lambda x: 1.0 + rise * x), (lambda _x: rise)
    ambient = _value(record, "requirement.design_ambient_pressure") / total
    note = ("Ahead of the throat: one-dimensional. Nozzle and jet: two-dimensional, without friction, "
            "mixing or reactions.")
    try:
        field = nozzle_field(gas, radius, slope, length, ambient=ambient if ambient > 0.0 else None,
                             jet_length=max(JET_LENGTH, 0.5 * length), cells=GAS_CELLS)
        if field.stopped:
            note += " The jet ends where its shocks make the gas subsonic; this method stops there."
    except FlowError as error:
        raise HardwareError(f"The two-dimensional nozzle flow has no solution here: {error}.") from error
    ahead = np.unique(np.concatenate([np.linspace(wall.face, 0.0, 40), wall.x[wall.x < 0.0]]))[:-1]
    edge = np.interp(ahead, wall.x, wall.r)
    mach = np.array([mach_from_area_ratio(max((r / throat) ** 2, 1.0), gas, FlowBranch.SUBSONIC).value
                     for r in edge])
    cool = 1.0 / (1.0 + 0.5 * (gamma - 1.0) * mach ** 2)
    cells = field.mach.shape[1]
    wide = lambda q: np.repeat(np.asarray(q, float)[:, None], cells, 1)             # noqa: E731
    heights = (np.arange(cells) + 0.5) / cells
    lean = np.arctan(np.gradient(edge, ahead)[:, None] * heights)
    shock = field.shock_station()
    return Gas(np.concatenate([ahead, field.x * throat]), np.concatenate([edge, field.edge * throat]),
               np.vstack([wide(mach * np.sqrt(cool)), field.speed]) * sound,
               np.vstack([wide(cool), field.temperature]) * stagnation,
               np.vstack([wide(pressure_ratio(mach, gas)), field.pressure]) * total,
               np.vstack([wide(mach), field.mach]), np.vstack([lean, field.angle]),
               float(field.x[field.exit_station]) * throat,
               None if shock is None else float(field.x[shock]) * throat, note)


# =============================================================================
# the model
# =============================================================================

@dataclass
class EngineModel:
    """One engine, ready to be drawn. Shapes are built when they are first asked for."""

    record: ConceptRecord
    inputs: HardwareInputs
    spec: HardwareSpec
    solids: EngineSolids
    wall: Wall
    channel: ChannelLine | None
    behind: DivergingWall | None
    gas_refusal: str = ""            # why there is no gas field, once it was tried

    # -- shapes -----------------------------------------------------------------

    def shape(self, key: str) -> MeshData | None:
        """``part:<name>:<whole|half|cap|edges|half_edges>``, ``fluid:<name>`` or ``gas:<name>``."""
        kind, name, *rest = key.split(":")
        if kind == "part":
            if name not in self.solids.names:
                return None
            solid, how = self.solids.part(name), rest[0]
            return {"whole": lambda: solid.mesh(), "half": lambda: solid.mesh(True),
                    "cap": solid.cap, "edges": lambda: solid.lines(),
                    "half_edges": lambda: solid.lines(True)}[how]()
        return (self.fluids if kind == "fluid" else self.gas_shapes).get(name)

    @cached_property
    def fluids(self) -> dict[str, MeshData | None]:
        low, high = self.coolant_range
        return self.solids.fluids(lambda t: _paint(t, low, high, COLD if self.channel else _STILL),
                                  _paint(np.array(0.5), 0.0, 1.0, _STILL))

    @cached_property
    def gas(self) -> Gas:
        return _gas(self.record, self.wall, self.behind)

    @property
    def has_gas(self) -> bool:
        return "gas_shapes" in self.__dict__

    def places(self) -> dict[str, float]:
        """Where the camera looks, in scene units."""
        s = self.solids
        places = {"top": s.top, "bottom": s.y_exit, "face": s.y_face, "injector": s.y_dome,
                "throat": float(self.wall.r.min()) * s.scale, "wide": max(s.reach, s.exit_radius),
                "rim": self.spec.rim_radius * s.scale, "exit": s.exit_radius,
                "millimetre": s.scale / 1000.0,
                # taken apart, the engine reaches this far
                "apartLow": s.y_exit + min(PARTS[key][1] for key in s.names),
                "apartHigh": s.top + PARTS["dome_line"][1]}
        return {name: float(place) for name, place in places.items()}

    def gas_range(self, quantity: str) -> tuple[float, float]:
        """In the page's unit, with round ends."""
        values = getattr(self.gas, quantity) / GAS_SCALES[quantity][2]
        low = _nice(float(values.min()), False) if quantity == "temperature" else 0.0
        return low, _nice(float(values.max()), True)

    @cached_property
    def gas_shapes(self) -> dict[str, MeshData | None]:
        g = self.gas
        out: dict[str, MeshData | None] = {}
        for name, (_label, _unit, unit, stops) in GAS_SCALES.items():
            colour = _paint(getattr(g, name) / unit, *self.gas_range(name), stops)
            for tag, side in (("left", -1.0), ("right", 1.0)):
                out[f"{name}_{tag}"] = self.solids.gas_sheet(g.x, g.edge, colour, side)
        flux = g.pressure / g.temperature * g.speed * np.cos(g.angle)
        out["marks"], out["lines"] = self.solids.streamlines(g.x, g.edge, g.speed, flux)
        return out

    # -- words and numbers ----------------------------------------------------------

    def _text(self, row_id: str, unit: str, per: float = 1.0, digits: int = 0) -> str:
        row = self.record.row(row_id)
        if row is None or not row.known or row.value is None:
            return "—"
        return f"{row.value / per:.{digits}f} {unit}".rstrip()

    @property
    def coolant_range(self) -> tuple[float, float]:
        if self.channel is None:
            return 0.0, 1.0
        t = self.channel.coolant
        return _nice(float(t.min()), False), _nice(float(t.max()), True)

    def branch_name(self, branch: Branch) -> str:
        pair = self.record.row("requirement.propellant_pair")
        names = (pair.text or "").split(" / ") if pair is not None and pair.known else []
        return names[0 if branch is Branch.OXIDISER else 1].strip() if len(names) == 2 else branch.value

    @property
    def title(self) -> str:
        pair = self.record.row("requirement.propellant_pair")
        return f"{pair.text if pair is not None else 'Engine'}, {self._text('requirement.target_thrust', 'kN', 1e3, 0)}"

    def parts(self) -> list[dict[str, Any]]:
        """For the view: key, name, how far it moves, and the sizes a click shows."""
        out = []
        for key in self.solids.names:
            name, lift = PARTS[key]
            sizes = {"liner": self._liner_sizes, "posts": lambda: self._sizes("posts"),
                     "dome": lambda: self._sizes("dome"), "bolts": lambda: self._sizes("bolts")
                     }.get(key, lambda k=key: self._sizes(k))()
            if key in ("dome_line", "dome_nut", "side_line", "side_nut", "ring", "posts"):
                branch = self.spec.dome_branch if key in ("dome_line", "dome_nut", "posts") else self.spec.side_branch
                name = f"{self.branch_name(branch)}: {name.lower()}"
            tone = TONES.get(key, "steel")
            if key in ("dome_nut", "side_nut"):
                tone = (self.spec.dome_branch if key == "dome_nut" else self.spec.side_branch).value
            out.append({"partKey": key, "partName": name, "partLift": lift, "partTone": tone,
                        "partText": "\n".join(sizes)})
        return out

    def _sizes(self, part: str) -> list[str]:
        return [f"{size.label}: {self.size_text(size)}" for size in self.spec.of(part)]

    def _liner_sizes(self) -> list[str]:
        c = self.channel
        return [] if c is None else [f"{c.count} channels, wall {c.wall / MM:.2f} mm, rib {c.rib / MM:.2f} mm"]

    @staticmethod
    def size_text(size) -> str:
        if size.label.startswith("Bolts"):
            return f"{size.made:.0f}"
        if size.needed is None:
            return f"{size.made / MM:.2f} mm"
        return f"{size.needed / MM:.2f} → {size.made / MM:.1f} mm"

    def tables(self) -> list[dict[str, str]]:
        """Rows for the side panel; ``view`` says in which view a row is shown."""
        rows: list[dict[str, str]] = []

        def add(view: str, title: str, items: list[tuple[str, str, str]]) -> None:
            for k, (label, text, why) in enumerate(items):
                rows.append({"rowView": view, "rowTitle": title if k == 0 else "", "rowLabel": label,
                             "rowText": text, "rowWhy": why})

        t = self._text
        add("engine gas", "Engine", [
            ("Thrust", t("requirement.target_thrust", "kN", 1e3, 1), ""),
            ("Specific impulse", t("chamber.specific_impulse", "s"), ""),
            ("Chamber pressure", t("requirement.chamber_pressure", "bar", BAR), ""),
            ("Chamber temperature", t("requirement.chamber_temperature", "K"), ""),
            ("Mass flow", t("chamber.mass_flow", "kg/s", 1.0, 2), ""),
            ("Throat diameter", t("chamber.throat_diameter", "mm", MM, 1), ""),
            ("Exit diameter", t("chamber.exit_diameter", "mm", MM, 1), "")])
        add("engine", "Parts: needed → made", [
            (size.label, self.size_text(size), size.rule) for size in self.spec.sizes])
        if self.channel is not None:
            add("cooling", "Cooling channel (LIQ-15)", [
                ("Coolant flow", t("cooling.coolant_flow", "kg/s", 1.0, 2), ""),
                ("Coolant in", f"{t('cooling.coolant_inlet_temperature', 'K')}, "
                               f"{t('cooling.coolant_inlet_pressure', 'bar', BAR)}", ""),
                ("Coolant out", f"{t('cooling.coolant_outlet_temperature', 'K')}, "
                                f"{t('cooling.coolant_outlet_pressure', 'bar', BAR)}", ""),
                ("Heat taken up", t("cooling.heat_load", "MW", 1e6, 2), ""),
                ("Highest wall temperature", t("channel.highest_gas_wall", "K"), "gas side"),
                ("Wall limit", t("channel.wall_limit", "K"), "stated"),
                ("Heat flux at the throat", t("cooling.throat_heat_flux", "MW/m²", 1e6, 1), ""),
                ("Channels", t("channel.channels", ""), ""),
                ("Width at the throat", t("channel.throat_width", "mm", MM, 2), ""),
                ("Highest velocity", t("channel.highest_velocity", "m/s"), "")])
        return rows

    def scales(self) -> dict[str, dict[str, Any]]:
        """Colour scale of each quantity that has been worked out."""
        out = {}
        if self.channel is not None:
            out["coolant"] = _scale(f"{self.branch_name(self.spec.side_branch)} temperature", "K",
                                    *self.coolant_range, COLD)
        if self.has_gas:
            for name, (label, unit, _per, stops) in GAS_SCALES.items():
                out[name] = _scale(label, unit, *self.gas_range(name), stops)
        return out

    def curves(self) -> dict[str, Any]:
        """Temperatures along the channel against the distance from the injector, mm and K."""
        if self.channel is None:
            return {}
        c = self.channel
        x = 1000.0 * (c.x - self.wall.face)
        line = lambda t: [{"x": float(a), "y": float(b)} for a, b in zip(x, t)]     # noqa: E731
        limit = self.record.inputs.channel.wall_limit or 0.0
        return {"wall": line(c.gas_wall), "top": 1.12 * max(limit, float(c.gas_wall.max())), "coolant": line(c.coolant),
                "coolantName": self.branch_name(self.spec.side_branch),
                "throat": -1000.0 * self.wall.face,
                "limit": limit}

    def pins(self) -> list[dict[str, Any]]:
        """Labels that stay on the engine; ``view`` as in :meth:`tables`."""
        s, k, out = self.solids, self.solids.scale, []

        def pin(view: str, x: float, y: float, text: str, dx: float, dy: float) -> None:
            out.append({"pinView": view, "pinX": float(x), "pinY": float(y), "pinText": text, "pinDx": dx, "pinDy": dy})

        side, dome = (self.branch_name(b) for b in (self.spec.side_branch, self.spec.dome_branch))
        flow = self._text(f"chamber.{self.spec.dome_branch.value}_mass_flow", "kg/s", 1.0, 2)
        pin("cooling", 0.0, s.top - 12.0, f"{dome} in  {flow}", 90.0, -8.0)
        if self.channel is not None:
            t = self._text
            pin("cooling", s.reach - 12.0, s.side_height,
                f"{side} in  {t('cooling.coolant_inlet_temperature', 'K')}, "
                f"{t('cooling.coolant_inlet_pressure', 'bar', BAR)}", 30.0, 60.0)
            pin("cooling", -s.liner, s.y_face - 4.0,
                f"To the injector  {t('cooling.coolant_outlet_temperature', 'K')}, "
                f"{t('cooling.coolant_outlet_pressure', 'bar', BAR)}", -70.0, 60.0)
            i = int(np.argmax(self.channel.gas_wall))
            hot = float(self.channel.x[i])
            pin("cooling", float(np.interp(hot, self.wall.x, self.wall.r)) * k, -hot * k,
                f"Hottest wall  {self.channel.gas_wall[i]:.0f} K", 90.0, 90.0)
        if self.has_gas:
            pin("gas", float(self.wall.r.min()) * k, 0.0, "Mach 1", 120.0, -20.0)
            if self.gas.shock is not None:
                pin("gas", 0.0, -self.gas.shock * k, "First shock on the axis", -170.0, 30.0)
        return out

    # -- readings ---------------------------------------------------------------------

    def read_gas(self, x: float, y: float) -> str:
        """The gas at a point of the section plane, in scene units; empty outside it."""
        g, k = self.gas, self.solids.scale
        along = -y / k
        if not g.x[0] <= along <= g.x[-1]:
            return ""
        i = int(np.argmin(np.abs(g.x - along)))
        share = abs(x) / k / g.edge[i]
        if share >= 1.0:
            return ""
        j = int(share * g.speed.shape[1])
        zone = "one-dimensional" if along < 0.0 else "jet" if along > g.exit else "nozzle"
        return (f"{g.speed[i, j]:.0f} m/s, Mach {g.mach[i, j]:.2f}\n{g.temperature[i, j]:.0f} K, "
                f"{g.pressure[i, j] / BAR:.2f} bar\n{zone}")

    def read_channel(self, y: float) -> tuple[float, str]:
        """(millimetres from the injector, words) of the channel at a height; -1 and "" beyond it."""
        if self.channel is None:
            return -1.0, ""
        along, c = -y / self.solids.scale, self.channel
        if not c.x[0] - 1e-3 <= along <= c.x[-1] + 1e-3:
            return -1.0, ""
        at = lambda values: float(np.interp(along, c.x, values))                    # noqa: E731
        main = [p for p in self.record.profile if p.passage == self.record.profile[-1].passage]
        near = min(main, key=lambda p: abs(p.x - along))
        words = (f"wall {at(c.gas_wall):.0f} K on the gas side\n{self.branch_name(self.spec.side_branch).lower()} "
                 f"{at(c.coolant):.0f} K, {near.pressure / BAR:.0f} bar\n{near.heat_flux / 1e6:.1f} MW/m²")
        if c.speed is not None:
            words += f", {at(c.speed):.0f} m/s"
        return float(1000.0 * (along - self.wall.face)), words


def build_engine(record: ConceptRecord, inputs: HardwareInputs) -> EngineModel:
    """The solid engine of a record. :class:`HardwareError` says why there is none."""
    wall, section, behind = _wall(record)
    density = _density(record) if record.profile else None
    channel = _channel(record, wall, section, density)
    reach, known = {}, {}
    if channel is not None:
        x = channel.x
        r = np.interp(x, wall.x, wall.r)
        reach = dict(zip(x.tolist(), (r + channel.wall + channel.depth(x, r)).tolist()))
        if density is not None:
            first = record.profile[0]
            known["side_line"] = density(_value(record, "cooling.coolant_inlet_temperature"), first.pressure)
            row = record.row("closure.injection_density." + str(record.inputs.cooling.coolant))
            if row is not None and row.known and row.value is not None:
                known["cavity"] = row.value
    spec = size_hardware(record, inputs, chamber_radius=0.5 * section.chamber, wall_radius=reach,
                         densities=known)
    return EngineModel(record, inputs, spec, EngineSolids(wall, spec, channel), wall, channel, behind)


def with_field(inputs: HardwareInputs, key: str, value: float | None) -> HardwareInputs:
    """``value`` in the page's unit."""
    per = {f[0]: f[3] for f in FIELD_DISPLAY}[key]
    return replace(inputs, **{key: None if value is None else value * per})
