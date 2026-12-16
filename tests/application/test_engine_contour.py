"""LIQ-14: the nozzle-contour rows of the concept ledger (``LIQ14_NOZZLE_CONTOUR.md`` §6, §7).

The chain is the LIQ-7 test chain with the stub provider. Expected values are
worked here from the upstream records with the design document's formulas.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest

import test_engine_concept as concept_tests  # noqa: E402  (same directory)
import test_injector as injector_tests  # noqa: E402

from rocketforge.application.analysis import engine_concept_service as service
from rocketforge.application.analysis.engine_contour_service import (
    CONTOUR_FIELD_DISPLAY,
    contour_field_display,
)
from rocketforge.application.analysis.engine_cooling_service import cooling_field_display
from rocketforge.engine.concept import CONTOUR_ROWS, ConceptInputs, ConceptRecord, RowState
from rocketforge.engine.concept_motor import read_concept
from rocketforge.engine.contour import CONTOUR_FIELDS, ContourInputs
from rocketforge.engine.cooling import CoolingInputs
from rocketforge.engine.envelope import EnvelopeInputs, NozzleShape
from rocketforge.engine.requirement import RequirementFormatError
from rocketforge.engineering.heat_transfer import HotGas, Throat, heat_flux
from rocketforge.engineering.nozzle_contour import bell_wall, conical_wall, march_nozzle
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio

S, C, U, NA = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED, RowState.NOT_APPLICABLE
DEG = math.pi / 180.0
BELL = EnvelopeInputs(shape=NozzleShape.BELL, bell_fraction=0.8, forward_length=0.35)
CONE = EnvelopeInputs(shape=NozzleShape.CONICAL, nozzle_half_angle=15.0 * DEG,
                      forward_length=0.35)
CONTOUR = ContourInputs(upstream_radius=1.0, downstream_radius=0.4, initial_angle=30.0 * DEG,
                        exit_angle=8.5 * DEG)
SHARP = ContourInputs(upstream_radius=0.0, downstream_radius=0.0)
COOLING = CoolingInputs(wall_temperature=800.0, throat_curvature=0.8, cooled_area_ratio=6.0,
                        diverging_half_angle=15.0 * DEG, coolant="fuel", coolant_share=1.0,
                        inlet_temperature=120.0, coolant_cp=3500.0)


@pytest.fixture()
def engine(stub_gateway):
    return concept_tests.chain(with_feed=False)


def recorded(c, contour=CONTOUR, envelope=BELL, cooling=COOLING, **inputs) -> ConceptRecord:
    return concept_tests.record(c, ConceptInputs(contour=contour, envelope=envelope,
                                                 cooling=cooling, **inputs))


def row(r, key):
    found = r.row(key if "." in key else f"contour.{key}")
    assert found is not None, key
    return found


def value(r, key):
    assert row(r, key).known, (key, row(r, key).reason)
    return row(r, key).value


def gamma(c):
    point = c.sizing.definition.point
    return c.trade.candidate(injector_tests.KEY).metrics[f"gamma_{point.gamma_basis}"]


def codes(r):
    return [w.code for w in service.contour_warnings(r)]


# ===========================================================================
# by hand
# ===========================================================================

def test_the_rows_of_a_bell_from_the_upstream_records(engine):
    r = recorded(engine, eta_cf=0.95)
    q, at = engine.sizing.quantities, engine.sizing.quantities["throat_area"]
    rt, eps = q["throat_diameter"] / 2.0, q["area_ratio"]
    chamber, geometry = engine.sizing.definition.point.chamber_pressure, engine.geometry.quantities
    # the arc of R_u = R_t takes its volume from the cylinder: integrate arc less cone by hand
    beta = geometry["converging_half_angle"]
    rc = math.sqrt(geometry["contraction_ratio"])
    joint_x, joint_r = math.sin(beta), 2.0 - math.cos(beta)
    n, arc = 20_000, 0.0
    for i in range(n):
        x = joint_x * (i + 0.5) / n
        arc += (2.0 - math.sqrt(1.0 - x * x)) ** 2 * joint_x / n
    cone = (rc - joint_r) / math.tan(beta)
    solid = math.pi * (arc + cone * (rc * rc + rc * joint_r + joint_r ** 2) / 3.0)
    cylinder = (geometry["chamber_volume"] / rt ** 3 - solid) / (math.pi * rc * rc) * rt
    assert value(r, "cylinder_length") == pytest.approx(cylinder, rel=1e-8)
    assert value(r, "cylinder_length") < geometry["cylinder_length"]
    face = cylinder + rt * (cone + joint_x)
    assert value(r, "injector_to_throat_length") == pytest.approx(face, rel=1e-8)
    # the nozzle, through the geometry and the flow that test_nozzle_contour.py verifies
    wall = bell_wall(rt, eps, 0.8, 0.4, 30.0 * DEG, 8.5 * DEG)
    assert value(r, "nozzle_wall_area") == pytest.approx(wall.wall_area(), rel=1e-12)
    unit = bell_wall(1.0, eps, 0.8, 0.4, 30.0 * DEG, 8.5 * DEG)
    flow = march_nozzle(PerfectGas(gamma(engine)), unit.radius, unit.slope, unit.length)
    cf = q["thrust_coefficient"]
    efficiency = value(r, "divergence_efficiency")
    assert efficiency == pytest.approx(1.0 - flow.loss / cf, rel=1e-9)
    assert 0.97 < efficiency < 1.0
    assert value(r, "other_cf_efficiency") == pytest.approx(0.95 / efficiency, rel=1e-12)
    assert value(r, "exit_wall_pressure") == pytest.approx(flow.exit_wall_pressure * chamber,
                                                           rel=1e-8)
    assert value(r, "lowest_wall_pressure") <= value(r, "exit_wall_pressure")
    assert f"{flow.efficiency:.4f} in vacuum" in row(r, "divergence_efficiency").note
    for key, want in (("upstream_radius", 1.0), ("downstream_radius", 0.4),
                      ("initial_angle", 30.0 * DEG), ("exit_angle", 8.5 * DEG)):
        assert value(r, key) == want and row(r, key).state is S
    rows = r.rows_of("contour")
    assert [(x.key, x.label, x.unit) for x in rows] == list(CONTOUR_ROWS)
    assert {x.source for x in rows} == {"LIQ-14"} and all(x.known for x in rows)
    # the lengths of the envelope are the contour's
    assert value(r, "mass.nozzle_length") == pytest.approx(wall.length, rel=1e-14)
    assert value(r, "mass.engine_length") == pytest.approx(0.35 + face + wall.length, rel=1e-8)
    assert "LIQ-14 contour" in row(r, "mass.nozzle_length").note
    assert at == pytest.approx(math.pi * rt ** 2, rel=1e-12)


def test_the_divergence_loss_is_the_same_cf_at_every_ambient(engine):
    """λ is a ratio at the design ambient; the Cf it takes off does not depend on it."""
    r = recorded(engine)
    note = row(r, "divergence_efficiency").note
    vacuum = float(note.split(" in vacuum")[0].split()[-1])
    cf = engine.sizing.quantities["thrust_coefficient"]
    point = engine.sizing.definition.point
    cf_vacuum = cf + (point.ambient_pressure / point.chamber_pressure
                      * engine.sizing.quantities["area_ratio"])
    assert point.ambient_pressure > 0.0                    # else this test says nothing
    assert (1.0 - value(r, "divergence_efficiency")) * cf == pytest.approx(
        (1.0 - vacuum) * cf_vacuum, abs=1e-4)


def test_a_cone_has_one_angle_and_its_arc_makes_it_longer(engine):
    r = recorded(engine, envelope=CONE)
    q = engine.sizing.quantities
    rt, eps = q["throat_diameter"] / 2.0, q["area_ratio"]
    length = rt * ((math.sqrt(eps) - 1.0) / math.tan(15.0 * DEG) + 0.4 * math.tan(7.5 * DEG))
    assert value(r, "mass.nozzle_length") == pytest.approx(length, rel=1e-12)
    for key in ("initial_angle", "exit_angle"):
        assert row(r, key).state is NA and row(r, key).reason == "conical nozzle"
    assert r.inputs.contour == replace(CONTOUR, initial_angle=None, exit_angle=None)
    assert "(1 + cos α)/2 = 0.9830" in row(r, "divergence_efficiency").note


def test_the_heat_load_is_taken_over_this_wall(engine):
    """By a plain sum over the wall's own radius(x), the flux being LIQ-9's."""
    r = recorded(engine)
    q, point = engine.sizing.quantities, engine.sizing.definition.point
    metrics, g = engine.trade.candidate(injector_tests.KEY).metrics, gamma(engine)
    gas = HotGas(point.chamber_pressure, metrics["chamber_temperature"],
                 q["characteristic_velocity"], g, value(r, "cooling.gas_viscosity"),
                 value(r, "cooling.gas_cp"), value(r, "cooling.gas_prandtl"))
    rt, dt = q["throat_diameter"] / 2.0, q["throat_diameter"]
    throat = Throat(dt, 0.8 * rt)

    def total(points, branch):
        heat = area = 0.0
        for (x0, r0), (x1, r1) in zip(points, points[1:]):
            mean, ds = 0.5 * (r0 + r1), math.hypot(x1 - x0, r1 - r0)
            mach = mach_from_area_ratio((mean / rt) ** 2, PerfectGas(g), branch).value
            piece = 2.0 * math.pi * mean * ds
            heat, area = heat + heat_flux(float(mach), gas, throat, 800.0) * piece, area + piece
        return heat, area

    wall = bell_wall(rt, q["area_ratio"], 0.8, 0.4, 30.0 * DEG, 8.5 * DEG)
    low, high = 0.0, wall.length
    for _ in range(60):                                        # where A/At is 6
        mid = 0.5 * (low + high)
        low, high = (mid, high) if wall.radius(mid) < rt * math.sqrt(6.0) else (low, mid)
    behind = [(high * (i / 1500) ** 2, wall.radius(high * (i / 1500) ** 2)) for i in range(1501)]
    beta, rc = 25.0 * DEG, math.sqrt(engine.geometry.quantities["contraction_ratio"])
    assert engine.geometry.quantities["converging_half_angle"] == pytest.approx(beta)
    jx, jr = math.sin(beta), 2.0 - math.cos(beta)
    end = jx + (rc - jr) / math.tan(beta)
    xs = [end * (i / 1500) ** 2 for i in range(1501)]
    ahead = [(rt * x, rt * (2.0 - math.sqrt(1.0 - x * x) if x < jx
                            else jr + (x - jx) * math.tan(beta))) for x in xs]
    (q1, a1), (q2, a2) = total(behind, FlowBranch.SUPERSONIC), total(ahead, FlowBranch.SUBSONIC)
    a3 = 2.0 * math.pi * rt * rc * value(r, "cylinder_length")
    assert value(r, "cooling.cooled_wall_area") == pytest.approx(a1 + a2 + a3, rel=1e-5)
    assert value(r, "cooling.heat_load") == pytest.approx(
        q1 + q2 + a3 * value(r, "cooling.chamber_heat_flux"), rel=1e-4)
    # and the rows that follow from it follow the new one
    assert value(r, "cooling.coolant_temperature_rise") == pytest.approx(
        value(r, "cooling.heat_load") / (value(r, "cooling.coolant_flow") * 3500.0), rel=1e-12)
    assert value(r, "closure.jacket_heat_returned") == value(r, "cooling.heat_load")


def test_sharp_edges_and_a_cone_are_liq9_and_liq11_again(engine):
    """The limit of §4: with both radii 0 the contour is the older cylinder and cones."""
    new = recorded(engine, SHARP, CONE)
    old = recorded(engine, ContourInputs(), CONE)
    for key in ("cooling.cooled_wall_area", "cooling.heat_load", "cooling.chamber_heat_flux",
                "mass.nozzle_length", "mass.engine_length",
                "cooling.coolant_outlet_temperature"):
        assert value(new, key) == pytest.approx(value(old, key), rel=1e-8), key
    assert value(new, "cylinder_length") == pytest.approx(
        engine.geometry.quantities["cylinder_length"], rel=1e-12)


def test_a_wall_cooled_to_the_throat_needs_no_nozzle(engine):
    r = recorded(engine, replace(CONTOUR, downstream_radius=None),
                 cooling=replace(COOLING, cooled_area_ratio=1.0))
    assert value(r, "cooling.cooled_wall_area") == pytest.approx(
        value(r, "chamber_wall_area"), rel=1e-12)
    assert row(r, "nozzle_wall_area").state is U
    whole = recorded(engine, cooling=replace(
        COOLING, cooled_area_ratio=engine.sizing.quantities["area_ratio"]))
    assert value(whole, "cooling.cooled_wall_area") == pytest.approx(
        value(whole, "chamber_wall_area") + value(whole, "nozzle_wall_area"), rel=1e-9)


# ===========================================================================
# what is missing is named, and nothing falls back
# ===========================================================================

CHAMBER = {"cylinder_length", "injector_to_throat_length", "chamber_wall_area"}
NOZZLE = {"nozzle_wall_area", "divergence_efficiency", "other_cf_efficiency",
          "lowest_wall_pressure", "exit_wall_pressure"}


@pytest.mark.parametrize("change, envelope, own, open_rows, why", [
    ({"upstream_radius": None}, BELL, "upstream_radius", CHAMBER,
     "wall radius ahead of the throat not stated"),
    ({"downstream_radius": None}, BELL, "downstream_radius", NOZZLE,
     "wall radius behind the throat not stated"),
    ({"initial_angle": None}, BELL, "initial_angle", NOZZLE, "initial wall angle not stated"),
    ({"exit_angle": None}, BELL, "exit_angle", NOZZLE, "exit wall angle not stated"),
    ({}, replace(BELL, bell_fraction=None), None, NOZZLE, "bell length not stated"),
    ({}, replace(CONE, nozzle_half_angle=None), None, NOZZLE, "nozzle half-angle not stated"),
])
def test_each_missing_input_opens_its_rows_and_the_heat_load(engine, change, envelope, own,
                                                             open_rows, why):
    r = recorded(engine, replace(CONTOUR, **change), envelope, eta_cf=0.95)
    found = {x.key: x.reason for x in r.rows_of("contour") if x.state is U}
    assert set(found) == open_rows | ({own} if own else set())
    assert all(found[key] == why for key in open_rows)
    assert all(x.value is None for x in r.rows_of("contour") if x.state is U)
    # the heat load does not fall back to the cones
    for key in ("cooling.cooled_wall_area", "cooling.heat_load"):
        assert row(r, key).state is U and row(r, key).reason == why
    assert value(r, "cooling.throat_heat_flux") > 0.0
    assert row(r, "cooling.diverging_half_angle").state is NA


def test_without_a_nozzle_shape_only_the_chamber_is_known(engine):
    r = recorded(engine, envelope=EnvelopeInputs())
    assert {x.key for x in r.rows_of("contour") if x.known} == CHAMBER | {"upstream_radius",
                                                                          "downstream_radius"}
    assert row(r, "initial_angle").reason == row(r, "nozzle_wall_area").reason == (
        "nozzle shape not stated")
    assert len(r.rows_of("mass")) == 3                 # LIQ-7's, as without a contour


def test_the_lengths_do_not_fall_back_either(engine):
    r = recorded(engine, replace(CONTOUR, downstream_radius=None), CONE)
    assert row(r, "mass.nozzle_length").reason == "wall radius behind the throat not stated"
    r = recorded(engine, replace(CONTOUR, upstream_radius=None))
    assert row(r, "mass.nozzle_length").state is C
    assert row(r, "mass.thrust_chamber_length").reason == (
        "wall radius ahead of the throat not stated")


def test_a_shape_that_does_not_exist_is_refused_with_its_reason(engine):
    r = recorded(engine, replace(CONTOUR, initial_angle=10.0 * DEG))
    assert row(r, "nozzle_wall_area").reason.startswith("no canted parabola has these angles")
    for key in ("divergence_efficiency", "exit_wall_pressure", "cooling.heat_load"):
        assert row(r, key).reason == (                  # said once, pointed at from the rest
            "no such nozzle wall; the contour's nozzle wall-area row says why")
    assert value(r, "mass.nozzle_length") > 0.0        # its length is stated, whatever its angles
    r = recorded(engine, replace(CONTOUR, upstream_radius=50.0))
    assert "wider than the chamber" in row(r, "cylinder_length").reason
    assert row(r, "chamber_wall_area").reason == row(r, "cooling.heat_load").reason == (
        row(r, "mass.thrust_chamber_length").reason) == (
        "no such wall ahead of the throat; the contour's cylinder-length row says why")
    assert row(r, "nozzle_wall_area").state is C


def test_eta_cf_is_not_invented(engine):
    r = recorded(engine)
    assert row(r, "other_cf_efficiency").reason == "η_CF not stated"
    assert row(r, "divergence_efficiency").state is C


def test_the_efficiency_reaches_no_other_row(engine):
    """§5.3: LIQ-4's sizing and the stated corrections stay as they are."""
    bare = recorded(engine, ContourInputs(), eta_cstar=0.97, eta_cf=0.95)
    r = recorded(engine, eta_cstar=0.97, eta_cf=0.95)
    for group in ("requirement", "chamber", "injector"):
        assert r.rows_of(group) == bare.rows_of(group)
    order = list(dict.fromkeys(x.group for x in r.rows))
    assert order[order.index("contour") - 1:order.index("contour") + 2] == ["cycle", "contour", "cooling"]
    assert r.operands == bare.operands


