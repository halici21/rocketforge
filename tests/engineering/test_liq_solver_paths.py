"""V2: parts of the engine relations that no value check reached (``V2_TEST_AUDIT.md`` §4).

Each test here answers a fault that was put into the code and that every other
test let through. Expected values come from a closed form, from a limit, or from
the same solution found along another path.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from rocketforge.core.result import Solution, Status
from rocketforge.engineering.chamber_geometry import cylindrical_conical_chamber, nozzle_length
from rocketforge.engineering.heat_transfer import bartz, channel, coolant, routes
from rocketforge.engineering.injector import hydraulics
from rocketforge.engineering.nozzle_contour import axisymmetric, outline, wall
from rocketforge.engineering.power_cycle import closed_cycle, compression, expansion, gas_generator
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio
from rocketforge.physics.fluids import METHANE, FluidProperty, PropertyStatus

from test_cooling_channel import AHEAD, BEHIND, DEPTHS, FLOW, GAS, THROAT, WALL, WATERY, lay, march, pipe  # noqa: E402
from test_liq_unit_scaling import SI, Fluid  # noqa: E402

DEG = math.pi / 180.0


# =============================================================================
# the chamber
# =============================================================================

def test_a_residual_of_either_sign_at_the_smallest_chamber_is_a_zero_cylinder():
    """``L*`` at the convergent's own volume leaves only rounding, and rounding has two signs."""
    signs = set()
    for contraction in np.linspace(1.5, 12.0, 60):
        probe = cylindrical_conical_chamber(0.01, 100.0, float(contraction), 0.5).value
        volume = probe.converging_volume
        solution = cylindrical_conical_chamber(0.01, volume / 0.01, float(contraction), 0.5)
        residual = volume / 0.01 * 0.01 - volume
        signs.add(math.copysign(1.0, residual) if residual else 0.0)
        assert solution.value is not None
        assert solution.value.cylinder_length <= 1.0e-12 * solution.value.converging_length
        codes = [d.code for d in solution.diagnostics]
        assert ("CYLINDER_ZERO_AT_BOUNDARY" in codes) == (residual < 0.0)
    assert {-1.0, 1.0} <= signs                            # both were met


# =============================================================================
# the injector
# =============================================================================

def test_a_count_that_misses_a_whole_number_by_rounding_is_that_number():
    """The diameter that ``n`` holes need gives ``n`` back, whichever way the last digit falls."""
    above = 0
    for flow in (0.7, 13.0, 200.0):
        sizing = hydraulics.orifice_sizing(flow, 1141.0, 2.0e6, 0.8).value
        for n in range(1, 200):
            diameter = hydraulics.holes_from_count(sizing, n).value.hole_diameter
            split = hydraulics.holes_from_diameter(sizing, diameter).value
            above += split.hole_count > n
            assert split.whole_hole_count == n
        # a real fraction of a hole is still a hole more
        assert hydraulics.holes_from_diameter(sizing, diameter * (1.0 - 1e-6)).value.whole_hole_count == 200
    assert above > 20                                      # rounding did fall above a whole number


def test_one_hole_is_no_warning_and_many_holes_keep_their_count():
    below = 0
    for flow in np.linspace(0.5, 20.0, 200):
        sizing = hydraulics.orifice_sizing(float(flow), 1141.0, 2.0e6, 0.8).value
        split = hydraulics.holes_from_diameter(sizing, hydraulics.holes_from_count(sizing, 1).value.hole_diameter)
        below += split.value.hole_count < 1.0
        assert split.value.whole_hole_count == 1 and not split.diagnostics
    assert below > 20                                      # rounding did fall below one hole
    for n in range(20_000, 20_200):                        # the last digit of a large count is a larger number
        split = hydraulics.holes_from_diameter(sizing, hydraulics.holes_from_count(sizing, n).value.hole_diameter)
        assert split.value.whole_hole_count == n


