"""LIQ-17: the sensitivity of a recorded concept to the stated inputs of its page.

``LIQ17_SENSITIVITY.md``. A study records the concept again with one input
moved at a time (§2, §3) and, where the designer states a range, at both ends
of it (§4). The record itself is not changed and the study is not saved in it
(§7). The difference formulas and the test of a settled derivative are
``engine.sensitivity``'s; this module records, collects and lays out.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from rocketforge.engine.concept import GATES, GROUPS, ConceptInputs, ConceptRecord, ConceptRow, RowState
from rocketforge.engine.sensitivity import (
    SETTLED_FLOOR,
    STEP,
    InputKind,
    Slope,
    edge_offset,
    elasticity,
    input_kind,
    range_issue,
    settled,
    slope,
    stated_numbers,
    with_value,
)

from .engine_channel_service import CHANNEL_FIELD_DISPLAY
from .engine_contour_service import CONTOUR_FIELD_DISPLAY
from .engine_cooling_service import COOLING_FIELD_DISPLAY
from .engine_envelope_service import ENVELOPE_FIELD_DISPLAY
from .engine_power_service import FIELD_DISPLAY as POWER_FIELD_DISPLAY
from .engine_turbopump_service import TURBOPUMP_FIELD_DISPLAY

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis

__all__ = ["Effect", "SensitivityRun", "SensitivityStudy", "StudyInput", "effect_rows", "input_display",
           "output_choices", "planned_records", "study_inputs"]

#: (label, page unit, SI per page unit) of every number the page states, by address.
_TOP_DISPLAY = {"eta_cstar": ("η<sub>c*</sub>", "", 1.0), "eta_cf": ("η<sub>CF</sub>", "", 1.0),
                "engine_mass": ("Engine mass", "kg", 1.0)}
_BLOCK_DISPLAY = (("power", POWER_FIELD_DISPLAY), ("turbopump", TURBOPUMP_FIELD_DISPLAY),
                  ("cooling", COOLING_FIELD_DISPLAY), ("channel", CHANNEL_FIELD_DISPLAY),
                  ("envelope", ENVELOPE_FIELD_DISPLAY), ("contour", CONTOUR_FIELD_DISPLAY))


def input_display() -> dict[str, tuple[str, str, float]]:
    out = dict(_TOP_DISPLAY)
    for block, table in _BLOCK_DISPLAY:
        out.update({f"{block}.{key}": (label, unit, scale) for key, label, unit, scale, _step in table})
    return out


_DISPLAY = input_display()

ZERO_REASON = "the input is zero: a relative step needs a value; a range still works"
WHOLE_REASON = "a whole number has no derivative; a range still works"


@dataclass(frozen=True, slots=True)
class StudyInput:
    """One stated number of the record, as the page shows it."""

    address: str
    label: str
    unit: str            # the page's
    scale: float         # SI per page unit
    kind: InputKind
    value: float         # SI


def study_inputs(record: ConceptRecord) -> tuple[StudyInput, ...]:
    """Every number the record's page states (§2), in page order."""
    out = []
    for address, value in stated_numbers(record.inputs):
        label, unit, scale = _DISPLAY[address]
        out.append(StudyInput(address, label, unit, scale, input_kind(address, value), value))
    return tuple(out)


def output_choices(record: ConceptRecord) -> tuple[ConceptRow, ...]:
    """The rows a study can follow: Computed, with a value, and not carried from upstream (§2, §5)."""
    order = {group: i for i, (group, _title) in enumerate(GROUPS)}
    rows = [r for r in record.rows
            if r.state is RowState.COMPUTED and r.value is not None and r.source not in GATES]
    return tuple(sorted(rows, key=lambda r: order.get(r.group, len(order))))


def planned_records(record: ConceptRecord, ranges: Mapping[str, float]) -> int:
    """Four records for each real input and two for each range; an edge adds one more (§3.3)."""
    return sum(4 * (i.kind is InputKind.REAL) + 2 * (i.address in ranges) for i in study_inputs(record))


# =============================================================================
# one input on one row
# =============================================================================

@dataclass(frozen=True, slots=True)
class Effect:
    """What one input does to one row. A number that is ``None`` says why in its reason."""

    derivative: float | None = None      # ∂y/∂x in SI, when settled
    check: float | None = None           # the same at twice the step
    side: int = 0                        # 0 central, ±1 one-sided
    elasticity: float | None = None
    reason: str = ""                     # why there is no derivative
    low: float | None = None             # the row at x₀ − Δ
    high: float | None = None            # the row at x₀ + Δ
    end_reason: str = ""                 # why an end is missing


@dataclass(frozen=True, slots=True)
class SensitivityStudy:
    """A study of one record (§7)."""

    record: ConceptRecord
    inputs: tuple[StudyInput, ...]
    ranges: Mapping[str, float]                       # SI half-widths, by address
    effects: Mapping[tuple[str, str], Effect]         # (address, row id)
    records: int
    complete: bool                                    # False when it was cancelled

    def effect(self, address: str, row_id: str) -> Effect | None:
        return self.effects.get((address, row_id))


