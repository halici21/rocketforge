"""NASA's steady model of the RL10A-3-3A expander engine, as printed -- an independent code, no verdict (VAL-1).

M. Binder, T. Tomsik and J. P. Veres, "RL10A-3-3A Rocket Engine Modeling Project", NASA TM-107318, January 1997
(NTRS 19970010379). Printed page n is PDF page n + 6.

Table 6.1.1 (printed p.37) is the system model's output at one full-thrust point, station by station. Its makers found
every one of 90 values within 10 % of ten ground tests, most within 4 % (p.25). It is still a model, so
:data:`RL10A33A_1997` is an :attr:`~.cases.SourceKind.INDEPENDENT_CODE` case. The jacket heat inferred from engine
tests, plotted in Figure 4.2.3 (p.57) and again in Figure D8 (p.133), is :data:`RL10A33A_TEST_HEAT`, an
:attr:`~.cases.SourceKind.EXPERIMENT` read from the graph.

Units stay as printed. Three misprints are read as the design record settles them (VAL-1 §1.1): Table 2.5.1's throat
and chamber "diameters" are radii, its c* is in ft/s, and Table 6.1.1's oxidiser densities are in lb/ft^3. The
report's section 2 tables describe another operating point (O/F 5.26); only their geometry is used, and the
impellers' heads and speeds there give each impeller's head coefficient (LIQ-16 §8).
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final, Mapping, NamedTuple

from .cases import CaseOrigin, ReferenceCase, ReferenceQuantity, SourceKind

__all__ = [
    "CONTOUR",
    "FUEL",
    "IMPELLERS",
    "Impeller",
    "JACKET",
    "NOZZLE",
    "OVERALL",
    "OXIDISER",
    "PUMPS",
    "Pump",
    "RL10A33A_1997",
    "RL10A33A_TEST_HEAT",
    "Station",
    "TEST_MIXTURE_RATIOS",
    "TUBES",
    "TURBINE",
    "heat_key",
]


class Station(NamedTuple):
    """One line of Table 6.1.1. ``None`` is a blank in the print."""

    static_pressure: float                 # psia
    total_pressure: float | None           # psia
    total_temperature: float | None        # R
    flow: float | None                     # lb/s
    density: float | None                  # lb/ft^3
    total_enthalpy: float | None           # Btu/lb


class Impeller(NamedTuple):
    """One impeller of Table 2.2.1 or 2.3.1 (printed pp.4-5), at O/F 5.26: not Table 6.1.1's point."""

    diameter: float                        # in
    head: float                            # ft
    speed: float                           # rpm


class Pump(NamedTuple):
    head: float                            # ft
    volume_flow: float                     # US gal/min
    speed: float                           # rpm
    torque: float                          # lbf*in
    efficiency: float


def _table(rows: dict) -> Mapping:
    return MappingProxyType(rows)


OVERALL: Final = _table({
    "chamber_pressure_psia": 475.5,        # at the injector face
    "thrust_lbf": 16412.0,
    "inlet_oxidiser_fuel_ratio": 4.993,
    "oxidiser_fuel_ratio": 5.055,          # in the chamber
    "specific_impulse_s": 445.6,
    "nozzle_stagnation_pressure_psia": 473.5,
    "combustion_temperature_r": 5816.0,
    "cstar_efficiency": 0.9892,
    "ideal_cstar_in_per_s": 93885.0,
    "ambient_pressure_psia": 0.01,
    "injector_heat_btu_per_s": 40.36,      # fuel to oxidiser, through the injector
    "area_ratio": 61.0,                    # Table 2.5.1, p.6
    "throat_area_in2": 19.19,              # p.16, the physical area
})