def test_a_hole_just_smaller_than_the_flow_area_is_no_warning():
    sizing = hydraulics.orifice_sizing(1.0, 1141.0, 2.0e6, 0.8).value
    for count, codes in ((1.02, 0), (0.98, 1)):
        split = hydraulics.holes_from_diameter(sizing, math.sqrt(4.0 * sizing.flow_area / count / math.pi))
        assert split.value.hole_count == pytest.approx(count) and len(split.diagnostics) == codes


# =============================================================================
# the cooling channel: the answer does not depend on how it is searched for
# =============================================================================

class Ending:
    """WATERY with no data above ``end``."""

    def __init__(self, end: float) -> None:
        self.end = end

    def state(self, t, p):
        return None if t > self.end else WATERY.state(t, p)


def test_a_fluid_model_that_ends_just_above_the_film_changes_nothing():
    """The search for the wall runs into the end of the data and has to come back from it."""
    whole = march()
    films = [0.5 * (s.coolant_temperature + s.coolant_wall) for s in whole.stations]
    for margin in (0.01, 0.5, 5.0, 40.0):
        cut = march(coolant=Ending(max(films) + margin))
        assert cut.heat == pytest.approx(whole.heat, rel=1e-9)
        assert [s.coolant_wall for s in cut.stations] == pytest.approx(
            [s.coolant_wall for s in whole.stations], rel=1e-7)


def test_a_wall_close_to_the_coolant_and_one_far_from_it():
    """First guesses of 50 K are far too high for a thin film and far too low for a poor one."""
    for flow, inlet, factor in ((60.0, 300.0, 0.02), (12.0, 300.0, 1.0), (30.0, 1500.0, 1.0)):
        result = march(lay(depths=routes.ChannelDepths(6.0e-3, 5.0e-3, 8.0e-3)), coolant_flow=flow,
                       inlet_temperature=inlet, gas_side_factor=factor)
        for s in result.stations:
            # what the metal carries and what the film takes are the same heat
            assert s.gas_wall - s.coolant_wall == pytest.approx(
                s.heat_flux * WALL.thickness / WALL.conductivity, rel=1e-6)
            assert s.coolant_wall > s.coolant_temperature


def test_the_gas_side_factor_is_one_unless_stated():
    assert march() == march(gas_side_factor=1.0)


def test_the_narrowest_station_is_looked_for_where_the_channels_double():
    """Behind the inlet of a pass and a half there are 2N channels: narrower than N at the throat."""
    passes = lay(routes.ChannelRoute.PASS_AND_A_HALF, channels=200, inlet_area_ratio=3.0)
    # the channel's floor is one wall thickness outside r = r_t sqrt(A/At)
    pitch = 2.0 * math.pi * (0.1 * math.sqrt(3.0) + WALL.thickness) / 400
    assert pitch < 2.0 * math.pi * (0.1 + WALL.thickness) / 200               # below the throat's
    tight = channel.ChannelWall(1.0001 * pitch, WALL.thickness, WALL.conductivity, WALL.roughness)
    with pytest.raises(channel.ChannelError, match="no room for 400 channels at A/At 3"):
        march(passes, wall=tight)
    fits = channel.ChannelWall(0.98 * pitch, WALL.thickness, WALL.conductivity, WALL.roughness)
    try:
        march(passes, wall=fits)
    except channel.ChannelError as error:                  # nearly no channel left: it may choke or be rough
        assert "no room" not in str(error)


def test_the_wall_thickness_counts_when_the_narrowest_station_is_chosen():
    """The floor is at r + t. Just past A/At 4 the 2N channels are narrower there, though r/N is not."""
    passes = lay(routes.ChannelRoute.PASS_AND_A_HALF, inlet_area_ratio=4.004)
    throat_pitch = 2.0 * math.pi * (0.1 + WALL.thickness) / 240
    inlet_pitch = 2.0 * math.pi * (0.1 * math.sqrt(4.004) + WALL.thickness) / 480
    assert inlet_pitch < throat_pitch and math.sqrt(4.004) / 480 > 1.0 / 240
    rib = 0.5 * (inlet_pitch + throat_pitch)
    with pytest.raises(channel.ChannelError, match="no room for 480 channels at A/At 4"):
        march(passes, wall=replace(WALL, rib=rib))


