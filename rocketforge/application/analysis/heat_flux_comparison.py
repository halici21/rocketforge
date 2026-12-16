"""VAL-2: LIQ-9's local heat flux beside NASA's thermocouples. Report-only, Qt-free, never a verdict.

Each row puts ``engineering.heat_transfer.bartz`` at the area ratio of a probe and at the wall temperature measured
there (``docs/engineering/design/VAL2_MEASURED_HEAT_FLUX.md`` §4). The gas is the one LIQ-9 uses, from the LIQ-3 and
LIQ-4 chain, with the hydrogen entering as a gas (§5).

Nothing here raises for a missing provider: a case that cannot run says why in ``refused`` and gives nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from rocketforge.comparison import CaseComparison, ObservedQuantity, compare, to_canonical
from rocketforge.comparison import schacht_quentmeyer as nasa
from rocketforge.core.errors import InputError
from rocketforge.engineering.heat_transfer import (
    HeatFluxError,
    HotGas,
    Throat,
    adiabatic_wall_temperature,
    heat_flux,
    heat_transfer_coefficient,
)
from rocketforge.engineering.heat_transfer.bartz import BARTZ_CONSTANT
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio
from rocketforge.physics.thermochemistry import (
    ChamberEquilibriumRequest,
    Composition,
    GammaStrategy,
    MixtureRatio,
    Phase,
    PropellantDefinition,
    PropellantRole,
    PropellantStream,
    ProviderError,
)

__all__ = ["GASEOUS_HYDROGEN", "HeatFluxOutcome", "SectionSpread", "burned_gas", "run_heat_flux_comparison",
           "section_spread"]

#: The reports' fuel. The catalogue has only the liquid. The temperature is assumed (§5).
GASEOUS_HYDROGEN: Final = PropellantDefinition(
    name="GH2", role=PropellantRole.FUEL, composition=Composition.pure("H2"),
    reference_temperature=298.15, reference_phase=Phase.GAS, provider_names={"cea": "H2"},
    source="NASA CEA reactant library; the temperature is assumed, VAL-2 §5")


@dataclass(frozen=True, slots=True)
class HeatFluxOutcome:
    """Each case's differences, or ``None`` where it could not run."""

    along: CaseComparison | None = None    # one run, five stations
    around: CaseComparison | None = None   # five runs, six probes at two stations
    refused: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SectionSpread:
    """One section's six probes: computed over measured flux, minus one.

    The relation pair sets the program's coefficient beside the reports' own relation *with 0.026 in it*, probe by
    probe: the printed coefficient times 0.026 over the printed constant. It is small when the program's gas and
    arithmetic are the reports', whatever was measured (VAL-2 §4).
    """

    mean: float                            # of the two sums
    low: float
    high: float
    relation_low: float
    relation_high: float


class _Refused(ValueError):
    """There is no hot gas."""


def _si(value: float, unit: str) -> float:
    return to_canonical(value, unit)[0]


def burned_gas(chamber_pressure: float, oxidiser_fuel_ratio: float,
               fuel: PropellantDefinition = GASEOUS_HYDROGEN) -> HotGas:
    """LIQ-9's hot gas for liquid oxygen and ``fuel``, each at its reference temperature. Pa."""
    from rocketforge.engineering.chamber import ChamberGammaBasis, reduce_chamber_gas
    from rocketforge.engineering.nozzle import characteristic_velocity

    from .thermochemistry_provider import availability, chamber_provider, propellant_named

    provider = chamber_provider()
    if provider is None:
        raise _Refused(availability().headline)
    oxygen = propellant_named("LOX").definition
    request = ChamberEquilibriumRequest(
        fuel=PropellantStream(fuel, fuel.reference_temperature, phase=fuel.reference_phase),
        oxidiser=PropellantStream(oxygen, oxygen.reference_temperature, phase=oxygen.reference_phase),
        oxidiser_fuel_ratio=MixtureRatio(oxidiser_fuel_ratio), chamber_pressure=chamber_pressure)
    chamber, transport = provider.solve_chamber(request).value, provider.solve_chamber_transport(request)
    if chamber is None or transport is None:
        raise _Refused("the chamber has no solution")
    reduced = reduce_chamber_gas(chamber, GammaStrategy.CHAMBER, ChamberGammaBasis.FROZEN,
                                 chamber_pressure=chamber_pressure).value
    if reduced is None:
        raise _Refused("the chamber gas has no single gamma")
    return HotGas(chamber_pressure, chamber.temperature,
                  characteristic_velocity(reduced.gas, reduced.stagnation_temperature),
                  reduced.gas.gamma, transport.viscosity, transport.cp, transport.prandtl)


