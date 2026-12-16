"""NASA CEA with propellants that arrive with more enthalpy than they are stored at (LIQ-13).

The frozen input record already carries an enthalpy increment per kilogram of
mixture (``CEAChamberInput.enthalpy_correction``), and the frozen chamber solve
already adds it. :func:`solve_rocket_raw` runs CEA's rocket problem from the
same record, so the chamber and the expansion see one enthalpy. An increment
is a difference, so no datum of another library enters.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import ModuleType

import numpy as np

from rocketforge.providers.cea.errors import CEAMappingError, translate_cea_exception
from rocketforge.providers.cea.mapping import CEAChamberInput
from rocketforge.providers.cea.units import enthalpy_argument

__all__ = ["RocketExpansion", "solve_rocket_raw"]

#: CEA's ``n_frz``: composition frozen from this station on. 1 is the chamber.
_FROZEN_AT_CHAMBER = 1


@dataclass(frozen=True, slots=True)
class RocketExpansion:
    """NASA CEA's own ideal expansion from an infinite-area chamber. SI."""

    chamber_temperature: float           # K
    characteristic_velocity: float       # m/s
    impulse_vacuum: float                # m/s, N s/kg

    def __post_init__(self) -> None:
        for name in ("chamber_temperature", "characteristic_velocity", "impulse_vacuum"):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0.0):
                raise CEAMappingError(f"CEA returned no usable {name}: {value!r}")


def solve_rocket_raw(cea_module: ModuleType, chamber_input: CEAChamberInput, area_ratio: float,
                     *, frozen: bool) -> RocketExpansion | None:
    """Equilibrium expansion, or frozen at the chamber; ``None`` if CEA did not converge."""
    try:
        reactants = cea_module.Mixture(list(chamber_input.reactant_names))
        products = cea_module.Mixture(list(chamber_input.product_species))
        solver = cea_module.RocketSolver(products, reactants=reactants)
        solution = cea_module.RocketSolution(solver)
        weights = reactants.of_ratio_to_weights(
            np.asarray(chamber_input.oxidiser_weights, dtype=float),
            np.asarray(chamber_input.fuel_weights, dtype=float), float(chamber_input.of_ratio))
        enthalpy = float(reactants.calc_property(
            cea_module.ENTHALPY, weights, list(chamber_input.reactant_temperatures)))
        options = {"n_frz": _FROZEN_AT_CHAMBER} if frozen else {}
        solver.solve(solution, weights, float(chamber_input.pressure_bar),
                     supar=float(area_ratio), hc=enthalpy_argument(
                         enthalpy + chamber_input.enthalpy_correction, cea_module.R), **options)
        if not solution.converged:
            return None
        values = (float(solution.T[0]), float(solution.c_star[0]),
                  float(solution.Isp_vacuum[-1]))
    except Exception as exc:  # noqa: BLE001
        raise translate_cea_exception(exc, "solving the rocket expansion") from exc
    return RocketExpansion(*values)
