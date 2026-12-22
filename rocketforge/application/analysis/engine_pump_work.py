"""T2: which work a pump of the power balance takes. Qt-free.

A liquid-hydrogen pump whose inlet temperature is stated (a LIQ-16 input) is
the real propellant's, through the fluid gateway; every other pump keeps LIQ-8's
constant density, and a hydrogen pump that keeps it says so on its head row.
A stated temperature that gives no real head is a reason, never a return to the
constant density (``docs/engineering/design/T2_REAL_HYDROGEN_PUMP_WORK.md`` §3).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from rocketforge.engine.power import PowerInputs
from rocketforge.engine.turbopump import TurbopumpInputs
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle import CompressionError, PumpCurve, RealPump, pump_head

if TYPE_CHECKING:
    from .engine_concept_service import ConceptBasis

__all__ = ["PumpWork", "REAL_HEAD_PROPELLANTS", "pump_work"]

#: The owner's decision of 2026-12-22: hydrogen only.
REAL_HEAD_PROPELLANTS = frozenset({"LH2"})
CONSTANT_DENSITY_NOTE = ("hydrogen pump at a constant density, which overstates its head: state its inlet "
                         "temperature in the turbopump inputs for the real propellant")


@lru_cache(maxsize=8)
def _curve(pump: RealPump, first_discharge: float) -> PumpCurve:
    """Kept between records: a sensitivity study repeats most pumps unchanged."""
    return PumpCurve(pump, first_discharge)


@dataclass(frozen=True, slots=True)
class PumpWork:
    """One pump's work model: a real propellant, or LIQ-6's density."""

    density: float | None = None         # kg/m^3, LIQ-6's
    real: RealPump | None = None
    reason: str = ""                     # why neither gives a work
    note: str = ""                       # of the constant density, on the head row

    def curve(self, first_discharge: float) -> PumpCurve | None:
        return None if self.real is None else _curve(self.real, first_discharge)

    def mean_density(self, inlet: float, discharge: float) -> tuple[float | None, str, str]:
        """``(kg/m^3, or None; why there is none; the fluid model's name)``.

        A real pump's is its pressure rise over its isentropic work, so ``Δp/(ρ g0)`` is its head.
        """
        if self.reason:
            return None, self.reason, ""
        if self.real is None:
            return self.density, "", ""
        try:
            found = self.real.compression(discharge)
        except CompressionError as error:
            return None, str(error), ""
        return (discharge - inlet) / found.isentropic_work, "", found.model

    def head_note(self, rise: float, model: str) -> str:
        """What the head row says about the work it took."""
        if self.real is None or not model:
            return self.note
        stages = self.real.stages
        how = ("one compression at the pump's efficiency" if stages == 1
               else f"{stages} stages, each at the stated efficiency")
        beside = ("" if self.density is None
                  else f"; a constant density gives {pump_head(rise, self.density):,.0f} m")
        return f"hydrogen pump, {model}: {how}{beside}"


def pump_work(basis: "ConceptBasis", power: PowerInputs, pumps: TurbopumpInputs, branch: str,
              density: float | None) -> PumpWork:
    """The model of one main pump. ``density`` is LIQ-6's."""
    propellant = getattr(basis.sizing.definition.point, branch)
    temperature = getattr(pumps, f"{branch}_inlet_temperature")
    if propellant not in REAL_HEAD_PROPELLANTS or temperature is None:
        note = CONSTANT_DENSITY_NOTE if propellant in REAL_HEAD_PROPELLANTS else ""
        return PumpWork(density, reason="" if density is not None else "no density from LIQ-6", note=note)
    from . import fluid_property_provider as gateway

    available, fluid = gateway.availability(), coolant_fluid(propellant)
    if not available.is_usable or fluid is None:
        return PumpWork(density, reason=f"no fluid model is installed. {available.detail}")
    inlet, efficiency = (getattr(power, f"{branch}_{name}") for name in ("inlet_pressure", "pump_efficiency"))
    if inlet is None or efficiency is None:
        return PumpWork(density, reason=f"pump {'inlet pressure' if inlet is None else 'efficiency'} not stated")
    stages = getattr(pumps, f"{branch}_stages")
    return PumpWork(density, RealPump(gateway.property_provider(), fluid, temperature, inlet, efficiency,
                                      1 if stages is None else int(stages)))
