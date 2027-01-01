"""V4: a row shows no more digits than its grid carries (``V4_NUMERICS.md``)."""

from __future__ import annotations

from dataclasses import replace

import pytest

import test_engine_contour as contour_tests  # noqa: E402  (same directory)
from test_engine_contour import engine  # noqa: E402,F401

from rocketforge.application.analysis import engine_channel_service as channel_service
from rocketforge.application.analysis import engine_contour_service as contour_service
from rocketforge.application.analysis import engine_package_service as packages
from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.engine.concept import ConceptRow, RowState
from rocketforge.engineering.heat_transfer import (
    ChannelDepths,
    ChannelRoute,
    ChannelWall,
    FluidCoolant,
    HotGas,
    Throat,
    channel_passes,
    coolant_equation,
    coolant_fluid,
    march_channel,
)
from rocketforge.engineering.nozzle_contour import bell_wall, converging_wall

DEG, BAR = contour_tests.DEG, 1.0e5
WALL_PRESSURES = ("lowest_wall_pressure", "exit_wall_pressure")


def cone(degrees: float):
    return replace(contour_tests.CONE, nozzle_half_angle=degrees * DEG)


def recorded(c, degrees: float):
    return contour_tests.recorded(
        c, replace(contour_tests.CONTOUR, initial_angle=None, exit_angle=None), envelope=cone(degrees))


def shown(key: str, unit: str, value: float, state=RowState.COMPUTED) -> tuple[str, str]:
    row = ConceptRow(key, key, "channel", state, value=value, text="", unit=unit, source="LIQ-15", branch="",
                     reason="", note="")
    return service.display_value(row), service.display_unit(row)


@pytest.mark.parametrize("key, unit, value, want", [
    ("highest_gas_wall", "K", 751.892, ("752", "K")),
    ("highest_coolant_wall", "K", 1061.32, ("1,061", "K")),
    ("throat_coefficient", "W/(m²·K)", 88442.8, ("88.4", "kW/(m²·K)")),
    ("pressure_loss", "Pa", 5.63455e6, ("56.3", "bar")),
    ("pressure_loss", "Pa", 2.8123e4, ("0.281", "bar")),
    ("lowest_reynolds", "", 875070.0, ("8.8e+05", "")),
    ("exit_wall_pressure", "Pa", 3646.16, ("0.036", "bar")),
    ("lowest_wall_pressure", "Pa", 110156.0, ("1.1", "bar")),
    ("coolant_outlet_pressure", "Pa", 1.43655e7, ("143.7", "bar"))])
def test_the_digits_of_a_marched_row(key, unit, value, want):
    assert shown(key, unit, value) == want


def test_a_stated_outlet_pressure_keeps_its_digits():
    assert shown("coolant_outlet_pressure", "Pa", 1.436789e7, RowState.STATED) == ("143.6789", "bar")


def test_a_hydrogen_channel_agrees_with_three_times_the_nodes():
    """Each shown digit: the shipped grid within one unit of its last place."""
    from rocketforge.application.analysis import fluid_property_provider as fluids
    if not fluids.availability().is_usable:
        pytest.skip("CoolProp is not installed")
    ahead = converging_wall(0.065, 3.1416 * 0.065 ** 2 * 0.9, 3.0, 25.0 * DEG, 1.5)
    behind = bell_wall(0.065, 40.0, 0.8, 0.4, 31.0 * DEG, 8.0 * DEG)

    def march(**more):
        r = march_channel(
            HotGas(33.0 * BAR, 3500.0, 1800.0, 1.2, 1.1e-4, 2400.0, 0.67), Throat(0.13, 0.062),
            channel_passes(ahead, behind, route=ChannelRoute.FROM_INJECTOR, channels=180,
                           depths=ChannelDepths(3.0e-3, 2.5e-3, 5.0e-3), cooled_area_ratio=6.0, **more),
            ChannelWall(1.0e-3, 0.8e-3, 320.0, 2.0e-6),
            FluidCoolant(fluids.property_provider(), coolant_fluid("LH2")), coolant_flow=2.8,
            inlet_temperature=30.0, inlet_pressure=70.0 * BAR, equation=coolant_equation("LH2"))
        return (r.pressure_loss, r.outlet_pressure, max(s.gas_wall for s in r.stations),
                max(s.coolant_wall for s in r.stations), max(s.velocity for s in r.stations))

    shipped, fine = march(), march(nodes=96)
    # a loss of 14.5 bar to 0.1 bar, the outlet to 0.1 bar, walls to 1 K, velocity to 0.1 m/s
    for a, b, digit in zip(shipped, fine, (1.0e4, 1.0e4, 1.0, 1.0, 0.1)):
        assert abs(a - b) <= digit


def test_a_wall_pressure_that_follows_the_grid_is_not_given(engine):
    """19° in this engine: a weak shock meets the wall at the lip. The efficiency does not care."""
    r = recorded(engine, 19.0)
    for key in WALL_PRESSURES:
        row = contour_tests.row(r, key)
        assert row.state is RowState.UNRESOLVED and "a weak shock meets the wall" in row.reason
        assert "on 60 cells" in row.reason and "on 120" in row.reason
    assert 0.95 < contour_tests.value(r, "divergence_efficiency") < 1.0
    absent = dict(packages.build_package(r).absent)
    assert absent["nozzle_wall_pressure.csv"]


def test_a_resolved_one_is(engine):
    r = recorded(engine, 15.0)
    half = {}
    for key in WALL_PRESSURES:
        half[key] = contour_tests.value(r, key)
    assert 0.0 < half["lowest_wall_pressure"] <= half["exit_wall_pressure"]


def test_the_limit_of_the_two_grids():
    limit = contour_service.PRESSURE_AGREEMENT
    assert contour_service._unresolved(1.0e5, 1.0e5 * (1.0 + 0.9 * limit), "here") == ""
    for sign in (1.0, -1.0):
        assert "here" in contour_service._unresolved(1.0e5, 1.0e5 * (1.0 + sign * 1.1 * limit), "here")


def test_the_note_names_a_second_wall():
    from types import SimpleNamespace as Station
    one = Station(gas_wall=500.0, other_wall=None)
    assert channel_service._two_walls([one]) == ""
    note = channel_service._two_walls([one, Station(gas_wall=521.0, other_wall=379.0),
                                       Station(gas_wall=520.0, other_wall=500.0)])
    assert "up to 142 K cooler" in note and "the hotter one is used" in note
