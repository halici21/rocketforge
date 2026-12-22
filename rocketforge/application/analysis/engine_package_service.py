"""LIQ-18: the analysis package of a recorded concept. Qt-free.

``build_package`` reads a ``ConceptRecord`` and nothing else. The record keeps
rows, not the wall, the gas's γ or the flow along the wall, so those are built
again with the functions that made the rows, and each is checked against the
rows the record does keep. A table that does not reproduce the record is
withheld and says so; so is one whose inputs the record lacks.

``write_package`` makes one new folder and reads it back
(``docs/engineering/design/LIQ18_ANALYSIS_PACKAGE.md``).
"""

from __future__ import annotations

import json
import math
import pathlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Final

from rocketforge.core.errors import RocketForgeError
from rocketforge.engine.analysis_package import (
    MANIFEST_FILE,
    AnalysisPackage,
    Check,
    Column,
    Condition,
    Table,
)
from rocketforge.engine.concept import ConceptRecord, RowState
from rocketforge.engine.envelope import NozzleShape
from rocketforge.engineering.heat_transfer import (
    ChannelDepths,
    ChannelWall,
    HotGas,
    Throat,
    adiabatic_wall_temperature,
    channel_passes,
    channel_width,
    heat_flux,
    heat_transfer_coefficient,
)
from rocketforge.engineering.heat_transfer.bartz import VISCOSITY_EXPONENT
from rocketforge.engineering.nozzle.performance import characteristic_velocity
from rocketforge.engineering.nozzle_contour import (
    ConvergingWall,
    DivergingWall,
    WallPoint,
    bell_wall,
    conical_wall,
    converging_wall,
    wall_points,
    wall_segments,
)
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import (
    mach_from_area_ratio,
    pressure_ratio,
    temperature_ratio,
)

from .engine_contour_service import nozzle_flow

__all__ = ["CHECK_TOLERANCE", "MANIFEST_FILE", "NOTES", "TABLES", "build_package", "folder_name", "read_package",
           "write_package"]

S, C, U = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED
#: Relative. A rebuilt value repeats the recorded one to rounding; more is another model.
CHECK_TOLERANCE: Final = 1.0e-6
GATE: Final = "LIQ-18"

CONTOUR, GAS, PRESSURE, HEAT, CHANNEL = TABLES = (
    "contour.csv", "gas_along_wall.csv", "nozzle_wall_pressure.csv", "wall_heat.csv",
    "cooling_channel.csv")

NOTES: Final = (
    "Every value belongs to the recorded concept in concept_record.json. Nothing here is measured.",
    "The mass flows are the ideal ones of LIQ-4. A real engine at the same thrust needs more.",
    "The gas has one gamma, no friction and no chemistry in the nozzle. The one-dimensional values "
    "are a first guess, not a boundary condition inside the nozzle.",
    "The gas is that of the propellants as stored, as LIQ-4 sized it. Jacket heat and pump work raise "
    "its temperature to gas.total_temperature_as_injected where that is known.",
    "The chamber pressure is taken as the total pressure at the nozzle inlet. The pressure that "
    "burning takes is a separate value (inlet.injector_face_pressure).",
    "nozzle_wall_pressure.csv is an inviscid two-dimensional flow that enters uniform at Mach 1.01.",
    "The heat-transfer coefficient is Bartz's correlation, not a measurement; in one rocket test "
    "series it lay from 80 % above to 45 % below the throat data.",
    "The ambient pressure is the design point's.",
)

X = Column("x_m", "m", "axial position from the throat plane, positive towards the exit")
R = Column("r_m", "m", "wall radius from the axis")
RATIO = Column("area_ratio", "", "local area over throat area, A/At")
SEGMENT = Column("segment", "", "wall segment that starts here; the last point has the one it ends", str)
RECOVERY = Column("adiabatic_wall_temperature_K", "K",
                  "temperature of an insulated wall, recovery factor Pr^(1/3)")
