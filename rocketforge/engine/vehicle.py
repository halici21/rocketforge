"""Vehicle definitions as records (AER-1), and two illustrative example vehicles.

A definition round-trips through versioned JSON
(``schema: rocketforge.vehicle-definition``). The two examples are the
project's own illustrative numbers -- a 54 mm hobby rocket and a 0.4 m
sounding rocket with canards -- chosen to show the two regimes on the
Vehicle Stability page. They describe no real vehicle and are labelled so.

Pure, Qt-free, SI.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from typing import Any

from rocketforge.engineering.vehicle import (
    AeroTableRow,
    BodyInputs,
    BodyTube,
    FinInputs,
    FinSet,
    FlightInputs,
    MassItem,
    MissionInputs,
    Motor,
    NoseCone,
    PropulsionInputs,
    SizingInputs,
    Transition,
    Vehicle,
)
from rocketforge.physics.aerodynamics import FinProfile, NoseShape

__all__ = [
    "VEHICLE_SCHEMA",
    "VEHICLE_SCHEMA_VERSION",
    "VehicleFormatError",
    "vehicle_to_dict",
    "vehicle_from_dict",
    "vehicle_fingerprint",
    "EXAMPLE_ACTUATORS",
    "EXAMPLE_AUTOPILOT",
    "EXAMPLE_VEHICLES",
    "EXAMPLE_CONTROL",
    "EXAMPLE_FLIGHT_CONDITIONS",
    "EXAMPLE_PITCH",
    "EXAMPLE_FLIGHT",
    "EXAMPLE_SIZING",
    "EXAMPLE_THREE_AXIS",
    "example_flight_inputs",
    "small_example",
    "large_example",
]

VEHICLE_SCHEMA = "rocketforge.vehicle-definition"
VEHICLE_SCHEMA_VERSION = 1


class VehicleFormatError(ValueError):
    """A record that is not a vehicle definition this build reads."""


def _fins(f: FinSet) -> dict[str, Any]:
    return {"label": f.label, "count": f.count, "root_chord_m": f.root_chord,
            "tip_chord_m": f.tip_chord, "span_m": f.span, "sweep_distance_m": f.sweep_distance,
            "root_leading_edge_m": f.root_leading_edge, "thickness_m": f.thickness,
            "material_density_kg_m3": f.material_density,
            "shear_modulus_pa": f.shear_modulus}


def vehicle_to_dict(v: Vehicle) -> dict[str, Any]:
    sections = []
    for s in v.sections:
        if isinstance(s, BodyTube):
            sections.append({"kind": "tube", "label": s.label, "length_m": s.length,
                             "diameter_m": s.diameter})
        else:
            sections.append({"kind": "transition", "label": s.label, "length_m": s.length,
                             "diameter_fore_m": s.diameter_fore,
                             "diameter_aft_m": s.diameter_aft})
    motor = None
    if v.motor is not None:
        m = v.motor
        motor = {"label": m.label, "thrust_curve_s_N": [list(p) for p in m.thrust_curve],
                 "propellant_mass_kg": m.propellant_mass, "propellant_x_cg_m": m.propellant_x_cg,
                 "propellant_pitch_inertia_kg_m2": m.propellant_pitch_inertia}
    return {
        "schema": VEHICLE_SCHEMA, "schema_version": VEHICLE_SCHEMA_VERSION, "name": v.name,
        "nose": {"shape": v.nose.shape.value, "length_m": v.nose.length,
                 "diameter_m": v.nose.diameter, "parameter": v.nose.parameter},
        "sections": sections,
        "fin_sets": [_fins(f) for f in v.fin_sets],
        "mass_items": [{"label": i.label, "mass_kg": i.mass, "x_cg_m": i.x_cg,
                        "pitch_inertia_kg_m2": i.pitch_inertia} for i in v.mass_items],
        "motor": motor,
        "notes": list(v.notes),
    }


def vehicle_from_dict(payload: Mapping[str, Any]) -> Vehicle:
    if payload.get("schema") != VEHICLE_SCHEMA:
        raise VehicleFormatError("not a vehicle definition record")
    if payload.get("schema_version") != VEHICLE_SCHEMA_VERSION:
        raise VehicleFormatError(f"unsupported vehicle schema version {payload.get('schema_version')!r}")
    try:
        nose = payload["nose"]
        sections: list[BodyTube | Transition] = []
        for s in payload["sections"]:
            if s["kind"] == "tube":
                sections.append(BodyTube(float(s["length_m"]), float(s["diameter_m"]),
                                         str(s.get("label", "Body tube"))))
            elif s["kind"] == "transition":
                sections.append(Transition(float(s["length_m"]), float(s["diameter_fore_m"]),
                                           float(s["diameter_aft_m"]),
                                           str(s.get("label", "Transition"))))
            else:
                raise VehicleFormatError(f"unknown section kind {s['kind']!r}")

        def opt(value):
            return None if value is None else float(value)

        fin_sets = tuple(FinSet(str(f["label"]), int(f["count"]), float(f["root_chord_m"]),
                                float(f["tip_chord_m"]), float(f["span_m"]),
                                float(f["sweep_distance_m"]), float(f["root_leading_edge_m"]),
                                opt(f.get("thickness_m")), opt(f.get("material_density_kg_m3")),
                                opt(f.get("shear_modulus_pa")))
                         for f in payload["fin_sets"])
        items = tuple(MassItem(str(i["label"]), float(i["mass_kg"]), float(i["x_cg_m"]),
                               opt(i.get("pitch_inertia_kg_m2"))) for i in payload["mass_items"])
        motor = None
        if payload.get("motor") is not None:
            m = payload["motor"]
            motor = Motor(str(m["label"]),
                          tuple((float(t), float(f)) for t, f in m["thrust_curve_s_N"]),
                          float(m["propellant_mass_kg"]), float(m["propellant_x_cg_m"]),
                          opt(m.get("propellant_pitch_inertia_kg_m2")))
        return Vehicle(str(payload["name"]),
                       NoseCone(NoseShape(nose["shape"]), float(nose["length_m"]),
                                float(nose["diameter_m"]), float(nose.get("parameter", 0.0))),
                       tuple(sections), fin_sets, items, motor,
                       tuple(str(n) for n in payload.get("notes", ())))
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, VehicleFormatError):
            raise
        raise VehicleFormatError(f"malformed vehicle definition: {exc}") from exc


def vehicle_fingerprint(v: Vehicle) -> str:
    canonical = json.dumps(vehicle_to_dict(v), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


ILLUSTRATIVE = ("Illustrative vehicle in RocketForge's own numbers; it describes no real "
                "rocket and no tested motor.")


#: Illustrative shear moduli for the example fins, Pa. Stated here as example
#: numbers, not a material database: a glass-epoxy laminate's in-plane shear
#: modulus depends on lay-up, and the aluminium value is the usual handbook
#: order for a wrought alloy. A designer states the value for their own fin.
ILLUSTRATIVE_GLASS_EPOXY_G = 4.0e9
ILLUSTRATIVE_ALUMINIUM_G = 26.0e9


def _rod(mass: float, length: float) -> float:
    """``m L^2 / 12``: a slender rod's own pitch inertia (illustrative estimates only)."""
    return mass * length * length / 12.0


