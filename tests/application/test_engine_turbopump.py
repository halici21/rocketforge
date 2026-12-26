"""LIQ-16: the turbopump rows of the concept ledger (``LIQ16_TURBOPUMP.md`` §2, §6, §7, §8).

The chain is the LIQ-8 test chain (O2/CH4, 1 MN, 100 bar, a gas generator) with
the stub thermochemistry provider and a stub fluid model: two incompressible
liquids whose saturation lines are known exactly. With them every row has a
closed form, worked here from the record's own cycle rows and the design
document's formulas, not read through the service. The real propellants are
checked once against CoolProp where it is installed; the relations themselves
are verified in ``tests/engineering/test_turbomachinery.py``.
"""

from __future__ import annotations

import json
import math
from dataclasses import fields, replace

import pytest

import test_engine_closed_cycle as closed_tests  # noqa: E402  (same directory)
import test_engine_concept as concept_tests  # noqa: E402
import test_engine_power as power_tests  # noqa: E402

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis import fluid_property_provider as fluids
from rocketforge.application.analysis.engine_turbopump_service import (
    PITCH_LINE_LIMIT,
    TURBOPUMP_FIELD_DISPLAY,
    turbopump_field_display,
)
from rocketforge.core.result import Solution, Status
from rocketforge.engine.concept import (
    TURBOPUMP_GATE,
    TURBOPUMP_ROWS,
    ConceptInputs,
    ConceptRecord,
    RowState,
    turbine_size_rows,
)
from rocketforge.engine.concept_motor import read_concept
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.requirement import CyclePreference, FeedArchitecture, RequirementFormatError
from rocketforge.engine.turbopump import OXIDISER_TURBINE_FIELDS, TURBOPUMP_FIELDS, TurbopumpInputs
from rocketforge.physics.fluids import (
    FluidPhase,
    FluidProperty,
    FluidPropertyProvenance,
    FluidState,
    PropertyStatus,
)

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
G0, BAR, RPM = 9.80665, 1.0e5, math.pi / 30.0
GPM, FT = 231.0 * 0.0254 ** 3 / 60.0, 0.3048
PUMP = TurbopumpInputs(
    oxidiser_speed=12000.0 * RPM, oxidiser_stages=1.0, oxidiser_head_coefficient=0.55,
    oxidiser_inlet_temperature=92.0, oxidiser_suction_limit=40000.0,
    fuel_speed=15000.0 * RPM, fuel_stages=2.0, fuel_head_coefficient=0.6,
    fuel_inlet_temperature=113.0, fuel_suction_limit=40000.0,
    turbine_speed=30000.0 * RPM, turbine_diameter=0.25)
requires_fluids = pytest.mark.skipif(not fluids.availability().is_usable, reason="CoolProp is not installed")


class Liquids:
    """Two incompressible liquids, a little lighter than the injector's: h = cp T + p/ρ, a gas below
    p_v(T) = 1 bar × exp(10 (1 − T_b/T)), a liquid above it. Test numbers, not data."""

    DENSITY = {"OXYGEN": 1120.0, "METHANE": 415.0}          # the LIQ-6 test chain's are 1141.0 and 422.6
    CP = {"OXYGEN": 1700.0, "METHANE": 3500.0}
    BOILING = {"OXYGEN": 90.0, "METHANE": 112.0}

    def __init__(self):
        self.calls = 0

    @classmethod
    def vapour(cls, name, t):
        return BAR * math.exp(10.0 * (1.0 - cls.BOILING[name] / t))

    def evaluate(self, request):
        self.calls += 1
        name, t, p = request.fluid.name, request.temperature, request.pressure
        rho, cp = self.DENSITY[name], self.CP[name]
        values = {FluidProperty.DENSITY: rho, FluidProperty.SPECIFIC_HEAT_CP: cp,
                  FluidProperty.SPECIFIC_ENTHALPY: cp * t + p / rho}
        phase = FluidPhase.GAS if p < self.vapour(name, t) else FluidPhase.LIQUID
        return Solution(status=Status.OK, value=FluidState(
            fluid=request.fluid, temperature=t, pressure=p, phase=phase,
            provenance=FluidPropertyProvenance("stub", "Stub liquids", library_version="1"),
            values=values, statuses={q: PropertyStatus.AVAILABLE if q in values
                                     else PropertyStatus.NOT_REQUESTED for q in FluidProperty}))


