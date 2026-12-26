"""Size one LOX/methane engine with RocketForge's own solvers and write ``engine.json``.

Every dimension the CAD model uses comes from here. ``STATED`` holds the designer's choices;
everything else is computed. The mechanical rules at the end (jacket, dome, bolts, pipes) are
textbook relations that RocketForge does not have yet: they are marked ``new`` in the output.

Run from the repository root:
    .venv-qt612-prod/Scripts/python.exe experiments/engine_hardware_3d/sizing.py [--search]
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import numpy as np  # noqa: E402

from rocketforge.application.analysis.fluid_property_provider import property_provider  # noqa: E402
from rocketforge.application.analysis.heat_flux_comparison import burned_gas  # noqa: E402
from rocketforge.application.analysis.thermochemistry_provider import propellant_named  # noqa: E402
from rocketforge.engine.cooling_channel import ChannelRoute  # noqa: E402
from rocketforge.engineering.heat_transfer import (  # noqa: E402
    ChannelDepths, ChannelWall, FluidCoolant, Throat, channel_passes, march_channel)
from rocketforge.engineering.heat_transfer.coolant import coolant_fluid  # noqa: E402
from rocketforge.engineering.injector.hydraulics import orifice_sizing  # noqa: E402
from rocketforge.engineering.nozzle_contour import axisymmetric as ax  # noqa: E402
from rocketforge.engineering.nozzle_contour import bell_wall, converging_wall  # noqa: E402
from rocketforge.physics.compressible import PerfectGas  # noqa: E402

DEG, BAR, MM = math.pi / 180.0, 1.0e5, 1.0e-3
STATED = dict(thrust=20.0e3, chamber_pressure=40.0 * BAR, mixture_ratio=2.8, area_ratio=5.5,
              ambient=101325.0, characteristic_length=0.9, contraction_ratio=3.2, half_angle=30.0,
              upstream_radius=1.0, downstream_radius=0.4, bell_fraction=0.8, initial_angle=24.0,
              exit_angle=12.0, channels=120, rib=0.8e-3, chamber_depth=1.1e-3, throat_depth=1.1e-3,
              end_depth=2.2e-3, wall=0.8e-3, conductivity=320.0, roughness=3.0e-6, wall_limit=800.0,
              coolant_inlet=120.0, coolant_pressure=120.0 * BAR, elements=37, injector_drop=0.20,
              discharge=0.75, post_wall=0.6e-3, lox_temperature=92.0, liquid_velocity=8.0,
              gas_velocity=60.0, jacket_allowable=400.0e6, dome_allowable=250.0e6,
              safety=1.5, bolt="M8", bolt_diameter=8.0e-3, bolt_pitch=1.25e-3,
              bolt_proof=580.0e6, bolt_preload=0.65, bolt_safety=2.0,
              feed_velocity=110.0, feed_holes=24, least_wall=2.0e-3)


def _radius(x: float, ahead, behind, angle: float) -> float:
    """Gas-side radius at ``x``; ahead of the throat LIQ-14 section 3.2: arc, cone, cylinder."""
    if x >= 0.0:
        return behind.radius(min(x, behind.length))
    rt, arc = ahead.throat_radius, ahead.arc
    back, sine, cosine = -x / rt, math.sin(angle), math.cos(angle)
    if back <= arc * sine:
        return rt * (1.0 + arc - math.sqrt(arc * arc - back * back))
    return rt * min(math.sqrt(ahead.contraction_ratio),
                    1.0 + arc * (1.0 - cosine) + (back - arc * sine) * sine / cosine)


def solve(s: dict) -> dict:
    fuel = propellant_named("LCH4").definition
    hot = burned_gas(s["chamber_pressure"], s["mixture_ratio"], fuel)
    gas, pc = PerfectGas(hot.gamma), hot.pressure
    unit = bell_wall(1.0, s["area_ratio"], s["bell_fraction"], s["downstream_radius"],
                     s["initial_angle"] * DEG, s["exit_angle"] * DEG)
    flow = ax.march_nozzle(gas, unit.radius, unit.slope, unit.length)
    cf = flow.vacuum_thrust_coefficient - s["area_ratio"] * s["ambient"] / pc
    at = s["thrust"] / (cf * pc)
    rt, mdot = math.sqrt(at / math.pi), pc * at / hot.characteristic_velocity
    mf, mo = mdot / (1 + s["mixture_ratio"]), mdot * s["mixture_ratio"] / (1 + s["mixture_ratio"])
    ahead = converging_wall(rt, s["characteristic_length"] * at, s["contraction_ratio"],
                            s["half_angle"] * DEG, s["upstream_radius"])
    behind = bell_wall(rt, s["area_ratio"], s["bell_fraction"], s["downstream_radius"],
                       s["initial_angle"] * DEG, s["exit_angle"] * DEG)
    methane = FluidCoolant(property_provider(), coolant_fluid("LCH4"))
    oxygen = FluidCoolant(property_provider(), coolant_fluid("LOX"))
    channel = march_channel(
        hot, Throat(2 * rt, 0.5 * (s["upstream_radius"] + s["downstream_radius"]) * rt),
        channel_passes(ahead, behind, route=ChannelRoute.FROM_NOZZLE, channels=s["channels"],
                       depths=ChannelDepths(s["chamber_depth"], s["throat_depth"], s["end_depth"]),
                       cooled_area_ratio=s["area_ratio"] * 0.9999, inlet_area_ratio=None),
        ChannelWall(s["rib"], s["wall"], s["conductivity"], s["roughness"]), methane,
        coolant_flow=mf, inlet_temperature=s["coolant_inlet"], inlet_pressure=s["coolant_pressure"])
    out = channel.stations[-1]
    hottest = max(channel.stations, key=lambda c: c.gas_wall)
    drop = s["injector_drop"] * pc
    # The outlet is a dense supercritical gas; Eq. 8-2 with its density is an approximation at 20 %.
    fuel_state = methane.state(out.coolant_temperature, pc + drop)
    lox_state = oxygen.state(s["lox_temperature"], pc + drop)
    n = s["elements"]
    lox = orifice_sizing(mo, lox_state.density, drop, s["discharge"]).value
    ch4 = orifice_sizing(mf, fuel_state.density, drop, s["discharge"]).value
    post_id = math.sqrt(4 * lox.flow_area / n / math.pi)
    post_od = post_id + 2 * s["post_wall"]
    sleeve_id = math.sqrt(post_od ** 2 + 4 * ch4.flow_area / n / math.pi)
    # --- new: thin-wall hoop stress, separating load, continuity
    rc = rt * math.sqrt(s["contraction_ratio"])
    outer = rc + s["wall"] + s["chamber_depth"]
    jacket = s["safety"] * s["coolant_pressure"] * outer / s["jacket_allowable"]
    dome = s["safety"] * (pc + drop) * outer / s["dome_allowable"]      # 2:1 ellipse: p r / t at its top
    area = math.pi / 4 * (s["bolt_diameter"] - 0.9382 * s["bolt_pitch"]) ** 2
    seal = outer + 6.0 * MM
    load = math.pi * seal ** 2 * (pc + drop)
    bolts = math.ceil(s["bolt_safety"] * load / (area * s["bolt_proof"] * s["bolt_preload"]))
    bolts += bolts % 2
    pipe = lambda m, rho, v: math.sqrt(4 * m / (rho * v * math.pi))  # noqa: E731
    # --- new: plates, flange, pipes. The allowable stress is the dome's.
    need = lambda pressure, r, solid: r * math.sqrt(0.75 * s["safety"] * pressure / (solid * s["dome_allowable"]))  # noqa: E731
    room = rc - 2.0 * MM                                             # radius of the fuel cavity
    rings = round((math.sqrt(12 * n - 3) - 3) / 6)                   # hexagonal pattern: 1 + 3k(k+1) elements
    pitch = (rc - sleeve_id / 2 - 4.5 * MM) / rings
    # clamped round plate, weakened by its holes; the plate between the propellants must hold one side empty
    face_plate = need(drop, room, 1 - sleeve_id / pitch)
    middle_plate = need(pc + drop, room, 1 - post_od / pitch)
    bolt_circle = seal + 5.0 * MM + 0.9 * s["bolt_diameter"]
    # a free ring twisted by the couple between bolts and seal, 6 m R / (w t^2), without the bolt-hole width
    rim = bolt_circle + 1.4 * s["bolt_diameter"]
    couple = load * (bolt_circle - seal) / (2 * math.pi)             # m R
    width = rim - outer - s["bolt_diameter"] - 1.0 * MM
    flange = math.sqrt(6 * s["safety"] * couple / (width * s["dome_allowable"]))
    hoop = lambda pressure, r: s["safety"] * pressure * r / s["dome_allowable"]  # noqa: E731
    feed_hole = math.sqrt(4 * mf / (fuel_state.density * s["feed_velocity"] * s["feed_holes"] * math.pi))
    open_share = 1 - 6 * rings * post_od / (2 * math.pi * rings * pitch)
    cavity = mf / (fuel_state.density * s["gas_velocity"] * 2 * math.pi * room * open_share)
    inlet = methane.state(s["coolant_inlet"], s["coolant_pressure"])
    return dict(
        stated=s, chamber_temperature=hot.temperature, gamma=hot.gamma, viscosity=hot.viscosity,
        cstar=hot.characteristic_velocity, thrust_coefficient=cf, nozzle_efficiency=flow.efficiency,
        specific_impulse=s["thrust"] / mdot / 9.80665, mass_flow=mdot, fuel_flow=mf, lox_flow=mo,
        throat_radius=rt, chamber_radius=rc, exit_radius=behind.radius(behind.length),
        chamber_length=ahead.length, cylinder_length=ahead.cylinder_length, nozzle_length=behind.length,
        channel_width_throat=2 * math.pi * (rt + s["wall"]) / s["channels"] - s["rib"],
        coolant_outlet=out.coolant_temperature, coolant_outlet_pressure=channel.outlet_pressure,
        coolant_loss=channel.pressure_loss, hottest_wall=hottest.gas_wall, hottest_x=hottest.x,
        injector_pressure=pc + drop, heat=channel.heat, throat_flux=max(c.heat_flux for c in channel.stations),
        fastest_coolant=max(c.velocity for c in channel.stations),
        post_id=post_id, post_od=post_od, sleeve_id=sleeve_id, lox_velocity=lox.injection_velocity,
        fuel_velocity=ch4.injection_velocity, fuel_density=fuel_state.density,
        face_plate=face_plate, middle_plate=middle_plate, flange=flange, bolt_circle=bolt_circle,
        feed_hole=feed_hole, cavity=max(cavity, feed_hole + 3.0 * MM), element_pitch=pitch,
        fuel_line_wall=hoop(s["coolant_pressure"], pipe(mf, inlet.density, s["liquid_velocity"]) / 2),
        ring_wall=hoop(s["coolant_pressure"], pipe(mf / 2, inlet.density, s["liquid_velocity"]) / 2),
        lox_line_wall=hoop(pc + drop, pipe(mo, lox_state.density, s["liquid_velocity"]) / 2),
        jacket=jacket, dome=dome, bolts=bolts, separating_load=load, seal_radius=seal,
        # each half of the inlet ring carries half the flow
        inlet_ring=pipe(mf / 2, inlet.density, s["liquid_velocity"]),
        inlet_pipe=pipe(mf, inlet.density, s["liquid_velocity"]),
        lox_pipe=pipe(mo, lox_state.density, s["liquid_velocity"]),
        outlet_ring=pipe(mf / 2, fuel_state.density, s["gas_velocity"]),
        wall=[[x, _radius(x, ahead, behind, s["half_angle"] * DEG)] for x in np.concatenate([
            np.linspace(-ahead.length, -ahead.length + ahead.cylinder_length, 3),
            np.linspace(-ahead.length + ahead.cylinder_length, 0.0, 60)[1:],
            np.linspace(0.0, behind.length, 80)[1:]]).tolist()],
        stations=[[c.x, c.gas_wall, c.coolant_wall, c.coolant_temperature, c.pressure, c.velocity,
                   c.heat_flux, c.width] for c in channel.stations])


if __name__ == "__main__":
    if "--search" in sys.argv:
        part = int(sys.argv[2])
        cases = [(n, dc, dt, of) for n in (90, 120) for dc in (0.8e-3, 1.1e-3)
                 for dt in (0.8e-3, 1.1e-3) for of in (2.8, 3.2)]
        for n, dc, dt, of in cases[part::4]:
            s = STATED | dict(channels=n, throat_depth=dt, chamber_depth=dc, mixture_ratio=of,
                              coolant_pressure=120.0 * BAR, rib=0.8e-3)
            try:
                r = solve(s)
            except Exception as error:  # noqa: BLE001 - a search prints and goes on
                print(n, dc, dt, of, "refused:", str(error)[:90], flush=True)
                continue
            print(n, dc, dt, of, f"wall {r['hottest_wall']:.0f} K at {1e3*r['hottest_x']:.0f} mm, loss "
                  f"{r['coolant_loss']/BAR:.1f} bar, out {r['coolant_outlet']:.0f} K, "
                  f"v {r['fastest_coolant']:.0f} m/s, w_t {1e3*r['channel_width_throat']:.2f} mm", flush=True)
    else:
        r = solve(STATED)
        (HERE / "engine.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
        print(json.dumps({k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()
                          if k not in ("stations", "stated", "wall")}, indent=0))
