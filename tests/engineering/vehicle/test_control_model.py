"""AER-4 control power, trim, hinge moment, actuator and TVC (C1-C9)."""

from __future__ import annotations

import dataclasses
import math

import pytest

from rocketforge.engine.vehicle import EXAMPLE_CONTROL, large_example, small_example
from rocketforge.engineering.vehicle import (
    Actuator,
    ControlSurface,
    FlightCondition,
    ThrustVector,
    analyse_control,
    analyse_vehicle,
    cp_travel,
    flight_state,
    mass_properties,
    vehicle_aft_end,
)
from rocketforge.physics.aerodynamics import (
    body_carryover_deflection,
    panel_in_body_alpha,
    panel_in_body_deflection,
    radius_to_semispan,
    single_fin_cn_alpha,
)


def _inputs(key):
    vehicle = {"small": small_example, "large": large_example}[key]()
    c = EXAMPLE_CONTROL[key]
    return (vehicle, ControlSurface(c["fin_index"], c["hinge_m"], c["max_deflection"]),
            FlightCondition(*c["condition"]), Actuator(c["torque"], c["rate"], c["bandwidth"]),
            ThrustVector(vehicle_aft_end(vehicle), c["gimbal_deflection"]))


def _run(key, **changes):
    vehicle, surface, condition, actuator, tvc = _inputs(key)
    surface = dataclasses.replace(surface, **{k: v for k, v in changes.items()
                                              if k in ("fin_index", "hinge_from_root_le",
                                                       "max_deflection")})
    if "condition" in changes:
        condition = changes["condition"]
    if "actuator" in changes:
        actuator = changes["actuator"]
    if "vehicle" in changes:
        vehicle = changes["vehicle"]
    return analyse_control(vehicle, surface, condition, actuator, tvc)


def test_control_slope_is_report_1307_on_the_pitch_pair():
    vehicle, surface, condition, *_ = _inputs("small")
    r = _run("small").value
    fins = vehicle.fin_sets[0]
    x = radius_to_semispan(vehicle.reference_diameter / 2.0, fins.span)
    cn1 = single_fin_cn_alpha(fins.root_chord, fins.tip_chord, fins.span, fins.sweep_distance,
                              vehicle.reference_area, condition.mach)
    expected = 2.0 * cn1 * (panel_in_body_deflection(x) + body_carryover_deflection(x))
    assert r.power.cn_delta == pytest.approx(expected)
    assert r.power.r_over_s == pytest.approx(x)


def test_trim_signs_canard_and_tail():
    # A stable vehicle needs nose-up control for positive alpha: a tail
    # deflects against alpha, a canard with it.
    tail = _run("small").value
    canard = _run("large").value
    assert all(f.delta_per_alpha < 0.0 for f in tail.frames)
    assert all(f.delta_per_alpha > 0.0 for f in canard.frames)


@pytest.mark.parametrize("key", ["small", "large"])
def test_moments_balance_at_trim(key):
    r = _run(key).value
    q_s = r.state.dynamic_pressure * r.reference_area
    for f in r.frames:
        moment = (q_s * r.vehicle_cn_alpha * (f.x_cg - r.vehicle_x_cp) * f.trim_alpha
                  + q_s * r.power.cn_delta * (f.x_cg - r.power.x_delta) * f.trim_delta)
        scale = q_s * r.vehicle_cn_alpha * r.reference_diameter * f.trim_alpha
        assert abs(moment) <= 1e-9 * abs(scale)


@pytest.mark.parametrize("key", ["small", "large"])
def test_trim_respects_both_limits(key):
    r = _run(key).value
    lim = math.radians(10.0)
    for f in r.frames:
        assert abs(f.trim_delta) <= r.surface.max_deflection * (1 + 1e-12)
        assert abs(f.trim_alpha + f.trim_delta) <= lim * (1 + 1e-12)
        assert f.trim_alpha <= lim * (1 + 1e-12)


def test_load_factor_by_hand_at_liftoff():
    r = _run("small").value
    f = r.liftoff
    q_s = r.state.dynamic_pressure * r.reference_area
    n = q_s * (r.vehicle_cn_alpha * f.trim_alpha + r.power.cn_delta * f.trim_delta) / (
        f.mass * 9.80665)
    assert f.load_factor == pytest.approx(n)