@pytest.fixture()
def liquids(monkeypatch):
    there = fluids.FluidProviderAvailability(installed=True, label="Stub liquids",
                                             library_version="1", backend="", detail="")
    stub = Liquids()
    monkeypatch.setattr(fluids, "availability", lambda: there)
    monkeypatch.setattr(fluids, "property_provider", lambda: stub)
    return stub


@pytest.fixture()
def gg(stub_gateway, liquids):
    return concept_tests.chain(power_tests.GG, with_feed=False)


def recorded(c, pump=PUMP, power=power_tests.POWER, **inputs) -> ConceptRecord:
    return concept_tests.record(c, ConceptInputs(power=power, turbopump=pump, **inputs))


def row(r: ConceptRecord, key: str, branch: str = ""):
    return r.row(f"turbopump.{key}" + (f".{branch}" if branch else ""))


def value(r: ConceptRecord, key: str, branch: str = "") -> float:
    found = row(r, key, branch)
    assert found is not None and found.known, (key, branch, found and found.reason)
    return found.value


def cycle(r: ConceptRecord, key: str, branch: str = "") -> float:
    found = r.row(f"cycle.{key}" + (f".{branch}" if branch else ""))
    assert found.known, (key, found.reason)
    return found.value


# =============================================================================
# 1. by hand
# =============================================================================

@pytest.mark.parametrize("branch, fluid", [("oxidiser", "OXYGEN"), ("fuel", "METHANE")])
def test_each_pump_by_hand_from_the_cycle_rows(gg, branch, fluid):
    r = recorded(gg)
    stated = {k: getattr(PUMP, f"{branch}_{k}") for k in ("speed", "stages", "head_coefficient",
                                                          "inlet_temperature", "suction_limit")}
    p_in, rise = cycle(r, "pump_inlet_pressure", branch), cycle(r, "pump_pressure_rise", branch)
    flow, eta = cycle(r, "pump_flow", branch), cycle(r, "pump_efficiency", branch)
    rho, cp = Liquids.DENSITY[fluid], Liquids.CP[fluid]
    omega, z, psi, t_in, limit = (stated[k] for k in ("speed", "stages", "head_coefficient",
                                                      "inlet_temperature", "suction_limit"))
    head = rise / (rho * G0)                                   # the liquid is incompressible
    p_v = Liquids.vapour(fluid, t_in)
    npsh = (p_in - p_v) / (rho * G0)
    q = flow / rho
    stage = head / z
    tip = math.sqrt(G0 * stage / psi)
    expected = {
        "pump_speed": omega, "pump_stages": z, "head_coefficient": psi, "pump_inlet_temperature": t_in,
        "suction_limit": limit, "inlet_density": rho, "vapour_pressure": p_v, "suction_head": npsh,
        "volume_flow": q, "isentropic_head": head, "head_ratio": head / cycle(r, "pump_head", branch),
        "discharge_temperature": t_in + G0 * head * (1.0 / eta - 1.0) / cp, "stage_head": stage,
        "specific_speed": (omega / RPM) * math.sqrt(q / GPM) / (stage / FT) ** 0.75,
        "specific_speed_si": omega * math.sqrt(q) / (G0 * stage) ** 0.75,
        "tip_speed": tip, "impeller_diameter": 2.0 * tip / omega,
        "suction_specific_speed": (omega / RPM) * math.sqrt(q / GPM) / (npsh / FT) ** 0.75,
        "speed_limit": limit * (npsh / FT) ** 0.75 / math.sqrt(q / GPM) * RPM,
        "pump_torque": cycle(r, "pump_power", branch) / omega,
        "gear_ratio": PUMP.turbine_speed / omega,
    }
    assert {k: value(r, k, branch) for k in expected} == pytest.approx(expected, rel=1e-9)
    # the balance takes the injector's density, the stub its own: the ratio is theirs
    injector = {"OXYGEN": 1141.0, "METHANE": 422.6}[fluid]
    assert value(r, "head_ratio", branch) == pytest.approx(injector / rho, rel=1e-9)
    for key in ("pump_speed", "pump_stages", "head_coefficient", "pump_inlet_temperature", "suction_limit"):
        assert row(r, key, branch).state is S
    assert row(r, "isentropic_head", branch).source == TURBOPUMP_GATE
    assert row(r, "inlet_density", branch).note == "Stub liquids 1"
    assert "Stub liquids 1" in row(r, "vapour_pressure", branch).note
    assert "SP-8052 p. 13" in row(r, "suction_head", branch).note


