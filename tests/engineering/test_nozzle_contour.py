"""LIQ-14: the wall and the divergence loss (``LIQ14_NOZZLE_CONTOUR.md`` §3, §5, §9).

Nothing here pins a value against a reference engine. The published curves are
NASA SP-8120's own calculations of the same equations, read from the print.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from rocketforge.engineering.chamber_geometry import cylindrical_conical_chamber
from rocketforge.engineering.chamber_geometry.nozzle_length import (
    bell_nozzle_length,
    conical_nozzle_length,
)
from rocketforge.engineering.nozzle_contour import (
    ContourError,
    FlowError,
    bell_wall,
    conical_wall,
    converging_wall,
    march_nozzle,
)
from rocketforge.engineering.nozzle_contour import axisymmetric
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio, pressure_ratio

DEG = math.pi / 180.0
GAS = PerfectGas(1.2)


def revolve(wall, length, n=20_000):
    """Swept area and volume of a wall by the trapezoid rule on its own radius(x)."""
    x = np.linspace(0.0, length, n + 1)
    r = np.array([wall.radius(float(v)) for v in x])
    slant = np.hypot(np.diff(x), np.diff(r))
    mean = 0.5 * (r[1:] + r[:-1])
    return float(np.sum(2.0 * np.pi * mean * slant))


def efficiency(wall, gas=GAS, **options):
    """A wall of unit throat radius."""
    return march_nozzle(gas, wall.radius, wall.slope, wall.length, **options).efficiency


# =============================================================================
# the wall
# =============================================================================

def test_a_sharp_cone_is_the_liq11_cone():
    wall = conical_wall(0.1, 25.0, 17.5 * DEG, 0.0)
    assert wall.length == pytest.approx(conical_nozzle_length(0.1, 25.0, 17.5 * DEG), rel=1e-14)
    assert wall.radius(wall.length) == pytest.approx(0.5, rel=1e-14)
    # a frustum's side: pi (a + b) times the slant
    slant = 0.4 / math.sin(17.5 * DEG)
    assert wall.wall_area() == pytest.approx(math.pi * 0.6 * slant, rel=1e-12)


def test_the_arc_of_a_cone_by_hand():
    """R_d = 1, 45 degrees, eps = 16: the arc ends at (s, 2 - s) with s = sqrt(1/2)."""
    wall = conical_wall(1.0, 16.0, 45.0 * DEG, 1.0)
    s = math.sqrt(0.5)
    assert wall.length == pytest.approx(s + 4.0 - (2.0 - s), rel=1e-14)
    assert wall.length == pytest.approx(3.0 + math.tan(22.5 * DEG), rel=1e-14)
    assert wall.radius(s) == pytest.approx(2.0 - s, rel=1e-12)
    assert wall.slope(s * (1 - 1e-9)) == pytest.approx(1.0, rel=1e-6)
    assert wall.radius(0.5) == pytest.approx(2.0 - math.sqrt(0.75), rel=1e-14)
    arc = 2.0 * math.pi * (2.0 * math.pi / 4.0 - s)
    cone = math.pi * (4.0 + 2.0 - s) * (4.0 - 2.0 + s) * math.sqrt(2.0)
    assert wall.wall_area() == pytest.approx(arc + cone, rel=1e-12)


def test_a_bell_meets_its_ends_and_its_angles():
    wall = bell_wall(0.1, 40.0, 0.8, 0.4, 31.0 * DEG, 8.0 * DEG)
    assert wall.length == pytest.approx(bell_nozzle_length(0.1, 40.0, 0.8), rel=1e-14)
    assert wall.radius(0.0) == pytest.approx(0.1, rel=1e-14)
    assert wall.radius(wall.length) == pytest.approx(0.1 * math.sqrt(40.0), rel=1e-12)
    assert wall.slope(0.0) == 0.0
    assert wall.slope(wall.length) == pytest.approx(math.tan(8.0 * DEG), rel=1e-9)
    joint = 0.04 * math.sin(31.0 * DEG)
    for side in (1.0 - 1e-9, 1.0 + 1e-9):              # the arc and the parabola share a tangent
        assert wall.slope(joint * side) == pytest.approx(math.tan(31.0 * DEG), rel=1e-6)
    # the curve is one parabola: equal steps of its parameter have a constant second difference
    xs = np.linspace(joint, wall.length, 400)
    slopes = [wall.slope(float(x)) for x in xs]
    assert all(b < a for a, b in zip(slopes, slopes[1:]))


def test_slope_is_the_derivative_of_radius():
    for wall in (bell_wall(0.2, 30.0, 0.7, 0.4, 33.0 * DEG, 11.0 * DEG),
                 conical_wall(0.2, 30.0, 15.0 * DEG, 0.8)):
        for x in np.linspace(0.01, 0.97, 15) * wall.length:
            h = 1e-6 * wall.length
            numeric = (wall.radius(x + h) - wall.radius(x - h)) / (2.0 * h)
            assert wall.slope(x) == pytest.approx(numeric, rel=1e-6)


@pytest.mark.parametrize("wall", [
    bell_wall(0.2, 30.0, 0.7, 0.4, 33.0 * DEG, 11.0 * DEG),
    bell_wall(0.2, 61.0, 0.737, 0.0, 32.5 * DEG, 9.0 * DEG),
    conical_wall(0.2, 30.0, 15.0 * DEG, 0.8)])
def test_wall_area_by_a_second_method(wall):
    assert wall.wall_area() == pytest.approx(revolve(wall, wall.length), rel=1e-5)


def test_stations_stop_where_asked():
    """In the arc, in the parabola, at the exit: always the area up to that area ratio."""
    wall = bell_wall(1.0, 40.0, 0.8, 0.6, 31.0 * DEG, 8.0 * DEG)
    xs = np.linspace(0.0, wall.length, 4001)
    for x in (0.2, 0.5 * wall.length):
        ratio = wall.radius(x) ** 2
        part = [v for v in xs if v < x] + [x]
        r = np.array([wall.radius(v) for v in part])
        area = float(np.sum(np.pi * (r[1:] + r[:-1]) * np.hypot(np.diff(part), np.diff(r))))
        assert wall.wall_area(ratio) == pytest.approx(area, rel=2e-4)
        assert max(a for a, _s in wall.stations(ratio)) < ratio
    assert wall.wall_area(1.0) == 0.0
    assert wall.wall_area(40.0) == wall.wall_area()
    for outside in (0.9, 40.1):
        with pytest.raises(ValueError):
            wall.stations(outside)


@pytest.mark.parametrize("wall", [
    conical_wall(0.1, 7.0, 15.0 * DEG, 0.0), conical_wall(0.1, 7.0, 15.0 * DEG, 0.4),
    bell_wall(0.1, 40.0, 0.8, 0.4, 31.0 * DEG, 8.0 * DEG),
    bell_wall(0.1, 40.0, 0.8, 0.0, 31.0 * DEG, 8.0 * DEG)])
def test_cells_lie_on_the_wall_in_order(wall):
    """LIQ-15 marches a channel along them."""
    cells = wall.cells(1.0, wall.area_ratio, 16)
    assert [c.x for c in cells] == sorted(c.x for c in cells)
    for cell in cells:
        assert wall.radius(cell.x) == pytest.approx(0.1 * math.sqrt(cell.area_ratio), rel=1e-9)
        assert wall.position(cell.area_ratio) == pytest.approx(cell.x, rel=1e-7, abs=1e-12)
    assert wall.position(1.0) == 0.0
    assert wall.position(wall.area_ratio) == pytest.approx(wall.length, rel=1e-12)
    # a split wall is the whole wall, wherever it is cut
    for cut in (1.01, 1.1, 3.0):
        parts = wall.cells(1.0, cut, 48) + wall.cells(cut, wall.area_ratio, 48)
        assert sum(c.area for c in parts) == pytest.approx(wall.wall_area(), rel=1e-9)
        assert max(c.area_ratio for c in wall.cells(1.0, cut)) < cut
    with pytest.raises(ValueError, match="not on this wall"):
        wall.cells(1.0, wall.area_ratio + 1.0)


def test_converging_cells_by_hand():
    """Unit checks of x: the arc, the cone behind it and the cylinder."""
    ahead = converging_wall(0.1, 0.03, 3.0, 25.0 * DEG, 1.5)
    cells = ahead.converging_cells(16)
    assert [c.x for c in cells] == sorted((c.x for c in cells), reverse=True)
    end = 0.15 * math.sin(25.0 * DEG)
    joint = 0.1 + 0.15 * (1.0 - math.cos(25.0 * DEG))
    for x, ratio, _area in cells:
        r = (0.25 - math.sqrt(0.15 ** 2 - x * x) if -x < end
             else joint + (-x - end) * math.tan(25.0 * DEG))
        assert 0.1 * math.sqrt(ratio) == pytest.approx(r, rel=1e-9)
    cylinder = ahead.cylinder_cells(16)
    assert sum(c.area for c in cylinder) == pytest.approx(ahead.cylinder_area, rel=1e-12)
    assert -ahead.length < min(c.x for c in cylinder)
    assert max(c.x for c in cylinder) < ahead.cylinder_length - ahead.length < min(c.x for c in cells)


def test_a_sharp_converging_section_is_liq5s():
    chamber = cylindrical_conical_chamber(0.01, 1.0, 4.0, 30.0 * DEG).value
    wall = converging_wall(chamber.throat_radius, chamber.chamber_volume, 4.0, 30.0 * DEG, 0.0)
    assert wall.cylinder_length == pytest.approx(chamber.cylinder_length, rel=1e-12)
    assert wall.length == pytest.approx(chamber.injector_to_throat_length, rel=1e-12)
    cone = math.pi * 3.0 * chamber.throat_radius ** 2 / math.sin(30.0 * DEG)
    assert wall.wall_area == pytest.approx(
        2.0 * math.pi * chamber.chamber_radius * chamber.cylinder_length + cone, rel=1e-12)


def test_the_upstream_arc_keeps_the_volume():
    """L* is a volume: the rounded throat takes its space from the cylinder."""
    rt, eps_c, beta, arc = 0.1, 4.0, 30.0 * DEG, 1.5
    volume = 1.0 * math.pi * rt ** 2
    wall = converging_wall(rt, volume, eps_c, beta, arc)
    sharp = converging_wall(rt, volume, eps_c, beta, 0.0)
    assert wall.cylinder_length < sharp.cylinder_length
    # rebuild the profile from its definition, throat to chamber, and integrate it
    joint_x, joint_r = arc * math.sin(beta), 1.0 + arc * (1.0 - math.cos(beta))
    end = joint_x + (2.0 - joint_r) / math.tan(beta)
    x = np.linspace(0.0, end, 200_001)
    r = np.where(x < joint_x, 1.0 + arc - np.sqrt(np.maximum(arc ** 2 - x ** 2, 0.0)),
                 joint_r + (x - joint_x) * math.tan(beta))
    trapezoid = float(np.sum(0.5 * (r[1:] ** 2 + r[:-1] ** 2) * np.diff(x))) * math.pi
    cylinder = math.pi * eps_c * wall.cylinder_length / rt
    assert (trapezoid + cylinder) * rt ** 3 == pytest.approx(volume, rel=1e-9)
    assert wall.length == pytest.approx(rt * end + wall.cylinder_length, rel=1e-12)
    slant = float(np.sum(np.pi * (r[1:] + r[:-1]) * np.hypot(np.diff(x), np.diff(r))))
    assert wall.wall_area == pytest.approx(slant * rt ** 2 + wall.cylinder_area, rel=1e-8)
    assert math.fsum(s for _a, s in wall.stations()) + wall.cylinder_area == pytest.approx(
        wall.wall_area, rel=1e-12)


def test_shapes_that_do_not_exist_are_refused():
    chord = math.degrees(math.atan((math.sqrt(40.0) - 1.0)
                                   / (0.8 * (math.sqrt(40.0) - 1.0) / math.tan(15.0 * DEG))))
    with pytest.raises(ContourError, match=f"{chord:.1f}°"):      # both angles below the chord
        bell_wall(0.1, 40.0, 0.8, 0.0, 17.0 * DEG, 8.0 * DEG)
    with pytest.raises(ContourError, match="no canted parabola"):  # both above it
        bell_wall(0.1, 40.0, 0.8, 0.0, 30.0 * DEG, 20.0 * DEG)
    with pytest.raises(ContourError, match="reaches the exit radius"):
        bell_wall(0.1, 2.0, 0.8, 5.0, 40.0 * DEG, 8.0 * DEG)
    with pytest.raises(ContourError, match="longer than the nozzle"):
        bell_wall(0.1, 9.0, 0.1, 5.0, 30.0 * DEG, 8.0 * DEG)
    with pytest.raises(ContourError, match="reaches the exit radius"):
        conical_wall(0.1, 1.2, 40.0 * DEG, 1.0)
    with pytest.raises(ContourError, match="wider than the chamber"):
        converging_wall(0.1, 0.05, 1.5, 45.0 * DEG, 2.0)
    with pytest.raises(ContourError, match="smallest L"):
        converging_wall(0.1, 0.001, 4.0, 30.0 * DEG, 1.0)


def test_the_smallest_chamber_named_is_the_smallest():
    with pytest.raises(ContourError) as caught:
        converging_wall(0.1, 0.001, 4.0, 30.0 * DEG, 1.0)
    least = float(str(caught.value).split(" is ")[-1].split()[0])
    assert converging_wall(0.1, 1.001 * least * math.pi * 0.01, 4.0, 30.0 * DEG,
                           1.0).cylinder_length == pytest.approx(0.0, abs=1e-3)
    with pytest.raises(ContourError):
        converging_wall(0.1, 0.999 * least * math.pi * 0.01, 4.0, 30.0 * DEG, 1.0)


@pytest.mark.parametrize("build", [
    lambda: conical_wall(0.0, 10.0, 0.3, 0.4), lambda: conical_wall(0.1, 1.0, 0.3, 0.4),
    lambda: conical_wall(0.1, 10.0, 0.0, 0.4), lambda: conical_wall(0.1, 10.0, 0.3, -0.1),
    lambda: conical_wall(0.1, 10.0, math.pi / 2.0, 0.4), lambda: conical_wall(0.1, 10.0, 0.3, math.nan),
    lambda: bell_wall(0.1, 10.0, 0.0, 0.4, 0.5, 0.1), lambda: bell_wall(0.1, 10.0, 0.8, 0.4, 0.5, -0.1),
    lambda: bell_wall(0.1, 10.0, 0.8, 0.4, 1.6, 0.1),
    lambda: converging_wall(0.1, 0.01, 1.0, 0.5, 1.0), lambda: converging_wall(0.1, 0.0, 4.0, 0.5, 1.0),
    lambda: converging_wall(0.1, 0.01, 4.0, 0.5, -1.0)])
def test_numbers_out_of_their_domain_are_refused(build):
    with pytest.raises(ValueError) as caught:
        build()
    assert not isinstance(caught.value, ContourError)


# =============================================================================
# the flow
# =============================================================================

def source_flow(alpha, mach_in, area_growth, cells):
    """March an exact point-source flow inside its own cone. Returns the flow and the exact exit.

    The apex is behind x = 0 and the wall radius there is 1. On a sphere of
    radius R about the apex the Mach number is uniform, with A/A* as R^2.
    """
    from rocketforge.physics.compressible.isentropic import area_ratio

    apex = 1.0 / math.tan(alpha)
    sonic2 = (1.0 + apex ** 2) / float(area_ratio(mach_in, GAS))      # at the wall at x = 0

    def exact(x, r):
        r = np.atleast_1d(r)
        mach = np.array([mach_from_area_ratio(((x + apex) ** 2 + v * v) / sonic2, GAS,
                                              FlowBranch.SUPERSONIC).value for v in r])
        return mach, np.arctan2(r, x + apex)

    length = apex * (math.sqrt(area_growth) - 1.0)
    flow = march_nozzle(GAS, lambda x: 1.0 + x * math.tan(alpha), lambda x: math.tan(alpha),
                        length, cells=cells, inlet=lambda r: exact(0.0, r))
    faces = np.linspace(0.0, math.sqrt(area_growth), cells + 1)
    return flow, exact(length, 0.5 * (faces[1:] + faces[:-1]))


def test_an_exact_point_source_flow_is_kept():
    """§9.3: the solution of the equations inside a cone, and second-order convergence to it."""
    errors = []
    for cells in (20, 40, 80):
        flow, (mach, angle) = source_flow(20.0 * DEG, 2.0, 9.0, cells)
        errors.append(float(np.mean(np.abs(np.array(flow.exit_mach) / mach - 1.0))))
        assert float(np.max(np.abs(np.array(flow.exit_angle) - angle))) < 2.0e-3
    assert errors[-1] < 5.0e-5
    assert errors[0] / errors[1] > 3.0 and errors[1] / errors[2] > 3.0


def test_the_wall_pressure_of_a_point_source_flow():
    flow, _exact = source_flow(20.0 * DEG, 2.0, 9.0, 60)
    from rocketforge.physics.compressible.isentropic import area_ratio

    growth = 9.0 * float(area_ratio(2.0, GAS))
    mach = mach_from_area_ratio(growth, GAS, FlowBranch.SUPERSONIC).value
    assert flow.exit_wall_pressure == pytest.approx(float(pressure_ratio(mach, GAS)), rel=1e-3)


#: NASA SP-8120 Fig. 7 (p. 18), solid curves: half-angle -> (area ratio, efficiency) at the extremes
#: and at the end of each curve. gamma 1.15, a uniform sonic flow, a sharp throat corner. Read at 220 dpi.
FIGURE_7 = {
    10.0: ((1.29, 0.9902), (2.06, 0.9954), (3.56, 0.9910), (6.8, 0.9942), (11.5, 0.9924)),
    15.0: ((1.47, 0.9781), (3.67, 0.9858), (11.7, 0.9802), (24.2, 0.9845)),
    20.0: ((1.92, 0.9610), (8.9, 0.9780), (43.8, 0.9670)),
}


@pytest.mark.parametrize("half_angle", FIGURE_7)
def test_a_cone_against_nasas_characteristics_solution(half_angle):
    """§9.4: another method for the same flow. The largest difference is the 15 degree maximum."""
    gas = PerfectGas(1.15)
    for ratio, published in FIGURE_7[half_angle]:
        wall = conical_wall(1.0, ratio, half_angle * DEG, 0.0)
        assert efficiency(wall, gas) == pytest.approx(published, abs=2.5e-3)


def test_a_cone_oscillates_about_the_point_source_value():
    """Fig. 7 and p. 16: below, above, below and above (1 + cos a)/2 as the area ratio grows."""
    gas, source = PerfectGas(1.15), (1.0 + math.cos(15.0 * DEG)) / 2.0
    signs = [efficiency(conical_wall(1.0, ratio, 15.0 * DEG, 0.0), gas) > source
             for ratio, _v in FIGURE_7[15.0]]
    assert signs == [False, True, False, True]


@pytest.mark.parametrize(("ratio", "fraction", "initial", "final"), [
    (20.0, 0.6, 34.0, 14.5), (20.0, 0.8, 29.0, 9.0), (20.0, 1.0, 25.0, 5.5), (40.0, 0.8, 31.0, 8.0)])
def test_nasas_wall_angles_are_near_the_best(ratio, fraction, initial, final):
    """§9.5: Fig. 5 (p. 15) gives the parabola nearest the optimum bell, worth 0.25 % (p. 67)."""
    def at(d_initial, d_final):
        return efficiency(bell_wall(1.0, ratio, fraction, 0.4, (initial + d_initial) * DEG,
                                    (final + d_final) * DEG), cells=30)

    chosen = at(0.0, 0.0)
    around = [at(i, e) for i in (-8.0, 0.0, 8.0) for e in (-4.0, 0.0, 4.0)]
    assert max(around) - chosen < 0.0025
    assert chosen - min(around) > 0.001                      # and not because nothing matters


def test_a_bell_beats_the_cone_of_its_length():
    """What a bell is for: the same length and area ratio, a higher efficiency."""
    bell = bell_wall(1.0, 40.0, 0.8, 0.4, 31.0 * DEG, 8.0 * DEG)
    angle = math.atan((math.sqrt(40.0) - 1.0) / bell.length)
    cone = conical_wall(1.0, 40.0, angle, 0.0)
    assert efficiency(bell) > efficiency(cone) + 0.01


def test_mass_and_momentum_are_kept():
    """§9.6: the exit thrust is the throat's thrust plus the wall's push."""
    wall = bell_wall(1.0, 30.0, 0.8, 0.4, 30.0 * DEG, 8.5 * DEG)
    flow = march_nozzle(GAS, wall.radius, wall.slope, wall.length)
    assert abs(flow.mass_defect) < 1e-12
    r2 = np.array([r * r for _x, r, _p in flow.wall])
    p = np.array([p for _x, _r, p in flow.wall])
    push = float(np.sum(0.5 * (p[1:] + p[:-1]) * np.diff(r2)))
    start = float(pressure_ratio(axisymmetric.START_MACH, GAS)
                  * (1.0 + GAS.gamma * axisymmetric.START_MACH ** 2))
    assert flow.vacuum_thrust_coefficient == pytest.approx(start + push, rel=1e-3)


def test_the_grid_and_the_start_do_not_decide_the_answer(monkeypatch):
    wall = bell_wall(1.0, 61.0, 0.8, 0.4, 32.0 * DEG, 7.5 * DEG)
    base = march_nozzle(GAS, wall.radius, wall.slope, wall.length)
    fine = march_nozzle(GAS, wall.radius, wall.slope, wall.length, cells=2 * axisymmetric.CELLS)
    assert fine.efficiency == pytest.approx(base.efficiency, abs=1e-4)
    assert fine.exit_wall_pressure == pytest.approx(base.exit_wall_pressure, rel=2e-3)
    monkeypatch.setattr(axisymmetric, "START_MACH", 1.005)
    assert efficiency(wall) == pytest.approx(base.efficiency, abs=1e-4)


def test_the_thrust_is_per_unit_of_choked_flow():
    """§5.2: in a straight tube nothing changes, so the coefficient is the starting flow's own
    stream thrust, scaled from its flow to the choked flow."""
    from rocketforge.physics.compressible.isentropic import area_ratio

    mach = axisymmetric.START_MACH
    flow = march_nozzle(GAS, lambda x: 1.0, lambda x: 0.0, 2.0)
    assert flow.vacuum_thrust_coefficient == pytest.approx(
        float(pressure_ratio(mach, GAS)) * (1.0 + GAS.gamma * mach ** 2)
        * float(area_ratio(mach, GAS)), rel=1e-9)


def test_the_j2_bell_has_its_lowest_wall_pressure_inside():
    """SP-8120 p. 17: the J-2's parabola had a wall-pressure minimum between area ratio 14 and
    the exit at 27. Its shape is Table I, p. 6: 14.7 in throat, 90 in long, 27.5 to 4.226 degrees.
    The downstream radius is not printed; 0.4 is p. 11's usual one."""
    fraction = 90.0 / (7.35 * (math.sqrt(27.5) - 1.0) / math.tan(15.0 * DEG))
    wall = bell_wall(1.0, 27.5, fraction, 0.4, 27.5 * DEG, 4.226 * DEG)
    pressure, ratio = (flow := march_nozzle(GAS, wall.radius, wall.slope, wall.length)
                       ).lowest_wall_pressure
    assert 14.0 < ratio < 27.0
    assert flow.exit_wall_pressure > 1.05 * pressure
    # Fig. 5's angles for that nozzle do not have it
    better = bell_wall(1.0, 27.5, fraction, 0.4, 30.5 * DEG, 9.0 * DEG)
    flow = march_nozzle(GAS, better.radius, better.slope, better.length)
    assert flow.lowest_wall_pressure[0] == flow.exit_wall_pressure


def test_the_loss_is_the_difference_of_the_two_coefficients():
    wall = conical_wall(1.0, 20.0, 15.0 * DEG, 0.4)
    flow = march_nozzle(GAS, wall.radius, wall.slope, wall.length)
    mach = mach_from_area_ratio(20.0, GAS, FlowBranch.SUPERSONIC).value
    ideal = 20.0 * float(pressure_ratio(mach, GAS)) * (1.0 + 1.2 * mach ** 2)
    assert flow.ideal_vacuum_thrust_coefficient == pytest.approx(ideal, rel=1e-12)
    assert flow.loss == pytest.approx(ideal * (1.0 - flow.efficiency), rel=1e-12)


def test_a_flow_that_cannot_be_marched_says_so():
    """A wall that closes turns the flow back until it is no longer supersonic along the axis."""
    with pytest.raises(FlowError):
        march_nozzle(GAS, lambda x: 1.0 - 0.6 * x, lambda x: -0.6, 1.2)
    with pytest.raises(ValueError):
        march_nozzle(GAS, lambda x: 1.0 + x, lambda x: 1.0, 0.0)
