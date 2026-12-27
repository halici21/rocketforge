"""VAL-1: the RL10 comparison's own rules (``VAL1_RL10A33A_COMPARISON.md`` §4-§6).

The steps are run with an ideal fluid and the stub chamber, so nothing here holds a value of the real comparison. The
last test runs the real one when both providers are installed, and asserts structure only.
"""

from __future__ import annotations

import math

import pytest

from rocketforge.application.analysis import fluid_property_provider as fluids
from rocketforge.application.analysis import rl10_comparison as val1
from rocketforge.application.analysis.thermochemistry_provider import availability
from rocketforge.comparison import COMPARED
from rocketforge.comparison import rl10a33a_1997 as rl10
from rocketforge.core.constants import UNIVERSAL_GAS_CONSTANT
from rocketforge.core.errors import InputError
from rocketforge.core.result import Solution, Status
from rocketforge.engineering.heat_transfer import HotGas, Throat, heat_flux, wall_heat
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio
from rocketforge.physics.fluids import (
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)

PSI = 0.45359237 * 9.80665 / 0.0254 ** 2
GAS = HotGas(33.0e5, 3200.0, 2330.0, 1.2, 9.7e-5, 4100.0, 0.68)
requires_real = pytest.mark.skipif(not (availability().usable and fluids.availability().is_usable),
                                   reason="NASA CEA or CoolProp is not installed")


class IdealHydrogen:
    """h = cp T and p = rho R T, with hydrogen's own R and a round cp: the loop then has a closed form."""

    cp = 14000.0

    def __init__(self):
        self.pressures = set()

    def evaluate(self, request):
        self.pressures.add(round(request.pressure / PSI, 3))
        t, p, gas_constant = request.temperature, request.pressure, UNIVERSAL_GAS_CONSTANT / request.fluid.molar_mass
        values = {FluidProperty.SPECIFIC_ENTHALPY: self.cp * t, FluidProperty.DENSITY: p / (gas_constant * t),
                  FluidProperty.SPECIFIC_HEAT_CP: self.cp}
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=p, phase=FluidPhase.GAS,
            provenance=FluidPropertyProvenance("ideal", "Ideal hydrogen", library_version="1"), values=values,
            statuses={q: PropertyStatus.AVAILABLE if q in values else PropertyStatus.NOT_REQUESTED
                      for q in FluidProperty}))


def test_the_wall_is_read_from_table_e1():
    shape = val1._shape()
    r_t = math.sqrt(19.19 / math.pi)                                       # in
    assert shape["throat_radius"] == pytest.approx(r_t * 0.0254, rel=1e-12)
    assert math.tan(shape["converging_half_angle"]) == pytest.approx((math.sqrt(3.65) - 1.0) * r_t / 6.068, rel=1e-12)
    cone = (math.sqrt(4.27) - 1.0) * shape["throat_radius"] / math.tan(shape["converging_half_angle"])
    assert cone + shape["cylinder_length"] == pytest.approx(12.00 * 0.0254, rel=1e-12)
    # L*, by the frustum's volume worked here
    volume = (4.27 * shape["cylinder_length"] + cone / 3.0 * (4.27 + math.sqrt(4.27) + 1.0))
    assert shape["characteristic_length"] == pytest.approx(volume, rel=1e-12)
    # the circle tangent to the throat that passes through the node at -2.018 in
    r_c = shape["curvature_ratio"] * r_t
    rise = (math.sqrt(1.62) - 1.0) * r_t
    assert 2.018 ** 2 + (r_c - rise) ** 2 == pytest.approx(r_c ** 2, rel=1e-12)


