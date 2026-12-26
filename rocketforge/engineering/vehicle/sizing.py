"""A single-stage rocket sized from its payload and apogee (AER-7).

The designer states the mission, the propellant's exhaust velocity and
density, a structural coefficient, a liftoff thrust-to-weight ratio and the
body's proportions. One unknown is left, the propellant mass ``m_p``:

    m_s = eps m_p / (1 - eps)          m_0 = m_PL + m_s + m_p
    F_s = (T/W) m_0 g_site             t_b = m_p c / F
    L_M = 4 m_p / (rho phi pi d^2)     L   = f_N d + L_PL + L_M

``F_s`` is the thrust at the site and ``F`` the one at the stated exhaust
velocity ``c``; they differ only when a vacuum exhaust velocity is stated and
the site is not at 101 325 Pa. ``d`` is stated, or follows from a stated
``L/d``. The tail-fin span is the
smallest that gives the stated static margin at its worst instant, so the
fins grow and shrink with the body. Every trial vehicle is flown by the
point-mass ascent (:mod:`ascent`), and the smallest ``m_p`` whose apogee is
the target is kept.

No value here is a default or a correlation: the structural coefficient is
the designer's statement, never an estimate of the program's.

Design record: ``docs/engineering/design/AER7_VEHICLE_SIZING.md``.
Pure, Qt-free, SI. Angles in radians.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace

from rocketforge.core.numerics import brent
from rocketforge.core.result import Diagnostic, Severity, Solution, Status
from rocketforge.physics.aerodynamics import FinProfile, NoseShape
from rocketforge.physics.atmosphere import standard_atmosphere
from rocketforge.physics.flight import WGS84_SPHERICAL
from rocketforge.physics.flight.ascent import burnout_speed, vertical_apogee

from .ascent import Ascent, AscentStart, fly_point_mass
from .drag import DragInputs, drag_model
from .fin_design import ATMOSPHERE_MODEL
from .geometry import BodyTube, FinSet, MassItem, Motor, NoseCone, Vehicle, validate
from .mass import fin_set_mass, mass_properties
from .stability import aero_components

__all__ = [
    "DRAG_ESTIMATE",
    "DRAG_TABLE",
    "SEA_LEVEL_PRESSURE",
    "SPAN_RANGE",
    "MissionInputs",
    "PropulsionInputs",
    "BodyInputs",
    "FinInputs",
    "SizingInputs",
    "SpeedBudget",
    "VehicleSizing",
    "Trial",
    "ideal_propellant_mass",
    "build_trial",
    "fly_trial",
    "size_vehicle",
    "TRADE_VARIABLES",
    "TRADE_FACTORS",
    "TradePoint",
    "trade_variable",
]

DRAG_ESTIMATE = "estimate"
DRAG_TABLE = "table"
#: The pressure the stated exhaust velocity belongs to when a vacuum value is stated too, Pa.
SEA_LEVEL_PRESSURE = 101325.0
#: Fin spans searched, in body diameters.
SPAN_RANGE = (0.1, 3.0)
_SPAN_SCAN = 30
#: The upward search for the target apogee, as a factor on the propellant mass.
_GROWTH = 1.25
_MAX_PROPELLANT_RATIO = 1e4        # of the payload mass
_REFINEMENTS = 30


@dataclass(frozen=True, slots=True)
class MissionInputs:
    payload_mass: float              # kg
    payload_length: float            # m, a bay of the body's diameter behind the nose
    target_apogee: float             # m above the site
    site_altitude: float             # m
    rail_length: float               # m
    rail_elevation: float            # rad


@dataclass(frozen=True, slots=True)
class PropulsionInputs:
    exhaust_velocity: float          # m/s, effective; at sea level when a vacuum value is stated
    propellant_density: float        # kg/m^3, of the propellant itself (bulk, for two liquids)
    fill_fraction: float             # propellant volume over the propulsion section's volume
    thrust_to_weight: float          # at liftoff, at the site
    structural_coefficient: float    # m_s / (m_s + m_p)
    vacuum_exhaust_velocity: float | None = None


@dataclass(frozen=True, slots=True)
class BodyInputs:
    nose_shape: NoseShape
    nose_fineness: float             # nose length over diameter
    structure_cg: float              # of the structure without fins, as a fraction of the length
    fineness: float | None = None    # body length over diameter; this or the diameter
    diameter: float | None = None    # m
    nose_parameter: float = 0.0


@dataclass(frozen=True, slots=True)
class FinInputs:
    """Tail fins in body diameters; the root trailing edge is at the base."""

    count: int
    root_chord: float
    tip_chord: float
    sweep: float
    thickness: float
    density: float                   # kg/m^3
    margin: float                    # calibers, at the worst instant of the burn


@dataclass(frozen=True, slots=True)
class SizingInputs:
    mission: MissionInputs
    propulsion: PropulsionInputs
    body: BodyInputs
    fins: FinInputs
    drag_source: str
    roughness: float | None = None                 # m, estimate only
    fin_profile: FinProfile | None = None          # estimate only
    drag_table: tuple[tuple[float, float], ...] = ()   # (Mach, C_D), from M = 0


@dataclass(frozen=True, slots=True)
class Trial:
    """One vehicle for one propellant mass, not yet flown."""

    propellant_mass: float
    structure_mass: float
    liftoff_mass: float
    thrust: float                    # N, at the stated exhaust velocity
    site_thrust: float               # N, at the site's air pressure: T/W is stated for this one
    mass_flow: float
    burn_time: float
    exit_area: float | None          # m^2, when a vacuum exhaust velocity is stated
    diameter: float
    length: float
    nose_length: float
    propulsion_length: float
    span: float
    margin: float
    vehicle: Vehicle

    @property
    def dry_mass(self) -> float:
        return self.liftoff_mass - self.propellant_mass

    @property
    def mass_ratio(self) -> float:
        return self.liftoff_mass / self.dry_mass


@dataclass(frozen=True, slots=True)
class SpeedBudget:
    """Where the ideal speed went, up to burnout (m/s)."""

    ideal: float                     # the integral of T/m
    gravity: float                   # the integral of g sin(gamma), less the rail's share at rest
    drag: float
    burnout_speed: float


@dataclass(frozen=True, slots=True)
class VehicleSizing:
    inputs: SizingInputs
    trial: Trial
    ascent: Ascent
    budget: SpeedBudget
    ideal_apogee: float              # of this vehicle straight up with no drag
    ideal_propellant: float | None   # that a drag-free vertical flight to the target needs
    history: tuple[tuple[Trial, float | None], ...]   # every vehicle flown, in order, with its
    #                                                   apogee (None: it left the drag source)


class _Refused(Exception):
    def __init__(self, code: str, message: str, field: str):
        super().__init__(message)
        self.diagnostic = Diagnostic(code, Severity.ERROR, message, field)


def _number(value, low: float = 0.0, high: float = math.inf, closed_low: bool = False,
            closed_high: bool = False) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return False
    return ((value >= low if closed_low else value > low)
            and (value <= high if closed_high else value < high))


def _check(inputs: SizingInputs) -> list[Diagnostic]:
    m, p, b, f = inputs.mission, inputs.propulsion, inputs.body, inputs.fins
    rules = [
        ("payload_mass", _number(m.payload_mass), "a payload mass above zero"),
        ("payload_length", _number(m.payload_length, closed_low=True),
         "a payload bay length of zero or more"),
        ("target_apogee", _number(m.target_apogee), "a target apogee above zero"),
        ("site_altitude", _number(m.site_altitude, -5000.0, 50000.0, True, True),
         "a site altitude between -5 km and 50 km"),
        ("rail_length", _number(m.rail_length), "a rail length above zero"),
        ("rail_elevation", _number(m.rail_elevation, 0.0, math.pi / 2, closed_high=True),
         "a rail elevation above 0° and at most 90°"),
        ("exhaust_velocity", _number(p.exhaust_velocity), "an exhaust velocity above zero"),
        ("propellant_density", _number(p.propellant_density), "a propellant density above zero"),
        ("fill_fraction", _number(p.fill_fraction, 0.0, 1.0, closed_high=True),
         "a fill fraction above 0 and at most 1"),
        ("thrust_to_weight", _number(p.thrust_to_weight, 1.0),
         "a liftoff thrust-to-weight ratio above 1"),
        ("structural_coefficient", _number(p.structural_coefficient, 0.0, 1.0),
         "a structural coefficient between 0 and 1"),
        ("nose_fineness", _number(b.nose_fineness), "a nose fineness above zero"),
        ("structure_cg", _number(b.structure_cg, 0.0, 1.0),
         "a structure CG between 0 and 1 of the length"),
        ("fin_count", isinstance(f.count, int) and 3 <= f.count <= 8, "3 to 8 fins"),
        ("fin_root", _number(f.root_chord), "a fin root chord above zero"),
        ("fin_tip", _number(f.tip_chord, closed_low=True), "a fin tip chord of zero or more"),
        ("fin_sweep", _number(f.sweep, closed_low=True), "a fin sweep distance of zero or more"),
        ("fin_thickness", _number(f.thickness), "a fin thickness above zero"),
        ("fin_density", _number(f.density), "a fin material density above zero"),
        ("margin", _number(f.margin), "a target static margin above zero"),
    ]
    if p.vacuum_exhaust_velocity is not None:
        rules.append(("vacuum_exhaust_velocity",
                      _number(p.exhaust_velocity)
                      and _number(p.vacuum_exhaust_velocity, p.exhaust_velocity, closed_low=True),
                      "a vacuum exhaust velocity not below the sea-level one"))
    errors = [Diagnostic("SIZING_INPUT_INVALID", Severity.ERROR, f"State {text}.", key)
              for key, ok, text in rules if not ok]

    def error(code: str, message: str, key: str) -> None:
        errors.append(Diagnostic(code, Severity.ERROR, message, key))

    if (b.fineness is None) == (b.diameter is None):
        error("SIZING_INPUT_INVALID", "State the body fineness L/d or the diameter, one of them.",
              "fineness")
    elif b.diameter is not None and not _number(b.diameter):
        error("SIZING_INPUT_INVALID", "State a body diameter above zero.", "diameter")
    elif b.fineness is not None and not (
            _number(b.fineness) and _number(b.nose_fineness) and _number(f.root_chord)
            and b.fineness > b.nose_fineness + f.root_chord):
        error("SIZING_INPUT_INVALID",
              "State a body fineness L/d above the nose fineness plus the fin root chord in "
              "diameters: the fins stand on the tube behind the nose.", "fineness")
    if inputs.drag_source == DRAG_TABLE:
        rows = inputs.drag_table
        if not (len(rows) >= 2 and rows[0][0] == 0.0
                and all(_number(m_, 0.0, closed_low=True) and _number(cd) for m_, cd in rows)
                and all(b_[0] > a_[0] for a_, b_ in zip(rows, rows[1:]))):
            error("DRAG_TABLE_INVALID",
                  "State at least two rows (M, C_D) starting at M = 0, with Mach strictly "
                  "increasing and C_D above zero.", "drag_table")
    elif inputs.drag_source == DRAG_ESTIMATE:
        if not _number(inputs.roughness):
            error("SIZING_INPUT_INVALID", "State a surface roughness above zero.", "roughness")
        if not isinstance(inputs.fin_profile, FinProfile):
            error("SIZING_INPUT_INVALID", "State the fin profile: square, rounded or airfoil.",
                  "fin_profile")
    else:
        error("SIZING_INPUT_INVALID", "State a drag source: estimate or table.", "drag_source")
    return errors


def _site_gravity(inputs: SizingInputs) -> float:
    return WGS84_SPHERICAL.acceleration(inputs.mission.site_altitude)


def _masses(inputs: SizingInputs, propellant: float) -> tuple[float, float]:
    """(structure mass, liftoff mass)."""
    eps = inputs.propulsion.structural_coefficient
    structure = eps * propellant / (1.0 - eps)
    return structure, inputs.mission.payload_mass + structure + propellant


def _site_exhaust_velocity(inputs: SizingInputs) -> float:
    """The effective exhaust velocity at the site's air pressure.

    ``c + (1 - p_site / p_ref) (c_vac - c)``: the pressure term the flight adds
    (AER-6a F9), per unit of mass flow.
    """
    p = inputs.propulsion
    if p.vacuum_exhaust_velocity is None:
        return p.exhaust_velocity
    air = standard_atmosphere(ATMOSPHERE_MODEL, inputs.mission.site_altitude).value
    return p.exhaust_velocity + (1.0 - air.pressure / SEA_LEVEL_PRESSURE) * (
        p.vacuum_exhaust_velocity - p.exhaust_velocity)


def _ideal_apogee(inputs: SizingInputs, propellant: float) -> float:
    _, liftoff = _masses(inputs, propellant)
    g = _site_gravity(inputs)
    c = _site_exhaust_velocity(inputs)
    burn = propellant * c / (inputs.propulsion.thrust_to_weight * liftoff * g)
    return vertical_apogee(c, liftoff / (liftoff - propellant), burn, g)


def ideal_propellant_mass(inputs: SizingInputs) -> float | None:
    """The propellant a drag-free vertical flight to the target needs, or None.

    None when no propellant mass is enough: the mass ratio cannot pass
    ``1/eps``, so a single stage has a highest drag-free apogee.
    """
    payload = inputs.mission.payload_mass
    lo, hi = math.log(1e-6 * payload), math.log(_MAX_PROPELLANT_RATIO * payload)

    def residual(u: float) -> float:
        return _ideal_apogee(inputs, math.exp(u)) - inputs.mission.target_apogee

    if residual(hi) < 0.0:
        return None
    if residual(lo) > 0.0:
        return None
    u, _ = brent(residual, lo, hi, xtol=1e-12, rtol=1e-12, max_iter=200)
    return math.exp(u)


def _diameter(inputs: SizingInputs, propellant: float) -> float:
    b, p, m = inputs.body, inputs.propulsion, inputs.mission
    if b.diameter is not None:
        return b.diameter
    # (L/d - f_N) d^3 - L_PL d^2 - 4 m_p / (rho phi pi) = 0 has one positive root.
    room = b.fineness - b.nose_fineness
    volume = 4.0 * propellant / (p.propellant_density * p.fill_fraction * math.pi)
    high = m.payload_length / room + (volume / room) ** (1.0 / 3.0)
    d, _ = brent(lambda x: room * x ** 3 - m.payload_length * x * x - volume,
                 m.payload_length / room, high * (1.0 + 1e-9), xtol=1e-12 * high, rtol=1e-13,
                 max_iter=200)
    return d


def _rod(mass: float, length: float) -> float:
    return mass * length * length / 12.0


def _ends_margin(vehicle: Vehicle, components) -> float:
    """The lowest margin over the burn, in calibers.

    The propellant's CG stays in place (AER-1), so the vehicle's CG moves one
    way only and the lowest margin is at liftoff or at burnout.
    """
    total = sum(c.cn_alpha for c in components)
    x_cp = sum(c.cn_alpha * c.x_cp for c in components) / total
    end = vehicle.motor.thrust_curve[-1][0]
    x_cg = max(mass_properties(vehicle, 0.0).x_cg, mass_properties(vehicle, end).x_cg)
    return (x_cp - x_cg) / vehicle.reference_diameter


def build_trial(inputs: SizingInputs, propellant: float) -> Trial:
    """The vehicle for one propellant mass, its fin span sized for the margin."""
    m, p, b, f = inputs.mission, inputs.propulsion, inputs.body, inputs.fins
    structure, liftoff = _masses(inputs, propellant)
    site_thrust = p.thrust_to_weight * liftoff * _site_gravity(inputs)
    flow = site_thrust / _site_exhaust_velocity(inputs)
    thrust = flow * p.exhaust_velocity
    burn = propellant / flow
    exit_area = None
    if p.vacuum_exhaust_velocity is not None:
        exit_area = flow * (p.vacuum_exhaust_velocity - p.exhaust_velocity) / SEA_LEVEL_PRESSURE
    d = _diameter(inputs, propellant)
    nose = b.nose_fineness * d
    section = 4.0 * propellant / (p.propellant_density * p.fill_fraction * math.pi * d * d)
    tube = m.payload_length + section
    length = nose + tube
    root = f.root_chord * d
    if root > tube:
        raise _Refused("FIN_ROOT_TOO_LONG",
                       f"The fin root ({root:.3g} m) is longer than the tube behind the nose "
                       f"({tube:.3g} m). State a shorter root or a smaller diameter.", "fin_root")
    motor = Motor("Sized motor", ((0.0, thrust), (burn, thrust)), propellant,
                  length - section / 2.0, _rod(propellant, section))

    def vehicle(span: float) -> Vehicle:
        fins = FinSet("Tail fins", f.count, root, f.tip_chord * d, span, f.sweep * d,
                      length - root, f.thickness * d, f.density)
        fin_mass = fin_set_mass(fins, d / 2.0).mass
        rest = structure - fin_mass
        if rest <= 0.0:
            raise _Refused("FINS_OVER_STRUCTURE",
                           f"The fins alone ({fin_mass:.3g} kg) weigh as much as the whole "
                           f"structure the coefficient allows ({structure:.3g} kg).",
                           "structural_coefficient")
        items = [MassItem("Payload", m.payload_mass, nose + m.payload_length / 2.0,
                          _rod(m.payload_mass, m.payload_length)),
                 MassItem("Structure without fins", rest, b.structure_cg * length,
                          _rod(rest, length))]
        return Vehicle("Sized rocket", NoseCone(b.nose_shape, nose, d, b.nose_parameter),
                       (BodyTube(tube, d, "Body tube"),), (fins,), tuple(items), motor,
                       ("Sized on the Vehicle Sizing page from stated inputs; it describes no "
                        "real rocket.",))

    def residual(span: float) -> float:
        v = vehicle(span)
        return _ends_margin(v, aero_components(v, 0.0)) - f.margin

    low, high = SPAN_RANGE[0] * d, SPAN_RANGE[1] * d
    errors = validate(vehicle(low))
    if errors:
        raise _Refused(errors[0].code, errors[0].message, errors[0].field)
    span = _first_crossing(residual, low, high, f.margin, d)
    sized = vehicle(span)
    return Trial(propellant, structure, liftoff, thrust, site_thrust, flow, burn, exit_area, d,
                 length, nose, section, span, residual(span) + f.margin, sized)


def _first_crossing(residual: Callable[[float], float], low: float, high: float,
                    margin: float, d: float) -> float:
    """The smallest span that reaches the margin (AER-3 F6: not monotonic in span)."""
    before_x, before = low, residual(low)
    if before >= 0.0:
        return low
    best = (before, low)
    for i in range(1, _SPAN_SCAN):
        x = low + (high - low) * i / (_SPAN_SCAN - 1)
        try:
            value = residual(x)
        except _Refused:
            # The fins have outgrown the structure's mass before the margin was met.
            if best[1] == low:
                raise
            break
        if value >= 0.0:
            span, _ = brent(residual, before_x, x, xtol=1e-9 * d, rtol=1e-12, max_iter=100)
            return span
        best = max(best, (value, x))
        before_x, before = x, value
    raise _Refused("MARGIN_NOT_REACHED",
                   f"No fin span up to {best[1] / d:.2g} diameters gives a margin of {margin:g} "
                   f"cal; the highest is {best[0] + margin:.3g} cal. Move the structure's CG "
                   "forward, lengthen the body or lower the margin.", "margin")


def _drag_law(inputs: SizingInputs, vehicle: Vehicle, length: float, exit_area: float | None):
    if inputs.drag_source == DRAG_TABLE:
        rows = inputs.drag_table

        def table(mach: float, _re: float, _on: bool) -> float | None:
            for (m0, c0), (m1, c1) in zip(rows, rows[1:]):
                if mach <= m1:
                    return c0 + (c1 - c0) * (mach - m0) / (m1 - m0)
            return None

        return table
    exit_diameter = None if not exit_area else math.sqrt(4.0 * exit_area / math.pi)
    made = drag_model(vehicle, DragInputs(inputs.roughness, inputs.fin_profile, exit_diameter))
    if made.value is None:
        first = made.diagnostics[0]
        raise _Refused(first.code, first.message, first.field)
    model = made.value

    def estimate(mach: float, re_per_metre: float, thrusting: bool) -> float | None:
        found = model.coefficient(mach, re_per_metre * length, thrusting)
        return None if found is None else found.total

    return estimate


def fly_trial(inputs: SizingInputs, trial: Trial) -> Ascent:
    m = inputs.mission
    law = _drag_law(inputs, trial.vehicle, trial.length, trial.exit_area)
    term = None if trial.exit_area is None else (SEA_LEVEL_PRESSURE, trial.exit_area)
    return fly_point_mass(trial.dry_mass, trial.vehicle.motor, trial.vehicle.reference_area, law,
                          AscentStart(m.site_altitude, m.rail_elevation, m.rail_length),
                          term)


def _budget(inputs: SizingInputs, ascent: Ascent) -> SpeedBudget:
    """Trapezoids over the burn's samples."""
    ideal = gravity = drag = 0.0
    end = ascent.burnout.time
    samples = [s for s in ascent.samples if s.time <= end]
    for a, b in zip(samples, samples[1:]):
        h = b.time - a.time
        if h <= 0.0:
            continue
        ideal += h * (a.thrust / a.mass + b.thrust / b.mass) / 2.0
        drag += h * (a.drag / a.mass + b.drag / b.mass) / 2.0
        ga, gb = (WGS84_SPHERICAL.acceleration(inputs.mission.site_altitude + s.altitude)
                  * math.sin(s.flight_path) for s in (a, b))
        gravity += h * (ga + gb) / 2.0
    return SpeedBudget(ideal, gravity, drag, ascent.burnout.speed)


