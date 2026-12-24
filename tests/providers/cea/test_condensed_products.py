"""Condensed products, against NASA CEA's own product selection.

Until provider v1.2 the curated C/H/O list held ``C(gr)`` among the gases. CEA
reported convergence and counted soot as gas, and every test passed, because
none compared a sooting case with CEA's own answer. These do: the reference is
CEA with ``products_from_reactants``, called here and not through the adapter.
"""

from __future__ import annotations

import numpy as np
import pytest

from rocketforge.core.constants import UNIVERSAL_GAS_CONSTANT
from rocketforge.physics.thermochemistry import (
    ChamberEquilibriumRequest,
    Composition,
    CompositionBasis,
    ElementalComposition,
    MixtureRatio,
    Phase,
    PropellantStream,
    Species,
    gas_molar_mass,
)
from rocketforge.providers.cea import (
    LIQUID_HYDROGEN,
    LIQUID_METHANE,
    LOX,
    check_availability,
)
from rocketforge.providers.cea.species import (
    CHO_PRODUCT_SPECIES,
    HO_PRODUCT_SPECIES,
    gases_first,
    phase_of_cea_name,
)
from rocketforge.providers.cea_liquid import (
    MMH,
    NITROGEN_TETROXIDE,
    PRODUCT_SPECIES_BY_ELEMENTS,
    RP1,
    CEALiquidProvider,
)

live = pytest.mark.skipif(not check_availability().is_usable,
                          reason="NASA CEA provider unavailable")

#: fuel, its CEA name and temperature; oxidiser, the same; O/F; pressure in bar.
RP, CH, HH = ((RP1, "RP-1", 298.15), (LIQUID_METHANE, "CH4(L)", 111.643),
              (LIQUID_HYDROGEN, "H2(L)", 20.27))
OX, NTO = (LOX, "O2(L)", 90.17), (NITROGEN_TETROXIDE, "N2O4(L)", 298.15)
CASES = {
    "RP-1 0.05": (RP, OX, 0.05, 67.0), "RP-1 0.1": (RP, OX, 0.1, 100.0),
    "RP-1 0.21": (RP, OX, 0.21, 70.0), "RP-1 0.4": (RP, OX, 0.4, 100.0),
    "RP-1 0.6": (RP, OX, 0.6, 100.0), "RP-1 2.3": (RP, OX, 2.3, 100.0),
    "CH4 0.3": (CH, OX, 0.3, 100.0), "CH4 0.5": (CH, OX, 0.5, 20.0),
    "CH4 3.4": (CH, OX, 3.4, 100.0),
    "H2 0.35": (HH, OX, 0.35, 80.0), "H2 6": (HH, OX, 6.0, 80.0),
    "MMH 0.05": ((MMH, "CH6N2(L)", 298.15), NTO, 0.05, 100.0),
}
SOOT_OR_WATER = {"RP-1 0.05", "RP-1 0.1", "RP-1 0.21", "RP-1 0.4", "RP-1 0.6", "CH4 0.3", "CH4 0.5", "H2 0.35", "MMH 0.05"}


def _own_selection(case):
    """CEA's answer over the products CEA picks itself."""
    import cea

    (_, fuel, t_fuel), (_, oxidiser, t_ox), of, bar = case
    names = [fuel, oxidiser]
    reactants = cea.Mixture(names)
    solver = cea.EqSolver(cea.Mixture(names, products_from_reactants=True), reactants=reactants)
    solution = cea.EqSolution(solver)
    weights = reactants.of_ratio_to_weights(np.array([0.0, 1.0]), np.array([1.0, 0.0]), of)
    enthalpy = reactants.calc_property(cea.ENTHALPY, weights, np.array([t_fuel, t_ox]))
    solver.solve(solution, cea.HP, enthalpy / cea.R, bar, weights)
    assert solution.converged
    return solution


