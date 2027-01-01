"""V3: relations of the LIQ series against a second printed source (``V3_SOURCES.md`` section 3).

Each number here is copied from a page that was opened, and none of them is the page the function cites first.
"""

from __future__ import annotations

import ast
import math
import pathlib
import re

import pytest

from rocketforge.core.constants import STANDARD_GRAVITY as G0
from rocketforge.engineering.heat_transfer.channel import CoolantState, FluidCoolant, colburn_coefficient, heated_tube_coefficient
from rocketforge.engineering.heat_transfer.coolant import coolant_fluid
from rocketforge.engineering.power_cycle.gas_generator import TurbineGas, turbine_expansion
from rocketforge.engineering.turbomachinery.similarity import (
    FOOT,
    GALLON_PER_MINUTE,
    RPM,
    impeller_diameter,
    specific_speed,
    specific_speed_si,
    speed_at_suction_limit,
    tip_speed,
)

CUBIC_FOOT = FOOT ** 3
ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_every_function_has_a_class():
    """V3_SOURCES.md section 1 names each public function of the LIQ physics once."""
    defined = [node.name
               for package in ("injector", "chamber_geometry", "heat_transfer", "power_cycle", "nozzle_contour",
                               "turbomachinery")
               for path in (ROOT / "rocketforge" / "engineering" / package).glob("*.py")
               for node in ast.parse(path.read_text(encoding="utf-8")).body
               if isinstance(node, ast.FunctionDef) and not node.name.startswith("_")]
    text = (ROOT / "docs" / "engineering" / "design" / "V3_SOURCES.md").read_text(encoding="utf-8")
    rows = [line.split("|") for line in text.split("## 1. ")[1].split("\n## ")[0].splitlines() if line.startswith("| `")]
    assert sorted(name for row in rows for name in re.findall(r"`(\w+)`", row[1])) == sorted(defined)
    assert all(row[2].strip() in ("S", "P", "T") for row in rows)


def test_suttons_worked_pump():
    """Sutton & Biblarz, 9th ed., Example 10-1, pp. 386-387: 7.022 ft3/s, head 1921 ft, suction head 80.48 ft, S 15 000."""
    flow, head = 7.022 * CUBIC_FOOT, 1921.0 * FOOT
    speed = speed_at_suction_limit(15000.0, flow, 80.48 * FOOT)
    assert speed / RPM == pytest.approx(7174.0, rel=2e-3)            # the book rounds its 21.2
    assert specific_speed(7174.0 * RPM, flow, head) == pytest.approx(1388.0, rel=2e-3)
    # its tip speed is psi sqrt(2 g H) with psi = 1, so our head coefficient g H / u^2 is one half
    assert tip_speed(head, 0.5) / FOOT == pytest.approx(352.0, rel=2e-3)


def test_suttons_factor_belongs_to_cubic_feet_per_second():
    """Eq. 10-10 (p. 381) prints 21.2; the text beside it says gal/min, but the number is the root of 448.83 gpm per ft3/s."""
    omega, flow, head = 1000.0, 0.2, 500.0
    printed = 21.2 * (omega / RPM) * math.sqrt(flow / CUBIC_FOOT) / (head / FOOT) ** 0.75
    assert specific_speed(omega, flow, head) == pytest.approx(printed, rel=2e-3)
    assert math.sqrt(CUBIC_FOOT / GALLON_PER_MINUTE) == pytest.approx(21.2, rel=2e-3)


def test_the_constant_of_nasas_pump_chart():
    """SP-8109 Fig. 3 (p. 9): Ns Ds sqrt(psi) is (60/pi) sqrt(g), 108.3 in rpm and ft, whatever the pump."""
    omega, flow, head, psi = 3300.0, 0.04, 5000.0, 0.55
    diameter = impeller_diameter(tip_speed(head, psi), omega)
    specific_diameter = (diameter / FOOT) * (head / FOOT) ** 0.25 / math.sqrt(flow / GALLON_PER_MINUTE)
    assert specific_speed(omega, flow, head) * specific_diameter * math.sqrt(psi) == pytest.approx(108.3, rel=5e-4)


def test_the_two_specific_speeds_share_suttons_dimensionless_form():
    """Eq. 10-9 (p. 381): N sqrt(Q) / (g0 H)^(3/4) in consistent units; feet and seconds must give the same number."""
    omega, flow, head = 751.7, 7.022, 1921.0
    in_feet = omega * math.sqrt(flow) / (G0 / FOOT * head) ** 0.75
    assert specific_speed_si(omega, flow * CUBIC_FOOT, head * FOOT) == pytest.approx(in_feet, rel=1e-13)


def test_suttons_turbine_power():
    """Eq. 10-18 (p. 389): P / m = eta cp T1 [1 - (p2/p1)^((k-1)/k)]."""
    gas = TurbineGas(temperature=900.0, cp=2700.0, gamma=1.13, pressure=6.0e6, pressure_ratio=18.0,
                     turbine_efficiency=0.6)
    work, _, _ = turbine_expansion(gas)
    assert work == pytest.approx(0.6 * 2700.0 * 900.0 * (1.0 - 18.0 ** (-0.13 / 1.13)), rel=1e-12)


@pytest.mark.parametrize("prandtl", [0.7, 1.0, 1.5])
def test_colburns_equation_in_suttons_form(prandtl):
    """Eq. 8-24 (p. 318): h = 0.023 c (m/A) Re^-0.2 Pr^-2/3. It has Pr^(1/3) where NASA TM-107318 has Pr^0.4."""
    cp, viscosity, flux, diameter = 3000.0, 2.0e-5, 4000.0, 2.0e-3
    state = CoolantState(density=50.0, enthalpy=0.0, cp=cp, viscosity=viscosity,
                         conductivity=cp * viscosity / prandtl)
    sutton = 0.023 * cp * flux * (flux * diameter / viscosity) ** -0.2 * prandtl ** (-2.0 / 3.0)
    assert colburn_coefficient(state, flux, diameter) / sutton == pytest.approx(prandtl ** (1.0 / 15.0), rel=1e-12)


@pytest.mark.parametrize("wall, ratio, within", [
    (160.0, 1.00, 0.02),        # a wall as cold as the gas: the two are one equation
    (316.0, 1.60, 0.10),
    (720.0, 2.40, 0.10),        # the RL10A-3-3A's throat
])
def test_how_far_the_coefficient_is_from_nasas_hydrogen_data(wall, ratio, within):
    """Why hydrogen has its own equation: NASA TN D-4332 p. 12, far from the inlet, on 158 K hydrogen at 60 bar."""
    pytest.importorskip("CoolProp.CoolProp")
    from rocketforge.application.analysis.fluid_property_provider import property_provider

    hydrogen = FluidCoolant(property_provider(), coolant_fluid("LH2"))
    bulk_temperature, pressure, flux, diameter = 158.0, 6.0e6, 3000.0, 2.5e-3
    bulk = hydrogen.state(bulk_temperature, pressure)
    film = hydrogen.state(0.5 * (bulk_temperature + wall), pressure)
    measured = (0.023 * bulk.conductivity / diameter * (bulk.cp * bulk.viscosity / bulk.conductivity) ** 0.4
                * (flux * diameter / bulk.viscosity) ** 0.8 * (wall / bulk_temperature) ** -0.57)
    assert colburn_coefficient(film, flux, diameter) / measured == pytest.approx(ratio, rel=within)
    assert heated_tube_coefficient(bulk, flux, diameter, wall / bulk_temperature, 1.0e9) == pytest.approx(measured, rel=1e-8)