def test_the_turbine_by_hand_and_its_velocity_ratio_from_sp8107_eq24(gg):
    r = recorded(gg)
    power, flow, eta = cycle(r, "turbine_power"), cycle(r, "turbine_flow"), cycle(r, "turbine_efficiency")
    u = PUMP.turbine_speed * PUMP.turbine_diameter / 2.0
    # the gas-generator turbine of LIQ-8 is an ideal gas: its isentropic drop from its own rows
    cp, gamma, t = cycle(r, "turbine_gas_cp"), cycle(r, "turbine_gas_gamma"), cycle(r, "turbine_gas_temperature")
    drop = cp * t * (1.0 - cycle(r, "turbine_pressure_ratio") ** (-(gamma - 1.0) / gamma))
    c0 = math.sqrt(2.0 * drop)
    assert value(r, "pitch_line_velocity") == pytest.approx(u, rel=1e-14)
    assert value(r, "spouting_velocity") == pytest.approx(c0, rel=1e-9)
    assert value(r, "spouting_velocity") == pytest.approx(math.sqrt(2.0 * power / (flow * eta)), rel=1e-12)
    assert value(r, "velocity_ratio") == pytest.approx(u / c0, rel=1e-9)
    assert value(r, "turbine_torque") == pytest.approx(power / PUMP.turbine_speed, rel=1e-14)
    assert (value(r, "turbine_speed"), value(r, "turbine_diameter")) == (PUMP.turbine_speed, 0.25)
    ratio = u / c0
    kind = ("two-row velocity-compounded" if ratio < 0.2 else
            "two-stage pressure-compounded" if ratio < 0.34 else "reaction")
    assert row(r, "velocity_ratio").note == f"NASA SP-8107 p. 46 uses a {kind} turbine at this ratio"


def test_the_rows_in_the_tables_order_and_nothing_else_moves(gg):
    plain, pumped = power_tests.recorded(gg), recorded(gg)
    keys = [(k, b) for k, _l, _u, branched in TURBOPUMP_ROWS + turbine_size_rows(False)
            for b in (("oxidiser", "fuel") if branched else ("",))]
    assert [(x.key, x.branch) for x in pumped.rows_of("turbopump")] == keys
    assert {x.id for x in pumped.rows_of("turbopump")} == {x.id for x in pumped.rows if x.group == "turbopump"}
    others = [x for x in pumped.rows if x.group != "turbopump"]
    assert others == list(plain.rows)
    assert pumped.schema_version == 9 and plain.schema_version < 9
    assert all(x.state in (S, C) for x in pumped.rows_of("turbopump"))


def test_one_record_reads_each_state_once_per_step(gg, liquids):
    recorded(gg)
    first = liquids.calls
    recorded(gg)
    assert liquids.calls == 2 * first
    # Newton converges in one step on the stub; a vapour-pressure search is about 70 states
    assert 2 * (24 * 4 + 2) < first < 2 * (24 * 4 * 3 + 200)


# =============================================================================
# 2. what is missing, refused or not used
# =============================================================================

def test_nothing_stated_writes_no_row_and_reads_no_fluid(gg, liquids, monkeypatch):
    from rocketforge.application.analysis import engine_agreement_service as agreement

    monkeypatch.setattr(agreement, "coolant_fluid", lambda _propellant: None)    # V1's rows read it for themselves
    r = recorded(gg, TurbopumpInputs())
    assert r.rows_of("turbopump") == () and r.schema_version < 9 and liquids.calls == 0


