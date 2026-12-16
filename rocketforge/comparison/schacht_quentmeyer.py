"""Heat flux measured in a hydrogen-oxygen chamber at NASA Lewis, as printed -- an experiment, no verdict (VAL-2).

[65] R. L. Schacht, R. J. Quentmeyer and W. L. Jones, "Experimental Investigation of Hot-Gas Side Heat-Transfer Rates
for a Hydrogen-Oxygen Rocket", NASA TN D-2832, June 1965 (NTRS 19650016811). Printed page n is PDF page n + 4.

[71] R. L. Schacht and R. J. Quentmeyer, "Axial and Circumferential Variations of Hot-Gas-Side Heat-Transfer Rates in
a Hydrogen-Oxygen Rocket", NASA TN D-6396, July 1971 (NTRS 19710021262). Printed page n is PDF page n + 2.

Both used one shape of uncooled copper chamber. Copper rods with thermocouples gave the surface temperature and the
heat flux; the coefficient h is that flux over a driving temperature the authors computed ([71] p.15).

:data:`AXIAL_PROFILE` is [65] Figure 8, one run at five stations along the wall, read from the graph.
:data:`AROUND_THE_WALL` is [71] Table I, five runs with six probes around the chamber and six around the throat, all
printed numbers. Two misprints of the second are read as the design record settles them (VAL-2 §1.1).
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final, Iterator, Mapping, NamedTuple

from .cases import CaseOrigin, ReferenceCase, ReferenceQuantity, SourceKind

__all__ = [
    "AROUND_THE_WALL",
    "AXIAL_PROFILE",
    "CONTRACTION_RATIO",
    "PROFILE",
    "PROFILE_RUN",
    "Probe",
    "ProfilePoint",
    "READINGS",
    "Reading",
    "Run",
    "SECTIONS",
    "Section",
    "THROAT",
    "probe_keys",
    "wall_key",
]

#: Inches; [65] Figures 1 and 3 (pp.2, 4), [71] Figure 1 (p.3).
THROAT: Final[Mapping[str, float]] = MappingProxyType({"diameter_in": 5.00, "wall_radius_in": 2.5})
CONTRACTION_RATIO: Final = 4.64


class Run(NamedTuple):
    chamber_pressure: float                # psia
    percent_hydrogen: float                # by weight

    @property
    def oxidiser_fuel_ratio(self) -> float:
        """From the percentage: the print's O/F column has a misprint."""
        return (100.0 - self.percent_hydrogen) / self.percent_hydrogen


class ProfilePoint(NamedTuple):
    """A marker of [65] Figure 8."""

    downstream: bool                       # of the throat
    area_ratio: float
    wall_temperature: float                # R
    heat_flux: float                       # Btu/(s in^2)
    coefficient: float                     # Btu/(s in^2 R)


class Probe(NamedTuple):
    """A row of [71] Table I, its SI columns."""

    angle: int                             # degrees
    coefficient: float                     # kW/(m^2 K)
    constant: float                        # C of St* Pr*^0.7 = C Re_d*^-0.2
    wall_temperature: float                # K
    heat_flux: float                       # MW/m^2


class Section(NamedTuple):
    #: R: the K column misprints reading 30's chamber value, 3396.3 for 3339.7.
    adiabatic_wall_temperature: float
    probes: tuple[Probe, ...]


class Reading(NamedTuple):
    run: Run
    combustion_efficiency: float
    chamber: Section
    throat: Section


PROFILE_RUN: Final = Run(967.0, 16.5)
#: Station to marker, injector to exit. 0.462 s into the run.
PROFILE: Final[Mapping[str, ProfilePoint]] = MappingProxyType({
    "station_1": ProfilePoint(False, CONTRACTION_RATIO, 1126.0, 10.23, 0.00201),
    "station_2": ProfilePoint(False, 1.78, 1786.0, 20.07, 0.00467),
    "station_3": ProfilePoint(False, 1.00, 1630.0, 17.68, 0.00409),
    "station_4": ProfilePoint(True, 1.27, 1470.0, 15.17, 0.00352),
    "station_5": ProfilePoint(True, 3.33, 948.0, 7.14, 0.00165),
})


def _section(adiabatic: float, *rows: tuple[int, float, float, float, float]) -> Section:
    return Section(adiabatic, tuple(Probe(*row) for row in rows))


