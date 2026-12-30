"""LIQ-15: one station, the march, the routes and every refusal
(``LIQ15_COOLING_CHANNEL.md`` §8). Expected values are worked here from the
printed equations; nothing is pinned against an engine.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from rocketforge.engineering.heat_transfer import (
    HotGas,
    Throat,
    adiabatic_wall_temperature,
    contour_heat,
    coolant_equation,
    coolant_fluid,
    heat_flux,
)
from rocketforge.engineering.heat_transfer.channel import (
    ChannelCell,
    ChannelError,
    ChannelPass,
    ChannelWall,
    ConstantCoolant,
    CoolantEquation,
    CoolantState,
    FluidCoolant,
    channel_width,
    colburn_coefficient,
    fin_efficiency,
    heated_tube_coefficient,
    march_channel,
    sound_speed,
)
from rocketforge.engineering.heat_transfer.routes import (
    ChannelDepths,
    ChannelRoute,
    channel_passes,
)
from rocketforge.engineering.nozzle_contour import bell_wall, converging_wall
from rocketforge.physics.compressible import FlowBranch
from rocketforge.physics.fluids import FluidPhase

GAS = HotGas(pressure=1.0e7, temperature=3500.0, characteristic_velocity=1800.0, gamma=1.2,
             viscosity=1.1e-4, cp=2400.0, prandtl=0.67)
THROAT = Throat(diameter=0.2, curvature_radius=0.15)
WALL = ChannelWall(rib=1.0e-3, thickness=0.8e-3, conductivity=300.0, roughness=1.0e-5)
WATERY = ConstantCoolant(density=800.0, cp=2500.0, viscosity=5.0e-4, conductivity=0.12)
FLOW = dict(coolant_flow=30.0, inlet_temperature=300.0, inlet_pressure=1.5e7)
AHEAD = converging_wall(0.1, math.pi * 0.01 * 0.9, 3.0, math.radians(25.0), 1.5)
BEHIND = bell_wall(0.1, 40.0, 0.8, 0.4, math.radians(31.0), math.radians(8.0))
DEPTHS = ChannelDepths(chamber=3.0e-3, throat=2.0e-3, end=5.0e-3)
WIDE = ChannelDepths(chamber=6.0e-3, throat=5.0e-3, end=8.0e-3)


def lay(route=ChannelRoute.FROM_NOZZLE, channels=240, cooled=6.0, depths=DEPTHS, **more):
    return channel_passes(AHEAD, BEHIND, route=route, channels=channels, depths=depths,
                          cooled_area_ratio=cooled, **more)


def march(passes=None, *, gas=GAS, wall=WALL, coolant=WATERY, **flow):
    return march_channel(gas, THROAT, passes or lay(), wall, coolant, **{**FLOW, **flow})


def pipe(n: int, length: float, *, ratio=3.0, depth=2.0e-3, channels=240) -> ChannelPass:
    """A cylinder of equal cells between two end stations; its channel has one cross-section."""
    around = 2.0 * math.pi * 0.1 * math.sqrt(ratio)

    def cell(x, area):
        return ChannelCell(-x, ratio, FlowBranch.SUBSONIC, area, channels, depth)

    return ChannelPass(channels, (cell(0.0, 0.0), *(
        cell((i + 0.5) * length / n, around * length / n) for i in range(n)), cell(length, 0.0)))


def colebrook(re: float, eps: float) -> float:
    f = 0.02
    for _ in range(200):
        f = (-2.0 * math.log10(eps / 3.7 + 2.51 / (re * math.sqrt(f)))) ** -2
    return f


class IdealGas:
    """rho = p/(R T), constant cp and transport: every derivative has a closed form."""

    R, CP, MU, K = 4124.0, 14500.0, 9.0e-6, 0.18

    def state(self, t, p):
        return CoolantState(p / (self.R * t), self.CP * t, self.CP, self.MU, self.K, FluidPhase.GAS)


# =============================================================================
# one station
# =============================================================================

def test_one_station_by_hand():
    cell = ChannelCell(0.0, 1.0, FlowBranch.SUBSONIC, 0.0, 240, 2.0e-3)
    result = march((ChannelPass(240, (cell,)),))
    station, = result.stations
    # geometry: pitch on the gas side, width behind the wall, hydraulic diameter
    pitch = 2.0 * math.pi * 0.1 / 240
    w = 2.0 * math.pi * 0.1008 / 240 - 1.0e-3
    d, diameter = 2.0e-3, 2.0 * w * 2.0e-3 / (w + 2.0e-3)
    flux_of_mass = 30.0 / 240 / (w * d)
    # constant properties: the film temperature changes nothing
    h = (0.023 * 0.12 / diameter * (2500.0 * 5.0e-4 / 0.12) ** 0.4
         * (flux_of_mass * diameter / 5.0e-4) ** 0.8)
    md = math.sqrt(2.0 * h / (300.0 * 1.0e-3)) * d
    wetted = w + 2.0 * d * math.tanh(md) / md
    # bisection on the gas-side wall temperature, with the wall and the coolant in series
    low, high = 300.0, adiabatic_wall_temperature(1.0, GAS)
    resistance = pitch / (h * wetted) + 0.8e-3 / 300.0
    for _ in range(100):
        middle = 0.5 * (low + high)
        if heat_flux(1.0, GAS, THROAT, middle) > (middle - 300.0) / resistance:
            low = middle
        else:
            high = middle
    assert station.gas_wall == pytest.approx(low, rel=1e-6)
    assert station.heat_flux == pytest.approx(heat_flux(1.0, GAS, THROAT, low), rel=1e-6)
    assert station.coolant_wall == pytest.approx(low - station.heat_flux * 0.8e-3 / 300.0, rel=1e-9)
    assert station.coefficient == pytest.approx(h, rel=1e-12)
    assert station.velocity == pytest.approx(flux_of_mass / 800.0, rel=1e-12)
    assert station.reynolds == pytest.approx(flux_of_mass * diameter / 5.0e-4, rel=1e-12)
    assert station.width == pytest.approx(w, rel=1e-12)
    assert 300.0 < station.coolant_wall < station.gas_wall < 3500.0


def test_properties_are_taken_at_the_film_temperature():
    class Thinning(IdealGas):
        def state(self, t, p):
            return CoolantState(800.0, 2500.0 * t + p / 800.0, 2500.0, 0.15 / t, 0.12)

    cell = ChannelCell(0.0, 1.0, FlowBranch.SUBSONIC, 0.0, 240, 2.0e-3)
    station, = march((ChannelPass(240, (cell,)),), coolant=Thinning()).stations
    film = 0.5 * (300.0 + station.coolant_wall)
    mu, w = 0.15 / film, station.width
    diameter = 2.0 * w * 2.0e-3 / (w + 2.0e-3)
    g = 30.0 / 240 / (w * 2.0e-3)
    assert station.coefficient == pytest.approx(
        0.023 * 0.12 / diameter * (2500.0 * mu / 0.12) ** 0.4 * (g * diameter / mu) ** 0.8, rel=1e-9)
    # friction uses the bulk state
    assert station.reynolds == pytest.approx(g * diameter / (0.15 / 300.0), rel=1e-9)


def test_the_fin_against_its_differential_equation():
    """k b theta'' = 2 h theta, theta(0) = 1, theta'(d) = 0, by finite differences."""
    h, d, n = 4.0e4, 4.0e-3, 2000
    step = d / n
    main = np.full(n + 1, -2.0 - 2.0 * h / (300.0 * 1.0e-3) * step ** 2)
    matrix = np.diag(main) + np.diag(np.ones(n), 1) + np.diag(np.ones(n), -1)
    matrix[0, :2], matrix[n, n - 1] = (1.0, 0.0), 2.0
    right = np.zeros(n + 1)
    right[0] = 1.0
    theta = np.linalg.solve(matrix, right)
    mean = step * (theta.sum() - 0.5 * (theta[0] + theta[-1])) / d
    assert fin_efficiency(h, d, WALL) == pytest.approx(mean, rel=1e-6)
    assert fin_efficiency(1.0e-3, d, WALL) == pytest.approx(1.0, abs=1e-6)