def size_vehicle(inputs: SizingInputs) -> Solution[VehicleSizing]:
    """The smallest single-stage vehicle that carries the payload to the target."""
    errors = _check(inputs)
    if errors:
        return Solution(None, Status.NO_SOLUTION, tuple(errors))
    target = inputs.mission.target_apogee
    flown: dict[float, tuple[Trial, Ascent]] = {}

    def fly(propellant: float) -> tuple[Trial, Ascent]:
        if propellant not in flown:
            trial = build_trial(inputs, propellant)
            flown[propellant] = (trial, fly_trial(inputs, trial))
        return flown[propellant]

    ideal = ideal_propellant_mass(inputs)
    try:
        answer = _search(inputs, fly, ideal)
    except _Refused as refused:
        return Solution(None, Status.NO_SOLUTION, (refused.diagnostic,))
    trial, ascent = fly(answer)
    sizing = VehicleSizing(
        inputs, trial, ascent, _budget(inputs, ascent), _ideal_apogee(inputs, answer), ideal,
        tuple((t, a.apogee) for t, a in flown.values()))
    notes = _notes(inputs, sizing)
    converged = abs(ascent.apogee - target) <= 1e-6 * target
    if not converged:
        notes.append(Diagnostic("SIZING_NOT_CONVERGED", Severity.WARNING,
                                f"The search ended {ascent.apogee - target:+.3g} m from the "
                                "target.", "target_apogee"))
    warned = any(n.severity is Severity.WARNING for n in notes)
    return Solution(sizing, Status.OK_WITH_WARNINGS if warned else Status.OK, tuple(notes))


