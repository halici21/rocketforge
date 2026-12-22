"""VAL-2: the heat-flux comparison's own rules (``VAL2_MEASURED_HEAT_FLUX.md`` §4-§6).

The runner is checked by hand on a made-up gas and on the stub chamber, so nothing here holds a value of the real
comparison. The last tests run the real chamber when CEA is installed, and assert structure only.
"""

from __future__ import annotations

import math

import pytest

from rocketforge.application.analysis import heat_flux_comparison as val2
from rocketforge.application.analysis import rl10_comparison as val1
from rocketforge.application.analysis.engine_cooling_service import hot_gas
from rocketforge.application.analysis.thermochemistry_provider import availability, propellant_named
from rocketforge.comparison import COMPARED
from rocketforge.comparison import schacht_quentmeyer as nasa
from rocketforge.engineering.heat_transfer import HotGas
from rocketforge.physics.thermochemistry import Phase

PSI = 0.45359237 * 9.80665 / 0.0254 ** 2
requires_cea = pytest.mark.skipif(not availability().usable, reason="NASA CEA is not installed")


def made_up(pressure: float, ratio: float) -> HotGas:
    """A gas that depends on the run, so that two runs cannot be mixed up."""
    return HotGas(pressure, 3000.0 + 50.0 * ratio, 2300.0, 1.2, 9.0e-5, 4000.0, 0.7)


def by_hand(gas: HotGas, area_ratio: float, supersonic: bool, wall: float) -> tuple[float, float, float]:
    """Bartz's Eqs. (49), (50) and (65), worked here: h, T_aw and q. Mach number by bisection on A/A*."""
    g = gas.gamma

    def excess(m: float) -> float:
        return (2.0 / (g + 1.0) * (1.0 + (g - 1.0) / 2.0 * m * m)) ** ((g + 1.0) / 2.0 / (g - 1.0)) / m - area_ratio

    low, high = (1.0, 9.0) if supersonic else (1e-3, 1.0)
    for _ in range(200):
        middle = 0.5 * (low + high)
        if (excess(middle) > 0.0) is supersonic:
            high = middle
        else:
            low = middle
    x = 1.0 + (g - 1.0) / 2.0 * low * low
    diameter = 5.0 * 0.0254
    sigma = 1.0 / ((0.5 * wall / gas.temperature * x + 0.5) ** 0.68 * x ** 0.12)
    h = (0.026 / diameter ** 0.2 * gas.viscosity ** 0.2 * gas.cp / gas.prandtl ** 0.6
         * (gas.pressure / gas.characteristic_velocity) ** 0.8 * 2.0 ** 0.1 * area_ratio ** -0.9 * sigma)
    driving = gas.temperature * (1.0 + gas.prandtl ** (1.0 / 3.0) * (x - 1.0)) / x
    return h, driving, h * (driving - wall)


@pytest.fixture(scope="module")
def outcome():
    return val2.run_heat_flux_comparison(gas_for=made_up)


def test_every_quantity_of_both_cases_is_compared_and_none_is_judged(outcome):
    assert outcome.refused == ()
    for found, case in ((outcome.along, nasa.AXIAL_PROFILE), (outcome.around, nasa.AROUND_THE_WALL)):
        assert found.case is case and found.not_observed == () and found.verdict == COMPARED
        assert {row.key for row in found.rows} == {q.key for q in case.quantities}


def test_each_station_along_the_wall_by_hand(outcome):
    """Its own side of the throat, its own area ratio and the wall temperature measured there."""
    rows = {row.key: row for row in outcome.along.rows}
    gas = made_up(967.0 * PSI, 83.5 / 16.5)
    for name, supersonic, ratio, wall in (("station_1", False, 4.64, 1126.0), ("station_2", False, 1.78, 1786.0),
                                          ("station_3", False, 1.0, 1630.0), ("station_4", True, 1.27, 1470.0),
                                          ("station_5", True, 3.33, 948.0)):
        h, _driving, q = by_hand(gas, ratio, supersonic, wall / 1.8)
        assert rows[f"heat_transfer_coefficient:{name}"].observed == pytest.approx(h, rel=1e-6), name
        assert rows[f"heat_flux:{name}"].observed == pytest.approx(q, rel=1e-6), name


def test_each_probe_around_the_wall_by_hand(outcome):
    rows = {row.key: row for row in outcome.around.rows}
    for key, reading, _ratio, probe in nasa.probe_keys():
        ratio = 4.64 if ":chamber:" in key else 1.0
        gas = made_up(reading.run.chamber_pressure * PSI, 100.0 / reading.run.percent_hydrogen - 1.0)
        h, driving, q = by_hand(gas, ratio, False, probe.wall_temperature)
        assert rows[f"heat_transfer_coefficient:{key}"].observed == pytest.approx(h, rel=1e-6), key
        assert rows[f"heat_flux:{key}"].observed == pytest.approx(q, rel=1e-6), key
        assert rows[f"adiabatic_wall_temperature:{key.rpartition(':')[0]}"].observed == pytest.approx(
            driving, rel=1e-6), key


