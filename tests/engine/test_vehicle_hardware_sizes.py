"""The vehicle's skin, tanks and fins (HW2_VEHICLE_HARDWARE.md)."""

from __future__ import annotations

import dataclasses
import math

import pytest

from rocketforge.application.analysis.vehicle_hardware_service import (
    EXAMPLE_INPUTS,
    example_vehicle,
)
from rocketforge.engine.hardware import HardwareError
from rocketforge.engine.vehicle import small_example
from rocketforge.engine.vehicle_hardware import (
    VEHICLE_HARDWARE_FIELDS,
    VehicleHardwareInputs,
    size_vehicle_hardware,
)
from rocketforge.engineering.vehicle import FlightCondition, flutter_screen


@pytest.fixture(scope="module")
def sized():
    return size_vehicle_hardware(example_vehicle(), EXAMPLE_INPUTS, liquid=True)


def test_the_skin_covers_the_body_once(sized):
    assert sized.zones[0].front == 0.0 and sized.zones[-1].aft == pytest.approx(7.5)
    for a, b in zip(sized.zones, sized.zones[1:]):
        assert a.aft == b.front
    assert [z.key for z in sized.zones] == ["nose", "fore1", "oxidiser", "between", "fuel", "aft1"]


def test_no_wall_is_made_thinner_than_needed(sized):
    for zone in sized.zones:
        needed = max(zone.buckling, zone.strength, zone.hoop, EXAMPLE_INPUTS.least_wall)
        assert needed <= zone.made < needed + 1.01e-4, zone.label
    assert sized.stations["used"].max() <= 1.0


def test_the_whole_allowance_is_used_at_the_needed_wall(sized):
    """A wall of just the needed thickness would use all of it at the worst station."""
    zone = max(sized.zones, key=lambda z: z.buckling)
    s = sized.stations
    here = (s["x"] >= zone.front) & (s["x"] <= zone.aft)
    assert s["used"][here].max() < (zone.buckling / zone.made) ** 1.9 * 1.05


def test_the_tanks_hold_the_propellant(sized):
    motor = sized.vehicle.motor
    assert sum(t.liquid for t in sized.tanks) == pytest.approx(motor.propellant_mass)
    oxidiser, fuel = sized.tanks
    assert oxidiser.liquid / fuel.liquid == pytest.approx(EXAMPLE_INPUTS.mixture_ratio)
    for tank in sized.tanks:
        volume = math.pi * tank.radius ** 2 * (tank.aft - tank.front) + 4.0 / 3.0 * math.pi * tank.radius ** 2 * tank.dome
        assert volume == pytest.approx(tank.volume)
        assert volume * (1.0 - EXAMPLE_INPUTS.ullage) == pytest.approx(tank.liquid / tank.density)
        assert tank.pressure > EXAMPLE_INPUTS.tank_pressure
    assert (fuel.front - fuel.dome) - (oxidiser.aft + oxidiser.dome) == pytest.approx(EXAMPLE_INPUTS.tank_gap)


def test_the_propellants_centre_of_gravity_is_the_stated_one(sized):
    motor = sized.vehicle.motor
    centre = sum(t.liquid * t.centre(1.0) for t in sized.tanks) / motor.propellant_mass
    assert centre == pytest.approx(motor.propellant_x_cg, abs=1e-6)


def test_the_level_falls_to_the_tanks_end(sized):
    for tank in sized.tanks:
        levels = [tank.surface(s) for s in (1.0, 0.7, 0.3, 0.02, 0.0)]
        assert levels == sorted(levels)
        assert levels[-1] == pytest.approx(tank.aft + tank.dome)
        assert tank.front - tank.dome < levels[0]
        # half of a straight stretch of liquid is half of its height
        a, b = tank.surface(0.6), tank.surface(0.5)
        assert b - a == pytest.approx(0.1 * tank.liquid / tank.density / (math.pi * tank.radius ** 2), rel=1e-6)
        assert tank.column(0.5).mass == pytest.approx(0.5 * tank.liquid)


