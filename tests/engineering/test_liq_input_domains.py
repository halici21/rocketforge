"""V2: every engine relation takes its whole stated domain, and nothing outside it.

One table states the domain of each input. Just inside a limit the relation has
to answer; at an open limit, beyond a closed one, and for a value that is not a
finite number, it has to refuse. A guard that drifts from its documented limit
fails here even where every ordinary case still passes (``V2_TEST_AUDIT.md`` §4).
"""

from __future__ import annotations

import math
import re

import pytest

from rocketforge.core.errors import InvalidGammaError
from rocketforge.core.result import Solution
from rocketforge.engineering.chamber_geometry import nozzle_length, pressure_loss, relations
from rocketforge.engineering.heat_transfer import bartz, channel, coolant, routes
from rocketforge.engineering.injector import hydraulics, pressure_budget
from rocketforge.engineering.nozzle_contour import axisymmetric, wall
from rocketforge.engineering.power_cycle import closed_cycle, compression, energy, expansion, gas_generator
from rocketforge.engineering.turbomachinery import similarity, vapour
from rocketforge.physics.compressible import PerfectGas
from rocketforge.physics.fluids import METHANE
from test_liq_unit_scaling import (  # noqa: E402
    SI,
    Fluid,
    IdealCoolant,
    ahead,
    bell,
    hot_gas,
    laid,
    metal,
    throat,
)

INF = math.inf
#: (lower limit, the limit itself is allowed, upper limit, the limit itself is allowed)
POSITIVE, NOT_NEGATIVE, ABOVE_ONE = (0.0, False, INF, False), (0.0, True, INF, False), (1.0, False, INF, False)
SHARE, ACUTE, FROM_ONE = (0.0, False, 1.0, True), (0.0, False, math.pi / 2.0, False), (1.0, True, INF, False)

GAS, THROAT = hot_gas(SI), throat(SI)


def _outlet(**k):
    return coolant.coolant_outlet(Fluid(SI), METHANE, inlet_temperature=110.0, inlet_pressure=2.0e7,
                                  outlet_pressure=1.5e7, **k)


def _march(**k):
    return channel.march_channel(GAS, THROAT, laid(SI), metal(SI), IdealCoolant(SI), **k)


def _passes(route, cooled_area_ratio, inlet_area_ratio):
    return routes.channel_passes(
        ahead(SI), bell(SI), route=route, channels=240, depths=routes.ChannelDepths(3e-3, 2e-3, 5e-3),
        cooled_area_ratio=cooled_area_ratio, inlet_area_ratio=inlet_area_ratio, nodes=2)


def _one_pass(cooled_area_ratio):
    return _passes(routes.ChannelRoute.FROM_NOZZLE, cooled_area_ratio, None)


def _pass_and_a_half(inlet_area_ratio):
    return _passes(routes.ChannelRoute.PASS_AND_A_HALF, 6.0, inlet_area_ratio)


def _cone_flow(length):
    return axisymmetric.march_nozzle(PerfectGas(1.2), lambda x: 1.0 + 0.27 * x, lambda x: 0.27, length, cells=4)


def _balance(**k):
    pump = gas_generator.PumpBranch(200.0, 80e5, 1141.0, 0.7)
    gas = gas_generator.TurbineGas(900.0, 2700.0, 1.2, 50e5, 20.0, 0.6)
    return gas_generator.close_balance(pump, pump, gas=gas, **k)


def _loop(mechanical_efficiency):
    turbine = closed_cycle.LoopTurbine(100.0, 800.0, 3000.0, 1.3, 0.7, 1.0e7)
    pump = closed_cycle.PumpStage(20.0, 400.0, 0.7, 3.0e5, (closed_cycle.Demand(2.0e6, 1.15),))
    return closed_cycle.solve_loop((turbine,), ((pump,),), mechanical_efficiency)


def _pump(**k):
    return compression.fluid_compression(Fluid(SI, stiff=True), METHANE, inlet_temperature=112.0,
                                         inlet_pressure=5.0e5, **k)


def _turbine(**k):
    return expansion.fluid_expansion(Fluid(SI), METHANE, inlet_temperature=400.0, inlet_pressure=2.0e7, **k)


HOT = dict(pressure=1e7, temperature=3500.0, characteristic_velocity=1800.0, gamma=1.2, viscosity=1.1e-4,
           cp=2400.0, prandtl=0.67)
SIZING = hydraulics.orifice_sizing(200.0, 1141.0, 2.0e6, 0.8).value

