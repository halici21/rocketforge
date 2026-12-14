"""AER-6a flight: closed forms, an independent integration, step halving and guards."""

from __future__ import annotations

import dataclasses
import math

import pytest

import rocketforge.engineering.vehicle.flight as flight_module
from rocketforge.engine.vehicle import (
    EXAMPLE_VEHICLES,
    example_flight_inputs,
    large_example,
    small_example,
)
from rocketforge.engineering.vehicle import (
    AeroTableRow,
    FlightInputs,
    MassItem,
    Motor,
    simulate_flight,
)
from rocketforge.engineering.vehicle.flight import _Mass
from rocketforge.engineering.vehicle.mass import mass_properties, sample_times
from rocketforge.physics.aerodynamics import FinProfile
from rocketforge.physics.atmosphere import standard_atmosphere
from rocketforge.physics.flight import WGS84_SPHERICAL

GM = WGS84_SPHERICAL.gm
R_E = WGS84_SPHERICAL.reference_radius
F, T_BURN, M_PROP = 300.0, 1.2, 0.4


def _drag_free_vehicle():
    """The small airframe on a constant-thrust motor."""
    v = small_example()
    motor = Motor("Constant", ((0.0, F), (T_BURN, F)), M_PROP, 0.86, 0.004)
    return dataclasses.replace(v, motor=motor)


def _drag_free_inputs(**changes):
    rows = (AeroTableRow(0.0, 0.0, 10.0, 0.95), AeroTableRow(5.0, 0.0, 10.0, 0.95))
    base = FlightInputs("table", 0.0, 1.0, math.pi / 2, 0.0, 0.0, 1, table=rows)
    return dataclasses.replace(base, **changes)


def _codes(result):
    return [d.code for d in result.diagnostics]


# ---------------------------------------------------------------- mass

@pytest.mark.parametrize("key", ["small", "large"])
def test_closed_form_mass_matches_mass_properties(key):
    v = EXAMPLE_VEHICLES[key]()
    mass = _Mass(v)
    for t in sample_times(v, 31):
        m, x, inertia = mass.at(t)
        p = mass_properties(v, t)
        assert m == pytest.approx(p.mass, rel=1e-12)
        assert x == pytest.approx(p.x_cg, rel=1e-12)
        assert inertia == pytest.approx(p.pitch_inertia_known, rel=1e-9)


# ------------------------------------------------- drag-free vertical flight

def _independent_burn():
    """dh/dt = v, dv/dt = F/m - GM/(R+h)^2 by a fine RK4 written here."""
    m_dry = _Mass(_drag_free_vehicle()).m_dry
    m0 = m_dry + M_PROP

    def acc(t, h):
        return F / (m0 - M_PROP * t / T_BURN) - GM / (R_E + h) ** 2

    n = 120_000
    dt = T_BURN / n
    t, h, v = 0.0, 0.0, 0.0
    for _ in range(n):
        k1h, k1v = v, acc(t, h)
        k2h, k2v = v + dt / 2 * k1v, acc(t + dt / 2, h + dt / 2 * k1h)
        k3h, k3v = v + dt / 2 * k2v, acc(t + dt / 2, h + dt / 2 * k2h)
        k4h, k4v = v + dt * k3v, acc(t + dt, h + dt * k3h)
        h += dt / 6 * (k1h + 2 * k2h + 2 * k3h + k4h)
        v += dt / 6 * (k1v + 2 * k2v + 2 * k3v + k4v)
        t += dt
    return h, v


def test_drag_free_burn_matches_an_independent_integration():
    result = simulate_flight(_drag_free_vehicle(), _drag_free_inputs())
    f = result.value
    h, v = _independent_burn()
    assert f.burnout_altitude == pytest.approx(h, rel=1e-8)
    assert f.burnout_speed == pytest.approx(v, rel=1e-8)
    # The same burn with constant g, by the rocket equation, within the
    # spherical model's change of g over a few hundred metres.
    m0 = _Mass(_drag_free_vehicle()).m_dry + M_PROP
    ideal = F * T_BURN / M_PROP * math.log(m0 / (m0 - M_PROP)) - 9.798 * T_BURN
    assert f.burnout_speed == pytest.approx(ideal, rel=2e-4)


def test_drag_free_coast_reaches_the_energy_apogee():
    f = simulate_flight(_drag_free_vehicle(), _drag_free_inputs()).value
    h_b, v_b = f.burnout_altitude, f.burnout_speed
    # v^2/2 = GM (1/(R+h_b) - 1/(R+h_a)).
    h_a = 1.0 / (1.0 / (R_E + h_b) - v_b * v_b / (2.0 * GM)) - R_E
    assert f.completed
    assert f.apogee == pytest.approx(h_a, rel=1e-7)
    assert abs(f.apogee_downrange) < 1e-6


def test_liftoff_when_thrust_first_equals_the_weight():
    v = dataclasses.replace(_drag_free_vehicle(), motor=Motor(
        "Ramp", ((0.0, 0.0), (0.05, 360.0), (1.0, 300.0), (1.2, 0.0)), M_PROP, 0.86, 0.004))
    inputs = _drag_free_inputs(rail_elevation=math.radians(80.0))
    f = simulate_flight(v, inputs).value
    t = f.liftoff_time
    m = _Mass(v).at(t)[0]
    thrust = 360.0 * t / 0.05
    assert thrust == pytest.approx(m * WGS84_SPHERICAL.acceleration(0.0)
                                   * math.sin(math.radians(80.0)), rel=1e-9)
    assert [e.key for e in f.events][:3] == ["ignition", "liftoff", "rail_exit"]


