"""AER-7: the drag-free closed form and the point-mass ascent.

The closed form is checked by integrating its own equation of motion, the
point mass against the closed form, and the point mass with drag against the
trajectories NASA published for the Nike Apache.
"""

from __future__ import annotations

import math

import pytest

from rocketforge.engineering.vehicle.ascent import AscentStart, fly_point_mass
from rocketforge.engineering.vehicle.geometry import Motor
from rocketforge.engineering.vehicle.mass import total_impulse
from rocketforge.physics.flight import (
    burnout_height,
    burnout_speed,
    coast_height,
    vertical_apogee,
)

G0 = 9.80665
LB, FT, LBF = 0.45359237, 0.3048, 4.4482216152605


def _no_drag(_mach, _re, _on):
    return 0.0


def test_the_closed_form_solves_its_own_equation_of_motion():
    c, ratio, burn, g = 2000.0, 2.5, 12.0, 9.8
    flow = (1.0 - 1.0 / ratio) / burn          # of a unit liftoff mass
    n, v, h = 20000, 0.0, 0.0
    dt = burn / n
    for i in range(n):
        a0, am, a1 = (c * flow / (1.0 - flow * t) - g
                      for t in (i * dt, (i + 0.5) * dt, (i + 1) * dt))
        h += dt * v + dt * dt * (a0 + 2.0 * am) / 6.0
        v += dt * (a0 + 4.0 * am + a1) / 6.0
    assert burnout_speed(c, ratio, burn, g) == pytest.approx(v, rel=1e-9)
    assert burnout_height(c, ratio, burn, g) == pytest.approx(h, rel=1e-9)
    assert vertical_apogee(c, ratio, burn, g) == pytest.approx(h + v * v / (2.0 * g), rel=1e-9)
    assert coast_height(v, g) == pytest.approx(v * v / (2.0 * g))


def test_the_point_mass_without_drag_is_the_closed_form():
    # Low enough for the change of g with height to stay below 1e-4.
    c, dry, propellant, burn = 1500.0, 1.0, 0.1, 1.0
    thrust = propellant * c / burn
    motor = Motor("constant", ((0.0, thrust), (burn, thrust)), propellant, 0.0)
    a = fly_point_mass(dry, motor, 0.01, _no_drag, AscentStart(0.0, math.pi / 2, 1.0))
    g = 9.7982                                  # WGS 84 mean, what the model uses at the surface
    assert a.burnout.speed == pytest.approx(burnout_speed(c, 1.1, burn, g), rel=2e-4)
    assert a.apogee == pytest.approx(vertical_apogee(c, 1.1, burn, g), rel=4e-4)
    assert a.stop_reason is None and a.vacuum_from is None


# NASA X-721-66-568, *Nike Apache performance handbook* (1966): thrust table p. 65,
# drag case 1 p. 66, weights p. 6, trajectories p. 70 (launch angle 75 deg).
THRUST = ((0, 0), (.06, 5250), (.13, 6400), (.16, 6050), (.21, 5460), (.26, 5320), (.36, 5210),
          (.56, 5000), (1.06, 4780), (1.56, 4750), (2.06, 4930), (2.56, 5200), (3.06, 5200),
          (3.56, 5360), (4.06, 5550), (4.56, 5740), (4.74, 5796), (4.86, 5710), (5.06, 5400),
          (5.48, 4100), (5.73, 3250), (5.86, 1950), (6.06, 650), (6.14, 340), (6.36, 0))
MACH = (1, 1.25, 1.5, 1.75, 2, 2.5, 3, 3.5, 4, 4.5, 5, 5.5, 6, 6.5, 7, 7.5, 8)
COAST = (.930, .841, .785, .740, .704, .643, .590, .544, .507, .479, .454, .432, .412, .396,
         .388, .384, .384)
POWERED = (.780, .707, .665, .634, .607, .564, .527, .496, .467, .444, .423, .402, .384, .374,
           .368, .364, .364)