@dataclass(slots=True)
class _Sample:
    values: dict[str, float] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)
    refusal: str = ""

    def why(self, row_id: str) -> str:
        return self.refusal or self.reasons.get(row_id, "the row is not in this record")


def _where(k: int) -> str:
    return "x₀" + ("" if k == 0 else f" {'+' if k > 0 else '−'} {'' if abs(k) == 1 else abs(k)}h")


def _derivatives(entry: StudyInput, outputs: tuple[ConceptRow, ...],
                 samples: dict[int, _Sample]) -> dict[str, Effect]:
    if entry.kind is InputKind.ZERO:
        return {r.id: Effect(reason=ZERO_REASON) for r in outputs}
    if entry.kind is InputKind.WHOLE:
        return {r.id: Effect(reason=WHOLE_REASON) for r in outputs}
    step = STEP * abs(entry.value)
    out = {}
    for row in outputs:
        known = {0: row.value, **{k: s.values[row.id] for k, s in samples.items() if row.id in s.values}}
        found: Slope | None = slope(known, step)
        if found is None:
            k = next((k for k in (1, -1, 2, -2, 4, -4) if k in samples and row.id not in samples[k].values), None)
            out[row.id] = Effect(reason="the samples do not make a difference" if k is None
                                 else f"{samples[k].why(row.id)} (at {_where(k)})")
            continue
        scale = max(abs(v) for v in known.values())
        if not settled(found, entry.value, scale):
            e1, e2 = elasticity(found.value, entry.value, row.value), elasticity(found.check, entry.value, row.value)
            pair = (f"elasticity {e1:.4g} at the step and {e2:.4g} at twice the step" if e1 is not None
                    else f"derivative {found.value:.4g} at the step and {found.check:.4g} at twice the step")
            out[row.id] = Effect(check=found.check, side=found.side, reason=f"not settled: {pair}")
            continue
        out[row.id] = Effect(derivative=found.value, check=found.check, side=found.side,
                             elasticity=elasticity(found.value, entry.value, row.value))
    return out


# =============================================================================
# the run (§7): one record per step
# =============================================================================

class SensitivityRun:
    """One study, one record at a time, so that a page can show progress and cancel."""

    def __init__(self, basis: ConceptBasis, record: ConceptRecord, ranges: Mapping[str, float],
                 recorder: Callable[[Any, ConceptInputs], ConceptRecord] | None = None) -> None:
        if recorder is None:
            from .engine_concept_service import record_concept
            recorder = record_concept
        self._basis, self._record, self._recorder = basis, record, recorder
        self._inputs = study_inputs(record)
        known = {i.address: i for i in self._inputs}
        for address, width in ranges.items():
            if address not in known:
                raise ValueError(f"not an input of this record: {address!r}")
            issue = range_issue(known[address].kind, width)
            if issue:
                raise ValueError(f"{known[address].label}: {issue}")
        self._ranges = dict(ranges)
        self._outputs = output_choices(record)
        self._effects: dict[tuple[str, str], Effect] = {}
        self._index = 0
        self._queue: list[tuple[int | str, float]] = []
        self._samples: dict[int, _Sample] = {}
        self._ends: dict[str, _Sample] = {}
        self._edges_asked = False
        self._made = 0
        self._planned = planned_records(record, ranges)
        self._cancelled = False
        self._load()

    # -- the queue of one input ------------------------------------------------

    def _load(self) -> None:
        while self._index < len(self._inputs):
            entry = self._inputs[self._index]
            self._samples, self._ends, self._edges_asked = {}, {}, False
            if entry.kind is InputKind.REAL:
                h = STEP * abs(entry.value)
                self._queue = [(k, entry.value + k * h) for k in (1, -1, 2, -2)]
            else:
                self._queue = []
            width = self._ranges.get(entry.address)
            if width is not None:
                self._queue += [("low", entry.value - width), ("high", entry.value + width)]
            if self._queue:
                return
            self._finish_input()

    def _finish_input(self) -> None:
        entry = self._inputs[self._index]
        effects = _derivatives(entry, self._outputs, self._samples)
        low, high = self._ends.get("low"), self._ends.get("high")
        for row in self._outputs:
            effect = effects[row.id]
            if entry.address in self._ranges:
                ends = {end: (s.values.get(row.id), s.why(row.id)) for end, s in (("low", low), ("high", high))
                        if s is not None}
                missing = [f"{word}: {ends[end][1]}" for end, word in (("low", "x₀ − Δ"), ("high", "x₀ + Δ"))
                           if end in ends and ends[end][0] is None]
                effect = Effect(effect.derivative, effect.check, effect.side, effect.elasticity, effect.reason,
                                ends.get("low", (None, ""))[0], ends.get("high", (None, ""))[0],
                                "; ".join(missing))
            self._effects[(entry.address, row.id)] = effect
        self._index += 1

    def _record_at(self, value: float) -> _Sample:
        entry = self._inputs[self._index]
        try:
            found = self._recorder(self._basis, with_value(self._record.inputs, entry.address, value))
        except ValueError as error:
            return _Sample(refusal=str(error))
        sample = _Sample()
        for row in found.rows:
            if row.state is RowState.COMPUTED and row.value is not None:
                sample.values[row.id] = row.value
            else:
                sample.reasons[row.id] = row.reason or f"the row is {row.state.value.replace('_', ' ')}"
        return sample

    # -- stepping ------------------------------------------------------------

    @property
    def done(self) -> bool:
        return self._cancelled or self._index >= len(self._inputs)

    @property
    def made(self) -> int:
        return self._made

    @property
    def planned(self) -> int:
        return max(self._planned, self._made)

    def step(self) -> bool:
        """Record once; ``False`` when nothing is left."""
        if self.done:
            return False
        tag, value = self._queue.pop(0)
        sample = self._record_at(value)
        self._made += 1
        if isinstance(tag, int):
            self._samples[tag] = sample
        else:
            self._ends[tag] = sample
        if not any(isinstance(t, int) for t, _v in self._queue) and not self._edges_asked:
            self._edges_asked = True
            entry = self._inputs[self._index]
            if entry.kind is InputKind.REAL:
                h = STEP * abs(entry.value)
                knowns = [{0: row.value, **{k: s.values[row.id] for k, s in self._samples.items()
                                            if row.id in s.values}} for row in self._outputs]
                extra = edge_offset(knowns)
                self._queue[:0] = [(k, entry.value + k * h) for k in extra]
                self._planned += len(extra)
        if not self._queue:
            self._finish_input()
            self._load()
        return not self.done

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> SensitivityStudy:
        while self.step():
            pass
        return self.result()

    def result(self) -> SensitivityStudy:
        return SensitivityStudy(record=self._record, inputs=self._inputs, ranges=dict(self._ranges),
                                effects=dict(self._effects), records=self._made,
                                complete=self._index >= len(self._inputs))   # a cancel stops before the end