@pytest.mark.parametrize("missing, branch, opened, words", [
    ("fuel_speed", "fuel", ["specific_speed", "impeller_diameter", "pump_torque",
                            "suction_specific_speed", "gear_ratio"], "shaft speed not stated"),
    ("fuel_stages", "fuel", ["stage_head", "isentropic_head", "head_ratio", "tip_speed", "suction_head"],
     "number of stages not stated"),
    ("oxidiser_head_coefficient", "oxidiser", ["tip_speed", "impeller_diameter"], "head coefficient not stated"),
    ("oxidiser_inlet_temperature", "oxidiser", ["inlet_density", "vapour_pressure", "suction_head",
                                                 "isentropic_head", "volume_flow"],
     "pump inlet temperature not stated"),
    ("fuel_suction_limit", "fuel", ["speed_limit"], "suction specific speed limit not stated"),
    ("turbine_speed", "fuel", ["gear_ratio"], "turbine speed not stated"),
])
def test_each_missing_input_opens_only_what_needs_it_and_is_named(gg, missing, branch, opened, words):
    r = recorded(gg, replace(PUMP, **{missing: None}))
    for key in opened:
        assert row(r, key, branch).state is U, key
        assert words in row(r, key, branch).reason, (key, row(r, key, branch).reason)
    other = "fuel" if branch == "oxidiser" else "oxidiser"
    if missing != "turbine_speed":
        assert all(x.state is not U for x in r.rows_of("turbopump") if x.branch == other)


def test_a_missing_turbine_input_opens_the_turbines_rows(gg):
    r = recorded(gg, replace(PUMP, turbine_diameter=None))
    assert row(r, "turbine_diameter").reason == "not stated"
    for key in ("pitch_line_velocity", "velocity_ratio"):
        assert row(r, key).state is U and row(r, key).reason == "turbine mean diameter not stated"
    assert row(r, "spouting_velocity").known and row(r, "turbine_torque").known


def test_a_power_balance_that_is_open_opens_the_rows_that_need_it(gg):
    r = recorded(gg, power=replace(power_tests.POWER, fuel_pump_efficiency=None))
    for key in ("isentropic_head", "discharge_temperature", "pump_torque"):
        assert row(r, key, "fuel").state is U, key
    assert "no pump efficiency in the power balance" in row(r, "isentropic_head", "fuel").reason
    assert row(r, "inlet_density", "oxidiser").known
    assert row(r, "spouting_velocity").state is U


def test_a_propellant_that_boils_at_the_inlet_is_refused_with_the_models_words(gg):
    r = recorded(gg, replace(PUMP, fuel_inlet_temperature=140.0))     # p_v(140 K) = 7.4 bar > 3 bar
    reason = row(r, "isentropic_head", "fuel").reason
    assert row(r, "isentropic_head", "fuel").state is U and "reaches the pump as a gas" in reason
    assert row(r, "suction_head", "fuel").state is U
    assert row(r, "isentropic_head", "oxidiser").known


def test_no_fluid_model_opens_the_fluid_rows_and_says_why(gg, monkeypatch):
    gone = fluids.FluidProviderAvailability(installed=False, label="", library_version="", backend="",
                                            detail="CoolProp is not installed here")
    monkeypatch.setattr(fluids, "availability", lambda: gone)
    r = recorded(gg)
    for key in ("inlet_density", "vapour_pressure", "isentropic_head", "suction_head", "specific_speed"):
        assert row(r, key, "fuel").state is U and "CoolProp is not installed here" in row(r, key, "fuel").reason
    assert row(r, "pump_torque", "fuel").known and row(r, "velocity_ratio").known


def test_a_propellant_without_a_fluid_model_is_named(gg, monkeypatch):
    from rocketforge.application.analysis import engine_turbopump_service as turbopump

    monkeypatch.setattr(turbopump, "coolant_fluid", lambda name: None)
    r = recorded(gg)
    assert row(r, "inlet_density", "fuel").reason == "no fluid model for LCH4"
    assert row(r, "inlet_density", "oxidiser").reason == "no fluid model for LOX"


@pytest.mark.parametrize("feed, cycle", [(FeedArchitecture.PRESSURE_FED, None),
                                         (FeedArchitecture.PUMP_FED, CyclePreference.AUTO)])