def test_a_refusal_names_the_side_of_the_throat():
    rough = channel.ChannelWall(WALL.rib, WALL.thickness, WALL.conductivity, 2.0e-4)
    with pytest.raises(channel.ChannelError, match=r"at A/At 3 ahead of the throat"):
        march((pipe(3, 0.1),), wall=rough)
    with pytest.raises(channel.ChannelError, match=r"at A/At [\d.]+, above"):
        march(wall=rough)


def test_a_pass_without_channels_or_cells_is_refused():
    good = pipe(3, 0.1)
    for bad in (channel.ChannelPass(0, good.cells), channel.ChannelPass(240, ())):
        with pytest.raises(ValueError, match="at least one pass"):
            march((bad,))
    for depth in (0.0, -1.0e-3, math.nan, math.inf):
        with pytest.raises(ValueError, match="channel depth"):
            march((pipe(3, 0.1, depth=depth),))


def test_one_channel_around_the_wall_is_a_channel():
    result = march((pipe(4, 0.1, channels=1),))
    area = 2.0 * math.pi * 0.1 * math.sqrt(3.0) * 0.1
    assert result.area == pytest.approx(area, rel=1e-12)
    assert result.stations[1].width == pytest.approx(
        2.0 * math.pi * (0.1 * math.sqrt(3.0) + WALL.thickness) - WALL.rib, rel=1e-12)


def test_a_first_cell_with_area_takes_half_its_own_heat_first():
    """No station ahead of it to learn its flux from. h = cp T + p/rho, and u^2/2 comes out of it."""
    whole = pipe(2, 0.2)
    first = march((channel.ChannelPass(240, whole.cells[1:]),)).stations[0]
    enthalpy = 2500.0 * (first.coolant_temperature - 300.0) + (first.pressure - 1.5e7) / 800.0
    half = 0.5 * first.heat_flux * first.area / 30.0
    assert enthalpy + 0.5 * first.velocity ** 2 == pytest.approx(half, rel=0.01)


def test_there_is_no_speed_of_sound_at_the_edge_of_the_data():
    class Edge:
        def state(self, t, p):
            return None if t > 300.0 else channel.CoolantState(p / (4124.0 * t), 14500.0 * t, 14500.0, 9e-6, 0.18)

    assert channel.sound_speed(Edge(), 200.0, 1.0e7) is not None
    assert channel.sound_speed(Edge(), 300.0, 1.0e7) is None       # one side has no data
    assert channel.sound_speed(Edge(), 301.0, 1.0e7) is None


def test_one_channel_and_an_odd_number_of_them():
    for n in (1, 9, 241):
        with pytest.raises(channel.ChannelError, match="even number"):
            lay(routes.ChannelRoute.TWO_PASS, channels=n)
        assert lay(channels=n)[0].channels == n
    assert [p.channels for p in lay(routes.ChannelRoute.TWO_PASS, channels=8)] == [4, 4]


def test_the_cooled_end_may_be_just_behind_the_throat():
    """A/At 1.02 is behind the throat: it needs the wall, and its cells are there."""
    passage, = lay(cooled=1.02)
    assert passage.cells[0].area_ratio == pytest.approx(1.02) and passage.cells[0].area == 0.0
    behind = [c for c in passage.cells if c.branch is FlowBranch.SUPERSONIC]
    assert math.fsum(c.area for c in behind) == pytest.approx(BEHIND.wall_area(1.02), rel=1e-9)
    for wall_behind, depths in ((None, DEPTHS), (BEHIND, routes.ChannelDepths(3.0e-3, 2.0e-3))):
        with pytest.raises(ValueError, match="needs that wall"):
            routes.channel_passes(AHEAD, wall_behind, route=routes.ChannelRoute.FROM_NOZZLE, channels=240,
                                  depths=depths, cooled_area_ratio=1.02)