# =============================================================================
# the page's table (§7)
# =============================================================================

def _row_display(row: ConceptRow) -> tuple[str, float, str]:
    from .engine_concept_service import _display
    return _display(row)


def _elasticity_text(e: float | None) -> str:
    """Below the check's own floor an elasticity cannot be told from zero (§3.4)."""
    if e is None:
        return "—"
    return "0" if abs(e) < SETTLED_FLOOR else format(e, "+.3g")


def effect_rows(study: SensitivityStudy, row_id: str) -> list[dict[str, Any]]:
    """One line per input for this row, largest effect first: ranged swings, then elasticities, then the rest."""
    row = study.record.row(row_id)
    if row is None:
        return []
    unit, scale, spec = _row_display(row)
    signed = "+" + spec
    lines = []
    for entry in study.inputs:
        effect = study.effect(entry.address, row_id)
        if effect is None:              # a cancelled study
            continue
        width = study.ranges.get(entry.address)
        swing = (effect.high - effect.low if effect.low is not None and effect.high is not None else None)
        linear = 2.0 * width * effect.derivative if width is not None and effect.derivative is not None else None
        rank = (0, -abs(swing)) if swing is not None else (
            (1, -abs(effect.elasticity)) if effect.elasticity is not None else (2, 0.0))
        shown = None if effect.elasticity is None or abs(effect.elasticity) < SETTLED_FLOOR else effect.elasticity
        lines.append((rank, {
            "inputKey": entry.address, "inputLabel": entry.label, "inputUnit": entry.unit,
            "inputValue": format(entry.value / entry.scale, ".6g"),
            "elasticity": shown,
            "elasticityText": _elasticity_text(effect.elasticity),
            "effectReason": effect.reason or ("" if effect.elasticity is not None or effect.derivative is None
                                              else f"the row is zero here: no elasticity; ∂y/∂x = "
                                                   f"{effect.derivative:.4g} in SI units"),
            "rangeText": "" if width is None else format(width / entry.scale, ".6g"),
            "lowText": "—" if effect.low is None else format(effect.low * scale, spec),
            "highText": "—" if effect.high is None else format(effect.high * scale, spec),
            "swingText": "—" if swing is None else format(swing * scale, signed),
            "linearText": "—" if linear is None else format(linear * scale, signed),
            "endReason": effect.end_reason, "outputUnit": unit,
        }))
    lines.sort(key=lambda pair: pair[0])
    largest = max((abs(d["elasticity"]) for _r, d in lines if d["elasticity"] is not None), default=0.0)
    out = []
    for _rank, line in lines:
        e = line.pop("elasticity")
        line["barFraction"] = 0.0 if e is None or largest == 0.0 else e / largest
        out.append(line)
    return out