def test_the_nozzle_is_the_printed_one():
    """LIQ-14: 46.3 in long from a sharp throat to area ratio 61, starting at 32.5 degrees."""
    _requirement, _settings, inputs = val1.stated_inputs()
    ahead, behind = val1._walls(inputs)
    r_t = math.sqrt(19.19 / math.pi) * 0.0254
    assert behind.length == pytest.approx(46.3 * 0.0254, rel=1e-12)
    assert behind.radius(behind.length) == pytest.approx(r_t * math.sqrt(61.0), rel=1e-12)
    assert behind.slope(1e-9) == pytest.approx(math.tan(math.radians(32.5)), rel=1e-6)
    assert ahead.arc == val1._shape()["curvature_ratio"] == inputs.cooling.throat_curvature
    volume = val1._shape()["characteristic_length"] * math.pi * r_t ** 2
    assert 0.0 < ahead.cylinder_length and ahead.length < 12.5 * 0.0254
    assert math.pi * (2.0 * ahead.cylinder_length) * r_t ** 2 < volume
    # the same nozzle with the older throat: the insert narrows it and raises the area ratio
    assert (5.14 / 2.0) ** 2 * 57.0 == pytest.approx((r_t / 0.0254) ** 2 * 61.0, rel=0.02)


def test_the_two_fuel_stages_and_the_shaft_keep_the_printed_power():
    fuel, mechanical = val1._efficiencies()
    one, two, lox = (rl10.PUMPS[k] for k in ("fuel_stage_1", "fuel_stage_2", "oxidiser"))
    assert min(one.efficiency, two.efficiency) < fuel < max(one.efficiency, two.efficiency)
    assert (one.head + two.head) / fuel == pytest.approx(
        one.head / one.efficiency + two.head / two.efficiency, rel=1e-12)
    assert 1577.8 * mechanical == pytest.approx(645.5 + 700.7 + 529.1 * 12598.0 / 31494.0, rel=1e-12)
    assert lox.speed < one.speed


def test_the_turbopump_inputs_are_the_printed_machines():
    """LIQ-16: speeds and stages of Table 6.1.1; ψ = g H / u² of Tables 2.2.1 and 2.3.1, worked in printed units."""
    pump = val1.stated_inputs()[2].turbopump
    rpm = math.pi / 30.0

    def psi(diameter_in, head_ft, speed_rpm):                              # 32.174 ft/s² is g0
        tip = speed_rpm * rpm * diameter_in / 24.0                         # ft/s
        return 32.17404855643044 * head_ft / tip ** 2

    assert val1.head_coefficient("oxidiser") == pytest.approx(psi(4.20, 1212.0, 12615.0), rel=1e-12)
    assert pump.fuel_head_coefficient == pytest.approx(
        (psi(7.07, 16969.0, 31537.0) + psi(7.07, 17989.0, 31537.0)) / 2.0, rel=1e-12)
    assert (pump.oxidiser_head_coefficient, pump.fuel_head_coefficient) == pytest.approx((0.7296, 0.5942), abs=5e-4)
    assert (pump.oxidiser_speed, pump.fuel_speed, pump.turbine_speed) == pytest.approx(
        (12598.0 * rpm, 31494.0 * rpm, 31494.0 * rpm), rel=1e-15)
    assert (pump.oxidiser_stages, pump.fuel_stages) == (1.0, 2.0)
    assert (pump.oxidiser_inlet_temperature, pump.fuel_inlet_temperature) == pytest.approx(
        (174.7 * 5.0 / 9.0, 38.6 * 5.0 / 9.0), rel=1e-15)
    assert pump.turbine_diameter == pytest.approx(5.90 * 0.0254, rel=1e-15)
    assert (pump.oxidiser_suction_limit, pump.fuel_suction_limit) == (None, None)     # the report prints none
    assert pump.issues() == ()


class StiffLiquid:
    """ρ fixed at each pump's printed inlet density, h = cp T + p/ρ: the pump rows then have a closed form."""

    cp = {"PARAHYDROGEN": 9800.0, "OXYGEN": 1700.0}
    density = {"PARAHYDROGEN": 4.337 * 16.018463373960142, "OXYGEN": 69.07 * 16.018463373960142}

    def evaluate(self, request):
        name, t, p = request.fluid.name, request.temperature, request.pressure
        rho = self.density[name]
        values = {FluidProperty.SPECIFIC_ENTHALPY: self.cp[name] * t + p / rho, FluidProperty.DENSITY: rho,
                  FluidProperty.SPECIFIC_HEAT_CP: self.cp[name]}
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=p, phase=FluidPhase.LIQUID,
            provenance=FluidPropertyProvenance("stiff", "Stiff liquid", library_version="1"), values=values,
            statuses={q: PropertyStatus.AVAILABLE if q in values else PropertyStatus.NOT_REQUESTED
                      for q in FluidProperty}))