def test_rail_exit_angle_is_the_wind_triangle():
    f = simulate_flight(_drag_free_vehicle(), _drag_free_inputs(wind_speed=4.0)).value
    exit_sample = next(s for s in f.samples if s.time == f.rail_exit_time and not s.on_rail)
    assert f.rail_exit_alpha == pytest.approx(-math.atan(4.0 / exit_sample.vz), rel=1e-9)
    assert f.rail_exit_speed == pytest.approx(math.hypot(4.0, exit_sample.vz), rel=1e-12)


# ---------------------------------------------------------- the examples

@pytest.mark.parametrize("key", ["small", "large"])
def test_examples_fly_to_apogee(key):
    result = simulate_flight(EXAMPLE_VEHICLES[key](), example_flight_inputs(key))
    f = result.value
    assert f.completed and f.apogee > 0.0
    keys = [e.key for e in f.events]
    for k in ("ignition", "liftoff", "rail_exit", "max_q", "burnout", "apogee"):
        assert k in keys
    times = [e.time for e in f.events]
    assert times == sorted(times)
    assert "FLIGHT_STOPPED" not in _codes(result)
    s = f.samples[len(f.samples) // 3]
    assert s.margin == pytest.approx((s.x_cp - s.x_cg) / f.reference_diameter, rel=1e-12)


def test_step_halving_moves_apogee_and_max_q_by_under_1e_4(monkeypatch):
    v, inputs = small_example(), example_flight_inputs("small")
    coarse = simulate_flight(v, inputs).value
    monkeypatch.setattr(flight_module, "MAX_STEP", flight_module.MAX_STEP / 2)
    monkeypatch.setattr(flight_module, "FREQUENCY_STEP", flight_module.FREQUENCY_STEP / 2)
    fine = simulate_flight(v, inputs).value
    assert fine.steps > 1.8 * coarse.steps
    assert fine.apogee == pytest.approx(coarse.apogee, rel=1e-4)
    assert fine.max_q == pytest.approx(coarse.max_q, rel=1e-4)
    assert fine.max_speed == pytest.approx(coarse.max_speed, rel=1e-4)


def test_wind_turns_the_flight_into_the_wind():
    v = small_example()
    base = dataclasses.replace(example_flight_inputs("small"), rail_elevation=math.pi / 2,
                               turbulence_intensity=0.0)
    still = simulate_flight(v, dataclasses.replace(base, wind_speed=0.0)).value
    tail = simulate_flight(v, dataclasses.replace(base, wind_speed=5.0)).value
    head = simulate_flight(v, dataclasses.replace(base, wind_speed=-5.0)).value
    assert abs(still.apogee_downrange) < 1e-6
    # Weathercocking: the nose turns into the air flow, upwind of the pad.
    assert tail.apogee_downrange < -10.0
    assert head.apogee_downrange > 10.0
    assert tail.apogee < still.apogee


def test_estimate_stops_the_large_example_at_mach_0_8():
    inputs = dataclasses.replace(example_flight_inputs("large"), aero_source="estimate")
    result = simulate_flight(large_example(), inputs)
    f = result.value
    assert not f.completed and f.apogee is None
    assert f.stop_reason == "aerodynamics"
    assert f.samples[-1].mach == pytest.approx(0.8, abs=1e-6)
    assert "FLIGHT_STOPPED" in _codes(result)
    assert "NOSE_DRAG_LOWER_BOUND" in _codes(result)


def test_pressure_term_adds_thrust_with_altitude():
    inputs = _drag_free_inputs(nozzle_exit_diameter=0.03, thrust_reference_pressure=101325.0)
    result = simulate_flight(_drag_free_vehicle(), inputs)
    f = result.value
    s = max((s for s in f.samples if s.thrust > 0.0), key=lambda s: s.altitude)
    p_a = standard_atmosphere("ussa1976", s.altitude).value.pressure
    assert s.thrust == pytest.approx(F + (101325.0 - p_a) * math.pi * 0.03 ** 2 / 4, rel=1e-12)
    assert "THRUST_AS_STATED" not in _codes(result)


# ---------------------------------------------------------------- guards

def test_no_liftoff_is_refused():
    v = small_example()
    heavy = dataclasses.replace(v, mass_items=v.mass_items + (MassItem("Anvil", 50.0, 0.6),))
    result = simulate_flight(heavy, example_flight_inputs("small"))
    assert result.value is None and _codes(result) == ["NO_LIFTOFF"]


@pytest.mark.parametrize(("change", "code"), [
    ({"rail_elevation": 0.0}, "FLIGHT_INPUT_INVALID"),
    ({"rail_length": -1.0}, "FLIGHT_INPUT_INVALID"),
    ({"turbulence_intensity": -0.1}, "FLIGHT_INPUT_INVALID"),
    ({"aero_source": "guess"}, "FLIGHT_INPUT_INVALID"),
    ({"roughness": None}, "DRAG_INPUT_MISSING"),
    ({"aero_source": "table", "table": (AeroTableRow(0.1, 0.4, 10.0, 0.9),
                                        AeroTableRow(0.5, 0.4, 10.0, 0.9))},
     "AERO_TABLE_INVALID"),
])
def test_invalid_inputs_are_refused(change, code):
    inputs = dataclasses.replace(example_flight_inputs("small"), **change)
    result = simulate_flight(small_example(), inputs)
    assert result.value is None and code in _codes(result)


def test_unchanged_inputs_give_identical_flights():
    a = simulate_flight(small_example(), example_flight_inputs("small")).value
    b = simulate_flight(small_example(), example_flight_inputs("small")).value
    assert a.apogee == b.apogee and a.steps == b.steps
    assert FinProfile("rounded") is FinProfile.ROUNDED