def test_the_heat_just_behind_the_throat_is_counted():
    """A/At 1.02: the cone's area is A_t (0.02)/sin(angle) and its flux is nearly the throat's."""
    shape = dict(contraction_ratio=3.0, converging_half_angle=0.4, cylinder_length=0.3, diverging_half_angle=0.26)
    found = bartz.wall_heat(GAS, THROAT, 800.0, cooled_area_ratio=1.02, **shape)
    area = math.pi * 0.01 * 0.02 / math.sin(0.26)
    assert found.diverging_area == pytest.approx(area, rel=1e-12)
    assert found.diverging == pytest.approx(area * bartz.heat_flux(1.0, GAS, THROAT, 800.0), rel=0.02)


# =============================================================================
# the coolant's outlet
# =============================================================================

class Model(Fluid):
    """h = cp T + p/rho, with no data above ``end`` and, if asked, none for the enthalpy at a point."""

    def __init__(self, end=math.inf, blank=lambda t, p: False):
        super().__init__(SI, stiff=True)
        self.end, self.blank = end, blank

    def evaluate(self, request):
        if request.temperature > self.end:
            return Solution(value=None, status=Status.NO_SOLUTION)
        found = super().evaluate(request)
        if not self.blank(request.temperature, request.pressure):
            return found
        gone = FluidProperty.SPECIFIC_ENTHALPY
        return replace(found, value=replace(
            found.value, values={q: v for q, v in found.value.values.items() if q is not gone},
            statuses={**found.value.statuses, gone: PropertyStatus.NOT_REQUESTED}))


BATH = dict(inlet_temperature=110.0, inlet_pressure=2.0e7, outlet_pressure=1.5e7)


def outlet_by_hand(heat):
    return 110.0 + (heat + (2.0e7 - 1.5e7) / 400.0) / 2500.0


@pytest.mark.parametrize("heat", [1.0e3, 2.5e4, 5.0e5, 3.0e6])
def test_the_outlet_does_not_depend_on_where_the_fluid_model_ends(heat):
    exact = outlet_by_hand(heat)
    for margin in (math.inf, 40.0, 1.0, 0.2):          # the search stops 0.1 K from the end
        found = coolant.coolant_outlet(Model(exact + margin), METHANE, heat_per_mass=heat, **BATH)
        assert found.temperature == pytest.approx(exact, rel=1e-9)
    with pytest.raises(coolant.CoolantError, match="beyond the range"):
        coolant.coolant_outlet(Model(exact - 0.5), METHANE, heat_per_mass=heat, **BATH)


def test_the_heat_ceiling_ends_where_the_fluid_model_ends():
    for end, reached in ((math.inf, 700.0), (412.0, 412.0)):
        heat, at = coolant.coolant_heat_ceiling(Model(end), METHANE, wall_temperature=700.0, **BATH)
        assert at == pytest.approx(reached, abs=0.02) and at <= reached
        assert heat == pytest.approx(2500.0 * (at - 110.0) - 5.0e6 / 400.0, rel=1e-9)


def test_a_state_without_an_enthalpy_is_a_refusal():
    inlet, outlet = (lambda t, p: p == 2.0e7), (lambda t, p: p == 1.5e7)
    for blank, text in ((inlet, "at the inlet: "), (outlet, "inlet temperature and outlet pressure")):
        with pytest.raises(coolant.CoolantError, match=text):
            coolant.coolant_outlet(Model(blank=blank), METHANE, heat_per_mass=5.0e5, **BATH)
        with pytest.raises(coolant.CoolantError, match=text):
            coolant.coolant_heat_ceiling(Model(blank=blank), METHANE, wall_temperature=700.0, **BATH)
    hole = Model(blank=lambda t, p: p == 1.5e7 and 262.0 < t < 264.0)
    with pytest.raises(coolant.CoolantError, match="two-phase region"):
        coolant.coolant_outlet(hole, METHANE, heat_per_mass=2500.0 * 153.0 - 12500.0, **BATH)


# =============================================================================
# the nozzle wall and its flow
# =============================================================================

