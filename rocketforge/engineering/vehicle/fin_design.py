"""Fin sizing, fin load and the flutter screen (AER-3).

For one fin set of a vehicle:

* **Sizing** -- the smallest span in [0.2 s0, 4 s0] at which the lowest
  static margin over the burn equals a stated target: a 41-point scan, then
  ``brent()`` on the first crossing (decision F6).
* **Load** -- one fin in the pitch plane at a stated condition:
  ``N1 = q A_ref K_T(B) (C_Na)_1 alpha`` and root moment ``N1 y_MAC``.
* **Flutter screen** -- NACA TN 4197 Eq. 18 as a flutter-speed index at the
  stated altitude, against the stated flight speed. A screen, never a
  clearance.

Design record: ``docs/engineering/design/AER3_FIN_SIZING_FLUTTER.md``.
Pure, Qt-free, SI.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass

from rocketforge.core.numerics.roots import brent
from rocketforge.core.result import Diagnostic, Severity, Solution, Status
from rocketforge.physics.aerodynamics import (
    fin_body_interference,
    fin_normal_force,
    flutter_speed_index,
    panel_aspect_ratio,
    single_fin_cn_alpha,
    trapezoidal_fin_mac,
)
from rocketforge.physics.atmosphere import standard_atmosphere

from .geometry import Vehicle, fin_root_section, validate
from .stability import analyse_vehicle

__all__ = [
    "ATMOSPHERE_MODEL",
    "FLUTTER_INFO_RATIO",
    "LINEAR_ANGLE_LIMIT",
    "SPAN_BRACKET",
    "FlightCondition",
    "FlightState",
    "FlutterScreen",
    "FinLoad",
    "SpanSizing",
    "flight_state",
    "flutter_screen",
    "fin_load",
    "size_span",
    "margin_versus_span",
    "flutter_versus_span",
    "flutter_versus_altitude",
]

ATMOSPHERE_MODEL = "ussa1976"
#: Decision F6: the span bracket, as multiples of the stated span.
SPAN_BRACKET = (0.2, 4.0)
#: Spans scanned across the bracket before the root is polished.
SPAN_SCAN = 41
#: How often the sizing moves its bracket by its own ratio, down or up, to find the target.
SPAN_MOVES = 3
#: Display threshold for an INFO line (record section 4); not a safety factor.
FLUTTER_INFO_RATIO = 1.5
#: Barrowman's linear range, quoted by the AER-2 sources.
LINEAR_ANGLE_LIMIT = math.radians(10.0)


@dataclass(frozen=True, slots=True)
class FlightCondition:
    mach: float
    altitude: float              # geometric, m
    angle_of_attack: float       # rad


@dataclass(frozen=True, slots=True)
class FlightState:
    mach: float
    altitude: float
    pressure: float
    density: float
    speed_of_sound: float
    speed: float
    dynamic_pressure: float


@dataclass(frozen=True, slots=True)
class FlutterScreen:
    state: FlightState
    aspect_ratio: float
    taper_ratio: float
    thickness_ratio: float
    shear_modulus: float
    flutter_speed: float
    flutter_mach: float
    ratio: float                 # V_f / V


@dataclass(frozen=True, slots=True)
class FinLoad:
    state: FlightState
    single_fin_cn_alpha: float
    body_interference: float
    normal_force: float          # N, one fin
    y_mac: float                 # m from the root
    root_moment: float           # N m


@dataclass(frozen=True, slots=True)
class SpanSizing:
    target_margin: float
    stated_span: float
    sized_span: float
    stated_margin: float
    sized_margin: float
    worst_time: float
    evaluations: int


def _error(code: str, message: str, field: str) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, field)


def _check_condition(condition: FlightCondition) -> list[Diagnostic]:
    ok = all(isinstance(v, (int, float)) and math.isfinite(v)
             for v in (condition.mach, condition.altitude, condition.angle_of_attack))
    if not ok or condition.mach <= 0.0 or abs(condition.angle_of_attack) >= math.pi / 2.0:
        return [_error("FLIGHT_CONDITION_INVALID",
                       "State a Mach number above zero, a finite altitude and an angle of "
                       "attack below 90°.", "condition")]
    return []


def flight_state(condition: FlightCondition) -> Solution[FlightState]:
    """The ENV-1 atmosphere at the stated altitude, with speed and q."""
    errors = _check_condition(condition)
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    air = standard_atmosphere(ATMOSPHERE_MODEL, condition.altitude)
    if air.value is None or air.value.speed_of_sound is None or air.value.density is None:
        reason = air.diagnostics[0].message if air.diagnostics else "no speed of sound"
        return Solution(None, Status.NO_SOLUTION, (_error(
            "FLIGHT_CONDITION_INVALID", f"The atmosphere gives no state there: {reason}",
            "condition.altitude"),))
    a = air.value
    speed = condition.mach * a.speed_of_sound
    return Solution(FlightState(condition.mach, condition.altitude, a.pressure, a.density,
                                a.speed_of_sound, speed, 0.5 * a.density * speed * speed),
                    Status.OK, ())


def _fin_checks(vehicle: Vehicle, index: int) -> list[Diagnostic]:
    errors = list(validate(vehicle))
    if not 0 <= index < len(vehicle.fin_sets):
        errors.append(_error("FIN_SET_UNKNOWN", "Choose a fin set of the vehicle.", "fin_set"))
    return errors


def flutter_screen(vehicle: Vehicle, index: int,
                   condition: FlightCondition) -> Solution[FlutterScreen]:
    errors = _fin_checks(vehicle, index)
    if not errors:
        fins = vehicle.fin_sets[index]
        if fins.thickness is None or fins.shear_modulus is None:
            errors.append(_error("FIN_STIFFNESS_NOT_STATED",
                                 f"{fins.label}: state the fin thickness and shear modulus for "
                                 "the flutter screen.", "fin_sets"))
    state = flight_state(condition)
    errors += list(state.diagnostics) if state.value is None else []
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    fins, s = vehicle.fin_sets[index], state.value
    aspect = panel_aspect_ratio(fins.span, fins.root_chord, fins.tip_chord)
    taper = fins.tip_chord / fins.root_chord
    t_c = fins.thickness / fins.root_chord
    vf = flutter_speed_index(fins.shear_modulus, s.pressure, s.speed_of_sound, aspect, taper, t_c)
    screen = FlutterScreen(s, aspect, taper, t_c, fins.shear_modulus, vf,
                           vf / s.speed_of_sound, vf / s.speed)
    notes = []
    if screen.ratio < 1.0:
        notes.append(Diagnostic(
            "FLUTTER_INDEX_BELOW_FLIGHT_SPEED", Severity.WARNING,
            f"{fins.label}: the flutter-speed index {vf:.4g} m/s is below the flight speed "
            f"{s.speed:.4g} m/s. By TN 4197's criterion this fin is in the flutter region.",
            "fin_sets"))
    elif screen.ratio < FLUTTER_INFO_RATIO:
        notes.append(Diagnostic(
            "FLUTTER_INDEX_MARGIN_SMALL", Severity.INFO,
            f"{fins.label}: V_f/V = {screen.ratio:.3g}. The report's flight data scatter around "
            "its boundary; a ratio this close is not a clearance.", "fin_sets"))
    status = Status.OK_WITH_WARNINGS if any(n.severity is Severity.WARNING for n in notes) \
        else Status.OK
    return Solution(screen, status, tuple(notes))


def fin_load(vehicle: Vehicle, index: int, condition: FlightCondition) -> Solution[FinLoad]:
    errors = _fin_checks(vehicle, index)
    state = flight_state(condition)
    errors += list(state.diagnostics) if state.value is None else []
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    if condition.mach >= 1.0:
        return Solution(None, Status.NO_SOLUTION, (Diagnostic(
            "FIN_LOAD_SUPERSONIC", Severity.INFO,
            f"M = {condition.mach:g}: the subsonic fin relation (Eq. 3.40) gives no load at or "
            "above M 1. The flutter screen still applies.", "condition.mach"),))
    fins, s = vehicle.fin_sets[index], state.value
    radius = fin_root_section(vehicle, fins).diameter_fore / 2.0
    cn1 = single_fin_cn_alpha(fins.root_chord, fins.tip_chord, fins.span, fins.sweep_distance,
                              vehicle.reference_area, condition.mach)
    k = fin_body_interference(fins.span, radius)
    force = fin_normal_force(s.dynamic_pressure, vehicle.reference_area, cn1, k,
                             condition.angle_of_attack)
    _, y_mac, _ = trapezoidal_fin_mac(fins.root_chord, fins.tip_chord, fins.span,
                                      fins.sweep_distance)
    notes = []
    if abs(condition.angle_of_attack) > LINEAR_ANGLE_LIMIT:
        notes.append(Diagnostic(
            "ANGLE_OF_ATTACK_ABOVE_LINEAR", Severity.WARNING,
            f"α = {math.degrees(condition.angle_of_attack):.3g}° is beyond about 10°, where the linear "
            "normal-force slope no longer holds.", "condition.angle_of_attack"))
    load = FinLoad(s, cn1, k, force, y_mac, abs(force) * y_mac)
    return Solution(load, Status.OK_WITH_WARNINGS if notes else Status.OK, tuple(notes))


def _with_span(vehicle: Vehicle, index: int, span: float) -> Vehicle:
    fins = list(vehicle.fin_sets)
    fins[index] = dataclasses.replace(fins[index], span=span)
    return dataclasses.replace(vehicle, fin_sets=tuple(fins))


def _worst_margin(vehicle: Vehicle, mach: float):
    solution = analyse_vehicle(vehicle, mach)
    if solution.value is None:
        return None
    return solution.value.minimum_margin


def size_span(vehicle: Vehicle, index: int, target_margin: float,
              mach: float = 0.0) -> Solution[SpanSizing]:
    """Span of fin set ``index`` whose lowest margin over the burn equals the target."""
    errors = _fin_checks(vehicle, index)
    if not (isinstance(target_margin, (int, float)) and math.isfinite(target_margin)):
        errors.append(_error("TARGET_INVALID", "State a finite target margin in calibers.",
                             "target_margin"))
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    stated = vehicle.fin_sets[index].span
    lo, hi = stated * SPAN_BRACKET[0], stated * SPAN_BRACKET[1]
    calls = [0]

    def residual(span: float) -> float:
        calls[0] += 1
        return _worst_margin(_with_span(vehicle, index, span), mach).margin - target_margin

    # The margin is not monotonic in span: the fins' own mass moves the CG aft,
    # so past some span the margin falls again. Scan the bracket and solve on
    # the first crossing, which is the smallest (lightest) span that reaches
    # the target (record decision F6). The bracket follows the stated span, so
    # it is moved down until it starts below the target on the rising side, and
    # up while the margin still rises at its end: the answer must not depend on
    # the stated span.
    step = SPAN_BRACKET[1] / SPAN_BRACKET[0]
    start = residual(lo)
    for _ in range(SPAN_MOVES):
        if start <= 0.0 and residual(lo / 2.0) <= start:
            break
        lo, hi = lo / step, lo
        start = residual(lo)
    if start > 0.0:
        return Solution(None, Status.NO_SOLUTION, (_error(
            "TARGET_ALREADY_EXCEEDED",
            f"The lowest margin is already {start + target_margin:.3g} cal at the smallest span "
            f"searched, {lo:.4g} m: no fin span brings it down to {target_margin:g} cal. State "
            "a higher target or move the fins.", "target_margin"),))
    low = lo
    for move in range(SPAN_MOVES + 1):
        spans = [lo + (hi - lo) * i / (SPAN_SCAN - 1) for i in range(SPAN_SCAN)]
        values = [residual(x) for x in spans]
        crossing = next((i for i in range(SPAN_SCAN - 1) if values[i] <= 0.0 < values[i + 1]
                         or values[i] == 0.0), None)
        rising = values[-1] == max(values)
        if crossing is not None or not rising or move == SPAN_MOVES:
            break
        lo, hi = hi, hi * step
    if crossing is None:
        best = max(range(SPAN_SCAN), key=lambda i: values[i])
        return Solution(None, Status.NO_SOLUTION, (_error(
            "TARGET_NOT_BRACKETED",
            f"A margin of {target_margin:g} cal is not reached for spans from {low:.4g} m to "
            f"{hi:.4g} m. The highest is {values[best] + target_margin:.3g} cal at "
            f"{spans[best]:.4g} m. Change the chords, the position or the target.",
            "target_margin"),))
    if values[crossing] == 0.0:
        span = spans[crossing]
        converged = True
    else:
        span, report = brent(residual, spans[crossing], spans[crossing + 1],
                             xtol=1e-7 * stated, rtol=1e-10, max_iter=100)
        converged = report.converged
    worst = _worst_margin(_with_span(vehicle, index, span), mach)
    stated_worst = _worst_margin(vehicle, mach)
    return Solution(SpanSizing(target_margin, stated, span, stated_worst.margin, worst.margin,
                               worst.time, calls[0]),
                    Status.OK if converged else Status.OK_WITH_WARNINGS, ())


def margin_versus_span(vehicle: Vehicle, index: int, mach: float = 0.0,
                       count: int = 41) -> list[tuple[float, float]]:
    """``(span, lowest margin)`` over the sizing bracket."""
    stated = vehicle.fin_sets[index].span
    lo, hi = stated * SPAN_BRACKET[0], stated * SPAN_BRACKET[1]
    out = []
    for i in range(count):
        span = lo + (hi - lo) * i / (count - 1)
        worst = _worst_margin(_with_span(vehicle, index, span), mach)
        if worst is not None:
            out.append((span, worst.margin))
    return out


def flutter_versus_span(vehicle: Vehicle, index: int, condition: FlightCondition,
                        count: int = 41) -> list[tuple[float, float]]:
    """``(span, V_f)`` over the sizing bracket at the stated condition."""
    stated = vehicle.fin_sets[index].span
    lo, hi = stated * SPAN_BRACKET[0], stated * SPAN_BRACKET[1]
    out = []
    for i in range(count):
        span = lo + (hi - lo) * i / (count - 1)
        screen = flutter_screen(_with_span(vehicle, index, span), index, condition)
        if screen.value is not None:
            out.append((span, screen.value.flutter_speed))
    return out


def flutter_versus_altitude(vehicle: Vehicle, index: int, condition: FlightCondition,
                            top: float = 30000.0, count: int = 61) -> list[tuple[float, float]]:
    """``(altitude, V_f)`` from sea level to ``top`` for the stated fin."""
    out = []
    for i in range(count):
        h = top * i / (count - 1)
        screen = flutter_screen(vehicle, index, dataclasses.replace(condition, altitude=h))
        if screen.value is not None:
            out.append((h, screen.value.flutter_speed))
    return out