def test_the_fins_flutter_thickness_gives_the_stated_ratio(sized):
    i = EXAMPLE_INPUTS
    needed = sized.fins[0].flutter
    thick = dataclasses.replace(sized.vehicle, fin_sets=(
        dataclasses.replace(sized.vehicle.fin_sets[0], thickness=needed),))
    screen = flutter_screen(thick, 0, FlightCondition(i.mach, i.altitude, i.angle_of_attack)).value
    assert screen.ratio == pytest.approx(i.flutter_margin, rel=1e-9)


def test_the_fins_bending_stress_is_the_allowed_one(sized):
    fin, plate = sized.fins[0], sized.vehicle.fin_sets[0]
    stress = 6.0 * fin.moment / (plate.root_chord * fin.bending ** 2)
    assert stress == pytest.approx(EXAMPLE_INPUTS.fin_strength / EXAMPLE_INPUTS.safety_factor)


def test_more_load_never_gives_less_wall():
    calm = size_vehicle_hardware(example_vehicle(), dataclasses.replace(EXAMPLE_INPUTS, angle_of_attack=0.0,
                                                                        least_wall=1e-4), liquid=True)
    steep = size_vehicle_hardware(example_vehicle(), dataclasses.replace(EXAMPLE_INPUTS, least_wall=1e-4,
                                                                         angle_of_attack=math.radians(8.0)), liquid=True)
    for a, b in zip(calm.zones, steep.zones):
        assert b.buckling >= a.buckling, a.label
    assert steep.skin_mass > calm.skin_mass


def test_a_pressure_rules_when_it_is_high():
    high = size_vehicle_hardware(example_vehicle(), dataclasses.replace(EXAMPLE_INPUTS, tank_pressure=30.0e5), liquid=True)
    tank = next(z for z in high.zones if z.key == "oxidiser")
    assert tank.hoop > tank.buckling and "bar" in tank.ruled_by


def test_a_solid_rocket_has_no_tanks():
    inputs = dataclasses.replace(EXAMPLE_INPUTS, mach=0.5, altitude=300.0, time=0.5, least_wall=5e-4,
                                 propellant_density=1700.0, oxidiser_density=None, fuel_density=None,
                                 mixture_ratio=None, ullage=None, tank_pressure=None, tank_gap=None)
    small = size_vehicle_hardware(small_example(), inputs, liquid=False)
    assert small.tanks == () and small.ends_mass == 0.0
    front, aft = small.grain
    assert math.pi * 0.027 ** 2 * (aft - front) * 1700.0 == pytest.approx(0.42)


@pytest.mark.parametrize("change, words", [
    (dict(mach=1.2), "Mach number must be above 0 and below 1"),
    (dict(skin_strength=None), "Not stated: strength of the skin"),
    (dict(time=61.0), "burn, which ends at 60 s"),
    (dict(fuel_density=60.0), "The tanks need the body from"),
    (dict(mixture_ratio=200.0), "less than its two ends hold"),
])
def test_what_cannot_be_built_says_why(change, words):
    with pytest.raises(HardwareError, match=words):
        size_vehicle_hardware(example_vehicle(), dataclasses.replace(EXAMPLE_INPUTS, **change), liquid=True)


def test_every_input_has_a_domain_and_none_a_default():
    names = [f[0] for f in VEHICLE_HARDWARE_FIELDS]
    assert names == [f.name for f in dataclasses.fields(VehicleHardwareInputs)]
    assert all(getattr(VehicleHardwareInputs(), n) is None for n in names)


def test_a_thin_fin_is_reported(sized):
    thin = dataclasses.replace(sized.vehicle, fin_sets=(
        dataclasses.replace(sized.vehicle.fin_sets[0], thickness=0.003),))
    notes = size_vehicle_hardware(thin, EXAMPLE_INPUTS, liquid=True).notes
    assert any("less than" in n for n in notes)
    assert not any("less than the" in n and "Fins" in n for n in sized.notes)