FUEL: Final[Mapping[str, Station]] = _table({
    "tank": Station(27.68, 27.68, 38.60, None, 4.337, -105.1),
    "pump_inlet": Station(26.08, 27.19, 38.6, 6.161, 4.337, -105.1),
    "interstage": Station(532.2, 534.8, 47.65, 6.118, 4.285, -68.21),
    "pump_discharge": Station(1058.9, 1067.3, 57.63, 6.082, 4.220, -27.84),
    "jacket_inlet": Station(1018.3, 1026.6, 57.94, 6.082, 4.185, -27.84),
    "jacket_exit": Station(816.8, 830.9, 384.2, 6.082, 0.3855, 1240.5),
    "turbine_inlet": Station(796.7, 813.8, 384.2, 6.056, 0.3767, 1240.5),
    "turbine_housing_exit": Station(562.2, 576.2, 361.1, 6.082, 0.2868, 1149.2),
    "injector_plenum": Station(537.9, 537.9, 359.4, 6.082, 0.2742, 1142.4),
})

OXIDISER: Final[Mapping[str, Station]] = _table({
    "tank": Station(42.35, 42.35, 174.7, None, 69.07, 66.42),
    "pump_inlet": Station(36.33, 39.96, 174.7, 30.76, 69.07, 66.42),
    "pump_discharge": Station(601.5, 621.1, 178.6, 30.75, 69.02, 68.84),
    "injector_plenum": Station(529.4, 539.3, 182.1, 30.75, 68.31, 70.15),
})

PUMPS: Final[Mapping[str, Pump]] = _table({
    "fuel_stage_1": Pump(16858.0, 637.8, 31494.0, 645.5, 0.5854),
    "fuel_stage_2": Pump(17901.0, 641.0, 31494.0, 700.7, 0.5686),
    "oxidiser": Pump(1212.0, 199.9, 12598.0, 529.1, 0.6408),
})

IMPELLERS: Final[Mapping[str, Impeller]] = _table({
    "fuel_stage_1": Impeller(7.07, 16969.0, 31537.0),    # Table 2.2.1, p.4
    "fuel_stage_2": Impeller(7.07, 17989.0, 31537.0),
    "oxidiser": Impeller(4.20, 1212.0, 12615.0),         # Table 2.3.1, p.5
})

TURBINE: Final = _table({
    "pressure_ratio": 1.402,               # total to static
    "exit_static_pressure_psia": 580.6,
    "exit_temperature_r": 360.9,
    "enthalpy_drop_btu_per_lb": 92.02,
    "efficiency": 0.7353,
    "torque_lbf_in": 1577.8,
    "speed_rpm": 31494.0,                  # on the fuel pump's shaft
    "bypass_lb_per_s": 0.02634,
    "mean_diameter_in": 5.90,              # Table 2.2.1, p.4
})

JACKET: Final = _table({
    "pressure_drop_psi": 195.7,
    "temperature_rise_r": 326.3,
    "heat_btu_per_s": 7714.2,
    "maximum_metal_temperature_r": 1500.8,
})

#: The jacket's tubes (LIQ-15 §8). The heights are outside, normal to the wall, read from Figure D1 at 600 dpi to
#: about 0.02 in. They and the 360 tubes hold 1800 in^3 of coolant (1410 with elliptic tubes), against the printed
#: volume; nothing in the report settles it.
TUBES: Final = _table({
    "around_throat": 180,                  # p.119; 180 short ones lie between them behind the inlet
    "inlet_in": 13.0,                      # inlet manifold behind the throat: Figure 4.2.1, p.55
    "wall_in": 0.013,                      # Table 2.4.1, p.5
    "roughness_in": 4.6e-5,                # absolute, p.158
    "chamber_height_in": 0.42,             # Figure D1, p.129
    "throat_height_in": 0.30,
    "exit_height_in": 0.71,
    "coolant_volume_in3": 966.1,           # Table 2.4.1, p.5; Table 4.3.1 (p.36) estimates 971.8 from prints
    "hot_surface_in2": 7200.0,             # Table 2.4.1: "effective", with the tubes' crowns
})

#: The RL10A-3-3's nozzle, from another report: NASA SP-8120 (July 1976, NTRS 19770009165), Table I, pp.5-6. The
#: 3-3A keeps those tubes and casts a silver insert into the throat (TM-107318 p.6), which raises the area ratio from
#: 57 to 61 and leaves the length.
NOZZLE: Final = _table({
    "length_in": 46.3,                     # throat to exit
    "initial_angle_deg": 32.5,             # "divergence half-angle" of the bell
    "throat_diameter_in": 5.14,            # of the 3-3, without the insert
    "area_ratio": 57.0,                    # of the 3-3
})