#: A rocket that cannot be built at one propellant mass may be buildable at a larger one:
#: a longer body gives its fins a longer arm.
_SHAPE_REFUSALS = ("MARGIN_NOT_REACHED", "FINS_OVER_STRUCTURE", "FIN_ROOT_TOO_LONG")


def _search(inputs: SizingInputs, fly, ideal: float | None) -> float:
    """The smallest propellant mass whose rocket can be built and whose apogee is the target."""
    payload, target = inputs.mission.payload_mass, inputs.mission.target_apogee
    refusals: list[_Refused] = []

    def height(propellant: float) -> float | None:
        """The apogee; None when the flight leaves the drag source; -inf when no rocket."""
        try:
            return fly(propellant)[1].apogee
        except _Refused as refused:
            if refused.diagnostic.code not in _SHAPE_REFUSALS:
                raise
            refusals.append(refused)
            return -math.inf

    low = (ideal if ideal is not None else payload) / 2.0
    reached = height(low)
    while reached is None or reached >= target:
        # Start below the target, so that the first crossing found is the smallest.
        if low < 1e-6 * payload:
            raise _Refused("TARGET_NOT_REACHED",
                           "Even a negligible propellant mass flies past the target or leaves "
                           "the drag source.", "target_apogee")
        low /= 2.0
        reached = height(low)
    high, best = low, reached
    while True:
        high *= _GROWTH
        if high > _MAX_PROPELLANT_RATIO * payload:
            if reached == -math.inf:
                raise refusals[0]        # the smallest one: the nearest to a real design
            eps = inputs.propulsion.structural_coefficient
            raise _Refused(
                "TARGET_NOT_REACHED",
                f"One stage does not reach {target:g} m: with a structural coefficient of "
                f"{eps:g} the mass ratio cannot pass {1.0 / eps:.3g}, and the highest apogee "
                f"found is {best:.4g} m. State a higher exhaust velocity, a lower structural "
                "coefficient or a lower target.", "target_apogee")
        top = height(high)
        if reached == -math.inf and (top is None or top >= target):
            low, reached = _first_buildable(height, low, high, target, refusals)
        if top is None:
            high, top = _back_to_resolved(fly, low, high, target, reached)
        if top >= target:
            break
        low, reached, best = high, top, max(best, top)
    found, _ = brent(lambda x: height(x) - target, low, high, xtol=1e-10 * high, rtol=1e-12,
                     max_iter=60)
    return found