def test_hinge_moment_by_hand_and_sign():
    r = _run("small").value
    h, p = r.hinge, r.power
    alpha = EXAMPLE_CONTROL["small"]["condition"][2]
    d = r.surface.max_deflection
    force = r.state.dynamic_pressure * r.reference_area * p.single_fin_cn_alpha * (
        p.panel_alpha * alpha + p.panel_deflection * d)
    assert h.panel_force == pytest.approx(force)
    assert h.arm_low > 0.0 and h.arm >= h.arm_low   # CP moves aft with Mach
    assert dict(h.moments)["M 0 CP, +δ_max"] == pytest.approx(force * h.arm_low)
    assert h.design_moment == pytest.approx(max(abs(m) for _, m in h.moments))


def test_hinge_at_the_cp_carries_no_moment_and_ahead_warns():
    base = _run("small").value.hinge
    x_cp0 = base.x_mac_le + 0.25 * base.mac
    at_cp = _run("small", hinge_from_root_le=x_cp0).value.hinge
    assert dict(at_cp.moments)["M 0 CP, +δ_max"] == pytest.approx(0.0, abs=1e-12)
    behind = _run("small", hinge_from_root_le=x_cp0 + 0.01)
    assert "HINGE_OVERBALANCED" in [d.code for d in behind.diagnostics]
    # negative control: moving the hinge changes the design moment
    assert behind.value.hinge.design_moment != base.design_moment


def test_hinge_moment_scales_with_dynamic_pressure():
    low = _run("small", condition=FlightCondition(0.3, 300.0, math.radians(4.0))).value
    high = _run("small", condition=FlightCondition(0.45, 300.0, math.radians(4.0))).value
    # Below M 0.5 the CP is fixed, so the moment scales with q and the slope.
    ratio_q = high.state.dynamic_pressure / low.state.dynamic_pressure
    ratio_cn = high.power.single_fin_cn_alpha / low.power.single_fin_cn_alpha
    assert high.hinge.design_moment == pytest.approx(low.hinge.design_moment * ratio_q * ratio_cn)


def test_tvc_moment_by_hand_and_zero_after_burnout():
    vehicle, *_ , tvc = _inputs("small")
    r = _run("small").value
    for f in r.frames:
        expected = f.thrust * math.sin(tvc.max_deflection) * (tvc.gimbal_x - f.x_cg)
        assert f.tvc_moment == pytest.approx(expected)
    assert r.burnout.tvc_moment == pytest.approx(0.0)
    assert max(f.tvc_moment for f in r.frames) > 0.0


def test_actuator_check_by_hand():
    r = _run("small").value
    c = EXAMPLE_CONTROL["small"]
    assert r.actuator.torque_margin == pytest.approx(c["torque"] / r.hinge.design_moment)
    assert r.actuator.time_to_full == pytest.approx(c["max_deflection"] / c["rate"])
    vehicle, *_ = _inputs("small")
    a = analyse_vehicle(vehicle, c["condition"][0]).value
    props = mass_properties(vehicle, 0.0)
    q = flight_state(FlightCondition(*c["condition"])).value.dynamic_pressure
    f_n = math.sqrt(q * a.reference_area * a.cn_alpha * (a.x_cp - props.x_cg)
                    / props.pitch_inertia) / (2.0 * math.pi)
    assert r.actuator.airframe_frequency == pytest.approx(f_n)
    assert not r.actuator.frequency_is_upper_bound  # every contributor has an inertia
    assert r.actuator.bandwidth_ratio == pytest.approx(c["bandwidth"] / f_n)


def test_lacking_inertia_makes_the_frequency_an_upper_bound():
    from rocketforge.engineering.vehicle import MassItem
    vehicle = small_example()
    vehicle = dataclasses.replace(vehicle, mass_items=vehicle.mass_items + (
        MassItem("Unknown payload", 0.05, 0.3, None),))
    r = _run("small", vehicle=vehicle).value
    assert r.actuator.frequency_is_upper_bound
    assert r.actuator.lacking_inertia == ("Unknown payload",)