# ===========================================================================
# inputs, warnings, record
# ===========================================================================

@pytest.mark.parametrize("key, bad", [
    ("upstream_radius", -0.1), ("downstream_radius", math.inf), ("initial_angle", 0.0),
    ("initial_angle", math.pi / 2.0), ("exit_angle", -1.0e-9), ("exit_angle", math.nan)])
def test_an_input_outside_its_domain_is_refused(engine, key, bad):
    inputs = ConceptInputs(envelope=BELL, contour=replace(CONTOUR, **{key: bad}))
    words = next(w for k, _n, _d, w in CONTOUR_FIELDS if k == key)
    issues = service.input_issues(inputs)
    assert [(i.code, i.field) for i in issues] == [("CONTOUR_INPUT_INVALID", key)]
    assert issues[0].message.endswith(f"must be {words}.")
    with pytest.raises(ValueError):
        concept_tests.record(engine, inputs)


def test_zero_is_a_sharp_edge_not_a_missing_value(engine):
    r = recorded(engine, SHARP, CONE)
    assert value(r, "upstream_radius") == 0.0 and row(r, "upstream_radius").state is S
    assert not SHARP.empty and SHARP.to_dict() == {"upstream_radius": 0.0,
                                                   "downstream_radius": 0.0}


def test_what_does_not_apply_stays_on_the_page_and_out_of_the_record(engine):
    """A cone's wall angles, and the cooled cone of an engine that has a contour."""
    r = recorded(engine, envelope=CONE)
    assert r.inputs.cooling.diverging_half_angle is None
    basis, issues = concept_tests.resolve(engine)
    typed = ConceptInputs(contour=replace(CONTOUR, initial_angle=-1.0), envelope=CONE,
                          cooling=replace(COOLING, diverging_half_angle=-3.0))
    assert service.input_issues(service.effective_inputs(basis, typed)) == ()
    assert service.stale_reasons(r, basis, issues, typed) == []
    assert service.stale_reasons(r, basis, issues, replace(
        typed, contour=replace(CONTOUR, downstream_radius=0.5))) == [
            "a stated input on this page changed"]