def _first_buildable(height, low: float, high: float, target: float,
                     refusals: list[_Refused]) -> tuple[float, float]:
    """A rocket between an unbuildable one and one past the target that falls short of it."""
    for _ in range(_REFINEMENTS):
        mid = (low + high) / 2.0
        found = height(mid)
        if found == -math.inf:
            low = mid
        elif found is None or found >= target:
            high = mid
        else:
            return mid, found
    # The smallest rocket that can be built already flies past the target.
    raise refusals[-1]


def _back_to_resolved(fly, low: float, high: float, target: float, reached: float):
    """The flight at ``high`` left the drag source: is the target met before that?"""
    mach = None
    for _ in range(_REFINEMENTS):
        mid = (low + high) / 2.0
        ascent = fly(mid)[1]
        if ascent.apogee is None:
            high, mach = mid, ascent.stop_mach
        elif ascent.apogee >= target:
            return mid, ascent.apogee
        else:
            low, reached = mid, ascent.apogee
    raise _Refused(
        "DRAG_SOURCE_ENDS",
        f"The flight to {target:g} m passes Mach {mach:.3g}, where the drag source has no value. "
        f"The highest apogee it covers is {reached:.4g} m. State a drag table that reaches a "
        "higher Mach number, or another nose shape for the estimate.", "drag_source")