def test_the_gas_side_factor_multiplies_the_flux():
    cell = ChannelCell(0.0, 1.0, FlowBranch.SUBSONIC, 0.0, 240, 2.0e-3)
    for factor in (0.45, 1.08):
        station, = march((ChannelPass(240, (cell,)),), gas_side_factor=factor).stations
        assert station.heat_flux == pytest.approx(
            factor * heat_flux(1.0, GAS, THROAT, station.gas_wall), rel=1e-6)


# =============================================================================
# along the channel
# =============================================================================

def test_friction_alone_is_darcy_weisbach():
    """Constant density and almost no heat: what is lost is f L/D rho u^2/2."""
    result = march((pipe(20, 0.4),), gas_side_factor=1.0e-9)
    s = result.stations[0]
    diameter = 2.0 * s.width * 2.0e-3 / (s.width + 2.0e-3)
    f = colebrook(s.reynolds, 1.0e-5 / diameter)
    assert result.pressure_loss == pytest.approx(
        f * 0.4 / diameter * 0.5 * 800.0 * s.velocity ** 2, rel=1e-6)
    # the static pressure starts below the manifold by the velocity head
    assert s.area == 0.0
    assert 1.5e7 - s.pressure == pytest.approx(0.5 * 800.0 * s.velocity ** 2, rel=1e-6)
    # a pass that stops in the middle of a cell still pays for that cell's second half
    bare = march((ChannelPass(240, pipe(20, 0.4).cells[1:-1]),), gas_side_factor=1.0e-9)
    assert bare.stations[-1].area > 0.0
    assert bare.pressure_loss == pytest.approx(result.pressure_loss, rel=1e-6)


