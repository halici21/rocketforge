"""The gas field of the nozzle and its free jet (HW-1) against the balances it must keep."""

from __future__ import annotations

import math

import numpy as np
import pytest

from rocketforge.engineering.nozzle_contour.field import nozzle_field
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio, pressure_ratio

GAS = PerfectGas(1.2)
HALF = math.radians(15.0)


def cone(area_ratio: float):
    slope = math.tan(HALF)
    return (lambda x: 1.0 + slope * x), (lambda _x: slope), (math.sqrt(area_ratio) - 1.0) / slope


@pytest.fixture(scope="module")
def jet():
    radius, slope, length = cone(5.0)
    return nozzle_field(GAS, radius, slope, length, ambient=0.035, jet_length=8.0, cells=30)


def test_the_field_keeps_mass_and_momentum(jet):
    assert jet.stopped == ""
    assert abs(jet.mass_error) < 1e-9
    assert abs(jet.momentum_error) < 1e-5


def test_the_field_follows_the_wall_and_then_the_ambient_pressure(jet):
    radius, _slope, length = cone(5.0)
    assert jet.x[jet.exit_station] == pytest.approx(length)
    inside = slice(0, jet.exit_station + 1)
    assert jet.edge[inside] == pytest.approx([radius(x) for x in jet.x[inside]])
    outer = jet.pressure[jet.exit_station + 20:, -1]
    assert np.median(outer) == pytest.approx(0.035, rel=0.05)


def test_the_gas_is_isentropic_until_a_shock_and_near_the_one_dimensional_exit(jet):
    i = jet.exit_station
    assert jet.pressure[i, 0] == pytest.approx(pressure_ratio(jet.mach[i, 0], GAS), rel=0.02)
    one_dimensional = mach_from_area_ratio(5.0, GAS, FlowBranch.SUPERSONIC).value
    assert np.mean(jet.mach[i]) == pytest.approx(one_dimensional, rel=0.05)
    assert jet.speed ** 2 == pytest.approx(jet.mach ** 2 * jet.temperature, rel=1e-9)


def test_twice_the_cells_move_the_first_shock_by_less_than_two_percent(jet):
    radius, slope, length = cone(5.0)
    fine = nozzle_field(GAS, radius, slope, length, ambient=0.035, jet_length=8.0, cells=60)
    places = [f.x[f.shock_station()] for f in (jet, fine)]
    assert places[0] == pytest.approx(places[1], rel=0.02)


def test_a_nozzle_without_an_ambient_has_no_jet():
    radius, slope, length = cone(3.0)
    field = nozzle_field(GAS, radius, slope, length, ambient=None, jet_length=5.0, cells=20)
    assert len(field.x) == field.exit_station + 1 and field.momentum_error == 0.0


def test_a_strongly_overexpanded_jet_stops_and_says_why():
    radius, slope, length = cone(40.0)
    field = nozzle_field(GAS, radius, slope, length, ambient=0.01, jet_length=20.0, cells=30)
    assert field.stopped
    assert field.x[-1] < length + 20.0
    assert np.all(field.mach >= 1.0)