def test_an_engine_without_a_modelled_cycle_ignores_the_turbopump(stub_gateway, liquids, feed, cycle):
    c = concept_tests.chain(replace(power_tests.GG, feed=feed, cycle=cycle), with_feed=False)
    basis, _ = concept_tests.resolve(c)
    inputs = ConceptInputs(turbopump=PUMP)
    assert service.effective_inputs(basis, inputs).turbopump == TurbopumpInputs()
    assert service.record_concept(basis, service.effective_inputs(basis, inputs)).rows_of("turbopump") == ()
    assert turbopump_field_display(service.balanced_cycle(basis)) == ()


# =============================================================================
# 3. full flow: two turbines, each geared to its own pump
# =============================================================================

def test_full_flow_has_a_turbine_each_side(stub_gateway, liquids):
    c = closed_tests.chain(closed_tests.FULL)
    pump = replace(PUMP, oxidiser_turbine_speed=12000.0 * RPM, oxidiser_turbine_diameter=0.2)
    r = closed_tests.recorded(c, closed_tests.TWO, turbopump=pump)
    keys = [(k, b) for k, _l, _u, branched in TURBOPUMP_ROWS + turbine_size_rows(True)
            for b in (("oxidiser", "fuel") if branched else ("",))]
    assert [(x.key, x.branch) for x in r.rows_of("turbopump")] == keys
    assert value(r, "gear_ratio", "oxidiser") == pytest.approx(1.0, rel=1e-15)
    assert value(r, "gear_ratio", "fuel") == pytest.approx(30000.0 / 15000.0, rel=1e-15)
    assert codes(r) == []
    fast = closed_tests.recorded(c, closed_tests.TWO, turbopump=replace(pump, oxidiser_turbine_diameter=1.0))
    assert value(fast, "pitch_line_velocity", "oxidiser") > PITCH_LINE_LIMIT > value(fast, "pitch_line_velocity", "fuel")
    assert codes(fast) == ["TURBINE_PITCH_LINE_ABOVE_LIMIT"]
    for side, speed, diameter in (("oxidiser", 12000.0 * RPM, 0.2), ("fuel", 30000.0 * RPM, 0.25)):
        power, flow, eta = (cycle(r, key, side) for key in ("turbine_power", "turbine_flow", "turbine_efficiency"))
        assert value(r, "pitch_line_velocity", side) == pytest.approx(speed * diameter / 2.0, rel=1e-14)
        assert value(r, "turbine_torque", side) == pytest.approx(power / speed, rel=1e-14)
        assert value(r, "spouting_velocity", side) == pytest.approx(math.sqrt(2.0 * power / (flow * eta)),
                                                                    rel=1e-12)


def test_the_second_turbine_is_the_full_flow_cycles_only(stub_gateway, liquids):
    pump = replace(PUMP, oxidiser_turbine_speed=1.0, oxidiser_turbine_diameter=1.0)
    for cycle_choice in (CyclePreference.GAS_GENERATOR, CyclePreference.EXPANDER,
                         CyclePreference.STAGED_COMBUSTION):
        used = pump.used_by(cycle_choice)
        assert (used.oxidiser_turbine_speed, used.oxidiser_turbine_diameter) == (None, None)
        assert {k for k, *_r in turbopump_field_display(cycle_choice)} == {
            f for f, *_r in TURBOPUMP_FIELDS if f not in OXIDISER_TURBINE_FIELDS}
    assert pump.used_by(CyclePreference.FULL_FLOW_STAGED_COMBUSTION) == pump
    assert [k for k, *_r in turbopump_field_display(CyclePreference.FULL_FLOW_STAGED_COMBUSTION)] == [
        f for f, *_r in TURBOPUMP_FIELDS]


# =============================================================================
# 4. warnings, the record, the page's fields
# =============================================================================

def codes(r: ConceptRecord) -> list[str]:
    return [w.code for w in service.turbopump_warnings(r)]