@pytest.mark.parametrize("equation", CoolantEquation)
def test_against_an_independent_integration(equation):
    """An ideal gas in a heated pipe: dp/ds and dh0/ds by a fourth-order scheme."""
    gas, length, ratio = IdealGas(), 0.4, 3.0
    flow = dict(coolant_flow=3.0, inlet_temperature=150.0, inlet_pressure=1.2e7)
    result = march((pipe(40, length),), coolant=gas, equation=equation, **flow)
    radius = 0.1 * math.sqrt(ratio)
    w = channel_width(radius, 240, WALL)
    d, pitch = 2.0e-3, 2.0 * math.pi * radius / 240
    diameter, g = 2.0 * w * d / (w + d), 3.0 / 240 / (w * d)
    from rocketforge.physics.compressible import PerfectGas
    from rocketforge.physics.compressible.isentropic import mach_from_area_ratio
    mach = float(mach_from_area_ratio(ratio, PerfectGas(1.2), FlowBranch.SUBSONIC).value)
    re = g * diameter / gas.MU
    f = colebrook(re, 1.0e-5 / diameter)
    h = 0.023 * gas.K / diameter * (gas.CP * gas.MU / gas.K) ** 0.4 * re ** 0.8

    def resistance(wall_to_bulk: float, s: float) -> tuple[float, float]:
        """Coolant side and metal, m^2 K/W; TN D-4332's factor for hydrogen's equation."""
        side = h
        if equation is CoolantEquation.HEATED_TUBE:
            side *= wall_to_bulk ** (1.59 / max(s / diameter, 3.4) - 0.57)
        md = math.sqrt(2.0 * side / 0.3) * d
        return pitch / (side * (w + 2.0 * d * math.tanh(md) / md)), 0.8e-3 / 300.0

    def static(total: float, p: float) -> tuple[float, float]:
        """T and u of an ideal gas with this stagnation enthalpy: a quadratic in T."""
        a = 0.5 * (g * gas.R / p) ** 2
        t = (-gas.CP + math.sqrt(gas.CP ** 2 + 4.0 * a * total)) / (2.0 * a)
        return t, g * gas.R * t / p

    def flux(t: float, s: float) -> float:
        """Bisection on the coolant-side wall."""
        low, high = t, 3400.0
        for _ in range(80):
            middle = 0.5 * (low + high)
            side, metal = resistance(middle / t, s)
            taken = (middle - t) / side
            low, high = ((middle, high) if heat_flux(mach, GAS, THROAT, middle + taken * metal) > taken
                         else (low, middle))
        return (low - t) / resistance(low / t, s)[0]

    def slopes(y, s):
        total, p = y
        t, u = static(total, p)
        rise = flux(t, s) * pitch / (g * w * d)
        # dp = -G du - friction, with u = G R T/p and cp dT + u du = dh0
        friction = f * g * u / (2.0 * diameter)
        matrix = np.array([[1.0, g, 0.0], [u / p, 1.0, -u / t], [0.0, u, gas.CP]])
        dp, _du, _dt = np.linalg.solve(matrix, [-friction, 0.0, rise])
        return np.array([rise, dp])

    # from rest in the manifold to the first station, at constant total enthalpy
    total, p = gas.CP * 150.0, 1.2e7
    for _ in range(60):
        t, u = static(total, p)
        p = 1.2e7 - 0.5 * g * u
    y, n = np.array([total, p]), 400
    step = length / n
    for i in range(n):
        s = i * step
        k1 = slopes(y, s)
        k2 = slopes(y + 0.5 * step * k1, s + 0.5 * step)
        k3 = slopes(y + 0.5 * step * k2, s + 0.5 * step)
        k4 = slopes(y + step * k3, s + step)
        y = y + step / 6.0 * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
    t, u = static(*y)
    assert result.heat == pytest.approx(3.0 * (y[0] - total), rel=2e-4)
    assert result.pressure_loss == pytest.approx(1.2e7 - y[1] - 0.5 * g * u, rel=2e-4)
    assert result.stations[-1].coolant_temperature == pytest.approx(t, rel=2e-4)
    assert t > 200.0                                       # it did heat, and it did speed up
    assert u > 1.2 * result.stations[0].velocity


