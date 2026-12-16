"""Presentation of the AER-6a flight: rows, curves, frames, teaching text.

Everything numeric comes from ``engineering.vehicle.flight``; this module only
formats it and thins the time history for drawing. Labels use plain
underscore notation for ``Notation.rich``. Degrees appear here and above only.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass

from rocketforge.core.result import Severity, Solution
from rocketforge.engineering.vehicle import (
    AERO_ESTIMATE,
    ROUGHNESS_TABLE,
    Flight,
    FlightInputs,
    Vehicle,
    body_outline,
    fin_outline,
    simulate_flight,
)
from rocketforge.engineering.vehicle.flight import (
    ALPHA_CHECK_Q_FRACTION,
    FREQUENCY_STEP,
    MAX_STEP,
)
from rocketforge.engineering.vehicle.fin_design import ATMOSPHERE_MODEL
from rocketforge.engineering.vehicle.flight6 import simulate_flight_6dof
from rocketforge.physics.atmosphere import standard_atmosphere

__all__ = [
    "concept_warnings",
    "CHART_POINTS",
    "FRAME_COUNT",
    "FlightResult",
    "assumptions",
    "compute",
    "curves",
    "diagnostics",
    "drag_curve",
    "drawing",
    "equations",
    "event_rows",
    "frames",
    "ground_track",
    "NominalCase",
    "StatedCase",
    "roughness_presets",
    "summary_rows",
    "trajectory",
]

#: Points per time chart and frames for the player: the history is thinned to
#: these counts, always keeping every event.
CHART_POINTS = 400
FRAME_COUNT = 600
STANDARD_GRAVITY = 9.80665   # only to express an acceleration in g


@dataclass(frozen=True, slots=True)
class FlightResult:
    question: tuple
    inputs: FlightInputs
    solution: Solution[Flight]


@dataclass(frozen=True, slots=True)
class NominalCase:
    """What Flight Dispersion (AER-6c) flies: the computed, fresh nominal flight."""

    vehicle: Vehicle
    inputs: FlightInputs
    six_dof: bool
    flight: Flight
    question: tuple
    seconds: float                     # its compute time, for the run-time estimate


@dataclass(frozen=True, slots=True)
class StatedCase:
    """What Controlled Flight (AER-8) flies: the launch as stated, flown here or not."""

    vehicle: Vehicle
    inputs: FlightInputs
    six_dof: bool
    question: tuple


def compute(vehicle: Vehicle, inputs: FlightInputs, question: tuple,
            six_dof: bool = False) -> FlightResult:
    run = simulate_flight_6dof if six_dof else simulate_flight
    return FlightResult(question, inputs, run(vehicle, inputs))


def roughness_presets() -> list[str]:
    return [f"{label} · {height * 1e6:g} µm" for label, height in ROUGHNESS_TABLE]


def _row(key, label, value, unit="", note="", digits=4):
    if value is None:
        text = "Unresolved"
    elif isinstance(value, str):
        text = value
    else:
        # Below 1e-9 in its display unit a value is round-off (an angle of attack in a
        # pure crosswind, say), so it reads as zero rather than as 7.9e-15.
        text = f"{0.0 if abs(value) < 1e-9 else value:.{digits}g}"
    return {"key": key, "label": label, "rowValue": text, "unit": unit, "note": note}


def _thin(f: Flight, count: int) -> list:
    """Samples evenly spaced in time, plus every event instant."""
    samples = f.samples
    if len(samples) <= count:
        return list(samples)
    times = [s.time for s in samples]
    end = times[-1]
    keep = {0, len(samples) - 1}
    for i in range(1, count - 1):
        keep.add(min(bisect.bisect_left(times, end * i / (count - 1)), len(samples) - 1))
    for e in f.events:
        keep.add(min(bisect.bisect_left(times, e.time), len(samples) - 1))
    return [samples[i] for i in sorted(keep)]


def summary_rows(r: FlightResult) -> list[dict]:
    f = r.solution.value
    if f is None:
        return []
    partial = "" if f.completed else "partial flight: not reported"
    deg = math.degrees
    rows = [
        _row("apogee", "Apogee above the site", f.apogee, "m", partial),
        _row("apogee_time", "Time to apogee", f.apogee_time, "s", partial),
        _row("downrange", "Downrange at apogee", f.apogee_downrange, "m",
             partial or "negative: upwind of the pad"),
        _row("max_speed", "Maximum air speed  V_max", f.max_speed if f.completed else None,
             "m/s", partial or f"at t = {f.max_speed_time:.3g} s"),
        _row("max_mach", "Maximum Mach", f.max_mach if f.completed else None, "",
             partial),
        _row("max_q", "Maximum dynamic pressure  q_max", f.max_q / 1000 if f.completed else None,
             "kPa", partial or f"at t = {f.max_q_time:.3g} s, {f.max_q_altitude:.4g} m"),
        _row("max_accel", "Peak axial acceleration", f.max_acceleration / STANDARD_GRAVITY, "g",
             "(T − q A C_A)/m, in standard g"),
        _row("rail_speed", "Rail exit speed", f.rail_exit_speed, "m/s",
             "air-relative" if f.rail_exit_speed is not None else "never left the rail"),
        _row("rail_alpha", "Angle of attack at rail exit",
             None if f.rail_exit_alpha is None else deg(f.rail_exit_alpha), "°",
             "the wind across the rail's direction of motion"),
        _row("burnout_alt", "Burnout altitude", f.burnout_altitude, "m",
             "" if f.burnout_altitude is not None else "the flight stopped before burnout"),
        _row("burnout_speed", "Burnout air speed", f.burnout_speed, "m/s"),
        _row("min_margin", "Least static margin in flight", f.min_margin, "cal",
             "" if f.min_margin_time is None else f"at t = {f.min_margin_time:.3g} s"),
        _row("max_alpha", "Largest |α| in flight", deg(f.max_alpha), "°",
             f"where q ≥ {100 * ALPHA_CHECK_Q_FRACTION:g} % of q_max"),
        _row("steps", "Integration steps", f"{f.steps}", "",
             f"RK4; largest step {1000 * f.largest_step:.3g} ms"),
    ]
    if f.six_dof:
        rows[3:3] = [_row("crossrange", "Crossrange at apogee", f.apogee_crossrange, "m",
                          partial or "positive: left of the launch azimuth")]
        rows.append(_row("max_roll", "Largest roll rate  |p|",
                         math.degrees(f.max_roll_rate), "°/s",
                         f"{f.max_roll_rate / (2 * math.pi):.3g} rev/s; roll inertia "
                         f"{f.roll_inertia:.3g} kg·m²"))
        rows.append(_row("rail_beta", "Sideslip at rail exit",
                         None if f.rail_exit_sideslip is None
                         else math.degrees(f.rail_exit_sideslip), "°"))
    return rows


def event_rows(r: FlightResult) -> list[dict]:
    f = r.solution.value
    if f is None:
        return []
    return [_row("event_" + e.key, e.label, f"{e.time:.3f} s · {e.altitude:.4g} m · {e.speed:.4g} m/s")
            for e in f.events]


def _series(label, points, dashed=False):
    return {"label": label, "dashed": dashed, "points": points}


def curves(r: FlightResult) -> dict:
    """Time histories in page units: altitude m, speed m/s, q kPa, α °, margin cal."""
    f = r.solution.value
    if f is None:
        return {k: [] for k in ("altitude", "speed", "q", "alpha", "margin", "roll")}
    s = _thin(f, CHART_POINTS)
    # α from rail exit until q last falls below 1 % of its peak: near apogee
    # q -> 0 and α no longer says anything about the loads (the α advisory
    # uses the same threshold). Rail exit itself is kept, however low its q.
    last = max((i for i, p in enumerate(s)
                if p.dynamic_pressure >= ALPHA_CHECK_Q_FRACTION * f.max_q), default=-1)
    loaded = [p for p in s[:last + 1] if not p.on_rail]
    return {
        "altitude": [_series("altitude", [{"x": p.time, "y": p.altitude} for p in s])],
        "speed": [_series("air speed", [{"x": p.time, "y": p.airspeed} for p in s])],
        "q": [_series("q", [{"x": p.time, "y": p.dynamic_pressure / 1000} for p in s])],
        "alpha": [_series("α", [{"x": p.time, "y": math.degrees(p.alpha)} for p in loaded])]
        + ([_series("β", [{"x": p.time, "y": math.degrees(p.sideslip)} for p in loaded],
                    dashed=True)] if f.six_dof else []),
        "margin": [_series("margin", [{"x": p.time, "y": p.margin} for p in s])],
        "roll": ([_series("p", [{"x": p.time, "y": math.degrees(p.roll_rate)} for p in s])]
                 if f.six_dof else []),
    }


def drag_curve(r: FlightResult) -> list[dict]:
    """C_D0 against Mach: the estimate's terms stacked, or the stated table."""
    f = r.solution.value
    if f is None:
        return []
    if r.inputs.aero_source != AERO_ESTIMATE:
        return [_series("C_D0 · stated table",
                        [{"x": row.mach, "y": row.cd0} for row in r.inputs.table])]
    terms = (("friction", lambda b: b.friction),
             ("+ nose pressure", lambda b: b.nose_pressure),
             ("+ transitions", lambda b: b.transitions),
             ("+ fin pressure", lambda b: b.fin_pressure),
             ("+ base = C_D0", lambda b: b.base))
    out = []
    for k, (label, _) in enumerate(terms):
        pts = []
        for mach, b in f.drag_curve:
            pts.append({"x": mach, "y": sum(term(b) for _, term in terms[:k + 1])})
        out.append(_series(label, pts, dashed=k < len(terms) - 1))
    return out