def test_each_pump_stage_is_compressed_from_its_own_printed_station():
    """LIQ-16: head, work and exit temperature per stage, from that stage's printed inlet and exit."""
    found = val1._pump_rows(StiffLiquid())
    stages = {"fuel_stage_1": (27.19, 534.8, 38.6, "PARAHYDROGEN"), "fuel_stage_2": (534.8, 1067.3, 47.65, "PARAHYDROGEN"),
              "oxidiser": (39.96, 621.1, 174.7, "OXYGEN")}
    assert set(found) == {f"{kind}:{name}" for name in stages for kind in ("pump_head", "pump_work",
                                                                            "pump_exit_temperature")}
    for name, (p_in, p_out, t_in, fluid) in stages.items():
        ideal = (p_out - p_in) * PSI / StiffLiquid.density[fluid]
        eta = rl10.PUMPS[name].efficiency
        assert found[f"pump_head:{name}"] == (pytest.approx(ideal / 9.80665, rel=1e-12), "m")
        assert found[f"pump_work:{name}"] == (pytest.approx(ideal / eta, rel=1e-12), "J/kg")
        assert found[f"pump_exit_temperature:{name}"] == (
            pytest.approx(t_in * 5.0 / 9.0 + ideal * (1.0 / eta - 1.0) / StiffLiquid.cp[fluid], rel=1e-10), "K")


def test_every_stated_pressure_leads_back_to_a_printed_station():
    requirement, settings, inputs = val1.stated_inputs()
    chamber = requirement.chamber_pressure.value
    assert chamber == pytest.approx(475.5 * PSI)
    fuel, lox = settings["fuel"], settings["oxidiser"]
    # LIQ-10's turbine: inlet at the jacket outlet, exit at chamber plus the fuel injector drop
    assert chamber + fuel.pressure_drop == pytest.approx(580.6 * PSI)
    assert inputs.cooling.inlet_pressure - fuel.loss_values["cooling_jacket_loss"] == pytest.approx(813.8 * PSI)
    assert inputs.cooling.inlet_pressure + fuel.loss_values["feed_line_loss"] == pytest.approx(1067.3 * PSI)
    assert chamber + lox.pressure_drop + lox.loss_values["feed_line_loss"] == pytest.approx(621.1 * PSI)
    assert requirement.burn_time == val1.BURN_TIME and inputs.issues() == ()


def test_the_contour_sum_meets_the_cones_on_a_conical_wall():
    """On two straight cones the frustum sum must reach LIQ-9's own integral, at second order."""
    throat, wall = Throat(0.12, 0.08), 800.0
    angle, contraction, end = math.radians(20.0), 4.0, 20.0
    exact = wall_heat(GAS, throat, wall, contraction_ratio=contraction, converging_half_angle=angle,
                      cylinder_length=0.0, cooled_area_ratio=end, diverging_half_angle=angle).total

    def summed(count: int) -> float:
        def cone(last: float, sign: float) -> list[tuple[float, float]]:
            radii = [1.0 + (math.sqrt(last) - 1.0) * i / count for i in range(count + 1)]
            return [(sign * (r - 1.0) * 0.06 / math.tan(angle), r * r) for r in radii]
        nodes = tuple(sorted(set(cone(contraction, -1.0)) | set(cone(end, 1.0))))
        return val1.contour_heat(GAS, throat, wall, nodes)

    coarse, fine = summed(40) / exact - 1.0, summed(80) / exact - 1.0
    assert abs(fine) < 1e-3 and coarse / fine == pytest.approx(4.0, rel=0.1)


