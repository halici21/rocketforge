"""Engine concept (LIQ-7): resolve, check, record, present. Qt-free.

The concept reads the Liquid Engine chain as one engine::

    LIQ-3 trade (with the LIQ-2 requirement it answered)
    LIQ-4 sizing  -- the anchor: every other result must be built on it
    LIQ-5 geometry, LIQ-6 injector               required, on the anchor
    SYS-5 feed network                           optional, on the anchor and the injector
        resolve_basis      one design point, or every reason there is none
        record_concept     the ledger, carried verbatim; the record
        stale_reasons      what changed since the record was made

**What is computed here is declared.** Every other ledger value is
copied from the record it names, with its unit and state, or is stated on the
concept page, or is Unresolved with the reason. The corrected specific impulse
``η_c* · η_CF · Isp_ideal`` (``LIQ7_ENGINE_CONCEPT_RECORD.md`` §5.4) keeps its
three operands. A gas-generator engine's power balance comes from
``engine_power_service`` (``LIQ8_POWER_BALANCE.md``), and the cooling rows from
``engine_cooling_service`` (``LIQ9_REGENERATIVE_COOLING.md``), the length and
envelope from ``engine_envelope_service`` (``LIQ11_MASS_ENVELOPE.md``), the
energy and pressure at the injector from ``engine_closure_service``
(``LIQ13_ENERGY_CLOSURE.md``), and the nozzle contour from
``engine_contour_service`` (``LIQ14_NOZZLE_CONTOUR.md``), the cooling channel
from ``engine_channel_service`` (``LIQ15_COOLING_CHANNEL.md``), and the turbopump
from ``engine_turbopump_service`` (``LIQ16_TURBOPUMP.md``).

**Nothing records by itself.** :func:`record_concept` runs only when the page's
Record action calls it. Reading the database context (§6) reads the shipped
catalog and computes nothing.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from rocketforge.engine.chamber_geometry import GEOMETRY_QUANTITIES, GeometryResult
from rocketforge.engine.chamber_sizing import SIZING_QUANTITIES, SizingResult
from rocketforge.engine.concept import (
    CYCLE_ROWS,
    GROUPS,
    OWN_GATE,
    ConceptInputs,
    ConceptRecord,
    ConceptRow,
    FeedState,
    RowState,
    cycle_state,
    power_balance_applies,
)
from rocketforge.engine.injector import (
    BRANCH_QUANTITIES,
    LOSS_TERMS,
    Branch,
    DensitySource,
    InjectorResult,
    LossMode,
)
from rocketforge.engine.propellant_trade import CandidateResult, TradeResult
from rocketforge.engine.propulsion_system.feed_network import FEED_BRANCH_QUANTITIES
from rocketforge.engine.propulsion_system.records import StudyResult, Upstream
from rocketforge.engine.requirement import (
    AmbientMode,
    CyclePreference,
    DesignPriority,
    EngineRequirement,
    FeedArchitecture,
)

from .engine_closed_cycle_service import (
    CLOSED_NOTE_ROWS,
    closed_cycle_rows,
    closed_cycle_warnings,
)
from .engine_agreement_service import agreement_warnings
from .engine_closure_service import CLOSURE_NOTE_ROWS, closure_rows
from .engine_channel_service import (
    CHANNEL_NOTE_ROWS,
    build_channel,
    channel_rows,
    channel_warnings,
    profile,
    profile_series,
)
from .engine_contour_service import (
    CONTOUR_NOTE_ROWS,
    build_contour,
    contour_rows,
    contour_warnings,
)
from .engine_cooling_service import COOLING_NOTE_ROWS, cooling_rows, cooling_warnings
from .engine_envelope_service import ENVELOPE_NOTE_ROWS, envelope_warnings, mass_rows
from .engine_power_service import GAS_ROWS, power_rows, power_warnings
from .engine_turbopump_service import TURBOPUMP_NOTE_ROWS, turbopump_rows, turbopump_warnings

__all__ = [
    "ConceptBasis",
    "ConceptIssue",
    "PAIR_TOKENS",
    "CYCLE_TOKENS",
    "agreement_warnings",
    "balanced_cycle",
    "channel_warnings",
    "closed_cycle_warnings",
    "contour_warnings",
    "database_context",
    "cooling_warnings",
    "display_unit",
    "display_value",
    "effective_inputs",
    "envelope_warnings",
    "input_issues",
    "ledger_rows",
    "power_applies",
    "power_warnings",
    "profile_series",
    "record_concept",
    "resolve_basis",
    "stale_reasons",
    "turbopump_warnings",
    "state_word",
    "status",
    "upstream_rows",
]

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE


@dataclass(frozen=True, slots=True)
class ConceptIssue:
    code: str
    field: str
    message: str


@dataclass(frozen=True, slots=True)
class ConceptBasis:
    """One design point: the results a concept reads, checked to agree (§3)."""

    requirement: EngineRequirement
    trade: TradeResult
    candidate: CandidateResult
    sizing: SizingResult
    geometry: GeometryResult
    injector: InjectorResult
    feed: StudyResult | None        # set exactly when ``feed_state`` is CURRENT
    feed_state: FeedState
    feed_reason: str

    def upstream(self) -> tuple[Upstream, ...]:
        out = [Upstream("LIQ-2", self.requirement.fingerprint, "stated"),
               Upstream("LIQ-3", self.trade.definition.fingerprint, self.candidate.status.value),
               Upstream("LIQ-4", self.sizing.definition.fingerprint, self.sizing.status.value),
               Upstream("LIQ-5", self.geometry.definition.fingerprint, self.geometry.status.value),
               Upstream("LIQ-6", self.injector.definition.fingerprint, self.injector.status.value)]
        if self.feed is not None:
            out.append(Upstream("SYS-5", self.feed.definition.fingerprint, self.feed.status.value))
        return tuple(out)


# =============================================================================
# resolution: one concept, one sizing (§3)
# =============================================================================

_FLOWS = ("mass_flow", "oxidiser_mass_flow", "fuel_mass_flow")

FEED_NONE = "no SYS-5 feed network"
FEED_STALE = "SYS-5 feed network is stale"
FEED_REFUSED = "SYS-5 feed network was refused"
FEED_OTHER = "SYS-5 feed network belongs to another design point"


def _sizing_issue(trade: TradeResult | None, sizing: SizingResult | None,
                  stale: bool) -> ConceptIssue | None:
    if sizing is None:
        return ConceptIssue("NO_SIZING", "sizing",
                            "No thrust-chamber sizing has been run. Size the selected candidate "
                            "on the Thrust Chamber Sizing page.")
    point = sizing.definition.point
    candidate = None if trade is None else trade.candidate(point.pair_key)
    if (stale or trade is None or candidate is None
            or trade.definition.fingerprint != point.trade_fingerprint
            or trade.selected != point.pair_key):
        return ConceptIssue("SIZING_STALE", "sizing",
                            "The thrust-chamber sizing is stale: the trade or the requirement "
                            "changed since it ran. Size again on the Thrust Chamber Sizing page.")
    if not sizing.ok:
        return ConceptIssue("SIZING_REFUSED", "sizing",
                            "The thrust-chamber sizing was refused, so there is no engine to "
                            "record. See the Thrust Chamber Sizing page.")
    if any(sizing.value(key) is None for key in _FLOWS):
        return ConceptIssue("SIZING_INCOMPLETE", "sizing",
                            "The thrust-chamber sizing carries no propellant flows. See the "
                            "Thrust Chamber Sizing page.")
    return None


def _geometry_issue(geometry: GeometryResult | None, stale: bool,
                    anchor: str) -> ConceptIssue | None:
    if geometry is None:
        return ConceptIssue("NO_GEOMETRY", "geometry",
                            "No chamber geometry has been computed. Compute one on the "
                            "Combustion Chamber Geometry page.")
    if stale:
        return ConceptIssue("GEOMETRY_STALE", "geometry",
                            "The chamber geometry is stale: its sizing or its inputs changed. "
                            "Compute again on the Combustion Chamber Geometry page.")
    if not geometry.ok:
        return ConceptIssue("GEOMETRY_REFUSED", "geometry",
                            "The chamber geometry was refused. See the Combustion Chamber "
                            "Geometry page.")
    if geometry.definition.basis.sizing_fingerprint != anchor:
        return ConceptIssue("GEOMETRY_MISMATCH", "geometry",
                            "The chamber geometry was computed on another sizing. Compute it "
                            "again on the Combustion Chamber Geometry page.")
    return None


def _injector_issue(injector: InjectorResult | None, stale: bool,
                    anchor: str) -> ConceptIssue | None:
    if injector is None:
        return ConceptIssue("NO_INJECTOR", "injector",
                            "No injector study has been computed. Compute one on the "
                            "Injector & Feed Pressure page.")
    if stale:
        return ConceptIssue("INJECTOR_STALE", "injector",
                            "The injector study is stale: its sizing or its inputs changed. "
                            "Compute again on the Injector & Feed Pressure page.")
    if not injector.ok:
        return ConceptIssue("INJECTOR_REFUSED", "injector",
                            "The injector study was refused. See the Injector & Feed Pressure "
                            "page.")
    if injector.definition.basis.sizing_fingerprint != anchor:
        return ConceptIssue("INJECTOR_MISMATCH", "injector",
                            "The injector study was computed on another sizing. Compute it "
                            "again on the Injector & Feed Pressure page.")
    return None


def _feed_state(feed: StudyResult | None, stale: bool, anchor: str,
                injector: InjectorResult) -> tuple[FeedState, str]:
    if feed is None:
        return FeedState.NONE, FEED_NONE
    if stale:
        return FeedState.STALE, FEED_STALE
    if not feed.ok:
        why = feed.message.strip()
        return FeedState.REFUSED, f"{FEED_REFUSED}: {why}" if why else FEED_REFUSED
    basis = feed.definition.basis
    if (basis.sizing_fingerprint != anchor
            or basis.injector.fingerprint != injector.definition.fingerprint):
        return FeedState.OTHER_POINT, FEED_OTHER
    return FeedState.CURRENT, ""


def resolve_basis(trade: TradeResult | None,
                  sizing: SizingResult | None, sizing_stale: bool,
                  geometry: GeometryResult | None, geometry_stale: bool,
                  injector: InjectorResult | None, injector_stale: bool,
                  feed: StudyResult | None = None, feed_stale: bool = False,
                  ) -> tuple[ConceptBasis | None, tuple[ConceptIssue, ...]]:
    """One design point, or every reason there is none.

    The sizing is the anchor. While it is missing, stale, refused or without
    flows, only its issue is reported: the geometry and the injector are
    checked against the anchor and cannot be before it exists. SYS-5 never
    refuses the concept; its state goes into the basis (§3).
    """
    issue = _sizing_issue(trade, sizing, sizing_stale)
    if issue is not None:
        return None, (issue,)
    assert trade is not None and sizing is not None
    anchor = sizing.definition.fingerprint
    issues = tuple(i for i in (_geometry_issue(geometry, geometry_stale, anchor),
                               _injector_issue(injector, injector_stale, anchor))
                   if i is not None)
    if issues:
        return None, issues
    assert geometry is not None and injector is not None
    state, reason = _feed_state(feed, feed_stale, anchor, injector)
    candidate = trade.candidate(sizing.definition.point.pair_key)
    assert candidate is not None
    return ConceptBasis(requirement=trade.definition.requirement, trade=trade,
                        candidate=candidate, sizing=sizing, geometry=geometry, injector=injector,
                        feed=feed if state is FeedState.CURRENT else None,
                        feed_state=state, feed_reason=reason), ()


def power_applies(basis: ConceptBasis | None) -> bool:
    """Whether this engine has a cycle that LIQ-8 or LIQ-10 balances."""
    return balanced_cycle(basis) is not None


def balanced_cycle(basis: ConceptBasis | None) -> CyclePreference | None:
    """The cycle whose power balance this engine gets, or None."""
    if basis is None or not power_balance_applies(basis.requirement.feed,
                                                  basis.requirement.cycle):
        return None
    return basis.requirement.cycle


def effective_inputs(basis: ConceptBasis | None, inputs: ConceptInputs) -> ConceptInputs:
    """The inputs this engine uses: each cycle, nozzle shape and coolant route has its own.

    The page keeps what was typed, so changing the choice back restores it.
    """
    if not inputs.envelope.empty:
        inputs = replace(inputs, envelope=inputs.envelope.used())
    if not inputs.contour.empty:
        inputs = replace(inputs, contour=inputs.contour.used(inputs.envelope.shape))
    if not inputs.contour.empty:           # the cooled wall is the contour, not a cone
        inputs = replace(inputs, cooling=replace(inputs.cooling, diverging_half_angle=None))
    if not inputs.channel.empty:
        inputs = replace(inputs, channel=inputs.channel.used(
            stated_coolant=inputs.cooling.coolant_cp is not None,
            cooled_area_ratio=inputs.cooling.cooled_area_ratio))
    if not inputs.channel.empty:           # the channel gives the wall temperature
        inputs = replace(inputs, cooling=replace(inputs.cooling, wall_temperature=None))
    if basis is not None and not inputs.turbopump.empty:
        inputs = replace(inputs, turbopump=inputs.turbopump.used_by(balanced_cycle(basis)))
    if basis is None or inputs.power.empty:
        return inputs
    return replace(inputs, power=inputs.power.used_by(balanced_cycle(basis)))


def input_issues(inputs: ConceptInputs) -> tuple[ConceptIssue, ...]:
    return tuple(ConceptIssue(code, name, message) for code, name, message in inputs.issues())


# =============================================================================
# the ledger (§4, §5)
# =============================================================================

_SIZING = {q.key: q for q in SIZING_QUANTITIES}
_GEOMETRY = {q.key: q for q in GEOMETRY_QUANTITIES}
_BRANCH = {q.key: q for q in BRANCH_QUANTITIES}
_FEED = {q.key: q for q in FEED_BRANCH_QUANTITIES}
_GEOMETRY_UNITS = {"characteristic_length": "m", "contraction_ratio": "",
                   "converging_half_angle": "rad", "chamber_volume": "m³",
                   "chamber_diameter": "m", "cylinder_length": "m", "converging_length": "m",
                   "injector_to_throat_length": "m"}
_BRANCH_UNITS = {"pressure_drop": "Pa", "discharge_coefficient": "", "density": "kg/m³",
                 "flow_area": "m²", "injection_velocity": "m/s", "pressure_drop_ratio": "",
                 "minimum_known_pressure": "Pa", "required_pressure": "Pa"}

_SOURCE_WORDS = {"requirement": "stated in the requirement", "catalogue": "the pair's catalogue value",
                 "study": "stated in the trade", "trade": "from the trade",
                 "sizing": "stated in the sizing"}
_IDEAL_LABELS = {"characteristic_velocity": "c* (ideal)",
                 "thrust_coefficient": "Cf at the design ambient (ideal)",
                 "effective_exhaust_velocity": "c_eff at the design ambient (ideal)",
                 "specific_impulse": "Isp at the design ambient (ideal)"}


def _carried(key: str, label: str, group: str, state: RowState, value: float | None,
             unresolved: Mapping[str, str], unit: str, source: str, branch: str = "",
             note: str = "") -> ConceptRow:
    """A row copied from an upstream record: its value, or its upstream reason."""
    if value is None:
        reason = unresolved.get(key, "") or f"not recorded by {source}"
        return ConceptRow(key, label, group, U, unit=unit, source=source, branch=branch,
                          reason=reason, note=note)
    return ConceptRow(key, label, group, state, value=value, unit=unit, source=source,
                      branch=branch, note=note)


def _requirement_rows(basis: ConceptBasis) -> list[ConceptRow]:
    req, trade, cand = basis.requirement, basis.trade, basis.candidate
    point = basis.sizing.definition.point
    g = "requirement"
    rows: list[ConceptRow] = []
    rows.append(ConceptRow("target_thrust", "Target thrust", g, S, value=req.thrust, unit="N",
                           source="LIQ-2") if req.thrust is not None else
                ConceptRow("target_thrust", "Target thrust", g, U, unit="N", source="LIQ-2",
                           reason="thrust not stated in LIQ-2"))
    env = req.environment
    if env.mode is AmbientMode.STANDARD_ATMOSPHERE:
        ambient = ConceptRow("design_ambient_pressure", "Design ambient pressure", g, C,
                             value=point.ambient_pressure, unit="Pa", source="LIQ-2",
                             note=f"{env.atmosphere_model} at {env.altitude:g} m, as LIQ-4 "
                                  "resolved it")
    else:
        words = {AmbientMode.VACUUM: "vacuum", AmbientMode.SEA_LEVEL: "sea level",
                 AmbientMode.CUSTOM: "stated pressure"}[env.mode]
        ambient = ConceptRow("design_ambient_pressure", "Design ambient pressure", g, S,
                             value=point.ambient_pressure, unit="Pa", source="LIQ-2", note=words)
    rows.append(ambient)
    rows.append(ConceptRow("burn_time", "Burn time", g, S, value=req.burn_time, unit="s",
                           source="LIQ-2") if req.burn_time is not None else
                ConceptRow("burn_time", "Burn time", g, U, unit="s", source="LIQ-2",
                           reason="burn time not stated in LIQ-2"))
    if req.feed is FeedArchitecture.AUTO:
        rows.append(ConceptRow("feed_architecture", "Feed architecture", g, U, source="LIQ-2",
                               reason="feed architecture open in LIQ-2"))
    else:
        rows.append(ConceptRow("feed_architecture", "Feed architecture", g, S,
                               text=req.feed.value, source="LIQ-2"))
    if req.feed is FeedArchitecture.PRESSURE_FED:
        rows.append(ConceptRow("power_cycle", "Power cycle", g, NA, source="LIQ-2",
                               reason="pressure-fed engine: no power cycle"))
    elif req.feed is FeedArchitecture.AUTO:
        rows.append(ConceptRow("power_cycle", "Power cycle", g, U, source="LIQ-2",
                               reason="feed architecture open in LIQ-2"))
    elif req.cycle is None or req.cycle is CyclePreference.AUTO:
        rows.append(ConceptRow("power_cycle", "Power cycle", g, U, source="LIQ-2",
                               reason="cycle open in LIQ-2"))
    else:
        rows.append(ConceptRow("power_cycle", "Power cycle", g, S, text=req.cycle.value,
                               source="LIQ-2"))
    if req.priority is DesignPriority.UNSTATED:
        rows.append(ConceptRow("design_priority", "Design priority", g, NA, source="LIQ-2",
                               reason="no design priority stated in LIQ-2"))
    else:
        rows.append(ConceptRow("design_priority", "Design priority", g, S,
                               text=req.priority.value, source="LIQ-2"))
    definition = trade.definition
    rows.append(ConceptRow("propellant_pair", "Propellant pair", g, S, text=cand.label,
                           source="LIQ-3", note=cand.key))
    rows.append(ConceptRow("oxidiser_fuel_ratio", "O/F", g, S, value=cand.oxidiser_fuel_ratio,
                           source="LIQ-3",
                           note=_SOURCE_WORDS.get(definition.mixture_ratio_source.value, "")))
    rows.append(ConceptRow("chamber_pressure", "Chamber pressure p1", g, S,
                           value=cand.chamber_pressure, unit="Pa", source="LIQ-3",
                           note=_SOURCE_WORDS.get(definition.pressure_source.value, "")))
    rows.append(ConceptRow("oxidiser_temperature", "Oxidiser inlet temperature", g, S,
                           value=point.oxidiser_temperature, unit="K", source="LIQ-3"))
    rows.append(ConceptRow("fuel_temperature", "Fuel inlet temperature", g, S,
                           value=point.fuel_temperature, unit="K", source="LIQ-3"))
    rows.append(ConceptRow("gamma_basis", "Gamma basis", g, S, text=definition.gamma_basis,
                           source="LIQ-3"))
    chamber_model = trade.provenance.get("chamber", "")
    rows.append(_carried("chamber_temperature", "Chamber temperature T0", g, C,
                         cand.value("chamber_temperature"), cand.unresolved, "K", "LIQ-3",
                         note=chamber_model))
    rows.append(_carried("molar_mass", "Molar mass", g, C, cand.value("molar_mass"),
                         cand.unresolved, "kg/mol", "LIQ-3", note=chamber_model))
    return rows


def _corrections(inputs: ConceptInputs, ideal: float | None
                 ) -> tuple[list[ConceptRow], dict[str, float]]:
    g = "chamber"
    rows = []
    for key, label, value in (("eta_cstar", "η_c* (stated)", inputs.eta_cstar),
                              ("eta_cf", "η_CF (stated)", inputs.eta_cf)):
        rows.append(ConceptRow(key, label, g, S, value=value, source=OWN_GATE)
                    if value is not None else
                    ConceptRow(key, label, g, U, source=OWN_GATE, reason="not stated"))
    label = "Isp with stated corrections"
    missing = [name for name, value in (("η_c*", inputs.eta_cstar), ("η_CF", inputs.eta_cf))
               if value is None]
    if missing:
        rows.append(ConceptRow("corrected_specific_impulse", label, g, U, unit="s",
                               source=OWN_GATE,
                               reason=" and ".join(missing) + " not stated: a missing factor "
                                                             "is never taken as 1"))
        return rows, {}
    if ideal is None:
        rows.append(ConceptRow("corrected_specific_impulse", label, g, U, unit="s",
                               source=OWN_GATE, reason="no ideal Isp from LIQ-4"))
        return rows, {}
    assert inputs.eta_cstar is not None and inputs.eta_cf is not None
    product = inputs.eta_cstar * inputs.eta_cf * ideal
    rows.append(ConceptRow("corrected_specific_impulse", label, g, C, value=product, unit="s",
                           source=OWN_GATE,
                           note=f"η_c* · η_CF · Isp_ideal = {inputs.eta_cstar:.12g} · "
                                f"{inputs.eta_cf:.12g} · {ideal:.12g} s"))
    return rows, {"eta_cstar": inputs.eta_cstar, "eta_cf": inputs.eta_cf,
                  "specific_impulse_ideal": ideal}


def _chamber_rows(basis: ConceptBasis, inputs: ConceptInputs
                  ) -> tuple[list[ConceptRow], dict[str, float]]:
    sizing, geometry = basis.sizing, basis.geometry
    g = "chamber"
    rows: list[ConceptRow] = []
    operands: dict[str, float] = {}

    def from_sizing(key: str, state: RowState = C, note: str = "") -> ConceptRow:
        q = _SIZING[key]
        return _carried(key, _IDEAL_LABELS.get(key, q.label), g, state, sizing.value(key),
                        sizing.unresolved, q.unit, "LIQ-4", note=note)

    for key in ("mass_flow", "oxidiser_mass_flow", "fuel_mass_flow", "throat_area",
                "throat_diameter"):
        rows.append(from_sizing(key))
    rows.append(from_sizing("area_ratio", S, _SOURCE_WORDS.get(
        sizing.definition.area_ratio_source.value, "")))
    for key in ("exit_area", "exit_diameter", "characteristic_velocity", "thrust_coefficient",
                "effective_exhaust_velocity", "specific_impulse"):
        rows.append(from_sizing(key))
    corrections, operands = _corrections(inputs, sizing.value("specific_impulse"))
    rows += corrections
    for key in ("exit_pressure", "exit_mach", "exit_temperature"):
        rows.append(from_sizing(key))
    if sizing.regime:
        rows.append(ConceptRow("flow_regime", "Flow regime at the design ambient", g, C,
                               text=sizing.regime, source="LIQ-4"))
    else:
        rows.append(ConceptRow("flow_regime", "Flow regime at the design ambient", g, U,
                               source="LIQ-4", reason="not recorded by LIQ-4"))
    for key, state in (("characteristic_length", S), ("contraction_ratio", S),
                       ("converging_half_angle", S), ("chamber_volume", C),
                       ("chamber_diameter", C), ("cylinder_length", C), ("converging_length", C),
                       ("injector_to_throat_length", C)):
        rows.append(_carried(key, _GEOMETRY[key].label, g, state, geometry.value(key),
                             geometry.unresolved, _GEOMETRY_UNITS[key], "LIQ-5"))
    return rows, operands


def _branch_rows(basis: ConceptBasis, branch: Branch) -> list[ConceptRow]:
    g, b = "injector", branch.value
    result = basis.injector.branch(branch)
    definition = getattr(basis.injector.definition, b)
    rows: list[ConceptRow] = []

    def from_injector(key: str, state: RowState = C, note: str = "") -> ConceptRow:
        return _carried(key, _BRANCH[key].label, g, state, result.value(key), result.unresolved,
                        _BRANCH_UNITS[key], "LIQ-6", b, note)

    rows.append(from_injector("pressure_drop", S))
    rows.append(from_injector("discharge_coefficient", S))
    stated = definition.density_source is DensitySource.STATED
    rows.append(from_injector("density", S if stated else C,
                              result.density_provenance.get("source", "")))
    for key in ("flow_area", "injection_velocity", "pressure_drop_ratio"):
        rows.append(from_injector(key))
    lines = {line.key: line for line in result.ledger}
    for key, label, _basis in LOSS_TERMS:
        line = lines.get(key)
        if line is None:
            rows.append(ConceptRow(key, label, g, U, unit="Pa", source="LIQ-6", branch=b,
                                   reason="not recorded by LIQ-6"))
        elif line.status == "resolved":
            computed = definition.losses[key].mode is LossMode.LINE_DIAMETER
            rows.append(ConceptRow(key, line.label, g, C if computed else S, value=line.value,
                                   unit="Pa", source="LIQ-6", branch=b, note=line.source))
        else:
            state = NA if line.status == "not_applicable" else U
            rows.append(ConceptRow(key, line.label, g, state, unit="Pa", source="LIQ-6",
                                   branch=b, reason=line.reason or f"{line.status} in LIQ-6",
                                   note=line.source))
    rows.append(from_injector("minimum_known_pressure"))
    rows.append(from_injector("required_pressure"))
    rows += _feed_rows(basis, branch)
    return rows


_MARGINS = (("regulated", "margin_regulated"), ("start", "margin_start"), ("end", "margin_end"))


def _feed_rows(basis: ConceptBasis, branch: Branch) -> list[ConceptRow]:
    g, b = "injector", branch.value
    keys = ["network_drop", "tank_required"] + [m for _n, m in _MARGINS]
    if basis.feed is None:
        return [ConceptRow(k, _FEED[k].label, g, U, unit="Pa", source="SYS-5", branch=b,
                           reason=basis.feed_reason) for k in keys]
    outcome = basis.feed.branch(branch)
    pressures = basis.feed.definition.basis.of(branch).tank_pressures
    rows = [_carried(k, _FEED[k].label, g, C, outcome.quantities.get(k), outcome.unresolved,
                     "Pa", "SYS-5", b) for k in ("network_drop", "tank_required")]
    for name, key in _MARGINS:
        if pressures and name not in pressures:
            rows.append(ConceptRow(key, _FEED[key].label, g, NA, unit="Pa", source="SYS-5",
                                   branch=b, reason="not this branch's pressurization mode "
                                                    "in SYS-4"))
        else:
            rows.append(_carried(key, _FEED[key].label, g, C, outcome.quantities.get(key),
                                 outcome.unresolved, "Pa", "SYS-5", b))
    return rows


def _cycle_rows(req: EngineRequirement) -> list[ConceptRow]:
    """The cycle rows of an engine without a cycle, or with an open one (§4.4)."""
    rows = []
    state, reason = cycle_state(req.feed, req.cycle)
    for key, label, unit, branched in CYCLE_ROWS:
        for branch in (("oxidiser", "fuel") if branched else ("",)):
            rows.append(ConceptRow(key, label, "cycle", state, unit=unit, source=OWN_GATE,
                                   branch=branch, reason=reason,
                                   note="" if state is NA else "filled by LIQ-8 or LIQ-10"))
    return rows


def record_concept(basis: ConceptBasis, inputs: ConceptInputs) -> ConceptRecord:
    """The concept at this design point. The page's Record action is the only caller."""
    inputs = effective_inputs(basis, inputs)
    problems = input_issues(inputs)
    if problems:
        raise ValueError("; ".join(i.message for i in problems))
    chamber, operands = _chamber_rows(basis, inputs)
    contour = build_contour(basis, inputs)
    channel = build_channel(basis, inputs, contour)
    cooling, coolant_source = cooling_rows(basis, inputs.cooling, contour, channel)
    cycle_choice = balanced_cycle(basis)
    if cycle_choice is None:
        cycle, gas_source = _cycle_rows(basis.requirement), {}
    elif cycle_choice is CyclePreference.GAS_GENERATOR:
        cycle, gas_source = power_rows(basis, inputs.power, inputs.turbopump)
    else:                                  # a turbine here reads the cooling rows
        cycle, gas_source = closed_cycle_rows(basis, inputs.power, cooling,
                                              inputs.cooling.coolant, inputs.turbopump)
    closure, expansion_source = closure_rows(basis, inputs.cooling, cooling, cycle)
    rows = (_requirement_rows(basis) + chamber
            + _branch_rows(basis, Branch.OXIDISER) + _branch_rows(basis, Branch.FUEL)
            + cycle + turbopump_rows(basis, inputs.turbopump, cycle_choice, cycle)
            + contour_rows(basis, inputs, contour) + cooling
            + channel_rows(basis, inputs, channel) + closure
            + mass_rows(basis, inputs, contour))
    provenance = {f"LIQ-4 {k}": v for k, v in basis.sizing.provenance.items() if v}
    provenance.update(gas_source)
    provenance.update(coolant_source)
    provenance.update(expansion_source)
    return ConceptRecord(upstream=basis.upstream(), feed_state=basis.feed_state,
                         feed_reason=basis.feed_reason, inputs=inputs, rows=tuple(rows),
                         operands=operands, provenance=provenance, profile=profile(channel))


