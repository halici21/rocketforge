"""The QObject the Engine Concept page binds to (LIQ-7 to LIQ-18).

It reads the trade, sizing, geometry, injector and feed-network controllers,
holds the inputs the concept page states (engine mass and its basis, η_c*,
η_CF, the regenerative-cooling, engine-envelope, nozzle-contour and cooling-channel inputs and, for a
pump-fed engine with a stated cycle, that cycle's power-balance and turbopump inputs), and records **only** from
:meth:`recordConcept`. Opening the page, editing an input, expanding the
database context, or any change upstream never records: a change only
re-announces this controller's state, and a recorded concept whose inputs have
moved is reported stale, with each changed input named.
"""

from __future__ import annotations

import math
import pathlib
from dataclasses import replace

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from rocketforge.engine.concept import ConceptInputs, ConceptRecord, MassBasis
from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.engine.envelope import NozzleShape
from rocketforge.engine.requirement import CyclePreference, RequirementFormatError
from rocketforge.engine.sensitivity import range_issue

from ..rowmodel import RowListModel
from . import engine_concept_service as service
from . import engine_package_service as packages
from . import engine_schematic_service as schematic
from . import engine_sensitivity_service as sensitivity
from .engine_channel_service import (
    CHANNEL_FIELD_DISPLAY,
    ROUTE_LABELS,
    channel_caption,
    channel_field_display,
)
from .engine_contour_service import CONTOUR_FIELD_DISPLAY, contour_field_display
from .engine_cooling_service import COOLING_FIELD_DISPLAY, cooling_field_display
from .engine_envelope_service import ENVELOPE_FIELD_DISPLAY, envelope_field_display
from .engine_power_service import FIELD_DISPLAY, field_display
from .engine_turbopump_service import TURBOPUMP_FIELD_DISPLAY, turbopump_field_display

__all__ = ["EngineConceptController"]

LEDGER_ROLES = ("rowKey", "group", "groupTitle", "firstInGroup", "groupBranched", "rowLabel",
                "branched",
                "rowValue", "oxValue", "fuelValue", "rowUnit", "rowState", "oxState",
                "fuelState", "known", "rowSource", "rowReason", "rowNote")
UPSTREAM_ROLES = ("gate", "name", "identity", "rowStatus")
CONTEXT_ROLES = ("configurationId", "label", "valuesText")
#: The cycle schematic (LIQ-12): one model per kind of thing on the drawing.
SCHEMATIC_ROLES = {
    "boxes": ("boxKey", "boxTitle", "boxKind", "boxBoundary", "bx", "by", "bw", "bh",
              "figureX", "figureY", "figureSize", "figurePath", "wheelPath"),
    "values": ("boxKey", "rowId", "shortLabel", "valueText", "valueUnit", "valueMark",
               "valueState", "valueKnown", "fullLabel", "valueSource", "valueWhy", "detail",
               "bx", "by", "bw", "bh"),
    "lines": ("lineKey", "lineKind", "linePath", "headPath", "midX", "midY", "markCount"),
    "kinds": ("kindKey", "kindWord"),
    "notes": ("noteText",),
    "open": ("openNames", "openReason"),
}
POWER_ROLES = ("fieldKey", "fieldLabel", "fieldUnit", "fieldStep", "fieldText")
SENSITIVITY_ROLES = ("inputKey", "inputLabel", "inputUnit", "inputValue", "elasticityText", "barFraction",
                     "effectReason", "rangeText", "rangeIssue", "lowText", "highText", "swingText",
                     "linearText", "endReason", "outputUnit")
GAS_GENERATOR_NOTE = (
    "The LIQ-6 required pressure is read as the pump discharge, so its loss terms must "
    "cover pump discharge to injector. Each pump also carries its share of the "
    "gas-generator flow. The model takes a constant density through a pump; a liquid-hydrogen "
    "pump takes the real propellant once its inlet temperature is stated in the turbopump "
    "inputs, and its efficiency is then each stage's if the stages are stated too. State the exhaust Isp as 0 when the exhaust gives no "
    "thrust. The NASA CEA gas counts the work of the pumps that feed the generator. Stated "
    "gas T, cp and γ replace it; leave them empty to use CEA.")
_SERIES = ("The turbine exhaust enters the main chamber, so the turbine's pressure drop is added "
           "to the pump discharge. Every LIQ-6 loss term is read as upstream of the turbine. The "
           "model takes a constant density through a pump; a liquid-hydrogen pump takes the real "
           "propellant once its inlet temperature is stated in the turbopump inputs, and its efficiency "
           "is then each stage's if the stages are stated too. ")