def turned_pressure(gamma: float, mach: float, turn: float) -> float:
    """p2/p1 behind a simple wave that turns the flow away by ``turn``: Prandtl-Meyer, by bisection."""
    k = math.sqrt((gamma + 1.0) / (gamma - 1.0))

    def angle(m: float) -> float:
        b = math.sqrt(m * m - 1.0)
        return k * math.atan(b / k) - math.atan(b)

    low, high = 1.0, 50.0
    for _ in range(200):
        middle = 0.5 * (low + high)
        low, high = (middle, high) if angle(middle) < angle(mach) + turn else (low, middle)
    p = [(1.0 + 0.5 * (gamma - 1.0) * m * m) ** (-gamma / (gamma - 1.0)) for m in (low, mach)]
    return p[0] / p[1]


@pytest.mark.parametrize("gamma", [1.15, 1.4])
@pytest.mark.parametrize("mach, from_, to", [(1.5, 0.0, 12.0), (3.0, 15.0, 10.0), (4.0, 5.0, 25.0), (2.0, 20.0, 20.0)])
def test_the_gas_turns_onto_the_wall_through_a_simple_wave(gamma, mach, from_, to):
    march_ = axisymmetric._March(PerfectGas(gamma), axisymmetric._uniform, lambda x: 1.0, lambda x: 0.0, 4)
    total = 1.0 + 0.5 * (gamma - 1.0) * mach ** 2          # T0/T; the total speed of sound is 1
    u = mach / math.sqrt(total) * math.cos(from_ * DEG)
    found = march_._wall_pressure(u, math.tan(from_ * DEG), 0.37, math.tan(to * DEG))
    assert found == pytest.approx(0.37 * turned_pressure(gamma, mach, (to - from_) * DEG), rel=1e-9)


def test_the_signals_run_along_the_mach_lines():
    """The two slopes that carry the flux are tan(theta -+ mu), with sin(mu) = 1/M."""
    gamma = 1.2
    mach, theta = np.array([1.2, 1.8, 3.0, 5.0]), np.array([0.0, 10.0, -7.0, 20.0]) * DEG
    speed = mach / np.sqrt(1.0 + 0.5 * (gamma - 1.0) * mach ** 2)
    pressure = (1.0 + 0.5 * (gamma - 1.0) * mach ** 2) ** (-gamma / (gamma - 1.0)) / gamma
    march_ = axisymmetric._March(PerfectGas(gamma), axisymmetric._uniform, lambda x: 1.0, lambda x: 0.0, 4)
    f, g, low, high = march_._flux(speed * np.cos(theta), np.tan(theta), pressure)
    mu = np.arcsin(1.0 / mach)
    assert low == pytest.approx(np.tan(theta - mu), rel=1e-9)
    assert high == pytest.approx(np.tan(theta + mu), rel=1e-9)
    # mass, axial and radial momentum through an axial and through a radial face
    density = (1.0 + 0.5 * (gamma - 1.0) * mach ** 2) ** (-1.0 / (gamma - 1.0))
    u, v = speed * np.cos(theta), speed * np.sin(theta)
    assert f == pytest.approx(np.array([density * u, density * u * u + pressure, density * u * v]), rel=1e-9, abs=1e-12)
    assert g == pytest.approx(np.array([density * v, density * u * v, density * v * v + pressure]), rel=1e-9, abs=1e-12)


def finest(segment: outline.WallSegment, throat_radius: float) -> int:
    """The steps the two limits ask for, from the curve itself on a fine grid of its parameter."""
    t = np.linspace(0.0, 1.0, 40_001)
    points = np.array([segment.at(float(v)) for v in t])
    angle = np.arctan(points[:, 2])
    speed = np.hypot(np.diff(points[:, 0]), np.diff(points[:, 1])) / np.diff(t)
    turning = np.abs(np.diff(angle)) / np.diff(t)
    return max(1, math.ceil(speed.max() / (outline.STEP * throat_radius) * (1.0 - 1e-6)),
               math.ceil(turning.max() / outline.TURN * (1.0 - 1e-6)))