def test_a_section_is_summed_over_its_six_probes(outcome):
    spread = val2.section_spread(outcome.around)
    assert set(spread) == {f"reading_{n}:{s}" for n in nasa.READINGS for s in nasa.SECTIONS}
    rows = {row.key: row for row in outcome.around.rows}
    for name, found in spread.items():
        flux = [row for key, row in rows.items() if key.startswith(f"heat_flux:{name}:")]
        assert len(flux) == 6
        ratios = [row.observed / row.reference - 1.0 for row in flux]
        assert (found.low, found.high) == (pytest.approx(min(ratios)), pytest.approx(max(ratios)))
        assert found.mean == pytest.approx(math.fsum(r.observed for r in flux) / math.fsum(r.reference for r in flux)
                                           - 1.0)
        assert found.low < found.mean < found.high


def test_the_reports_own_relation_with_0_026_is_the_printed_h_over_its_constant(outcome):
    """h is C times a group the report does not print; h (0.026/C) is that group with Bartz's constant."""
    rows = {row.key: row.observed for row in outcome.around.rows}
    ring = nasa.READINGS[27].throat.probes
    ratios = [rows[f"heat_transfer_coefficient:reading_27:throat:{p.angle}"]
              / (1e3 * p.coefficient / p.constant * 0.026) - 1.0 for p in ring]
    found = val2.section_spread(outcome.around)["reading_27:throat"]
    assert (found.relation_low, found.relation_high) == (pytest.approx(min(ratios)), pytest.approx(max(ratios)))


# --- the gas -------------------------------------------------------------------------------------------------------

def test_the_hydrogen_is_a_gas_at_the_stated_temperature(stub_gateway, stub_gas_constant):
    assert val2.GASEOUS_HYDROGEN.provider_names == {"cea": "H2"}
    gas = val2.burned_gas(20.0e5, 5.0)
    request, = stub_gateway.calls
    assert stub_gateway.transport_calls == [request]
    assert (request.fuel.temperature, request.fuel.phase) == (298.15, Phase.GAS)
    assert (request.oxidiser.temperature, request.oxidiser.phase) == (90.17, Phase.LIQUID)
    assert request.oxidiser.propellant.name == "LOX" and request.chamber_pressure == 20.0e5
    # the stub's chamber: 3000 + 100 O/F, cp 2000 + 10 O/F, frozen gamma cp/(cp - R)
    cp = 2050.0
    gamma = cp / (cp - stub_gas_constant)
    c_star = math.sqrt(stub_gas_constant * 3500.0 / gamma) * ((gamma + 1.0) / 2.0) ** ((gamma + 1.0) / 2.0
                                                                                       / (gamma - 1.0))
    assert (gas.pressure, gas.temperature, gas.cp, gas.prandtl, gas.viscosity) == (20.0e5, 3500.0, cp, 0.7, 1.0e-4)
    assert gas.gamma == pytest.approx(gamma, rel=1e-12)
    assert gas.characteristic_velocity == pytest.approx(c_star, rel=1e-9)


def test_with_liquid_hydrogen_it_is_exactly_the_gas_of_liq_9(stub_gateway):
    """The runner's gas and the concept's come from one chain; only the fuel differs."""
    _same_gas_as_the_concept()


@requires_cea
def test_with_liquid_hydrogen_it_is_exactly_the_gas_of_liq_9_in_cea():
    _same_gas_as_the_concept()


def _same_gas_as_the_concept() -> None:
    requirement, settings, _inputs = val1.stated_inputs()
    expected, why = hot_gas(val1.chain_basis(requirement, settings))
    assert expected is not None, why
    assert val2.burned_gas(requirement.chamber_pressure.value, requirement.mixture_ratio.value,
                           propellant_named("LH2").definition) == expected


# --- refusals ------------------------------------------------------------------------------------------------------

def test_with_no_chamber_provider_both_cases_say_so(absent_gateway):
    out = val2.run_heat_flux_comparison()
    assert (out.along, out.around) == (None, None)
    assert out.refused == ("along the chamber: NASA CEA unavailable", "around the chamber: NASA CEA unavailable")


def test_a_run_the_provider_cannot_solve_stops_only_its_own_case(stub_gateway):
    stub_gateway.fail_at = (round(nasa.READINGS[34].run.oxidiser_fuel_ratio, 6),)
    out = val2.run_heat_flux_comparison()
    assert out.along is not None and out.around is None
    assert out.refused == ("around the chamber: the chamber has no solution",)


def test_a_gas_colder_than_the_measured_wall_is_refused_and_not_raised():
    out = val2.run_heat_flux_comparison(gas_for=lambda p, _of: HotGas(p, 800.0, 2300.0, 1.2, 9.0e-5, 4000.0, 0.7))
    assert (out.along, out.around) == (None, None)
    assert all("does not heat the wall" in text for text in out.refused) and len(out.refused) == 2


# --- the real one --------------------------------------------------------------------------------------------------

@requires_cea
def test_the_real_comparison_runs_both_cases_and_judges_none():
    out = val2.run_heat_flux_comparison()
    assert out.refused == ()
    for found in (out.along, out.around):
        assert found.verdict == COMPARED and found.not_observed == ()
        assert all(math.isfinite(row.observed) and row.observed > 0.0 for row in found.rows)
    assert len(val2.section_spread(out.around)) == 10


@requires_cea
def test_gaseous_hydrogen_burns_hotter_than_liquid():
    liquid = propellant_named("LH2").definition
    assert val2.burned_gas(20.0e5, 5.4).temperature > val2.burned_gas(20.0e5, 5.4, liquid).temperature
