"""Transport properties of a chamber gas from NASA CEA (LIQ-9 §3.2).

CEA computes viscosity, conductivity and Prandtl number only when its
equilibrium solver is created with ``transport=True``, which the frozen
provider's solve does not do. :func:`solve_transport_raw` runs the same HP
equilibrium on the same mapped input with that flag and takes only the
transport set from it.

Units, established by the identity ``mu cp / k = Pr`` on CEA's own numbers:

=============  ==============  ============
quantity       CEA native      to SI
=============  ==============  ============
viscosity      millipoise      x 1e-4 Pa s
conductivity   mW/(cm K)       x 0.1 W/(m K)
cp             kJ/(kg K)       x 1e3 J/(kg K)
=============  ==============  ============
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import ModuleType

import numpy as np

from rocketforge.providers.cea.errors import CEAMappingError, translate_cea_exception
from rocketforge.providers.cea.mapping import CEAChamberInput
from rocketforge.providers.cea.units import enthalpy_argument, specific_heat_to_si

__all__ = ["ChamberTransport", "solve_transport_raw"]

PA_S_PER_MILLIPOISE = 1.0e-4
W_M_K_PER_MW_CM_K = 0.1
#: CEA's own Pr against mu cp/k in SI: a wrong unit misses by powers of ten.
_IDENTITY_TOLERANCE = 1.0e-4


@dataclass(frozen=True, slots=True)
class ChamberTransport:
    """The frozen-composition transport set at a chamber equilibrium. SI."""

    temperature: float                   # K
    viscosity: float                     # Pa s
    conductivity: float                  # W/(m K), frozen
    cp: float                            # J/(kg K), frozen
    prandtl: float                       # frozen

    def __post_init__(self) -> None:
        for name in ("temperature", "viscosity", "conductivity", "cp", "prandtl"):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0.0):
                raise CEAMappingError(f"CEA returned no usable {name} for this gas: {value!r}")
        pr = self.viscosity * self.cp / self.conductivity
        if abs(pr / self.prandtl - 1.0) > _IDENTITY_TOLERANCE:
            raise CEAMappingError(
                f"CEA's transport set does not satisfy mu cp/k = Pr ({pr!r} against "
                f"{self.prandtl!r})")


def solve_transport_raw(cea_module: ModuleType,
                        chamber_input: CEAChamberInput) -> ChamberTransport | None:
    """The transport set of one chamber equilibrium, or ``None`` if CEA did not converge."""
    try:
        reactants = cea_module.Mixture(list(chamber_input.reactant_names))
        products = cea_module.Mixture(list(chamber_input.product_species))
        solver = cea_module.EqSolver(products, reactants=reactants, transport=True)
        solution = cea_module.EqSolution(solver)
        weights = reactants.of_ratio_to_weights(
            np.asarray(chamber_input.oxidiser_weights, dtype=float),
            np.asarray(chamber_input.fuel_weights, dtype=float),
            float(chamber_input.of_ratio))
        enthalpy = float(reactants.calc_property(
            cea_module.ENTHALPY, weights, list(chamber_input.reactant_temperatures)))
        solver.solve(solution, cea_module.HP, enthalpy_argument(enthalpy, cea_module.R),
                     float(chamber_input.pressure_bar), weights)
        if not solution.converged:
            return None
        values = (float(solution.T), float(solution.viscosity), float(solution.conductivity_fr),
                  float(solution.cp_fr), float(solution.Pr_fr))
    except Exception as exc:  # noqa: BLE001
        raise translate_cea_exception(exc, "solving the chamber transport properties") from exc
    temperature, viscosity, conductivity, cp, prandtl = values
    return ChamberTransport(temperature, viscosity * PA_S_PER_MILLIPOISE,
                            conductivity * W_M_K_PER_MW_CM_K, specific_heat_to_si(cp), prandtl)