# =============================================================================
# staleness and status (§7)
# =============================================================================

_GATE_NAMES = {"LIQ-2": "engine requirement", "LIQ-3": "propellant trade",
               "LIQ-4": "thrust-chamber sizing", "LIQ-5": "chamber geometry",
               "LIQ-6": "injector study", "SYS-5": "feed network"}
_ISSUE_GATE = {"sizing": "LIQ-4", "geometry": "LIQ-5", "injector": "LIQ-6"}
NOT_LOADED = "upstream results not loaded"


def stale_reasons(record: ConceptRecord, basis: ConceptBasis | None,
                  issues: Iterable[ConceptIssue], inputs: ConceptInputs,
                  results_present: bool = True) -> list[str]:
    """Every input that differs from what the page would read now; empty when current."""
    if not results_present:
        return [NOT_LOADED]
    reasons: list[str] = []
    if basis is None:
        for issue in issues:
            gate = _ISSUE_GATE.get(issue.field, "")
            reasons.append(f"{gate} {_GATE_NAMES.get(gate, issue.field)}: "
                           f"{issue.code.replace('_', ' ').lower()}".strip())
    else:
        live = {u.gate: u for u in basis.upstream()}
        for gate in ("LIQ-2", "LIQ-3", "LIQ-4", "LIQ-5", "LIQ-6"):
            if live.get(gate) != record.upstream_of(gate):
                reasons.append(f"{gate} {_GATE_NAMES[gate]} changed")
        was, now = record.upstream_of("SYS-5"), live.get("SYS-5")
        if (record.feed_state, was) != (basis.feed_state, now):
            if was is None and now is not None:
                reasons.append("SYS-5 feed network is now available")
            elif was is not None and now is None:
                reasons.append(f"SYS-5 feed network is no longer used: {basis.feed_reason}")
            else:
                reasons.append("SYS-5 feed network changed")
    if effective_inputs(basis, inputs) != record.inputs:
        reasons.append("a stated input on this page changed")
    return reasons


