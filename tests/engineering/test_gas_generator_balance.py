"""LIQ-8 relations: the gas-generator power balance (``LIQ8_POWER_BALANCE.md`` §8).

* **By hand.** One balance worked with the plain formulas, written here from
  the design document and not imported.
* **Closure.** For seeded random inputs the turbine carries both pumps and
  each pump carries chamber flow plus its drive share.
* **Limits and direction.** A vanishing pressure rise needs no drive flow; a
  balance whose drive gas cannot pay for its own pumping refuses.
"""

from __future__ import annotations

import math
import random

import pytest

from rocketforge.engineering.power_cycle import (
    BalanceError,
    PumpBranch,
    TurbineGas,
    close_balance,
    dumped_exhaust_impulse,
    pump_head,
    turbine_expansion,
)

G0 = 9.80665
OX = PumpBranch(chamber_flow=200.0, pressure_rise=80e5, density=1141.0, efficiency=0.70)
FUEL = PumpBranch(chamber_flow=80.0, pressure_rise=90e5, density=810.0, efficiency=0.65)
GAS = TurbineGas(temperature=900.0, cp=2700.0, gamma=1.20, pressure=50e5, pressure_ratio=20.0,
                 turbine_efficiency=0.60)


def test_one_balance_by_hand():
    r, eta_m = 0.40, 0.98
    # turbine: w = eta_t cp T (1 - PR^(-(g-1)/g)), g = 1.2 -> exponent 1/6
    work = 0.60 * 2700.0 * 900.0 * (1.0 - 20.0 ** (-1.0 / 6.0))
    k_ox, k_f = 80e5 / (1141.0 * 0.70), 90e5 / (810.0 * 0.65)
    drive = (k_ox * 200.0 + k_f * 80.0) / (eta_m * work - k_ox * 0.4 / 1.4 - k_f / 1.4)
    b = close_balance(OX, FUEL, r, GAS, eta_m)
    assert b.specific_work == pytest.approx(work, rel=1e-12)
    assert b.drive_flow == pytest.approx(drive, rel=1e-12)
    assert b.turbine_power == pytest.approx(drive * work, rel=1e-12)
    assert b.exit_pressure == pytest.approx(2.5e5, rel=1e-12)
    assert b.exit_temperature == pytest.approx(900.0 - work / 2700.0, rel=1e-12)
    assert b.oxidiser.flow == pytest.approx(200.0 + drive * 0.4 / 1.4, rel=1e-12)
    assert b.fuel.flow == pytest.approx(80.0 + drive / 1.4, rel=1e-12)
    assert b.oxidiser.power == pytest.approx(b.oxidiser.flow * k_ox, rel=1e-12)
    assert b.fuel.head == pytest.approx(90e5 / (810.0 * G0), rel=1e-12)
    # the size of the numbers: a drive flow of a few percent, powers in MW
    assert 5.0 < b.drive_flow < 8.0 and 3.0e6 < b.turbine_power < 4.0e6


def test_the_turbine_carries_both_pumps_for_any_closed_balance():
    rng = random.Random(20261215)
    closed = 0
    for _ in range(400):
        ox = PumpBranch(rng.uniform(1, 2000), rng.uniform(1e5, 4e7), rng.uniform(800, 1500),
                        rng.uniform(0.4, 0.85))
        fuel = PumpBranch(rng.uniform(1, 800), rng.uniform(1e5, 4e7), rng.uniform(70, 900),
                          rng.uniform(0.4, 0.85))
        gas = TurbineGas(rng.uniform(600, 1200), rng.uniform(1500, 9000), rng.uniform(1.1, 1.4),
                         rng.uniform(2e6, 2e7), rng.uniform(1.5, 30), rng.uniform(0.3, 0.8))
        r, eta_m = rng.uniform(0.1, 1.2), rng.uniform(0.9, 1.0)
        try:
            b = close_balance(ox, fuel, r, gas, eta_m)
        except BalanceError:
            continue
        closed += 1
        assert b.drive_flow > 0.0
        assert eta_m * b.turbine_power == pytest.approx(b.oxidiser.power + b.fuel.power, rel=1e-9)
        assert b.oxidiser.flow + b.fuel.flow == pytest.approx(
            ox.chamber_flow + fuel.chamber_flow + b.drive_flow, rel=1e-12)
        assert (b.oxidiser.flow - ox.chamber_flow) == pytest.approx(
            r * (b.fuel.flow - fuel.chamber_flow), rel=1e-6)
    assert closed > 200


