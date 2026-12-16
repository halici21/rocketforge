"""The QObject the Flight Simulation page binds to (AER-6a).

It reads the vehicle that Vehicle Stability holds (``vehicle_source``,
duck-typed), holds the stated launch, wind and aerodynamic inputs, and
computes **only** from :meth:`compute`. A change of vehicle or of an input
re-announces state; a result whose question has moved is reported stale.
The flight player reads stored frames and computes nothing.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import Property, QObject, Signal, Slot

from rocketforge.engine.vehicle import EXAMPLE_FLIGHT, vehicle_fingerprint
from rocketforge.engineering.vehicle import (
    AERO_ESTIMATE,
    AERO_TABLE,
    ROUGHNESS_TABLE,
    AeroTableRow,
    FlightInputs,
)
from rocketforge.physics.aerodynamics import FinProfile

from ..rowmodel import RowListModel
from . import flight_service as service

__all__ = ["FlightController"]

ROW_ROLES = ("key", "label", "rowValue", "unit", "note")
SOURCES = (AERO_ESTIMATE, AERO_TABLE)
MODELS = ("3dof", "6dof")
PROFILES = (FinProfile.SQUARE, FinProfile.ROUNDED, FinProfile.AIRFOIL)

# Inputs as the page states them (degrees, percent, µm, mm and kPa in the
# application layer only).
FIELDS = ("site_altitude", "rail_length", "rail_elevation_deg", "wind_speed",
          "turbulence_pct", "seed", "roughness_um", "nozzle_exit_mm", "thrust_reference_kpa",
          "jet_damping", "launch_azimuth_deg", "wind_from_deg", "fin_cant_deg", "roll_inertia")
REQUIRED = ("site_altitude", "rail_length", "rail_elevation_deg", "wind_speed",
            "turbulence_pct", "seed")


def _number(text: str) -> tuple[bool, float | None]:
    text = str(text).strip()
    if not text:
        return True, None
    try:
        value = float(text)
    except ValueError:
        return False, None
    return math.isfinite(value), value


def _text(value: float | None) -> str:
    return "" if value is None else f"{value:.6g}"


def parse_table(text: str) -> tuple[AeroTableRow, ...] | None:
    """Rows of "M  C_D0  C_Nα  X_CP" (spaces or commas), or None if any line is unreadable."""
    rows = []
    for line in str(text).splitlines():
        line = line.split("#", 1)[0].replace(",", " ").strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 4:
            return None
        try:
            values = [float(p) for p in parts]
        except ValueError:
            return None
        if not all(math.isfinite(v) for v in values):
            return None
        rows.append(AeroTableRow(*values))
    return tuple(rows)


def format_table(rows) -> str:
    return "\n".join(f"{r[0]:g}  {r[1]:g}  {r[2]:g}  {r[3]:g}" for r in rows)


class FlightController(QObject):
    """Application-side facade for the Flight Simulation page."""

    inputsChanged = Signal()
    resultChanged = Signal()
    frameChanged = Signal()

    def __init__(self, vehicle_source, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._source = vehicle_source
        self._aero = AERO_ESTIMATE
        self._model = "3dof"
        self._profile = FinProfile.ROUNDED
        self._values: dict[str, float | None] = dict.fromkeys(FIELDS)
        self._table_text = ""
        self._seeded_for: str | None = None
        self._result: service.FlightResult | None = None
        self._frames: list[dict] = []
        self._frame = 0
        self._curves: dict = {k: [] for k in ("altitude", "speed", "q", "alpha", "margin",
                                               "roll")}
        self._track: dict = {}
        self._drag: list = []
        self._trajectory: dict = {}
        self._drawing: dict = {}
        self._message = ""
        self._seconds = 0.0
        self._vehicle_flown = None
        self.computations = 0
        self._summary = RowListModel(ROW_ROLES, self)
        self._events = RowListModel(ROW_ROLES, self)
        self._equations = RowListModel(("title", "equation", "source", "substituted"), self)
        self._diagnostics = RowListModel(("code", "message", "tone"), self)
        self._assumptions = RowListModel(("text", "consequence"), self)
        self._assumptions.set_rows(service.assumptions())
        vehicle_source.resultChanged.connect(self._on_vehicle_changed)

    # -- inputs ----------------------------------------------------------------

    def _on_vehicle_changed(self) -> None:
        example = self._source.example()
        if example is not None and example != self._seeded_for and example not in EXAMPLE_FLIGHT:
            # A sized rocket (AER-7) brings what its sizing stated; the wind stays to be stated.
            self._seeded_for = example
            seed = dict(self._source.sized_flight_seed() or {})
            self._aero = AERO_ESTIMATE
            self._profile = seed.pop("fin_profile", None) or self._profile
            self._values = dict.fromkeys(self._values)
            self._values.update(seed, launch_azimuth_deg=0.0, fin_cant_deg=0.0)
            self._table_text = ""
        elif example is not None and example != self._seeded_for:
            self._seeded_for = example
            e = EXAMPLE_FLIGHT[example]
            self._aero = e["aero_source"]
            self._profile = FinProfile(e["fin_profile"])
            self._values = {
                "site_altitude": e["site_altitude"], "rail_length": e["rail_length"],
                "rail_elevation_deg": math.degrees(e["rail_elevation"]),
                "wind_speed": e["wind_speed"],
                "turbulence_pct": 100.0 * e["turbulence_intensity"], "seed": float(e["seed"]),
                "roughness_um": 1e6 * e["roughness"], "nozzle_exit_mm": None,
                "thrust_reference_kpa": None, "jet_damping": None,
                "launch_azimuth_deg": 0.0, "wind_from_deg": None, "fin_cant_deg": 0.0,
                "roll_inertia": None}
            self._table_text = format_table(e["table"])
        self.inputsChanged.emit()
        self.resultChanged.emit()

    def _concept(self):
        """The engine-concept motor Vehicle Stability flies (AER-6d), or None."""
        get = getattr(self._source, "concept_motor", None)
        return None if get is None else get()

    def _vehicle(self):
        vehicle = self._source.vehicle()
        return None if vehicle is None or self._source.analysis() is None else vehicle

    def _table(self):
        return parse_table(self._table_text) if self._aero == AERO_TABLE else ()

    def _inputs(self) -> FlightInputs | None:
        v = self._values
        if any(v[k] is None for k in REQUIRED):
            return None
        if self._aero == AERO_ESTIMATE and v["roughness_um"] is None:
            return None
        table = self._table()
        if table is None:
            return None
        seed = v["seed"]
        if seed != int(seed):
            return None

        def scaled(key, factor):
            return None if v[key] is None else v[key] * factor

        concept = self._concept()
        # AER-6d M5: with a concept motor the pressure term is the concept's.
        exit_diameter = (scaled("nozzle_exit_mm", 1e-3) if concept is None
                         else concept.exit_diameter)
        reference = (scaled("thrust_reference_kpa", 1e3) if concept is None
                     else concept.reference_pressure)

        six = self._model == "6dof"
        vehicle = self._source.vehicle()
        cant = math.radians(v["fin_cant_deg"] or 0.0)
        # The stated cant applies to the aft-most fin set, the tail.
        cants = ()
        if six and cant != 0.0 and vehicle is not None and vehicle.fin_sets:
            aft = max(range(len(vehicle.fin_sets)),
                      key=lambda i: vehicle.fin_sets[i].root_leading_edge)
            cants = tuple(cant if i == aft else 0.0 for i in range(len(vehicle.fin_sets)))
        return FlightInputs(
            aero_source=self._aero, site_altitude=v["site_altitude"],
            rail_length=v["rail_length"], rail_elevation=math.radians(v["rail_elevation_deg"]),
            wind_speed=v["wind_speed"], turbulence_intensity=v["turbulence_pct"] / 100.0,
            seed=int(seed), roughness=scaled("roughness_um", 1e-6), fin_profile=self._profile,
            table=table, nozzle_exit_diameter=exit_diameter,
            thrust_reference_pressure=reference,
            jet_damping=v["jet_damping"],
            launch_azimuth=math.radians(v["launch_azimuth_deg"] or 0.0) if six else 0.0,
            wind_from=(math.radians(v["wind_from_deg"])
                       if six and v["wind_from_deg"] is not None else None),
            fin_cant=cants, roll_inertia=v["roll_inertia"] if six else None)

    def _question(self):
        vehicle = self._vehicle()
        if vehicle is None:
            return None
        concept = self._concept()
        return (vehicle_fingerprint(vehicle), self._model, self._aero, self._profile,
                tuple(self._values[k] for k in FIELDS), self._table(),
                None if concept is None
                else (concept.carried.fingerprint, concept.basis.value))

    def _announce(self) -> None:
        self.inputsChanged.emit()
        self.resultChanged.emit()

    @Slot(str, str)
    def setInput(self, key: str, text: str) -> None:
        if key not in self._values:
            return
        ok, value = _number(text)
        if ok and self._values[key] != value:
            self._values[key] = value
            self._announce()

    @Slot(int)
    def setSource(self, index: int) -> None:
        if 0 <= index < len(SOURCES) and SOURCES[index] != self._aero:
            self._aero = SOURCES[index]
            self._announce()

    @Slot(int)
    def setModel(self, index: int) -> None:
        if 0 <= index < len(MODELS) and MODELS[index] != self._model:
            self._model = MODELS[index]
            self._announce()

    @Property(int, notify=inputsChanged)
    def modelIndex(self) -> int:
        return MODELS.index(self._model)

    @Slot(int)
    def setProfile(self, index: int) -> None:
        if 0 <= index < len(PROFILES) and PROFILES[index] != self._profile:
            self._profile = PROFILES[index]
            self._announce()

    @Slot(int)
    def setRoughnessPreset(self, index: int) -> None:
        if 0 <= index < len(ROUGHNESS_TABLE):
            self.setInput("roughness_um", f"{ROUGHNESS_TABLE[index][1] * 1e6:.6g}")

    @Slot(str)
    def setTable(self, text: str) -> None:
        if text != self._table_text:
            self._table_text = text
            self._announce()

    @Property(bool, notify=inputsChanged)
    def hasVehicle(self) -> bool:
        return self._vehicle() is not None

    @Property(str, notify=inputsChanged)
    def upstreamMessage(self) -> str:
        if self._vehicle() is None:
            return "Choose a vehicle on Vehicle Stability first."
        if self._source.vehicle().motor is None:
            return "The vehicle has no motor; state one on Vehicle Stability."
        return ""

    @Property(int, notify=inputsChanged)
    def sourceIndex(self) -> int:
        return SOURCES.index(self._aero)

    @Property(int, notify=inputsChanged)
    def profileIndex(self) -> int:
        return PROFILES.index(self._profile)

    @Property("QVariantList", constant=True)
    def roughnessPresets(self):
        return service.roughness_presets()

    @Property(int, notify=inputsChanged)
    def roughnessPresetIndex(self) -> int:
        """The Table 3.2 row whose height is the stated roughness, or -1."""
        value = self._values["roughness_um"]
        for i, (_, height) in enumerate(ROUGHNESS_TABLE):
            if value is not None and math.isclose(value, height * 1e6, rel_tol=1e-9):
                return i
        return -1

    @Property("QVariantMap", notify=inputsChanged)
    def inputValues(self):
        values = {k: _text(v) for k, v in self._values.items()}
        concept = self._concept()
        if concept is not None:
            values["nozzle_exit_mm"] = _text(concept.exit_diameter * 1e3)
            values["thrust_reference_kpa"] = _text(concept.reference_pressure / 1e3)
        return values

    @Property(bool, notify=inputsChanged)
    def conceptInUse(self) -> bool:
        return self._concept() is not None

    @Property(str, notify=inputsChanged)
    def tableText(self) -> str:
        return self._table_text

    @Property(bool, notify=inputsChanged)
    def tableReadable(self) -> bool:
        return parse_table(self._table_text) is not None

    @Property(bool, notify=inputsChanged)
    def canCompute(self) -> bool:
        return self._question() is not None and self._inputs() is not None

    @Property(str, notify=inputsChanged)
    def inputHint(self) -> str:
        if self._vehicle() is None:
            return ""
        v = self._values
        missing = [k for k in REQUIRED if v[k] is None]
        if missing:
            return "State the site, the rail, the wind, the turbulence and the seed."
        if v["seed"] != int(v["seed"]):
            return "The seed is a whole number."
        if self._aero == AERO_ESTIMATE and v["roughness_um"] is None:
            return "The drag estimate needs the surface roughness."
        if self._aero == AERO_TABLE and parse_table(self._table_text) is None:
            return "Every table line holds four numbers: M, C_D0, C_Nα (1/rad), X_CP (m)."
        return ""

    # -- computing -------------------------------------------------------------

    @Slot()
    def compute(self) -> None:
        """The only entry point that computes."""
        if not self.canCompute:
            self._message = self.upstreamMessage or self.inputHint
            self.resultChanged.emit()
            return
        vehicle = self._vehicle()
        started = time.perf_counter()
        r = service.compute(vehicle, self._inputs(), self._question(),
                            six_dof=self._model == "6dof")
        self._seconds = time.perf_counter() - started
        self._vehicle_flown = vehicle
        self.computations += 1
        self._result = r
        self._message = ""
        self._summary.set_rows(service.summary_rows(r))
        self._events.set_rows(service.event_rows(r))
        self._equations.set_rows(service.equations(r))
        self._diagnostics.set_rows(service.diagnostics(r.solution)
                                   + service.concept_warnings(self._concept(), r.inputs))
        self._curves = service.curves(r)
        self._drag = service.drag_curve(r)
        self._trajectory = service.trajectory(r)
        self._drawing = service.drawing(vehicle, r.inputs.fin_cant)
        self._track = service.ground_track(r)
        self._assumptions.set_rows(service.assumptions(self._model == "6dof"))
        self._frames = service.frames(r)
        self._frame = 0
        self.resultChanged.emit()
        self.frameChanged.emit()

    # -- results ---------------------------------------------------------------

    def result(self):
        return self._result

    def nominal_case(self):
        """The fresh flight that reached apogee, for Flight Dispersion; else None."""
        f = self._flight()
        if f is None or not f.completed or self.resultStale:
            return None
        r = self._result
        return service.NominalCase(self._vehicle_flown, r.inputs, f.six_dof, f, r.question,
                                   self._seconds)

    def stated_case(self):
        """The launch as stated, for Controlled Flight; None while an input is missing.

        It needs no computed flight: an airframe that cannot fly alone may fly controlled.
        """
        vehicle = self._vehicle()
        if vehicle is None or vehicle.motor is None:
            return None
        inputs = self._inputs()
        return None if inputs is None else service.StatedCase(
            vehicle, inputs, self._model == "6dof", self._question())

    def _flight(self):
        return None if self._result is None else self._result.solution.value

    @Property(bool, notify=resultChanged)
    def hasResult(self) -> bool:
        return self._result is not None

    @Property(bool, notify=resultChanged)
    def hasFlight(self) -> bool:
        return self._flight() is not None

    @Property(bool, notify=resultChanged)
    def completed(self) -> bool:
        f = self._flight()
        return f is not None and f.completed

    @Property(bool, notify=resultChanged)
    def resultStale(self) -> bool:
        return self._result is not None and self._question() != self._result.question

    @Property(str, notify=resultChanged)
    def statusLabel(self) -> str:
        if self._result is None:
            return "Not computed"
        if self.resultStale:
            return "Stale — compute again"
        f = self._flight()
        if f is None:
            return "Refused"
        if not f.completed:
            return "Stopped before apogee"
        if any(d["tone"] == "warning" for d in self._diagnostics.rows()):
            return "Computed with warnings"
        return "Computed"

    @Property(str, notify=resultChanged)
    def statusTone(self) -> str:
        return {"Not computed": "neutral", "Computed": "success",
                "Refused": "danger"}.get(self.statusLabel, "warning")

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        return self._message

    @Property(QObject, constant=True)
    def summaryModel(self):
        return self._summary

    @Property(QObject, constant=True)
    def eventModel(self):
        return self._events

    @Property(QObject, constant=True)
    def equationModel(self):
        return self._equations

    @Property(QObject, constant=True)
    def diagnosticModel(self):
        return self._diagnostics

    @Property(QObject, constant=True)
    def assumptionModel(self):
        return self._assumptions

    @Property("QVariantList", notify=resultChanged)
    def altitudeCurve(self):
        return self._curves["altitude"]

    @Property("QVariantList", notify=resultChanged)
    def speedCurve(self):
        return self._curves["speed"]

    @Property("QVariantList", notify=resultChanged)
    def qCurve(self):
        return self._curves["q"]

    @Property("QVariantList", notify=resultChanged)
    def alphaCurve(self):
        return self._curves["alpha"]

    @Property("QVariantList", notify=resultChanged)
    def marginCurve(self):
        return self._curves["margin"]

    @Property("QVariantList", notify=resultChanged)
    def rollCurve(self):
        return self._curves["roll"]

    @Property("QVariantMap", notify=resultChanged)
    def groundTrack(self):
        return self._track if self._flight() is not None else {}

    @Property(bool, notify=resultChanged)
    def sixDof(self) -> bool:
        f = self._flight()
        return f is not None and f.six_dof

    @Property("QVariantList", notify=resultChanged)
    def dragCurve(self):
        return self._drag

    @Property("QVariantList", notify=resultChanged)
    def eventGuides(self):
        """Burnout and apogee as dashed time guides for the charts."""
        f = self._flight()
        if f is None:
            return []
        out = []
        for e in f.events:
            if e.key in ("burnout", "apogee"):
                out.append({"value": e.time, "axis": "x", "label": e.label.lower()})
        return out

    @Property("QVariantMap", notify=resultChanged)
    def trajectory(self):
        return self._trajectory if self._flight() is not None else {}

    @Property("QVariantMap", notify=resultChanged)
    def drawing(self):
        return self._drawing if self._flight() is not None else {}

    @Property(float, notify=resultChanged)
    def duration(self) -> float:
        return self._frames[-1]["t"] if self._frames else 0.0

    @Property(float, notify=resultChanged)
    def machLimit(self) -> float:
        f = self._flight()
        return 0.0 if f is None else min(f.mach_limit, 99.0)

    # -- the flight player -----------------------------------------------------

    @Property(int, notify=frameChanged)
    def frameCount(self) -> int:
        return len(self._frames)

    @Property(int, notify=frameChanged)
    def frameIndex(self) -> int:
        return self._frame

    @Slot(int)
    def setFrame(self, index: int) -> None:
        if not self._frames:
            return
        index = max(0, min(int(index), len(self._frames) - 1))
        if index != self._frame:
            self._frame = index
            self.frameChanged.emit()

    def _frame_value(self, key: str, default=0.0):
        return self._frames[self._frame][key] if self._frames else default

    @Property(float, notify=frameChanged)
    def frameX(self) -> float:
        return self._frame_value("x")

    @Property(float, notify=frameChanged)
    def frameZ(self) -> float:
        return self._frame_value("z")

    @Property(float, notify=frameChanged)
    def frameTheta(self) -> float:
        """Attitude above the horizontal, rad."""
        return self._frame_value("theta")

    @Property(float, notify=frameChanged)
    def frameGamma(self) -> float:
        """Direction of the air-relative velocity above the horizontal, rad."""
        return self._frame_value("gamma")

    @Property(float, notify=frameChanged)
    def frameAlpha(self) -> float:
        return self._frame_value("alpha")

    @Property(float, notify=frameChanged)
    def frameNormalShare(self) -> float:
        return self._frame_value("normalShare")

    @Property(float, notify=frameChanged)
    def frameWindShare(self) -> float:
        return self._frame_value("windShare")

    @Property(bool, notify=frameChanged)
    def frameThrusting(self) -> bool:
        return bool(self._frame_value("thrusting", False))

    @Property(bool, notify=frameChanged)
    def frameOnRail(self) -> bool:
        return bool(self._frame_value("onRail", False))

    @Property(float, notify=frameChanged)
    def frameXcg(self) -> float:
        return self._frame_value("xcg")

    @Property(float, notify=frameChanged)
    def frameXcp(self) -> float:
        return self._frame_value("xcp")

    @Property(float, notify=frameChanged)
    def frameEast(self) -> float:
        return self._frame_value("east")

    @Property(float, notify=frameChanged)
    def frameNorth(self) -> float:
        return self._frame_value("north")

    @Property(float, notify=frameChanged)
    def frameRoll(self) -> float:
        """Roll angle about the body axis, rad (the rear view turns by it)."""
        return self._frame_value("roll")

    @Property(float, notify=frameChanged)
    def frameBeta(self) -> float:
        return self._frame_value("beta")

    @Property(str, notify=frameChanged)
    def frameLabel(self) -> str:
        if not self._frames:
            return ""
        f = self._frames[self._frame]
        return (f"t {f['t']:.2f} s · h {f['z']:.0f} m · x {f['x']:.0f} m · V {f['speed']:.0f} m/s · "
                f"M {f['mach']:.2f} · q {f['q'] / 1000:.1f} kPa · θ {math.degrees(f['theta']):.1f}° · "
                f"α {math.degrees(f['alpha']):.2f}° · wind {f['wind']:.1f} m/s"
                + (f" · β {math.degrees(f['beta']):.2f}° · p {math.degrees(f['rollRate']):.0f}°/s"
                   if self.sixDof else ""))
