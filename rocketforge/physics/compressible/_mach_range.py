"""What a Mach inversion says at the end of its range.

An inversion looks for its Mach number between ``ToleranceSet.mach_floor`` and
``mach_ceiling``. Close enough to M = 0 or to a relation's infinite-Mach limit
the root lies outside that range. The root finder can only report that its
interval holds no root, which says nothing to a person who typed an area ratio,
so the refusal is put into the words of the quantity that was asked for.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from ...core.errors import BracketError, DomainError

__all__ = ["within_mach_range"]


@contextmanager
def within_mach_range(residual: Callable[[float], float], low: float, high: float,
                      quantity: str, value: float) -> Iterator[None]:
    """Around the root solve on ``[low, high]`` for the Mach number that gives ``value``.

    Raises:
        DomainError: that Mach number lies outside the interval.
    """
    try:
        yield
    except BracketError as error:
        if abs(residual(low)) < abs(residual(high)):
            side = f"below {low:g}, where the flow is at rest for every practical purpose"
        else:
            side = f"above {high:g}, far beyond the range of a calorically perfect gas"
        raise DomainError(f"{quantity} = {value!r} needs a Mach number {side}. The inversion "
                          "stops there and returns no value.") from error
