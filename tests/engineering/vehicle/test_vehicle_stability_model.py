"""AER-1/AER-2 engineering: vehicle layout, mass over the burn, static margin."""

from __future__ import annotations

import dataclasses
import math

import pytest

from rocketforge.core.result import Status
from rocketforge.engine.vehicle import (
    EXAMPLE_VEHICLES,
    VehicleFormatError,
    large_example,
    small_example,
    vehicle_fingerprint,
    vehicle_from_dict,
    vehicle_to_dict,
)
from rocketforge.engineering.vehicle import (
    BodyTube,
    FinSet,
    MassItem,
    Motor,
    NoseCone,
    Transition,
    Vehicle,
    analyse_vehicle,
    impulse_at,
    mass_properties,
    total_impulse,
    validate,
)
from rocketforge.physics.aerodynamics import NoseShape


def _codes(diagnostics):
    return {d.code for d in diagnostics}


def simple(**changes) -> Vehicle:
    base = Vehicle(
        name="test",
        nose=NoseCone(NoseShape.CONE, 0.2, 0.05),
        sections=(BodyTube(0.8, 0.05),),
        fin_sets=(FinSet("Fins", 4, 0.1, 0.05, 0.06, 0.05, 0.88),),
        mass_items=(MassItem("A", 1.0, 0.3, 0.01), MassItem("B", 1.0, 0.7, 0.02)),
        motor=Motor("M", ((0.0, 100.0), (1.0, 100.0)), 0.5, 0.9, 0.001),
    )
    return dataclasses.replace(base, **changes)


def test_mass_and_cg_by_hand():
    props = mass_properties(simple(), 0.0)
    assert props.mass == pytest.approx(2.5)
    assert props.x_cg == pytest.approx((0.3 + 0.7 + 0.45) / 2.5)
    point = 1 * (0.3 - props.x_cg) ** 2 + 1 * (0.7 - props.x_cg) ** 2 + 0.5 * (0.9 - props.x_cg) ** 2
    assert props.pitch_inertia == pytest.approx(point + 0.031)


def test_propellant_depletes_by_impulse():
    v = simple(motor=Motor("M", ((0.0, 0.0), (1.0, 200.0), (2.0, 0.0)), 0.5, 0.9))
    assert total_impulse(v.motor) == pytest.approx(200.0)
    assert impulse_at(v.motor, 1.0) == pytest.approx(100.0)
    assert mass_properties(v, 1.0).propellant_mass == pytest.approx(0.25)
    assert mass_properties(v, 2.0).propellant_mass == pytest.approx(0.0)


def test_missing_own_inertia_gives_a_minimum_not_a_value():
    v = simple(mass_items=(MassItem("A", 1.0, 0.3), MassItem("B", 1.0, 0.7, 0.02)))
    props = mass_properties(v, 0.0)
    assert props.pitch_inertia is None
    assert props.lacking_inertia == ("A",)
    assert props.pitch_inertia_known > 0.0


def test_fin_mass_from_thickness_and_density():
    fins = FinSet("Fins", 4, 0.1, 0.05, 0.06, 0.05, 0.88, 0.003, 1000.0)
    v = simple(fin_sets=(fins,))
    expected = 4 * 0.06 * 0.075 * 0.003 * 1000.0
    assert mass_properties(v).mass == pytest.approx(2.5 + expected)


def test_cp_and_margin_against_hand_numbers():
    v = simple()
    a = analyse_vehicle(v).value
    d, r = 0.05, 0.025
    a_ref = math.pi * r * r
    # Nose: CNa = 2 at 2/3 L; fins: classic Barrowman x K_T(B).
    l_m = math.hypot(0.06, 0.05 + 0.025 - 0.05)
    fin = 16 * (0.06 / d) ** 2 / (1 + math.sqrt(1 + (2 * l_m / 0.15) ** 2)) * (1 + r / (0.06 + r))
    x_fin = 0.88 + 0.05 / 3 * 0.2 / 0.15 + (0.01 + 0.0025 + 0.005) / (6 * 0.15)
    x_cp = (2 * 0.2 * 2 / 3 + fin * x_fin) / (2 + fin)
    assert a.cn_alpha == pytest.approx(2 + fin, rel=1e-9)
    assert a.x_cp == pytest.approx(x_cp, rel=1e-9)
    assert a.reference_area == pytest.approx(a_ref)
    assert a.liftoff_margin == pytest.approx((x_cp - 0.58) / d, rel=1e-9)


def test_bigger_fins_move_cp_aft():
    small = analyse_vehicle(simple()).value.x_cp
    big = analyse_vehicle(simple(fin_sets=(FinSet("Fins", 4, 0.1, 0.05, 0.10, 0.05, 0.88),))).value
    assert big.x_cp > small


def test_nose_ballast_raises_margin():
    v = simple()
    ballasted = simple(mass_items=v.mass_items + (MassItem("Ballast", 0.3, 0.1, 0.0),))
    assert analyse_vehicle(ballasted).value.liftoff_margin > analyse_vehicle(v).value.liftoff_margin


def test_canards_move_cp_forward_and_are_named():
    canards = FinSet("Canards", 4, 0.05, 0.03, 0.03, 0.02, 0.25)
    v = simple(fin_sets=simple().fin_sets + (canards,))
    s = analyse_vehicle(v)
    assert s.value.x_cp < analyse_vehicle(simple()).value.x_cp
    assert "FIN_SET_FORWARD_OF_CG" in _codes(s.diagnostics)