def trajectory(r: FlightResult) -> dict:
    """The path in metres for the side view, with event positions."""
    f = r.solution.value
    if f is None:
        return {}
    s = _thin(f, FRAME_COUNT)
    xs = [p.x for p in s]
    zs = [p.altitude for p in s]
    by_time = {round(p.time, 9): p for p in f.samples}

    def where(t):
        p = by_time.get(round(t, 9))
        if p is None:
            p = min(f.samples, key=lambda q: abs(q.time - t))
        return p

    return {
        "path": [{"x": x, "z": z} for x, z in zip(xs, zs)],
        "xMin": min(xs + [0.0]), "xMax": max(xs + [0.0]), "zMax": max(zs + [1.0]),
        # rail exit sits on the pad at this scale; max q and burnout are often
        # close, so their labels go on opposite sides
        "events": [{"key": e.key, "label": e.label, "x": where(e.time).x,
                    "z": where(e.time).altitude, "left": e.key == "max_q"}
                   for e in f.events if e.key in ("burnout", "max_q", "apogee")],
        "completed": f.completed,
    }


def ground_track(r: FlightResult) -> dict:
    """The path seen from above, in metres east and north of the pad."""
    f = r.solution.value
    if f is None or not f.six_dof:
        return {}
    psi = r.inputs.launch_azimuth
    s = _thin(f, FRAME_COUNT)
    east = [p.x * math.sin(psi) - p.crossrange * math.cos(psi) for p in s]
    north = [p.x * math.cos(psi) + p.crossrange * math.sin(psi) for p in s]
    out = {"path": [{"x": e, "z": n} for e, n in zip(east, north)],
           "xMin": min(east + [0.0]), "xMax": max(east + [0.0]),
           "zMin": min(north + [0.0]), "zMax": max(north + [0.0])}
    if r.inputs.wind_from is not None:
        out["windFrom"] = r.inputs.wind_from
    return out