def small_example() -> Vehicle:
    """A 54 mm hobby rocket with four fins and a short solid motor."""
    d = 0.054
    return Vehicle(
        name="Small rocket (54 mm, illustrative)",
        nose=NoseCone(NoseShape.TANGENT_OGIVE, 0.22, d),
        sections=(BodyTube(0.80, d, "Body tube"),),
        fin_sets=(FinSet("Tail fins", 4, 0.12, 0.05, 0.07, 0.06, 0.90, 0.003, 1850.0,
                          ILLUSTRATIVE_GLASS_EPOXY_G),),
        mass_items=(
            MassItem("Nose cone", 0.10, 0.14, _rod(0.10, 0.22)),
            MassItem("Avionics bay", 0.12, 0.36, _rod(0.12, 0.10)),
            MassItem("Recovery", 0.15, 0.48, _rod(0.15, 0.15)),
            MassItem("Body tube", 0.30, 0.62, _rod(0.30, 0.80)),
            MassItem("Motor case", 0.28, 0.86, _rod(0.28, 0.30)),
        ),
        motor=Motor("Illustrative solid motor",
                    ((0.0, 0.0), (0.05, 360.0), (0.25, 300.0), (1.30, 240.0), (1.50, 0.0)),
                    0.42, 0.86, _rod(0.42, 0.28)),
        notes=(ILLUSTRATIVE,),
    )


