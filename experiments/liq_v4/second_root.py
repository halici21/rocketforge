"""LIQ verification V4: has a station more than one wall temperature?

The gas gives less to a hotter wall, so a second root needs a coolant that takes less heat from a
hotter wall. Scans that heat over the wall temperature for each fluid coolant and its own equation.
"""

from __future__ import annotations

import math

from grid_study import BAR
from rocketforge.application.analysis import fluid_property_provider as gateway
from rocketforge.engineering.heat_transfer import (
    ChannelWall, CoolantEquation, FluidCoolant, coolant_equation, coolant_fluid)
from rocketforge.engineering.heat_transfer.channel import (
    colburn_coefficient, fin_efficiency, heated_tube_coefficient)
from rocketforge.physics.fluids import FluidPhase

WALL, WIDTH, DEPTH = ChannelWall(1.0e-3, 0.8e-3, 320.0, 2.0e-6), 1.7e-3, 2.5e-3
#: bulk temperatures K, and pressures bar from below to far above the critical pressure
COOLANTS = {"LH2": (30, 50, 100), "LCH4": (110, 150, 180, 220), "LOX": (95, 120, 150, 170), "NH3": (250, 300, 380),
            "C2H5OH": (300, 400, 480), "N2O": (230, 280, 305), "RP-1": (300,), "MMH": (300,)}


def main() -> None:
    provider = gateway.property_provider()
    d = 2.0 * WIDTH * DEPTH / (WIDTH + DEPTH)
    for name, temperatures in COOLANTS.items():
        fluid = coolant_fluid(name)
        if fluid is None:
            print(f"{name:7s} no fluid model")
            continue
        coolant, equation = FluidCoolant(provider, fluid), coolant_equation(name)
        for p in (20, 40, 60, 80, 100, 130, 160, 200, 250):
            for t in temperatures:
                bulk = coolant.state(t, p * BAR)
                if bulk is None or bulk.phase not in (FluidPhase.LIQUID, FluidPhase.SUPERCRITICAL):
                    continue
                g, last, peak, drop, where = 1.0e4, 0.0, 0.0, 0.0, 0.0
                for i in range(1, 400):
                    wall = t + 2.0 * i
                    if equation is CoolantEquation.HEATED_TUBE:
                        h = heated_tube_coefficient(bulk, g, d, wall / t, 1.0e3)
                    else:
                        film = coolant.state(0.5 * (t + wall), p * BAR)
                        end = coolant.state(wall, p * BAR)
                        if film is None or (bulk.phase is FluidPhase.LIQUID and end is not None and end.phase
                                            not in (FluidPhase.LIQUID, FluidPhase.SUPERCRITICAL)):
                            break
                        h = colburn_coefficient(film, g, d)
                    last = h * (wall - t) * (WIDTH + 2.0 * DEPTH * fin_efficiency(h, DEPTH, WALL))
                    peak = max(peak, last)
                    if 1.0 - last / peak > drop:
                        drop, where = 1.0 - last / peak, wall
                if drop > 1.0e-9 and math.isfinite(drop):
                    print(f"{name:7s} {equation.value:12s} {p:4d} bar {t:4d} K: heat falls by {100 * drop:5.1f} % at {where:.0f} K")
        print(f"{name:7s} {equation.value:12s} scanned")


if __name__ == "__main__":
    main()