def _throat() -> Throat:
    return Throat(nasa.THROAT["diameter_in"] * 0.0254, nasa.THROAT["wall_radius_in"] * 0.0254)


def _mach(gas: HotGas, area_ratio: float, downstream: bool) -> float:
    if area_ratio == 1.0:
        return 1.0
    return float(mach_from_area_ratio(area_ratio, PerfectGas(gas.gamma), FlowBranch.SUPERSONIC if downstream
                                      else FlowBranch.SUBSONIC).value)


def _at_the_wall(key: str, gas: HotGas, area_ratio: float, downstream: bool, wall_temperature: float
                 ) -> list[ObservedQuantity]:
    """Flux and coefficient at one probe's place and wall temperature."""
    mach, throat = _mach(gas, area_ratio, downstream), _throat()
    return [ObservedQuantity(f"heat_flux:{key}", heat_flux(mach, gas, throat, wall_temperature), "W/m^2"),
            ObservedQuantity(f"heat_transfer_coefficient:{key}",
                             heat_transfer_coefficient(mach, gas, throat, wall_temperature), "W/(m^2*K)")]


def _along(gas_for: Callable[[float, float], HotGas]) -> CaseComparison:
    run = nasa.PROFILE_RUN
    gas = gas_for(_si(run.chamber_pressure, "psia"), run.oxidiser_fuel_ratio)
    seen = [quantity for name, point in nasa.PROFILE.items() for quantity in _at_the_wall(
        name, gas, point.area_ratio, point.downstream, _si(point.wall_temperature, "R"))]
    return compare(nasa.AXIAL_PROFILE, {quantity.key: quantity for quantity in seen})


def _around(gas_for: Callable[[float, float], HotGas]) -> CaseComparison:
    gases = {number: gas_for(_si(reading.run.chamber_pressure, "psia"), reading.run.oxidiser_fuel_ratio)
             for number, reading in nasa.READINGS.items()}
    seen = []
    for number, gas in gases.items():
        for section, ratio in nasa.SECTIONS.items():
            seen.append(ObservedQuantity(f"adiabatic_wall_temperature:{nasa.wall_key(number, section)}",
                                         adiabatic_wall_temperature(_mach(gas, ratio, False), gas), "K"))
            for probe in getattr(nasa.READINGS[number], section).probes:
                seen += _at_the_wall(nasa.wall_key(number, section, probe.angle), gas, ratio, False,
                                     probe.wall_temperature)
    return compare(nasa.AROUND_THE_WALL, {quantity.key: quantity for quantity in seen})


def run_heat_flux_comparison(*, gas_for: Callable[[float, float], HotGas] | None = None) -> HeatFluxOutcome:
    """Both cases. ``gas_for`` (chamber pressure in Pa, O/F) can be injected for tests."""
    found: dict[str, Any] = {}
    refused = []
    for name, step in (("along", _along), ("around", _around)):
        try:
            found[name] = step(gas_for or burned_gas)
        except (_Refused, HeatFluxError, InputError, ProviderError) as error:
            refused.append(f"{name} the chamber: {error}")
    return HeatFluxOutcome(**found, refused=tuple(refused))


def section_spread(around: CaseComparison) -> dict[str, SectionSpread]:
    """``reading_24:chamber`` and so on, to its six probes taken together."""
    rows = {row.key: row for row in around.rows}
    sections: dict[str, list[tuple[float, float, float]]] = {}
    for key, _reading, _ratio, probe in nasa.probe_keys():
        flux, coefficient = rows[f"heat_flux:{key}"], rows[f"heat_transfer_coefficient:{key}"]
        relation = coefficient.reference * BARTZ_CONSTANT / probe.constant
        sections.setdefault(key.rpartition(":")[0], []).append(
            (flux.observed, flux.reference, coefficient.observed / relation - 1.0))
    out = {}
    for key, probes in sections.items():
        single = [computed / measured - 1.0 for computed, measured, _relation in probes]
        relation = [difference for _computed, _measured, difference in probes]
        out[key] = SectionSpread(
            sum(p[0] for p in probes) / sum(p[1] for p in probes) - 1.0, min(single), max(single),
            min(relation), max(relation))
    return out
