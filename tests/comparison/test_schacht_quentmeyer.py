"""VAL-2: heat flux measured at NASA Lewis in 1965 and 1971, as two cases. No provider is needed.

What is pinned here is the reports' own printed data, how their columns check one another, and what the cases may
conclude: differences only, never a verdict. No value computed by RocketForge appears in this file.
"""

from __future__ import annotations

import ast
import inspect
from statistics import fmean

import pytest

from rocketforge.comparison import COMPARED, ObservedQuantity, SourceKind, compare, to_canonical
from rocketforge.comparison import schacht_quentmeyer as nasa
from rocketforge.comparison.cases import CaseOrigin

ALONG, AROUND = nasa.AXIAL_PROFILE, nasa.AROUND_THE_WALL

#: Table I's other columns, a second print of the same probes in the module's order: T_aw in K, then h in
#: Btu/(ft^2 s R), T_w in R and q in Btu/(ft^2 s).
US_COLUMNS = {
    (24, "chamber"): (3340.1, ".1242 .1042 .0991 .1437 .1118 .1066", "1022.3 946.9 919.3 1103.8 968.0 948.0",
                      "619.6 528.0 504.5 705.6 564.0 539.9"),
    (24, "throat"): (3263.0, ".3136 .3543 .3146 .3462 .3574 .4142", "1664.1 1782.8 1665.7 1757.6 1784.9 1948.5",
                     "1320.0 1449.1 1323.6 1424.9 1461.2 1625.6"),
    (27, "chamber"): (3355.2, ".1450 .1190 .1146 .1374 .1215 .1080", "1153.7 1048.7 1029.9 1128.6 1056.8 1001.8",
                      "708.4 593.9 574.0 674.9 605.4 544.1"),
    (27, "throat"): (3277.2, ".3929 .3706 .4255 .3954 .3811 .4390", "1959.6 1895.8 2050.0 1967.9 1927.3 2095.4",
                     "1547.7 1483.6 1637.8 1555.2 1513.8 1669.9"),
    (30, "chamber"): (3396.3, ".1262 .1125 .1175 .1365 .1293 .1147", "1050.4 991.5 1006.7 1088.8 1054.8 993.8",
                      "626.3 564.8 588.2 671.9 641.0 575.3"),
    (30, "throat"): (3262.5, ".3688 .4091 .4161 .3980 .4164 .4951", "1862.3 1974.0 1994.1 1944.8 1988.9 2188.6",
                     "1479.0 1594.8 1613.9 1563.3 1617.2 1823.8"),
    (34, "chamber"): (3266.5, ".1320 .09978 .10250 .1290 .1018 .1075", "1064.8 943.1 950.7 1055.0 945.3 968.1",
                      "635.6 492.6 505.1 622.4 502.1 528.1"),
    (34, "throat"): (3195.1, ".3605 .2988 .3581 .3112 .2890 .3376", "1794.9 1613.6 1789.5 1649.5 1591.3 1726.2",
                     "1426.0 1238.5 1418.5 1276.5 1202.1 1358.7"),
    (37, "chamber"): (2978.6, ".1499 .1066 .1061 .1321 .1043 .1109", "1120.3 961.8 958.6 1055.8 949.3 974.2",
                      "635.8 468.8 467.1 568.7 460.1 486.8"),
    (37, "throat"): (2921.5, ".3544 .3147 .3543 .3335 .3249 .3769", "1731.0 1620.4 1729.6 1670.5 1648.8 1787.8",
                     "1249.9 1144.9 1250.3 1196.5 1172.8 1308.1"),
}
SECTIONS = [(number, name) for number in nasa.READINGS for name in nasa.SECTIONS]
#: The thermochemical Btu, J: every SI flux of the print is its English one by this factor, not by 1055.056.
BTU = 1054.35


def section(number: int, name: str) -> nasa.Section:
    return getattr(nasa.READINGS[number], name)


# --- units ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("unit, expected, canonical", [
    ("MW/m^2", 1.0e6, "W/m^2"), ("kW/(m^2*K)", 1.0e3, "W/(m^2*K)"),
    ("Btu/(s*in^2)", 1055.05585262 / 6.4516e-4, "W/m^2"),
    ("Btu/(s*in^2*R)", 1055.05585262 / 6.4516e-4 * 1.8, "W/(m^2*K)"),
])
def test_the_new_units_have_their_defined_values(unit, expected, canonical):
    value, si, _dimension = to_canonical(1.0, unit)
    assert value == pytest.approx(expected, rel=1e-12) and si == canonical