def frames(r: FlightResult) -> list[dict]:
    """Player frames: positions in m, angles in rad, the normal force as a share."""
    f = r.solution.value
    if f is None:
        return []
    s = _thin(f, FRAME_COUNT)
    psi = r.inputs.launch_azimuth
    top_n = max([abs(p.normal_force) for p in s] + [1e-12])
    # the side and attitude views show the wind along the launch azimuth, on one scale
    top_w = max([math.hypot(p.wind, p.wind_cross) for p in s] + [1e-12])
    return [{"t": p.time, "x": p.x, "z": p.altitude, "theta": p.theta, "gamma": p.flight_path,
             "alpha": p.alpha, "speed": p.airspeed, "mach": p.mach, "q": p.dynamic_pressure,
             "thrusting": p.thrust > 0.0, "normalShare": p.normal_force / top_n,
             "windShare": p.wind / top_w, "wind": math.hypot(p.wind, p.wind_cross),
             "xcg": p.x_cg, "xcp": p.x_cp,
             "onRail": p.on_rail, "margin": p.margin,
             "east": p.x * math.sin(psi) - p.crossrange * math.cos(psi),
             "north": p.x * math.cos(psi) + p.crossrange * math.sin(psi),
             "roll": p.roll, "rollRate": p.roll_rate, "beta": p.sideslip,
             "heading": p.heading}
            for p in s]