COEFFICIENT = Column("gas_side_coefficient_W_m2K", "W/(m²·K)",
                     "heat-transfer coefficient on the adiabatic wall temperature")
FLUX = Column("heat_flux_W_m2", "W/m²", "heat flux into the gas-side wall")

#: (group, key, record row). The label, unit, state, note and reason are the row's own.
COPIED: Final = (
    ("gas", "total_temperature", "requirement.chamber_temperature"),
    ("gas", "total_temperature_as_injected", "closure.injected_temperature"),
    ("gas", "molar_mass", "requirement.molar_mass"),
    ("gas", "gamma_basis", "requirement.gamma_basis"),
    ("gas", "viscosity", "cooling.gas_viscosity"),
    ("gas", "prandtl", "cooling.gas_prandtl"),
    ("gas", "frozen_cp", "cooling.gas_cp"),
    ("inlet", "total_pressure", "requirement.chamber_pressure"),
    ("inlet", "nozzle_total_over_injector_face", "closure.combustion_pressure_ratio"),
    ("inlet", "injector_face_pressure", "closure.injector_face_pressure"),
    ("inlet", "propellants", "requirement.propellant_pair"),
    ("inlet", "oxidiser_fuel_ratio", "requirement.oxidiser_fuel_ratio"),
    ("inlet", "mass_flow", "chamber.mass_flow"),
    ("inlet", "oxidiser_mass_flow", "chamber.oxidiser_mass_flow"),
    ("inlet", "fuel_mass_flow", "chamber.fuel_mass_flow"),
    ("inlet", "oxidiser_stored_temperature", "requirement.oxidiser_temperature"),
    ("inlet", "fuel_stored_temperature", "requirement.fuel_temperature"),
    ("inlet", "oxidiser_injected_temperature", "closure.injection_temperature.oxidiser"),
    ("inlet", "fuel_injected_temperature", "closure.injection_temperature.fuel"),
    ("inlet", "oxidiser_stored_density", "injector.density.oxidiser"),
    ("inlet", "fuel_stored_density", "injector.density.fuel"),
    ("inlet", "oxidiser_injected_density", "closure.injection_density.oxidiser"),
    ("inlet", "fuel_injected_density", "closure.injection_density.fuel"),
    ("outlet", "ambient_pressure", "requirement.design_ambient_pressure"),
    ("outlet", "ideal_exit_pressure", "chamber.exit_pressure"),
    ("outlet", "ideal_exit_mach", "chamber.exit_mach"),
    ("outlet", "ideal_exit_temperature", "chamber.exit_temperature"),
    ("geometry", "throat_diameter", "chamber.throat_diameter"),
    ("geometry", "chamber_diameter", "chamber.chamber_diameter"),
    ("geometry", "exit_diameter", "chamber.exit_diameter"),
    ("geometry", "area_ratio", "chamber.area_ratio"),
    ("geometry", "contraction_ratio", "chamber.contraction_ratio"),
    ("geometry", "chamber_volume", "chamber.chamber_volume"),
    ("geometry", "injector_to_throat_length", "contour.injector_to_throat_length"),
    ("geometry", "nozzle_length", "mass.nozzle_length"),
    ("wall", "gas_side_temperature", "cooling.wall_temperature"),
    ("wall", "thickness", "channel.wall_thickness"),
    ("wall", "conductivity", "channel.wall_conductivity"),
    ("wall", "temperature_limit", "channel.wall_limit"),
    ("wall", "cooled_to_area_ratio", "cooling.cooled_area_ratio"),
    ("wall", "cooled_area", "cooling.cooled_wall_area"),
    ("wall", "heat_load", "cooling.heat_load"),
    ("coolant", "propellant", "cooling.coolant"),
    ("coolant", "mass_flow", "cooling.coolant_flow"),
    ("coolant", "inlet_temperature", "cooling.coolant_inlet_temperature"),
    ("coolant", "inlet_pressure", "cooling.coolant_inlet_pressure"),
    ("coolant", "outlet_temperature", "cooling.coolant_outlet_temperature"),
    ("coolant", "outlet_pressure", "cooling.coolant_outlet_pressure"),
    ("coolant", "route", "channel.route"),
    ("coolant", "channels_at_throat", "channel.channels"),
    ("coolant", "rib_thickness", "channel.rib"),
    ("coolant", "channel_roughness", "channel.roughness"),
)


