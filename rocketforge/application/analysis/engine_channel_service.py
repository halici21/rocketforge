"""LIQ-15: the cooling channel as concept ledger rows. Qt-free.

``build_channel`` lays the stated channel on the LIQ-14 wall, takes the hot gas
from the thermochemistry gateway and the coolant from the fluid gateway, and
marches the coolant through it (``engineering.heat_transfer.channel``). The
cooling rows of LIQ-9 then take their flux, heat and outlet pressure from that
solution. ``channel_rows`` gives the **Cooling channel** rows. Nothing has a
fallback: a missing input or a channel without a solution leaves the rows that
need it Unresolved, and one row says why in full.

It runs only from the page's Record action, through
``engine_concept_service.record_concept``. ``channel_warnings`` and
``profile_series`` read a record, so a loaded record shows the same
(``docs/engineering/design/LIQ15_COOLING_CHANNEL.md`` §6).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from rocketforge.core.errors import InputError
from rocketforge.engine.concept import (
    CHANNEL_GATE,
    CHANNEL_ROWS,
    ConceptInputs,
    ConceptRecord,
    ConceptRow,
    RowState,
)
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.cooling_channel import ChannelInputs, ChannelRoute, ProfilePoint
from rocketforge.engineering.heat_transfer import (
    ChannelDepths,
    ChannelError,
    ChannelResult,
    ChannelStation,
    ChannelWall,
    ConstantCoolant,
    CoolantEquation,
    FluidCoolant,
    HeatFluxError,
    HotGas,
    Throat,
    channel_passes,
    channel_width,
    coolant_equation,
    coolant_fluid,
    march_channel,
    sound_speed,
)
from rocketforge.physics.fluids import FluidError

from .engine_power_service import ConceptWarning, Ledger, bar_text

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis
    from .engine_contour_service import Contour

__all__ = ["CHANNEL_FIELD_DISPLAY", "CHANNEL_NOTE_ROWS", "Channel", "ROUTE_LABELS", "build_channel",
           "channel_caption", "channel_field_display", "channel_rows", "channel_warnings", "profile",
           "profile_series"]

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
MM = 1.0e-3
_TABLE = tuple((key, label, unit, False) for key, label, unit in CHANNEL_ROWS)

#: One row says it in full and the others point there.
INCOMPLETE = "the channel is not complete; its highest gas-side wall-temperature row names what is missing"
NO_SOLUTION = "the channel has no solution; its highest gas-side wall-temperature row says why"
NO_CONTOUR = "no LIQ-14 nozzle contour to lay the channel on"

#: NASA SP-8087 p. 62: liquids below 200 ft/s; gases below Mach 0.3.
LIQUID_VELOCITY, GAS_MACH = 61.0, 0.3
#: NASA SP-8087 p. 62: coolant-side wall, 850 °F against coking, 600 °F against detonation.
COOLANT_WALL_LIMITS = {"RP-1": (728.0, "coking"), "A-50": (589.0, "detonation")}
#: NASA TN D-4332: hydrogen's data leave the film equation above this wall-to-bulk ratio (p. 6), and they
#: scatter about its own equation for such an inlet (pp. 1, 14; parahydrogen's cp peaks at 42 K and 3.65 MPa).
FILM_EQUATION_RATIO = 3.5
NEAR_CRITICAL_PRESSURE, NEAR_CRITICAL_TEMPERATURE = (1.286e6, 3.65e6), 42.0
EQUATION_NOTES = {
    CoolantEquation.FILM: "Colburn's equation with properties at the film temperature",
    CoolantEquation.HEATED_TUBE: "NASA TN D-4332's equation for heated tubes; 87 % of its hydrogen data lie "
                                 "within 25 % of it, and Rocketdyne's methane data within 16 %",
}
#: NASA CR-171051 (methane, 196 to 334 bar) and CR-168277 Table VIII (natural gas: 73 bar from 289 K up,
#: 130 bar and above for a colder inlet). Colder and below 130 bar nothing was measured.
METHANE_TESTED_PRESSURE, METHANE_TESTED_TEMPERATURE = 13.0e6, 289.0
#: Two losses closer than this are one.
LOSS_AGREEMENT = 0.01

CHANNEL_NOTE_ROWS = frozenset({"highest_gas_wall", "highest_coolant_wall", "pressure_loss",
                               "highest_velocity"})
ROUTE_LABELS = {
    ChannelRoute.FROM_NOZZLE: "One pass, from the nozzle end",
    ChannelRoute.FROM_INJECTOR: "One pass, from the injector",
    ChannelRoute.PASS_AND_A_HALF: "One and a half passes",
    ChannelRoute.TWO_PASS: "Two passes, from the injector",
}

#: input field -> (page label, display unit, SI per display unit, step). Page order.
CHANNEL_FIELD_DISPLAY: tuple[tuple[str, str, str, float, float], ...] = (
    ("inlet_area_ratio", "Coolant in at A/A<sub>t</sub>", "", 1.0, 1.0),
    ("channels", "Channels at the throat", "", 1.0, 10.0),
    ("rib", "Rib thickness", "mm", MM, 0.1),
    ("chamber_depth", "Depth, chamber", "mm", MM, 0.5),
    ("throat_depth", "Depth, throat", "mm", MM, 0.5),
    ("end_depth", "Depth, cooled end", "mm", MM, 0.5),
    ("wall_thickness", "Hot-wall thickness", "mm", MM, 0.1),
    ("wall_conductivity", "Wall conductivity", "W/(m·K)", 1.0, 10.0),
    ("roughness", "Roughness", "µm", 1.0e-6, 1.0),
    ("wall_limit", "Gas-side wall limit", "K", 1.0, 10.0),
    ("coolant_density", "Coolant density", "kg/m³", 1.0, 10.0),
    ("coolant_viscosity", "Coolant viscosity", "µPa·s", 1.0e-6, 50.0),
    ("coolant_conductivity", "Coolant conductivity", "W/(m·K)", 1.0, 0.01),
)
#: What the solution needs, by the name a reason uses. The limit is not needed.
_NEEDED = (
    ("channels", "number of channels"), ("rib", "rib thickness"),
    ("chamber_depth", "channel depth at the chamber"),
    ("throat_depth", "channel depth at the throat"),
    ("wall_thickness", "hot-wall thickness"), ("wall_conductivity", "wall conductivity"),
    ("roughness", "channel roughness"))


def channel_field_display(cooling: CoolingInputs, channel: ChannelInputs
                          ) -> tuple[tuple[str, str, str, float, float], ...]:
    """The fields the page shows: those that this route, coolant and cooled wall use."""
    if channel.route is None:
        return ()
    everything = ChannelInputs(channel.route, *(1.0 for _ in CHANNEL_FIELD_DISPLAY))
    used = everything.used(stated_coolant=cooling.coolant_cp is not None,
                           cooled_area_ratio=cooling.cooled_area_ratio)
    return tuple(row for row in CHANNEL_FIELD_DISPLAY if getattr(used, row[0]) is not None)


@dataclass(frozen=True, slots=True)
class Channel:
    """The stated channel with its gas and, when there is one, its solution."""

    gas: HotGas | None
    gas_why: str
    result: ChannelResult | None = None
    why: str = ""                        # what a row that needs the solution says
    refusal: str = ""                    # and the whole of it, in one row
    mach: float | None = None            # at the fastest station
    model: str = ""
    equation: CoolantEquation = CoolantEquation.FILM

    def _at(self, x: float, area_ratio: float) -> tuple[ChannelStation, ...]:
        """The stations without area there, one for each pass."""
        return () if self.result is None else tuple(
            s for s in self.result.stations
            if s.area == 0.0 and s.area_ratio == area_ratio and s.x == x)

    def throat(self) -> tuple[ChannelStation, ...]:
        return self._at(0.0, 1.0)

    def cylinder(self, contour: "Contour") -> tuple[ChannelStation, ...]:
        wall = contour.converging
        return () if wall is None else self._at(wall.cylinder_length - wall.length,
                                                wall.contraction_ratio)


def _coolant(cooling: CoolingInputs, channel: ChannelInputs, propellant: str
             ) -> tuple[ConstantCoolant | FluidCoolant | None, str, str]:
    """``(coolant, what is missing, model)``."""
    if cooling.coolant_cp is not None:
        values = {name: getattr(channel, f"coolant_{name}")
                  for name in ("density", "viscosity", "conductivity")}
        missing = [f"coolant {name} not stated" for name, v in values.items() if v is None]
        if missing:
            return None, "; ".join(missing), ""
        return ConstantCoolant(cp=cooling.coolant_cp, **values), "", "stated mean properties"
    fluid = coolant_fluid(propellant)
    if fluid is None:
        return None, (f"no fluid model for {propellant}: state its mean cp, density, viscosity and "
                      "conductivity"), ""
    from . import fluid_property_provider as gateway

    available = gateway.availability()
    if not available.is_usable:
        return None, (f"no fluid model is installed. {available.detail} Or state the coolant's mean "
                      "properties"), ""
    return FluidCoolant(gateway.property_provider(), fluid), "", fluid.name.lower()


def build_channel(basis: "ConceptBasis", inputs: ConceptInputs, contour: "Contour | None"
                  ) -> Channel | None:
    """The channel of this concept; ``None`` when no route is stated."""
    from .engine_cooling_service import hot_gas

    cooling, channel = inputs.cooling, inputs.channel
    if channel.route is None:
        return None
    gas, gas_why = ((None, "throat curvature not stated") if cooling.throat_curvature is None
                    else hot_gas(basis))
    missing = [] if gas is not None else [gas_why]
    missing += [f"{name} not stated" for key, name in (
        ("coolant", "coolant"), ("coolant_share", "coolant share"),
        ("inlet_temperature", "coolant inlet temperature"),
        ("inlet_pressure", "coolant inlet pressure"),
        ("cooled_area_ratio", "area ratio where the cooled wall ends"))
        if getattr(cooling, key) is None]
    end, exit_ = cooling.cooled_area_ratio, basis.sizing.value("area_ratio")
    if end is not None and exit_ is not None and end > exit_:
        missing.append(f"the cooled wall ends at A/At {end:g}, beyond the nozzle exit at {exit_:g}")
        end = None
    behind = end is not None and end > 1.0
    if contour is None:
        missing.append(NO_CONTOUR)
    else:
        missing += [why for why in (contour.converging_why,
                                    contour.diverging_why if behind else "") if why]
    needed = list(_NEEDED)
    if behind:
        needed.insert(4, ("end_depth", "channel depth at the cooled end"))
    if channel.route is ChannelRoute.PASS_AND_A_HALF:
        needed.insert(0, ("inlet_area_ratio", "area ratio where the coolant enters"))
    missing += [f"{name} not stated" for key, name in needed if getattr(channel, key) is None]
    coolant, model, equation = None, "", CoolantEquation.FILM
    if cooling.coolant is not None:
        propellant = getattr(basis.sizing.definition.point, cooling.coolant)
        coolant, why, model = _coolant(cooling, channel, propellant)
        equation = coolant_equation(propellant)
        if why:
            missing.append(why)
    if missing:
        return Channel(gas, gas_why, why=INCOMPLETE, refusal="; ".join(missing))

    assert gas is not None and coolant is not None and contour is not None and end is not None
    assert contour.converging is not None and cooling.coolant_share is not None
    assert cooling.inlet_temperature is not None and cooling.inlet_pressure is not None
    assert cooling.throat_curvature is not None
    diameter = basis.sizing.value("throat_diameter")
    try:
        passes = channel_passes(
            contour.converging, contour.diverging if behind else None, route=channel.route,
            channels=int(channel.channels),                      # type: ignore[arg-type]
            depths=ChannelDepths(channel.chamber_depth, channel.throat_depth,  # type: ignore
                                 channel.end_depth if behind else None),
            cooled_area_ratio=end, inlet_area_ratio=channel.inlet_area_ratio)
        result = march_channel(
            gas, Throat(diameter, cooling.throat_curvature * diameter / 2.0), passes,
            _wall(channel), coolant,
            coolant_flow=cooling.coolant_share * basis.sizing.value(f"{cooling.coolant}_mass_flow"),
            inlet_temperature=cooling.inlet_temperature, inlet_pressure=cooling.inlet_pressure,
            gas_side_factor=1.0 if cooling.bartz_factor is None else cooling.bartz_factor,
            equation=equation)
        fastest = max(result.stations, key=lambda s: s.velocity)
        sound = sound_speed(coolant, fastest.coolant_temperature, fastest.pressure)
    except (ChannelError, HeatFluxError, FluidError, InputError) as error:
        return Channel(gas, gas_why, why=NO_SOLUTION, refusal=str(error), model=model)
    return Channel(gas, gas_why, result, model=model, equation=equation,
                   mach=None if sound is None else fastest.velocity / sound)


def _wall(channel: ChannelInputs) -> ChannelWall:
    return ChannelWall(rib=channel.rib, thickness=channel.wall_thickness,      # type: ignore
                       conductivity=channel.wall_conductivity, roughness=channel.roughness)


def _place(station: ChannelStation, passes: int) -> str:
    side = " ahead of the throat" if station.x < 0.0 else ""
    number = f", pass {station.passage}" if passes > 1 else ""
    return f"at A/At {station.area_ratio:.4g}{side}{number}"


def _two_walls(stations: Sequence[ChannelStation]) -> str:
    """What the note says where the search met two wall temperatures that balance the heat."""
    gaps = [s.gas_wall - s.other_wall for s in stations if s.other_wall is not None]
    return "" if not gaps else (
        "; near the coolant's critical point a second wall temperature, up to "
        f"{max(gaps):,.0f} K cooler, also balances the heat, and the hotter one is used")


def _throat_width(basis: "ConceptBasis", channel: ChannelInputs) -> tuple[float | None, str]:
    missing = [f"{name} not stated" for key, name in _NEEDED
               if key in ("channels", "rib", "wall_thickness") and getattr(channel, key) is None]
    diameter = basis.sizing.value("throat_diameter")
    if diameter is None:
        missing.append("no throat diameter from LIQ-4")
    if missing:
        return None, "; ".join(missing)
    width = (2.0 * math.pi * (diameter / 2.0 + channel.wall_thickness) / channel.channels
             - channel.rib)
    return (width, "") if width > 0.0 else (None, "the ribs take the whole circumference")


def _liq6_loss(basis: "ConceptBasis", coolant: str | None) -> tuple[RowState, float | None, str]:
    if coolant is None:
        return U, None, "coolant not stated"
    branch = next(b for b in (basis.injector.oxidiser, basis.injector.fuel)
                  if b.branch.value == coolant)
    line = next((x for x in branch.ledger if x.key == "cooling_jacket_loss"), None)
    if line is not None and line.value is not None:
        return S, line.value, ""
    if line is not None and line.status == "not_applicable":
        return NA, None, f"declared not applicable for the {coolant} branch in LIQ-6"
    return U, None, f"not stated for the {coolant} branch in LIQ-6"


def channel_rows(basis: "ConceptBasis", inputs: ConceptInputs, channel: Channel | None
                 ) -> list[ConceptRow]:
    """The "Cooling channel" group, or nothing without a route."""
    if channel is None:
        return []
    stated, cooling, result = inputs.channel, inputs.cooling, channel.result
    assert stated.route is not None
    ledger = Ledger(_TABLE, "channel", CHANNEL_GATE)
    ledger.put("route", S, text=ROUTE_LABELS[stated.route])
    if stated.route is ChannelRoute.PASS_AND_A_HALF:
        ledger.stated("inlet_area_ratio", stated.inlet_area_ratio)
    else:
        ledger.put("inlet_area_ratio", NA, reason="this route enters at an end of the cooled wall")
    for key in ("channels", "rib", "chamber_depth", "throat_depth", "wall_thickness",
                "wall_conductivity", "roughness", "wall_limit"):
        ledger.stated(key, getattr(stated, key))
    if cooling.cooled_area_ratio == 1.0:
        ledger.put("end_depth", NA, reason="the cooled wall ends at the throat")
    else:
        ledger.stated("end_depth", stated.end_depth)
    for key in ("coolant_density", "coolant_viscosity", "coolant_conductivity"):
        if cooling.coolant_cp is None:
            ledger.put(key, NA, reason="they go with a stated cp; a fluid model has its own")
        else:
            ledger.stated(key, getattr(stated, key))
    ledger.computed("throat_width", *_throat_width(basis, stated))

    why = channel.why
    if result is None:
        for key in ("throat_gas_wall", "throat_coolant_wall", "throat_coefficient",
                    "highest_coolant_wall", "pressure_loss", "highest_velocity", "highest_mach",
                    "lowest_reynolds"):
            ledger.computed(key, None, why)
        ledger.computed("highest_gas_wall", None, channel.refusal)
    else:
        stations, passes = result.stations, result.stations[-1].passage
        throat = max(channel.throat(), key=lambda s: s.gas_wall)
        ledger.computed("throat_gas_wall", throat.gas_wall, "",
                        note="the hotter pass" if passes > 1 and len(channel.throat()) > 1 else "")
        ledger.computed("throat_coolant_wall", throat.coolant_wall, "")
        ledger.computed("throat_coefficient", throat.coefficient, "",
                        note=EQUATION_NOTES[channel.equation])
        gas_side = max(stations, key=lambda s: s.gas_wall)
        ledger.computed("highest_gas_wall", gas_side.gas_wall, "",
                        note=_place(gas_side, passes) + _two_walls(stations) + "; NASA TM-107318 puts such predictions at "
                        "10 to 20 %, and the tube curvature that cools a throat better is left out")
        wet = max(stations, key=lambda s: s.coolant_wall)
        ledger.computed("highest_coolant_wall", wet.coolant_wall, "", note=_place(wet, passes))
        ledger.computed("pressure_loss", result.pressure_loss, "",
                        note="manifold to manifold; the losses inside the manifolds and in the turn "
                             "between two passes are not in it")
        fastest = max(stations, key=lambda s: s.velocity)
        ledger.computed("highest_velocity", fastest.velocity, "", note=_place(fastest, passes))
        if channel.mach is None:
            ledger.put("highest_mach", NA, reason="stated mean properties have no speed of sound")
        else:
            ledger.computed("highest_mach", channel.mach, "")
        ledger.computed("lowest_reynolds", min(s.reynolds for s in stations), "")
    state, loss, reason = _liq6_loss(basis, cooling.coolant)
    ledger.put("stated_loss", state, loss, reason)
    return [replace(row, source="LIQ-6") if row.key == "stated_loss" else row
            for row in ledger.rows()]


def profile(channel: Channel | None) -> tuple[ProfilePoint, ...]:
    """What the record keeps of the solution, station by station."""
    if channel is None or channel.result is None:
        return ()
    return tuple(ProfilePoint(s.passage, s.x, s.area_ratio, s.heat_flux, s.gas_wall,
                              s.coolant_wall, s.coolant_temperature, s.pressure)
                 for s in channel.result.stations)


# =============================================================================
# from a record's own rows
# =============================================================================

def _loss_text(loss: float) -> str:
    """Three digits, as the row: more than that is the grid's (``V4_NUMERICS.md``)."""
    return f"{loss / 1.0e5:.3g} bar"