def status(record: ConceptRecord | None, stale: bool, refused: bool) -> tuple[str, str]:
    """(header chip, tone) per §7.4. Open terms are a status, not a warning (L6)."""
    if refused:
        return "Refused", "warning"
    if record is None:
        return "Not recorded", "neutral"
    if stale:
        return "Stale — record again", "warning"
    n = record.open_count
    if n:
        return f"Recorded with {n} open term{'s' if n != 1 else ''}", "neutral"
    return "Recorded", "success"


# =============================================================================
# presentation
# =============================================================================

#: SI unit -> (display unit, scale, format). Keys override by row key.
_UNIT_DISPLAY: dict[str, tuple[str, float, str]] = {
    "N": ("kN", 1.0e-3, ",.6g"), "Pa": ("bar", 1.0e-5, ",.4f"), "s": ("s", 1.0, ",.2f"),
    "K": ("K", 1.0, ",.1f"), "kg/s": ("kg/s", 1.0, ",.4f"), "m²": ("cm²", 1.0e4, ",.4f"),
    "m": ("mm", 1.0e3, ",.2f"), "m³": ("L", 1.0e3, ",.4f"), "m/s": ("m/s", 1.0, ",.2f"),
    "kg/m³": ("kg/m³", 1.0, ",.2f"), "kg/mol": ("g/mol", 1.0e3, ",.3f"),
    "rad": ("°", 180.0 / math.pi, ".4g"), "kg": ("kg", 1.0, ",.6g"), "W": ("kW", 1.0e-3, ",.1f"),
    "W/m²": ("MW/m²", 1.0e-6, ",.4g"), "": ("", 1.0, ".6g"),
    "J/(kg·K)": ("J/(kg·K)", 1.0, ",.1f"), "Pa·s": ("µPa·s", 1.0e6, ",.2f"),
    "W/(m²·K)": ("W/(m²·K)", 1.0, ",.0f"), "J/kg": ("kJ/kg", 1.0e-3, ",.1f"),
    "rad/s": ("rpm", 30.0 / math.pi, ",.0f"), "N·m": ("N·m", 1.0, ",.1f"),
    "m³/s": ("L/s", 1.0e3, ",.3f"),
}
_KEY_DISPLAY: dict[str, tuple[str, float, str]] = {
    "flow_area": ("mm²", 1.0e6, ",.4f"), "pressure_drop_ratio": ("%", 100.0, ".2f"),
    "burn_time": ("s", 1.0, ",.6g"), "thrust_coefficient": ("", 1.0, ".5f"),
    "exit_mach": ("", 1.0, ".4f"), "characteristic_length": ("m", 1.0, ".4g"),
    "exit_diameter": ("mm", 1.0e3, ",.1f"), "exit_area": ("cm²", 1.0e4, ",.2f"),
    "pump_head": ("m", 1.0, ",.1f"), "turbine_flow_share": ("%", 100.0, ".3f"),
    "turbine_bypass": ("%", 100.0, ".3f"), "preburner_share": ("%", 100.0, ".4g"),
    "preburner_drop": ("%", 100.0, ".4g"), "turbine_pressure_ratio": ("", 1.0, ".5g"),
    "turbine_gas_condensed": ("%", 100.0, ".3g"), "turbine_gas_gamma": ("", 1.0, ".5f"),
    "cooled_wall_area": ("m²", 1.0, ",.4g"), "coolant_share": ("%", 100.0, ".4g"),
    "gas_prandtl": ("", 1.0, ".4f"), "heat_load": ("MW", 1.0e-6, ",.4g"),
    "coolant_heat_ceiling": ("MW", 1.0e-6, ",.4g"),
    "bell_fraction": ("%", 100.0, ".4g"), "thrust_to_weight": ("", 1.0, ",.4g"),
    "nozzle_length": ("mm", 1.0e3, ",.1f"), "thrust_chamber_length": ("mm", 1.0e3, ",.1f"),
    "forward_length": ("mm", 1.0e3, ",.1f"), "engine_length": ("mm", 1.0e3, ",.1f"),
    "hot_gas_diameter": ("mm", 1.0e3, ",.1f"), "radial_allowance": ("mm", 1.0e3, ",.1f"),
    "envelope_diameter": ("mm", 1.0e3, ",.1f"),
    "jacket_heat_returned": ("MW", 1.0e-6, ",.4g"), "injection_area": ("mm²", 1.0e6, ",.4f"),
    "combustion_pressure_ratio": ("", 1.0, ".5f"),
    **dict.fromkeys(("isentropic_head", "stage_head", "suction_head"), ("m", 1.0, ",.1f")),
    **dict.fromkeys(("impeller_diameter", "turbine_diameter"), ("mm", 1.0e3, ",.1f")),
    **dict.fromkeys(("specific_speed", "suction_specific_speed", "suction_limit"), ("", 1.0, ",.0f")),
    **dict.fromkeys(("specific_speed_si", "head_ratio", "velocity_ratio"), ("", 1.0, ".4f")),
    "pump_stages": ("", 1.0, ".0f"), "gear_ratio": ("", 1.0, ".4g"), "head_coefficient": ("", 1.0, ".4g"),
    "chamber_wall_area": ("m²", 1.0, ",.4g"), "nozzle_wall_area": ("m²", 1.0, ",.4g"),
    "divergence_efficiency": ("", 1.0, ".4f"), "other_cf_efficiency": ("", 1.0, ".4f"),
    **dict.fromkeys(("rib", "chamber_depth", "throat_depth", "end_depth", "throat_width",
                     "wall_thickness"), ("mm", 1.0e3, ",.3f")),
    "roughness": ("µm", 1.0e6, ",.3g"), "highest_mach": ("", 1.0, ".3f"),
    "highest_velocity": ("m/s", 1.0, ",.1f"),
    # marched on a grid: no more digits than the grid carries (V4_NUMERICS.md)
    **dict.fromkeys(("highest_gas_wall", "highest_coolant_wall", "throat_gas_wall", "throat_coolant_wall"),
                    ("K", 1.0, ",.0f")),
    "throat_coefficient": ("kW/(m²·K)", 1.0e-3, ",.1f"), "pressure_loss": ("bar", 1.0e-5, ",.3g"),
    "lowest_reynolds": ("", 1.0, ".1e"),
    **dict.fromkeys(("lowest_wall_pressure", "exit_wall_pressure"), ("bar", 1.0e-5, ",.2g")),
}
#: The same key can be stated, and then it has the digits it was stated with.
_COMPUTED_DISPLAY: dict[str, tuple[str, float, str]] = {"coolant_outlet_pressure": ("bar", 1.0e-5, ",.1f")}
_STATE_WORDS = {"computed": "Computed", "stated": "Stated", "unresolved": "Unresolved",
                "not_applicable": "Not applicable"}