def test_a_curve_gets_the_steps_its_length_and_its_turning_ask_for():
    """No fewer, so the points stay close; no more, so the limits are the reason for each."""
    curve, arc, line = outline.Curve.PARABOLA, outline.Curve.ARC, outline.Curve.LINE
    turn = 40.0 * DEG
    segments = [
        outline.WallSegment("even", curve, (0.0, 1.0), (4.0, 3.0), (1.5, 2.2)),
        outline.WallSegment("sharp inside", curve, (0.0, 1.0), (1.0, 1.35), (0.45, 1.33)),
        outline.WallSegment("sharp at the start", curve, (0.0, 1.0), (6.0, 3.0), (0.3, 1.4)),
        outline.WallSegment("sharp at the end", curve, (0.0, 1.0), (3.0, 2.05), (2.8, 2.0)),
        outline.WallSegment("long", curve, (0.0, 1.0), (40.0, 9.0), (18.0, 5.0)),
        outline.WallSegment("arc", arc, (0.0, 1.0), (0.4 * math.sin(turn), 1.4 - 0.4 * math.cos(turn)), (0.0, 1.4), 0.4),
        outline.WallSegment("wide arc", arc, (-9.0 * math.sin(turn), 10.0 - 9.0 * math.cos(turn)), (0.0, 1.0),
                            (0.0, 10.0), 9.0),
        outline.WallSegment("arc through its middle", arc, (-0.3, 1.4 - math.sqrt(0.16 - 0.09)),
                            (0.2, 1.4 - math.sqrt(0.16 - 0.04)), (0.0, 1.4), 0.4),
        outline.WallSegment("cone", line, (0.0, 1.0), (3.0, 2.0)),
        outline.WallSegment("short", line, (0.0, 1.0), (0.01, 1.0))]
    for s in segments:
        assert s.steps(1.0) == finest(s, 1.0), s.name
    assert outline.WallSegment("ten", line, (0.0, 1.0), (1.0, 1.0)).steps(1.0) == 10


def test_a_segment_is_dropped_by_its_length_over_the_throat_radius():
    for radius in (1.0e-3, 1.0, 50.0):
        names = [s.name for s in outline.wall_segments(None, wall.conical_wall(radius, 9.0, 0.3, 1.0e-6))]
        assert names == ["throat arc, behind", "nozzle cone"]
        names = [s.name for s in outline.wall_segments(None, wall.conical_wall(radius, 9.0, 0.3, 1.0e-13))]
        assert names == ["nozzle cone"]


@pytest.mark.parametrize("arc", [0.02, 0.3])
def test_a_small_throat_arc_still_has_its_area(arc):
    """Swept on a fine grid of the wall's own radius(x), and by the ring's closed form ahead of the throat."""
    for behind in (wall.conical_wall(1.0, 6.0, 0.6, arc), wall.bell_wall(1.0, 20.0, 0.8, arc, 0.55, 0.15)):
        end = arc * math.sin(behind.initial_angle)
        x = np.concatenate([np.linspace(0.0, end, 4001), np.linspace(end, behind.length, 8001)[1:]])
        r = np.array([behind.radius(float(v)) for v in x])
        swept = float(np.sum(np.pi * (r[1:] + r[:-1]) * np.hypot(np.diff(x), np.diff(r))))
        assert behind.wall_area() == pytest.approx(swept, rel=1e-6)
    ahead = wall.converging_wall(1.0, 20.0, 3.0, 0.5, arc)
    ring = 2.0 * math.pi * arc * ((1.0 + arc) * 0.5 - arc * math.sin(0.5))
    joint = 1.0 + arc * (1.0 - math.cos(0.5))
    cone = math.pi * (3.0 - joint ** 2) / math.sin(0.5)
    assert math.fsum(a for _ratio, a in ahead.stations()) == pytest.approx(ring + cone, rel=1e-9)


