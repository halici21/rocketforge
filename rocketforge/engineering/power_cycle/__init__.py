"""Power balance of a pump-fed engine's cycle (LIQ-8, LIQ-10).

``gas_generator`` closes the open cycle: pump work, turbine work and the
drive flow that makes them equal. ``closed_cycle`` closes the pressure loop of
a turbine that exhausts into the chamber, and ``expansion`` expands a real
coolant through one. ``energy`` is the heat and work a propellant carries to a
burner (LIQ-13). The package designs no pump and no turbine: no
speed, stage, blade or cavitation quantity is here.
"""

from __future__ import annotations

from .closed_cycle import (
    Demand,
    LoopError,
    LoopTurbine,
    PreburnerFlows,
    PumpStage,
    full_flow_split,
    solve_loop,
    staged_split,
)
from .energy import chamber_enthalpy_gain, mixed_enthalpy_gain
from .expansion import ExpansionError, FluidExpansion, fluid_expansion
from .gas_generator import (
    BalanceError,
    GasGeneratorBalance,
    PumpBranch,
    PumpDuty,
    TurbineGas,
    close_balance,
    dumped_exhaust_impulse,
    pump_head,
    turbine_expansion,
)

__all__ = [
    "BalanceError",
    "Demand",
    "ExpansionError",
    "FluidExpansion",
    "GasGeneratorBalance",
    "LoopError",
    "LoopTurbine",
    "PreburnerFlows",
    "PumpBranch",
    "PumpDuty",
    "PumpStage",
    "TurbineGas",
    "chamber_enthalpy_gain",
    "close_balance",
    "dumped_exhaust_impulse",
    "fluid_expansion",
    "full_flow_split",
    "mixed_enthalpy_gain",
    "pump_head",
    "solve_loop",
    "staged_split",
    "turbine_expansion",
]
