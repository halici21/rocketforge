"""LIQ-9: first-order regenerative cooling as concept ledger rows. Qt-free.

``cooling_rows`` reads one concept basis and the stated cooling inputs, takes
the hot gas's transport properties from the thermochemistry gateway, the heat
from ``engineering.heat_transfer`` and the coolant's enthalpy from the fluid
gateway, and returns the **Cooling** rows. Each row stands on its own: what
can be computed is, and what cannot says which input or upstream value is
missing. Nothing has a fallback.

It runs only from the page's Record action, through
``engine_concept_service.record_concept``. It solves the chamber gas once, when
the wall temperature and the throat curvature are stated, and not otherwise.

``cooling_warnings`` reads a record's own rows, so a loaded record warns the
same way (``docs/engineering/design/LIQ9_REGENERATIVE_COOLING.md`` §5).

With a LIQ-14 contour the same flux is taken over that wall, and the cooled
cone's half-angle does not apply (``LIQ14_NOZZLE_CONTOUR.md`` §4). With a LIQ-15
channel the wall temperature is a result: the flux, the heat and the outlet
pressure are that channel's, and the stated wall temperature does not apply
(``LIQ15_COOLING_CHANNEL.md`` §2).
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from rocketforge.core.errors import InputError
from rocketforge.engine.concept import (
    BARTZ_FACTOR_ROW,
    COOLING_GATE,
    COOLING_ROWS,
    ConceptRecord,
    RowState,
)
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engineering.heat_transfer import (
    CoolantError,
    HeatFluxError,
    HotGas,
    Throat,
    adiabatic_wall_temperature,
    contour_heat,
    coolant_fluid,
    coolant_heat_ceiling,
    coolant_outlet,
    heat_flux,
    heat_transfer_coefficient,
    wall_heat,
)
from rocketforge.physics.fluids import FluidError
from rocketforge.physics.thermochemistry import ProviderError

from .engine_power_service import Ledger, ConceptWarning

if TYPE_CHECKING:
    from .engine_channel_service import Channel
    from .engine_concept_service import ConceptBasis
    from .engine_contour_service import Contour

__all__ = ["COOLING_FIELD_DISPLAY", "COOLING_NOTE_ROWS", "cooling_field_display", "cooling_rows",
           "cooling_warnings", "hot_gas"]

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
BAR = 1.0e5
_TABLE = tuple((key, label, unit, False) for key, label, unit in COOLING_ROWS)

#: The transport solve repeats the chamber equilibrium; a larger difference is another gas.
CHAMBER_TEMPERATURE_TOLERANCE = 1.0e-3

#: LIQ-10 closes the preburner pressure to this; a smaller shortfall is not one.
PRESSURE_TOLERANCE = 1.0e-3

#: Rows whose notes the page shows at all times (§3.1, K13).
COOLING_NOTE_ROWS = frozenset({
    "gas_viscosity", "gas_cp", "gas_prandtl", "throat_heat_flux", "chamber_heat_flux",
    "heat_load", "coolant_heat_ceiling", "coolant_outlet_temperature"})
CORRELATION_NOTE = ("Bartz's closed-form correlation (JPL TR 32-387, Eq. 50), not a measurement: "
                    "in one rocket test series it lay from 80 % above to 45 % below the throat "
                    "data, at 5.5 to 20 bar")
CHAMBER_NOTE = ("same correlation, which does not hold near the injector and was well below "
                "rocket data upstream of the throat")
LOAD_NOTE = ("convection only, at one wall temperature; the LIQ-13 rows take this heat to the "
             "injector, LIQ-4 and LIQ-6 do not")
CHANNEL_LOAD_NOTE = LOAD_NOTE.replace("one wall temperature", "the wall temperature of the LIQ-15 "
                                      "channel")

#: input field -> (page label, display unit, SI per display unit, step). Page order.
COOLING_FIELD_DISPLAY: tuple[tuple[str, str, str, float, float], ...] = (
    ("wall_temperature", "Gas-side wall", "K", 1.0, 10.0),
    ("throat_curvature", "Throat r<sub>c</sub>/R<sub>t</sub>", "", 1.0, 0.1),
    ("cooled_area_ratio", "Cooled to A/A<sub>t</sub>", "", 1.0, 1.0),
    ("diverging_half_angle", "Diverging half-angle", "°", math.pi / 180.0, 1.0),
    ("coolant_share", "Coolant share", "%", 0.01, 5.0),
    ("inlet_temperature", "Coolant inlet T", "K", 1.0, 5.0),
    ("inlet_pressure", "Coolant inlet p", "bar", BAR, 5.0),
    ("temperature_limit", "Coolant outlet limit", "K", 1.0, 10.0),
    ("coolant_cp", "Stated coolant cp", "J/(kg·K)", 1.0, 50.0),
    ("bartz_factor", "Factor on Bartz h<sub>g</sub>", "", 1.0, 0.05),
)


def cooling_field_display(contoured: bool, channelled: bool = False
                          ) -> tuple[tuple[str, str, str, float, float], ...]:
    """The fields the page shows: a LIQ-14 contour replaces the cooled cone, a LIQ-15 channel the
    stated wall temperature."""
    hidden = {"diverging_half_angle"} if contoured else set()
    if channelled:
        hidden.add("wall_temperature")
    return tuple(row for row in COOLING_FIELD_DISPLAY if row[0] not in hidden)


def _bar(value: float) -> str:
    return f"{value / BAR:.6g} bar"


def hot_gas(basis: "ConceptBasis") -> tuple[HotGas | None, str]:
    """The chamber gas of §3.2 at the LIQ-4 operating point, or why there is none."""
    from .thermochemistry_provider import availability, chamber_provider
    from .thermochemistry_service import ChamberCase, build_request

    provider = chamber_provider()
    if provider is None:
        return None, f"hot-gas properties: {availability().headline}"
    point = basis.sizing.definition.point
    try:
        found = provider.solve_chamber_transport(build_request(ChamberCase(
            fuel=point.fuel, oxidiser=point.oxidiser,
            oxidiser_fuel_ratio=point.oxidiser_fuel_ratio,
            chamber_pressure=point.chamber_pressure, fuel_temperature=point.fuel_temperature,
            oxidiser_temperature=point.oxidiser_temperature)))
    except (ProviderError, InputError, LookupError) as error:
        return None, f"hot-gas properties: {error}"
    if found is None:
        return None, "hot-gas properties: the provider did not converge"
    expected = basis.candidate.metrics.get("chamber_temperature")
    if expected is None or abs(found.temperature / expected - 1.0) > CHAMBER_TEMPERATURE_TOLERANCE:
        return None, (f"hot-gas properties: their solve gives {found.temperature:,.1f} K, not the "
                      "chamber temperature of LIQ-3")
    return HotGas(point.chamber_pressure, expected, basis.sizing.value("characteristic_velocity"),
                  basis.candidate.metrics[f"gamma_{point.gamma_basis}"], found.viscosity, found.cp,
                  found.prandtl), ""


def _outlet_pressure(basis: "ConceptBasis", cooling: CoolingInputs) -> tuple[float | None, str]:
    """Inlet pressure less LIQ-6's jacket loss for the coolant's branch (K8)."""
    missing = []
    if cooling.coolant is None:
        missing.append("coolant not stated")
    if cooling.inlet_pressure is None:
        missing.append("coolant inlet pressure not stated")
    if missing:
        return None, "; ".join(missing)
    branch = next(b for b in (basis.injector.oxidiser, basis.injector.fuel)
                  if b.branch.value == cooling.coolant)
    line = next((x for x in branch.ledger if x.key == "cooling_jacket_loss"), None)
    if line is None or line.value is None:
        why = "declared not applicable" if line is not None and line.status == "not_applicable" \
            else "not stated"
        return None, f"cooling-jacket loss of the {cooling.coolant} branch is {why} in LIQ-6"
    outlet = cooling.inlet_pressure - line.value
    if not outlet > 0.0:
        return None, (f"coolant inlet pressure ({_bar(cooling.inlet_pressure)}) is not above the "
                      f"jacket loss of LIQ-6 ({_bar(line.value)})")
    return outlet, ""


def _model_reason(propellant: str, pressure: float | None, pressure_why: str) -> str:
    """Why the fluid model cannot follow this coolant, or an empty string."""
    if coolant_fluid(propellant) is None:
        return f"no fluid model for {propellant}: state its mean cp"
    if pressure is None:
        return pressure_why
    from . import fluid_property_provider as gateway

    available = gateway.availability()
    return "" if available.is_usable else (
        f"no fluid model is installed. {available.detail} Or state a mean cp.")


def _ceiling(cooling: CoolingInputs, propellant: str, pressure: float | None, pressure_why: str,
             wall: float) -> tuple[float | None, str, str]:
    """``(J/kg, reason, note)``: the most heat a wall at ``wall`` gives this coolant."""
    assert cooling.inlet_temperature is not None
    note = f"it would then leave at the wall's {wall:,.0f} K, and no wall heats it further"
    if cooling.coolant_cp is not None:
        return (cooling.coolant_cp * max(wall - cooling.inlet_temperature, 0.0), "",
                f"{note}; stated mean cp")
    reason = _model_reason(propellant, pressure, pressure_why)
    if reason:
        return None, reason, ""
    from . import fluid_property_provider as gateway

    fluid = coolant_fluid(propellant)
    assert fluid is not None and cooling.inlet_pressure is not None and pressure is not None
    try:
        heat, reached = coolant_heat_ceiling(
            gateway.property_provider(), fluid, inlet_temperature=cooling.inlet_temperature,
            inlet_pressure=cooling.inlet_pressure, outlet_pressure=pressure,
            wall_temperature=wall)
    except (CoolantError, FluidError, InputError) as error:
        return None, str(error), ""
    if reached < wall:
        note = (f"up to {reached:,.0f} K, where the fluid model ends; the wall is at "
                f"{wall:,.0f} K")
    return heat, "", note


def _outlet(cooling: CoolingInputs, propellant: str, pressure: float | None, pressure_why: str,
            heat_per_mass: float) -> tuple[float | None, str, str]:
    """``(outlet temperature, reason, model)``. The inlet temperature is stated."""
    assert cooling.inlet_temperature is not None
    if cooling.coolant_cp is not None:
        return (cooling.inlet_temperature + heat_per_mass / cooling.coolant_cp, "",
                "stated mean cp")
    reason = _model_reason(propellant, pressure, pressure_why)
    if reason:
        return None, reason, ""
    from . import fluid_property_provider as gateway

    fluid = coolant_fluid(propellant)
    assert fluid is not None and cooling.inlet_pressure is not None and pressure is not None
    try:
        found = coolant_outlet(
            gateway.property_provider(), fluid,
            inlet_temperature=cooling.inlet_temperature, inlet_pressure=cooling.inlet_pressure,
            outlet_pressure=pressure, heat_per_mass=heat_per_mass)
    except (CoolantError, FluidError, InputError) as error:
        return None, str(error), ""
    phases = (found.phase if found.phase == found.inlet_phase
              else f"{found.inlet_phase} to {found.phase}")
    return (found.temperature, "",
            f"{found.model}, {fluid.name.lower()}, {phases.replace('_', ' ')}")


def _table(factor: float | None) -> tuple[tuple[str, str, str, bool], ...]:
    """The rows, with the factor on the correlation after the gas when one is stated."""
    if factor is None:
        return _TABLE
    after = 1 + next(i for i, row in enumerate(_TABLE) if row[0] == "gas_prandtl")
    return (*_TABLE[:after], (*BARTZ_FACTOR_ROW, False), *_TABLE[after:])


def _mean(values: list[float]) -> float | None:
    return math.fsum(values) / len(values) if values else None


def cooling_rows(basis: "ConceptBasis", cooling: CoolingInputs, contour: "Contour | None" = None,
                 channel: "Channel | None" = None) -> tuple[list, dict[str, str]]:
    """The cooling rows and the provenance of the gas and the coolant."""
    factor = 1.0 if cooling.bartz_factor is None else cooling.bartz_factor
    ledger = Ledger(_table(cooling.bartz_factor), "cooling", COOLING_GATE)
    if cooling.bartz_factor is not None:
        ledger.stated("bartz_factor", cooling.bartz_factor)
    sizing, geometry = basis.sizing, basis.geometry
    provenance: dict[str, str] = {}
    wall, curvature, end = (cooling.wall_temperature, cooling.throat_curvature,
                            cooling.cooled_area_ratio)
    if channel is None:
        ledger.stated("wall_temperature", wall)
    else:
        ledger.put("wall_temperature", NA, reason="the LIQ-15 channel gives the wall temperature")
    ledger.stated("throat_curvature", curvature)
    ledger.stated("cooled_area_ratio", end)
    ledger.stated("coolant_share", cooling.coolant_share)
    ledger.stated("coolant_inlet_temperature", cooling.inlet_temperature)
    ledger.stated("coolant_inlet_pressure", cooling.inlet_pressure)
    ledger.stated("coolant_temperature_limit", cooling.temperature_limit)
    if end == 1.0:
        ledger.put("diverging_half_angle", NA, reason="the cooled wall ends at the throat")
    elif contour is not None:
        ledger.put("diverging_half_angle", NA, reason="the cooled wall is the LIQ-14 contour")
    else:
        ledger.stated("diverging_half_angle", cooling.diverging_half_angle)

    # the hot gas (§3.2) and the throat (§3.1)
    if channel is not None:
        gas, why = channel.gas, channel.gas_why
    else:
        missing = [f"{name} not stated" for name, value in (
            ("gas-side wall temperature", wall), ("throat curvature", curvature)) if value is None]
        gas, why = (None, "; ".join(missing)) if missing else hot_gas(basis)
    model = ""
    if gas is not None:
        from .propellant_trade_service import provenance as trade_provenance

        model = trade_provenance().get("chamber", "") or "the equilibrium provider"
        provenance["LIQ-9 hot gas"] = f"{model}; frozen cp and Prandtl number"
    for key, value, note in (
            ("gas_viscosity", None if gas is None else gas.viscosity,
             f"{model}, at the chamber equilibrium"),
            ("gas_cp", None if gas is None else gas.cp, "frozen composition"),
            ("gas_prandtl", None if gas is None else gas.prandtl, "frozen composition")):
        ledger.computed(key, value, why, note=note)
    throat = load = None
    recovery = coefficient = flux = chamber_flux = None
    flux_why = chamber_why = why
    shape: dict[str, Any] = {}
    if gas is not None and channel is not None:
        recovery = adiabatic_wall_temperature(1.0, gas)
        flux_why = chamber_why = channel.why
        if channel.result is not None:
            assert contour is not None
            at_throat = channel.throat()     # one station for each pass
            flux = _mean([s.heat_flux for s in at_throat])
            coefficient = _mean([s.heat_flux / (recovery - s.gas_wall) for s in at_throat])
            chamber_flux = _mean([s.heat_flux for s in channel.cylinder(contour)])
    elif gas is not None:
        assert wall is not None and curvature is not None
        diameter = sizing.value("throat_diameter")
        shape = {"contraction_ratio": geometry.value("contraction_ratio"),
                 "converging_half_angle": geometry.value("converging_half_angle"),
                 "cylinder_length": geometry.value("cylinder_length")}
        throat = Throat(diameter, curvature * diameter / 2.0)
        recovery = adiabatic_wall_temperature(1.0, gas)
        coefficient = factor * heat_transfer_coefficient(1.0, gas, throat, wall)
        try:
            flux = factor * heat_flux(1.0, gas, throat, wall)
        except HeatFluxError as error:
            flux_why = str(error)
        try:
            load = wall_heat(gas, throat, wall, cooled_area_ratio=1.0,
                             diverging_half_angle=None, **shape)
            chamber_flux = factor * load.chamber_flux
        except HeatFluxError as error:
            chamber_why = str(error)
    ledger.computed("throat_recovery_temperature", recovery, why)
    scaled = "" if cooling.bartz_factor is None else f"; times the stated factor {factor:.4g}"
    ledger.computed("throat_heat_transfer_coefficient", coefficient,
                    why or (channel.why if channel is not None else ""))
    ledger.computed("throat_heat_flux", flux, flux_why, note=CORRELATION_NOTE + scaled)
    ledger.computed("chamber_heat_flux", chamber_flux, chamber_why, note=CHAMBER_NOTE + scaled)

    # the heat load (§3.3)
    wall_missing = []
    nozzle = sizing.value("area_ratio")
    if channel is not None:
        pass                                 # the channel carries its own reasons
    elif end is None:
        wall_missing.append("area ratio where the cooled wall ends not stated")
    elif nozzle is not None and end > nozzle:
        wall_missing.append(f"the cooled wall ends at A/At {end:g}, beyond the nozzle exit at "
                            f"{nozzle:g}")
    elif contour is not None:
        wall_missing += [reason for reason in (
            contour.converging_why, contour.diverging_why if end > 1.0 else "") if reason]
    elif end > 1.0 and cooling.diverging_half_angle is None:
        wall_missing.append("half-angle of the cooled diverging cone not stated")
    load_why = "; ".join(wall_missing + ([chamber_why] if load is None else []))
    solved = None if channel is None else channel.result
    if channel is not None:
        load_why = channel.why
    elif wall_missing:
        load = None
    elif load is not None and (end > 1.0 or contour is not None):
        assert gas is not None and throat is not None
        try:
            if contour is None:
                load = wall_heat(gas, throat, wall, cooled_area_ratio=end,
                                 diverging_half_angle=cooling.diverging_half_angle, **shape)
            else:
                ahead, behind = contour.converging, contour.diverging
                assert ahead is not None
                load = contour_heat(
                    gas, throat, wall, contraction_ratio=ahead.contraction_ratio,
                    cylinder_area=ahead.cylinder_area, converging=ahead.stations(),
                    diverging=() if behind is None or end == 1.0 else behind.stations(end))
        except HeatFluxError as error:
            load, load_why = None, str(error)
    area = load.area if load is not None else None if solved is None else solved.area
    ledger.computed("cooled_wall_area", area, load_why)
    heat = (factor * load.total if load is not None else None if solved is None else solved.heat)
    ledger.computed("heat_load", heat, load_why,
                    note=LOAD_NOTE if channel is None else CHANNEL_LOAD_NOTE)

    # the coolant (§3.4)
    branch, share = cooling.coolant, cooling.coolant_share
    propellant, flow = "", None
    if branch is None:
        ledger.put("coolant", U, reason="not stated")
    else:
        propellant = getattr(sizing.definition.point, branch)
        ledger.put("coolant", S, text=f"{propellant} ({branch})")
        if share is not None:
            flow = share * sizing.value(f"{branch}_mass_flow")
    flow_why = [f"{name} not stated" for name, value in (("coolant", branch),
                                                         ("coolant share", share))
                if value is None]
    ledger.computed("coolant_flow", flow, "; ".join(flow_why))
    if cooling.coolant_cp is not None:
        ledger.put("coolant_cp", S, cooling.coolant_cp)
    elif branch is None:
        ledger.put("coolant_cp", U, reason="coolant not stated")
    elif coolant_fluid(propellant) is not None:
        ledger.put("coolant_cp", NA, reason="the fluid model gives the enthalpy")
    else:
        ledger.put("coolant_cp", U, reason=f"no fluid model for {propellant}: state its mean cp")
    if channel is None:
        pressure, pressure_why = _outlet_pressure(basis, cooling)
    else:
        pressure = None if solved is None else solved.outlet_pressure
        pressure_why = channel.why
    ledger.computed("coolant_outlet_pressure", pressure, pressure_why)

    blocked = list(flow_why)
    if cooling.inlet_temperature is None:
        blocked.append("coolant inlet temperature not stated")
    if channel is not None:
        ledger.put("coolant_heat_ceiling", NA,
                   reason="the LIQ-15 channel's own balance keeps the coolant below its wall")
    else:
        ceiling, ceiling_note = None, ""
        ceiling_why = "; ".join(blocked + ([] if wall is not None
                                           else ["gas-side wall temperature not stated"]))
        if not ceiling_why:
            assert flow is not None and wall is not None
            ceiling, ceiling_why, ceiling_note = _ceiling(cooling, propellant, pressure,
                                                          pressure_why, wall)
        ledger.computed("coolant_heat_ceiling", None if ceiling is None else flow * ceiling,
                        ceiling_why, note=ceiling_note)
    if heat is None:
        blocked.append("total heat load not known")
    outlet, outlet_why, source = None, "; ".join(blocked), ""
    if not blocked:
        assert heat is not None and flow is not None
        outlet, outlet_why, source = _outlet(cooling, propellant, pressure, pressure_why,
                                             heat / flow)
    if outlet is not None:
        provenance["LIQ-9 coolant"] = source
    ledger.computed("coolant_outlet_temperature", outlet, outlet_why, note=source)
    ledger.computed("coolant_temperature_rise",
                    None if outlet is None else outlet - cooling.inlet_temperature, outlet_why)
    return ledger.rows(), provenance


# =============================================================================
# warnings (§5), from a record's own rows
# =============================================================================

def _preburner_feed(record: ConceptRecord, coolant: str | None) -> float | None:
    """Pa: what the coolant needs to enter a preburner, None when it need not enter one.

    A staged engine may send part of its rich branch past the preburner; a
    coolant that fits into that part needs only the main injector's pressure.
    In a full-flow engine each branch feeds both preburners, so the higher counts.
    """
    def value(row_id: str) -> float | None:
        row = record.row(row_id)
        return row.value if row is not None and row.known else None

    drop = value("cycle.preburner_drop")
    if drop is None or coolant is None:
        return None
    if record.row("cycle.drive_pressure") is None:                 # one preburner per branch
        burners = [value(f"cycle.drive_pressure.{b}") for b in ("oxidiser", "fuel")]
    else:
        kick = record.row(f"cycle.kick_pump_flow.{coolant}")
        share, used = value("cycle.preburner_share"), value("cooling.coolant_share")
        if (kick is None or kick.state is not NA            # this branch feeds the main injector
                or (share is not None and used is not None and used <= 1.0 - share)):
            return None
        burners = [value("cycle.drive_pressure")]
    known = [p for p in burners if p is not None]
    return max(known) * (1.0 + drop) if known else None


def cooling_warnings(record: ConceptRecord) -> tuple[ConceptWarning, ...]:
    """What the designer should look at. Nothing here stops a record."""
    def value(row_id: str) -> float | None:
        row = record.row(row_id)
        return row.value if row is not None and row.known else None

    out = []
    outlet, limit = (value("cooling.coolant_outlet_temperature"),
                     value("cooling.coolant_temperature_limit"))
    if outlet is not None:
        if limit is None:
            out.append(ConceptWarning("COOLANT_LIMIT_NOT_STATED",
                                    "No coolant outlet temperature limit is stated, so the "
                                    "coolant outlet is not checked."))
        elif outlet > limit:
            out.append(ConceptWarning("COOLANT_OVER_LIMIT",
                                    f"The coolant leaves at {outlet:,.0f} K, above the stated "
                                    f"limit of {limit:,.0f} K."))
        wall = value("cooling.wall_temperature")
        if wall is not None and outlet >= wall:
            out.append(ConceptWarning("COOLANT_HOTTER_THAN_WALL",
                                    f"The coolant would leave at {outlet:,.0f} K, at or above the "
                                    f"gas-side wall ({wall:,.0f} K). That wall cannot heat it so "
                                    "far: this coolant flow does not hold the stated wall "
                                    "temperature."))
    heat, ceiling = value("cooling.heat_load"), record.row("cooling.coolant_heat_ceiling")
    if (outlet is None and heat is not None and ceiling is not None and ceiling.value is not None
            and heat >= ceiling.value):
        out.append(ConceptWarning("COOLANT_HEAT_ABOVE_CEILING",
                                  f"The heat load is {heat * 1.0e-3:,.4g} kW, and this coolant "
                                  f"flow is shown to take less than {ceiling.value * 1.0e-3:,.4g} "
                                  f"kW ({ceiling.note}). That heat is not taken to the injector: "
                                  "this coolant flow does not hold the stated wall temperature."))
    pressure, chamber = (value("cooling.coolant_outlet_pressure"),
                         value("requirement.chamber_pressure"))
    coolant = record.inputs.cooling.coolant
    drop = value(f"injector.pressure_drop.{coolant}")
    if (pressure is not None and chamber is not None and drop is not None
            and pressure < chamber + drop):
        out.append(ConceptWarning("COOLANT_OUTLET_BELOW_INJECTOR",
                                f"The coolant leaves the jacket at {_bar(pressure)}, below the "
                                f"chamber pressure plus the {coolant} injector drop "
                                f"({_bar(chamber + drop)}), so it cannot enter that injector."))
    elif pressure is not None:
        feed = _preburner_feed(record, coolant)
        if feed is not None and pressure < feed * (1.0 - PRESSURE_TOLERANCE):
            out.append(ConceptWarning("COOLANT_OUTLET_BELOW_PREBURNER",
                                      f"The coolant leaves the jacket at {_bar(pressure)}, below "
                                      f"the {_bar(feed)} the {coolant} branch needs to enter the "
                                      "preburner, so it cannot go there with the rest of its "
                                      "branch."))
    return tuple(out)