def test_hydrogens_equation_by_hand():
    """TN D-4332 p. 12, Eq. (20): Re = 60 000, Pr = 0.7; 0.023 x 6645.4 x 0.86704 = 132.52 before the ratio."""
    bulk = CoolantState(20.0, 0.0, 14000.0, 8.0e-6, 0.16)
    plain = 0.16 / 0.002 * 0.023 * math.exp(0.8 * math.log(60000.0) + 0.4 * math.log(0.7))
    assert plain == pytest.approx(132.52 * 80.0, rel=1e-4)
    for lengths, exponent in ((0.5, 0.57 - 1.59 / 3.4), (3.4, 0.57 - 1.59 / 3.4), (10.0, 0.411), (50.0, 0.5382),
                              (200.0, 0.56205)):
        got = heated_tube_coefficient(bulk, 240.0, 0.002, 5.0, lengths)
        assert got == pytest.approx(plain / 5.0 ** exponent, rel=1e-12)
        assert heated_tube_coefficient(bulk, 240.0, 0.002, 1.0, lengths) == pytest.approx(plain, rel=1e-12)
        assert colburn_coefficient(bulk, 240.0, 0.002) == pytest.approx(plain, rel=1e-12)


def test_the_distance_from_the_inlet_is_summed_over_the_passes():
    """Every station's own coefficient, from its own numbers: ``x/D`` goes on through the turn."""
    result = march(lay(ChannelRoute.TWO_PASS, depths=WIDE), equation=CoolantEquation.HEATED_TUBE)
    passes = lay(ChannelRoute.TWO_PASS, depths=WIDE)
    cells = [(p.channels, c) for p in passes for c in p.cells]
    assert len(cells) == len(result.stations) and result.stations[-1].passage == 2
    lengths = 0.0
    for (_n, cell), s in zip(cells, result.stations):
        diameter = 2.0 * s.width * cell.depth / (s.width + cell.depth)
        pitch = 2.0 * math.pi * 0.1 * math.sqrt(cell.area_ratio) / cell.channels_around
        length = cell.area / cell.channels_around / pitch
        middle = lengths + 0.5 * length / diameter
        assert s.coefficient == pytest.approx(heated_tube_coefficient(
            WATERY.state(300.0, 1.0e7), s.density * s.velocity, diameter,
            s.coolant_wall / s.coolant_temperature, middle), rel=1e-6)
        lengths += length / diameter
    assert lengths > 200.0


def test_which_coolant_has_which_equation():
    assert {coolant_equation(name) for name in ("LH2", "LCH4")} == {CoolantEquation.HEATED_TUBE}
    assert {coolant_equation(name) for name in ("RP-1", "LOX")} == {CoolantEquation.FILM}
    film = march()
    assert march(equation=CoolantEquation.FILM) == film
    hydrogen = march(equation=CoolantEquation.HEATED_TUBE)
    assert max(s.gas_wall for s in hydrogen.stations) != max(s.gas_wall for s in film.stations)


def test_a_boiling_wall_is_refused_with_either_equation():
    pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.application.analysis.fluid_property_provider import property_provider
    with pytest.raises(ChannelError, match="would boil"):
        march(coolant=FluidCoolant(property_provider(), coolant_fluid("LH2")), inlet_temperature=22.0,
              inlet_pressure=1.0e6, coolant_flow=1.0, equation=CoolantEquation.HEATED_TUBE)