def _notes(inputs: SizingInputs, sizing: VehicleSizing) -> list[Diagnostic]:
    notes = []

    def add(code: str, severity: Severity, message: str, field: str) -> None:
        notes.append(Diagnostic(code, severity, message, field))

    ascent = sizing.ascent
    if ascent.max_mach >= 0.8:
        add("MARGIN_IS_SUBSONIC", Severity.WARNING,
            f"The flight reaches Mach {ascent.max_mach:.2f}. The fins were sized on the subsonic "
            "centre of pressure at Mach 0, which moves near and above Mach 1; the margin there "
            "is not known.", "margin")
    if ascent.vacuum_from is not None:
        add("DRAG_OFF_ABOVE_86_KM", Severity.INFO,
            "Drag is taken as zero above 86 km: the U.S. Standard Atmosphere 1976 gives no speed "
            "of sound there, so no Mach number.", "target_apogee")
    if sizing.trial.exit_area is None:
        add("THRUST_AT_ONE_PRESSURE", Severity.INFO,
            "One exhaust velocity is used at every altitude. State the vacuum value as well to "
            "let the thrust rise as the air thins.", "vacuum_exhaust_velocity")
    if sizing.trial.span <= SPAN_RANGE[0] * sizing.trial.diameter * (1.0 + 1e-9):
        add("SPAN_AT_LOWER_LIMIT", Severity.INFO,
            f"The smallest span searched already gives {sizing.trial.margin:.3g} cal.", "margin")
    return notes


