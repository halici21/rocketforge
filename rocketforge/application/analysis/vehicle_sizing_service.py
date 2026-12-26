"""Vehicle Sizing (AER-7): the page's fields, rows, drawing and equations.

Turns typed display values into :class:`SizingInputs`, sizes, flies the sized
rocket once more with the AER-6a model where that model reaches, and lays the
result out as rows. The relations live in ``engineering/vehicle/sizing.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.constants import STANDARD_GRAVITY
from rocketforge.core.result import Severity, Solution
from rocketforge.engineering.vehicle import FlightInputs, simulate_flight
from rocketforge.engineering.vehicle.flight import ESTIMATE_MACH_LIMIT
from rocketforge.engineering.vehicle.sizing import (
    DRAG_ESTIMATE,
    DRAG_TABLE,
    SEA_LEVEL_PRESSURE,
    BodyInputs,
    FinInputs,
    MissionInputs,
    PropulsionInputs,
    SizingInputs,
    TradePoint,
    VehicleSizing,
    size_vehicle,
)
from rocketforge.physics.aerodynamics import FinProfile, NoseShape, nose_profile_points

__all__ = ["FIELDS", "NOSE_SHAPES", "FIN_PROFILES", "TRADE_CHOICES", "SizingResult", "parse_table",
           "format_table", "missing_fields", "build_inputs", "display_values", "compute",
           "summary_rows", "check_rows", "frames", "nose_profile", "search_curve",
           "budget_rows", "equations",
           "assumptions", "diagnostics", "flight_seed", "trade_points", "trade_message"]

#: key -> (group, label, unit, display units per SI unit, step, optional).
FIELDS: dict[str, tuple[str, str, str, float, float, bool]] = {
    "payload_mass": ("Mission", "Payload mass", "kg", 1.0, 0.1, False),
    "payload_length": ("Mission", "Payload bay length", "mm", 1e3, 10, False),
    "target_apogee": ("Mission", "Target apogee above site", "m", 1.0, 100, False),
    "site_altitude": ("Mission", "Site altitude", "m", 1.0, 100, False),
    "rail_length": ("Mission", "Rail length", "m", 1.0, 0.5, False),
    "rail_elevation": ("Mission", "Rail elevation", "°", 180.0 / math.pi, 1, False),
    "exhaust_velocity": ("Propulsion", "Exhaust velocity  c", "m/s", 1.0, 10, False),
    "vacuum_exhaust_velocity": ("Propulsion", "c in vacuum, optional", "m/s", 1.0, 10, True),
    "propellant_density": ("Propulsion", "Propellant density", "kg/m³", 1.0, 10, False),
    "fill_fraction": ("Propulsion", "Section filled", "%", 100.0, 1, False),
    "thrust_to_weight": ("Propulsion", "Liftoff thrust/weight", "", 1.0, 0.1, False),
    "structural_coefficient": ("Propulsion", "Structural coefficient  ε", "", 1.0, 0.01, False),
    "nose_fineness": ("Body", "Nose length / d", "", 1.0, 0.1, False),
    "structure_cg": ("Body", "Structure CG from the tip", "% L", 100.0, 1, False),
    "fineness": ("Body", "Body length / d", "", 1.0, 0.5, True),
    "diameter": ("Body", "or the diameter  d", "mm", 1e3, 1, True),
    "count": ("Tail fins, in diameters", "Number of fins", "", 1.0, 1, False),
    "root_chord": ("Tail fins, in diameters", "Root chord / d", "", 1.0, 0.1, False),
    "tip_chord": ("Tail fins, in diameters", "Tip chord / d", "", 1.0, 0.1, False),
    "sweep": ("Tail fins, in diameters", "Sweep distance / d", "", 1.0, 0.1, False),
    "thickness": ("Tail fins, in diameters", "Thickness / d", "", 1.0, 0.01, False),
    "density": ("Tail fins, in diameters", "Fin material density", "kg/m³", 1.0, 10, False),
    "margin": ("Tail fins, in diameters", "Lowest static margin", "cal", 1.0, 0.1, False),
    "roughness": ("Drag", "Surface roughness", "µm", 1e6, 1, False),
}
_MISSION = ("payload_mass", "payload_length", "target_apogee", "site_altitude", "rail_length",
            "rail_elevation")
_PROPULSION = ("exhaust_velocity", "propellant_density", "fill_fraction", "thrust_to_weight",
               "structural_coefficient", "vacuum_exhaust_velocity")
_BODY = ("nose_fineness", "structure_cg", "fineness", "diameter")
_FINS = ("count", "root_chord", "tip_chord", "sweep", "thickness", "density", "margin")

NOSE_SHAPES = ((NoseShape.TANGENT_OGIVE, "Ogive", 0.0), (NoseShape.CONE, "Cone", 0.0),
               (NoseShape.HAACK, "Von Kármán", 0.0))
FIN_PROFILES = ((FinProfile.SQUARE, "Square"), (FinProfile.ROUNDED, "Rounded"),
                (FinProfile.AIRFOIL, "Airfoil"))
TRADE_CHOICES = (("thrust_to_weight", "Thrust/weight", "Liftoff thrust / weight"),
                 ("structural_coefficient", "Structure", "Structural coefficient  ε"),
                 ("exhaust_velocity", "Exhaust velocity", "Exhaust velocity  c  [m/s]"),
                 ("shape", "Body shape", ""))


@dataclass(frozen=True, slots=True)
class SizingResult:
    solution: Solution[VehicleSizing]
    check_apogee: float | None       # AER-6a's apogee for the sized rocket
    check_note: str
    question: tuple


# -- inputs ------------------------------------------------------------------


def parse_table(text: str) -> tuple[tuple[float, float], ...] | None:
    """``M  C_D`` per line, or None when a line is not two numbers."""
    rows = []
    for line in text.splitlines():
        parts = line.replace(",", " ").replace(";", " ").split()
        if not parts:
            continue
        try:
            mach, cd = (float(p) for p in parts)
        except ValueError:
            return None
        rows.append((mach, cd))
    return tuple(rows)


def format_table(rows) -> str:
    return "\n".join(f"{m:g}  {cd:g}" for m, cd in rows)


def missing_fields(values: dict, drag_source: str | None) -> list[str]:
    """The labels of what is still to be stated."""
    out = [label for key, (_, label, _, _, _, optional) in FIELDS.items()
           if values[key] is None and not optional
           and not (key == "roughness" and drag_source != DRAG_ESTIMATE)]
    if drag_source is None:
        out.append("Drag source")
    return out


def build_inputs(values: dict, nose: int, profile: int | None, drag_source: str,
                 table: tuple) -> SizingInputs:
    """The stated display values in SI. The caller has checked none is missing."""
    si = {k: None if values[k] is None else values[k] / FIELDS[k][3] for k in FIELDS}
    if si["count"] is not None and si["count"] == int(si["count"]):
        si["count"] = int(si["count"])
    shape, _, parameter = NOSE_SHAPES[nose]
    estimate = drag_source == DRAG_ESTIMATE
    return SizingInputs(
        MissionInputs(**{k: si[k] for k in _MISSION}),
        PropulsionInputs(**{k: si[k] for k in _PROPULSION}),
        BodyInputs(nose_shape=shape, nose_parameter=parameter, **{k: si[k] for k in _BODY}),
        FinInputs(**{k: si[k] for k in _FINS}), drag_source,
        si["roughness"] if estimate else None,
        FIN_PROFILES[profile][0] if estimate and profile is not None else None,
        () if estimate else table)


def display_values(inputs: SizingInputs) -> dict:
    """The fields of an example, in display units."""
    out = {}
    for part, keys in ((inputs.mission, _MISSION), (inputs.propulsion, _PROPULSION),
                       (inputs.body, _BODY), (inputs.fins, _FINS), (inputs, ("roughness",))):
        for key in keys:
            value = getattr(part, key)
            out[key] = None if value is None else float(f"{value * FIELDS[key][3]:.10g}")
    return out


# -- computing ---------------------------------------------------------------


def _flight_inputs(s: VehicleSizing, wind: float) -> FlightInputs:
    i, t = s.inputs, s.trial
    return FlightInputs(
        aero_source="estimate", site_altitude=i.mission.site_altitude,
        rail_length=i.mission.rail_length, rail_elevation=i.mission.rail_elevation,
        wind_speed=wind, turbulence_intensity=0.0, seed=1, roughness=i.roughness,
        fin_profile=i.fin_profile, nozzle_exit_diameter=_exit_diameter(s),
        thrust_reference_pressure=None if t.exit_area is None else SEA_LEVEL_PRESSURE)


def _exit_diameter(s: VehicleSizing) -> float | None:
    area = s.trial.exit_area
    return None if not area else math.sqrt(4.0 * area / math.pi)


def compute(inputs: SizingInputs, question: tuple) -> SizingResult:
    solution = size_vehicle(inputs)
    s = solution.value
    if s is None:
        return SizingResult(solution, None, "", question)
    if inputs.drag_source == DRAG_TABLE:
        return SizingResult(solution, None, "Not flown again: the Flight Simulation model also "
                            "needs a normal-force slope and a CP against Mach, which a drag table "
                            "does not hold.", question)
    if s.ascent.max_mach > ESTIMATE_MACH_LIMIT:
        return SizingResult(solution, None, "Not flown again: the flight is supersonic and the "
                            "Flight Simulation estimate of normal force ends at Mach 1.", question)
    flown = simulate_flight(s.trial.vehicle, _flight_inputs(s, 0.0))
    if flown.value is None or flown.value.apogee is None:
        reason = (flown.diagnostics[0].message if flown.value is None
                  else flown.value.stop_reason)
        return SizingResult(solution, None, f"The Flight Simulation model stopped: {reason}",
                            question)
    return SizingResult(solution, flown.value.apogee,
                        "The same rocket in the 3-DOF Flight Simulation model, no wind. It has "
                        "attitude, normal force and damping; the sizing flight is a point.",
                        question)


def flight_seed(s: VehicleSizing) -> dict:
    """What the sizing states for the Flight Simulation page. Wind is not among it."""
    i = s.inputs
    d_e = _exit_diameter(s)
    return {
        "site_altitude": i.mission.site_altitude, "rail_length": i.mission.rail_length,
        "rail_elevation_deg": math.degrees(i.mission.rail_elevation),
        "roughness_um": None if i.roughness is None else 1e6 * i.roughness,
        "nozzle_exit_mm": None if d_e is None else 1e3 * d_e,
        "thrust_reference_kpa": None if d_e is None else SEA_LEVEL_PRESSURE / 1e3,
        "fin_profile": i.fin_profile}


# -- rows --------------------------------------------------------------------


def _text(value: float, digits: int = 4) -> str:
    """``digits`` significant figures, without an exponent up to ten million."""
    text = f"{value:.{digits}g}"
    return f"{float(text):.0f}" if "e+" in text and abs(value) < 1e7 else text


def _row(key: str, label: str, value: float, unit: str, note: str = "", digits: int = 4) -> dict:
    return {"key": key, "label": label, "rowValue": _text(value, digits), "unit": unit,
            "note": note}


def summary_rows(r: SizingResult) -> list[dict]:
    s = r.solution.value
    if s is None:
        return []
    t, a, i = s.trial, s.ascent, s.inputs
    c = i.propulsion.exhaust_velocity
    rows = [
        _row("liftoff_mass", "Liftoff mass", t.liftoff_mass, "kg"),
        _row("propellant_mass", "Propellant mass", t.propellant_mass, "kg"),
        _row("structure_mass", "Structure mass, fins included", t.structure_mass, "kg",
             "From the stated structural coefficient. The program does not estimate it."),
        _row("mass_ratio", "Mass ratio  m₀/m_f", t.mass_ratio, ""),
        _row("thrust", "Thrust at the stated c", t.thrust / 1e3, "kN"),
        _row("burn_time", "Burn time", t.burn_time, "s"),
        _row("impulse", "Total impulse at the stated c", t.thrust * t.burn_time / 1e3, "kN·s"),
        _row("isp", "Specific impulse  c/g₀", c / STANDARD_GRAVITY, "s"),
        _row("diameter", "Diameter", 1e3 * t.diameter, "mm"),
        _row("length", "Length", 1e3 * t.length, "mm"),
        _row("propulsion_length", "Propulsion section length", 1e3 * t.propulsion_length, "mm"),
        _row("span", "Fin span, root to tip", 1e3 * t.span, "mm",
             "The smallest span that gives the stated margin at its worst instant."),
        _row("margin", "Lowest static margin, Mach 0", t.margin, "cal"),
        _row("rail_exit", "Speed at the end of the rail", a.rail_exit_speed, "m/s"),
        _row("burnout_speed", "Speed at burnout", a.burnout.speed, "m/s"),
        _row("burnout_altitude", "Altitude at burnout", a.burnout.altitude, "m"),
        _row("max_mach", "Highest Mach number", a.max_mach, "", "", 3),
        _row("max_q", "Highest dynamic pressure", a.max_q / 1e3, "kPa"),
        _row("max_load", "Highest axial load", a.max_axial_load / STANDARD_GRAVITY, "g₀", "", 3),
        _row("apogee", "Apogee above the site", a.apogee, "m", "", 6),
    ]
    if t.exit_area is not None:
        rows.insert(5, _row("site_thrust", "Thrust at the site's pressure",
                            t.site_thrust / 1e3, "kN",
                            "The stated thrust-to-weight ratio is for this thrust."))
        rows.insert(9, _row("exit_diameter", "Nozzle exit diameter implied",
                            1e3 * math.sqrt(4.0 * t.exit_area / math.pi), "mm",
                            "A_e = ṁ (c_vac − c) / 101 325 Pa."))
    return rows


def check_rows(r: SizingResult) -> list[dict]:
    s = r.solution.value
    if s is None:
        return []
    rows = [_row("ideal_apogee", "Straight up, no drag, constant g", s.ideal_apogee, "m",
                 "The same rocket by the closed-form equations, with the exhaust velocity at "
                 "the site.", 5)]
    if s.ideal_propellant is not None:
        rows.append(_row("ideal_propellant", "Propellant without drag", s.ideal_propellant, "kg"))
    if r.check_apogee is not None:
        off = 100.0 * (r.check_apogee / s.ascent.apogee - 1.0)
        rows.append(_row("check_apogee", "Flown by Flight Simulation", r.check_apogee, "m",
                         r.check_note, 6))
        rows.append({"key": "check_difference", "label": "Difference from the sizing flight",
                     "rowValue": f"{off:+.2f}", "unit": "%", "note": r.check_note})
    return rows


def budget_rows(r: SizingResult) -> list[dict]:
    """Where the ideal speed went, as shares of it, for the bar."""
    s = r.solution.value
    if s is None:
        return []
    b = s.budget
    return [{"key": key, "label": label, "speed": f"{_text(v)} m/s", "share": max(0.0, v / b.ideal)}
            for key, label, v in (("speed", "Speed at burnout", b.burnout_speed),
                                  ("gravity", "Taken by gravity", b.gravity),
                                  ("drag", "Taken by drag", b.drag))]


def frames(r: SizingResult) -> list[dict]:
    """Every rocket the search flew, in the order it flew them; the answer comes last."""
    s = r.solution.value
    if s is None:
        return []
    out = []
    flown = [h for h in s.history if h[0] is not s.trial] + [(s.trial, s.ascent.apogee)]
    for i, (t, apogee) in enumerate(flown):
        fins = t.vehicle.fin_sets[0]
        reach = "left the drag source" if apogee is None else f"apogee {_text(apogee, 5)} m"
        out.append({
            "propellant": t.propellant_mass, "apogee": apogee,
            "length": t.length, "radius": t.diameter / 2.0, "noseLength": t.nose_length,
            "motorFront": t.length - t.propulsion_length,
            "half": t.diameter / 2.0 + t.span,
            "root": fins.root_chord, "tip": fins.tip_chord, "sweep": fins.sweep_distance,
            "span": t.span,
            "label": f"Trial {i + 1} of {len(flown)} · propellant {_text(t.propellant_mass)} kg · "
                     f"liftoff {_text(t.liftoff_mass)} kg · {reach}"})
    return out


def nose_profile(r: SizingResult) -> list[dict]:
    """The nose as shares of its length and of the body radius.

    The nose fineness is stated, so every trial has the same profile in
    these shares and one list draws them all.
    """
    s = r.solution.value
    if s is None:
        return []
    nose = s.trial.vehicle.nose
    radius = nose.diameter / 2.0
    return [{"x": x / nose.length, "r": y / radius}
            for x, y in nose_profile_points(nose.shape, nose.length, radius, nose.parameter, 32)]


def search_curve(r: SizingResult) -> list[dict]:
    s = r.solution.value
    if s is None:
        return []
    return [{"x": t.propellant_mass, "y": a}
            for t, a in sorted(s.history, key=lambda h: h[0].propellant_mass) if a is not None]


def trade_points(points: list[TradePoint], scale: float) -> list[dict]:
    return [{"x": p.value * scale, "y": p.liftoff_mass} for p in points
            if p.liftoff_mass is not None]


def trade_message(points: list[TradePoint]) -> str:
    lost = [p for p in points if p.liftoff_mass is None]
    if not lost:
        return ""
    codes = ", ".join(sorted({p.reason for p in lost}))
    return f"{len(lost)} of {len(points)} values give no rocket and are not drawn ({codes})."


def equations(r: SizingResult) -> list[dict]:
    s = r.solution.value
    if s is None:
        return []
    t, a, b, p = s.trial, s.ascent, s.budget, s.inputs.propulsion
    c_s = t.site_thrust / t.mass_flow          # the exhaust velocity at the site's pressure
    tm = "NASA TM X-52390 (Evvard, 1966-67)"
    return [
        {"title": "Structure from the stated coefficient",
         "equation": "<i>m</i><sub>s</sub> = ε <i>m</i><sub>p</sub> / (1 − ε)",
         "source": "Definition: ε = structure / (structure + propellant)",
         "substituted": f"{p.structural_coefficient:g} × {t.propellant_mass:.4g} / "
                        f"{1 - p.structural_coefficient:g} = {t.structure_mass:.4g} kg. The mass "
                        f"ratio can never pass 1/ε = {1 / p.structural_coefficient:.3g}."},
        {"title": "Thrust and burn time",
         "equation": "<i>F</i><sub>s</sub> = (<i>T/W</i>) <i>m</i><sub>0</sub> <i>g</i>,   "
                     "<i>t</i><sub>b</sub> = <i>m</i><sub>p</sub> <i>c</i><sub>s</sub> / "
                     "<i>F</i><sub>s</sub>",
         "source": "Definitions at the site's air pressure (s); constant propellant flow",
         "substituted": f"F_s = {_text(t.site_thrust)} N, t_b = {t.propellant_mass:.4g} × "
                        f"{c_s:.5g} / {_text(t.site_thrust)} = "
                        f"{t.burn_time:.4g} s"},
        {"title": "Body length from the propellant's volume",
         "equation": "<i>L</i><sub>M</sub> = 4 <i>m</i><sub>p</sub> / (ρ φ π <i>d</i>²)",
         "source": "Geometry; φ is the share of the section filled with propellant",
         "substituted": f"d = {t.diameter:.4g} m → L_M = {t.propulsion_length:.4g} m, "
                        f"L = {t.length:.4g} m"},
        {"title": "Speed at burnout, no drag",
         "equation": "<i>v</i><sub>b</sub> = <i>c</i><sub>s</sub> ln(<i>m</i><sub>0</sub>/"
                     "<i>m</i><sub>f</sub>) − <i>g t</i><sub>b</sub>",
         "source": f"{tm}, Eq. (24), p. 12",
         "substituted": f"{c_s:.5g} ln {t.mass_ratio:.4g} = "
                        f"{_text(c_s * math.log(t.mass_ratio))} m/s before gravity"},
        {"title": "Apogee, no drag",
         "equation": "<i>h</i> = <i>c</i><sub>s</sub> <i>t</i><sub>b</sub> "
                     "[1 − ln <i>R</i> / (<i>R</i> − 1)] − <i>g t</i><sub>b</sub>²/2 + "
                     "<i>v</i><sub>b</sub>²/(2<i>g</i>)",
         "source": "TM X-52390, Eq. (25) p. 12 and p. 13; R = m₀/m_f",
         "substituted": f"{_text(s.ideal_apogee, 5)} m without drag, "
                        f"{_text(a.apogee, 5)} m with it"},
        {"title": "The flight the search repeats",
         "equation": "<i>m</i> d<b>v</b>/d<i>t</i> = (<i>T</i> − ½ρ<i>v</i>² <i>A C</i>"
                     "<sub>D</sub>) <b>v</b>/<i>v</i> − <i>m g</i>(<i>h</i>) <b>e</b><sub>z</sub>",
         "source": "A point that flies along its velocity",
         "substituted": f"{len(a.samples)} points, {len(s.history)} rockets flown"},
        {"title": "Where the ideal speed went",
         "equation": "∫(<i>T/m</i>) d<i>t</i> = <i>v</i><sub>b</sub> + ∫<i>g</i> sin γ d<i>t</i> "
                     "+ ∫(<i>D/m</i>) d<i>t</i>",
         "source": "The equation above, along the path, up to burnout",
         "substituted": f"{b.ideal:.4g} = {b.burnout_speed:.4g} + {b.gravity:.4g} + "
                        f"{b.drag:.4g} m/s"},
    ]


ASSUMPTIONS = (
    ("One stage, constant propellant flow.",
     "A motor whose thrust rises or falls gives another burnout speed and another loss."),
    ("The structural coefficient is yours.",
     "It decides the size more than any other input here. Small rockets have a large one; "
     "take it from a comparable vehicle and vary it in the trade."),
    ("The rocket flies along its velocity, in still air.",
     "No weathercocking and no angle-of-attack drag. Flight Simulation adds both."),
    ("The margin is the subsonic one, at Mach 0.",
     "Near and above Mach 1 the centre of pressure moves; the fins are then not proven."),
    ("The payload and the propellant are uniform rods; the structure is one uniform rod of the "
     "full length with its CG where you state it.",
     "Real parts are lumped. Check the margin again with the real masses."),
    ("The propellant's CG stays in place as it burns.",
     "True for a core-burning grain, not for an end burner or for draining tanks."),
    ("Drag is zero above 86 km.",
     "The U.S. Standard Atmosphere 1976 gives no speed of sound there."),
    ("Nothing is checked for strength, heating or flutter.",
     "The highest dynamic pressure and axial load are given so that you can."),
)


def assumptions() -> list[dict]:
    return [{"text": t, "consequence": c} for t, c in ASSUMPTIONS]


def diagnostics(r: SizingResult) -> list[dict]:
    out = [{"code": d.code, "message": d.message,
            "tone": {Severity.ERROR: "error", Severity.WARNING: "warning"}.get(d.severity, "info")}
           for d in r.solution.diagnostics]
    if r.solution.value is not None and r.check_apogee is None:
        out.append({"code": "FLIGHT_CHECK_NOT_RUN", "message": r.check_note, "tone": "info"})
    return out