def test_a_short_shallow_bell_finds_its_own_points():
    """A/At 1.1: the parabola's legs are a few hundredths of the throat radius."""
    bell = wall.bell_wall(1.0, 1.1, 0.8, 0.0, 0.45, 0.15)
    for x in np.linspace(0.0, bell.length, 9):
        assert bell.position(bell.radius(float(x)) ** 2) == pytest.approx(float(x), abs=1e-9)
    # the same parabola, from its three points
    corner = (math.sqrt(1.1) - 1.0 - bell.length * math.tan(0.15)) / (math.tan(0.45) - math.tan(0.15))
    middle = (corner, 1.0 + corner * math.tan(0.45))
    t = 0.3
    x = 2.0 * t * (1.0 - t) * middle[0] + t * t * bell.length
    r = (1.0 - t) ** 2 + 2.0 * t * (1.0 - t) * middle[1] + t * t * math.sqrt(1.1)
    assert bell.radius(x) == pytest.approx(r, rel=1e-12)


def test_the_throat_arc_may_come_up_to_the_exit_radius_and_no_further():
    """1 + a (1 - cos) = sqrt(ratio) is the limit, with a the arc's radius over the throat's."""
    angle, ratio = 35.0 * DEG, 6.0
    limit = (math.sqrt(ratio) - 1.0) / (1.0 - math.cos(angle))
    assert wall.conical_wall(0.1, ratio, angle, limit * (1.0 - 1e-6)).length > 0.0
    with pytest.raises(wall.ContourError, match="reaches the exit radius"):
        wall.conical_wall(0.1, ratio, angle, limit * (1.0 + 1e-6))


def test_a_bell_exists_exactly_between_its_chord_angles():
    """The chord runs from the end of the throat arc to the exit."""
    arc, first, ratio, fraction = 0.4, 31.0 * DEG, 20.0, 0.8
    length = nozzle_length.bell_nozzle_length(1.0, ratio, fraction)
    rise = math.sqrt(ratio) - 1.0 - arc * (1.0 - math.cos(first))
    chord = math.atan(rise / (length - arc * math.sin(first)))
    assert wall.bell_wall(0.1, ratio, fraction, arc, first, chord * (1.0 - 1e-6)).length > 0.0
    with pytest.raises(wall.ContourError, match="no canted parabola"):
        wall.bell_wall(0.1, ratio, fraction, arc, first, chord * (1.0 + 1e-6))


# =============================================================================
# the pumps and the loop
# =============================================================================

def test_a_pump_has_one_stage_unless_stated():
    pumped = dict(inlet_temperature=112.0, inlet_pressure=5.0e5, discharge_pressure=2.0e7, efficiency=0.7)
    fluid = Fluid(SI, stiff=True)
    assert (compression.fluid_compression(fluid, METHANE, **pumped)
            == compression.fluid_compression(fluid, METHANE, stages=1, **pumped))
    assert compression.RealPump(fluid, METHANE, 112.0, 5.0e5, 0.7).stages == 1


def test_two_shafts_that_ask_more_than_they_give_have_no_balance():
    """Each condition of the Jacobian alone: one weak turbine, the other weak, and both through each other."""
    def turbine(flow):
        return closed_cycle.LoopTurbine(flow, 800.0, 3000.0, 1.3, 0.7, 1.0e7)

    def pump(flow, *demands):
        return closed_cycle.PumpStage(flow, 400.0, 0.7, 3.0e5, tuple(closed_cycle.Demand(*d) for d in demands))

    strong, weak = turbine(100.0), turbine(5.0)
    easy, hard = pump(20.0, (2.0e6, 1.0, 0)), pump(200.0, (2.0e6, 1.0, 0))
    easy2, hard2 = pump(20.0, (2.0e6, 1.0, 1)), pump(200.0, (2.0e6, 1.0, 1))
    balanced = closed_cycle.solve_loop((strong, strong), ((easy,), (easy2,)), 0.98)
    for p, t, s in zip(balanced, (strong, strong), (easy, easy2)):
        assert 0.98 * t.power(p) == pytest.approx(s.power(balanced), rel=1e-9)
    for turbines, shafts in (((weak, strong), ((hard,), (easy2,))), ((strong, weak), ((easy,), (hard2,))),
                             ((weak, weak), ((hard,), (hard2,))),
                             ((strong, strong), ((pump(1100.0, (2.0e6, 1.0, 1)),), (pump(1100.0, (2.0e6, 1.0, 0)),)))):
        with pytest.raises(closed_cycle.LoopError, match="short of power"):
            closed_cycle.solve_loop(turbines, shafts, 0.98)