#: Reading number to its rows. Porous faceplates in 24, 27 and 30, a copper one in 34 and 37.
READINGS: Final[Mapping[int, Reading]] = MappingProxyType({
    24: Reading(
        Run(302.1, 15.64), 1.00,
        _section(6012.2, (105, 2.537, 0.02459, 567.9, 7.032), (165, 2.128, 0.02069, 526.1, 5.992),
                 (225, 2.024, 0.01968, 510.7, 5.726), (285, 2.935, 0.02838, 613.2, 8.008),
                 (345, 2.284, 0.02218, 538.8, 6.401), (45, 2.178, 0.02116, 526.7, 6.127)),
        _section(5873.5, (105, 6.406, 0.01589, 924.5, 14.980), (345, 7.237, 0.01782, 990.4, 16.446),
                 (225, 6.426, 0.01594, 925.4, 15.021), (285, 7.072, 0.01744, 976.4, 16.171),
                 (165, 7.301, 0.01797, 991.6, 16.583), (45, 8.461, 0.02058, 1082.5, 18.449))),
    27: Reading(
        Run(303.4, 15.38), 1.00,
        _section(6039.5, (105, 2.962, 0.02856, 640.9, 8.040), (165, 2.431, 0.02354, 582.6, 6.740),
                 (225, 2.341, 0.02268, 572.2, 6.514), (285, 2.807, 0.02710, 627.0, 7.659),
                 (345, 2.482, 0.02402, 587.1, 6.871), (45, 2.206, 0.02140, 556.5, 6.175)),
        _section(5899.0, (105, 8.026, 0.01942, 1088.7, 17.565), (345, 7.570, 0.01842, 1053.2, 16.837),
                 (225, 8.692, 0.02088, 1138.9, 18.587), (285, 8.077, 0.01955, 1093.3, 17.650),
                 (165, 7.785, 0.01889, 1070.7, 17.180), (45, 8.967, 0.02146, 1164.1, 18.952))),
    30: Reading(
        Run(300.2, 15.42), 0.9982,
        _section(6011.4, (75, 2.578, 0.02531, 583.5, 7.108), (135, 2.298, 0.02260, 550.8, 6.410),
                 (195, 2.400, 0.02360, 559.3, 6.675), (255, 2.788, 0.02733, 604.9, 7.625),
                 (315, 2.641, 0.02592, 586.0, 7.275), (15, 2.343, 0.02303, 552.1, 6.529)),
        _section(5872.5, (75, 7.533, 0.01868, 1034.6, 16.785), (315, 8.357, 0.02055, 1096.7, 18.099),
                 (195, 8.500, 0.02087, 1107.8, 18.316), (255, 8.130, 0.02004, 1080.4, 17.742),
                 (135, 8.506, 0.02089, 1104.9, 18.353), (15, 10.11, 0.02442, 1215.9, 20.698))),
    34: Reading(
        Run(303.9, 15.60), 0.9885,
        _section(5879.8, (105, 2.696, 0.02652, 591.5, 7.213), (165, 2.037, 0.02009, 523.9, 5.590),
                 (225, 2.094, 0.02063, 528.2, 5.732), (285, 2.635, 0.02593, 586.1, 7.064),
                 (345, 2.079, 0.02048, 525.2, 5.698), (45, 2.196, 0.02164, 537.8, 5.993)),
        _section(5751.2, (105, 7.364, 0.01865, 997.2, 16.184), (345, 6.104, 0.01588, 896.4, 14.056),
                 (225, 7.315, 0.01853, 994.2, 16.098), (285, 6.357, 0.01620, 916.4, 14.487),
                 (165, 5.903, 0.01508, 884.0, 13.643), (45, 6.896, 0.01752, 959.0, 15.420))),
    37: Reading(
        Run(304.3, 20.39), 0.9962,
        _section(5361.5, (105, 3.062, 0.02728, 622.4, 7.216), (165, 2.178, 0.01931, 534.3, 5.320),
                 (225, 2.167, 0.01922, 532.6, 5.301), (285, 2.698, 0.02490, 586.5, 6.454),
                 (345, 2.130, 0.01889, 527.4, 5.222), (45, 2.265, 0.02011, 541.2, 5.525)),
        _section(5258.7, (105, 7.239, 0.01729, 961.7, 14.185), (345, 6.428, 0.01533, 900.2, 12.993),
                 (225, 7.237, 0.01729, 960.9, 14.190), (285, 6.812, 0.01626, 928.0, 13.579),
                 (165, 6.637, 0.01583, 916.0, 13.310), (45, 7.699, 0.01840, 993.2, 14.845))),
})

#: Section of a :class:`Reading` to its area ratio. Nothing in case 2 is downstream of the throat.
SECTIONS: Final[Mapping[str, float]] = MappingProxyType({"chamber": CONTRACTION_RATIO, "throat": 1.0})


def wall_key(reading: int, section: str, angle: int | None = None) -> str:
    """``reading_24:chamber``, or ``reading_24:chamber:105`` for one probe."""
    return f"reading_{reading}:{section}" + ("" if angle is None else f":{angle}")


def probe_keys() -> Iterator[tuple[str, Reading, float, Probe]]:
    """Every probe of case 2 as ``(key, reading, area ratio, probe)``."""
    for number, reading in READINGS.items():
        for section, ratio in SECTIONS.items():
            for probe in getattr(reading, section).probes:
                yield wall_key(number, section, probe.angle), reading, ratio, probe