def channel_warnings(record: ConceptRecord) -> tuple[ConceptWarning, ...]:
    """What the designer should look at. Nothing here stops a record."""
    def value(row_id: str) -> float | None:
        row = record.row(row_id)
        return row.value if row is not None and row.known else None

    out = []
    hottest, limit = value("channel.highest_gas_wall"), value("channel.wall_limit")
    if hottest is not None and limit is None:
        out.append(ConceptWarning("WALL_LIMIT_NOT_STATED",
                                  "No limit is stated for the gas-side wall, so its temperature is "
                                  "not checked."))
    elif hottest is not None and limit is not None and hottest > limit:
        out.append(ConceptWarning("WALL_OVER_LIMIT",
                                  f"The gas-side wall reaches {hottest:,.0f} K, above the stated "
                                  f"limit of {limit:,.0f} K."))
    loss, stated = value("channel.pressure_loss"), value("channel.stated_loss")
    coolant = record.inputs.cooling.coolant
    if loss is not None and stated is None:
        out.append(ConceptWarning("JACKET_LOSS_DIFFERS",
                                  f"The channel loses {_loss_text(loss)} and LIQ-6 has no jacket loss "
                                  f"for the {coolant} branch, so its required pressure leaves the "
                                  "channel out."))
    elif (loss is not None and stated is not None
          and abs(loss - stated) > LOSS_AGREEMENT * max(loss, stated)):
        out.append(ConceptWarning("JACKET_LOSS_DIFFERS",
                                  f"The channel loses {_loss_text(loss)}. LIQ-6 states "
                                  f"{bar_text(stated)} for the {coolant} jacket, and its required "
                                  "pressure is built on that."))
    velocity, mach = value("channel.highest_velocity"), value("channel.highest_mach")
    if mach is not None and mach > GAS_MACH:
        out.append(ConceptWarning("COOLANT_TOO_FAST",
                                  f"The coolant reaches Mach {mach:.2f}. NASA SP-8087 (p. 62) keeps "
                                  "a gas below 0.3, and below 0.5 in any case."))
    elif mach is None and velocity is not None and velocity > LIQUID_VELOCITY:
        out.append(ConceptWarning("COOLANT_TOO_FAST",
                                  f"The coolant reaches {velocity:,.0f} m/s. NASA SP-8087 (p. 62) "
                                  "keeps a liquid below 61 m/s."))
    side = record.row("channel.throat_coefficient")
    if side is not None and side.known and side.note == EQUATION_NOTES[CoolantEquation.FILM]:
        ratio = max((p.coolant_wall / p.coolant_temperature for p in record.profile), default=0.0)
        if ratio > FILM_EQUATION_RATIO:
            out.append(ConceptWarning(
                "COOLANT_SIDE_UNTESTED",
                f"The coolant-side wall reaches {ratio:.1f} times the coolant's temperature. NASA's "
                f"hydrogen data leave this record's coolant equation above {FILM_EQUATION_RATIO:g} (TN "
                "D-4332, p. 6); above it the equation showed hydrogen's wall too cold."))
    elif side is not None and side.known:
        pressure, inlet = value("cooling.coolant_inlet_pressure"), value("cooling.coolant_inlet_temperature")
        coolant = record.row("cooling.coolant")
        if pressure is None or inlet is None or coolant is None:
            pass
        elif coolant.text.startswith("LCH4 "):
            if inlet < METHANE_TESTED_TEMPERATURE and pressure < METHANE_TESTED_PRESSURE:
                out.append(ConceptWarning(
                    "COOLANT_SIDE_UNTESTED",
                    f"The methane enters at {inlet:,.0f} K and {bar_text(pressure)}. The measurements behind "
                    f"the coolant equation begin at {bar_text(METHANE_TESTED_PRESSURE)} for methane this cold "
                    "(NASA CR-168277, CR-171051). Closer to its critical point the real coefficient can be "
                    "lower and the wall hotter."))
        elif (inlet < NEAR_CRITICAL_TEMPERATURE
                and NEAR_CRITICAL_PRESSURE[0] <= pressure <= NEAR_CRITICAL_PRESSURE[1]):
            out.append(ConceptWarning(
                "COOLANT_NEAR_CRITICAL",
                f"The hydrogen enters at {inlet:,.0f} K and {bar_text(pressure)}, near its critical point. "
                "Only 40 % of NASA's data there lie within 25 % of the coolant equation (TN D-4332, p. 14)."))
    row, wet = record.row("cooling.coolant"), value("channel.highest_coolant_wall")
    if row is not None and wet is not None:
        published = next((v for name, v in COOLANT_WALL_LIMITS.items()
                          if row.text.startswith(f"{name} ")), None)
        if published is not None and wet > published[0]:
            out.append(ConceptWarning("COOLANT_WALL_ABOVE_PUBLISHED_LIMIT",
                                      f"The wall on the coolant side reaches {wet:,.0f} K. NASA "
                                      f"SP-8087 (p. 62) keeps it below {published[0]:,.0f} K with "
                                      f"this coolant, against {published[1]}."))
    return tuple(out)


def channel_caption(record: ConceptRecord | None) -> str:
    """What the drawn profile is, in words."""
    if record is None or not record.profile:
        return ""
    row = record.row("channel.route")
    assert row is not None
    text = f"{row.text}. The injector is on the left and the cooled end on the right."
    if record.profile[-1].passage > 1:
        text += " Dashed: the first pass."
    return text + " One-dimensional; nothing here is measured."


def profile_series(record: ConceptRecord | None) -> dict[str, list[dict[str, Any]]]:
    """The recorded profile as chart curves over the axial position, mm: one per pass."""
    out: dict[str, list[dict[str, Any]]] = {}
    points = () if record is None else record.profile
    passes = sorted({p.passage for p in points})
    for name, scale in (("gas_wall", 1.0), ("coolant_wall", 1.0), ("coolant_temperature", 1.0),
                        ("heat_flux", 1.0e-6), ("pressure", 1.0e-5)):
        out[name] = [{"passage": number, "points": [
            {"x": 1.0e3 * p.x, "y": scale * getattr(p, name)} for p in points
            if p.passage == number]} for number in passes]
    return out