def test_unstable_vehicle_is_warned_not_refused():
    v = simple(fin_sets=(FinSet("Fins", 4, 0.03, 0.02, 0.01, 0.0, 0.95),),
               mass_items=(MassItem("Tail weight", 3.0, 0.95, 0.0),))
    s = analyse_vehicle(v)
    assert s.status is Status.OK_WITH_WARNINGS
    assert s.value.liftoff_margin < 0
    assert "STATICALLY_UNSTABLE" in _codes(s.diagnostics)


def test_mach_advisory_and_refusal():
    assert "MACH_ABOVE_FIN_CP_ADVISORY" in _codes(analyse_vehicle(simple(), 0.6).diagnostics)
    refused = analyse_vehicle(simple(), 1.0)
    assert refused.status is Status.NO_SOLUTION
    assert "MACH_OUTSIDE_MODEL" in _codes(refused.diagnostics)


def test_burnout_cg_moves_forward_when_propellant_is_aft():
    a = analyse_vehicle(simple()).value
    assert a.burnout.x_cg < a.liftoff.x_cg
    assert a.burnout_margin > a.liftoff_margin
    assert a.frames[0].time == 0.0 and a.frames[-1].time == pytest.approx(1.0)


@pytest.mark.parametrize("vehicle,code", [
    (simple(sections=(BodyTube(0.8, 0.06),)), "BODY_DISCONTINUOUS"),
    (simple(fin_sets=(FinSet("F", 2, 0.1, 0.05, 0.06, 0.05, 0.88),)), "FIN_COUNT_OUTSIDE_MODEL"),
    (simple(fin_sets=(FinSet("F", 4, 0.1, 0.05, 0.06, 0.05, 0.95),)), "FIN_ROOT_NOT_ON_TUBE"),
    (simple(fin_sets=(FinSet("F", 4, 0.1, 0.05, 0.06, 0.05, 0.88, 0.003),)), "FIN_MASS_PARTIAL"),
    (simple(motor=Motor("M", ((0.5, 1.0), (1.0, 1.0)), 0.5, 0.9)), "THRUST_CURVE_INVALID"),
    (simple(nose=NoseCone(NoseShape.POWER, 0.2, 0.05, 0.0)), "NOSE_PARAMETER_INVALID"),
    (simple(mass_items=(MassItem("A", 0.0, 0.3),)), "MASS_ITEM_INVALID"),
])
def test_refusals(vehicle, code):
    assert code in _codes(validate(vehicle))
    assert analyse_vehicle(vehicle).status is Status.NO_SOLUTION


def test_transition_section_is_accepted_and_boattail_reduces_slope():
    v = simple(sections=(BodyTube(0.8, 0.05), Transition(0.1, 0.05, 0.04)))
    a = analyse_vehicle(v).value
    boattail = [c for c in a.components if c.kind == "transition"][0]
    assert boattail.cn_alpha < 0


@pytest.mark.parametrize("key", sorted(EXAMPLE_VEHICLES))
def test_examples_analyse_stably_and_round_trip(key):
    v = EXAMPLE_VEHICLES[key]()
    s = analyse_vehicle(v)
    assert s.status in (Status.OK, Status.OK_WITH_WARNINGS)
    assert s.value.minimum_margin.margin > 0
    again = vehicle_from_dict(vehicle_to_dict(v))
    assert again == v
    assert vehicle_fingerprint(again) == vehicle_fingerprint(v)


def test_large_example_has_canards_ahead_of_cg():
    s = analyse_vehicle(large_example())
    assert "FIN_SET_FORWARD_OF_CG" in _codes(s.diagnostics)
    assert len(small_example().fin_sets) == 1


def test_record_refuses_wrong_schema():
    with pytest.raises(VehicleFormatError):
        vehicle_from_dict({"schema": "other"})
    payload = vehicle_to_dict(small_example())
    del payload["nose"]
    with pytest.raises(VehicleFormatError):
        vehicle_from_dict(payload)


def test_fin_set_own_pitch_inertia_by_hand():
    # Rectangle c x s on the axis (r = 0), no sweep: per fin the axial part is
    # s c^3/12 and the radial part c s^3/3; four fins give N*axial + (N/2)*radial.
    from rocketforge.engineering.vehicle.mass import fin_set_pitch_inertia
    fins = FinSet("Fins", 4, 0.1, 0.1, 0.05, 0.0, 0.0, 0.002, 1000.0)
    sigma = 0.002 * 1000.0
    expected = sigma * (4 * 0.05 * 0.1 ** 3 / 12 + 2 * 0.1 * 0.05 ** 3 / 3)
    assert fin_set_pitch_inertia(fins, 0.0) == pytest.approx(expected, rel=1e-9)
    # negative control: a body radius moves the plates outward and adds inertia
    assert fin_set_pitch_inertia(fins, 0.03) > fin_set_pitch_inertia(fins, 0.0)


def test_fins_with_mass_no_longer_leave_the_inertia_incomplete():
    fins = FinSet("Fins", 4, 0.1, 0.05, 0.06, 0.05, 0.88, 0.003, 1000.0)
    props = mass_properties(simple(fin_sets=(fins,)), 0.0)
    assert props.lacking_inertia == ()
    assert props.pitch_inertia is not None


@pytest.mark.parametrize("own, refused", [(None, False), (0.0, False), (0.01, False),
                                          (-0.05, True), (math.nan, True), (math.inf, True)])
def test_a_stated_propellant_inertia_must_be_at_least_zero(own, refused):
    v = small_example()
    r = analyse_vehicle(dataclasses.replace(v, motor=dataclasses.replace(
        v.motor, propellant_pitch_inertia=own)))
    found = [(d.code, d.field) for d in r.diagnostics if d.code == "PROPELLANT_INVALID"]
    assert found == ([("PROPELLANT_INVALID", "motor.propellant_pitch_inertia")] if refused else [])
    assert (r.value is None) == refused
