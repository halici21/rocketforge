"""LIQ-13: NASA CEA with propellants that bring more enthalpy than they are stored at (§3.1, §4)."""

from __future__ import annotations

import numpy as np
import pytest

from rocketforge.engineering.chamber_geometry import combustion_pressure_ratio
from rocketforge.physics.thermochemistry import (
    ChamberEquilibriumRequest,
    ExpansionMode,
    MixtureRatio,
    PropellantStream,
)
from rocketforge.providers.cea import LIQUID_HYDROGEN, LIQUID_METHANE, LOX, check_availability
from rocketforge.providers.cea.errors import CEAMappingError
from rocketforge.providers.cea_liquid import CEALiquidProvider, RocketExpansion

requires_cea = pytest.mark.skipif(not check_availability().is_usable,
                                  reason="NASA CEA provider unavailable")


def request(fuel=LIQUID_HYDROGEN, ratio=5.0, pressure=3.3e6):
    def stream(p):
        return PropellantStream(p, p.reference_temperature, phase=p.reference_phase)
    return ChamberEquilibriumRequest(fuel=stream(fuel), oxidiser=stream(LOX),
                                     oxidiser_fuel_ratio=MixtureRatio(ratio),
                                     chamber_pressure=pressure)


def test_an_expansion_without_a_number_is_refused():
    good = dict(chamber_temperature=3300.0, characteristic_velocity=2300.0, impulse_vacuum=4400.0)
    assert RocketExpansion(**good).impulse_vacuum == 4400.0
    for key in good:
        for bad in (0.0, -1.0, float("nan"), float("inf")):
            with pytest.raises(CEAMappingError, match=key):
                RocketExpansion(**{**good, key: bad})


@requires_cea
def test_a_solve_that_did_not_converge_gives_no_expansion(monkeypatch):
    """CEA leaves numbers in the solution either way; only its flag says what they are."""
    import types

    import cea

    provider, asked = CEALiquidProvider(), request()
    assert provider.rocket_expansion(asked, area_ratio=40.0, frozen=False) is not None

    class Unfinished:
        def __init__(self, solver):
            self.solver_side = cea.RocketSolution(solver)
            self.converged = False

        def __getattr__(self, name):
            return getattr(self.solver_side, name)

    class Solver:
        def __init__(self, *args, **kwargs):
            self.real = cea.RocketSolver(*args, **kwargs)

        def solve(self, solution, *args, **kwargs):
            self.real.solve(solution.solver_side, *args, **kwargs)

    fake = types.SimpleNamespace(**{n: getattr(cea, n) for n in dir(cea) if not n.startswith("__")})
    fake.RocketSolver, fake.RocketSolution = Solver, lambda solver: Unfinished(solver.real)
    monkeypatch.setattr(CEALiquidProvider, "_cea", lambda _self: fake)
    assert provider.rocket_expansion(asked, area_ratio=40.0, frozen=False) is None


@requires_cea
def test_no_gain_is_the_frozen_solve_bit_for_bit():
    provider, asked = CEALiquidProvider(), request()
    plain, heated = provider.solve_chamber(asked), provider.solve_chamber_heated(asked, 0.0)
    assert heated.status is plain.status
    for name in ("temperature", "gamma", "cp_frozen", "gamma_frozen", "molar_mass", "enthalpy"):
        assert getattr(heated.value, name) == getattr(plain.value, name), name
    for mode, frozen in ((ExpansionMode.EQUILIBRIUM, False), (ExpansionMode.FROZEN, True)):
        oracle = provider.rocket_oracle(asked, area_ratio=40.0, expansion_mode=mode)
        found = provider.rocket_expansion(asked, area_ratio=40.0, frozen=frozen)
        assert (found.characteristic_velocity, found.impulse_vacuum) == (
            oracle.c_star, oracle.specific_impulse_vacuum)