def test_a_liquid_above_its_critical_pressure_does_not_boil():
    """Methane at 120 K, critical pressure 46 bar; the fluid model ends at 625 K."""
    pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.application.analysis.fluid_property_provider import property_provider
    from rocketforge.engineering.heat_transfer.channel import _boils
    methane = FluidCoolant(property_provider(), coolant_fluid("LCH4"))
    assert methane.state(645.0, 2.5e7) is None
    for wall in (180.0, 300.0, 645.0):
        assert not _boils(methane, 120.0, wall, 2.5e7)
        assert not _boils(methane, 120.0, wall, 4.7e6)
    assert not _boils(methane, 120.0, 180.0, 4.0e6)             # the liquid boils at 186 K there
    assert _boils(methane, 120.0, 200.0, 4.0e6) and _boils(methane, 120.0, 645.0, 4.0e6)


def test_energy_and_area_close():
    for route, more in ((ChannelRoute.FROM_NOZZLE, {}), (ChannelRoute.FROM_INJECTOR, {}),
                        (ChannelRoute.PASS_AND_A_HALF, dict(inlet_area_ratio=3.0)),
                        (ChannelRoute.TWO_PASS, {})):
        result = march(lay(route, depths=WIDE, **more))
        assert 30.0 * result.enthalpy_rise == pytest.approx(result.heat, rel=1e-12)
        contour = (sum(a for _r, a in BEHIND.stations(6.0)) + sum(a for _r, a in AHEAD.stations())
                   + AHEAD.cylinder_area)
        assert result.area == pytest.approx(contour, rel=1e-9)
        assert result.pressure_loss > 0.0


def test_a_perfect_coolant_gives_liq9_s_heat():
    """No resistance behind the gas side, no temperature rise: the wall is at the coolant."""
    coolant = ConstantCoolant(density=800.0, cp=1.0e12, viscosity=5.0e-4, conductivity=1.0e9)
    wall = replace(WALL, thickness=1.0e-9, conductivity=1.0e9)
    result = march(wall=wall, coolant=coolant)
    flux = contour_heat(GAS, THROAT, 300.0, converging=AHEAD.stations(),
                        contraction_ratio=3.0, cylinder_area=AHEAD.cylinder_area,
                        diverging=BEHIND.stations(6.0))
    assert result.heat == pytest.approx(flux.total, rel=1e-5)


def test_fewer_stations_are_enough():
    coarse, fine = march(), march(lay(nodes=48))
    assert coarse.heat == pytest.approx(fine.heat, rel=1e-3)
    assert coarse.pressure_loss == pytest.approx(fine.pressure_loss, rel=5e-3)
    assert max(s.gas_wall for s in coarse.stations) == pytest.approx(
        max(s.gas_wall for s in fine.stations), rel=1e-3)


def test_which_way_each_dimension_acts():
    def hottest(result):
        return max(s.gas_wall for s in result.stations)

    base = march()
    thick = march(wall=replace(WALL, thickness=1.6e-3))
    deep = march(lay(depths=ChannelDepths(6.0e-3, 4.0e-3, 10.0e-3)))
    slow = march(coolant_flow=20.0)
    rough = march(wall=replace(WALL, roughness=3.0e-5))
    poor = march(wall=replace(WALL, conductivity=25.0))
    assert hottest(thick) > hottest(base) and thick.heat < base.heat
    assert hottest(deep) > hottest(base) and deep.pressure_loss < base.pressure_loss
    assert hottest(slow) > hottest(base) and slow.pressure_loss < base.pressure_loss
    assert rough.pressure_loss > base.pressure_loss
    # no credit for a rough wall's better heat transfer: only the pressure changed
    assert rough.heat == pytest.approx(base.heat, rel=1e-3)
    assert hottest(poor) > hottest(base)
    assert max(s.gas_wall - s.coolant_wall for s in base.stations) > 0.0


# =============================================================================
# the routes
# =============================================================================

def test_one_pass_runs_one_way_and_the_other():
    back, = lay()
    out, = lay(ChannelRoute.FROM_INJECTOR)
    assert out.cells == tuple(reversed(back.cells))
    xs = [c.x for c in back.cells]
    assert xs == sorted(xs, reverse=True)
    assert (back.cells[0].x, back.cells[0].area) == (BEHIND.position(6.0), 0.0)
    assert (back.cells[-1].x, back.cells[-1].area) == (-AHEAD.length, 0.0)
    assert back.cells[0].branch is FlowBranch.SUPERSONIC
    assert back.cells[-1].branch is FlowBranch.SUBSONIC
    assert {c.channels_around for c in back.cells} == {240}


