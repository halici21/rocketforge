"""LIQ-13: the pure relations of the energy and pressure at the injector (``LIQ13_ENERGY_CLOSURE.md`` §3, §5)."""

from __future__ import annotations

import math

import pytest

from rocketforge.engineering.chamber_geometry import combustion_pressure_ratio
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle import chamber_enthalpy_gain, mixed_enthalpy_gain
from rocketforge.engineering.propellants import PRODUCTION_FLUID_MAPPING
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio
from rocketforge.physics.fluids import HYDROGEN, METHANE, OXYGEN, PARAHYDROGEN


def rayleigh(mach: float, gamma: float) -> float:
    """p0/p0* of heated flow in a constant-area duct: the textbook form, worked apart from the module."""
    return ((gamma + 1.0) / (1.0 + gamma * mach ** 2)
            * (2.0 / (gamma + 1.0) * (1.0 + (gamma - 1.0) / 2.0 * mach ** 2)) ** (gamma / (gamma - 1.0)))


def test_the_pressure_loss_meets_nasas_printed_finite_area_case():
    """NASA TM-100785 Table III: O2/H2, Ac/At 1.58, 4.9149 over 5.3317 MPa, gamma_s 1.1447 in the chamber."""
    assert combustion_pressure_ratio(1.1447, 1.58) == pytest.approx(4.9149 / 5.3317, rel=1e-4)


@pytest.mark.parametrize("gamma", [1.12, 1.2, 1.3])
@pytest.mark.parametrize("contraction", [1.3, 2.0, 4.27, 10.0])
def test_the_pressure_loss_is_rayleighs(gamma, contraction):
    mach = mach_from_area_ratio(contraction, PerfectGas(gamma), FlowBranch.SUBSONIC).value
    assert combustion_pressure_ratio(gamma, contraction) == pytest.approx(
        rayleigh(mach, gamma) / rayleigh(0.0, gamma), rel=1e-12)


def test_the_loss_grows_as_the_chamber_narrows_and_vanishes_when_it_is_wide():
    ratios = [combustion_pressure_ratio(1.2, c) for c in (1.0, 1.5, 3.0, 6.0, 30.0, 300.0)]
    assert ratios == sorted(ratios) and ratios[-1] < 1.0
    assert 1.0 - ratios[-1] < 1e-5
    # a throatless chamber burns to M = 1
    assert ratios[0] == pytest.approx(1.1 ** 6 / 2.2, rel=1e-12)


@pytest.mark.parametrize("contraction", [0.99, 0.0, float("nan"), float("inf")])
def test_a_contraction_ratio_below_one_is_refused(contraction):
    with pytest.raises(ValueError, match="contraction ratio"):
        combustion_pressure_ratio(1.2, contraction)


def test_the_chamber_gains_heat_and_net_shaft_work():
    assert chamber_enthalpy_gain(8.0e6, 0.0, 16.0) == 5.0e5
    assert chamber_enthalpy_gain(8.0e6, -1.6e5, 16.0) == pytest.approx(4.9e5, rel=1e-15)
    assert chamber_enthalpy_gain(0.0, 3.2e5, 16.0) == 2.0e4
    for bad in ((-1.0, 0.0, 16.0), (1.0, float("nan"), 16.0), (1.0, 0.0, 0.0), (1.0, 0.0, -2.0),
                (float("inf"), 0.0, 1.0)):
        with pytest.raises(ValueError):
            chamber_enthalpy_gain(*bad)


def test_streams_mix_by_mass():
    assert mixed_enthalpy_gain([(3.0, 100.0), (1.0, 900.0)]) == 300.0
    assert mixed_enthalpy_gain([(2.0, -50.0)]) == -50.0
    for bad in ([], [(0.0, 1.0)], [(1.0, 1.0), (-1.0, 1.0)], [(1.0, math.inf)]):
        with pytest.raises(ValueError):
            mixed_enthalpy_gain(bad)


def test_a_jacket_heats_parahydrogen_and_the_frozen_table_is_as_it_was():
    assert coolant_fluid("LH2") is PARAHYDROGEN and PARAHYDROGEN is not HYDROGEN
    assert PRODUCTION_FLUID_MAPPING.require("LH2").fluid is HYDROGEN
    assert coolant_fluid("LOX") is OXYGEN and coolant_fluid("LCH4") is METHANE
    assert coolant_fluid("RP-1") is None and coolant_fluid("MMH") is None
    assert PARAHYDROGEN.molar_mass == HYDROGEN.molar_mass and PARAHYDROGEN.formula == "H2"