_1965 = ("R. L. Schacht, R. J. Quentmeyer and W. L. Jones, 'Experimental Investigation of Hot-Gas Side Heat-Transfer "
         "Rates for a Hydrogen-Oxygen Rocket', NASA TN D-2832, June 1965; NTRS 19650016811")
_1971 = ("R. L. Schacht and R. J. Quentmeyer, 'Axial and Circumferential Variations of Hot-Gas-Side Heat-Transfer "
         "Rates in a Hydrogen-Oxygen Rocket', NASA TN D-6396, July 1971; NTRS 19710021262")
_COMMON_MISSING = (
    "the temperature of the gaseous hydrogen at the injector",
    "a measurement uncertainty for each value; 5 % in the rod's temperature ratio is 6 % in h (TN D-2832 p.10)",
    "the radiated part of the flux, an order of magnitude below convection (TN D-2832 p.8)",
)
_PROPELLANTS = "gaseous hydrogen and liquid oxygen, 234-element coaxial injector"
_NOTES = ("Test data, compared without a verdict (VAL-2 §2). The flux is the measurement; the coefficient divides it by "
          "a computed driving temperature.")


def _read(key: str, value: float, unit: str, allowance: float) -> ReferenceQuantity:
    return ReferenceQuantity(key, value, unit, significant_figures=3, uncertainty=allowance,
                             note="read from Figure 8 (printed p.13); the uncertainty is the reading's alone")


def _printed(key: str, value: float, unit: str, figures: int = 4) -> ReferenceQuantity:
    return ReferenceQuantity(key, value, unit, significant_figures=figures, note="Table I (printed pp.10-11)")


AXIAL_PROFILE = ReferenceCase(
    case_id="schacht-1965-axial-heat-flux",
    title="Heat flux along a hydrogen-oxygen chamber at 967 psia (NASA Lewis, 1965)",
    source_kind=SourceKind.EXPERIMENT,
    benchmark_class="B",
    source=_1965 + ", Figure 8 (p.13)",
    code="",
    code_version="not applicable: test data",
    database_version="not applicable: test data",
    origin=CaseOrigin.IMPORTED,
    inputs={
        "propellants": _PROPELLANTS,
        "chamber_pressure": "967 psia",
        "percent_hydrogen": "16.5 by weight",
        "time": "0.462 s",
        "throat": "5.00 in diameter, 2.5 in wall radius",
        "area_ratios": "4.64, 1.78, 1.00, 1.27, 3.33",
    },
    quantities=tuple(
        quantity for name, point in PROFILE.items() for quantity in (
            _read(f"heat_flux:{name}", point.heat_flux, "Btu/(s*in^2)", 0.25),
            _read(f"heat_transfer_coefficient:{name}", point.coefficient, "Btu/(s*in^2*R)", 5.0e-5))),
    missing=_COMMON_MISSING + ("the driving temperature at each station",
                               "the combustion efficiency of this run; 0.98 is the average of all runs"),
    notes=_NOTES,
)

AROUND_THE_WALL = ReferenceCase(
    case_id="schacht-1971-circumferential-heat-flux",
    title="Heat flux around a hydrogen-oxygen chamber near 300 psia (NASA Lewis, 1971)",
    source_kind=SourceKind.EXPERIMENT,
    benchmark_class="B",
    source=_1971 + ", Table I (pp.10-11)",
    code="",
    code_version="not applicable: test data",
    database_version="not applicable: test data",
    origin=CaseOrigin.IMPORTED,
    inputs={
        "propellants": _PROPELLANTS,
        "throat": "5.00 in diameter, 2.5 in wall radius",
        "area_ratios": "4.64 in the chamber, 1.00 at the throat",
        **{f"reading_{number}": (f"{reading.run.chamber_pressure:g} psia, {reading.run.percent_hydrogen:g} % hydrogen "
                                 f"by weight, combustion efficiency {reading.combustion_efficiency:g}")
           for number, reading in READINGS.items()},
    },
    quantities=(
        *(quantity for key, _reading, _ratio, probe in probe_keys() for quantity in (
            _printed(f"heat_flux:{key}", probe.heat_flux, "MW/m^2", 4 if probe.heat_flux < 10.0 else 5),
            _printed(f"heat_transfer_coefficient:{key}", probe.coefficient, "kW/(m^2*K)"))),
        *(_printed(f"adiabatic_wall_temperature:{wall_key(number, section)}",
                   getattr(reading, section).adiabatic_wall_temperature, "R", 5)
          for number, reading in READINGS.items() for section in SECTIONS),
    ),
    missing=_COMMON_MISSING,
    notes=_NOTES + " The driving temperature is the authors' own computation, at their combustion efficiency.",
)