#: cycle -> (section title, note). A cycle without a model has no entry.
POWER_SECTIONS = {
    CyclePreference.GAS_GENERATOR: ("Power balance · gas generator", GAS_GENERATOR_NOTE),
    CyclePreference.EXPANDER: (
        "Power balance · closed expander",
        _SERIES + "The turbine takes its gas from the cooling section below: the jacket outlet "
        "temperature and pressure, and the coolant flow. Raise the coolant inlet pressure there to "
        "give the turbine more pressure ratio. The flow the turbine does not need bypasses it."),
    CyclePreference.STAGED_COMBUSTION: (
        "Power balance · staged combustion",
        _SERIES + "A preburner O/F below the chamber's gives a fuel-rich drive gas, above it an "
        "oxidiser-rich one. The preburner pressure is an output: the lowest one that closes the "
        "loop. The CEA gas counts the pump work and the jacket heat its propellants bring, and "
        "its row names what is not known. Stated gas T, cp and γ replace it."),
    CyclePreference.FULL_FLOW_STAGED_COMBUSTION: (
        "Power balance · full-flow staged combustion",
        _SERIES + "The fuel-rich gas drives the fuel pump and the oxidiser-rich gas drives the "
        "oxidiser pump. All the propellant passes the two preburners, and each pump delivers at "
        "the higher of the two feed pressures. The CEA gases count the pump work and the jacket "
        "heat their propellants bring, and their rows name what is not known."),
}
COOLING_NOTE = ("A first estimate: the gas side by one correlation, the coolant by its enthalpy "
                "balance. Without a cooling channel below, the wall temperature is yours to state "
                "and the jacket pressure loss comes from LIQ-6. The cooled wall runs from the "
                "injector face; 1 ends it at the throat. The share is of the LIQ-4 branch flow. "
                "State a mean cp only for a coolant without a fluid model, such as RP-1, or to "
                "replace that model. The factor multiplies the correlation's constant: state one "
                "only with a measurement behind it.")
COOLANT_KEYS = (None, "fuel", "oxidiser")
COOLANT_LABELS = ("Not stated", "Fuel", "Oxidiser")
ENVELOPE_NOTE = ("A length and a diameter, not a layout. A bell is stated as a percent of the 15° cone with "
                 "the same area ratio. Without a nozzle contour below, the nozzle runs straight from the "
                 "throat plane. Ahead of the "
                 "injector face come the dome and the mounting, up to the attachment plane. The radial "
                 "allowance covers everything outside the largest hot-gas diameter: wall, manifolds, "
                 "turbopumps and lines. No engine mass is estimated: the mass is the one you state.")
CONTOUR_NOTE = ("One wall from the injector face to the exit: two arcs at the throat, then the cone or one "
                "parabola. Its shape and length are stated above. 0 is a sharp edge; NASA SP-8120 calls 0.4 "
                "behind the throat a usual compromise. Read the two wall angles of a bell from its Figure 5: "
                "for an 80 % bell about 29° and 9° at area ratio 20, and 31° and 8° at 40. The cooling "
                "estimate then takes its heat over this wall.")
CHANNEL_NOTE = ("The channel is laid on the nozzle contour above and gives the wall temperature, the heat "
                "load and the pressure loss; a stated gas-side wall temperature does not "
                "apply. The rib keeps its thickness and the depth is linear in the wall radius "
                "between the three you state. With two passes the count is of both. LIQ-6 keeps "
                "its own jacket loss: copy the result there when they differ.")
NO_CHANNEL_NOTE = ("Optional. Choose a route to compute the wall temperature and the pressure loss from "
                   "the channel's dimensions. It needs the nozzle contour above.")
TURBOPUMP_NOTE = ("Optional. Each pump's speed, stages and head coefficient ψ = g·H/u² size its impellers; the "
                  "inlet temperature gives the real propellant's density, head and vapour pressure. The suction "
                  "limit is a suction specific speed: NASA SP-8109 (p. 63) recommends at most 40 000 with an "
                  "integral inducer and 12 000 without one. In the full-flow cycle the turbine fields are the "
                  "fuel side's. The power balance above keeps its own head.")
CHANNEL_ROUTES = (None, *ROUTE_LABELS)
NOZZLE_SHAPES = (None, NozzleShape.CONICAL, NozzleShape.BELL)
NOZZLE_SHAPE_LABELS = ("Not stated", "Conical", "Bell")
MASS_BASES = (None, MassBasis.DRY, MassBasis.WET, MassBasis.DRY_WITH_ACCESSORIES)
MASS_BASIS_LABELS = ("Not stated", "Dry", "Wet", "Dry with accessories")
UNDER_SIZING = ("LIQ-4 sized the flow with the ideal Isp. A real engine at the same thrust "
                "needs more flow, by the factor 1/(η_c*·η_CF). No corrected flow is computed "
                "here: feeding the factors into sizing would change LIQ-4.")


SENSITIVITY_NOTE = ("Each stated input of this page moves alone by 0.1 % of its value, both ways and twice as far, "
                    "and the concept is recorded again; the upstream records stay. The elasticity is the share "
                    "the row moves for one percent of the input. A range ± records the concept at both ends and "
                    "gives the swing beside its linear estimate. Nothing here changes the record.")


def _parse(text: str) -> tuple[bool, float | None]:
    """``(accepted, value)``. Empty text clears; text that is not a finite number is ignored."""
    text = str(text).strip()
    if not text:
        return True, None
    try:
        value = float(text)
    except ValueError:
        return False, None
    return math.isfinite(value), value


def _text(value: float | None) -> str:
    return "" if value is None else f"{value:.12g}"


