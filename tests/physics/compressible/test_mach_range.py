"""At the end of the Mach range an inversion refuses in the words of the quantity.

Before, each of these let the root finder's own ``BracketError`` through, about
"f(a) and f(b)", to whoever had typed an area ratio or a turning angle.
"""

from __future__ import annotations

import pytest

from rocketforge.core.errors import BracketError, DomainError
from rocketforge.physics.compressible import (
    fanno, isentropic, normal_shock, nozzle, prandtl_meyer, rayleigh)
from rocketforge.physics.compressible.gas import PerfectGas
from rocketforge.physics.compressible.types import FlowBranch

GAS = PerfectGas(gamma=1.4, gas_constant=287.0)
SUB, SUP = FlowBranch.SUBSONIC, FlowBranch.SUPERSONIC

BEYOND = [
    ("A/A*", "below", lambda: isentropic.mach_from_area_ratio(1.0e6, GAS, SUB)),
    ("A/A*", "above", lambda: isentropic.mach_from_area_ratio(1.0e8, GAS, SUP)),
    ("4 f L*/D", "below", lambda: fanno.mach_from_friction_parameter(1.0e13, GAS, SUB)),
    ("4 f L*/D", "above", lambda: fanno.mach_from_friction_parameter(
        fanno.friction_parameter_limit(GAS) - 1.0e-5, GAS, SUP)),
    ("T0/T0*", "below", lambda: rayleigh.mach_from_stagnation_temperature_ratio(1.0e-13, GAS, SUB)),
    ("T0/T0*", "above", lambda: rayleigh.mach_from_stagnation_temperature_ratio(
        rayleigh.stagnation_temperature_ratio_limit(GAS) + 1.0e-5, GAS, SUP)),
    ("Prandtl-Meyer", "above", lambda: prandtl_meyer.mach_from_nu(
        prandtl_meyer.nu_max(GAS) - 0.01, GAS)),
    ("p02/p01", "above", lambda: normal_shock.mach_upstream_from_stagnation_pressure_ratio(
        1.0e-30, GAS)),
]


@pytest.mark.parametrize("quantity,side,invert", BEYOND, ids=[f"{q}-{s}" for q, s, _ in BEYOND])
def test_beyond_the_mach_range_the_refusal_names_the_quantity(quantity, side, invert):
    with pytest.raises(DomainError) as caught:
        invert()
    message = str(caught.value)
    assert quantity in message and f"Mach number {side} " in message
    assert "f(a)" not in message
    assert isinstance(caught.value.__cause__, BracketError)


@pytest.mark.parametrize("invert,forward,value", [
    (lambda v: isentropic.mach_from_area_ratio(v, GAS, SUB),
     lambda m: isentropic.area_ratio(m, GAS), 5.7e5),
    (lambda v: isentropic.mach_from_area_ratio(v, GAS, SUP),
     lambda m: isentropic.area_ratio(m, GAS), 4.0e7),
    (lambda v: fanno.mach_from_friction_parameter(v, GAS, SUB),
     lambda m: fanno.friction_parameter(m, GAS), 7.0e11),
    (lambda v: rayleigh.mach_from_stagnation_temperature_ratio(v, GAS, SUB),
     lambda m: rayleigh.stagnation_temperature_ratio(m, GAS), 1.0e-11),
])
def test_just_inside_the_range_the_answer_still_reproduces_the_input(invert, forward, value):
    """1e-3: at Mach 1e-6 the absolute Mach tolerance, 1e-10, is 1e-4 of the answer."""
    assert float(forward(invert(value).unwrap())) == pytest.approx(value, rel=1.0e-3)


@pytest.mark.parametrize("deficit", [1.0e-13, 1.0e-14, 1.0e-15])
def test_a_nozzle_with_almost_no_pressure_difference_is_refused_in_words(deficit):
    from rocketforge.physics.compressible.geometry import AreaDistribution
    geometry = AreaDistribution.conical(throat_area=1.0e-3, area_ratio=4.0)
    with pytest.raises(DomainError, match="needs a Mach number below"):
        nozzle.solve(geometry, nozzle.NozzleOperating(1.0e5, 1.0e5 * (1.0 - deficit)), GAS)