#: relation -> (a case that works, the domain of each of its inputs)
TABLE = {
    nozzle_length.conical_nozzle_length: (
        (0.1, 25.0, 0.3), (POSITIVE, ABOVE_ONE, ACUTE)),
    nozzle_length.bell_nozzle_length: ((0.1, 25.0, 0.8), (POSITIVE, ABOVE_ONE, POSITIVE)),
    pressure_loss.combustion_pressure_ratio: ((1.2, 3.0), (ABOVE_ONE, FROM_ONE)),
    relations.cylindrical_conical_chamber: (
        (0.01, 1.0, 4.0, 0.5), (POSITIVE, POSITIVE, ABOVE_ONE, ACUTE)),
    bartz.HotGas: (HOT, {n: POSITIVE for n in HOT if n != "gamma"} | {"gamma": ABOVE_ONE}),
    bartz.Throat: ((0.2, 0.15), (POSITIVE, POSITIVE)),
    bartz.heat_flux: ((1.5, GAS, THROAT, 800.0), (None, None, None, POSITIVE)),
    bartz.wall_heat: (
        dict(gas=GAS, throat=THROAT, wall_temperature=800.0, contraction_ratio=3.0,
             converging_half_angle=0.4, cylinder_length=0.3, cooled_area_ratio=6.0, diverging_half_angle=0.26),
        dict(contraction_ratio=ABOVE_ONE, converging_half_angle=ACUTE, cylinder_length=NOT_NEGATIVE,
             cooled_area_ratio=FROM_ONE, diverging_half_angle=ACUTE)),
    channel.ConstantCoolant: ((400.0, 3500.0, 1e-4, 0.15), (POSITIVE,) * 4),
    channel.ChannelWall: ((1e-3, 8e-4, 300.0, 1e-5), (POSITIVE, POSITIVE, POSITIVE, NOT_NEGATIVE)),
    _march: (dict(coolant_flow=4.0, inlet_temperature=60.0, inlet_pressure=1.5e7, gas_side_factor=1.0),
             dict.fromkeys(("coolant_flow", "inlet_temperature", "inlet_pressure", "gas_side_factor"), POSITIVE)),
    _outlet: (dict(heat_per_mass=5.0e5), dict(heat_per_mass=POSITIVE)),
    routes.ChannelDepths: ((3e-3, 2e-3, 5e-3), (POSITIVE,) * 3),
    _one_pass: ((6.0,), (FROM_ONE,)),
    _pass_and_a_half: ((3.0,), ((1.0, False, 6.0, False),)),
    hydraulics.orifice_sizing: ((200.0, 1141.0, 2e6, 0.8), (POSITIVE, POSITIVE, POSITIVE, SHARE)),
    hydraulics.holes_from_diameter: ((SIZING, 1.7e-3), (None, POSITIVE)),
    hydraulics.dynamic_head: ((200.0, 1141.0, 0.15), (POSITIVE,) * 3),
    pressure_budget.BudgetTerm: (("a", "a", pressure_budget.TermStatus.RESOLVED, 1e7),
                                 (None, None, None, NOT_NEGATIVE)),
    _cone_flow: ((1.0,), (POSITIVE,)),
    wall.conical_wall: ((0.1, 25.0, 0.3, 0.4), (POSITIVE, ABOVE_ONE, ACUTE, NOT_NEGATIVE)),
    wall.bell_wall: ((0.1, 25.0, 0.8, 0.4, 0.55, 0.15),
                     (POSITIVE, ABOVE_ONE, POSITIVE, NOT_NEGATIVE, ACUTE, (0.0, True, math.pi / 2.0, False))),
    wall.converging_wall: ((0.1, 0.03, 3.0, 0.45, 1.5),
                           (POSITIVE, POSITIVE, ABOVE_ONE, ACUTE, NOT_NEGATIVE)),
    closed_cycle.LoopTurbine: ((100.0, 800.0, 3000.0, 1.3, 0.7, 1e7),
                               (POSITIVE, POSITIVE, POSITIVE, ABOVE_ONE, SHARE, POSITIVE)),
    closed_cycle.PumpStage: ((150.0, 400.0, 0.7, 3e5, (closed_cycle.Demand(2e6),)),
                             (POSITIVE, POSITIVE, SHARE, POSITIVE, None)),
    _loop: ((0.98,), (SHARE,)),
    closed_cycle.staged_split: ((300.0, 100.0, 0.5, 0.8), (POSITIVE, POSITIVE, POSITIVE, SHARE)),
    closed_cycle.full_flow_split: ((300.0, 100.0, 0.5, 40.0),
                                   (POSITIVE, POSITIVE, (0.0, False, 3.0, False), (3.0, False, INF, False))),
    _pump: (dict(discharge_pressure=2e7, efficiency=0.7),
            dict(discharge_pressure=(5.0e5, False, INF, False), efficiency=SHARE)),
    _turbine: (dict(exit_pressure=8e6, efficiency=0.7),
               dict(exit_pressure=(0.0, False, 2.0e7, False), efficiency=SHARE)),
    energy.chamber_enthalpy_gain: ((8e6, 1e6, 16.0), (NOT_NEGATIVE, None, POSITIVE)),
    gas_generator.pump_head: ((80e5, 1141.0), (POSITIVE, POSITIVE)),
    gas_generator.PumpBranch: ((200.0, 80e5, 1141.0, 0.7), (POSITIVE, POSITIVE, POSITIVE, SHARE)),
    gas_generator.TurbineGas: ((900.0, 2700.0, 1.2, 5e6, 20.0, 0.6),
                               (POSITIVE, POSITIVE, ABOVE_ONE, POSITIVE, ABOVE_ONE, SHARE)),
    _balance: (dict(drive_mixture_ratio=0.4, mechanical_efficiency=0.98),
               dict(drive_mixture_ratio=POSITIVE, mechanical_efficiency=SHARE)),
    gas_generator.dumped_exhaust_impulse: ((300.0, 280.0, 100.0, 6.0),
                                           (POSITIVE, POSITIVE, NOT_NEGATIVE, NOT_NEGATIVE)),
    similarity.net_positive_suction_head: ((3e5, 1e5, 70.0), ((1e5, False, INF, False),
                                                             (0.0, True, 3e5, False), POSITIVE)),
    similarity.specific_speed: ((3000.0, 0.04, 5000.0), (POSITIVE,) * 3),
    similarity.specific_speed_si: ((3000.0, 0.04, 5000.0), (POSITIVE,) * 3),
    similarity.suction_specific_speed: ((3000.0, 0.04, 50.0), (POSITIVE,) * 3),
    similarity.speed_at_suction_limit: ((20000.0, 0.04, 50.0), (POSITIVE,) * 3),
    similarity.tip_speed: ((5000.0, 0.5), (POSITIVE,) * 2),
    similarity.impeller_diameter: ((300.0, 3000.0), (POSITIVE,) * 2),
    similarity.pitch_line_velocity: ((3000.0, 0.15), (POSITIVE,) * 2),
    similarity.spouting_velocity: ((2.9e5,), (POSITIVE,)),
    vapour.vapour_pressure: ((Fluid(SI, stiff=True), METHANE, 112.0, 5e6), (None, None, POSITIVE, POSITIVE)),
}

