"""How a recorded concept answers its own stated inputs (``LIQ17_SENSITIVITY.md``).

This module holds the shapes and the arithmetic: which inputs of a concept can
move (§2), the difference formulas and the test of a settled derivative (§3),
and the ranges (§4). The study that records the concept again lives in
``application.analysis.engine_sensitivity_service``; nothing here records
anything, and nothing here knows a physical quantity.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields, replace
from enum import StrEnum
from typing import Final

from .concept import ConceptInputs

__all__ = [
    "BLOCKS",
    "InputKind",
    "SETTLED_FLOOR",
    "SETTLED_RELATIVE",
    "STEP",
    "Slope",
    "TOP_INPUTS",
    "WHOLE_INPUTS",
    "edge_offset",
    "elasticity",
    "input_kind",
    "range_issue",
    "settled",
    "slope",
    "stated_numbers",
    "value_of",
    "with_value",
]

#: δ: the step, as a share of the input's own value (§3.4).
STEP: Final = 1.0e-3
#: A derivative is settled when D(h) and D(2h) agree to this share of D(h) (§3.4) ...
SETTLED_RELATIVE: Final = 0.01
#: ... or to this elasticity, against the largest value the samples hold.
SETTLED_FLOOR: Final = 1.0e-4

#: The page's input blocks, as ``ConceptInputs`` names them, and its numbers outside a block.
BLOCKS: Final = ("power", "turbopump", "cooling", "channel", "envelope", "contour")
TOP_INPUTS: Final = ("eta_cstar", "eta_cf", "engine_mass")
#: The inputs whose value must be a whole number (LIQ-15 §2, LIQ-16 §2).
WHOLE_INPUTS: Final = frozenset({"channel.channels", "turbopump.oxidiser_stages", "turbopump.fuel_stages"})


class InputKind(StrEnum):
    """What a stated number allows (§2)."""

    REAL = "real"      # a derivative and a range
    ZERO = "zero"      # a range only: a relative step needs a value
    WHOLE = "whole"    # a range by a whole number only


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def stated_numbers(inputs: ConceptInputs) -> tuple[tuple[str, float], ...]:
    """``(address, value)`` of every stated number, in page order. A choice is not a number.

    An address is ``block.field``, or the field's own name outside a block.
    """
    out = [(name, float(getattr(inputs, name))) for name in TOP_INPUTS if _number(getattr(inputs, name))]
    for block in BLOCKS:
        held = getattr(inputs, block)
        out += [(f"{block}.{f.name}", float(getattr(held, f.name)))
                for f in fields(held) if _number(getattr(held, f.name))]
    return tuple(out)


def input_kind(address: str, value: float) -> InputKind:
    if address in WHOLE_INPUTS:
        return InputKind.WHOLE
    return InputKind.ZERO if value == 0.0 else InputKind.REAL


def value_of(inputs: ConceptInputs, address: str) -> float | None:
    block, _, name = address.rpartition(".")
    held = getattr(inputs, block) if block else inputs
    value = getattr(held, name)
    return float(value) if _number(value) else None


def with_value(inputs: ConceptInputs, address: str, value: float) -> ConceptInputs:
    """The inputs with one number changed; the address must name a number of ``stated_numbers``."""
    block, _, name = address.rpartition(".")
    if not block:
        if name not in TOP_INPUTS:
            raise ValueError(f"not a concept input: {address!r}")
        return replace(inputs, **{name: value})
    if block not in BLOCKS:
        raise ValueError(f"not a concept input: {address!r}")
    held = getattr(inputs, block)
    if name not in {f.name for f in fields(held)}:
        raise ValueError(f"not a concept input: {address!r}")
    return replace(inputs, **{block: replace(held, **{name: value})})


# =============================================================================
# the differences (§3.2, §3.3)
# =============================================================================

@dataclass(frozen=True, slots=True)
class Slope:
    """∂y/∂x at the smaller step, and the same at twice the step for the check."""

    value: float
    check: float
    side: int          # 0 central, +1 forward, -1 backward


def slope(samples: Mapping[int, float], step: float) -> Slope | None:
    """∂y/∂x from y at ``x₀ + k·step``, keyed by k; ``samples[0]`` is y₀.

    Central when k = ±1 and ±2 are known; otherwise one-sided, on the side
    where 1, 2 and 4 steps are known; ``None`` when neither is.
    """
    if step <= 0.0 or not math.isfinite(step):
        raise ValueError(f"the step must be finite and above zero, not {step!r}")
    if all(k in samples for k in (-2, -1, 1, 2)):
        return Slope((samples[1] - samples[-1]) / (2.0 * step),
                     (samples[2] - samples[-2]) / (4.0 * step), 0)
    if 0 not in samples:
        return None
    y0 = samples[0]
    for side in (1, -1):
        if all(side * k in samples for k in (1, 2, 4)):
            h = side * step
            return Slope((-3.0 * y0 + 4.0 * samples[side] - samples[2 * side]) / (2.0 * h),
                         (-3.0 * y0 + 4.0 * samples[2 * side] - samples[4 * side]) / (4.0 * h), side)
    return None


def edge_offset(samples: Iterable[Mapping[int, float]]) -> tuple[int, ...]:
    """The further steps (4 or -4) a one-sided difference still needs, for any of these outputs."""
    out: set[int] = set()
    for known in samples:
        if all(k in known for k in (-2, -1, 1, 2)):
            continue
        for side in (1, -1):
            if side in known and 2 * side in known and 4 * side not in known:
                out.add(4 * side)
                break
    return tuple(sorted(out, reverse=True))


def settled(found: Slope, x: float, scale: float) -> bool:
    """D(h) and D(2h) agree, as elasticities, to 1 % or to 10⁻⁴ against ``scale`` (§3.4)."""
    spread = abs(found.value - found.check) * abs(x)
    return spread <= SETTLED_RELATIVE * abs(found.value) * abs(x) + SETTLED_FLOOR * abs(scale)


def elasticity(derivative: float, x: float, y: float) -> float | None:
    """The share y moves for a share of x (§3.1); none when y is zero."""
    return None if y == 0.0 else x * derivative / y


def range_issue(kind: InputKind, half_width: float) -> str | None:
    """Why a range cannot be used, or ``None`` (§4)."""
    if not (math.isfinite(half_width) and half_width > 0.0):
        return "A range must be finite and above zero."
    if kind is InputKind.WHOLE and half_width != int(half_width):
        return "A range on a whole number must be whole."
    return None