def test_without_a_contour_input_nothing_changes(engine):
    """Wall angles without a bell are used by nothing, so they are no contour."""
    plain = concept_tests.record(engine, ConceptInputs(envelope=CONE, cooling=COOLING))
    assert recorded(engine, ContourInputs(), CONE) == plain
    assert recorded(engine, ContourInputs(initial_angle=0.5), CONE) == plain
    assert plain.rows_of("contour") == () and plain.schema_version == 6
    assert "contour" not in json.loads(plain.to_json())["inputs"]
    assert plain.inputs.cooling.diverging_half_angle == 15.0 * DEG


@pytest.mark.parametrize("contour, envelope", [(CONTOUR, BELL), (SHARP, CONE),
                                               (ContourInputs(upstream_radius=1.0), BELL)])
def test_version_seven_round_trips_and_a_hand_edit_is_refused(engine, contour, envelope):
    r = recorded(engine, contour, envelope)
    payload = json.loads(r.to_json())
    assert payload["version"] == r.schema_version == 7
    assert ConceptRecord.from_json(r.to_json()) == r
    assert service.contour_warnings(ConceptRecord.from_json(r.to_json())) == (
        service.contour_warnings(r))
    with pytest.raises(RequirementFormatError, match="content is version 7, not 6"):
        ConceptRecord.from_dict(dict(payload, version=6))
    payload["inputs"]["contour"]["upstream_radius"] = 0.9
    with pytest.raises(RequirementFormatError, match="fingerprint"):
        ConceptRecord.from_dict(payload)
    payload["inputs"]["contour"]["radius"] = 1.0
    with pytest.raises(RequirementFormatError, match="unknown contour inputs"):
        ConceptRecord.from_dict(payload)


