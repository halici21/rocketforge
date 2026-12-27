"""Compression, shear and bending along a vehicle's body in flight (HW-2).

The vehicle is a rigid body at a stated Mach number, altitude, angle of attack and time of the
burn. The air pushes sideways at each component's centre of pressure (Barrowman), and every mass
resists with its own acceleration, sideways and turning. The two sets are in balance, so the
bending moment is zero at both ends; that closure is the check of the whole calculation.

Along the axis, thrust pushes at the aft end and drag holds back. The drag is taken to act at the
nose, which gives every station more compression than it has.

Not covered: speeds of M 1 and above, a deflected engine or surface, gusts, bending modes,
separation and landing. Design record: ``docs/engineering/design/HW2_VEHICLE_HARDWARE.md``
section 2. Pure, Qt-free, SI; positions are aft from the nose tip.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .geometry import Vehicle, layout
from .mass import contributors, thrust_at
from .stability import aero_components

__all__ = ["BodyLoads", "MassColumn", "body_loads"]

#: Slices that stand for a mass spread along the body.
_SLICES = 60


@dataclass(frozen=True, slots=True)
class MassColumn:
    """A mass spread evenly between two stations, such as a tank's liquid."""

    label: str
    mass: float
    x_low: float
    x_high: float


@dataclass(frozen=True, slots=True)
class BodyLoads:
    x: np.ndarray                    # stations, m
    compression: np.ndarray          # N, positive presses the wall together
    shear: np.ndarray                # N
    moment: np.ndarray               # N m
    mass: float
    x_cg: float
    pitch_inertia: float
    normal_force: float              # N, the air's total side force
    side_acceleration: float         # m/s^2, of the centre of gravity
    turn_acceleration: float         # rad/s^2, nose up
    axial_acceleration: float        # m/s^2, what an accelerometer on the axis reads
    closure: float                   # moment left at the aft end over the largest moment

    def at(self, x: float) -> tuple[float, float, float]:
        """``(compression, shear, moment)`` at one station."""
        return tuple(float(np.interp(x, self.x, y))
                     for y in (self.compression, self.shear, self.moment))


def body_loads(vehicle: Vehicle, *, mach: float, dynamic_pressure: float, angle_of_attack: float,
               time: float, drag: float, columns: tuple[MassColumn, ...] | None = None) -> BodyLoads:
    """The loads at one instant. ``vehicle`` must be valid and ``mach`` below 1.

    ``columns`` replace the vehicle's own propellant, which it holds as one mass at one place. A
    mass with a stated pitch inertia is spread as the rod that has it, when that rod fits in the
    body; otherwise it is a point with a couple.
    """
    if not 0.0 <= mach < 1.0:
        raise ValueError("the side force relations hold below M 1")
    length = layout(vehicle)[-1].x_aft
    thrust = thrust_at(vehicle.motor, time) if vehicle.motor else 0.0

    places, masses, couples = [], [], []

    def spread(mass: float, low: float, high: float) -> None:
        step = (high - low) / _SLICES
        places.extend(low + (i + 0.5) * step for i in range(_SLICES))
        masses.extend([mass / _SLICES] * _SLICES)
        # what the slices themselves lack against the even rod
        couples.append((0.5 * (low + high), mass * step ** 2 / 12.0))

    for part in contributors(vehicle, time):
        if part.kind == "propellant" and columns is not None:
            continue
        half = math.sqrt(3.0 * (part.pitch_inertia or 0.0) / part.mass) if part.mass > 0.0 else 0.0
        if half > 0.0 and part.x_cg - half >= 0.0 and part.x_cg + half <= length:
            spread(part.mass, part.x_cg - half, part.x_cg + half)
        else:
            places.append(part.x_cg)
            masses.append(part.mass)
            if part.pitch_inertia:
                couples.append((part.x_cg, part.pitch_inertia))
    for column in columns or ():
        if column.mass > 0.0:
            spread(column.mass, column.x_low, column.x_high)

    xm, m = np.array(places), np.array(masses)
    total = float(m.sum())
    x_cg = float(m @ xm) / total
    own = np.array([[x, i] for x, i in couples]) if couples else np.zeros((0, 2))
    inertia = float(m @ (xm - x_cg) ** 2 + own[:, 1].sum())

    air = [(c.x_cp, dynamic_pressure * vehicle.reference_area * c.cn_alpha * angle_of_attack)
           for c in aero_components(vehicle, mach) if c.cn_alpha != 0.0]
    xa, fa = np.array([a[0] for a in air]), np.array([a[1] for a in air])
    side = float(fa.sum()) / total
    turn = float(fa @ (x_cg - xa)) / inertia                     # a force ahead of the CG lifts the nose

    xf = np.concatenate([xa, xm])
    ff = np.concatenate([fa, -m * (side + turn * (x_cg - xm))])
    stations = np.unique(np.concatenate([np.linspace(0.0, length, 401), xf]))
    ahead = stations[:, None] >= xf[None]
    shear = ahead @ ff
    moment = (ahead * (stations[:, None] - xf[None])) @ ff
    if len(own):
        moment = moment - (stations[:, None] >= own[None, :, 0]) @ (turn * own[:, 1])
    forward = (stations[:, None] >= xm[None]) @ m
    axial = (thrust - drag) / total
    largest = float(np.abs(moment).max())
    return BodyLoads(stations, drag + axial * forward, shear, moment, total, x_cg, inertia,
                     float(fa.sum()), side, turn, axial,
                     abs(float(moment[-1])) / largest if largest else 0.0)
