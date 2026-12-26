"""V1: do the phases of one record agree with each other? Qt-free.

Every phase takes its own stated inputs, so one quantity can be stated twice
with two values. ``stored_rows`` gives the propellant as the trade stores it,
from the fluid model. ``agreement_warnings`` compares stated values with it
and with each other, from the record's own rows. It changes no result.

The list of shared quantities, and why some differ on purpose, is
``docs/engineering/design/V1_PHASE_AGREEMENT.md``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING

from rocketforge.core.constants import STANDARD_GRAVITY
from rocketforge.core.errors import InputError
from rocketforge.engine.concept import ConceptRecord, ConceptRow, RowState
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle import NOT_PUMPED
from rocketforge.engineering.turbomachinery import VapourError, vapour_pressure
from rocketforge.physics.fluids import FluidError, FluidPhase, FluidProperty, FluidStateRequest

from .engine_power_service import ConceptWarning, Ledger, bar_text

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis

__all__ = ["DENSITY_TOLERANCE", "TEMPERATURE_TOLERANCE", "agreement_warnings", "stored_rows"]

_BRANCHES = ("oxidiser", "fuel")
#: Relative. A constant-density pump's power goes with 1/density, so this is also the error it leaves there.
DENSITY_TOLERANCE = 0.05
#: K. The presets print storage temperatures to 0.01 K; engine sources round theirs to about 1 K.
TEMPERATURE_TOLERANCE = 1.0


def stored_rows(basis: "ConceptBasis", cycle: Mapping[str, ConceptRow], ledger: Ledger) -> None:
    """Vapour pressure at the storage temperature, and the density there at the supply pressure."""
    from . import fluid_property_provider as gateway

    point = basis.sizing.definition.point
    for branch in _BRANCHES:
        propellant, temperature = getattr(point, branch), getattr(point, f"{branch}_temperature")
        injector = getattr(basis.injector, branch)
        inlet, required = cycle.get(f"pump_inlet_pressure.{branch}"), injector.value("required_pressure")
        pumped = _applies(inlet)
        supply = inlet.value if pumped else required
        where = "the pump inlet pressure" if pumped else "LIQ-6's required pressure"
        fluid, vapour, density = coolant_fluid(propellant), None, None
        available = gateway.availability()
        why = ("" if fluid is not None else f"no fluid model for {propellant}") or (
            "" if available.is_usable else available.detail)
        why_density = why or ("" if supply is not None else f"{where} is not known")
        if fluid is not None and not why:
            provider = gateway.property_provider()
            try:
                vapour = vapour_pressure(provider, fluid, temperature,
                                         max(p for p in (supply, required, point.chamber_pressure) if p))
            except (VapourError, FluidError, InputError, ValueError) as error:
                why = str(error)
            if supply is not None:
                try:
                    found = provider.evaluate(FluidStateRequest(
                        fluid=fluid, temperature=temperature, pressure=supply,
                        properties=(FluidProperty.DENSITY,)))
                    if found.value is None:
                        why_density = "; ".join(d.message for d in found.diagnostics)
                    elif found.value.phase is FluidPhase.GAS:
                        why_density = (f"the propellant is a gas at {temperature:,.2f} K and "
                                       f"{bar_text(supply)}")
                    else:
                        density = found.value.values.get(FluidProperty.DENSITY)
                except (FluidError, InputError, ValueError) as error:
                    why_density = str(error)
        ledger.computed("stored_vapour_pressure", vapour, why or "the model reports none", branch,
                        f"at the stored {temperature:g} K")
        ledger.computed("stored_density", density, why_density or "the model reports none", branch,
                        f"at the stored {temperature:g} K and {where}")


def agreement_warnings(record: ConceptRecord) -> tuple[ConceptWarning, ...]:
    """Stated values that contradict another phase of the same record. Nothing here stops a record."""
    def value(row_id: str) -> float | None:
        row = record.row(row_id)
        return row.value if row is not None and row.known else None

    out = []
    coolant = record.inputs.cooling.coolant
    for branch in _BRANCHES:
        stored = value(f"requirement.{branch}_temperature")
        at_pump = value(f"turbopump.pump_inlet_temperature.{branch}")
        inlet = value(f"cycle.pump_inlet_pressure.{branch}")
        pumped = _applies(record.row(f"cycle.pump_inlet_pressure.{branch}"))

        colder = stored is not None and at_pump is not None and at_pump < stored - TEMPERATURE_TOLERANCE
        if colder:
            out.append(ConceptWarning(
                "PUMP_INLET_BELOW_STORAGE_TEMPERATURE",
                f"The {branch} pump takes its propellant at {at_pump:,.1f} K, and the trade stores it at "
                f"{stored:,.1f} K. Nothing cools it on the way: use one temperature in both."))

        # LIQ-16 refuses a gas at its own inlet temperature; without that, the stored propellant is looked at
        found = record.row(f"turbopump.inlet_density.{branch}")
        vapour = value(f"closure.stored_vapour_pressure.{branch}")
        problem = ""
        if found is not None and found.reason.startswith(NOT_PUMPED):
            problem = f"In the {branch} branch {found.reason}."
        elif at_pump is None and inlet is not None and vapour is not None and inlet < vapour:
            problem = (f"The {branch} pump inlet is at {bar_text(inlet)}, below the vapour pressure of the "
                       f"propellant as stored ({bar_text(vapour)} at {stored:,.1f} K), so it boils before the pump.")
        if problem:
            out.append(ConceptWarning(
                "PUMP_INLET_NOT_LIQUID",
                problem + " A constant-density pump work here is still that of a liquid. Raise the inlet "
                "pressure or lower the inlet temperature."))

        # the pump inlet is the better reference; a pressure-fed coolant may be stated as it is injected
        held = value(f"injector.density.{branch}")
        real, place = value(f"turbopump.inlet_density.{branch}"), "at the pump inlet"
        if real is None:
            real, place = value(f"closure.stored_density.{branch}"), "as stored"
        injected = value(f"closure.injection_density.{branch}")
        heated = not pumped and branch == coolant and (
            injected is None or (held is not None and _near(held, injected)))
        if held is not None and real is not None and not (heated or _near(held, real)):
            out.append(ConceptWarning(
                "DENSITY_DIFFERS_FROM_FLUID_MODEL",
                f"LIQ-6 takes the {branch} at {held:,.4g} kg/m³. The fluid model gives {real:,.4g} kg/m³ "
                f"{place}. The orifice area" + (" and the constant-density pump work are" if pumped else " is")
                + " built on LIQ-6's value."))

        if branch != coolant:
            continue
        enters = value("cooling.coolant_inlet_temperature")
        delivered = value(f"turbopump.discharge_temperature.{branch}")
        if (enters is not None and stored is not None and delivered is None
                and enters < stored - TEMPERATURE_TOLERANCE):
            out.append(ConceptWarning(
                "COOLANT_INLET_BELOW_STORAGE_TEMPERATURE",
                f"The cooling inputs put the coolant in the jacket at {enters:,.1f} K, and the trade stores "
                f"it at {stored:,.1f} K. Nothing cools it on the way: raise the coolant inlet temperature."))
        supply, given = value(f"injector.required_pressure.{branch}"), value("cooling.coolant_inlet_pressure")
        if not pumped and supply is not None and given is not None and given > supply:
            out.append(ConceptWarning(
                "COOLANT_INLET_ABOVE_SUPPLY",
                f"The cooling inputs put the coolant in the jacket at {bar_text(given)}. LIQ-6 needs only "
                f"{bar_text(supply)} from the tank for this branch, so the two do not describe one feed. "
                "Lower the coolant inlet pressure."))

    exhaust, cp, leaves = (value("cycle.exhaust_impulse"), value("cycle.turbine_gas_cp"),
                           value("cycle.turbine_exit_temperature"))
    if exhaust is not None and cp is not None and leaves is not None:
        most = math.sqrt(2.0 * cp * leaves) / STANDARD_GRAVITY
        if exhaust > most:
            out.append(ConceptWarning(
                "EXHAUST_IMPULSE_ABOVE_ENERGY_LIMIT",
                f"The dumped exhaust is stated at {exhaust:,.0f} s. Gas that leaves the turbine at "
                f"{leaves:,.0f} K gives at most {most:,.0f} s, with its heat turned into speed completely "
                "and its cp constant."))
    return tuple(out)


def _applies(row: ConceptRow | None) -> bool:
    """A pressure-fed engine shows its pump rows as not applicable."""
    return row is not None and row.state is not RowState.NOT_APPLICABLE


def _near(a: float, b: float) -> bool:
    return abs(a / b - 1.0) <= DENSITY_TOLERANCE
