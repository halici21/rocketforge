"""The turbopumps of the F-1 and of the 1973 design of the SSME, as NASA SP-8107 prints them -- no verdict (VAL-3).

A. J. Sobin and W. R. Bissell, "Turbopump Systems for Liquid Rocket Engines", NASA SP-8107, August 1974 (NTRS
19750012398). Tables I, II and III, printed pp. 3-5, are PDF pp. 17-19, read from the page images: the scan's text
layer shifts their columns.

The tables are "based on the best available data as of mid-1973" and name neither a code nor a test. The SSME rows are
"not operational, but presented for comparative purposes", at emergency power level: not the engine that flew. Both
cases are therefore :attr:`~.cases.SourceKind.INDEPENDENT_CODE`, which draws no verdict (VAL-3 §2). Units stay as
printed.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final, Mapping, NamedTuple

from .cases import CaseOrigin, ReferenceCase, ReferenceQuantity, SourceKind

__all__ = ["AREA_RATIO", "CHAMBER", "Chamber", "F1_1974", "PUMPS", "Pump", "SSME_1973", "SSME_OXIDISER_FUEL_RATIO",
           "TURBINES", "Turbine"]


class Chamber(NamedTuple):
    """One line of Table I, p. 3."""

    thrust: float                          # lbf
    pressure: float                        # psia


class Pump(NamedTuple):
    """One line of Table II, p. 4."""

    density: float                         # lb/ft^3, "at temperature specified by the application"
    discharge_pressure: float              # psia
    inlet_pressure: float                  # psia, rated
    head: float                            # ft
    flow: float                            # lb/s
    volume_flow: float                     # US gal/min
    speed: float                           # rpm
    efficiency: float
    power: float | None                    # hp; the SSME prints one for both oxidiser stages


class Turbine(NamedTuple):
    """One line of Table III, p. 5."""

    inlet_temperature: float               # degF
    inlet_pressure: float                  # psia
    pressure_ratio: float                  # total to total for the SSME; the F-1's basis is not stated
    flow: float                            # lb/s
    speed: float                           # rpm
    efficiency: float                      # on the same basis
    power: float                           # hp


def _table(rows: dict) -> Mapping:
    return MappingProxyType(rows)


CHAMBER: Final[Mapping[str, Chamber]] = _table({
    "f1": Chamber(1_522_000.0, 1122.0),
    "ssme": Chamber(512_300.0, 3237.0),
})

PUMPS: Final[Mapping[str, Mapping[str, Pump]]] = _table({
    "f1": _table({
        "oxidiser": Pump(71.4, 1600.0, 65.0, 3097.0, 4070.0, 25200.0, 5488.0, 0.746, 30200.0),
        "fuel": Pump(50.5, 1856.0, 45.0, 5168.0, 1715.0, 15250.0, 5488.0, 0.726, 22100.0),
    }),
    "ssme": _table({
        "oxidiser": Pump(70.4, 5174.0, 379.0, 9640.0, 1137.0, 7250.0, 31000.0, 0.781, None),
        # "10 percent of the flow goes through a second stage". 633 gpm is 99 lb/s, not 120 (VAL-3 §1.2).
        "oxidiser_second_stage": Pump(70.4, 8491.0, 4940.0, 7100.0, 120.0, 633.0, 31000.0, 0.696, None),
        "fuel": Pump(4.38, 6981.0, 188.0, 193900.0, 160.5, 16450.0, 37400.0, 0.741, 76400.0),
    }),
})

TURBINES: Final[Mapping[str, Mapping[str, Turbine]]] = _table({
    "f1": _table({"both": Turbine(1450.0, 920.0, 16.4, 171.8, 5488.0, 0.605, 52900.0)}),
    "ssme": _table({
        "oxidiser": Turbine(1101.0, 5880.0, 1.59, 63.3, 31000.0, 0.729, 27400.0),
        "fuel": Turbine(1391.0, 5820.0, 1.56, 159.0, 37400.0, 0.790, 76400.0),
    }),
})

#: Not in SP-8107. F-1: NTRS 20100027316, PDF p. 16. SSME: NTRS 19860012108, p. 8, for the later engine.
AREA_RATIO: Final[Mapping[str, float]] = _table({"f1": 16.0, "ssme": 77.5})
#: Not in SP-8107: NASA CR-189072 (NTRS 19920012253), "Each engine operates at a mixture ratio ... of 6:1".
SSME_OXIDISER_FUEL_RATIO: Final = 6.0

_SOURCE = ("A. J. Sobin and W. R. Bissell, 'Turbopump Systems for Liquid Rocket Engines', NASA SP-8107, August 1974; "
           "NTRS 19750012398, Tables I-III (printed pp. 3-5)")


def _case(engine: str, case_id: str, title: str, inputs: dict[str, str], quantities: tuple[ReferenceQuantity, ...],
          missing: tuple[str, ...]) -> ReferenceCase:
    chamber = CHAMBER[engine]
    return ReferenceCase(
        case_id=case_id, title=title, source_kind=SourceKind.INDEPENDENT_CODE, benchmark_class="B", source=_SOURCE,
        code="not stated: the table names neither a code nor a test", code_version="not stated",
        database_version="not stated", origin=CaseOrigin.IMPORTED,
        inputs={"thrust": f"{chamber.thrust:,.0f} lbf", "chamber_pressure": f"{chamber.pressure:g} psia"} | inputs,
        quantities=quantities, missing=missing, notes="Compared without a verdict (VAL-3 §2).")


def _q(key: str, value: float | None, unit: str, figures: int, table: str) -> ReferenceQuantity:
    assert value is not None
    return ReferenceQuantity(key, value, unit, significant_figures=figures, note=f"Table {table}")


_F, _S = PUMPS["f1"], PUMPS["ssme"]
_FT, _ST = TURBINES["f1"], TURBINES["ssme"]

F1_1974 = _case(
    "f1", "f1-sp8107-1974", "F-1 turbopump (NASA SP-8107, 1974)",
    {"cycle": "gas generator; one turbine and both pumps on one shaft", "propellants": "liquid oxygen and RP-1"},
    (
        _q("pump_head:oxidiser", _F["oxidiser"].head, "ft", 4, "II"),
        _q("pump_head:fuel", _F["fuel"].head, "ft", 4, "II"),
        _q("pump_power:oxidiser", _F["oxidiser"].power, "hp", 3, "II"),
        _q("pump_power:fuel", _F["fuel"].power, "hp", 3, "II"),
        _q("pump_flow:oxidiser", _F["oxidiser"].flow, "lb/s", 3, "II"),
        _q("pump_flow:fuel", _F["fuel"].flow, "lb/s", 4, "II"),
        _q("turbine_power", _FT["both"].power, "hp", 3, "III"),
        _q("turbine_flow", _FT["both"].flow, "lb/s", 4, "III"),
    ),
    ("the gas generator's mixture ratio", "the drive gas's cp and gamma",
     "whether the turbine's pressure ratio and efficiency are total to total or total to static",
     "the split of each pump's pressure rise into lines, valves, jacket and injector",
     "whether 1122 psia is at the injector face or at the nozzle's stagnation"))

SSME_1973 = _case(
    "ssme", "ssme-sp8107-1973-design", "SSME turbopumps, 1973 design at emergency power (NASA SP-8107)",
    {"cycle": "staged combustion; two fuel-rich preburners, each with its own turbine and pump",
     "propellants": "liquid oxygen and liquid hydrogen", "power_level": "emergency power level"},
    (
        _q("pump_head:oxidiser", _S["oxidiser"].head, "ft", 3, "II"),
        _q("pump_head:oxidiser_second_stage", _S["oxidiser_second_stage"].head, "ft", 2, "II"),
        _q("pump_head:fuel", _S["fuel"].head, "ft", 4, "II"),
        _q("pump_power:oxidiser", 27400.0, "hp", 3, "II, both stages"),
        _q("pump_power:fuel", _S["fuel"].power, "hp", 3, "II"),
        _q("pump_flow:fuel", _S["fuel"].flow, "lb/s", 4, "II"),
        _q("turbine_power:oxidiser", _ST["oxidiser"].power, "hp", 3, "III"),
        _q("turbine_power:fuel", _ST["fuel"].power, "hp", 3, "III"),
        _q("turbine_power", _ST["oxidiser"].power + _ST["fuel"].power, "hp", 4, "III; a sum of two printed powers"),
        _q("turbine_inlet_pressure:oxidiser", _ST["oxidiser"].inlet_pressure, "psia", 3, "III"),
        _q("turbine_inlet_pressure:fuel", _ST["fuel"].inlet_pressure, "psia", 3, "III"),
        _q("pump_discharge_pressure:oxidiser_second_stage", _S["oxidiser_second_stage"].discharge_pressure, "psia", 4,
           "II"),
        _q("pump_discharge_pressure:fuel", _S["fuel"].discharge_pressure, "psia", 4, "II"),
        _q("preburner_oxidiser_flow", _S["oxidiser_second_stage"].flow, "lb/s", 2,
           "II, the second stage's flow; its 633 gpm is 99 lb/s, and the table does not say that all of it reaches the "
           "preburners"),
    ),
    ("the preburners' mixture ratios", "the drive gases' cp and gamma", "the jacket heat",
     "the oxidiser flow to the chamber: the pump's 1137 lb/s is 7.1 times the hydrogen, and the engine runs at 6",
     "the split of each pump's pressure rise into lines, valves, jacket and injector"))