class EngineConceptController(QObject):
    """Application-side facade for the Engine Concept page."""

    inputsChanged = Signal()
    resultChanged = Signal()
    contextChanged = Signal()
    sensitivityChanged = Signal()

    def __init__(self, trade_source, sizing_source, geometry_source, injector_source,
                 feed_source, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        self._trade = trade_source
        self._sizing = sizing_source
        self._geometry = geometry_source
        self._injector = injector_source
        self._feed = feed_source
        self._inputs = ConceptInputs()
        self._record: ConceptRecord | None = None
        self._refused = False
        self._message = ""
        self._live = None              # (basis, issues), until something upstream changes
        self._records = 0
        self._context_open = False
        self._catalog = None
        self._context: dict = {}
        self._ledger = RowListModel(LEDGER_ROLES, self)
        self._upstream_model = RowListModel(UPSTREAM_ROLES, self)
        self._context_model = RowListModel(CONTEXT_ROLES, self)
        self._schematic_models = {name: RowListModel(roles, self)
                                  for name, roles in SCHEMATIC_ROLES.items()}
        self._drawing: dict = {}
        self._power_model = RowListModel(POWER_ROLES, self)
        self._cooling_model = RowListModel(POWER_ROLES, self)
        self._envelope_model = RowListModel(POWER_ROLES, self)
        self._contour_model = RowListModel(POWER_ROLES, self)
        self._channel_model = RowListModel(POWER_ROLES, self)
        self._turbopump_model = RowListModel(POWER_ROLES, self)
        self._channel_series: dict = {}
        # LIQ-17: a study of the record, its ranges (SI, by address) and the row it follows
        self._sensitivity_model = RowListModel(SENSITIVITY_ROLES, self)
        self._ranges: dict[str, float] = {}
        self._range_text: dict[str, str] = {}
        self._range_issue: dict[str, str] = {}
        self._study: sensitivity.SensitivityStudy | None = None
        self._run: sensitivity.SensitivityRun | None = None
        self._study_stale = False
        self._study_error = ""
        self._study_output: str | None = None
        self._study_timer = QTimer(self)
        self._study_timer.setInterval(0)
        self._study_timer.timeout.connect(self._study_step)
        self._publish_inputs()
        for source in (trade_source, sizing_source, geometry_source, injector_source,
                       feed_source):
            source.resultChanged.connect(self._on_upstream_changed)

    # -- what the page would read now -------------------------------------

    def _results(self):
        return (self._trade.result(), self._sizing.result(), self._geometry.result(),
                self._injector.result(), self._feed.result())

    def _resolve(self):
        if self._live is None:
            trade, sizing, geometry, injector, feed = self._results()
            self._live = service.resolve_basis(
                trade, sizing, bool(self._sizing.property("resultStale")),
                geometry, bool(self._geometry.property("resultStale")),
                injector, bool(self._injector.property("resultStale")),
                feed, bool(self._feed.property("resultStale")))
        return self._live

    def _on_upstream_changed(self) -> None:
        # Announce only: nothing is recorded here.
        self._live = None
        self._publish_inputs()     # another cycle has other power inputs
        self.inputsChanged.emit()
        self.resultChanged.emit()
        self.sensitivityChanged.emit()   # a study needs the record's own upstream

    def _set_inputs(self, inputs: ConceptInputs) -> None:
        if inputs != self._inputs:
            self._inputs = inputs
            self._publish_inputs()
            self.inputsChanged.emit()
            self.resultChanged.emit()

    # -- stated inputs ------------------------------------------------------

    @Property(str, notify=inputsChanged)
    def engineMassText(self) -> str:
        return _text(self._inputs.engine_mass)

    @Slot(str)
    def setEngineMass(self, text: str) -> None:
        ok, value = _parse(text)
        if ok:
            self._set_inputs(replace(self._inputs, engine_mass=value))

    @Property("QVariantList", constant=True)
    def massBasisOptions(self):
        return list(MASS_BASIS_LABELS)

    @Property(int, notify=inputsChanged)
    def massBasisIndex(self) -> int:
        return MASS_BASES.index(self._inputs.mass_basis)

    @Slot(int)
    def setMassBasis(self, index: int) -> None:
        if 0 <= index < len(MASS_BASES):
            self._set_inputs(replace(self._inputs, mass_basis=MASS_BASES[index]))

    @Property(str, notify=inputsChanged)
    def etaCstarText(self) -> str:
        return _text(self._inputs.eta_cstar)

    @Slot(str)
    def setEtaCstar(self, text: str) -> None:
        ok, value = _parse(text)
        if ok:
            self._set_inputs(replace(self._inputs, eta_cstar=value))

    @Property(str, notify=inputsChanged)
    def etaCfText(self) -> str:
        return _text(self._inputs.eta_cf)

    @Slot(str)
    def setEtaCf(self, text: str) -> None:
        ok, value = _parse(text)
        if ok:
            self._set_inputs(replace(self._inputs, eta_cf=value))

    # -- the power balance (LIQ-8, LIQ-10): a pump-fed engine with a stated cycle --

    def _cycle(self) -> CyclePreference | None:
        return service.balanced_cycle(self._resolve()[0])

    def _publish_inputs(self) -> None:
        shape, contour = self._inputs.envelope.shape, self._inputs.contour
        # every edit upstream passes here, so an engine without a contour costs nothing
        contoured = not contour.empty and not contour.used(shape).empty
        cooling, channel = self._inputs.cooling, self._inputs.channel
        for model, table, inputs in (
                (self._power_model, field_display(self._cycle()), self._inputs.power),
                (self._cooling_model, cooling_field_display(contoured, channel.route is not None),
                 cooling),
                (self._envelope_model, envelope_field_display(shape), self._inputs.envelope),
                (self._contour_model, contour_field_display(shape), contour),
                (self._channel_model, channel_field_display(cooling, channel), channel),
                (self._turbopump_model, turbopump_field_display(self._cycle()), self._inputs.turbopump)):
            rows = []
            for key, label, unit, scale, step in table:
                value = getattr(inputs, key)
                rows.append({"fieldKey": key, "fieldLabel": label, "fieldUnit": unit,
                             "fieldStep": step,
                             "fieldText": _text(None if value is None else value / scale)})
            model.set_rows(rows)

    @Property(QObject, constant=True)
    def powerModel(self):
        return self._power_model

    @Property(bool, notify=inputsChanged)
    def powerApplies(self) -> bool:
        return self._cycle() is not None

    @Property(str, notify=inputsChanged)
    def powerTitle(self) -> str:
        return POWER_SECTIONS.get(self._cycle(), ("", ""))[0]

    @Property(str, notify=inputsChanged)
    def powerNote(self) -> str:
        return POWER_SECTIONS.get(self._cycle(), ("", ""))[1]

    @Slot(str, str)
    def setPower(self, key: str, text: str) -> None:
        scale = next((s for k, _l, _u, s, _st in FIELD_DISPLAY if k == key), None)
        ok, value = _parse(text)
        if scale is None or not ok:
            return
        self._set_inputs(replace(self._inputs, power=replace(
            self._inputs.power, **{key: None if value is None else value * scale})))

    # -- the turbopump (LIQ-16): a pump-fed engine with a modelled cycle ---------

    @Property(QObject, constant=True)
    def turbopumpModel(self):
        return self._turbopump_model

    @Property(str, constant=True)
    def turbopumpNote(self) -> str:
        return TURBOPUMP_NOTE

    @Slot(str, str)
    def setTurbopump(self, key: str, text: str) -> None:
        scale = next((s for k, _l, _u, s, _st in TURBOPUMP_FIELD_DISPLAY if k == key), None)
        ok, value = _parse(text)
        if scale is None or not ok:
            return
        self._set_inputs(replace(self._inputs, turbopump=replace(
            self._inputs.turbopump, **{key: None if value is None else value * scale})))

    # -- regenerative cooling (LIQ-9): any engine ------------------------------

    @Property(QObject, constant=True)
    def coolingModel(self):
        return self._cooling_model

    @Property(str, constant=True)
    def coolingNote(self) -> str:
        return COOLING_NOTE

    @Slot(str, str)
    def setCooling(self, key: str, text: str) -> None:
        scale = next((s for k, _l, _u, s, _st in COOLING_FIELD_DISPLAY if k == key), None)
        ok, value = _parse(text)
        if scale is None or not ok:
            return
        self._set_inputs(replace(self._inputs, cooling=replace(
            self._inputs.cooling, **{key: None if value is None else value * scale})))

    @Property("QVariantList", constant=True)
    def coolantOptions(self):
        return list(COOLANT_LABELS)

    @Property(int, notify=inputsChanged)
    def coolantIndex(self) -> int:
        return COOLANT_KEYS.index(self._inputs.cooling.coolant)

    @Slot(int)
    def setCoolant(self, index: int) -> None:
        if 0 <= index < len(COOLANT_KEYS):
            self._set_inputs(replace(self._inputs, cooling=replace(
                self._inputs.cooling, coolant=COOLANT_KEYS[index])))

    # -- length and envelope (LIQ-11): any engine -------------------------------

    @Property(QObject, constant=True)
    def envelopeModel(self):
        return self._envelope_model

    @Property(str, constant=True)
    def envelopeNote(self) -> str:
        return ENVELOPE_NOTE

    @Slot(str, str)
    def setEnvelope(self, key: str, text: str) -> None:
        scale = next((s for k, _l, _u, s, _st in ENVELOPE_FIELD_DISPLAY if k == key), None)
        ok, value = _parse(text)
        if scale is None or not ok:
            return
        self._set_inputs(replace(self._inputs, envelope=replace(
            self._inputs.envelope, **{key: None if value is None else value * scale})))

    @Property("QVariantList", constant=True)
    def nozzleShapeOptions(self):
        return list(NOZZLE_SHAPE_LABELS)

    @Property(int, notify=inputsChanged)
    def nozzleShapeIndex(self) -> int:
        return NOZZLE_SHAPES.index(self._inputs.envelope.shape)

    @Slot(int)
    def setNozzleShape(self, index: int) -> None:
        if 0 <= index < len(NOZZLE_SHAPES):
            self._set_inputs(replace(self._inputs, envelope=replace(
                self._inputs.envelope, shape=NOZZLE_SHAPES[index])))

    # -- the nozzle contour (LIQ-14): any engine --------------------------------

    @Property(QObject, constant=True)
    def contourModel(self):
        return self._contour_model

    @Property(str, constant=True)
    def contourNote(self) -> str:
        return CONTOUR_NOTE

    @Slot(str, str)
    def setContour(self, key: str, text: str) -> None:
        scale = next((s for k, _l, _u, s, _st in CONTOUR_FIELD_DISPLAY if k == key), None)
        ok, value = _parse(text)
        if scale is None or not ok:
            return
        self._set_inputs(replace(self._inputs, contour=replace(
            self._inputs.contour, **{key: None if value is None else value * scale})))

    # -- the cooling channel (LIQ-15): any engine -------------------------------

    @Property(QObject, constant=True)
    def channelModel(self):
        return self._channel_model

    @Property("QVariantList", constant=True)
    def channelRouteOptions(self):
        return ["No channel", *ROUTE_LABELS.values()]

    @Property(int, notify=inputsChanged)
    def channelRouteIndex(self) -> int:
        return CHANNEL_ROUTES.index(self._inputs.channel.route)

    @Slot(int)
    def setChannelRoute(self, index: int) -> None:
        if 0 <= index < len(CHANNEL_ROUTES):
            self._set_inputs(replace(self._inputs, channel=replace(
                self._inputs.channel, route=CHANNEL_ROUTES[index])))

    @Property(str, notify=inputsChanged)
    def channelNote(self) -> str:
        return NO_CHANNEL_NOTE if self._inputs.channel.route is None else CHANNEL_NOTE

    @Slot(str, str)
    def setChannel(self, key: str, text: str) -> None:
        scale = next((s for k, _l, _u, s, _st in CHANNEL_FIELD_DISPLAY if k == key), None)
        ok, value = _parse(text)
        if scale is None or not ok:
            return
        self._set_inputs(replace(self._inputs, channel=replace(
            self._inputs.channel, **{key: None if value is None else value * scale})))

    @Property(bool, notify=resultChanged)
    def hasChannelProfile(self) -> bool:
        return self._record is not None and bool(self._record.profile)

    @Property("QVariantMap", notify=resultChanged)
    def channelSeries(self):
        """Quantity -> one curve per pass, over the axial position. From the record only."""
        return self._channel_series

    @Property(str, notify=resultChanged)
    def channelCaption(self) -> str:
        return channel_caption(self._record)

    @Property(float, notify=resultChanged)
    def channelWallLimit(self) -> float:
        """The recorded limit, K; not a number when none is stated."""
        limit = None if self._record is None else self._record.inputs.channel.wall_limit
        return math.nan if limit is None else limit

    def _effective(self) -> ConceptInputs:
        return service.effective_inputs(self._resolve()[0], self._inputs)

    @Property("QVariantList", notify=inputsChanged)
    def issues(self):
        """Every reason Record would refuse now: the chain (§3), then this page's inputs."""
        return self.upstreamIssues + self.inputIssues

    @staticmethod
    def _issue_rows(found):
        return [{"code": i.code, "field": i.field, "message": i.message} for i in found]

    @Property("QVariantList", notify=inputsChanged)
    def upstreamIssues(self):
        """What another page must fix first. The page shows it above its inputs."""
        return self._issue_rows(self._resolve()[1])

    @Property("QVariantList", notify=inputsChanged)
    def inputIssues(self):
        return self._issue_rows(service.input_issues(self._effective()))

    @Property(bool, notify=inputsChanged)
    def canRecord(self) -> bool:
        return self._resolve()[0] is not None and not service.input_issues(self._effective())

    # -- recording ----------------------------------------------------------

    @Slot()
    def recordConcept(self) -> None:
        """The only entry point that records (§7.1)."""
        basis, issues = self._resolve()
        problems = list(issues) + list(service.input_issues(self._effective()))
        if basis is None or problems:
            self._refused = True
            self._message = ("Not recorded: " + "; ".join(i.code for i in problems)
                             if problems else "Not recorded.")
            self.resultChanged.emit()
            return
        self._record = service.record_concept(basis, self._inputs)
        self._records += 1
        self._refused = False
        warned = len(self._warnings())
        self._message = (f"Recorded: {len(self._record.rows)} rows, "
                         f"{self._record.open_count} open"
                         + (f", {warned} warning{'s' if warned != 1 else ''}." if warned else "."))
        self._publish()

    def _publish(self) -> None:
        record = self._record
        self._ledger.set_rows([] if record is None else service.ledger_rows(record))
        self._upstream_model.set_rows([] if record is None else service.upstream_rows(record))
        self._publish_schematic()
        self._channel_series = service.profile_series(record)
        self._forget_study()
        self._refresh_context()
        self.inputsChanged.emit()
        self.resultChanged.emit()

    def _publish_schematic(self) -> None:
        """The cycle schematic, from the record only (LIQ-12 §2)."""
        self._drawing = {}
        if self._record is not None:
            top = schematic.topology(self._record)
            self._drawing = {**schematic.layout(top), "description": schematic.describe(top),
                             "notes": [{"noteText": n} for n in top.notes],
                             "open": schematic.open_values(top)}
        for name, model in self._schematic_models.items():
            model.set_rows(self._drawing.get(name, []))

    def result(self) -> ConceptRecord | None:
        return self._record

    @Property(int, notify=resultChanged)
    def recordCount(self) -> int:
        """How many times Record has recorded. For the runtime checks."""
        return self._records

    @Property(bool, notify=resultChanged)
    def hasResult(self) -> bool:
        return self._record is not None

    def _stale_reasons(self) -> list[str]:
        if self._record is None:
            return []
        basis, issues = self._resolve()
        present = any(r is not None for r in self._results()[:4])
        return service.stale_reasons(self._record, basis, issues, self._inputs, present)

    @Property(bool, notify=resultChanged)
    def resultStale(self) -> bool:
        return bool(self._stale_reasons())

    @Property("QVariantList", notify=resultChanged)
    def staleReasons(self):
        return self._stale_reasons()

    @Property(bool, notify=resultChanged)
    def resultOk(self) -> bool:
        return self._record is not None and not self._refused

    @Property(str, notify=resultChanged)
    def resultStatus(self) -> str:
        if self._record is None:
            return ""
        return "refused" if self._refused else "ok"

    @Property(str, notify=resultChanged)
    def statusLabel(self) -> str:
        return service.status(self._record, self.resultStale, self._refused)[0]

    @Property(str, notify=resultChanged)
    def statusTone(self) -> str:
        return service.status(self._record, self.resultStale, self._refused)[1]

    @Property(str, notify=resultChanged)
    def message(self) -> str:
        return self._message

    @Property(int, notify=resultChanged)
    def openCount(self) -> int:
        return 0 if self._record is None else self._record.open_count

    @Property(bool, notify=resultChanged)
    def correctedShown(self) -> bool:
        if self._record is None:
            return False
        row = self._record.row("chamber.corrected_specific_impulse")
        return row is not None and row.known

    def _warnings(self):
        if self._record is None:
            return ()
        return (service.power_warnings(self._record)
                + service.closed_cycle_warnings(self._record)
                + service.cooling_warnings(self._record)
                + service.envelope_warnings(self._record)
                + service.contour_warnings(self._record)
                + service.channel_warnings(self._record)
                + service.turbopump_warnings(self._record)
                + service.agreement_warnings(self._record))

    @Property("QVariantList", notify=resultChanged)
    def warnings(self):
        """The record's warnings (LIQ-8 §5, LIQ-9 §5, LIQ-11 §5, LIQ-14 §7, LIQ-15 §6), read from its own rows."""
        return [{"code": w.code, "message": w.message} for w in self._warnings()]

    @Property(str, constant=True)
    def underSizingNote(self) -> str:
        return UNDER_SIZING

    @Property(QObject, constant=True)
    def ledgerModel(self):
        return self._ledger

    @Property(QObject, constant=True)
    def upstreamModel(self):
        return self._upstream_model

    # -- the cycle schematic (LIQ-12) ------------------------------------------

    @Property(QObject, constant=True)
    def schematicBoxes(self):
        return self._schematic_models["boxes"]

    @Slot(str, result=bool)
    def hasSchematicBox(self, key: str) -> bool:
        """Whether the recorded concept has this component (the Engine Design selection)."""
        return any(box["boxKey"] == key for box in self._drawing.get("boxes", []))

    @Property(QObject, constant=True)
    def schematicValues(self):
        return self._schematic_models["values"]

    @Property(QObject, constant=True)
    def schematicLines(self):
        return self._schematic_models["lines"]

    @Property(QObject, constant=True)
    def schematicKinds(self):
        return self._schematic_models["kinds"]

    @Property(QObject, constant=True)
    def schematicNotes(self):
        return self._schematic_models["notes"]

    @Property(QObject, constant=True)
    def schematicOpen(self):
        return self._schematic_models["open"]

    @Property(str, notify=resultChanged)
    def schematicTitle(self) -> str:
        return self._drawing.get("title", "")

    @Property(str, notify=resultChanged)
    def schematicDescription(self) -> str:
        return self._drawing.get("description", "")

    @Property(float, notify=resultChanged)
    def schematicWidth(self) -> float:
        return self._drawing.get("width", 0.0)

    @Property(float, notify=resultChanged)
    def schematicHeight(self) -> float:
        return self._drawing.get("height", 0.0)

    @Property(bool, notify=resultChanged)
    def schematicHasBoundary(self) -> bool:
        return any(box["boxBoundary"] for box in self._drawing.get("boxes", []))

    # -- the database context (§6): read only when opened --------------------

    @Property(bool, notify=contextChanged)
    def contextOpen(self) -> bool:
        return self._context_open

    @Slot(bool)
    def setContextOpen(self, open_: bool) -> None:
        if bool(open_) == self._context_open:
            return
        self._context_open = bool(open_)
        self._refresh_context()

    def _refresh_context(self) -> None:
        if not self._context_open or self._record is None:
            self._context = {}
        else:
            if self._catalog is None:
                from .reference_engine_catalog import load_reference_engines

                self._catalog = load_reference_engines()
            self._context = service.database_context(self._record, self._catalog)
        rows = []
        for match in self._context.get("matches", []):
            lines = [f"{v['label']}: {v['valueText']}"
                     + (f" · {v['conditions']}" if v["conditions"] else "")
                     + (f" · {v['rowStatus']}" if v["rowStatus"] else "")
                     + (f" · {v['locator']}" if v["locator"] else "")
                     for v in match["values"]]
            rows.append({"configurationId": match["configurationId"], "label": match["label"],
                         "valuesText": "\n".join(lines)})
        self._context_model.set_rows(rows)
        self.contextChanged.emit()

    @Property(QObject, constant=True)
    def contextModel(self):
        return self._context_model

    @Property(str, notify=contextChanged)
    def contextNote(self) -> str:
        """What the open section says above its list."""
        if not self._context_open:
            return ""
        if self._record is None:
            return "Record a concept to list recorded engines with the same pair and cycle."
        if self._context.get("open"):
            return f"No list is formed: {self._context['open']}."
        if not self._context.get("matches"):
            return ("No matching engine recorded. This means none is recorded, not that none "
                    "exists.")
        return ""

    @Property(str, notify=contextChanged)
    def contextCoverage(self) -> str:
        return self._context.get("coverage", "") if self._context_open else ""

    # -- persistence (§7.3) -------------------------------------------------

    @Property(str, notify=resultChanged)
    def recordJson(self) -> str:
        return "" if self._record is None else self._record.to_json()

    # -- sensitivity (LIQ-17): a study of the record --------------------------

    def _choices(self) -> tuple:
        return () if self._record is None else sensitivity.output_choices(self._record)

    def _forget_study(self) -> None:
        """A new record: no study, nothing running. The ranges and the followed row stay where they still apply."""
        if self._run is not None:
            self._run.cancel()
        self._run, self._study, self._study_stale, self._study_error = None, None, False, ""
        self._study_timer.stop()
        if self._study_output not in {r.id for r in self._choices()}:
            self._study_output = None
        self._publish_study()

    def _study_blocker(self) -> str:
        if self._record is None:
            return "Record the concept first."
        basis, issues = self._resolve()
        present = any(r is not None for r in self._results()[:4])
        if basis is None or service.stale_reasons(self._record, basis, issues, self._record.inputs, present):
            return "The upstream records changed since this record: record again first."
        if not sensitivity.study_inputs(self._record):
            return "This record states no number to move."
        return ""

    def _publish_study(self) -> None:
        if self._record is None:
            rows = []
        elif self._study is not None and self._study_output is not None:
            rows = sensitivity.effect_rows(self._study, self._study_output)
        else:
            rows = [{"inputKey": i.address, "inputLabel": i.label, "inputUnit": i.unit,
                     "inputValue": format(i.value / i.scale, ".6g"), "elasticityText": "—", "barFraction": 0.0,
                     "effectReason": "", "rangeText": "", "lowText": "—", "highText": "—", "swingText": "—",
                     "linearText": "—", "endReason": "", "outputUnit": ""}
                    for i in sensitivity.study_inputs(self._record)]
        for line in rows:                  # the range fields show what is typed now
            line["rangeText"] = self._range_text.get(line["inputKey"], "")
            line["rangeIssue"] = self._range_issue.get(line["inputKey"], "")
        self._sensitivity_model.set_rows(rows)
        self.sensitivityChanged.emit()

    @Property(QObject, constant=True)
    def sensitivityModel(self):
        return self._sensitivity_model

    @Property(str, constant=True)
    def sensitivityNote(self) -> str:
        return SENSITIVITY_NOTE

    @Property("QStringList", notify=sensitivityChanged)
    def sensitivityChoices(self) -> list[str]:
        titles = dict(service.GROUPS)
        return [f"{titles.get(r.group, r.group)} · {r.label}" + (f" · {r.branch.capitalize()}" if r.branch else "")
                for r in self._choices()]

    @Property("QStringList", notify=sensitivityChanged)
    def sensitivityChoiceIds(self) -> list[str]:
        """The rows of ``sensitivityChoices``, by id. For the runtime checks."""
        return [r.id for r in self._choices()]

    @Property(int, notify=sensitivityChanged)
    def sensitivityOutput(self) -> int:
        ids = [r.id for r in self._choices()]
        return ids.index(self._study_output) if self._study_output in ids else -1

    @Property(str, notify=sensitivityChanged)
    def sensitivityUnit(self) -> str:
        row = None if self._record is None or self._study_output is None else self._record.row(self._study_output)
        return "" if row is None else service.display_unit(row)

    @Slot(int)
    def chooseSensitivityOutput(self, index: int) -> None:
        choices = self._choices()
        self._study_output = choices[index].id if 0 <= index < len(choices) else None
        self._publish_study()

    @Slot(str, str)
    def setSensitivityRange(self, key: str, text: str) -> None:
        entry = next((i for i in (sensitivity.study_inputs(self._record) if self._record else ()) if i.address == key),
                     None)
        ok, value = _parse(text)
        if entry is None or not ok:
            return
        before = dict(self._ranges)
        self._range_text[key] = str(text).strip()
        self._range_issue.pop(key, None)
        self._ranges.pop(key, None)
        if value is not None:
            issue = range_issue(entry.kind, value)
            if issue:
                self._range_issue[key] = issue
            else:
                self._ranges[key] = value * entry.scale
        if self._study is not None and self._ranges != before:
            self._study_stale = True
        self._publish_study()

    @Property(bool, notify=sensitivityChanged)
    def canRunSensitivity(self) -> bool:
        return self._run is None and not self._study_blocker()

    @Property(str, notify=sensitivityChanged)
    def sensitivityBlocker(self) -> str:
        return "" if self._run is not None else self._study_blocker()

    @Property(bool, notify=sensitivityChanged)
    def sensitivityRunning(self) -> bool:
        return self._run is not None

    @Property(bool, notify=sensitivityChanged)
    def hasSensitivity(self) -> bool:
        return self._study is not None

    @Property(bool, notify=sensitivityChanged)
    def sensitivityStale(self) -> bool:
        return self._study is not None and self._study_stale

    @Property(float, notify=sensitivityChanged)
    def sensitivityProgress(self) -> float:
        run = self._run
        return 0.0 if run is None else run.made / max(run.planned, 1)

    @Property(str, notify=sensitivityChanged)
    def sensitivityStatus(self) -> str:
        if self._run is not None:
            return f"{self._run.made} of about {self._run.planned} records"
        if self._study_error:
            return self._study_error
        if self._study is not None:
            done = (f"{self._study.records} records" if self._study.complete
                    else f"Cancelled after {self._study.records} records: the inputs finished so far")
            return ("Stale: a range changed. Run again. " if self._study_stale else "") + done
        if self._record is None:
            return ""
        inputs = sensitivity.study_inputs(self._record)
        ranged = {k: v for k, v in self._ranges.items() if k in {i.address for i in inputs}}
        return (f"{len(inputs)} inputs: about {sensitivity.planned_records(self._record, ranged)} records")

    @Slot()
    def runSensitivity(self) -> None:
        if not self.canRunSensitivity:
            return
        basis = self._resolve()[0]
        known = {i.address for i in sensitivity.study_inputs(self._record)}
        self._run = sensitivity.SensitivityRun(basis, self._record,
                                               {k: v for k, v in self._ranges.items() if k in known})
        self._study, self._study_stale, self._study_error = None, False, ""
        self._publish_study()
        self._study_timer.start()

    @Slot()
    def cancelSensitivity(self) -> None:
        if self._run is not None:
            self._run.cancel()
            self._study_step()

    def _study_step(self) -> None:
        run = self._run
        if run is None:
            self._study_timer.stop()
            return
        try:
            more = run.step()
        except Exception as error:     # a record that raised: the study stops here and says why
            run.cancel()
            more = False
            self._study_error = f"Stopped after {run.made} records: {error}"
        if more:
            self.sensitivityChanged.emit()
            return
        self._study_timer.stop()
        self._run, self._study = None, run.result()
        self._publish_study()

    @Slot(str, result=bool)
    def loadRecordJson(self, text: str) -> bool:
        try:
            record = ConceptRecord.from_json(text)
        except RequirementFormatError as error:
            self._message = f"Not loaded: {error}"
            self.resultChanged.emit()
            return False
        self._record = record
        self._refused = False
        self._message = "Loaded a recorded concept."
        self._publish()
        return True

    @Slot(result=bool)
    def copyRecord(self) -> bool:
        """The recorded concept on the clipboard, for Vehicle Stability (AER-6d)."""
        clipboard = QGuiApplication.clipboard()
        if self._record is None or clipboard is None:
            return False
        clipboard.setText(self._record.to_json())
        return True

    @Slot(str, result=bool)
    def exportPackage(self, location: str) -> bool:
        """The analysis package (LIQ-18) as one new folder inside this one. The record does not change."""
        if self._record is None:
            return False
        url = QUrl(str(location))
        parent = pathlib.Path(url.toLocalFile() if url.isLocalFile() else str(location))
        program = f"RocketForge {QGuiApplication.applicationVersion()}".strip()
        try:
            package = packages.build_package(self._record, program)
            folder = packages.write_package(package, parent)
        except OSError as error:
            self._message = f"Not exported: {error}"
            self.resultChanged.emit()
            return False
        count = len(package.tables)
        self._message = (f"Exported to {folder}: {count} table{'' if count == 1 else 's'}. "
                         f"{packages.MANIFEST_FILE} names what is absent and why."
                         + (" The record is stale: the package is the record's, not this page's."
                            if self.resultStale else ""))
        self.resultChanged.emit()
        return True

    @Slot(str, result=bool)
    def saveRecord(self, location: str) -> bool:
        if self._record is None:
            return False
        url = QUrl(str(location))
        path = pathlib.Path(url.toLocalFile() if url.isLocalFile() else str(location))
        try:
            path.write_text(self._record.to_json(), encoding="utf-8")
        except OSError as error:
            self._message = f"Not saved: {error}"
            self.resultChanged.emit()
            return False
        return True