#: Rows whose note is on the page at all times, not in a tooltip.
_NOTES_SHOWN = (frozenset(GAS_ROWS) | COOLING_NOTE_ROWS | CLOSED_NOTE_ROWS | ENVELOPE_NOTE_ROWS
                | CLOSURE_NOTE_ROWS | CONTOUR_NOTE_ROWS | CHANNEL_NOTE_ROWS | TURBOPUMP_NOTE_ROWS
                | {"pump_head"})
_TEXT_KEYS = frozenset({"feed_architecture", "power_cycle", "design_priority", "flow_regime",
                        "gamma_basis", "nozzle_shape"})
_WORDS = {"pressure_fed": "Pressure-fed", "pump_fed": "Pump-fed",
          "full_flow_staged_combustion": "Full-flow staged combustion"}


def _display(row: ConceptRow) -> tuple[str, float, str]:
    if row.state is RowState.COMPUTED and row.key in _COMPUTED_DISPLAY:
        return _COMPUTED_DISPLAY[row.key]
    return _KEY_DISPLAY.get(row.key) or _UNIT_DISPLAY.get(row.unit, (row.unit, 1.0, ".6g"))


def display_unit(row: ConceptRow) -> str:
    return _display(row)[0]


def state_word(row: ConceptRow) -> str:
    return _STATE_WORDS[row.state.value]