def test_one_frustum_by_hand():
    throat = Throat(0.1, 0.05)
    mach = mach_from_area_ratio(4.0, PerfectGas(GAS.gamma), FlowBranch.SUPERSONIC).value
    area = math.pi * (0.05 + 0.10) * math.hypot(0.2, 0.05)
    mean = 0.5 * (heat_flux(1.0, GAS, throat, 700.0) + heat_flux(mach, GAS, throat, 700.0))
    assert val1.contour_heat(GAS, throat, 700.0, ((0.0, 1.0), (0.2, 4.0))) == pytest.approx(area * mean, rel=1e-12)


def test_the_printed_energy_is_the_jacket_heat_less_the_shaft_loss():
    """LIQ-13 §3.1 on the report's own numbers, worked in its units."""
    loss = (1577.8 - 645.5 - 700.7) * 31494.0 - 529.1 * 12598.0           # lbf in rpm: turbine less pumps
    heat = 7714.2 - loss * math.pi / 30.0 / 12.0 / 778.169                # Btu/s
    per_pound = heat / (6.082 + 30.75)
    assert val1.printed_enthalpy_gain() == pytest.approx(per_pound * 2326.0, rel=1e-6)
    assert 0.0 < loss * math.pi / 30.0 / 12.0 / 778.169 < 0.01 * 7714.2


def test_the_chamber_with_the_printed_energy_and_the_pressure_it_loses(stub_gateway):
    """The stub's gas is 3000 + 100 O/F + dh/cp and its c* 1800 + dh/10^4 (``conftest.py``)."""
    requirement, settings, _inputs = val1.stated_inputs()
    found = val1._injected_rows(val1.chain_basis(requirement, settings), GAS)
    gain = val1.printed_enthalpy_gain()
    assert found["chamber_temperature"] == (pytest.approx(3505.5 + gain / 2050.55, rel=1e-12), "K")
    assert found["characteristic_velocity"] == (pytest.approx(1800.0 + 1e-4 * gain, rel=1e-12), "m/s")
    ((_request, area_ratio, frozen, asked),) = stub_gateway.expansions
    assert (area_ratio, frozen, asked) == (61.0, False, gain)
    # from the face to the nozzle: rho u^2 at the chamber's Mach number, then isentropic
    mach = mach_from_area_ratio(4.27, PerfectGas(1.2), FlowBranch.SUBSONIC).value
    total = 475.5 * PSI * (1.0 + 0.1 * mach ** 2) ** 6.0 / (1.0 + 1.2 * mach ** 2)
    assert found["nozzle_stagnation_pressure"] == (pytest.approx(total, rel=1e-9), "Pa")
    assert total < 475.5 * PSI


def test_the_pumps_are_worked_from_their_own_stations():
    """Torque from dp Q / (eta omega), in printed units, against the runner."""
    found = val1._pump_torques()
    rise = 534.8 - 27.19                                                   # psi
    flow = 6.161 / 4.337 * 1728.0                                          # in^3/s
    torque = rise * flow / 0.5854 / (31494.0 * math.pi / 30.0)             # lbf in
    value, unit = found["pump_torque:fuel_stage_1"]
    assert unit == "N*m" and value == pytest.approx(torque * 0.1129848290276167, rel=1e-9)
    assert set(found) == {f"pump_torque:{name}" for name in rl10.PUMPS}


# --- the run -------------------------------------------------------------------------------------------------------

def test_with_no_fluid_and_no_chamber_only_the_pumps_are_compared(monkeypatch):
    absent = fluids.FluidProviderAvailability(installed=False, label="", library_version="", backend="",
                                              detail="CoolProp is not installed.")
    monkeypatch.setattr(fluids, "availability", lambda: absent)

    def no_chamber(*_args):
        raise val1.ChainRefused("NASA CEA is not installed.")

    out = val1.run_rl10_comparison(basis_for=no_chamber)
    assert {row.key for row in out.relations.rows} == {f"pump_torque:{name}" for name in rl10.PUMPS}
    assert (out.contour, out.record, out.test_heat, out.concept) == (None, None, None, None)
    assert out.refused == ("turbine, jacket and loop: CoolProp is not installed.",
                           "chamber chain: NASA CEA is not installed.")


