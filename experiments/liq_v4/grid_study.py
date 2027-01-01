"""LIQ verification V4: the numerical error of each displayed channel and nozzle row.

Criterion, written before the first run: the error of a row is no larger than one unit of the last
digit that the page shows. The error is the distance of the shipped grid from the finest run.

    .venv-cea\\Scripts\\python.exe experiments/liq_v4/grid_study.py [channel|nozzle] [--out FILE]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

DEG, BAR = math.pi / 180.0, 1.0e5
NODES = (8, 16, 32, 64, 128)
CELLS = (30, 60, 120, 240)

#: name, propellant, chamber bar, throat radius m, flow kg/s, inlet K, inlet bar, channels, depths mm, route, cooled A/At
CHANNEL_CASES = (
    ("LH2 100 bar, one pass", "LH2", 100, 0.10, 14.0, 40.0, 200, 240, (3.0, 2.5, 5.0), "from_nozzle", 6.0),
    ("LH2 100 bar, two passes", "LH2", 100, 0.10, 14.0, 40.0, 250, 240, (5.0, 4.0, 8.0), "two_pass", 6.0),
    ("LH2 100 bar, pass and a half", "LH2", 100, 0.10, 14.0, 40.0, 250, 240, (4.0, 3.0, 6.0), "pass_and_a_half", 20.0),
    ("LH2 33 bar, from injector", "LH2", 33, 0.065, 2.8, 30.0, 70, 180, (3.0, 2.5, 5.0), "from_injector", 6.0),
    ("LCH4 100 bar, one pass", "LCH4", 100, 0.10, 40.0, 120.0, 250, 240, (3.0, 2.5, 5.0), "from_nozzle", 6.0),
    ("LCH4 50 bar, one pass", "LCH4", 50, 0.10, 25.0, 120.0, 150, 200, (3.0, 2.5, 5.0), "from_nozzle", 6.0),
    ("LCH4 30 bar, near critical", "LCH4", 30, 0.10, 30.0, 120.0, 80, 200, (3.0, 2.5, 5.0), "from_nozzle", 6.0),
    ("stated liquid, 100 bar", None, 100, 0.10, 40.0, 300.0, 250, 240, (3.0, 2.5, 5.0), "from_nozzle", 6.0),
)
#: name, shape, area ratio, gamma, downstream radius, angle(s) in degrees, bell fraction
NOZZLE_CASES = tuple(
    [(f"cone {a:g} deg, A/At {e:g}, gamma {g:g}, Rd {r:g}", "cone", e, g, r, (a,), None)
     for a, e, g, r in ((15, 10, 1.2, 0.4), (15, 40, 1.2, 0.4), (15, 10, 1.2, 1.0), (15, 10, 1.3, 0.4),
                        (20, 6, 1.14, 0.4))]
    + [(f"bell {f:g}, A/At {e:g}, gamma {g:g}, Rd {r:g}", "bell", e, g, r, (i, x), f)
       for f, e, g, r, i, x in ((0.8, 40, 1.2, 0.4, 31, 8), (0.8, 10, 1.2, 0.4, 25, 12), (0.8, 100, 1.2, 0.4, 33, 7),
                                (0.8, 40, 1.14, 0.4, 31, 8), (0.8, 40, 1.3, 0.4, 31, 8), (0.8, 40, 1.2, 1.0, 31, 8))])


def channel_run(job):
    case, nodes = job
    from rocketforge.application.analysis import fluid_property_provider as gateway
    from rocketforge.engineering.heat_transfer import (
        ChannelDepths, ChannelRoute, ChannelWall, ConstantCoolant, FluidCoolant, HotGas, Throat,
        channel_passes, coolant_equation, coolant_fluid, march_channel, sound_speed)
    from rocketforge.engineering.nozzle_contour import bell_wall, converging_wall

    _name, propellant, pc, rt, flow, t_in, p_in, channels, depths, route, cooled = case
    ahead = converging_wall(rt, math.pi * rt ** 2 * 0.9, 3.0, 25.0 * DEG, 1.5)
    behind = bell_wall(rt, 40.0, 0.8, 0.4, 31.0 * DEG, 8.0 * DEG)
    if propellant is None:
        coolant, more = ConstantCoolant(800.0, 2500.0, 5.0e-4, 0.12), {}
    else:
        coolant = FluidCoolant(gateway.property_provider(), coolant_fluid(propellant))
        more = {"equation": coolant_equation(propellant)}
    gas = HotGas(pc * BAR, 3500.0, 1800.0, 1.2, 1.1e-4, 2400.0, 0.67)
    passes = channel_passes(
        ahead, behind, route=ChannelRoute(route), channels=channels, cooled_area_ratio=cooled,
        depths=ChannelDepths(*(1.0e-3 * d for d in depths)),
        inlet_area_ratio=6.0 if route == "pass_and_a_half" else None, nodes=nodes)
    try:
        r = march_channel(gas, Throat(2 * rt, 0.95 * rt), passes, ChannelWall(1.0e-3, 0.8e-3, 320.0, 2.0e-6),
                          coolant, coolant_flow=flow, inlet_temperature=t_in, inlet_pressure=p_in * BAR, **more)
    except ValueError as error:
        return {"refused": str(error)}
    fast = max(r.stations, key=lambda s: s.velocity)
    sound = None if propellant is None else sound_speed(coolant, fast.coolant_temperature, fast.pressure)
    at = max((s for s in r.stations if s.area == 0.0 and s.area_ratio == 1.0), key=lambda s: s.gas_wall)
    shoulder = [s for s in r.stations if s.area == 0.0 and s.x == ahead.cylinder_length - ahead.length]
    return {
        "highest_gas_wall": max(s.gas_wall for s in r.stations),
        "highest_coolant_wall": max(s.coolant_wall for s in r.stations),
        "throat_gas_wall": at.gas_wall, "throat_coolant_wall": at.coolant_wall,
        "throat_coefficient": at.coefficient, "pressure_loss": r.pressure_loss,
        "highest_velocity": fast.velocity, "highest_mach": None if sound is None else fast.velocity / sound,
        "lowest_reynolds": min(s.reynolds for s in r.stations),
        "throat_heat_flux": at.heat_flux, "chamber_heat_flux": max(s.heat_flux for s in shoulder),
        "heat_load": r.heat, "coolant_outlet_pressure": r.outlet_pressure,
        "coolant_outlet_temperature": r.stations[-1].coolant_temperature,
    }


def nozzle_run(job):
    case, cells = job
    from rocketforge.engineering.nozzle_contour import bell_wall, conical_wall, march_nozzle
    from rocketforge.physics.compressible import PerfectGas

    _name, shape, ratio, gamma, rd, angles, fraction = case
    wall = (conical_wall(1.0, ratio, angles[0] * DEG, rd) if shape == "cone" else
            bell_wall(1.0, ratio, fraction, rd, angles[0] * DEG, angles[1] * DEG))
    flow = march_nozzle(PerfectGas(gamma), wall.radius, wall.slope, wall.length, cells=cells)
    return {"divergence_efficiency": flow.efficiency,
            # at 100 bar
            "lowest_wall_pressure": 1.0e7 * flow.lowest_wall_pressure[0],
            "exit_wall_pressure": 1.0e7 * flow.exit_wall_pressure}


def last_digit(key: str, unit: str, value: float) -> float:
    """One unit of the last digit that the page shows, in SI."""
    from rocketforge.application.analysis.engine_concept_service import (
        _COMPUTED_DISPLAY, _KEY_DISPLAY, _UNIT_DISPLAY)

    _unit, scale, spec = _COMPUTED_DISPLAY.get(key) or _KEY_DISPLAY.get(key) or _UNIT_DISPLAY[unit]
    places = int(spec.strip(",").strip(".")[:-1])
    if spec.endswith("f"):
        return 10.0 ** -places / scale
    places += spec.endswith("e")           # one digit stands ahead of the point
    return 10.0 ** (math.floor(math.log10(abs(value * scale))) - places + 1) / scale


def report(cases, levels, shipped, results, units) -> tuple[list[str], list[dict]]:
    lines, rows = [], []
    for case in cases:
        runs = [results[case[0], n] for n in levels]
        lines.append(f"\n{case[0]}")
        if "refused" in runs[-1]:
            lines.append(f"  refused: {runs[-1]['refused']}")
            continue
        for key, finest in runs[-1].items():
            if finest is None:
                continue
            errors = [abs(run[key] - finest) for run in runs[:-1] if key in run]
            digit = last_digit(key, units[key], finest)
            at = levels.index(shipped)
            ratio = errors[at] / digit
            order = (math.log2(errors[at] / errors[at + 1])
                     if errors[at] > 0.0 and errors[at + 1] > 0.0 else math.nan)
            rows.append({"case": case[0], "key": key, "value": finest, "errors": errors, "digit": digit,
                         "digits_off": ratio, "order": order})
            lines.append(f"  {key:28s} {finest:12.6g}  rel " + " ".join(f"{e / abs(finest):8.1e}" for e in errors)
                         + f"  last digits {ratio:9.2f}  order {order:4.1f}" + ("  FAIL" if ratio > 1.0 else ""))
    return lines, rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=("channel", "nozzle"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    from rocketforge.engine.concept import CHANNEL_ROWS, CONTOUR_ROWS, COOLING_ROWS
    from rocketforge.engineering.heat_transfer.routes import CHANNEL_NODES
    from rocketforge.engineering.nozzle_contour.axisymmetric import CELLS as SHIPPED_CELLS

    units = {key: unit for key, _label, unit in (*CHANNEL_ROWS, *CONTOUR_ROWS, *COOLING_ROWS)}
    cases, levels, run, shipped = ((CHANNEL_CASES, NODES, channel_run, CHANNEL_NODES) if args.what == "channel"
                                   else (NOZZLE_CASES, CELLS, nozzle_run, SHIPPED_CELLS))
    jobs = sorted(((c, n) for c in cases for n in levels), key=lambda job: -job[1])      # the long ones first
    with ProcessPoolExecutor(args.workers) as pool:
        results = {(c[0], n): out for (c, n), out in zip(jobs, pool.map(run, jobs))}
    lines, rows = report(cases, levels, shipped, results, units)
    print("\n".join(lines))
    worst: dict[str, tuple[float, str]] = {}
    for row in rows:
        worst[row["key"]] = max(worst.get(row["key"], (0.0, "")), (row["digits_off"], row["case"]))
    print("\nworst over the cases, in units of the last digit shown")
    for key, (ratio, name) in worst.items():
        print(f"  {key:28s} {ratio:9.2f}  {'FAIL' if ratio > 1.0 else 'pass'}  {name}")
    if args.out:
        args.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