def display_value(row: ConceptRow) -> str:
    """The row's value as shown, or "—" when it has none."""
    if row.value is not None:
        _unit, scale, spec = _display(row)
        return format(row.value * scale, spec)
    if row.text:
        if row.key not in _TEXT_KEYS:
            return row.text
        return _WORDS.get(row.text, row.text.replace("_", " ").capitalize())
    return "—"


def _reason(rows: list[ConceptRow]) -> str:
    unknown = [r for r in rows if not r.known]
    if not unknown:
        return ""
    if len(unknown) == 1 or len({r.reason for r in unknown}) == 1:
        if len(rows) == 2 and len(unknown) == 1:
            return f"{unknown[0].branch.capitalize()}: {unknown[0].reason}"
        return unknown[0].reason
    return " · ".join(f"{r.branch.capitalize()}: {r.reason}" for r in unknown)


def ledger_rows(record: ConceptRecord) -> list[dict[str, Any]]:
    """The ledger for display: one row per quantity, a per-branch quantity in two columns."""
    out: list[dict[str, Any]] = []
    for group, title in GROUPS:
        rows = record.rows_of(group)
        group_branched = any(r.branch for r in rows)
        seen: set[str] = set()
        first = True
        for row in rows:
            if row.key in seen:
                continue
            seen.add(row.key)
            pair = [r for r in rows if r.key == row.key]
            unit, _scale, _spec = _display(row)
            ox = next((r for r in pair if r.branch == "oxidiser"), None)
            fuel = next((r for r in pair if r.branch == "fuel"), None)
            branched = ox is not None
            note = " · ".join(sorted({r.note for r in pair if r.note}))
            reason, known = _reason(pair), next((r for r in pair if r.known), None)
            shown = note if row.key in _NOTES_SHOWN and known is not None else ""
            if shown and reason and known is not None:     # one branch has a value, one a reason
                shown = f"{known.branch.capitalize()}: {known.note}" if known.note else ""
            out.append({
                "rowKey": f"{group}.{row.key}", "group": group, "groupTitle": title,
                "firstInGroup": first, "groupBranched": group_branched,
                "rowLabel": row.label, "branched": branched,
                "rowValue": "" if branched else display_value(row),
                "oxValue": display_value(ox) if ox else "",
                "fuelValue": display_value(fuel) if fuel else "",
                "rowUnit": unit,
                "rowState": "" if branched else _STATE_WORDS[row.state.value],
                "oxState": _STATE_WORDS[ox.state.value] if ox else "",
                "fuelState": _STATE_WORDS[fuel.state.value] if fuel else "",
                "known": all(r.known for r in pair),
                "rowSource": row.source,
                "rowReason": " · ".join(filter(None, (reason, shown))),
                "rowNote": "" if shown else note,
            })
            first = False
    return out