def test_a_vanishing_pressure_rise_needs_no_drive_flow():
    tiny = close_balance(PumpBranch(200.0, 1e-3, 1141.0, 0.7), PumpBranch(80.0, 1e-3, 810.0, 0.65),
                         0.4, GAS, 0.98)
    assert tiny.drive_flow == pytest.approx(0.0, abs=1e-8)


def test_a_drive_gas_that_cannot_pay_for_its_own_pumping_refuses():
    # Raise the pump work until the drive flow diverges, then past it.
    work = turbine_expansion(GAS)[0]
    limit = 0.98 * work * 810.0 * 0.65 * 1.4          # fuel rise at which k_f/1.4 = eta_m w
    ox = PumpBranch(200.0, 1e-3, 1141.0, 0.7)
    near = close_balance(ox, PumpBranch(80.0, 0.999 * limit, 810.0, 0.65), 0.4, GAS, 0.98)
    assert near.drive_flow > 50 * close_balance(
        ox, PumpBranch(80.0, 0.5 * limit, 810.0, 0.65), 0.4, GAS, 0.98).drive_flow
    with pytest.raises(BalanceError, match="no drive flow closes"):
        close_balance(ox, PumpBranch(80.0, 1.001 * limit, 810.0, 0.65), 0.4, GAS, 0.98)


@pytest.mark.parametrize("change, direction", [
    ({"ox": {"pressure_rise": 100e5}}, +1), ({"ox": {"efficiency": 0.6}}, +1),
    ({"fuel": {"density": 700.0}}, +1), ({"gas": {"turbine_efficiency": 0.5}}, +1),
    ({"gas": {"temperature": 1000.0}}, -1), ({"gas": {"pressure_ratio": 30.0}}, -1),
    ({"gas": {"cp": 3000.0}}, -1)])
def test_the_drive_flow_moves_the_right_way(change, direction):
    from dataclasses import replace
    base = close_balance(OX, FUEL, 0.4, GAS, 0.98).drive_flow
    moved = close_balance(replace(OX, **change.get("ox", {})),
                          replace(FUEL, **change.get("fuel", {})), 0.4,
                          replace(GAS, **change.get("gas", {})), 0.98).drive_flow
    assert math.copysign(1, moved - base) == direction


def test_the_dumped_exhaust_impulse():
    assert dumped_exhaust_impulse(300.0, 100.0, 0.0, 0.0) == 300.0
    assert dumped_exhaust_impulse(300.0, 98.0, 0.0, 2.0) == pytest.approx(294.0, rel=1e-15)
    assert dumped_exhaust_impulse(300.0, 98.0, 100.0, 2.0) == pytest.approx(296.0, rel=1e-15)
    for bad in (-1.0, math.nan):
        with pytest.raises(ValueError):
            dumped_exhaust_impulse(300.0, 98.0, bad, 2.0)


def test_inputs_outside_their_domain_are_refused():
    for bad in (0.0, 1.2, math.nan):
        with pytest.raises(ValueError):
            PumpBranch(1.0, 1e5, 1000.0, bad)
        with pytest.raises(ValueError):
            close_balance(OX, FUEL, 0.4, GAS, bad)
    for field, bad in (("pressure_ratio", 1.0), ("gamma", 1.0), ("temperature", 0.0),
                       ("cp", -1.0)):
        with pytest.raises(ValueError):
            TurbineGas(**{**{k: getattr(GAS, k) for k in GAS.__dataclass_fields__}, field: bad})
    with pytest.raises(ValueError):
        pump_head(0.0, 1000.0)