#: Table E1 (p.139): (axial distance from the throat in inches, A/At), injector to exit.
CONTOUR: Final[tuple[tuple[float, float], ...]] = (
    (-12.00, 4.27), (-10.00, 4.14), (-8.032, 4.00), (-6.068, 3.65), (-4.054, 2.72), (-2.018, 1.62), (-0.500, 1.11),
    (0.485, 1.29), (2.035, 2.35), (4.215, 4.29), (6.588, 6.93), (8.989, 9.95), (16.54, 20.7), (25.05, 33.2),
    (33.41, 45.0), (41.84, 56.1),
)

_SOURCE = ("M. Binder, T. Tomsik and J. P. Veres, 'RL10A-3-3A Rocket Engine Modeling Project', NASA TM-107318, "
           "January 1997; NTRS 19970010379")
_CODE = "NASA Lewis RL10A-3-3A system model, run on ROCETS"


def _printed(key: str, value: float, unit: str, figures: int, note: str = "") -> ReferenceQuantity:
    return ReferenceQuantity(key, value, unit, significant_figures=figures,
                             note=note or "Table 6.1.1 (printed p.37)")


RL10A33A_1997 = ReferenceCase(
    case_id="rl10a33a-1997-system-model",
    title="RL10A-3-3A, NASA system model at full thrust (1997)",
    source_kind=SourceKind.INDEPENDENT_CODE,
    benchmark_class="B",
    source=_SOURCE + ", Table 6.1.1",
    code=_CODE,
    code_version="not stated",
    database_version=("not stated; hydrogen from tables that agree with GASP (p.122), combustion gas from CET93 "
                      "tables (p.135)"),
    origin=CaseOrigin.IMPORTED,
    inputs={
        "cycle": "closed expander; one turbine drives both pumps, the oxidiser pump through a gear train",
        "chamber_pressure": "475.5 psia at the injector face; 473.5 psia stagnation at the nozzle",
        "oxidiser_fuel_ratio": "5.055 in the chamber; 4.993 at the engine inlet, seal leakage between them",
        "area_ratio": "61.0 (Table 2.5.1, p.6)",
        "nozzle_discharge_coefficient": "0.975 (p.16)",
        "bartz_constant": "0.028, an empirical 1.08 on 0.026, driven by enthalpy, not temperature (pp.120, 123)",
    },
    quantities=(
        _printed("pump_torque:fuel_stage_1", 645.5, "lbf*in", 4),
        _printed("pump_torque:fuel_stage_2", 700.7, "lbf*in", 4),
        _printed("pump_torque:oxidiser", 529.1, "lbf*in", 4),
        _printed("pump_discharge_pressure:fuel", 1067.3, "psia", 5),
        _printed("pump_head:fuel_stage_1", 16858.0, "ft", 5),
        _printed("pump_head:fuel_stage_2", 17901.0, "ft", 5),
        _printed("pump_head:oxidiser", 1212.0, "ft", 4),
        _printed("pump_work:fuel_stage_1", 36.89, "Btu/lb", 4,
                 "Table 6.1.1 (printed p.37); a difference of printed enthalpies, -68.21 less -105.1"),
        _printed("pump_work:fuel_stage_2", 40.37, "Btu/lb", 4,
                 "Table 6.1.1 (printed p.37); a difference of printed enthalpies, -27.84 less -68.21"),
        _printed("pump_work:oxidiser", 2.42, "Btu/lb", 3,
                 "Table 6.1.1 (printed p.37); a difference of printed enthalpies, 68.84 less 66.42"),
        _printed("pump_exit_temperature:fuel_stage_1", 47.65, "R", 4, "Table 6.1.1 (printed p.37), interstage"),
        _printed("pump_exit_temperature:fuel_stage_2", 57.63, "R", 4),
        _printed("pump_exit_temperature:oxidiser", 178.6, "R", 4),
        _printed("turbine_inlet_pressure", 813.8, "psia", 4),
        _printed("turbine_specific_work", 92.02, "Btu/lb", 4),
        _printed("turbine_exit_temperature", 360.9, "R", 4),
        _printed("turbine_torque", 1577.8, "lbf*in", 5),
        _printed("turbine_flow", 6.056, "lb/s", 4),
        _printed("jacket_exit_temperature", 384.2, "R", 4),
        _printed("jacket_heat", 7714.2, "Btu/s", 5),
        _printed("jacket_pressure_drop", 195.7, "psia", 4, "Table 6.1.1 (printed p.37); a difference of total pressures"),
        _printed("maximum_wall_temperature", 1500.8, "R", 5,
                 "Table 6.1.1 (printed p.37), as maximum metal temperature; Figure D5 (p.131) plots two other "
                 "codes that reach about 2000 R"),
        _printed("chamber_temperature", 5816.0, "R", 4,
                 "Table 6.1.1 (printed p.37); p.16 multiplies CET93's temperature by the c* efficiency, and the table "
                 "does not say whether this value carries that factor"),
        _printed("characteristic_velocity", 93885.0, "in/s", 5, "Table 6.1.1 (printed p.37); the ideal value"),
        _printed("nozzle_stagnation_pressure", 473.5, "psia", 4,
                 "Table 6.1.1 (printed p.37); the injector face is at 475.5 psia"),
        _printed("vacuum_specific_impulse", 445.6, "lbf*s/lbm", 4,
                 "Table 6.1.1 (printed p.37); thrust over chamber flow at 0.01 psia, every loss included"),
        _printed("fuel_flow", 6.082, "lb/s", 4, "Table 6.1.1 (printed p.37); at the injector"),
        _printed("oxidiser_flow", 30.75, "lb/s", 4, "Table 6.1.1 (printed p.37); at the injector"),
        _printed("throat_area", 19.19, "in^2", 4, "printed p.16; the physical area, before the 0.975 coefficient"),
    ),
    missing=(
        "the version of the model and of its property tables",
        "whether the printed combustion temperature carries the c* efficiency",
        "the gas-side wall temperature at each station; the table prints only the maximum, 1500.8 R",
        "the contour as numbers between Table E1's nodes, and the throat radius of curvature",
    ),
    notes="Independent code, compared without a verdict (VAL-1 §2).",
)

