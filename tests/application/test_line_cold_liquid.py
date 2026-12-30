"""A cold liquid above its critical pressure flows through a line like any other liquid."""

from __future__ import annotations

from dataclasses import replace

import pytest

from rocketforge.application.analysis import line_service as service

if not service.availability().is_usable:
    pytest.skip("CoolProp is not installed in this environment", allow_module_level=True)

HYDROGEN = service.LineCase(fluid_name="HYDROGEN", temperature=21.0, pressure=12.0e5, mass_flow=1.0,
                            length=2.0, inner_diameter=0.05, absolute_roughness=1.5e-6)


def test_hydrogen_is_solved_on_both_sides_of_its_critical_pressure():
    """12.86 bar. The viscosity range the line accepts goes on to 30 bar."""
    below, above = (service.solve_case(replace(HYDROGEN, pressure=p)) for p in (12.0e5, 14.0e5))
    assert below.result is not None and above.result is not None, above.message
    assert above.result.major_pressure_drop == pytest.approx(below.result.major_pressure_drop, rel=0.01)


@pytest.mark.parametrize("fluid,temperature", [("OXYGEN", 90.0), ("METHANE", 112.0)])
def test_above_the_viscosity_range_the_reason_is_the_viscosity(fluid, temperature):
    """It used to say "supercritical ... this fluid is a liquid above" a pressure it was above."""
    outcome = service.solve_case(replace(HYDROGEN, fluid_name=fluid, temperature=temperature,
                                         pressure=60.0e5))
    assert outcome.kind == "outside_transport_envelope"
    assert "viscosity is validated over" in outcome.message