def test_one_and_a_half_passes_double_the_channels_behind_the_inlet():
    first, second = lay(ChannelRoute.PASS_AND_A_HALF, inlet_area_ratio=3.0)
    assert first.channels == second.channels == 240
    assert [c.x for c in first.cells] == sorted(c.x for c in first.cells)       # outwards
    assert (first.cells[0].area_ratio, first.cells[-1].area_ratio) == (3.0, 6.0)
    assert min(c.area_ratio for c in first.cells) == 3.0
    for cell in (*first.cells, *second.cells):
        behind = cell.branch is FlowBranch.SUPERSONIC and cell.area_ratio >= 3.0
        assert cell.channels_around == (480 if behind else 240)
    assert [c.x for c in second.cells] == sorted((c.x for c in second.cells), reverse=True)


def test_two_passes_share_the_channels():
    out, back = lay(ChannelRoute.TWO_PASS, depths=WIDE)
    assert out.channels == back.channels == 120
    assert out.cells == tuple(reversed(back.cells))
    result = march((out, back))
    throat = [s for s in result.stations if s.area == 0.0 and s.area_ratio == 1.0]
    assert [s.passage for s in throat] == [1, 2]
    assert throat[1].coolant_temperature > throat[0].coolant_temperature
    # half the channels carry the whole flow: twice the velocity of a single pass
    single = [s for s in march(lay(depths=WIDE)).stations if s.area == 0.0 and s.area_ratio == 1.0][0]
    assert throat[0].velocity == pytest.approx(2.0 * single.velocity, rel=1e-9)


def test_the_depth_is_linear_in_the_wall_radius():
    back, = lay()
    for cell in back.cells:
        r = math.sqrt(cell.area_ratio)
        if cell.branch is FlowBranch.SUBSONIC:
            expected = 2.0e-3 + 1.0e-3 * (r - 1.0) / (math.sqrt(3.0) - 1.0)
        else:
            expected = 2.0e-3 + 3.0e-3 * (r - 1.0) / (math.sqrt(6.0) - 1.0)
        assert cell.depth == pytest.approx(expected, rel=1e-12)


def test_a_wall_cooled_to_the_throat_needs_no_nozzle():
    passage, = channel_passes(AHEAD, None, route=ChannelRoute.FROM_NOZZLE, channels=240,
                              depths=ChannelDepths(3.0e-3, 2.0e-3), cooled_area_ratio=1.0)
    assert {c.branch for c in passage.cells} == {FlowBranch.SUBSONIC}
    with pytest.raises(ValueError, match="needs that wall"):
        channel_passes(AHEAD, None, route=ChannelRoute.FROM_NOZZLE, channels=240,
                       depths=ChannelDepths(3.0e-3, 2.0e-3), cooled_area_ratio=2.0)


def test_route_refusals():
    with pytest.raises(ChannelError, match="even number"):
        lay(ChannelRoute.TWO_PASS, channels=241)
    for inlet in (None, 1.0, 6.0, 9.0):
        with pytest.raises(ChannelError, match="one and a half passes enter"):
            lay(ChannelRoute.PASS_AND_A_HALF, inlet_area_ratio=inlet)
    with pytest.raises(ValueError, match="channel count"):
        lay(channels=0)


# =============================================================================
# what the model refuses
# =============================================================================

def test_no_room_for_the_channels():
    with pytest.raises(ChannelError, match="no room for 900 channels at A/At 1"):
        march(lay(channels=900))


def test_laminar_and_rough_channels():
    with pytest.raises(ChannelError, match="Reynolds number"):
        march(coolant=replace(WATERY, viscosity=0.5))
    with pytest.raises(ChannelError, match="roughness is"):
        march(wall=replace(WALL, roughness=2.0e-4))


def test_the_pressure_runs_out():
    with pytest.raises(ChannelError, match="takes the whole coolant pressure"):
        march(lay(depths=ChannelDepths(4.0e-4, 3.0e-4, 4.0e-4)))


def test_a_gas_that_would_choke():
    with pytest.raises(ChannelError, match="speed of sound|whole coolant pressure"):
        march((pipe(20, 0.4),), coolant=IdealGas(), coolant_flow=3.0, inlet_temperature=150.0,
              inlet_pressure=1.0e6)


