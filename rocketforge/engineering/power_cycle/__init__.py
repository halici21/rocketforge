"""Power balance of a pump-fed engine's cycle (LIQ-8, LIQ-10).

``gas_generator`` closes the open cycle: pump work, turbine work and the
drive flow that makes them equal. ``closed_cycle`` closes the pressure loop of
a turbine that exhausts into the chamber, and ``expansion`` expands a real
coolant through one. ``compression`` pumps a real liquid (LIQ-16). ``energy``
is the heat and work a propellant carries to a burner (LIQ-13). The package
designs no pump and no turbine: speed, stage and suction quantities are in
``engineering.turbomachinery``.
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
from .compression import (
    NOT_PUMPED,
    CompressionError,
    FluidCompression,
    PumpCurve,
    RealPump,
    fluid_compression,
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
    "NOT_PUMPED",
    "CompressionError",
    "Demand",
    "ExpansionError",
    "FluidCompression",
    "FluidExpansion",
    "GasGeneratorBalance",
    "LoopError",
    "LoopTurbine",
    "PreburnerFlows",
    "PumpBranch",
    "PumpCurve",
    "PumpDuty",
    "PumpStage",
    "RealPump",
    "TurbineGas",
    "chamber_enthalpy_gain",
    "close_balance",
    "fluid_compression",
    "dumped_exhaust_impulse",
    "fluid_expansion",
    "full_flow_split",
    "mixed_enthalpy_gain",
    "pump_head",
    "solve_loop",
    "staged_split",
    "turbine_expansion",
]
