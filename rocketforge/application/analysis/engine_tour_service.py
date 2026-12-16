"""The walk through a cycle: its steps, and what each part and stream does. Qt-free.

``cycle_tour(topology, record)`` gives the steps of a drawing and, for every
component and stream on it, an explanation with the ledger rows that belong to
it (``ENGINE_CONCEPT_ANIMATION.md`` §5). Without a record there are no rows.

The texts say which stream goes where and why, and hold **no number**: every
value comes from the record through ``engine_schematic_service.value_row``. A
relation is quoted from the design document that has the model. A step names only
what the topology has.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final

from rocketforge.engine.concept import ConceptRecord

from . import engine_schematic_service as schematic
from .engine_schematic_service import (
    BRANCHES,
    EXPANDER,
    FULL_FLOW,
    FUEL,
    GAS_GENERATOR,
    OPEN,
    OX,
    PRESSURE_FED,
    STAGED,
    Link,
    Topology,
    ValueRow,
)

__all__ = ["CYCLES", "Stop", "Tour", "comparison", "component_text", "cycle_tour", "stream_rows",
           "stream_title"]

#: The cycles with a model, in the order of the lesson: (cycle, title).
CYCLES: Final = ((PRESSURE_FED, "Pressure-fed"), (GAS_GENERATOR, "Gas generator"),
                 (EXPANDER, "Closed expander"), (STAGED, "Staged combustion"),
                 (FULL_FLOW, "Full-flow staged combustion"))
_OTHER: Final = {OX: FUEL, FUEL: OX}
NO_FLOW_ROW: Final = "The ledger has no row for this stream's own flow."


@dataclass(frozen=True, slots=True)
class Stop:
    """One thing to look at: its words, its relation, what it lights up, its rows."""

    title: str
    text: str
    relation: str = ""
    source: str = ""                        # the design document of the relation
    lit: tuple[str, ...] = ()               # component and stream keys; empty: everything
    values: tuple[ValueRow, ...] = ()


@dataclass(frozen=True, slots=True)
class Tour:
    whole: Stop
    steps: tuple[Stop, ...]
    picks: dict[str, Stop] = field(default_factory=dict)


# =============================================================================
# the summary and the steps of each cycle
# =============================================================================

_WHOLE: Final = {
    PRESSURE_FED: "The supply pressure alone pushes both propellants into the chamber. There is "
                  "no pump, no turbine and no power cycle.",
    GAS_GENERATOR: "A small burner beside the chamber makes the gas that drives the turbine. The "
                   "spent gas is dumped, so its propellant gives less thrust than the rest.",
    EXPANDER: "The coolant takes heat from the chamber wall and drives the turbine with it. "
              "Nothing burns before the chamber, and nothing is dumped.",
    STAGED: "A preburner burns one propellant with a little of the other. The gas drives the "
            "turbine and then burns again in the chamber, so nothing is dumped.",
    FULL_FLOW: "Two preburners burn all the propellant, one rich in fuel and one rich in oxidiser. "
               "Each gas drives its own turbine and then burns in the chamber.",
    OPEN: "The record leaves the feed or the cycle open, so the drawing shows only what is known. "
          "The notes under it say what is missing.",
}


class _Steps:
    def __init__(self, top: Topology) -> None:
        self.top = top
        self.out: list[Stop] = []

    def links(self, *pairs: tuple[str, str]) -> list[Link]:
        """The streams of the drawing between these ends; an empty end means any."""
        return [k for k in self.top.links
                if any(k.source.startswith(a) and k.target.startswith(b) for a, b in pairs)]

    def add(self, title: str, text: str, links: Iterable[Link], boxes: Iterable[str] = (),
            relation: str = "", source: str = "") -> None:
        """Skipped when the drawing has none of it. A lit stream lights both its ends."""
        links = list(links)
        wanted = [b for b in boxes if self.top.component(b) is not None]
        ends = [e for k in links for e in (k.source, k.target)]
        if not links and not wanted:
            return
        lit = tuple(dict.fromkeys([*wanted, *ends, *(k.key for k in links)]))
        self.out.append(Stop(title, text, relation, source, lit))


def _cooled(s: _Steps) -> None:
    b = s.top.coolant
    if not b or s.top.component("jacket") is None:
        return
    s.add(f"The {b} cools the wall",
          f"The {b} passes the cooling jacket before anything else. Heat crosses the chamber wall "
          "into it and returns to the injector with it, so it is not lost.",
          [*s.links(("supply", "jacket"), ("pump", "jacket")), *s.links(("chamber", "jacket"))],
          relation="h_out = h_in + Q / ṁ_coolant", source="LIQ-9 §3.4")


def _chamber(s: _Steps) -> None:
    s.add("The propellants burn and the nozzle expands the gas",
          "The injector takes a pressure drop from each branch and lets it into the chamber. The "
          "hot gas speeds up through the throat and expands to the exit.",
          [], ("injector", "chamber", "nozzle"),
          relation="F = Cf · p_c · A_t", source="LIQ-4")


def _suction(s: _Steps) -> None:
    s.add("Both propellants reach their pumps",
          "With pumps, a supply only has to hold the pump's inlet pressure. The chamber pressure "
          "comes from the pumps, not from the tanks.",
          s.links(("supply", "pump")))
    s.add("The pumps raise the pressure",
          "Each pump lifts its branch to the pressure the rest of the path needs. Its power grows "
          "with flow and pressure rise, and is smaller for a dense propellant.",
          [], ("pump.oxidiser", "pump.fuel"),
          relation="P = ṁ · Δp / (ρ · η_pump)", source="LIQ-8 §3.1")


def _pressure_fed(s: _Steps) -> None:
    s.add("The supplies push the propellants",
          "Each supply stands above the chamber pressure by the injector drop and every loss on "
          "the way. That is why the tanks of such an engine are strong and its chamber pressure is "
          "kept low.",
          s.links(("supply", "")),
          relation="p_required = p_c + Δp_injector + losses", source="LIQ-10 §3.1")
    _cooled(s)
    s.add("Both branches enter the injector",
          "Nothing is taken from them to drive a machine, so all the propellant enters the chamber "
          "as it came.",
          s.links(("supply", "injector"), ("jacket", "injector")),
          relation="ṁ_chamber = ṁ_oxidiser + ṁ_fuel", source="LIQ-4")


def _gas_generator(s: _Steps) -> None:
    _cooled(s)
    s.add("The chamber's propellant goes to the injector",
          "This is the main flow. It goes from the pumps to the chamber and does not pass the "
          "turbine.",
          s.links(("pump", "injector"), ("jacket", "injector")))
    s.add("A part of each propellant leaves for the gas generator",
          "The gas generator is fed by the same pumps. Its flow comes on top of the chamber's, so "
          "the pumps must raise the pressure of that flow too.",
          s.links(("pump", "burner")),
          relation="ṁ_pump = ṁ_chamber + ṁ_drive share", source="LIQ-8 §3.1")
    s.add("The gas generator makes the drive gas",
          "It burns at a mixture ratio of its own, because the turbine could not stand the "
          "chamber's temperature. Its gas goes to the turbine.",
          s.links(("burner", "turbine")))
    s.add("The turbine drives both pumps",
          "The gas expands through the turbine, and the shaft carries the power to the pumps. The "
          "cycle closes when the turbine gives exactly what the pumps and the mechanical loss "
          "take.",
          s.links(("turbine", "pump")),
          relation="η_m · P_turbine = P_oxidiser + P_fuel", source="LIQ-8 §3.3")
    s.add("The spent gas is dumped",
          "It leaves the engine and gives less thrust per kilogram than the chamber does. This is "
          "the price of the cycle: the engine's specific impulse is below the chamber's.",
          s.links(("turbine", "exhaust")),
          relation="Isp_engine = (Isp_c · ṁ_c + Isp_exhaust · ṁ_drive) / (ṁ_c + ṁ_drive)",
          source="LIQ-8 §3.4")


def _expander(s: _Steps) -> None:
    b = s.top.coolant
    name = b or "coolant"
    if b:
        s.add(f"The {_OTHER[b]} goes to the injector",
              f"The {_OTHER[b]} has no part in driving the turbine. Its pump only has to reach the "
              "injector.",
              s.links((f"pump.{_OTHER[b]}", "injector")))
    s.add(f"The {name} takes heat from the wall",
          f"The {name} passes the jacket and leaves it warmer. This heat is the only energy the "
          "turbine gets, so the heat load of the wall limits the cycle.",
          [*s.links(("pump", "jacket")), *s.links(("chamber", "jacket"))], ("jacket",),
          relation="h_out = h_in + Q / ṁ_coolant", source="LIQ-9 §3.4")
    s.add("The warm coolant drives the turbine",
          "Only the flow the turbine needs goes through it. The shaft carries the power to both "
          "pumps.",
          s.links(("jacket", "turbine"), ("turbine", "pump")),
          relation="ṁ_turbine = (P_oxidiser + P_fuel) / (η_m · w)", source="LIQ-10 §3.7")
    s.add("The rest goes past the turbine",
          "The coolant that the turbine does not need joins the same injector. If the turbine "
          "needed more than there is, the cycle would not close.",
          s.links(("jacket", "injector")),
          relation="bypass = 1 − ṁ_turbine / ṁ_coolant", source="LIQ-10 §3.7")
    s.add("The turbine exhaust enters the chamber",
          "Nothing is dumped. The turbine stands in line with the chamber, so the pump must also "
          "supply the pressure the turbine takes.",
          s.links(("turbine", "injector")),
          relation="p_turbine out = p_c + Δp_injector", source="LIQ-10 §3.1")


def _staged(s: _Steps) -> None:
    d = s.top.drive
    _cooled(s)
    if d:
        m = _OTHER[d]
        direct = s.links((f"pump.{d}", "injector"),
                         *((("jacket", "injector"),) if s.top.coolant == d else ()))
        s.add(f"The {d} goes to the preburner",
              f"The preburner runs rich in {d}. "
              + (f"A stated share of the {d} passes through it, and the rest goes straight to the "
                 "injector." if direct else f"All the {d} passes through it."),
              [*s.links((f"pump.{d}", "burner")),
               *(s.links(("jacket", "burner")) if s.top.coolant == d else []), *direct],
              relation=f"ṁ_preburner, {d} = y · ṁ_{d}", source="LIQ-10 §3.3")
        s.add(f"The {m} goes to the injector",
              f"The main {m} pump only has to reach the injector, not the higher pressure of the "
              "preburner.",
              [*s.links((f"pump.{m}", "injector")),
               *(s.links(("jacket", "injector")) if s.top.coolant == m else [])])
        s.add(f"A kick pump lifts a little {m}",
              f"The preburner needs some {m} at a higher pressure. A second, small pump raises "
              "just that part, so the whole branch does not have to be pumped so high.",
              s.links(("", "kick"), ("kick", "")))
    else:
        s.add("Both propellants go to the preburner",
              "Which one it is rich in is open in this record, so the lines past the preburner "
              "are not drawn.",
              s.links(("pump", "burner")))
    s.add("The preburner makes the drive gas",
          "Far from the chamber's mixture ratio the gas is cool enough for a turbine. Its pressure "
          "is an output: the lowest one at which the turbine can drive the pumps.",
          s.links(("burner", "turbine")))
    s.add("The turbine drives all the pumps",
          "The shaft carries the power to both main pumps and the kick pump. A higher preburner "
          "pressure gives the turbine more work and the pumps more to do.",
          s.links(("turbine", "pump"), *((("pump", "kick"),) if d else ())),
          relation="η_m · P_turbine = P_oxidiser + P_fuel + P_kick", source="LIQ-10 §3.3")
    s.add("The turbine exhaust burns again",
          "It enters the main chamber with the rest, so no propellant is dumped. The price is a "
          "higher pump discharge pressure, because the turbine stands in line with the chamber.",
          s.links(("turbine", "injector")),
          relation="p_turbine out = p_c + Δp_injector", source="LIQ-10 §3.1")


def _full_flow(s: _Steps) -> None:
    _cooled(s)
    s.add("Each propellant splits between two preburners",
          "The oxidiser-rich preburner takes most of the oxidiser and a little fuel. The fuel-rich "
          "one takes most of the fuel and a little oxidiser. No propellant goes around them.",
          [k for k in s.top.links if k.target.startswith("burner")],
          relation="all of ṁ_oxidiser and ṁ_fuel pass the preburners", source="LIQ-10 §3.4")
    s.add("Two gases drive two turbines",
          "With all the propellant in the drive gas, the turbines can do their work at a lower "
          "temperature than with a part of it.",
          s.links(("burner", "turbine")))
    s.add("Each turbine drives its own pump",
          "The fuel-rich gas drives the fuel pump and the oxidiser-rich gas the oxidiser pump. The "
          "two shafts are still coupled: both pumps must reach the higher of the two preburner "
          "pressures.",
          s.links(("turbine", "pump")),
          relation="η_m · P_turbine = P_pump, on each shaft", source="LIQ-10 §3.4")
    s.add("Both exhausts burn in the chamber",
          "The two propellants arrive at the injector as gases, one rich in each. Nothing is "
          "dumped.",
          s.links(("turbine", "injector")),
          relation="p_turbine out = p_c + Δp_injector", source="LIQ-10 §3.1")


_STEPS: Final = {GAS_GENERATOR: _gas_generator, EXPANDER: _expander, STAGED: _staged,
                 FULL_FLOW: _full_flow}


# =============================================================================
# one component, one stream
# =============================================================================

def component_text(top: Topology, key: str) -> str:
    """What one component does. It names only what the model has."""
    component = top.component(key)
    assert component is not None, key
    kind = component.kind
    branch = key.partition(".")[2]
    if kind == "supply":
        return ("The boundary of the concept on this side. It stands for the tank and its lines, "
                "which the concept does not hold.")
    if key == "kick":
        return ("A small pump after the main one. It raises only the part that the preburner "
                "needs, to the preburner's feed pressure.")
    if kind == "pump":
        return (f"It raises the pressure of the whole {branch} branch. The model takes one density "
                "through the pump. It has no pump speed, so a turning wheel here means only that "
                "this part turns.")
    if kind == "turbine":
        what = "The warm coolant" if top.cycle == EXPANDER else "The drive gas"
        return (f"{what} expands through it, and the shaft carries the power to "
                + (f"the {branch} pump." if branch else "the pumps.")
                + " The model has no turbine speed and no stages.")
    if kind == "burner":
        rich = f" It is rich in {branch or top.drive}." if branch or top.drive else ""
        if top.cycle == GAS_GENERATOR:
            return ("A small burner that makes gas for the turbine only. Its mixture ratio and "
                    "pressure are stated; its gas temperature follows from them.")
        return ("It burns propellant before the main chamber and makes the gas for the turbine."
                + rich + " Its pressure is an output of the balance.")
    if kind == "jacket":
        return ("The coolant takes up the heat that crosses the chamber wall. The wall temperature "
                "is stated, and the model has no channels and no flow direction along the wall.")
    if kind == "injector":
        return ("It lets both propellants into the chamber through a stated pressure drop. The "
                "drop sets the orifice area and the velocity of each branch.")
    if kind == "chamber":
        return ("The propellants burn at the chamber pressure. The gas state is a chemical "
                "equilibrium, not a flame: the model has no place where the burning ends.")
    if kind == "nozzle":
        return ("The gas reaches the speed of sound at the throat and expands to the exit. The "
                "expansion is ideal and one-dimensional, without a wall contour.")
    return ("The spent drive gas leaves the engine here. It is a boundary of the concept: the "
            "model has no exhaust duct.")


def stream_title(top: Topology, link: Link) -> str:
    names = {c.key: c.title for c in top.components}
    sign = " — " if link.kind == "shaft" else " → "
    word = {"gas": "drive gas"}.get(link.kind, link.kind)
    return f"{names[link.source]}{sign}{names[link.target]} ({word})"


def _stream_text(top: Topology, link: Link) -> str:
    """Where the stream goes and why. Uses only the ends, the kind and the cycle."""
    a, b = link.source.partition(".")[0], link.target.partition(".")[0]
    kind = link.kind
    if kind == "shaft":
        if b == "kick":
            return "The kick pump sits on the same shaft. The one turbine drives it as well."
        return ("The turbine's power reaches the pump through the shaft, less the mechanical loss. "
                "Nothing flows along it.")
    if kind == "heat":
        return ("Heat crosses the wall from the hot gas into the coolant, from the injector face "
                "to the end of the cooled wall.")
    if a == "supply":
        return {"pump": f"The {kind} enters its pump at the stated inlet pressure.",
                "jacket": f"The {kind} goes to the jacket first, because it is the coolant."}.get(
                    b, f"The {kind} goes straight to the injector, at the pressure of its supply.")
    if b == "jacket":
        return f"The {kind} is the coolant, so it leaves its pump for the jacket."
    if a == "burner":
        return "The gas enters the turbine at the pressure and temperature of its burner."
    if a == "turbine":
        if b == "exhaust":
            return "The spent gas leaves the engine. It does not reach the chamber."
        return ("The exhaust enters the chamber, so the turbine can only expand down to the "
                "injector's pressure.")
    if a == "kick":
        return f"The {kind} enters the preburner at the higher pressure that the kick pump gives."
    after = "has cooled the wall and" if a == "jacket" else "leaves the pump and"
    if b == "turbine":
        return "The warm coolant drives the turbine. This is the part that the turbine needs."
    if b == "kick":
        return (f"A part of the {kind} {after} goes to the kick pump, which raises it to the "
                "preburner's feed pressure.")
    if b == "burner":
        if top.cycle == GAS_GENERATOR:
            return (f"A part of the {kind} leaves the pump for the gas generator. It comes on top "
                    "of the flow for the chamber.")
        return f"The {kind} {after} enters the preburner."
    if top.cycle == EXPANDER and a == "jacket":
        return "The coolant that the turbine does not need goes past it to the injector."
    if top.cycle == STAGED and kind == top.drive:
        return (f"The {kind} that does not pass the preburner {after} goes straight to the "
                "injector.")
    return f"The {kind} {after} goes to the main injector."


def stream_rows(top: Topology, link: Link) -> tuple[tuple[tuple[str, str], ...], str]:
    """``(rows, note)``: the ledger rows of one stream, and what the ledger lacks.

    A row is listed only when it is a value **of this stream** at one of its
    ends. A flow that would have to be worked out from other rows is not (S6).
    """
    a, b = link.source.partition(".")[0], link.target.partition(".")[0]
    branch = link.source.partition(".")[2] or link.target.partition(".")[2]
    tail = f".{branch}" if top.cycle == FULL_FLOW and branch else ""
    kind = link.kind
    flow = {OX: ("Flow", "chamber.oxidiser_mass_flow"),
            FUEL: ("Flow", "chamber.fuel_mass_flow")}.get(kind)
    discharge = {OX: ("p", "cycle.pump_discharge_pressure.oxidiser"),
                 FUEL: ("p", "cycle.pump_discharge_pressure.fuel")}.get(kind)
    if top.cycle == GAS_GENERATOR and discharge:                 # LIQ-8 P3
        discharge = ("p", f"injector.required_pressure.{kind}")
    after_jacket = (("p", "cooling.coolant_outlet_pressure"),
                    ("T", "cooling.coolant_outlet_temperature"))
    if kind == "shaft":
        if b == "kick":
            other = _OTHER.get(top.drive, "")
            return (("Power", f"cycle.kick_pump_power.{other}"),), ""
        return (("Pump power", f"cycle.pump_power.{link.target.partition('.')[2]}"),
                ("η_m", "cycle.mechanical_efficiency")), ""
    if kind == "heat":
        return (("Heat", "cooling.heat_load"), ("q throat", "cooling.throat_heat_flux"),
                ("q cylinder", "cooling.chamber_heat_flux"),
                ("Wall area", "cooling.cooled_wall_area")), ""
    if a == "supply":
        temperature = ("T", f"requirement.{kind}_temperature")
        if b == "pump":
            return (("Flow", f"cycle.pump_flow.{kind}"),
                    ("p", f"cycle.pump_inlet_pressure.{kind}"), temperature), ""
        if b == "jacket":
            return (("Flow", "cooling.coolant_flow"), ("p", "cooling.coolant_inlet_pressure"),
                    ("T", "cooling.coolant_inlet_temperature")), ""
        assert flow is not None
        return (flow, ("p", f"injector.required_pressure.{kind}"), temperature), ""
    if b == "jacket":
        return (("Flow", "cooling.coolant_flow"), ("p", "cooling.coolant_inlet_pressure"),
                ("T", "cooling.coolant_inlet_temperature")), ""
    if a == "burner":
        return (("Flow", f"cycle.turbine_flow{tail}"), ("p", f"cycle.drive_pressure{tail}"),
                ("T", f"cycle.turbine_gas_temperature{tail}")), ""
    if a == "turbine":
        return (("Flow", f"cycle.turbine_flow{tail}"),
                ("p", f"cycle.turbine_exit_pressure{tail}"),
                ("T", f"cycle.turbine_exit_temperature{tail}")), ""
    if a == "kick":
        return (("Flow", f"cycle.kick_pump_flow.{kind}"),
                ("Δp", f"cycle.kick_pump_rise.{kind}")), ""
    if b == "kick":
        return (("Flow", f"cycle.kick_pump_flow.{kind}"),
                *(after_jacket if a == "jacket" else ())), ""
    if b == "turbine":                                           # an expander's coolant
        return (("Flow", "cycle.turbine_flow"), ("p", "cycle.turbine_inlet_pressure"),
                ("T", "cycle.turbine_gas_temperature")), ""
    if top.cycle == EXPANDER and a == "jacket":
        return (("Share", "cycle.turbine_bypass"), *after_jacket), NO_FLOW_ROW
    if a == "jacket" and sum(k.source == "jacket" for k in top.links) == 1:
        return (("Flow", "cooling.coolant_flow"), *after_jacket), ""     # all that entered it
    start = after_jacket if a == "jacket" else () if discharge is None else (discharge,)
    if b == "injector" and flow is not None and _is_whole_branch(top, link):
        return (flow, *start), ""
    return start, NO_FLOW_ROW


def _is_whole_branch(top: Topology, link: Link) -> bool:
    """Whether the stream into the injector is all that the chamber takes of the branch.

    It is when nothing else of that branch reaches the chamber by another way.
    """
    if top.cycle in (PRESSURE_FED, GAS_GENERATOR):
        return True
    return top.cycle == EXPANDER and link.kind != top.coolant


def _values(record: ConceptRecord | None, rows: Iterable[tuple[str, str]]) -> tuple[ValueRow, ...]:
    if record is None:
        return ()
    return tuple(schematic.value_row(record, row_id, short) for short, row_id in rows)


def cycle_tour(top: Topology, record: ConceptRecord | None) -> Tour:
    """Every stop of one cycle drawing."""
    s = _Steps(top)
    if top.cycle == PRESSURE_FED:
        _pressure_fed(s)
    else:
        _suction(s)
        if top.cycle in _STEPS:
            _STEPS[top.cycle](s)
    _chamber(s)
    picks: dict[str, Stop] = {}
    for c in top.components:
        touching = [k for k in top.links if c.key in (k.source, k.target)]
        near = [e for k in touching for e in (k.source, k.target)]
        picks[c.key] = Stop(c.title, component_text(top, c.key),
                            lit=tuple(dict.fromkeys([c.key, *near, *(k.key for k in touching)])),
                            values=c.values)
    for k in top.links:
        rows, note = stream_rows(top, k)
        text = _stream_text(top, k)
        if record is not None and note:
            text += " " + note
        picks[k.key] = Stop(stream_title(top, k), text, lit=(k.source, k.target, k.key),
                            values=_values(record, rows))
    return Tour(Stop(top.title, _WHOLE[top.cycle]), tuple(s.out), picks)


# =============================================================================
# the five cycles side by side (§3)
# =============================================================================

_DRIVES: Final = {
    PRESSURE_FED: ("The supply pressure", "—", "—"),
    GAS_GENERATOR: ("Burned propellant", "A gas generator beside the chamber", "Dumped"),
    EXPANDER: ("Heat of the chamber wall", "The coolant, warmed in the jacket",
               "Into the chamber"),
    STAGED: ("Burned propellant", "One preburner, rich in one propellant", "Into the chamber"),
    FULL_FLOW: ("Burned propellant", "Two preburners, all the propellant", "Into the chamber"),
}


def comparison() -> list[dict[str, str]]:
    """One row per cycle. The counts are counted on its drawing, jacket left out."""
    rows = []
    for cycle, title in CYCLES:
        top = schematic.lesson(cycle, FUEL if cycle == EXPANDER else "")
        count = {kind: sum(c.kind == kind for c in top.components)
                 for kind in ("pump", "turbine", "burner")}
        energy, gas, exhaust = _DRIVES[cycle]
        rows.append({"cycleKey": cycle, "cycleTitle": title, "energyFrom": energy,
                     "gasFrom": gas, "exhaustTo": exhaust, "pumpCount": str(count["pump"]),
                     "turbineCount": str(count["turbine"]),
                     "burnerCount": str(count["burner"])})
    return rows


assert all(b in _OTHER for b in BRANCHES)