def test_a_flux_is_not_a_coefficient_and_neither_is_a_power():
    assert len({to_canonical(1.0, unit)[2] for unit in ("W/m^2", "W/(m^2*K)", "W")}) == 3


# --- Table I checks itself -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("number, name", SECTIONS)
def test_the_two_unit_systems_print_the_same_probes(number, name):
    adiabatic, *columns = US_COLUMNS[number, name]
    found = section(number, name)
    coefficients, walls, fluxes = ([float(x) for x in column.split()] for column in columns)
    assert len(found.probes) == len(coefficients) == len(walls) == len(fluxes) == 6
    foot = 0.3048 ** 2
    for probe, h, wall, q in zip(found.probes, coefficients, walls, fluxes):
        place = (number, name, probe.angle)
        assert probe.coefficient == pytest.approx(h * BTU / foot * 1.8 / 1e3, rel=8e-4), place
        assert probe.heat_flux == pytest.approx(q * BTU / foot / 1e6, rel=2e-4), place
        # one pair of the print differs by 1 K: 538.8 K beside 968.0 R
        slack = 1.1 if place == (24, "chamber", 345) else 0.1
        assert probe.wall_temperature == pytest.approx(wall / 1.8, abs=slack), place
    if (number, name) == (30, "chamber"):
        assert adiabatic - found.adiabatic_wall_temperature / 1.8 > 50.0                       # the misprint
    else:
        assert adiabatic == pytest.approx(found.adiabatic_wall_temperature / 1.8, abs=0.1)


@pytest.mark.parametrize("number, name", SECTIONS)
def test_each_probe_satisfies_the_definition_of_h(number, name):
    """q = h (T_aw - T_w). It also settles which of reading 30's two driving temperatures is the right one."""
    found = section(number, name)
    for probe in found.probes:
        rise = found.adiabatic_wall_temperature / 1.8 - probe.wall_temperature
        assert probe.coefficient * rise / 1e3 == pytest.approx(probe.heat_flux, rel=2e-3), (number, name, probe.angle)
    if (number, name) == (30, "chamber"):
        wrong = [p.coefficient * (3396.3 - p.wall_temperature) / 1e3 / p.heat_flux - 1.0 for p in found.probes]
        assert min(wrong) > 0.015


def test_the_mixture_ratio_is_the_percentage_and_one_printed_ratio_is_not():
    printed = {24: 5.934, 27: 5.502, 30: 5.485, 34: 5.410, 37: 3.904}                           # Table I
    for number, ratio in printed.items():
        found = nasa.READINGS[number].run.oxidiser_fuel_ratio
        assert found == pytest.approx(5.394 if number == 24 else ratio, abs=1.5e-3), number     # 5.394 is Figure 5's
    assert nasa.PROFILE_RUN.oxidiser_fuel_ratio == pytest.approx(83.5 / 16.5, rel=1e-12)


def test_the_constants_have_the_mean_and_the_spread_the_summary_prints():
    """TN D-6396 p.1: mean C 0.0232 and 0.0184, largest variation 38 % and 27 %, in the chamber and at the throat."""
    for name, mean, spread in (("chamber", 0.0232, 0.38), ("throat", 0.0184, 0.27)):
        rings = [[probe.constant for probe in section(number, name).probes] for number in nasa.READINGS]
        assert fmean(c for ring in rings for c in ring) == pytest.approx(mean, abs=5.1e-5)
        assert max((max(ring) - min(ring)) / fmean(ring) for ring in rings) == pytest.approx(spread, abs=0.01)


def test_one_printed_constant_does_not_follow_its_coefficient():
    """h over C is one number around a ring, but for the weak effect of T_w. Reading 37, chamber, 285 degrees is not."""
    odd = []
    for number, name in SECTIONS:
        ratios = {probe.angle: probe.coefficient / probe.constant for probe in section(number, name).probes}
        middle = sorted(ratios.values())[2]
        odd += [(number, name, angle) for angle, ratio in ratios.items() if abs(ratio / middle - 1.0) > 0.03]
    assert (37, "chamber", 285) in odd and all(place[1] == "throat" or place == (37, "chamber", 285) for place in odd)


