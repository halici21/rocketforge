"""V4: what the grid and the searches may not decide (``V4_NUMERICS.md``).

The references are CoolProp's entropy, which the program does not use, and a plain scan of the heat balance.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from rocketforge.engineering.heat_transfer import (
    HotGas,
    Throat,
    adiabatic_wall_temperature,
    coolant_fluid,
    heat_transfer_coefficient,
)
from rocketforge.engineering.heat_transfer.channel import (
    ChannelCell,
    ChannelPass,
    ChannelWall,
    FluidCoolant,
    channel_width,
    colburn_coefficient,
    fin_efficiency,
    march_channel,
)
from rocketforge.engineering.power_cycle.expansion import ExpansionError, fluid_expansion
from rocketforge.physics.compressible import FlowBranch

BAR = 1.0e5


@pytest.fixture()
def coolprop():
    pytest.importorskip("CoolProp.CoolProp")
    from CoolProp.CoolProp import PropsSI

    from rocketforge.providers.fluid_properties import coolprop_provider
    return coolprop_provider(), PropsSI


@pytest.mark.parametrize("propellant, name, hot", [("LH2", "ParaHydrogen", 1.13), ("LH2", "ParaHydrogen", 1.2),
                                                   ("LCH4", "Methane", 1.13)])
@pytest.mark.parametrize("end", [0.999, 1.0, 1.005, 1.02])
def test_an_expansion_to_the_critical_pressure_is_found(coolprop, propellant, name, hot, end):
    """Dry all the way, and refused as two-phase before: cp peaks there and the search went to and fro."""
    provider, prop = coolprop
    t, p = hot * prop("Tcrit", name), 2.0 * prop("pcrit", name)
    out = end * prop("pcrit", name)
    found = fluid_expansion(provider, coolant_fluid(propellant), inlet_temperature=t, inlet_pressure=p,
                            exit_pressure=out, efficiency=1.0)
    entropy = prop("S", "T", t, "P", p, name)
    # cp is so high that the temperature's last digits hold much entropy
    assert prop("S", "T", found.exit_temperature, "P", out, name) == pytest.approx(entropy, rel=1e-5)
    assert found.specific_work == pytest.approx(
        prop("H", "T", t, "P", p, name) - prop("H", "T", found.exit_temperature, "P", out, name), rel=1e-5)


def test_an_expansion_into_the_dome_is_still_refused(coolprop):
    provider, prop = coolprop
    with pytest.raises(ExpansionError, match="crosses the two-phase region"):
        fluid_expansion(provider, coolant_fluid("LCH4"), inlet_temperature=1.02 * prop("Tcrit", "Methane"),
                        inlet_pressure=1.2 * prop("pcrit", "Methane"),
                        exit_pressure=0.6 * prop("pcrit", "Methane"), efficiency=1.0)


GAS = HotGas(2.0e6, 3500.0, 1800.0, 1.2, 1.1e-4, 2400.0, 0.67)
THROAT = Throat(0.2, 0.095)
WALL = ChannelWall(1.0e-3, 0.8e-3, 320.0, 2.0e-6)
DEPTH, AROUND = 2.5e-3, 200


def balances(coolant, flow, temperature, pressure):
    """Every coolant-side wall where the gas gives what the film takes: signs on a 0.25 K scan."""
    width = channel_width(0.1, AROUND, WALL)
    diameter, flux = 2.0 * width * DEPTH / (width + DEPTH), flow / AROUND / (width * DEPTH)
    pitch = 2.0 * math.pi * 0.1 / AROUND
    walls = np.arange(temperature + 1.0, 700.0, 0.25)

    def excess(wall):
        film = coolant.state(0.5 * (temperature + wall), pressure)
        h = colburn_coefficient(film, flux, diameter)
        taken = h * (wall - temperature) * (width + 2.0 * DEPTH * fin_efficiency(h, DEPTH, WALL)) / pitch
        gas_wall = wall + taken * WALL.thickness / WALL.conductivity
        return (heat_transfer_coefficient(1.0, GAS, THROAT, gas_wall)
                * (adiabatic_wall_temperature(1.0, GAS) - gas_wall) - taken)

    signs = np.sign([excess(w) for w in walls])
    return [float(w) for w, a, b in zip(walls[1:], signs, signs[1:]) if a != b]


def throat_station(coolant, flow, temperature, pressure):
    cell = ChannelCell(0.0, 1.0, FlowBranch.SUBSONIC, 0.0, AROUND, DEPTH)
    result = march_channel(GAS, THROAT, (ChannelPass(AROUND, (cell,)),), WALL, coolant, coolant_flow=flow,
                           inlet_temperature=temperature, inlet_pressure=pressure)
    return result.stations[0]


def test_of_two_walls_the_hotter_is_given_wherever_the_search_starts(coolprop):
    """Oxygen near its critical pressure: a hotter film takes less heat."""
    coolant, seen, named = FluidCoolant(coolprop[0], coolant_fluid("LOX")), set(), 0
    for flow, inlet in ((20.0, 110.0), (47.0, 110.0), (53.0, 110.0), (59.0, 110.0), (62.0, 110.0),
                        (55.0, 90.0)):        # the cold wall is 20 K from the next balance
        s = throat_station(coolant, flow, inlet, 7.0e6)
        walls = balances(coolant, flow, s.coolant_temperature, s.pressure)
        seen.add(len(walls))
        assert s.coolant_wall == pytest.approx(walls[-1], abs=0.3), flow
        if s.other_wall is not None:
            named += 1
            assert len(walls) == 3 and s.other_wall < s.gas_wall
    assert seen == {1, 3} and named >= 2