def upstream_rows(record: ConceptRecord) -> list[dict[str, str]]:
    rows = [{"gate": u.gate, "name": _GATE_NAMES[u.gate], "identity": u.fingerprint[:12],
             "rowStatus": u.status} for u in record.upstream]
    if record.feed_state is not FeedState.CURRENT:
        rows.append({"gate": "SYS-5", "name": _GATE_NAMES["SYS-5"], "identity": "—",
                     "rowStatus": record.feed_reason})
    return rows


# =============================================================================
# database context (§6): context, not a check
# =============================================================================

#: LIQ-1 pair -> (oxidizer tokens, fuel tokens). Reviewed table, §6.2 (L1, L2).
PAIR_TOKENS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "sutton-o2-h2": (frozenset({"LIQUID_OXYGEN", "OXYGEN"}),
                     frozenset({"LIQUID_HYDROGEN", "HYDROGEN"})),
    "sutton-o2-rp1": (frozenset({"LIQUID_OXYGEN", "OXYGEN"}), frozenset({"RP_1"})),
    "sutton-o2-ch4": (frozenset({"LIQUID_OXYGEN", "OXYGEN"}), frozenset()),
    "sutton-nto-a50": (frozenset({"NITROGEN_TETROXIDE"}), frozenset({"AEROZINE_50"})),
    "sutton-nto-mmh": (frozenset({"NITROGEN_TETROXIDE"}), frozenset({"MONOMETHYLHYDRAZINE"})),
}
#: LIQ-2 cycle -> catalog token, one to one. TAP_OFF has no LIQ-2 counterpart.
CYCLE_TOKENS: dict[str, str] = {
    CyclePreference.GAS_GENERATOR.value: "GAS_GENERATOR",
    CyclePreference.EXPANDER.value: "EXPANDER",
    CyclePreference.STAGED_COMBUSTION.value: "STAGED_COMBUSTION",
    CyclePreference.FULL_FLOW_STAGED_COMBUSTION.value: "FULL_FLOW_STAGED_COMBUSTION",
}
#: The recorded values shown for a match, in order.
CONTEXT_FIELDS = (("performance.chamber_pressure", "Chamber pressure"),
                  ("performance.thrust_vac", "Vacuum thrust"),
                  ("nozzle.area_ratio", "Area ratio"))