def test_a_fluid_that_refuses_is_reported_and_does_not_raise():
    class Refusing:
        def evaluate(self, _request):
            raise InputError("outside the envelope")

    def no_chamber(*_args):
        raise val1.ChainRefused("no chamber")

    out = val1.run_rl10_comparison(fluids=Refusing(), basis_for=no_chamber)
    assert out.refused[:2] == ("turbine, jacket and loop: outside the envelope",
                               "pumps of the real propellant: outside the envelope")


def test_the_ideal_fluid_gives_the_closed_form_turbine_jacket_and_loop():
    hydrogen, cp = val1.coolant_fluid("LH2"), IdealHydrogen.cp
    assert hydrogen.name == "PARAHYDROGEN"
    fluid = IdealHydrogen()
    found = {key: value for key, (value, _unit) in val1._fluid_rows(fluid, hydrogen).items()}
    t_in, lb, exponent = 384.2 * 5.0 / 9.0, 0.45359237, UNIVERSAL_GAS_CONSTANT / hydrogen.molar_mass / cp

    def turbine_work(inlet):                                               # J/kg, inlet in psia
        return 0.7353 * cp * t_in * (1.0 - (580.6 / inlet) ** exponent)

    assert found["turbine_specific_work"] == pytest.approx(turbine_work(813.8), rel=1e-6)
    assert found["turbine_exit_temperature"] == pytest.approx(t_in - turbine_work(813.8) / cp, rel=1e-6)
    assert found["turbine_torque"] == pytest.approx(
        6.056 * lb * turbine_work(813.8) / (31494.0 * math.pi / 30.0), rel=1e-6)
    assert found["jacket_exit_temperature"] == pytest.approx(
        57.94 * 5.0 / 9.0 + 7714.2 * 1055.05585262 / (6.082 * lb) / cp, rel=1e-9)
    assert {1026.6, 830.9, 813.8, 580.6} <= fluid.pressures                # the jacket's two ends, the turbine's two

    # the loop: the two pressures differ by the printed losses, and the shaft balances at them
    discharge, inlet = found["pump_discharge_pressure:fuel"] / PSI, found["turbine_inlet_pressure"] / PSI
    assert discharge - inlet == pytest.approx(1067.3 - 813.8, rel=1e-9)
    fuel_efficiency, mechanical = val1._efficiencies()
    per_ft3 = lb / 0.3048 ** 3
    pumps = ((discharge - 27.19) * PSI * 6.161 * lb / (4.337 * per_ft3 * fuel_efficiency)
             + (621.1 - 39.96) * PSI * 30.76 * lb / (69.07 * per_ft3 * 0.6408))
    assert mechanical * 6.056 * lb * turbine_work(inlet) == pytest.approx(pumps, rel=1e-9)


def test_the_tubes_become_a_channel():
    """LIQ-15 §8: two tube walls are one rib, a height is an inside one, and the coolant enters 13 in behind."""
    inch, half = 0.0254, val1.tube_channel(0.5)
    found = val1.tube_channel()
    assert (found.channels, found.rib, found.wall_thickness) == pytest.approx((180.0, 0.026 * inch, 0.013 * inch))
    assert (found.chamber_depth, found.throat_depth, found.end_depth) == pytest.approx(
        (0.394 * inch, 0.274 * inch, 0.684 * inch))
    assert half.throat_depth == pytest.approx(0.137 * inch) and half.rib == found.rib
    _ahead, behind = val1._walls(val1.stated_inputs()[2])
    assert behind.position(found.inlet_area_ratio) == pytest.approx(13.0 * inch, rel=1e-9)
    # the figure's own node: A/At 9.95 at 8.989 in and 20.7 at 16.54 in
    assert 9.95 < found.inlet_area_ratio < 20.7


