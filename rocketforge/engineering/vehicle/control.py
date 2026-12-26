"""Control surfaces, trim, hinge moments, actuators and TVC (AER-4).

For one vehicle at one stated subsonic flight condition:

* **Control power** of an all-moving four-fin set (C1-C3): the pitch pair's
  ``C_Ndelta = 2 (C_Na)_1 [k_W(B) + k_B(W)]`` (NACA Report 1307), acting at
  the panel CP.
* **Trim** per burn frame (C5): ``delta/alpha`` from the moment balance about
  the CG, the trim alpha at full deflection and at the 10 deg linear limit
  of the panel, and the load factor there.
* **Hinge moment** per panel (C6): ``H = N_p (x_p - x_h)`` with the panel CP
  at M 0 and at the stated Mach (techdoc Eqs. 3.34-3.36).
* **Actuator** (C7): stated torque, rate and bandwidth against the hinge
  moment and the airframe weathercock frequency.
* **Thrust vector** (C8): ``T sin delta_T (x_g - x_cg)`` over the burn.

Canard-tail vortex interference is not modelled (C9). Design record:
``docs/engineering/design/AER4_CONTROL_SURFACES.md``. Pure, Qt-free, SI,
angles in radians.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rocketforge.core.result import Diagnostic, Severity, Solution, Status
from rocketforge.physics.aerodynamics import (
    body_carryover_alpha,
    body_carryover_deflection,
    fin_body_interference,
    fin_cp_fraction,
    fin_cp_known,
    panel_in_body_alpha,
    panel_in_body_deflection,
    radius_to_semispan,
    single_fin_cn_alpha,
    trapezoidal_fin_mac,
)

from .fin_design import LINEAR_ANGLE_LIMIT, FlightCondition, FlightState, flight_state
from .geometry import Vehicle, fin_root_section, layout, validate
from .mass import STANDARD_GRAVITY, mass_properties
from .stability import analyse_vehicle

__all__ = [
    "CG_CLEARANCE_CALIBERS",
    "MAX_SURFACE_DEFLECTION",
    "Actuator",
    "ActuatorCheck",
    "ControlAnalysis",
    "ControlFrame",
    "ControlPower",
    "ControlSurface",
    "HingeMoment",
    "ThrustVector",
    "analyse_control",
    "control_power",
    "cp_travel",
    "vehicle_aft_end",
]

MAX_SURFACE_DEFLECTION = math.radians(30.0)
CG_CLEARANCE_CALIBERS = 0.1


@dataclass(frozen=True, slots=True)
class ControlSurface:
    """An all-moving four-fin set: its index, hinge line and deflection limit."""

    fin_index: int
    hinge_from_root_le: float     # m, along the root chord
    max_deflection: float         # rad


@dataclass(frozen=True, slots=True)
class Actuator:
    """Stated actuator capability; ``None`` is Unresolved, never a default."""

    torque: float | None = None       # N m, per panel
    rate: float | None = None         # rad/s
    bandwidth: float | None = None    # Hz


@dataclass(frozen=True, slots=True)
class ThrustVector:
    gimbal_x: float               # m from the nose tip
    max_deflection: float         # rad


@dataclass(frozen=True, slots=True)
class ControlPower:
    label: str
    r_over_s: float
    single_fin_cn_alpha: float
    panel_alpha: float            # K_W(B)
    body_alpha: float             # K_B(W)
    panel_deflection: float       # k_W(B)
    body_deflection: float        # k_B(W)
    barrowman_factor: float       # K_T(B), the AER-2 alpha factor
    cn_delta: float               # per rad, on A_ref, pitch pair with carry-over
    x_delta: float                # m, where the control force acts (panel CP)


@dataclass(frozen=True, slots=True)
class HingeMoment:
    mac: float
    x_mac_le: float               # m aft of the root leading edge
    aspect_ratio: float           # 2 s^2 / A_fin
    cp_fraction_low: float        # X_f/c at M 0
    cp_fraction: float            # X_f/c at the stated Mach
    hinge_from_root_le: float
    arm_low: float                # m, x_p - x_h at M 0
    arm: float                    # m, x_p - x_h at the stated Mach
    balanced_hinge: float         # m, hinge midway between the two CP positions
    panel_force: float            # N, one panel at alpha and +delta_max
    moments: tuple[tuple[str, float], ...]  # (case, N m)
    design_moment: float          # N m, the largest magnitude


@dataclass(frozen=True, slots=True)
class ControlFrame:
    time: float
    thrust: float
    mass: float
    x_cg: float
    delta_per_alpha: float | None     # None when the surface sits at the CG
    trim_alpha: float | None          # rad, the smaller of the two limits
    trim_delta: float | None          # rad
    limited_by: str                   # "deflection", "linear", "none"
    load_factor: float | None
    fin_moment: float                 # N m at delta_max and the stated q
    tvc_moment: float | None          # N m at delta_T max


@dataclass(frozen=True, slots=True)
class ActuatorCheck:
    torque_margin: float | None
    time_to_full: float | None        # s
    airframe_frequency: float | None  # Hz, at lift-off; None when not statically stable
    bandwidth_ratio: float | None
    frequency_is_upper_bound: bool    # part of the pitch inertia lacking
    lacking_inertia: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ControlAnalysis:
    state: FlightState
    surface: ControlSurface
    power: ControlPower
    hinge: HingeMoment
    frames: tuple[ControlFrame, ...]
    actuator: ActuatorCheck
    thrust_vector: ThrustVector | None
    vehicle_cn_alpha: float
    vehicle_x_cp: float
    reference_area: float
    reference_diameter: float

    @property
    def liftoff(self) -> ControlFrame:
        return self.frames[0]

    @property
    def burnout(self) -> ControlFrame:
        return self.frames[-1]


def _error(code: str, message: str, field: str) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, field)


def cp_aspect(fins) -> float:
    """The two-panel aspect ratio of Eq. 3.35, ``2 s^2 / A_fin``."""
    return 2.0 * fins.span ** 2 / fins.fin_area


def cp_travel(vehicle: Vehicle, index: int, machs) -> list[tuple[float, float]]:
    """``X_f/c`` against Mach for one fin set (Eqs. 3.34-3.36), for the chart."""
    aspect = cp_aspect(vehicle.fin_sets[index])
    return [(m, fin_cp_fraction(m, aspect)) for m in machs if fin_cp_known(m, aspect)]


def _check(vehicle: Vehicle, surface: ControlSurface, condition: FlightCondition,
           tvc: ThrustVector | None) -> list[Diagnostic]:
    errors = list(validate(vehicle))
    if errors:
        return errors
    if not 0 <= surface.fin_index < len(vehicle.fin_sets):
        return [_error("FIN_SET_UNKNOWN", "Choose a fin set of the vehicle.", "fin_set")]
    fins = vehicle.fin_sets[surface.fin_index]
    if fins.count != 4:
        errors.append(_error(
            "CONTROL_FIN_COUNT_NOT_FOUR",
            f"{fins.label} has {fins.count} fins. The control model takes four fins in '+' "
            "orientation, whose pitch pair deflects; other counts mix pitch and yaw.",
            "fin_set"))
    if not (math.isfinite(surface.hinge_from_root_le)
            and 0.0 <= surface.hinge_from_root_le <= fins.root_chord):
        errors.append(_error("CONTROL_INPUT_INVALID",
                             f"Place the hinge line on the root chord (0 to "
                             f"{fins.root_chord:g} m from its leading edge).", "hinge"))
    if not (math.isfinite(surface.max_deflection)
            and 0.0 < surface.max_deflection <= MAX_SURFACE_DEFLECTION):
        errors.append(_error("CONTROL_INPUT_INVALID",
                             "State a maximum deflection above 0° and up to 30°.",
                             "max_deflection"))
    if tvc is not None and not (math.isfinite(tvc.gimbal_x) and tvc.gimbal_x > 0.0
                                and math.isfinite(tvc.max_deflection)
                                and 0.0 < tvc.max_deflection < math.pi / 2.0):
        errors.append(_error("CONTROL_INPUT_INVALID",
                             "State the gimbal point aft of the nose tip and a gimbal angle "
                             "above 0°.", "thrust_vector"))
    if condition.mach >= 1.0:
        errors.append(_error(
            "CONTROL_SUPERSONIC",
            f"M = {condition.mach:g}: the panel slope (Eq. 3.40) is subsonic, so control "
            "power, trim and hinge moment are not formed at or above M 1.", "condition.mach"))
    elif not fin_cp_known(condition.mach, cp_aspect(fins)):
        errors.append(_error(
            "CONTROL_CP_NOT_KNOWN",
            f"{fins.label}: above M 0.5 the panel CP is known only for an aspect ratio 2s²/A of "
            f"{1.0 / math.sqrt(3.0):.3f} or more (Eq. 3.35); this fin has "
            f"{cp_aspect(fins):.3g}. State a Mach number up to 0.5 or a larger span.",
            "condition.mach"))
    return errors


def control_power(vehicle: Vehicle, surface: ControlSurface, mach: float) -> ControlPower:
    """The pitch pair's normal force per radian of deflection and where it acts (C1-C3).

    Valid on 0 <= M < 1 where the panel CP is known (``fin_cp_known``); the
    flight of AER-8 evaluates it at its own Mach.
    """
    fins = vehicle.fin_sets[surface.fin_index]
    radius = fin_root_section(vehicle, fins).diameter_fore / 2.0
    x = radius_to_semispan(radius, fins.span)
    cn1 = single_fin_cn_alpha(fins.root_chord, fins.tip_chord, fins.span, fins.sweep_distance,
                              vehicle.reference_area, mach)
    k_w, k_b = panel_in_body_deflection(x), body_carryover_deflection(x)
    mac, _, x_le = trapezoidal_fin_mac(fins.root_chord, fins.tip_chord, fins.span,
                                       fins.sweep_distance)
    aspect = cp_aspect(fins)
    x_delta = fins.root_leading_edge + x_le + fin_cp_fraction(mach, aspect) * mac
    return ControlPower(fins.label, x, cn1, panel_in_body_alpha(x), body_carryover_alpha(x),
                        k_w, k_b, fin_body_interference(fins.span, radius),
                        2.0 * cn1 * (k_w + k_b), x_delta)


def _hinge(vehicle: Vehicle, surface: ControlSurface, power: ControlPower,
           state: FlightState, alpha: float) -> HingeMoment:
    fins = vehicle.fin_sets[surface.fin_index]
    mac, _, x_le = trapezoidal_fin_mac(fins.root_chord, fins.tip_chord, fins.span,
                                       fins.sweep_distance)
    aspect = cp_aspect(fins)
    low, here = fin_cp_fraction(0.0, aspect), fin_cp_fraction(state.mach, aspect)
    x_low, x_here = x_le + low * mac, x_le + here * mac
    arm_low, arm = x_low - surface.hinge_from_root_le, x_here - surface.hinge_from_root_le

    def panel_force(delta: float) -> float:
        return (state.dynamic_pressure * vehicle.reference_area * power.single_fin_cn_alpha
                * (power.panel_alpha * alpha + power.panel_deflection * delta))

    d = surface.max_deflection
    cases = []
    for name, x_arm in (("M 0 CP", arm_low), (f"M {state.mach:g} CP", arm)):
        for sign, label in ((1.0, "+δ_max"), (-1.0, "−δ_max")):
            cases.append((f"{name}, {label}", panel_force(sign * d) * x_arm))
    design = max(abs(m) for _, m in cases)
    return HingeMoment(mac, x_le, aspect, low, here, surface.hinge_from_root_le, arm_low, arm,
                       0.5 * (x_low + x_here), panel_force(d), tuple(cases), design)


def analyse_control(vehicle: Vehicle, surface: ControlSurface, condition: FlightCondition,
                    actuator: Actuator = Actuator(),
                    thrust_vector: ThrustVector | None = None) -> Solution[ControlAnalysis]:
    """Control power, trim over the burn, hinge moment, actuator check and TVC."""
    errors = _check(vehicle, surface, condition, thrust_vector)
    state = flight_state(condition)
    if state.value is None:
        errors += list(state.diagnostics)
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    aero = analyse_vehicle(vehicle, condition.mach)
    if aero.value is None:
        return Solution(None, Status.NO_SOLUTION, tuple(aero.diagnostics))
    a, s = aero.value, state.value
    fins = vehicle.fin_sets[surface.fin_index]
    power = control_power(vehicle, surface, condition.mach)
    x_delta = power.x_delta
    hinge = _hinge(vehicle, surface, power, s, condition.angle_of_attack)

    q_s = s.dynamic_pressure * a.reference_area
    d_max = surface.max_deflection
    notes: list[Diagnostic] = []
    frames = []
    near_cg = False
    linear_limited = False
    for f in a.frames:
        arm_d = f.x_cg - x_delta
        alpha_moment = a.cn_alpha * (f.x_cg - a.x_cp)
        fin_moment = q_s * power.cn_delta * d_max * arm_d
        tvc_moment = None
        if thrust_vector is not None:
            tvc_moment = f.thrust * math.sin(thrust_vector.max_deflection) * (
                thrust_vector.gimbal_x - f.x_cg)
        if abs(arm_d) < CG_CLEARANCE_CALIBERS * a.reference_diameter:
            near_cg = True
            frames.append(ControlFrame(f.time, f.thrust, f.mass, f.x_cg, None, None, None,
                                       "none", None, fin_moment, tvc_moment))
            continue
        ratio = -alpha_moment / (power.cn_delta * arm_d)
        by_deflection = math.inf if ratio == 0.0 else d_max / abs(ratio)
        by_linear = LINEAR_ANGLE_LIMIT / abs(1.0 + ratio) if ratio != -1.0 else math.inf
        alpha_t = min(by_deflection, by_linear, LINEAR_ANGLE_LIMIT)
        limited = "deflection" if alpha_t == by_deflection else "linear"
        linear_limited |= limited == "linear"
        delta_t = ratio * alpha_t
        n = q_s * (a.cn_alpha * alpha_t + power.cn_delta * delta_t) / (
            f.mass * STANDARD_GRAVITY)
        frames.append(ControlFrame(f.time, f.thrust, f.mass, f.x_cg, ratio, alpha_t, delta_t,
                                   limited, n, fin_moment, tvc_moment))

    if near_cg:
        notes.append(Diagnostic(
            "CONTROL_SURFACE_AT_CG", Severity.WARNING,
            f"{fins.label}: the control force acts within {CG_CLEARANCE_CALIBERS:g} caliber of "
            "the CG in part of the burn and gives no useful pitching moment there.",
            "fin_set"))
    if linear_limited:
        notes.append(Diagnostic(
            "TRIM_ABOVE_LINEAR", Severity.INFO,
            "In part of the burn the trim angle is set by the 10° linear limit of the panel "
            "(α + δ) or of the body, not by the deflection limit.", "trim"))
    if hinge.arm_low < 0.0 or hinge.arm < 0.0:
        notes.append(Diagnostic(
            "HINGE_OVERBALANCED", Severity.WARNING,
            f"{fins.label}: the panel CP is ahead of the hinge line at "
            f"{'M 0' if hinge.arm_low < 0.0 else f'M {condition.mach:g}'}; the load drives "
            "the panel away from zero and the actuator must hold it.", "hinge"))

    # Actuator check (C7). With part of the pitch inertia lacking, the known
    # part is smaller than the whole, so the frequency formed from it is an
    # upper bound (f ~ 1/sqrt(I)) and the bandwidth ratio a lower bound.
    liftoff = mass_properties(vehicle, 0.0)
    frequency = None
    inertia = liftoff.pitch_inertia if liftoff.pitch_inertia is not None \
        else liftoff.pitch_inertia_known
    bound = liftoff.pitch_inertia is None
    stiffness = q_s * a.cn_alpha * (a.x_cp - liftoff.x_cg)
    if stiffness > 0.0 and inertia > 0.0:
        frequency = math.sqrt(stiffness / inertia) / (2.0 * math.pi)
    margin = None if actuator.torque is None or hinge.design_moment == 0.0 else \
        actuator.torque / hinge.design_moment
    if margin is not None and margin < 1.0:
        notes.append(Diagnostic(
            "ACTUATOR_TORQUE_SHORT", Severity.WARNING,
            f"The stated actuator torque {actuator.torque:.4g} N·m is below the design hinge "
            f"moment {hinge.design_moment:.4g} N·m.", "actuator.torque"))
    check = ActuatorCheck(
        margin,
        None if actuator.rate is None or actuator.rate <= 0.0 else d_max / actuator.rate,
        frequency,
        None if actuator.bandwidth is None or frequency is None else
        actuator.bandwidth / frequency,
        bound and frequency is not None,
        liftoff.lacking_inertia)

    fore = any(fs.root_leading_edge < liftoff.x_cg for fs in vehicle.fin_sets)
    aft = any(fs.root_leading_edge > liftoff.x_cg for fs in vehicle.fin_sets)
    if fore and aft:
        notes.append(Diagnostic(
            "CANARD_TAIL_INTERFERENCE_UNRESOLVED", Severity.INFO,
            "A deflected canard sheds vortices that change the tail's lift. That interference "
            "is not modelled (Report 1307 line-vortex method, planned AER-4b).", "fin_sets"))

    result = ControlAnalysis(s, surface, power, hinge, tuple(frames), check, thrust_vector,
                             a.cn_alpha, a.x_cp, a.reference_area, a.reference_diameter)
    status = Status.OK_WITH_WARNINGS if any(n.severity is Severity.WARNING for n in notes) \
        else Status.OK
    return Solution(result, status, tuple(aero.diagnostics) + tuple(notes))


def vehicle_aft_end(vehicle: Vehicle) -> float:
    """The aft end of the body, the illustrative gimbal point of the examples."""
    return layout(vehicle)[-1].x_aft