def large_example() -> Vehicle:
    """A 0.4 m sounding rocket with tail fins, canards and a boattail."""
    d = 0.40
    return Vehicle(
        name="Large sounding rocket (0.4 m, illustrative)",
        nose=NoseCone(NoseShape.HAACK, 1.60, d, 0.0),
        sections=(BodyTube(6.40, d, "Main body"),
                  Transition(0.40, d, 0.34, "Boattail")),
        fin_sets=(FinSet("Canards", 4, 0.26, 0.12, 0.16, 0.12, 2.10, 0.010, 2700.0,
                         ILLUSTRATIVE_ALUMINIUM_G),
                  FinSet("Tail fins", 4, 1.00, 0.40, 0.55, 0.60, 6.90, 0.012, 2700.0,
                         ILLUSTRATIVE_ALUMINIUM_G)),
        mass_items=(
            MassItem("Nose and payload", 140.0, 1.10, _rod(140.0, 1.6)),
            MassItem("Canard actuators", 25.0, 2.25, _rod(25.0, 0.3)),
            MassItem("Avionics", 45.0, 2.80, _rod(45.0, 0.5)),
            MassItem("Structure and tanks", 330.0, 4.80, _rod(330.0, 5.0)),
            MassItem("Engine and feed", 190.0, 7.70, _rod(190.0, 1.2)),
        ),
        motor=Motor("Illustrative liquid engine",
                    ((0.0, 0.0), (0.5, 36000.0), (38.0, 34000.0), (40.0, 0.0)),
                    1350.0, 5.10, _rod(1350.0, 4.0)),
        notes=(ILLUSTRATIVE,
               "It flies well above M 0.5, outside the subsonic model's domain; the page "
               "shows that as a validity warning."),
    )


#: The examples offered on the Vehicle Stability page, by key.
EXAMPLE_VEHICLES = {"small": small_example, "large": large_example}

#: Illustrative flight conditions for the AER-3 fin screen, by example key:
#: (Mach number, geometric altitude in m, angle of attack in rad: 5° and 3°).
#: They stand in for a trajectory until AER-6 and are labelled illustrative.
EXAMPLE_FLIGHT_CONDITIONS = {"small": (0.75, 600.0, math.radians(5.0)),
                             "large": (2.2, 12000.0, math.radians(3.0))}

#: Illustrative control inputs for the AER-4 page, by example key. Each holds
#: the flight condition (Mach, altitude m, angle of attack rad) -- subsonic,
#: because AER-4 is subsonic -- the all-moving fin set, its hinge line (m aft
#: of the root leading edge) and deflection limit (rad), the actuator's torque
#: (N m), rate (rad/s) and bandwidth (Hz), and the gimbal angle (rad) with the
#: gimbal point at the aft end of the body. The small vehicle's tail fins are
#: made all-moving only to show the method on a small rocket.
EXAMPLE_CONTROL = {
    "small": {"condition": (0.6, 300.0, math.radians(4.0)), "fin_index": 0,
              "hinge_m": 0.045, "max_deflection": math.radians(15.0),
              "torque": 1.0, "rate": math.radians(300.0), "bandwidth": 8.0,
              "gimbal_deflection": math.radians(5.0)},
    "large": {"condition": (0.8, 7000.0, math.radians(3.0)), "fin_index": 0,
              "hinge_m": 0.095, "max_deflection": math.radians(20.0),
              "torque": 30.0, "rate": math.radians(60.0), "bandwidth": 10.0,
              "gimbal_deflection": math.radians(6.0)},
}

#: Illustrative pitch-control inputs for the AER-5 page, by example key, on top
#: of EXAMPLE_CONTROL: the effector, the burn instant (s), the PID gains
#: (Kp rad/rad, Ki 1/s, Kd s), the LQR acceptable maxima by Bryson's rule
#: (attitude error rad, angle of attack rad or None, pitch rate rad/s or None,
#: command rad), the attitude step (rad) and the gust (m/s). The gains were
#: chosen by a coarse search for a settled step with under 10 % overshoot; the
#: small vehicle's PID loop keeps a lightly damped mode near its 8 Hz actuator,
#: which the page shows rather than hides.
EXAMPLE_PITCH = {
    "small": {"effector": "fins", "time": 0.5, "pid": (1.0, 0.5, 0.03),
              "lqr_max": (math.radians(2.0), None, math.radians(50.0), math.radians(10.0)),
              "step": math.radians(5.0), "gust": 5.0},
    "large": {"effector": "tvc", "time": 20.0, "pid": (2.0, 1.0, 0.5),
              "lqr_max": (math.radians(1.0), None, math.radians(5.0), math.radians(6.0)),
              "step": math.radians(2.0), "gust": 10.0},
}