def _own_tokens(catalog, cfg: str) -> dict[str, frozenset[str]]:
    from rocketforge.evidence.engines import EnumValue, SubjectKind

    out: dict[str, set[str]] = {}
    for a in catalog.assertions(cfg):
        if (a.subject.kind is SubjectKind.CONFIGURATION and a.subject.id == cfg
                and isinstance(a.value, EnumValue)):
            out.setdefault(a.field_path, set()).add(a.value.token)
    return {k: frozenset(v) for k, v in out.items()}


def matches_pair(pair_key: str, tokens: Mapping[str, frozenset[str]]) -> bool:
    oxidisers, fuels = PAIR_TOKENS.get(pair_key, (frozenset(), frozenset()))
    return bool(tokens.get("propellants.oxidizer", frozenset()) & oxidisers
                and tokens.get("propellants.fuel", frozenset()) & fuels)


def _recorded(catalog, cfg: str) -> list[dict[str, str]]:
    from rocketforge.evidence.engines import SubjectKind

    from .reference_engine_view import condition_items, reading

    own = [a for a in catalog.assertions(cfg)
           if a.subject.kind is SubjectKind.CONFIGURATION and a.subject.id == cfg]
    rows = []
    for path, label in CONTEXT_FIELDS:
        found = [a for a in own if a.field_path == path]
        if not found:
            rows.append({"label": label, "valueText": "not recorded", "unit": "",
                         "conditions": "", "rowStatus": "", "locator": ""})
        for a in found:
            items = condition_items(a)
            rows.append({"label": label, "valueText": reading(a),
                         "unit": a.unit_as_printed or "",
                         "conditions": (" · ".join(f"{k}: {v}" for k, v in items)
                                        or "no conditions recorded"),
                         "rowStatus": "" if a.status is None
                         else a.status.value.replace("_", " ").capitalize(),
                         "locator": a.locator})
    return rows