def _state(case):
    (fuel, _, t_fuel), (oxidiser, _, t_ox), of, bar = case
    pressure = bar * 1.0e5
    solution = CEALiquidProvider().solve_chamber(ChamberEquilibriumRequest(
        fuel=PropellantStream(fuel, t_fuel, pressure=pressure),
        oxidiser=PropellantStream(oxidiser, t_ox, pressure=pressure),
        oxidiser_fuel_ratio=MixtureRatio(of), chamber_pressure=pressure))
    assert solution.value is not None, [d.message for d in solution.diagnostics]
    return solution.value


@live
@pytest.mark.parametrize("name", CASES)
def test_the_chamber_is_ceas_own(name):
    state, own = _state(CASES[name]), _own_selection(CASES[name])
    assert state.temperature == pytest.approx(float(own.T), abs=1e-3)
    assert state.density == pytest.approx(float(own.density), rel=1e-6)
    assert state.molar_mass == pytest.approx(float(own.M) / 1000.0, rel=1e-6)
    condensed = sum(y for n, y in own.mass_fractions.items() if n.endswith(("(gr)", "(L)", "(cr)")))
    assert state.condensed_mass_fraction == pytest.approx(condensed, abs=1e-6)
    assert (condensed > 0.01) == (name in SOOT_OR_WATER)


@live
@pytest.mark.parametrize("name", CASES)
def test_r_is_the_one_of_the_gas_equation(name):
    """p = rho R T and cp - cv = R, with solids in the flow too."""
    state = _state(CASES[name])
    # 5.7e-06 is CEA's pre-2019 gas constant against CODATA.
    assert state.pressure / (state.density * state.temperature) == pytest.approx(
        state.gas_constant, rel=1e-5)
    assert state.cp - state.cv == pytest.approx(state.gas_constant, rel=1e-5)


@pytest.mark.parametrize("names", [CHO_PRODUCT_SPECIES, HO_PRODUCT_SPECIES,
                                   *PRODUCT_SPECIES_BY_ELEMENTS.values()])
def test_every_curated_list_ends_with_its_condensed_species(names):
    assert gases_first(names) == names
    assert len(set(names)) == len(names)


def test_gases_first_moves_only_the_condensed_species():
    given = ("CO", "C(gr)", "H2O(L)", "C2H2,acetylene", "H2")
    assert gases_first(given) == ("CO", "C2H2,acetylene", "H2", "C(gr)", "H2O(L)")
    assert phase_of_cea_name("C(gr)") is Phase.SOLID


@live
def test_a_callers_own_list_is_ordered_too():
    """The defect must not return through ``product_species``."""
    from dataclasses import replace

    (fuel, _, t_fuel), (oxidiser, _, t_ox), of, bar = CASES["RP-1 0.6"]
    request = ChamberEquilibriumRequest(
        fuel=PropellantStream(fuel, t_fuel, pressure=bar * 1e5),
        oxidiser=PropellantStream(oxidiser, t_ox, pressure=bar * 1e5),
        oxidiser_fuel_ratio=MixtureRatio(of), chamber_pressure=bar * 1e5)
    shuffled = ("C(gr)", *(n for n in CHO_PRODUCT_SPECIES if n != "C(gr)"))
    provider = CEALiquidProvider()
    usual = provider.solve_chamber(request).value
    other = provider.solve_chamber(replace(request, product_species=shuffled)).value
    assert other.temperature == pytest.approx(usual.temperature, abs=1e-6)
    assert other.condensed_mass_fraction == pytest.approx(usual.condensed_mass_fraction, rel=1e-9)


def test_the_gas_molar_mass_by_hand():
    """One mole CO and one mole graphite: 40 g over one mole of gas."""
    table = {
        "CO": Species("CO", Phase.GAS, 0.028, ElementalComposition.from_mapping({"C": 1, "O": 1})),
        "C(gr)": Species("C(gr)", Phase.SOLID, 0.012, ElementalComposition.from_mapping({"C": 1})),
    }
    mixture = Composition.from_fractions({"CO": 0.5, "C(gr)": 0.5}, CompositionBasis.MOLE_FRACTION)
    assert mixture.mean_molar_mass(table) == pytest.approx(0.020)
    assert gas_molar_mass(mixture, table) == pytest.approx(0.040)
    assert mixture.specific_gas_constant(table) == pytest.approx(UNIVERSAL_GAS_CONSTANT / 0.040)