def test_the_vehicle_side_reads_a_version_seven_record(engine):
    inputs = {"engine_mass": concept_tests.INPUTS.engine_mass,
              "mass_basis": concept_tests.INPUTS.mass_basis}
    new = read_concept(recorded(engine, **inputs).to_dict())
    old = read_concept(recorded(engine, ContourInputs(), **inputs).to_dict())
    assert replace(old, fingerprint=new.fingerprint) == new


def test_an_eta_cf_above_the_divergence_efficiency_is_named(engine):
    assert codes(recorded(engine, eta_cf=0.95)) == []
    r = recorded(engine, eta_cf=0.999)
    assert codes(r) == ["ETA_CF_ABOVE_DIVERGENCE"]
    assert value(r, "other_cf_efficiency") > 1.0


def test_a_wall_pressure_that_rises_is_named(engine):
    """The J-2's fault: an exit angle too small for the initial one."""
    r = recorded(engine, replace(CONTOUR, initial_angle=27.5 * DEG, exit_angle=2.0 * DEG))
    assert codes(r) == ["WALL_PRESSURE_RISES"]
    assert value(r, "exit_wall_pressure") > 1.01 * value(r, "lowest_wall_pressure")


@pytest.mark.parametrize("curvature, warned", [(0.4, False), (0.7, False), (1.0, False),
                                               (0.39, True), (1.5, True)])