class _Absent(ValueError):
    """This part of the package cannot be given; the message says why."""


def _row_reason(record: ConceptRecord, row_id: str) -> str:
    row = record.row(row_id)
    if row is None:
        return f"this record has no row {row_id}"
    return f"{row.label}: {row.reason}"


def _values(record: ConceptRecord, *row_ids: str) -> list[float]:
    """The rows' numbers, or every reason one is missing."""
    found = [record.row(i) for i in row_ids]
    why = [_row_reason(record, i) for i, row in zip(row_ids, found) if row is None or row.value is None]
    if why:
        raise _Absent("; ".join(dict.fromkeys(why)))
    return [row.value for row in found]                                     # type: ignore


@dataclass(slots=True)
class _Build:
    """One package while it is made."""

    record: ConceptRecord
    checks: list[Check] = field(default_factory=list)

    def check(self, name: str, package: float, record: float) -> None:
        """Keep the pair; a pair that disagrees withholds what is being made."""
        if not math.isfinite(package):
            raise _Absent(f"{name} is not a finite number here")
        found = Check(name, package, record, CHECK_TOLERANCE)
        self.checks.append(found)
        if not found.ok:
            raise _Absent(f"it does not reproduce the record: {name} is {package:.9g} here and "
                          f"{record:.9g} there")

    # -- the operands the record does not keep -----------------------------------

    def gas(self) -> PerfectGas:
        """γ from the recorded expansion, and the gas constant from the molar mass."""
        total, molar, exit_, mach, c_star = _values(
            self.record, "requirement.chamber_temperature", "requirement.molar_mass",
            "chamber.exit_temperature", "chamber.exit_mach", "chamber.characteristic_velocity")
        gas = PerfectGas.from_molar_mass(1.0 + 2.0 * (total / exit_ - 1.0) / mach ** 2, molar)
        self.check("characteristic velocity, m/s", characteristic_velocity(gas, total), c_star)
        return gas

    def ahead(self) -> ConvergingWall:
        diameter, volume, ratio, angle, radius, cylinder, area = _values(
            self.record, "chamber.throat_diameter", "chamber.chamber_volume",
            "chamber.contraction_ratio", "chamber.converging_half_angle", "contour.upstream_radius",
            "contour.cylinder_length", "contour.chamber_wall_area")
        wall = converging_wall(diameter / 2.0, volume, ratio, angle, radius)
        self.check("wall area ahead of the throat, m²", wall.wall_area, area)
        return wall

    def behind(self) -> DivergingWall:
        diameter, ratio, radius, area, exit_ = _values(
            self.record, "chamber.throat_diameter", "chamber.area_ratio",
            "contour.downstream_radius", "contour.nozzle_wall_area", "chamber.exit_diameter")
        if self.record.inputs.envelope.shape is NozzleShape.BELL:
            wall = bell_wall(diameter / 2.0, ratio, *_values(self.record, "mass.bell_fraction"),
                             radius, *_values(self.record, "contour.initial_angle",
                                              "contour.exit_angle"))
        else:
            wall = conical_wall(diameter / 2.0, ratio,
                                *_values(self.record, "mass.nozzle_half_angle"), radius)
        self.check("wall area behind the throat, m²", wall.wall_area(), area)
        self.check("exit diameter, m", 2.0 * wall.radius(wall.length), exit_)
        return wall


@dataclass(frozen=True, slots=True)
class _Part:
    """A value or the reason it is absent, so that whatever needs it repeats the reason."""

    value: Any = None
    why: str = ""

    def get(self) -> Any:
        if self.why:
            raise _Absent(self.why)
        return self.value