#: Illustrative autopilot inputs for the AER-8 Controlled Flight page, by
#: example key (SI, angles in radians): hold the rail's attitude, turn at
#: ``turn_rate`` from ``turn_start`` to ``final`` and hold that. The largest
#: schedule factor is a choice; the anti-windup gain is Ki/Kp of EXAMPLE_PITCH,
#: the reciprocal of the PID's integral time.
EXAMPLE_AUTOPILOT = {
    "small": {"turn_start": 0.5, "turn_rate": math.radians(10.0), "final": math.radians(90.0),
              "schedule_limit": 5.0, "tracking_gain": 0.5},
    "large": {"turn_start": 8.0, "turn_rate": math.radians(1.0), "final": math.radians(88.0),
              "schedule_limit": 3.0, "tracking_gain": 0.5},
}

#: Illustrative disturbances and roll gains for the AER-9 Three-Axis Control
#: page, by example key (SI, angles in radians). ``wind_from`` is measured from
#: the launch direction, 90 deg being a wind from the right. The roll inertias
#: are estimates, not measurements: a uniform solid cylinder of the burnout
#: mass and the body radius, plus the fins' own. The fin misalignment rolls the small rocket. The large one carries none: its flight
#: passes M 1, where the subsonic roll relations of AER-6b end. Its gimbal
#: cannot roll it either, so it states no roll gains.
EXAMPLE_THREE_AXIS = {
    "small": {"law": "pid_scheduled", "wind_from": math.radians(90.0),
              "cant": math.radians(0.5), "roll_inertia": 9e-4,
              "roll": (0.01, 0.03, 0.0), "roll_limit": math.radians(5.0)},
    "large": {"law": "pid_scheduled", "wind_from": math.radians(90.0),
              "cant": 0.0, "roll_inertia": 27.0, "roll": None, "roll_limit": None},
}

#: Illustrative fin actuators for the AER-10 Actuators page, by example key
#: (SI, angles in radians). Neither describes a product: the numbers are of
#: the order a hobby servo, a small and a mid-size hybrid stepper and an
#: electromechanical servo state on their sheets, in RocketForge's own values.
#: The servo is stated at its output shaft: supply V, stall torque N m,
#: no-load speed rad/s, efficiency, rotor and gears referred to the output
#: kg m^2, Kp per rad, Kd s, deadband rad, current limit A. The stepper: full
#: steps per turn, microsteps, holding torque N m, drive current A, phase R ohm
#: and L H, supply V, rotor inertia kg m^2, gear ratio, gear efficiency,
#: damping N m s/rad, step rate full steps/s, step acceleration full steps/s^2.
#: The step is the command both motors take.
EXAMPLE_ACTUATORS = {
    "small": {"step": math.radians(10.0),
              "servo": (6.0, 1.2, math.radians(60.0) / 0.12, 0.6, 2.5e-3, 10.0, 0.01,
                        math.radians(0.2), 3.0),
              "stepper": (200, 8, 0.12, 0.8, 6.0, 8.0e-3, 12.0, 1.2e-6, 5.0, 0.8, 1.0e-4,
                          1500.0, 30000.0)},
    "large": {"step": math.radians(10.0),
              "servo": (28.0, 45.0, math.radians(120.0), 0.7, 0.05, 40.0, 0.0,
                        math.radians(0.1), 15.0),
              "stepper": (200, 8, 1.9, 2.8, 0.9, 3.6e-3, 48.0, 4.8e-5, 10.0, 0.75, 2.0e-3,
                          3000.0, 40000.0)},
}