def test_a_small_engine_balances_at_the_pressures_of_a_large_one():
    """Every flow over a thousand: the powers follow and the pressures stay."""
    def pressures(scale):
        turbine = closed_cycle.LoopTurbine(100.0 * scale, 800.0, 3000.0, 1.3, 0.7, 1.0e7)
        pumps = [closed_cycle.PumpStage(20.0 * scale, 400.0, 0.7, 3.0e5, (closed_cycle.Demand(2.0e6, 1.0, i),))
                 for i in (1, 0)]
        return (*closed_cycle.solve_loop((turbine, turbine), ((pumps[0],), (pumps[1],)), 0.98),
                *closed_cycle.solve_loop((turbine,), ((pumps[1],),), 0.98))

    assert pressures(1.0e-3) == pytest.approx(pressures(1.0), rel=1e-9)


def test_the_mach_number_of_the_station_is_on_the_stated_side():
    """The pipe is at A/At 3 ahead of the throat, so its flux is the subsonic one."""
    perfect = PerfectGas(GAS.gamma)
    first = march((pipe(4, 0.1),)).stations[0]
    from rocketforge.engineering.heat_transfer import heat_flux
    mach = mach_from_area_ratio(3.0, perfect, FlowBranch.SUBSONIC).value
    assert first.heat_flux == pytest.approx(heat_flux(float(mach), GAS, THROAT, first.gas_wall), rel=1e-6)
    assert FLOW["coolant_flow"] == 30.0


def test_a_stated_drive_gas_expands_like_an_ideal_gas_marched_through_its_states():
    """Two routes to one turbine: the closed form with gamma, and the integral of v dp with cp and R."""
    fluid = Fluid(SI)                                      # rho = p/(R T), R 500, cp 2500
    marched = expansion.fluid_expansion(fluid, METHANE, inlet_temperature=900.0, inlet_pressure=5.0e6,
                                        exit_pressure=2.5e5, efficiency=0.6)
    work, temperature, pressure = gas_generator.turbine_expansion(
        gas_generator.TurbineGas(900.0, 2500.0, 2500.0 / 2000.0, 5.0e6, 20.0, 0.6))
    assert pressure == pytest.approx(2.5e5, rel=1e-12)
    assert work == pytest.approx(marched.specific_work, rel=1e-6)
    assert temperature == pytest.approx(marched.exit_temperature, rel=1e-6)


def test_the_adiabatic_wall_is_between_the_static_and_the_total_temperature():
    """Pr = 1 recovers all of it at every Mach number, and gas at rest has nothing to recover."""
    for mach in (0.3, 1.0, 3.0):
        static = 3500.0 / (1.0 + 0.1 * mach ** 2)
        assert bartz.adiabatic_wall_temperature(mach, replace(GAS, prandtl=1.0)) == pytest.approx(3500.0, rel=1e-12)
        assert static < bartz.adiabatic_wall_temperature(mach, GAS) < 3500.0
    assert bartz.adiabatic_wall_temperature(1.0e-6, GAS) == pytest.approx(3500.0, rel=1e-9)


def test_a_compression_is_answered_wherever_it_starts():
    """The temperature search stops at the last digits of the enthalpy, not below them."""
    fluid = Fluid(SI, boiling=1.0e4)                       # an ideal gas that the model calls a liquid
    for temperature in np.linspace(20.0, 1500.0, 75):
        found = compression.fluid_compression(
            fluid, METHANE, inlet_temperature=float(temperature), inlet_pressure=3.0e5,
            discharge_pressure=1.5e6, efficiency=0.7)
        ideal = 2500.0 * temperature * (5.0 ** (500.0 / 2500.0) - 1.0)
        assert found.isentropic_work == pytest.approx(ideal, rel=1e-5)
        assert found.discharge_temperature == pytest.approx(temperature + ideal / 0.7 / 2500.0, rel=1e-6)