def _part(make: Callable[[], Any]) -> _Part:
    """A model's own refusal of the record's numbers is a reason too: the file may be edited."""
    try:
        return _Part(make())
    except (ValueError, ArithmeticError, RocketForgeError) as error:
        return _Part(why=str(error) or type(error).__name__)


def _mach(ratio: float, x: float, gas: PerfectGas) -> float:
    if ratio <= 1.0:
        return 1.0
    branch = FlowBranch.SUBSONIC if x < 0.0 else FlowBranch.SUPERSONIC
    return float(mach_from_area_ratio(ratio, gas, branch).value)


# =============================================================================
# the tables
# =============================================================================

def _contour_table(points: Iterable[WallPoint], throat: float) -> Table:
    return Table(CONTOUR, "Gas-side wall, injector face to exit",
                 (SEGMENT, X, R, Column("slope", "", "dr/dx of the segment that starts here"), RATIO),
                 tuple((p.segment, p.x, p.r, p.slope, _ratio(p, throat)) for p in points))


def _ratio(point: WallPoint, throat: float) -> float:
    return (point.r / throat) ** 2


def _gas_table(points: Iterable[WallPoint], throat: float, gas: PerfectGas, total: float,
               pressure: float, prandtl: _Part) -> Table:
    columns = [X, Column("mach", "", "one-dimensional Mach number"),
               Column("pressure_Pa", "Pa", "static pressure"),
               Column("temperature_K", "K", "static temperature"),
               Column("density_kg_m3", "kg/m³", "static density"),
               Column("speed_m_s", "m/s", "gas speed")]
    hot = None
    if not prandtl.why:
        columns.append(RECOVERY)
        hot = prandtl.value
    rows = []
    assert gas.gas_constant is not None
    for p in points:
        mach = _mach(_ratio(p, throat), p.x, gas)
        t = total * float(temperature_ratio(mach, gas))
        static = pressure * float(pressure_ratio(mach, gas))
        row = [p.x, mach, static, t, static / (gas.gas_constant * t),
               mach * math.sqrt(gas.gamma * gas.gas_constant * t)]
        rows.append(tuple(row if hot is None else [*row, adiabatic_wall_temperature(mach, hot)]))
    return Table(GAS, "One-dimensional ideal gas at the points of contour.csv", tuple(columns),
                 tuple(rows))


def _pressure_table(build: _Build, wall: DivergingWall, gas: PerfectGas, pressure: float) -> Table:
    lowest, last = _values(build.record, "contour.lowest_wall_pressure", "contour.exit_wall_pressure")
    flow = nozzle_flow(gas.gamma, wall)
    build.check("lowest nozzle wall pressure, Pa", flow.lowest_wall_pressure[0] * pressure, lowest)
    build.check("wall pressure at the exit, Pa", flow.exit_wall_pressure * pressure, last)
    rt = wall.throat_radius
    return Table(PRESSURE, "Wall pressure of the two-dimensional flow, throat to exit",
                 (X, R, Column("pressure_Pa", "Pa", "static pressure on the wall")),
                 tuple((float(x * rt), float(r * rt), float(p * pressure)) for x, r, p in flow.wall))


def _hot_gas(record: ConceptRecord, gas: PerfectGas) -> HotGas:
    return HotGas(*_values(record, "requirement.chamber_pressure", "requirement.chamber_temperature",
                           "chamber.characteristic_velocity"), gas.gamma,
                  *_values(record, "cooling.gas_viscosity", "cooling.gas_cp", "cooling.gas_prandtl"))


def _throat(record: ConceptRecord) -> Throat:
    diameter, curvature = _values(record, "chamber.throat_diameter", "cooling.throat_curvature")
    return Throat(diameter, curvature * diameter / 2.0)