def test_one_throat_has_one_pair_of_radii(engine, curvature, warned):
    r = recorded(engine, cooling=replace(COOLING, throat_curvature=curvature))
    assert codes(r) == (["THROAT_RADIUS_DIFFERS_FROM_COOLING"] if warned else [])


def test_the_upstream_radius_is_judged_against_what_was_read(engine):
    def note(radius):
        return row(recorded(engine, replace(CONTOUR, upstream_radius=radius)),
                   "divergence_efficiency").note

    assert all("SP-8120" not in note(radius) for radius in (0.6, 1.5))
    assert all("SP-8120" in note(radius) for radius in (0.59, 1.51))


# ===========================================================================
# presentation
# ===========================================================================

def test_the_page_shows_the_inputs_of_the_stated_shape_only():
    def keys(rows):
        return [k for k, *_ in rows]

    assert keys(contour_field_display(NozzleShape.BELL)) == [k for k, *_ in CONTOUR_FIELDS]
    for shape in (None, NozzleShape.CONICAL):
        assert keys(contour_field_display(shape)) == ["upstream_radius", "downstream_radius"]
    assert keys(CONTOUR_FIELD_DISPLAY) == [k for k, *_ in CONTOUR_FIELDS]
    assert set(keys(cooling_field_display(False))) - set(keys(cooling_field_display(True))) == {
        "diverging_half_angle"}


def test_the_ledger_shows_the_group_with_its_caveats(engine):
    rows = {x["rowKey"]: x for x in service.ledger_rows(recorded(engine, eta_cf=0.95))}
    shown = rows["contour.divergence_efficiency"]
    assert shown["rowValue"] == format(value(recorded(engine), "divergence_efficiency"), ".4f")
    assert "not used in any other row" in shown["rowReason"]
    assert rows["contour.upstream_radius"]["groupTitle"] == "Nozzle contour"
    assert (rows["contour.initial_angle"]["rowValue"],
            rows["contour.initial_angle"]["rowUnit"]) == ("30", "°")
    assert rows["contour.lowest_wall_pressure"]["rowReason"].startswith("at A/At ")
    assert rows["cooling.diverging_half_angle"]["rowReason"] == (
        "the cooled wall is the LIQ-14 contour")
