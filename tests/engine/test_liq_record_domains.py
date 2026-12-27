"""V2: the domain of every stated input of an engine concept, just inside and just outside of each limit.

The domains are written here by hand from the design records, and not read from the tables they check.
"""

from __future__ import annotations

import math
from dataclasses import fields

import pytest

from rocketforge.engine.contour import ContourInputs
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.cooling_channel import ChannelInputs
from rocketforge.engine.envelope import EnvelopeInputs
from rocketforge.engine.power import PowerInputs
from rocketforge.engine.turbopump import TurbopumpInputs

E = 1.0e-3
RIGHT = math.pi / 2.0
#: domain -> (accepted, refused)
POSITIVE = ((E, 1.0e9), (0.0, -E))
ZERO_OR_MORE = ((0.0, E), (-E,))
SHARE = ((E, 1.0), (0.0, 1.0 + E))
ABOVE_ONE = ((1.0 + E, 50.0), (1.0, 1.0 - E))
ONE_OR_MORE = ((1.0, 1.0 + E), (1.0 - E,))
WHOLE = ((1.0, 2.0, 300.0), (0.0, 1.0 - E, 1.0 + E, 1.5))
ANGLE = ((E, RIGHT - E), (0.0, RIGHT, RIGHT + E))
ANGLE_OR_ZERO = ((0.0, E, RIGHT - E), (-E, RIGHT, RIGHT + E))

DOMAINS = {
    PowerInputs: {
        **dict.fromkeys(("oxidiser_inlet_pressure", "fuel_inlet_pressure", "drive_mixture_ratio", "drive_pressure",
                         "temperature_limit", "gas_temperature", "gas_cp", "oxidiser_mixture_ratio"), POSITIVE),
        **dict.fromkeys(("oxidiser_pump_efficiency", "fuel_pump_efficiency", "mechanical_efficiency",
                         "turbine_efficiency", "preburner_share", "preburner_drop",
                         "oxidiser_turbine_efficiency"), SHARE),
        "turbine_pressure_ratio": ABOVE_ONE, "gas_gamma": ABOVE_ONE, "exhaust_impulse": ZERO_OR_MORE},
    CoolingInputs: {
        **dict.fromkeys(("wall_temperature", "throat_curvature", "inlet_temperature", "inlet_pressure",
                         "temperature_limit", "coolant_cp", "bartz_factor"), POSITIVE),
        "cooled_area_ratio": ONE_OR_MORE, "diverging_half_angle": ANGLE, "coolant_share": SHARE},
    ContourInputs: {"upstream_radius": ZERO_OR_MORE, "downstream_radius": ZERO_OR_MORE,
                    "initial_angle": ANGLE, "exit_angle": ANGLE_OR_ZERO},
    EnvelopeInputs: {"nozzle_half_angle": ANGLE, "bell_fraction": POSITIVE,
                     "forward_length": ZERO_OR_MORE, "radial_allowance": ZERO_OR_MORE},
    ChannelInputs: {
        **dict.fromkeys(("rib", "chamber_depth", "throat_depth", "end_depth", "wall_thickness", "wall_conductivity",
                         "wall_limit", "coolant_density", "coolant_viscosity", "coolant_conductivity"), POSITIVE),
        "inlet_area_ratio": ABOVE_ONE, "channels": WHOLE, "roughness": ZERO_OR_MORE},
    TurbopumpInputs: {
        **{f"{side}_{key}": WHOLE if key == "stages" else POSITIVE for side in ("oxidiser", "fuel")
           for key in ("speed", "stages", "head_coefficient", "inlet_temperature", "suction_limit")},
        **dict.fromkeys(("turbine_speed", "turbine_diameter", "oxidiser_turbine_speed",
                         "oxidiser_turbine_diameter"), POSITIVE)},
}
#: Choices, not numbers.
NOT_NUMBERS = {"coolant", "shape", "route"}


@pytest.mark.parametrize("record", DOMAINS, ids=lambda r: r.__name__)
def test_every_number_a_record_holds_has_a_domain_here(record):
    assert {f.name for f in fields(record)} - NOT_NUMBERS == set(DOMAINS[record])


@pytest.mark.parametrize("record, key", [(r, k) for r, keys in DOMAINS.items() for k in keys],
                         ids=lambda x: x if isinstance(x, str) else x.__name__)
def test_an_input_is_refused_outside_its_domain_and_only_there(record, key):
    accepted, refused = DOMAINS[record][key]
    # a stated gas comes as a set
    others = {"gas_temperature": 900.0, "gas_cp": 2500.0, "gas_gamma": 1.3} if key.startswith("gas_") else {}

    def named(value):
        return [field for _code, field, _message in record(**{**others, key: value}).issues()]

    for value in accepted:
        assert key not in named(value), value
    for value in (*refused, math.nan, math.inf, -math.inf):
        assert key in named(value), value