def test_six_probes_stand_sixty_degrees_apart_in_every_ring():
    for number, name in SECTIONS:
        angles = sorted(probe.angle for probe in section(number, name).probes)
        assert [b - a for a, b in zip(angles, angles[1:])] == [60] * 5, (number, name)


# --- Figure 8 checks itself ----------------------------------------------------------------------------------------

def test_the_three_curves_of_figure_8_give_one_driving_temperature_that_falls_along_the_wall():
    """q/h + T_w from three graphs read apart. The gas recovers less the faster it moves."""
    driving = [point.heat_flux / point.coefficient + point.wall_temperature for point in nasa.PROFILE.values()]
    assert driving == sorted(driving, reverse=True)
    assert 6000.0 < driving[0] < 6300.0 and 5200.0 < driving[-1] < 5400.0                        # R


def test_the_stations_are_those_of_figure_3():
    stations = [(point.downstream, point.area_ratio) for point in nasa.PROFILE.values()]
    assert stations == [(False, 4.64), (False, 1.78), (False, 1.0), (True, 1.27), (True, 3.33)]
    assert (10.77 / nasa.THROAT["diameter_in"]) ** 2 == pytest.approx(nasa.CONTRACTION_RATIO, abs=5e-3)
    assert nasa.THROAT["wall_radius_in"] == nasa.THROAT["diameter_in"] / 2.0


# --- the cases -----------------------------------------------------------------------------------------------------

def test_both_cases_are_experiments_and_say_what_they_lack():
    for case, number in ((ALONG, "TN D-2832"), (AROUND, "TN D-6396")):
        assert case.source_kind is SourceKind.EXPERIMENT and case.origin is CaseOrigin.IMPORTED
        assert not case.allows_verdict and case.tolerance_rel is None and number in case.source
        assert any("temperature of the gaseous hydrogen" in text for text in case.missing)


def test_the_cases_hold_the_numbers_of_the_tables():
    """One transcription: each quantity is the same number as the table it came from."""
    along = {q.key: (q.value, q.unit) for q in ALONG.quantities}
    for name, point in nasa.PROFILE.items():
        assert along.pop(f"heat_flux:{name}") == (point.heat_flux, "Btu/(s*in^2)")
        assert along.pop(f"heat_transfer_coefficient:{name}") == (point.coefficient, "Btu/(s*in^2*R)")
    around = {q.key: (q.value, q.unit) for q in AROUND.quantities}
    for number, name in SECTIONS:
        found = section(number, name)
        assert around.pop(f"adiabatic_wall_temperature:reading_{number}:{name}") == (
            found.adiabatic_wall_temperature, "R")
        for probe in found.probes:
            place = f"reading_{number}:{name}:{probe.angle}"
            assert around.pop(f"heat_flux:{place}") == (probe.heat_flux, "MW/m^2")
            assert around.pop(f"heat_transfer_coefficient:{place}") == (probe.coefficient, "kW/(m^2*K)")
    assert along == {} and around == {}


def test_the_graph_carries_its_reading_allowance_and_the_print_its_digits():
    """Three pixels of the scan at 300 dpi: 3.0 units of q and 0.0004 of h are 35 and 24 pixels."""
    for quantity in ALONG.quantities:
        flux = quantity.key.startswith("heat_flux")
        assert quantity.uncertainty == (0.25 if flux else 5.0e-5)
    for quantity in AROUND.quantities:
        assert quantity.uncertainty is None
        text = f"{quantity.value:.{quantity.significant_figures}g}"
        assert float(text) == quantity.value, quantity.key


@pytest.mark.parametrize("case", [ALONG, AROUND], ids=["along", "around"])
@pytest.mark.parametrize("scale", [1.0, 2.5, 0.1])
def test_no_difference_is_judged_whatever_its_size(case, scale):
    found = compare(case, {q.key: ObservedQuantity(q.key, q.value * scale, q.unit) for q in case.quantities})
    assert found.verdict == COMPARED and {row.verdict for row in found.rows} == {COMPARED}
    assert all(row.bound is None and row.rel_diff == pytest.approx(scale - 1.0) for row in found.rows)


def test_the_case_module_reaches_no_solver():
    tree = ast.parse(inspect.getsource(nasa))
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {"__future__", "types", "typing", "cases"}