#: Read from Figure D8 at 300 dpi; Figure 4.2.3 plots the same points and was read apart, within 12 Btu/s.
_TEST_POINTS: Final = ((4.72, 7800.0), (5.055, 7920.0), (5.48, 8140.0), (5.61, 8270.0), (5.71, 8290.0))
TEST_MIXTURE_RATIOS: Final[tuple[float, ...]] = tuple(ratio for ratio, _heat in _TEST_POINTS)


def heat_key(oxidiser_fuel_ratio: float) -> str:
    """The mixture ratio is part of the key, so two test points cannot be mixed up."""
    return f"jacket_heat:of_{oxidiser_fuel_ratio:g}"


RL10A33A_TEST_HEAT = ReferenceCase(
    case_id="rl10a33a-1997-test-heat",
    title="RL10A-3-3A jacket heat inferred from ground tests",
    source_kind=SourceKind.EXPERIMENT,
    benchmark_class="B",
    source=_SOURCE + ", Figures 4.2.3 (p.57) and D8 (p.133)",
    code="",
    code_version="not applicable: test data",
    database_version="not applicable: test data",
    origin=CaseOrigin.IMPORTED,
    inputs={"oxidiser_fuel_ratio": "the abscissa of the figure, read to 0.01"},
    quantities=tuple(ReferenceQuantity(
        heat_key(ratio), heat, "Btu/s", significant_figures=3, uncertainty=40.0,
        note="read from the graph; the uncertainty is the reading's alone, not the test's")
        for ratio, heat in _TEST_POINTS),
    missing=(
        "the chamber pressure of each point",
        "which engine and run each point is from",
        "the measurement uncertainty; engines differ by about 10 % in jacket heat (p.123)",
    ),
    notes="Test data, compared without a verdict (VAL-1 §2).",
)