def test_the_coolant_volume_is_that_of_the_tubes():
    """Every section's width times depth, over the wall, by the trapezoid rule on the wall's own radii."""
    inputs = val1.stated_inputs()[2]
    channel, (ahead, behind) = val1.tube_channel(), val1._walls(inputs)
    rt, end = behind.throat_radius, math.sqrt(61.0)
    chamber = math.sqrt(ahead.contraction_ratio)

    def section(radius, around, outer, depth):
        d = channel.throat_depth + (depth - channel.throat_depth) * (radius / rt - 1.0) / (outer - 1.0)
        return around * d * (2.0 * math.pi * (radius + channel.wall_thickness) / around - channel.rib)

    def over(x0, x1, radius, around, outer, depth, n=20000):
        points = [(x0 + (x1 - x0) * i / n, radius(x0 + (x1 - x0) * i / n)) for i in range(n + 1)]
        return math.fsum(
            math.hypot(b - a, s - r) * 0.5 * (section(r, around, outer, depth) + section(s, around, outer, depth))
            for (a, r), (b, s) in zip(points, points[1:]))

    def cone(x):
        """The upstream arc, then its tangent."""
        arc, s = ahead.arc, min(-x / rt, ahead.arc * math.sin(ahead.half_angle))
        return rt * (1.0 + arc - math.sqrt(arc ** 2 - s * s)
                     + (-x / rt - s) * math.tan(ahead.half_angle))

    inlet = 13.0 * 0.0254
    volume = (ahead.cylinder_length * section(chamber * rt, 180, chamber, channel.chamber_depth)
              + over(ahead.cylinder_length - ahead.length, 0.0, cone, 180, chamber, channel.chamber_depth)
              + over(0.0, inlet, behind.radius, 180, end, channel.end_depth)
              + over(inlet, behind.length, behind.radius, 360, end, channel.end_depth))
    assert val1.coolant_volume(channel, inputs) == pytest.approx(volume, rel=2e-4)
    # it scales with the height, which is how the second reading is made
    assert val1.coolant_volume(val1.tube_channel(0.4), inputs) == pytest.approx(0.4 * volume, rel=2e-4)


@requires_real
def test_the_real_comparison_reports_every_step_and_judges_none():
    out = val1.run_rl10_comparison()
    assert out.refused == () and out.concept is not None
    seen = {row.key for step in (out.relations, out.record) for row in step.rows}
    by_channel = {"jacket_heat", "jacket_pressure_drop", "maximum_wall_temperature"}
    missing = {q.key for q in rl10.RL10A33A_1997.quantities} - seen
    # LIQ-9 has no wall temperature and no loss; its heat may leave the expander short of coolant, and the record then
    # says so and gives no flow
    assert by_channel - {"jacket_heat"} <= missing <= by_channel | {"turbine_flow"}
    assert {row.key for row in out.channel.rows} == {row.key for row in out.channel_volume.rows} == by_channel
    assert by_channel <= {row.key for row in out.record_channel.rows}
    assert out.concept_channel.row("channel.pressure_loss").known and not out.concept.profile
    assert "TN D-4332" in out.concept_channel.row("channel.throat_coefficient").note      # it burns hydrogen
    if "turbine_flow" in missing:
        assert "does not close" in out.concept.row("cycle.turbine_flow").reason
    assert [row.key for row in out.contour.rows] == ["jacket_heat"]
    # LIQ-16: every pump stage on its printed stations, and both pumps of the record with the real propellants
    pumps = {f"{kind}:{name}" for name in rl10.PUMPS for kind in ("pump_head", "pump_work", "pump_exit_temperature")}
    assert pumps <= {row.key for row in out.relations.rows}
    for record in (out.concept, out.concept_channel):
        assert record.schema_version == 9
        for branch in ("oxidiser", "fuel"):
            assert record.row(f"turbopump.isentropic_head.{branch}").known
            assert "CoolProp" in record.row(f"turbopump.inlet_density.{branch}").note
    assert len(out.test_heat.rows) == len(rl10.TEST_MIXTURE_RATIOS)
    for step in (out.relations, out.contour, out.channel, out.channel_volume, out.record, out.record_channel,
                 out.test_heat):
        assert step.verdict == COMPARED
        assert all(math.isfinite(row.observed) and row.observed > 0.0 for row in step.rows)
