"""LIQ verification V4: vapour pressure, pump and turbine work near the critical point.

The references are CoolProp's own saturation line and isentropes, which the program does not use.
"""

from __future__ import annotations

import CoolProp.CoolProp as cp

from rocketforge.application.analysis import fluid_property_provider as gateway
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle.compression import fluid_compression
from rocketforge.engineering.power_cycle.expansion import fluid_expansion
from rocketforge.engineering.turbomachinery.vapour import vapour_pressure

NAMES = {"LH2": "ParaHydrogen", "LCH4": "Methane", "LOX": "Oxygen"}


def attempt(call):
    try:
        return call()
    except ValueError as error:
        return f"refused: {str(error)[:95]}"


def isentropic_work(other, t, p, end):
    """J/kg given up from (t, p) to ``end``, and whether the exit is two-phase. ``None`` without a flash."""
    s, start = cp.PropsSI("S", "T", t, "P", p, other), cp.PropsSI("H", "T", t, "P", p, other)
    if end < cp.PropsSI("pcrit", other):
        liquid, vapour = (cp.PropsSI("S", "P", end, "Q", q, other) for q in (0, 1))
        if liquid < s < vapour:
            return None, True
    try:
        return start - cp.PropsSI("H", "P", end, "S", s, other), False
    except ValueError:
        return None, False


def main() -> None:
    provider = gateway.property_provider()
    for name, other in NAMES.items():
        fluid, tc, pc = coolant_fluid(name), cp.PropsSI("Tcrit", other), cp.PropsSI("pcrit", other)
        print(f"\n{name}: critical {tc:.4f} K, {pc / 1e5:.4f} bar\n vapour pressure")
        for below in (10.0, 1.0, 0.1, 0.01, 0.001, 0.0, -0.01, -1.0):
            got = attempt(lambda: vapour_pressure(provider, fluid, tc - below, 3.0 * pc))
            want = cp.PropsSI("P", "T", tc - below, "Q", 0, other) if below > 0.0 else None
            print(f"  Tc {-below:+7.3f} K  " + (got if isinstance(got, str) else f"{got / 1e5:.5f} bar  error "
                  + (f"{(got - want) / 1e5:+.1e} bar" if want else "no reference")))
        print(" turbine, efficiency 1")
        for factor in (1.02, 1.05, 1.2, 2.0):
            for ratio in (4.0, 2.0, 1.2):
                for fall in (1.3, 2.0):
                    t, p = factor * tc, ratio * pc
                    got = attempt(lambda: fluid_expansion(provider, fluid, inlet_temperature=t, inlet_pressure=p,
                                                          exit_pressure=p / fall, efficiency=1.0).specific_work)
                    want, wet = isentropic_work(other, t, p, p / fall)
                    print(f"  {factor:4.2f} Tc {ratio:3.1f} pc / {fall}: "
                          + (got if isinstance(got, str) else f"{got / 1e3:9.3f} kJ/kg, error "
                             + ("no reference" if want is None else f"{(got - want) / 1e3:+.1e}"))
                          + (" [wet exit]" if wet else ""))
        print(" pump, efficiency 1")
        for factor in (0.7, 0.9, 0.97, 0.995):
            for rise in (1.5, 4.0, 10.0):
                t = factor * tc
                p = 1.05 * cp.PropsSI("P", "T", t, "Q", 0, other)
                got = attempt(lambda: fluid_compression(provider, fluid, inlet_temperature=t, inlet_pressure=p,
                                                        discharge_pressure=rise * pc, efficiency=1.0).specific_work)
                want = -isentropic_work(other, t, p, rise * pc)[0]
                print(f"  {factor:5.3f} Tc to {rise:4.1f} pc: " + (
                    got if isinstance(got, str) else f"{got / 1e3:9.3f} kJ/kg, error {(got - want) / 1e3:+.1e}"))


if __name__ == "__main__":
    main()