def _heat_table(build: _Build, points: Iterable[WallPoint], ahead: ConvergingWall, behind: _Part,
                hot: HotGas) -> Table:
    """The one stated wall temperature over the cooled wall (LIQ-9 on a LIQ-14 contour)."""
    record = build.record
    if record.inputs.channel.route is not None:
        raise _Absent(f"the wall temperature varies along the LIQ-15 channel; see {CHANNEL}")
    temperature, end, at_throat, _load = _values(
        record, "cooling.wall_temperature", "cooling.cooled_area_ratio", "cooling.throat_heat_flux",
        "cooling.heat_load")
    throat, gas = _throat(record), PerfectGas(hot.gamma)
    stated = record.inputs.cooling.bartz_factor
    factor = 1.0 if stated is None else stated
    build.check("heat flux at the throat, W/m²", factor * heat_flux(1.0, hot, throat, temperature),
                at_throat)
    rt = ahead.throat_radius
    last = 0.0 if end == 1.0 else behind.get().position(end)
    places = [(p.x, p.r) for p in points if p.x < last]
    places.append((last, rt * math.sqrt(end)))
    rows = []
    for x, r in places:
        ratio = (r / rt) ** 2
        mach = _mach(ratio, x, gas)
        flux = factor * heat_flux(mach, hot, throat, temperature)
        rows.append((x, r, ratio, adiabatic_wall_temperature(mach, hot),
                     factor * heat_transfer_coefficient(mach, hot, throat, temperature), temperature,
                     flux))
    return Table(HEAT, "Cooled wall at its one stated temperature",
                 (X, R, RATIO, RECOVERY, COEFFICIENT,
                  Column("gas_side_wall_K", "K", "gas-side wall temperature, stated"), FLUX),
                 tuple(rows))


def _channel_table(build: _Build, ahead: ConvergingWall, behind: _Part, hot: HotGas) -> Table:
    """The recorded stations with the channel that they lie in (LIQ-15 §3.5)."""
    record, stated = build.record, build.record.inputs.channel
    if stated.route is None:
        raise _Absent("no cooling channel in this record")
    if not record.profile:
        raise _Absent(_row_reason(record, "channel.highest_gas_wall"))
    end, load = _values(record, "cooling.cooled_area_ratio", "cooling.heat_load")
    beyond = end > 1.0
    passes = channel_passes(
        ahead, behind.get() if beyond else None, route=stated.route,
        channels=int(stated.channels),                                      # type: ignore[arg-type]
        depths=ChannelDepths(stated.chamber_depth, stated.throat_depth,     # type: ignore[arg-type]
                             stated.end_depth if beyond else None),
        cooled_area_ratio=end, inlet_area_ratio=stated.inlet_area_ratio)
    cells = [(number, passage.channels, cell) for number, passage in enumerate(passes, 1)
             for cell in passage.cells]
    build.check("number of channel stations", float(len(cells)), float(len(record.profile)))
    build.check("largest shift of a channel station, throat radii", max(
        max(abs(cell.x - p.x) / ahead.throat_radius, abs(cell.area_ratio / p.area_ratio - 1.0),
            float(number != p.passage))
        for (number, _n, cell), p in zip(cells, record.profile)), 0.0)
    metal = ChannelWall(rib=stated.rib, thickness=stated.wall_thickness,   # type: ignore[arg-type]
                        conductivity=stated.wall_conductivity, roughness=stated.roughness)  # type: ignore
    gas, rows, heat = PerfectGas(hot.gamma), [], []
    for (number, carrying, cell), p in zip(cells, record.profile):
        radius = ahead.throat_radius * math.sqrt(p.area_ratio)
        area = cell.area * carrying / cell.channels_around
        recovery = adiabatic_wall_temperature(_mach(p.area_ratio, p.x, gas), hot)
        heat.append(p.heat_flux * area)
        rows.append((number, p.x, radius, p.area_ratio, area, carrying, cell.channels_around,
                     channel_width(radius, cell.channels_around, metal), cell.depth, recovery,
                     p.heat_flux / (recovery - p.gas_wall), p.heat_flux, p.gas_wall, p.coolant_wall,
                     p.coolant_temperature, p.pressure))
    build.check("heat into the channel, W", math.fsum(heat), load)
    return Table(CHANNEL, "Cooling channel, station by station in the order the coolant passes", (
        Column("pass", "", "1 is the first pass", int), X, R, RATIO,
        Column("wall_area_m2", "m²", "gas-side wall that this station stands for; 0 is a mere station"),
        Column("channels", "", "channels that carry this pass", int),
        Column("channels_around", "", "channels of every pass around this section", int),
        Column("width_m", "m", "channel width at its floor"),
        Column("depth_m", "m", "channel depth"), RECOVERY, COEFFICIENT, FLUX,
        Column("gas_side_wall_K", "K", "wall temperature, gas side"),
        Column("coolant_side_wall_K", "K", "wall temperature, coolant side"),
        Column("coolant_temperature_K", "K", "static coolant temperature"),
        Column("coolant_pressure_Pa", "Pa", "static coolant pressure")), tuple(rows))