#: Inside the domain of the input, yet another part of the relation has nothing to give there. The refusal
#: then has to be that other one, which the message shows.
ELSEWHERE = {
    ("cylindrical_conical_chamber", 1): "CONVERGING_SECTION", ("cylindrical_conical_chamber", 3): "CONVERGING_SECTION",
    ("march", "coolant_flow"): "above|Reynolds", ("march", "inlet_temperature"): "speed of sound|Reynolds|whole",
    ("march", "inlet_pressure"): "two-phase", ("holes_from_diameter", 1): "never",
    ("conical_wall", 1): "throat arc alone", ("conical_wall", 2): "throat arc alone",
    ("bell_wall", 1): "throat arc alone", ("bell_wall", 2): "canted", ("bell_wall", 4): "canted|throat arc",
    ("bell_wall", 5): "canted", ("converging_wall", 1): "larger than L",
    ("converging_wall", 2): "wider than the chamber", ("converging_wall", 3): "larger than L|wider",
    ("loop", 0): "short of power", ("full_flow_split", 0): "must lie between", ("full_flow_split", 1): "must lie between",
    ("vapour_pressure", 3): "is a gas",
}

ROWS = [pytest.param(relation, key, domain, id=f"{relation.__name__.strip('_')}-{key}")
        for relation, (case, domains) in TABLE.items()
        for key, domain in (domains.items() if isinstance(domains, dict) else enumerate(domains))
        if domain is not None]


def _ask(relation, key, value):
    """The relation's answer with one input replaced: ``None``, or the text of its refusal."""
    case = TABLE[relation][0]
    try:
        answer = (relation(**{**case, key: value}) if isinstance(case, dict)
                  else relation(*case[:key], value, *case[key + 1:]))
    except (ValueError, InvalidGammaError) as error:
        return str(error)
    if isinstance(answer, Solution) and answer.value is None:
        return " ".join(f"{d.code} {d.message}" for d in answer.diagnostics)
    return None


def _answered(relation, key, value):
    """Answered, or stopped by the arithmetic instead of by a guard."""
    refusal = _ask(relation, key, value)
    return refusal is None or "math domain" in refusal or "cannot convert" in refusal


@pytest.mark.parametrize("relation, key, domain", ROWS)
def test_nothing_outside_the_domain_is_answered(relation, key, domain):
    low, low_allowed, high, high_allowed = domain
    outside = [math.nan, INF, -INF, low - 0.5]
    outside += [] if low_allowed else [low]
    outside += [] if math.isinf(high) else [high * 1.0001] + ([] if high_allowed else [high])
    assert _ask(relation, key, TABLE[relation][0][key]) is None
    assert [v for v in outside if _answered(relation, key, v)] == []


@pytest.mark.parametrize("relation, key, domain", ROWS)
def test_the_domain_reaches_its_limits(relation, key, domain):
    low, low_allowed, high, high_allowed = domain
    inside = [low if low_allowed else low + 0.02 * (1.0 if low == 0.0 else 0.1 * low)]
    inside += [] if math.isinf(high) else [high if high_allowed else high * (1.0 - 1.0e-3)]
    for value in inside:
        refusal = _ask(relation, key, value)
        expected = ELSEWHERE.get((relation.__name__.strip("_"), key))
        assert refusal is None or (expected and re.search(expected, refusal)), (value, refusal)