@requires_cea
def test_the_gain_enters_the_chamber_state_as_enthalpy():
    provider, asked, gain = CEALiquidProvider(), request(), 4.0e5
    cold, hot = provider.solve_chamber(asked).value, provider.solve_chamber_heated(asked, gain).value
    assert hot.enthalpy - cold.enthalpy == pytest.approx(gain, rel=1e-5)
    assert hot.temperature > cold.temperature
    # the expansion starts from the same chamber
    found = provider.rocket_expansion(asked, area_ratio=40.0, frozen=False, enthalpy_gain=gain)
    assert found.chamber_temperature == pytest.approx(hot.temperature, rel=1e-6)


@requires_cea
def test_liquid_hydrogen_heated_to_298_k_is_gaseous_hydrogen():
    """CEA's own gaseous H2 reactant has zero enthalpy at 298.15 K, so the two routes must agree."""
    import cea

    from rocketforge.providers.cea.mapping import build_chamber_input
    from rocketforge.providers.cea.units import pressure_to_bar

    provider, ratio, asked = CEALiquidProvider(), 5.0, request()
    built = build_chamber_input(asked)
    reactants = cea.Mixture(["H2", "O2(L)"])
    solver = cea.RocketSolver(cea.Mixture(list(built.product_species)), reactants=reactants)
    solution = cea.RocketSolution(solver)
    weights = reactants.of_ratio_to_weights(np.array([0.0, 1.0]), np.array([1.0, 0.0]), ratio)
    enthalpy = reactants.calc_property(cea.ENTHALPY, weights, [298.15, 90.17])
    solver.solve(solution, weights, pressure_to_bar(asked.chamber_pressure), supar=40.0,
                 hc=enthalpy / cea.R)
    # what liquid hydrogen lacks at its reference state, J/mol over kg/mol, per kg of mixture
    gain = 9012.0 / 2.01588e-3 / (1.0 + ratio)
    found = provider.rocket_expansion(asked, area_ratio=40.0, frozen=False, enthalpy_gain=gain)
    assert found.characteristic_velocity == pytest.approx(float(solution.c_star[0]), rel=1e-5)
    assert found.impulse_vacuum == pytest.approx(float(solution.Isp_vacuum[-1]), rel=1e-5)


@requires_cea
@pytest.mark.parametrize("contraction", [1.58, 3.0, 6.0])
def test_the_pressure_loss_meets_ceas_finite_area_solver(contraction):
    import cea

    from rocketforge.providers.cea.mapping import build_chamber_input

    built = build_chamber_input(request(ratio=5.55157, pressure=5.33172e6))
    reactants = cea.Mixture(list(built.reactant_names))
    solver = cea.RocketSolver(cea.Mixture(list(built.product_species)), reactants=reactants)
    solution = cea.RocketSolution(solver)
    weights = reactants.of_ratio_to_weights(np.asarray(built.oxidiser_weights),
                                            np.asarray(built.fuel_weights), built.of_ratio)
    enthalpy = reactants.calc_property(cea.ENTHALPY, weights, list(built.reactant_temperatures))
    solver.solve(solution, weights, built.pressure_bar, supar=25.0, hc=enthalpy / cea.R,
                 iac=False, ac_at=contraction)
    printed = float(solution.P[1] / solution.P[0])                     # total over injector face
    assert combustion_pressure_ratio(float(solution.gamma_s[0]), contraction) == pytest.approx(
        printed, rel=3e-4)


@requires_cea
def test_a_gain_that_is_not_a_number_is_refused():
    provider = CEALiquidProvider()
    for bad in (float("nan"), float("inf")):
        with pytest.raises(CEAMappingError, match="enthalpy gain"):
            provider.solve_chamber_heated(request(LIQUID_METHANE, 3.2), bad)
        with pytest.raises(CEAMappingError, match="enthalpy gain"):
            provider.rocket_expansion(request(LIQUID_METHANE, 3.2), area_ratio=20.0, frozen=False,
                                      enthalpy_gain=bad)