def drawing(vehicle: Vehicle, cants: tuple = ()) -> dict:
    """The side outline for the attitude view, metres from the nose tip."""
    outline = body_outline(vehicle)
    span = max([y for fs in vehicle.fin_sets for _, y in fin_outline(vehicle, fs)]
               + [vehicle.reference_diameter / 2.0])
    return {
        "length": outline[-1][0],
        "halfHeight": span,
        "outline": [{"x": x, "r": y} for x, y in outline],
        "fins": [{"label": fs.label,
                  "points": [{"x": x, "y": y} for x, y in fin_outline(vehicle, fs)]}
                 for fs in vehicle.fin_sets],
        # the rear view: body radius and, per fin set, count, span and cant (rad)
        "radius": vehicle.reference_diameter / 2.0,
        "rear": [{"count": fs.count, "span": fs.span,
                  "cant": cants[i] if i < len(cants) else 0.0}
                 for i, fs in enumerate(vehicle.fin_sets)],
    }


def equations(r: FlightResult) -> list[dict]:
    f = r.solution.value
    if f is None:
        return []
    mid = max(f.samples, key=lambda s: s.dynamic_pressure)
    out = [
        {"title": "Translation in the pitch plane",
         "equation": "m v′ = (T − q A C_A) e_b + q A C_Nα α e_n − m g e_z",
         "source": "Box, Bishop & Hunt 2011, Eqs. 4 and 24–31 reduced to the plane; C_A = C_D0",
         "substituted": f"at q_max (t = {mid.time:.3g} s): T = {mid.thrust:.4g} N, "
                        f"q A C_A = {mid.axial_force:.4g} N, normal force {mid.normal_force:.3g} N, "
                        f"m = {mid.mass:.4g} kg"},
        {"title": "Rotation about the CG",
         "equation": "I ω′ = −q A C_Nα α (X_CP − X_CG) − (D_aero + C_da) ω",
         "source": "Box et al. Eqs. 5 and 32–36; D_aero = (q A / V) Σ C_Nα,i (X_i − X_CG)² "
                   "(AER-5 P3)",
         "substituted": f"at q_max: X_CP − X_CG = {mid.x_cp - mid.x_cg:.4g} m, "
                        f"margin {mid.margin:.3g} cal"},
        {"title": "Angle of attack in wind",
         "equation": "v_a = v − (W, 0),  γ = atan2(v_a,z, v_a,x),  α = θ − γ",
         "source": "air-relative velocity; the wind is horizontal (OpenRocket §4.1.2)",
         "substituted": ("at rail exit α = "
                         + ("—" if f.rail_exit_alpha is None
                            else f"{math.degrees(f.rail_exit_alpha):.3g}°")
                         + f", exit speed "
                         + ("—" if f.rail_exit_speed is None else f"{f.rail_exit_speed:.3g} m/s"))},
        {"title": "Zero-angle drag",
         "equation": "C_D0 = C_f [(1 + 1/(2f_B)) A_wet,B + Σ (1 + 2t/c̄) A_wet,F]/A_ref "
                     "+ Σ (A_T/A_ref) C_D•,T",
         "source": "OpenRocket technical documentation 13.05, Eqs. 3.85 and 3.97 (§3.4)",
         "substituted": f"at q_max: C_D0 = {mid.cd0:.4g}"
                        + ("" if mid.drag is None else
                           f" = friction {mid.drag.friction:.3g} + nose {mid.drag.nose_pressure:.3g}"
                           f" + transitions {mid.drag.transitions:.3g} + fins "
                           f"{mid.drag.fin_pressure:.3g} + base {mid.drag.base:.3g}; "
                           f"C_f = {mid.drag.skin_friction:.4g} at Re = {mid.drag.reynolds:.3g}")},
        {"title": "Skin friction",
         "equation": "C_f = 1/(1.50 ln Re − 5.6)²;  above Re_crit = 51 (R_s/L)^−1.039: "
                     "C_f = 0.032 (R_s/L)^0.2",
         "source": "Eqs. 3.78–3.81; compressibility 3.82–3.84",
         "substituted": ("stated table: no build-up" if r.inputs.aero_source != AERO_ESTIMATE
                         else f"R_s = {r.inputs.roughness * 1e6:.3g} µm, L = {f.length:.4g} m")},
        {"title": "Turbulence",
         "equation": "x_n = w_n − a₁ x_{n−1} − a₂ x_{n−2},  a_k = (k − 1 − α/2) a_{k−1}/k,  "
                     "U(t) = U + I_u U x(t)",
         "source": "Kasdin's pink-noise filter, two poles, α = 5/3, 20 Hz (Eqs. 4.5–4.7)",
         "substituted": f"U = {r.inputs.wind_speed:.3g} m/s, I_u = "
                        f"{100 * r.inputs.turbulence_intensity:.3g} %, seed {r.inputs.seed}"},
        {"title": "Integration",
         "equation": "y₁ = y₀ + (k₁ + 2k₂ + 2k₃ + k₄) Δt / 6,  Δt ≤ min(20 ms, 0.15/ω_n)",
         "source": "classical RK4 (OpenRocket Eqs. 4.20–4.22); ω_n² = q A C_Nα |X_CP − X_CG|/I",
         "substituted": f"{f.steps} steps, largest {1000 * f.largest_step:.3g} ms "
                        f"(limits {1000 * MAX_STEP:g} ms and {FREQUENCY_STEP:g}/ω_n)"},
    ]
    if f.six_dof:
        out[0] = {
            "title": "Translation (6-DOF)",
            "equation": "m v′ = R [T − q A C_A,  F_n] − m g e_z,  "
                        "F_n = q A C_Nα α_t along −v_b,⊥",
            "source": "body forces turned to launch axes by the attitude quaternion "
                      "(OpenRocket Eqs. 4.13–4.16); α_t = atan2(|v_b,⊥|, u_b)",
            "substituted": out[0]["substituted"]}
        out[1] = {
            "title": "Rotation (6-DOF, axisymmetric)",
            "equation": "I_x p′ = L,  I_t q′ = M_y − p r (I_x − I_t),  "
                        "I_t r′ = M_z − p q (I_t − I_x),  quat′ = ½ quat ⊗ (0, p, q, r)",
            "source": "Euler's equations for principal axes; quaternion rate in place of the "
                      "printed update Eq. 4.24 (AER-6b G2)",
            "substituted": f"I_x = {f.roll_inertia:.4g} kg·m²; largest |p| "
                           f"{math.degrees(f.max_roll_rate):.4g}°/s"}
        out.insert(2, {
            "title": "Roll of canted fins",
            "equation": "L = q A d [N (y_MAC + r_t)(C_Nα)₁ δ / d − N C_Nα0 p Σ c ξ² Δξ / (A d V)]",
            "source": "OpenRocket Eqs. 3.66, 3.69 and 3.70, C_Nα0 = 2π/β (Eq. 3.38); "
                      "subsonic strip theory",
            "substituted": "fin cants " + (", ".join(f"{math.degrees(c):.3g}°"
                                                    for c in r.inputs.fin_cant) or "none")})
    return out