#: payload lb -> second-stage ignition (ft/s, ft, deg), burnout (ft/s, ft), apogee ft
TRAJECTORIES = {50: (1729, 40984, 67.08, 6678, 65069, 623386),
                60: (1742, 41005, 67.07, 6442, 64519, 583661),
                70: (1755, 41008, 67.06, 6227, 63996, 548682),
                80: (1765, 40993, 67.04, 6031, 63494, 517724),
                90: (1774, 40962, 67.02, 5851, 63010, 490157),
                100: (1782, 40914, 67.00, 5685, 62539, 465414)}


def _apache_drag(mach, _re, thrusting):
    row = POWERED if thrusting else COAST
    if mach <= MACH[0]:
        return row[0]
    for m0, m1, c0, c1 in zip(MACH, MACH[1:], row, row[1:]):
        if mach <= m1:
            return c0 + (c1 - c0) * (mach - m0) / (m1 - m0)
    return None


def _apache(payload, step_fraction=0.03):
    v, h, angle = TRAJECTORIES[payload][:3]
    motor = Motor("Apache", tuple((float(t), f * LBF) for t, f in THRUST), 131 * LB, 0.0)
    # The table is a ground test. The published total impulse, 32 800 lbf s, is the flight's;
    # the difference gives the exit area of the pressure term. 6.5 in is the body diameter:
    # the handbook does not say which area its drag coefficients use.
    area = (32800 * LBF - total_impulse(motor)) / motor.thrust_curve[-1][0] / 101325.0
    return fly_point_mass((217 - 131 + payload) * LB, motor, math.pi * (6.5 * 0.0254) ** 2 / 4.0,
                          _apache_drag,
                          AscentStart(h * FT, math.radians(angle), 0.0, v * FT),
                          (101325.0, area), step_fraction)


@pytest.mark.parametrize("payload", sorted(TRAJECTORIES))
def test_the_point_mass_beside_the_nike_apache_handbook(payload):
    """A comparison, not a fit: the differences are recorded and bounded.

    NASA flew a rotating, real Earth; this model has a flat one at rest.
    """
    _, start, _, speed, burnout, apogee = TRAJECTORIES[payload]
    a = _apache(payload)
    assert -0.015 < a.burnout.speed / FT / speed - 1.0 < -0.008
    assert -0.005 < (a.burnout.altitude / FT + start) / burnout - 1.0 < 0.0
    assert -0.045 < (a.apogee / FT + start) / apogee - 1.0 < -0.03
    assert a.vacuum_from is not None            # it coasts above 86 km


def test_the_step_is_fine_enough():
    coarse, fine = _apache(50), _apache(50, 0.006)
    assert coarse.apogee == pytest.approx(fine.apogee, rel=2e-6)


def test_a_rail_holds_the_direction_and_gives_its_exit_speed():
    motor = Motor("constant", ((0.0, 100.0), (2.0, 100.0)), 0.1, 0.0)
    a = fly_point_mass(1.0, motor, 0.001, _no_drag, AscentStart(0.0, math.radians(60.0), 2.0))
    on_rail = [s for s in a.samples if 0.0 < math.hypot(s.x, s.altitude) <= 2.0 - 1e-6]
    assert on_rail
    assert all(s.flight_path == pytest.approx(math.radians(60.0), abs=1e-9) for s in on_rail)
    # v^2 = 2 a L with the mean mass over the rail
    accel = 100.0 / 1.095 - G0 * math.sin(math.radians(60.0))
    assert a.rail_exit_speed == pytest.approx(math.sqrt(2.0 * accel * 2.0), rel=5e-3)


def test_too_little_thrust_never_leaves_and_a_short_drag_source_stops_the_flight():
    weak = Motor("weak", ((0.0, 5.0), (2.0, 5.0)), 0.1, 0.0)
    stuck = fly_point_mass(1.0, weak, 0.001, _no_drag, AscentStart(0.0, math.pi / 2, 1.0))
    assert stuck.stop_reason == "no_liftoff" and stuck.apogee is None
    strong = Motor("strong", ((0.0, 500.0), (2.0, 500.0)), 0.1, 0.0)
    cut = fly_point_mass(1.0, strong, 0.001, lambda m, _r, _t: 0.4 if m <= 0.5 else None,
                         AscentStart(0.0, math.pi / 2, 1.0))
    assert cut.stop_reason == "drag" and cut.apogee is None
    assert cut.stop_mach > 0.5