def test_warnings_come_from_the_rows_at_the_sources_values(gg):
    r = recorded(gg)
    assert codes(r) == []
    suction = value(r, "suction_specific_speed", "fuel")
    tight = recorded(gg, replace(PUMP, fuel_suction_limit=suction * 0.999))
    assert codes(tight) == ["PUMP_SUCTION_ABOVE_LIMIT"]
    assert f"limit of {suction * 0.999:,.0f}" in service.turbopump_warnings(tight)[0].message
    assert codes(recorded(gg, replace(PUMP, fuel_suction_limit=suction * 1.001))) == []

    def at(**changes):
        rows = tuple(replace(x, value=changes[x.id]) if x.id in changes else x for x in r.rows)
        return codes(replace(r, rows=rows))

    assert at(**{"turbopump.specific_speed.oxidiser": 450.0}) == []
    assert at(**{"turbopump.specific_speed.oxidiser": 449.9}) == ["PUMP_SPECIFIC_SPEED_UNPROVEN"]
    assert at(**{"turbopump.specific_speed.fuel": 2100.1}) == ["PUMP_SPECIFIC_SPEED_UNPROVEN"]
    assert PITCH_LINE_LIMIT == pytest.approx(548.64, abs=1e-12)
    assert at(**{"turbopump.pitch_line_velocity": 548.64}) == []
    assert at(**{"turbopump.pitch_line_velocity": 548.65}) == ["TURBINE_PITCH_LINE_ABOVE_LIMIT"]


@pytest.mark.parametrize("branch", ["fuel", "oxidiser"])
def test_a_coolant_colder_than_its_pump_delivers_it_is_a_warning(gg, branch):
    delivered = value(recorded(gg), "discharge_temperature", branch)
    assert delivered > getattr(PUMP, f"{branch}_inlet_temperature")
    for step, expected in ((-1.1, ["COOLANT_INLET_BELOW_PUMP_DISCHARGE"]), (-0.9, []), (30.0, [])):
        cooling = CoolingInputs(coolant=branch, inlet_temperature=delivered + step)
        assert codes(recorded(gg, cooling=cooling)) == expected, step
    # no turbopump inputs, no discharge temperature, no check
    bare = concept_tests.record(gg, ConceptInputs(power=power_tests.POWER, cooling=CoolingInputs(
        coolant=branch, inlet_temperature=50.0)))
    assert service.turbopump_warnings(bare) == ()


def test_version_nine_round_trips_and_a_hand_edit_is_refused(gg):
    r = recorded(gg)
    payload = json.loads(r.to_json())
    assert payload["version"] == r.schema_version == 9
    assert payload["inputs"]["turbopump"] == PUMP.to_dict()
    back = ConceptRecord.from_json(r.to_json())
    assert back == r and service.turbopump_warnings(back) == service.turbopump_warnings(r)
    with pytest.raises(RequirementFormatError, match="content is version 9, not 8"):
        ConceptRecord.from_dict(dict(payload, version=8))
    edited = json.loads(r.to_json())
    edited["inputs"]["turbopump"]["fuel_speed"] += 1.0
    with pytest.raises(RequirementFormatError, match="fingerprint"):
        ConceptRecord.from_dict(edited)
    payload["inputs"]["turbopump"]["fuel_rpm"] = 1.0
    with pytest.raises(RequirementFormatError, match="unknown turbopump inputs"):
        ConceptRecord.from_dict(payload)


def test_the_vehicle_side_reads_a_version_nine_record(gg):
    inputs = {"engine_mass": concept_tests.INPUTS.engine_mass, "mass_basis": concept_tests.INPUTS.mass_basis}
    new = read_concept(recorded(gg, **inputs).to_dict())
    old = read_concept(recorded(gg, TurbopumpInputs(), **inputs).to_dict())
    assert replace(old, fingerprint=new.fingerprint) == new


def test_an_edited_turbopump_input_makes_the_concept_stale(gg):
    basis, issues = concept_tests.resolve(gg)
    inputs = ConceptInputs(power=power_tests.POWER, turbopump=PUMP)
    r = service.record_concept(basis, service.effective_inputs(basis, inputs))
    assert service.stale_reasons(r, basis, issues, inputs) == []
    moved = replace(inputs, turbopump=replace(PUMP, fuel_head_coefficient=0.61))
    assert service.stale_reasons(r, basis, issues, moved) == ["a stated input on this page changed"]


@pytest.mark.parametrize("key", [f.name for f in fields(TurbopumpInputs)])
@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_an_input_outside_its_domain_cannot_be_recorded(key, bad):
    issues = ConceptInputs(turbopump=replace(PUMP, **{key: bad})).issues()
    assert [(code, name) for code, name, _m in issues] == [("TURBOPUMP_INPUT_INVALID", key)]