# -- one stated value varied -------------------------------------------------

#: What the trade can vary: key -> the part of the inputs that holds it.
TRADE_VARIABLES = {"thrust_to_weight": "propulsion", "structural_coefficient": "propulsion",
                   "exhaust_velocity": "propulsion", "fineness": "body", "diameter": "body"}
#: The stated value is multiplied by each of these; 1 is the design itself.
TRADE_FACTORS = (0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6)


@dataclass(frozen=True, slots=True)
class TradePoint:
    value: float
    liftoff_mass: float | None       # None: no vehicle of this kind reaches the target
    reason: str                      # the refusal's code, or ""


def trade_variable(inputs: SizingInputs, key: str) -> Iterator[TradePoint]:
    """The vehicle sized again for each multiple of one stated value, one per step.

    The other statements stay as they are. A vacuum exhaust velocity moves
    with the sea-level one, so that both describe the same change. A
    structural coefficient stops below 1.
    """
    part = getattr(inputs, TRADE_VARIABLES[key])
    stated = getattr(part, key)
    if stated is None:
        raise ValueError(f"{key} is not stated")
    for factor in TRADE_FACTORS:
        if key == "structural_coefficient" and stated * factor >= 1.0:
            return
        changes = {key: stated * factor}
        if key == "exhaust_velocity" and part.vacuum_exhaust_velocity is not None:
            changes["vacuum_exhaust_velocity"] = part.vacuum_exhaust_velocity * factor
        varied = replace(inputs, **{TRADE_VARIABLES[key]: replace(part, **changes)})
        solution = size_vehicle(varied)
        if solution.value is None:
            yield TradePoint(stated * factor, None, solution.diagnostics[0].code)
        else:
            yield TradePoint(stated * factor, solution.value.trial.liftoff_mass, "")