# =============================================================================
# the values
# =============================================================================

def _copied(record: ConceptRecord, group: str, key: str, row_id: str) -> Condition:
    row = record.row(row_id)
    if row is None:
        return Condition(group, key, key.replace("_", " "), U, row=row_id,
                         reason=_row_reason(record, row_id))
    return Condition(group, key, row.label, row.state, row.value, row.text, row.unit, row.source,
                     row_id, row.reason, row.note)


def _derived(record: ConceptRecord, gas: _Part) -> list[Condition]:
    def put(key: str, label: str, value: float | None, unit: str, note: str, why: str = "",
            source: str = GATE) -> Condition:
        if value is None:
            return Condition("gas", key, label, U, unit=unit, source=source, reason=why)
        return Condition("gas", key, label, C, value, unit=unit, source=source, note=note)

    found = gas.value
    total = record.row("requirement.chamber_temperature")
    gamma = constant = cp = sound = None
    if found is not None:
        gamma, constant = found.gamma, found.gas_constant
        cp = gamma * constant / (gamma - 1.0)
        sound = math.sqrt(gamma * constant * total.value)                   # type: ignore
    viscosity = record.row("cooling.gas_viscosity")
    known = viscosity is not None and viscosity.known
    return [
        put("gamma", "Ratio of specific heats γ", gamma, "",
            "from the recorded chamber and exit temperature and exit Mach number", gas.why),
        put("gas_constant", "Specific gas constant", constant, "J/(kg·K)", "Ru/M", gas.why),
        put("one_gamma_cp", "cp that goes with the one γ", cp, "J/(kg·K)",
            f"γR/(γ − 1); a solver with one γ needs this one. frozen_cp is CEA's, used in {HEAT} and "
            f"{CHANNEL}", gas.why),
        put("chamber_sound_speed", "Speed of sound at the chamber", sound, "m/s", "(γ R T0)^½",
            gas.why),
        put("viscosity_exponent", "Exponent of viscosity against temperature",
            VISCOSITY_EXPONENT if known else None, "",
            "the one that Bartz's equation uses: μ = viscosity (T/T0)^exponent",
            _row_reason(record, "cooling.gas_viscosity"), "LIQ-9")]


def _segments(ahead: _Part, behind: _Part) -> tuple[dict[str, Any], ...]:
    out = []
    for s in wall_segments(ahead.value, behind.value):
        entry: dict[str, Any] = {"name": s.name, "curve": s.curve.value, "start": list(s.start),
                                 "end": list(s.end)}
        if s.middle is not None:
            entry["centre" if s.radius is not None else "control"] = list(s.middle)
        if s.radius is not None:
            entry["radius"] = s.radius
        out.append(entry)
    return tuple(out)