def test_stages_are_whole():
    for stages, ok in ((1.0, True), (3.0, True), (1.5, False), (0.5, False)):
        assert (TurbopumpInputs(fuel_stages=stages).issues() == ()) is ok
    message = TurbopumpInputs(oxidiser_stages=2.5).issues()[0][2]
    assert message == "The oxidiser pump number of stages must be a whole number, 1 or above."


def test_the_inputs_round_trip_and_an_empty_set_writes_nothing():
    assert TurbopumpInputs().to_dict() == {} and TurbopumpInputs().empty
    assert TurbopumpInputs.from_dict(PUMP.to_dict()) == PUMP
    assert "turbopump" not in ConceptInputs().to_dict()
    with pytest.raises(ValueError, match="unknown turbopump inputs"):
        TurbopumpInputs.from_dict({"speed": 1.0})


def test_the_pages_fields_are_the_inputs_in_page_units():
    assert [k for k, *_r in TURBOPUMP_FIELD_DISPLAY] == [f for f, *_r in TURBOPUMP_FIELDS]
    units = {k: (u, s) for k, _l, u, s, _st in TURBOPUMP_FIELD_DISPLAY}
    assert units["fuel_speed"] == ("rpm", RPM) and units["turbine_diameter"] == ("mm", 1.0e-3)
    assert units["oxidiser_suction_limit"] == ("rpm, gpm, ft", 1.0) and units["fuel_stages"] == ("", 1.0)


def test_the_ledger_shows_rpm_and_millimetres(gg):
    r = recorded(gg)
    assert service.display_unit(row(r, "pump_speed", "fuel")) == "rpm"
    assert service.display_value(row(r, "pump_speed", "fuel")) == "15,000"
    assert service.display_value(row(r, "turbine_diameter")) == "250.0"
    assert service.display_unit(row(r, "impeller_diameter", "fuel")) == "mm"
    assert service.display_unit(row(r, "volume_flow", "fuel")) == "L/s"
    assert service.display_unit(row(r, "pump_torque", "fuel")) == "N·m"


# =============================================================================
# 5. the real propellants
# =============================================================================

@requires_fluids
def test_the_real_propellants_through_coolprop(stub_gateway):
    c = concept_tests.chain(power_tests.GG, with_feed=False)
    r = recorded(c)
    for branch in ("oxidiser", "fuel"):
        assert all(x.state in (S, C) for x in r.rows_of("turbopump") if x.branch == branch), [
            (x.key, x.reason) for x in r.rows_of("turbopump") if x.state is U]
        assert "CoolProp" in row(r, "inlet_density", branch).note
        # a liquid is a little compressible: the real head is within a few percent of the balance's
        assert 0.9 < value(r, "head_ratio", branch) < 1.1
        assert value(r, "head_ratio", branch) == pytest.approx(
            value(r, "isentropic_head", branch) / cycle(r, "pump_head", branch), rel=1e-12)
        assert value(r, "discharge_temperature", branch) > getattr(PUMP, f"{branch}_inlet_temperature")
    # the fuel pump's two stages: the record is two compressions in a row, not one over the whole rise
    from rocketforge.application.analysis.fluid_property_provider import property_provider
    from rocketforge.engineering.heat_transfer import coolant_fluid
    from rocketforge.engineering.power_cycle import fluid_compression

    def pump(stages):
        return fluid_compression(property_provider(), coolant_fluid("LCH4"),
                                 inlet_temperature=PUMP.fuel_inlet_temperature,
                                 inlet_pressure=cycle(r, "pump_inlet_pressure", "fuel"),
                                 discharge_pressure=cycle(r, "pump_inlet_pressure", "fuel")
                                 + cycle(r, "pump_pressure_rise", "fuel"),
                                 efficiency=cycle(r, "pump_efficiency", "fuel"), stages=stages)

    two, one = pump(2), pump(1)
    assert value(r, "isentropic_head", "fuel") == pytest.approx(two.isentropic_work / G0, rel=1e-12)
    assert value(r, "discharge_temperature", "fuel") == pytest.approx(two.discharge_temperature, rel=1e-12)
    assert abs(two.isentropic_work / one.isentropic_work - 1.0) > 1e-4