#: Illustrative launch conditions for the AER-6a Flight Simulation page, by
#: example key (SI, angles in radians). The small rocket flies on the
#: RocketForge estimate. The large one is supersonic and its Haack nose has no
#: drag relation above M 0.8, so it flies on a stated table: rows up to M 0.8
#: are the estimate's own values at the sea-level atmosphere (C_D0 with
#: 20 um roughness and rounded fins; C_Na and X_CP from AER-2), rounded;
#: the rows above are a hand-written transonic rise and supersonic fall in
#: RocketForge's own numbers. They describe no real vehicle and no
#: measurement. Rows: (M, C_D0, C_Na per rad, X_CP m).
EXAMPLE_FLIGHT = {
    "small": {"aero_source": "estimate", "site_altitude": 0.0, "rail_length": 1.0,
              "rail_elevation": math.radians(85.0), "wind_speed": 3.0,
              "turbulence_intensity": 0.1, "seed": 1, "roughness": 5e-6,
              "fin_profile": "rounded", "table": ()},
    "large": {"aero_source": "table", "site_altitude": 0.0, "rail_length": 20.0,
              "rail_elevation": math.radians(85.0), "wind_speed": 2.0,
              "turbulence_intensity": 0.1, "seed": 1, "roughness": 20e-6,
              "fin_profile": "rounded",
              "table": ((0.0, 0.42, 19.5, 6.20), (0.3, 0.37, 19.7, 6.21),
                        (0.6, 0.42, 20.4, 6.23), (0.8, 0.48, 21.3, 6.25),
                        (0.9, 0.55, 21.8, 6.26), (1.0, 0.75, 22.2, 6.27),
                        (1.1, 0.80, 22.0, 6.29), (1.2, 0.76, 21.0, 6.31),
                        (1.5, 0.65, 19.0, 6.34), (2.0, 0.54, 16.0, 6.38),
                        (2.5, 0.47, 14.0, 6.40), (3.0, 0.42, 12.5, 6.42))},
}


def example_flight_inputs(key: str) -> FlightInputs:
    """EXAMPLE_FLIGHT[key] as the engineering layer's inputs."""
    e = EXAMPLE_FLIGHT[key]
    return FlightInputs(
        aero_source=e["aero_source"], site_altitude=e["site_altitude"],
        rail_length=e["rail_length"], rail_elevation=e["rail_elevation"],
        wind_speed=e["wind_speed"], turbulence_intensity=e["turbulence_intensity"],
        seed=e["seed"], roughness=e["roughness"], fin_profile=FinProfile(e["fin_profile"]),
        table=tuple(AeroTableRow(*row) for row in e["table"]))


# -- AER-7: illustrative statements for the Vehicle Sizing page ----------------
#
# RocketForge's own round numbers, chosen to show the two regimes. The
# structural coefficients, exhaust velocities and drag table describe no real
# vehicle, motor or measurement; a designer states their own.


def small_sizing() -> SizingInputs:
    """A 54 mm rocket that lifts 0.5 kg to 1 km and stays subsonic."""
    return SizingInputs(
        MissionInputs(payload_mass=0.5, payload_length=0.25, target_apogee=1000.0,
                      site_altitude=0.0, rail_length=1.5, rail_elevation=math.radians(88.0)),
        PropulsionInputs(exhaust_velocity=1900.0, propellant_density=1700.0, fill_fraction=0.15,
                         thrust_to_weight=8.0, structural_coefficient=0.80),
        BodyInputs(NoseShape.TANGENT_OGIVE, nose_fineness=4.0, structure_cg=0.60,
                   diameter=0.054),
        FinInputs(count=4, root_chord=2.0, tip_chord=1.0, sweep=1.0, thickness=0.05,
                  density=1850.0, margin=1.5),
        "estimate", roughness=20e-6, fin_profile=FinProfile.ROUNDED)


def large_sizing() -> SizingInputs:
    """A liquid sounding rocket that lifts 100 kg to 100 km."""
    return SizingInputs(
        MissionInputs(payload_mass=100.0, payload_length=1.0, target_apogee=100000.0,
                      site_altitude=0.0, rail_length=20.0, rail_elevation=math.radians(87.0)),
        PropulsionInputs(exhaust_velocity=2350.0, propellant_density=1000.0, fill_fraction=0.75,
                         thrust_to_weight=3.0, structural_coefficient=0.30,
                         vacuum_exhaust_velocity=2750.0),
        BodyInputs(NoseShape.TANGENT_OGIVE, nose_fineness=4.0, structure_cg=0.55, fineness=18.0),
        FinInputs(count=4, root_chord=2.0, tip_chord=0.8, sweep=1.2, thickness=0.03,
                  density=2700.0, margin=1.5),
        "table", drag_table=((0.0, 0.42), (0.6, 0.42), (0.8, 0.48), (0.9, 0.55), (1.0, 0.75),
                             (1.1, 0.80), (1.2, 0.76), (1.5, 0.65), (2.0, 0.54), (3.0, 0.42),
                             (5.0, 0.30)))


EXAMPLE_SIZING = {"small": small_sizing, "large": large_sizing}