def assumptions(six_dof: bool = False) -> list[dict]:
    first = ({"text": "Six degrees of freedom over a flat Earth without rotation.",
              "consequence": "The Coriolis drift and the Earth's curvature are absent; roll "
                             "comes only from canted fins (subsonic strip theory)."}
             if six_dof else
             {"text": "Pitch plane only: x downrange, z up, a flat Earth without rotation.",
              "consequence": "Yaw, roll and the Coriolis drift are absent; a crosswind out of "
                             "the plane needs the 6-DOF model."})
    return [
        first,
        {"text": "Linear normal force, C_A = C_D0.",
         "consequence": "Above |α| 10° the forces are outside the model and the page warns; "
                        "the source's α-growth of the axial force is not given in closed form."},
        {"text": "The flight ends at apogee.",
         "consequence": "The flip at apogee, the descent and recovery are not simulated."},
        {"text": "The aerodynamic source ends where its relations end.",
         "consequence": "The estimate stops at M 0.8 for a Haack, power or parabolic nose and "
                        "before M 1 for any vehicle; a stated table stops at its last row."},
        {"text": "Drag build-up without interference, fin-tip vortices or launch guides.",
         "consequence": "The source puts launch guides at 0–10 % of a model rocket's drag."},
        {"text": "The thrust curve is used as stated, unless the pressure term is stated.",
         "consequence": "A liquid engine gains thrust with altitude; state the nozzle exit "
                        "diameter and the curve's ambient pressure for it."},
        {"text": "Rigid body; propellant leaves in proportion to impulse at a fixed CG.",
         "consequence": "Sloshing, bending and the exhaust's own momentum are absent; C_da "
                        "carries the thrust damping when stated."},
        {"text": "Wind constant with altitude, along the plane, plus pink-noise gusts.",
         "consequence": "Wind shear and a real wind profile are not modelled."},
    ]


def concept_warnings(concept, inputs) -> list[dict]:
    """AER-6d M5: an engine concept over-expanded at the launch site."""
    if concept is None or concept.carried.exit_pressure is None:
        return []
    air = standard_atmosphere(ATMOSPHERE_MODEL, inputs.site_altitude)
    if air.value is None or concept.carried.exit_pressure >= air.value.pressure:
        return []
    return [{"code": "CONCEPT_OVEREXPANDED", "tone": "warning",
             "message": f"The concept's exit pressure ({concept.carried.exit_pressure / 1e3:.4g} kPa) "
                        f"is below the launch-site pressure ({air.value.pressure / 1e3:.4g} kPa): "
                        "the nozzle is over-expanded at launch. Flow separation is not modelled; "
                        "the thrust there is the attached-flow value."}]


def diagnostics(solution: Solution) -> list[dict]:
    tone = {Severity.ERROR: "error", Severity.WARNING: "warning"}
    return [{"code": d.code, "message": d.message, "tone": tone.get(d.severity, "info")}
            for d in solution.diagnostics]