def test_a_coolant_that_boils_on_its_wall():
    class Boiling:
        """Liquid below 400 K, vapour above, nothing beyond 900 K."""

        def state(self, t, p):
            if t > 900.0:
                return None
            phase = FluidPhase.LIQUID if t < 400.0 else FluidPhase.GAS
            return CoolantState(800.0, 2500.0 * t, 2500.0, 5.0e-4, 0.12, phase)

    with pytest.raises(ChannelError, match="would boil on its wall"):
        march(coolant=Boiling())


def test_a_wall_beyond_the_fluid_model():
    class Short:
        def state(self, t, p):
            if t > 330.0:
                return None
            return CoolantState(800.0, 2500.0 * t, 2500.0, 5.0e-4, 0.12, FluidPhase.SUPERCRITICAL)

    with pytest.raises(ChannelError, match="beyond the range of the fluid model"):
        march(coolant=Short())
    with pytest.raises(ChannelError, match="at the inlet"):
        march(coolant=Short(), inlet_temperature=331.0)


def test_a_two_phase_coolant_is_refused():
    class Jump:
        """The enthalpy jumps at 350 K: no single-phase state between."""

        def state(self, t, p):
            h = 2500.0 * t + (4.0e5 if t > 305.0 else 0.0)
            return CoolantState(800.0, h, 2500.0, 5.0e-4, 0.12, FluidPhase.SUPERCRITICAL)

    with pytest.raises(ChannelError, match="two-phase region"):
        march(coolant=Jump(), coolant_flow=12.0)


def test_a_coolant_hotter_than_the_gas():
    with pytest.raises(ChannelError, match="not below the adiabatic wall"):
        march(inlet_temperature=3600.0)


@pytest.mark.parametrize("name", ["rib", "thickness", "conductivity"])
def test_numbers_out_of_domain(name):
    for bad in (0.0, -1.0, math.nan, math.inf):
        with pytest.raises(ValueError):
            replace(WALL, **{name: bad})
        with pytest.raises(ValueError):
            march(coolant_flow=bad)
        with pytest.raises(ValueError):
            march(gas_side_factor=bad)
        with pytest.raises(ValueError):
            replace(WATERY, density=bad)
        with pytest.raises(ValueError):
            ChannelDepths(3.0e-3, bad, 1.0e-3)
    with pytest.raises(ValueError):
        replace(WALL, roughness=-1.0e-6)
    with pytest.raises(ValueError, match="at least one pass"):
        march_channel(GAS, THROAT, (), WALL, WATERY, **FLOW)
    assert replace(WALL, roughness=0.0).roughness == 0.0


# =============================================================================
# the fluid model
# =============================================================================

def test_the_speed_of_sound_of_an_ideal_gas():
    gas = IdealGas()
    gamma = gas.CP / (gas.CP - gas.R)
    assert sound_speed(gas, 300.0, 1.0e7) == pytest.approx(math.sqrt(gamma * gas.R * 300.0), rel=1e-5)
    assert sound_speed(WATERY, 300.0, 1.0e7) is None       # an incompressible coolant has none


def test_parahydrogen_from_the_provider():
    coolprop = pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.application.analysis.fluid_property_provider import property_provider
    hydrogen = FluidCoolant(property_provider(), coolant_fluid("LH2"))
    state = hydrogen.state(200.0, 1.0e7)
    direct = [coolprop.PropsSI(key, "T", 200.0, "P", 1.0e7, "ParaHydrogen")
              for key in ("D", "H", "C", "V", "L", "A")]
    assert (state.density, state.cp, state.viscosity, state.conductivity) == pytest.approx(
        (direct[0], direct[2], direct[3], direct[4]), rel=1e-9)
    assert sound_speed(hydrogen, 200.0, 1.0e7) == pytest.approx(direct[5], rel=1e-3)
    assert hydrogen.state(5.0, 1.0e7) is None
    result = march(coolant=hydrogen, coolant_flow=5.0, inlet_temperature=40.0)
    assert 5.0 * result.enthalpy_rise == pytest.approx(result.heat, rel=1e-12)
    assert result.stations[-1].coolant_temperature > 100.0


def test_liquid_methane_below_its_critical_pressure_is_refused():
    pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.application.analysis.fluid_property_provider import property_provider
    methane = FluidCoolant(property_provider(), coolant_fluid("LCH4"))
    with pytest.raises(ChannelError, match="would boil"):
        march(coolant=methane, inlet_temperature=115.0, inlet_pressure=4.0e6)