def build_package(record: ConceptRecord, program: str = "RocketForge") -> AnalysisPackage:
    """Everything this record can give another program, checked against the record."""
    build = _Build(record)
    gas = _part(build.gas)
    if record.inputs.contour.empty:
        ahead = behind = _Part(why="no LIQ-14 nozzle contour in this record")
    else:
        ahead, behind = _part(build.ahead), _part(build.behind)
    hot = _part(lambda: _hot_gas(record, gas.get()))

    def points() -> tuple[WallPoint, ...]:
        if ahead.why and behind.why:
            raise _Absent("; ".join(dict.fromkeys((ahead.why, behind.why))))
        throat = (ahead.value or behind.value).throat_radius
        return wall_points(wall_segments(ahead.value, behind.value), throat)

    wall = _part(points)

    def radius() -> float:
        return _values(record, "chamber.throat_diameter")[0] / 2.0

    def pressure() -> float:
        return _values(record, "requirement.chamber_pressure")[0]

    makers: tuple[tuple[str, Callable[[], Table]], ...] = (
        (CONTOUR, lambda: _contour_table(wall.get(), radius())),
        (GAS, lambda: _gas_table(wall.get(), radius(), gas.get(), _values(
            record, "requirement.chamber_temperature")[0], pressure(), hot)),
        (PRESSURE, lambda: _pressure_table(build, behind.get(), gas.get(), pressure())),
        (HEAT, lambda: _heat_table(build, wall.get(), ahead.get(), behind, hot.get())),
        (CHANNEL, lambda: _channel_table(build, ahead.get(), behind, hot.get())))
    tables, absent = [], []
    for file, make in makers:
        found = _part(make)
        if found.why:
            absent.append((file, found.why))
        else:
            tables.append(found.value)
    notes = list(NOTES)
    if not (ahead.why and behind.why):
        notes += [f"The wall {side} is not in the package: {part.why}" for side, part in (
            ("ahead of the throat", ahead), ("behind the throat", behind)) if part.why]
    if GAS not in dict(absent) and hot.why:
        notes.append(f"{GAS} has no adiabatic wall temperature: {hot.why}")
    conditions = _derived(record, gas) + [_copied(record, *entry) for entry in COPIED]
    order = list(dict.fromkeys(group for group, _key, _row in COPIED))
    return AnalysisPackage(record, program,
                           tuple(sorted(conditions, key=lambda c: order.index(c.group))),
                           _segments(ahead, behind), tuple(tables), tuple(absent),
                           tuple(build.checks), tuple(notes))


# =============================================================================
# the folder
# =============================================================================

def folder_name(record: ConceptRecord) -> str:
    return f"rocketforge-engine-{record.fingerprint[:12]}"


def read_package(folder: pathlib.Path) -> AnalysisPackage:
    """The package in this folder. Files that the manifest does not name are not looked at."""
    present = {p.name: p for p in folder.iterdir() if p.is_file()}
    files = {MANIFEST_FILE: present[MANIFEST_FILE].read_bytes()} if MANIFEST_FILE in present else {}
    try:
        named = set(json.loads(files.get(MANIFEST_FILE, b"{}"))["sha256"])
    except (KeyError, TypeError, ValueError):
        named = set()                    # from_files says what is wrong with this manifest
    files.update({name: path.read_bytes() for name, path in present.items() if name in named})
    return AnalysisPackage.from_files(files)


def write_package(package: AnalysisPackage, parent: pathlib.Path) -> pathlib.Path:
    """One new folder in ``parent``, read back. Raises ``OSError``; an existing folder is never touched.

    When writing fails, the files written so far and their folder are taken away again.
    """
    base, number = folder_name(package.record), 1
    while True:
        folder = parent / (base if number == 1 else f"{base}-{number}")
        try:
            folder.mkdir()
            break
        except FileExistsError:
            number += 1
    written: list[pathlib.Path] = []
    try:
        for name, data in package.to_files().items():
            written.append(folder / name)
            written[-1].write_bytes(data)
        if read_package(folder) != package:
            raise OSError(f"{folder} does not read back as it was written")
    except (OSError, ValueError) as error:
        for path in written:
            path.unlink(missing_ok=True)
        folder.rmdir()
        raise error if isinstance(error, OSError) else OSError(str(error)) from error
    return folder
