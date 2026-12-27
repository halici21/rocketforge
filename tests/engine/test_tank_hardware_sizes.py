"""HW-3 sizing on hand-made duties: every size against its own rule, and the gas against SYS-4."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from rocketforge.engine.hardware import HardwareError
from rocketforge.engine.tank_hardware import (
    BOTTLE_FIELDS,
    TANK_HARDWARE_FIELDS,
    GasDuty,
    TankDuty,
    TankHardwareInputs,
    size_tank_hardware,
)
from rocketforge.engineering.propulsion_system.pressurization import blowdown, regulated_stored_gas
from rocketforge.engineering.propulsion_system.tank_geometry import dome_volume

GIVEN = TankHardwareInputs(
    overpressure=1.1, acceleration=30.0, safety_factor=1.5, strength=240e6, weld_efficiency=0.9, modulus=69e9,
    poisson=0.33, density=2700.0, least_wall=0.5e-3, bottle_factor=2.0, bottle_strength=800e6, bottle_density=4430.0,
    liquid_velocity=4.0, gas_velocity=30.0)
OUT = 0.25                                                       # m^3 expelled
SUPPLY = regulated_stored_gas(20e5, OUT, 250.0, 300e5, 290.0, 40e5, 2077.1, 1.3).value
BOTTLED = GasDuty("helium", 2077.1, 1.3, 20e5, 250.0, SUPPLY.bottle_volume, 300e5, 290.0, 40e5)
STORED = GasDuty("nitrogen", 296.8, 1.2, 30e5, 290.0)


def duty(key="oxidiser", *, radius=0.3, end=0.2, barrel=0.8, gas=BOTTLED, sphere=False) -> TankDuty:
    volume = math.pi * radius ** 2 * barrel + 2.0 * dome_volume(radius, end / radius)
    return TankDuty(key, "X", 1100.0, radius, barrel, end, volume, 0.95 * volume, min(OUT, 0.9 * volume), 5.0, gas, sphere)


@pytest.fixture(scope="module")
def sized():
    return size_tank_hardware((duty(), duty("fuel", gas=STORED)), GIVEN)


def test_a_made_size_is_the_next_step_above_what_is_needed(sized):
    for s in sized.sizes:
        step, least = (0.5e-3, 0.5e-3) if "bore" in s.label else (0.1e-3, GIVEN.least_wall)
        floor = max(s.needed, least)
        assert floor * (1 - 1e-9) <= s.made < floor + step * (1 + 1e-9), s.label
        assert s.rule


def test_the_walls_by_hand(sized):
    ox = sized.tanks[0]
    allowed = 240e6 * 0.9 / 1.5
    lowest = 1.1 * 20e5 + 1100.0 * 30.0 * ox.duty.level(0.0)
    assert ox.lowest_pressure == pytest.approx(lowest)
    need = {(s.part, s.label): s.needed for s in sized.sizes}
    assert need["oxidiser.barrel", "Barrel"] == pytest.approx(lowest * 0.3 / allowed)
    assert need["oxidiser.lower", "Ends"] == pytest.approx(0.84 * lowest * 0.3 / allowed)      # a/b = 1.5
    assert need["oxidiser.outlet", "Outlet, bore"] == pytest.approx(math.sqrt(4 * 5.0 / (math.pi * 1100 * 4.0)))
    # the gas takes the liquid's place: the same volume flow at the gas's velocity
    assert need["oxidiser.gas", "Gas line behind the regulator, bore"] == pytest.approx(
        math.sqrt(4 * 5.0 / 1100 / (math.pi * 30.0)))


def test_no_wall_is_used_beyond_what_is_allowed(sized):
    for tank in sized.tanks:
        z = np.linspace(0.0, tank.duty.height, 400)
        used = sized.used(tank, 0.0, z)
        assert 0.5 < used.max() <= 1.0
        assert np.all(sized.used(tank, 1.0, z) <= used + 1e-12)          # the column shrinks, the pressure does not grow
    assert 0.9 < sized.bottle_used(sized.tanks[0], 0.0) <= 1.0
    assert sized.bottle_used(sized.tanks[0], 1.0) < 0.2


def test_the_bottle_ends_where_sys4_says():
    state = duty().gas_state(1.0)
    assert duty().expelled == OUT
    assert state["bottle"] == pytest.approx(40e5, rel=1e-9)
    assert state["bottle_gas"] == pytest.approx(SUPPLY.bottle_final_temperature, rel=1e-9)
    assert state["left"] == pytest.approx(SUPPLY.residual_mass, rel=1e-9)
    assert duty().gas_state(0.0)["bottle"] == 300e5


def test_a_bottle_that_fills_the_ullage_has_given_some_gas_at_the_start():
    d = duty()
    whole = regulated_stored_gas(20e5, OUT + d.volume - d.liquid, 250.0, 300e5, 290.0, 40e5, 2077.1, 1.3).value
    d = replace(d, gas=replace(BOTTLED, volume=whole.bottle_volume, fills_ullage=True))
    assert d.gas_state(0.0)["bottle"] < 300e5
    assert d.gas_state(1.0)["bottle"] == pytest.approx(40e5, rel=1e-9)


@pytest.mark.parametrize("share", [0.0, 0.5, 1.0])
def test_a_blowdown_follows_sys4(share):
    d = duty(gas=STORED)
    run = blowdown(30e5, 290.0, d.volume - d.liquid, d.expelled, 296.8, 1.2).value
    want = next(s for s in run.evolution if s.expelled_fraction == share)
    assert d.gas_state(share)["tank"] == pytest.approx(want.pressure, rel=1e-12)
    assert d.gas_state(share)["gas"] == pytest.approx(want.temperature, rel=1e-12)


def test_the_shell_weighs_its_metal(sized):
    """Against the volume that an equally thick wall sweeps about the axis."""
    t = sized.tanks[0]
    a, h, e = t.duty.radius, t.duty.end, t.end_wall
    s = (np.arange(4000) + 0.5) / 4000 * math.pi / 2             # along the middle of an end's wall
    n = np.stack([h * np.cos(s), a * np.sin(s)]) / np.hypot(h * np.cos(s), a * np.sin(s))
    r, z = a * np.cos(s) + 0.5 * e * n[0], h * np.sin(s) + 0.5 * e * n[1]
    metal = 2.0 * 2.0 * math.pi * e * float(np.sum(r * np.hypot(np.gradient(r), np.gradient(z))))
    metal += math.pi * ((a + t.wall) ** 2 - a ** 2) * t.duty.barrel
    assert t.shell_mass == pytest.approx(2700.0 * metal, rel=1e-4)
    assert t.dry_mass == pytest.approx(t.shell_mass + t.bottle.mass)


def test_a_sphere_has_one_wall_at_half_the_barrels_stress():
    ball = duty(end=0.3, barrel=0.0, sphere=True)
    sized = size_tank_hardware((ball, duty("fuel")), GIVEN)
    shell = next(s for s in sized.sizes if s.label == "Shell")
    assert shell.needed == pytest.approx(sized.tanks[0].lowest_pressure * 0.3 / (2 * sized.allowed))
    assert sized.tanks[0].wall == sized.tanks[0].end_wall
    assert not any(s.part == "oxidiser.barrel" for s in sized.sizes)


def test_a_thin_tank_is_said_to_be_crushed_by_a_vacuum(sized):
    low = replace(BOTTLED, pressure=2e5)
    thin = size_tank_hardware((duty(gas=low), duty("fuel", gas=low)), GIVEN)
    assert any("never draw a vacuum" in note for note in thin.notes)
    thick = size_tank_hardware((duty(), duty("fuel")), replace(GIVEN, least_wall=6e-3))
    assert thick.notes == ()


def test_nothing_has_a_default():
    pair = (duty(), duty("fuel"))
    with pytest.raises(HardwareError, match="Not stated"):
        size_tank_hardware(pair, TankHardwareInputs())
    for key, name, *_rest in TANK_HARDWARE_FIELDS:
        with pytest.raises(HardwareError, match=name):
            size_tank_hardware(pair, replace(GIVEN, **{key: None}))
        with pytest.raises(HardwareError, match=name):
            size_tank_hardware(pair, replace(GIVEN, **{key: -1.0}))


def test_two_blowdown_tanks_need_no_bottle_values():
    given = replace(GIVEN, **dict.fromkeys(BOTTLE_FIELDS))
    sized = size_tank_hardware((duty(gas=STORED), duty("fuel", gas=STORED)), given)
    assert all(t.bottle is None and t.gas_line == 0.0 for t in sized.tanks)


@pytest.mark.parametrize("change,given,words", [
    ({"end": 0.1}, {}, "covers 0.5 to 1"),
    ({}, {"bottle_strength": 20e6}, "cannot be made"),
])
def test_a_tank_outside_the_rules_is_refused(change, given, words):
    with pytest.raises(HardwareError, match=words):
        size_tank_hardware((duty(**change), duty("fuel")), replace(GIVEN, **given))