def database_context(record: ConceptRecord, catalog) -> dict[str, Any]:
    """Recorded engines with the concept's pair and cycle (§6.2). Gives the concept nothing."""
    entries = catalog.entries()
    tokens = {e.configuration_id: _own_tokens(catalog, e.configuration_id) for e in entries}
    feed = record.row("requirement.feed_architecture")
    cycle = record.row("requirement.power_cycle")
    pair = record.row("requirement.propellant_pair")
    pair_key = pair.note if pair is not None else ""
    pressure_fed = feed is not None and feed.text == FeedArchitecture.PRESSURE_FED.value
    if pressure_fed:
        considered = [c for c, t in tokens.items()
                      if t.get("propellants.oxidizer") and t.get("propellants.fuel")
                      and t.get("architecture.feed")]
        coverage = (f"{len(considered)} of {len(entries)} configurations record a pair and a "
                    "feed architecture; the others are not considered.")
    else:
        considered = [c for c, t in tokens.items()
                      if t.get("propellants.oxidizer") and t.get("propellants.fuel")
                      and t.get("architecture.cycle")]
        coverage = (f"{len(considered)} of {len(entries)} configurations record a pair and a "
                    "cycle; the others are not considered.")
    if feed is None or not feed.known:
        return {"open": "feed architecture open in LIQ-2", "matches": [], "coverage": coverage}
    if not pressure_fed and (cycle is None or not cycle.known):
        return {"open": "cycle open in LIQ-2", "matches": [], "coverage": coverage}
    matches = []
    for entry in entries:
        t = tokens[entry.configuration_id]
        if not matches_pair(pair_key, t):
            continue
        if pressure_fed:
            ok = "PRESSURE_FED" in t.get("architecture.feed", frozenset())
        else:
            assert cycle is not None
            wanted = CYCLE_TOKENS.get(cycle.text)
            ok = wanted is not None and wanted in t.get("architecture.cycle", frozenset())
        if ok:
            matches.append({"configurationId": entry.configuration_id, "label": entry.label,
                            "values": _recorded(catalog, entry.configuration_id)})
    return {"open": "", "matches": matches, "coverage": coverage}