def test_unstated_actuator_is_unresolved_and_short_torque_warns():
    r = _run("small", actuator=Actuator())
    assert r.value.actuator.torque_margin is None
    assert r.value.actuator.time_to_full is None
    assert r.value.actuator.bandwidth_ratio is None
    short = _run("small", actuator=Actuator(torque=1e-3))
    assert "ACTUATOR_TORQUE_SHORT" in [d.code for d in short.diagnostics]


def test_canard_tail_interference_is_reported_unresolved():
    codes = [d.code for d in _run("large").diagnostics]
    assert "CANARD_TAIL_INTERFERENCE_UNRESOLVED" in codes
    assert "CANARD_TAIL_INTERFERENCE_UNRESOLVED" not in [d.code for d in _run("small").diagnostics]


def test_refusals():
    sup = _run("small", condition=FlightCondition(1.2, 300.0, 0.05))
    assert sup.value is None and "CONTROL_SUPERSONIC" in [d.code for d in sup.diagnostics]
    off = _run("small", hinge_from_root_le=0.5)
    assert off.value is None and "CONTROL_INPUT_INVALID" in [d.code for d in off.diagnostics]
    big = _run("small", max_deflection=math.radians(40.0))
    assert big.value is None
    vehicle = small_example()
    three = dataclasses.replace(vehicle, fin_sets=(dataclasses.replace(vehicle.fin_sets[0],
                                                                       count=3),))
    res = _run("small", vehicle=three)
    assert res.value is None
    assert "CONTROL_FIN_COUNT_NOT_FOUR" in [d.code for d in res.diagnostics]
    unknown = _run("small", fin_index=3)
    assert unknown.value is None


def test_cg_moving_changes_trim():
    # Negative control: moving ballast forward changes delta/alpha.
    vehicle, surface, condition, actuator, tvc = _inputs("small")
    from rocketforge.engineering.vehicle import MassItem
    heavier = dataclasses.replace(vehicle, mass_items=vehicle.mass_items + (
        MassItem("Ballast", 0.2, 0.1, None),))
    a = analyse_control(vehicle, surface, condition, actuator, tvc).value
    b = analyse_control(heavier, surface, condition, actuator, tvc).value
    assert a.liftoff.delta_per_alpha != pytest.approx(b.liftoff.delta_per_alpha)


def test_panel_alpha_factor_differs_from_barrowman_and_is_shown():
    r = _run("small").value
    assert r.power.panel_alpha == pytest.approx(panel_in_body_alpha(r.power.r_over_s))
    assert r.power.barrowman_factor == pytest.approx(1.0 + r.power.r_over_s)


def _low_aspect(span):
    vehicle = _inputs("small")[0]
    fins = dataclasses.replace(vehicle.fin_sets[0], root_chord=0.12, tip_chord=0.10,
                               sweep_distance=0.02, span=span)
    return dataclasses.replace(vehicle, fin_sets=(fins,))


def test_a_fin_of_low_aspect_ratio_has_no_control_result_above_mach_half():
    # 2 s^2 / A with A = 0.11 s: span 20 mm gives 0.364, span 32 mm gives 0.582
    condition = _inputs("small")[2]
    at = lambda m: dataclasses.replace(condition, mach=m)  # noqa: E731
    r = _run("small", vehicle=_low_aspect(0.020), condition=at(0.6))
    assert r.value is None and [d.code for d in r.diagnostics] == ["CONTROL_CP_NOT_KNOWN"]
    assert "0.364" in r.diagnostics[0].message and r.diagnostics[0].field == "condition.mach"
    slow = _run("small", vehicle=_low_aspect(0.020), condition=at(0.5)).value
    assert slow.hinge.cp_fraction == 0.25
    # the travel curve ends where the relation ends, and starts at M 2 above its limit
    assert max(m for m, _ in cp_travel(_low_aspect(0.020), 0, (0.0, 0.4, 0.6, 1.5, 2.0))) == 0.4
    wide = _run("small", vehicle=_low_aspect(0.032), condition=at(0.6)).value
    assert 0.24 < wide.hinge.cp_fraction < 0.34
