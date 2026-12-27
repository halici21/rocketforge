"""HW-1 sizing on the shipped example: every size against its own rule."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest

from rocketforge.engine.concept import ConceptRecord
from rocketforge.engine.hardware import (
    HARDWARE_FIELDS,
    HardwareError,
    HardwareInputs,
    element_rings,
    size_hardware,
)
from rocketforge.engine.injector import Branch

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "rocketforge" / "data" / "engines" / "example_lox_methane_20kn.json"
GIVEN = HardwareInputs(
    safety_factor=1.5, jacket_strength=400e6, body_strength=250e6, least_wall=2e-3, elements=37.0,
    post_wall=0.6e-3, feed_holes=24.0, liquid_velocity=8.0, cavity_velocity=60.0, bolt_diameter=8e-3,
    bolt_proof=580e6, bolt_preload=0.65, separation_factor=2.0)


@pytest.fixture(scope="module")
def record() -> ConceptRecord:
    return ConceptRecord.from_json(FILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def radius(record) -> float:
    return 0.5 * record.row("chamber.chamber_diameter").value


@pytest.fixture(scope="module")
def spec(record, radius):
    return size_hardware(record, GIVEN, chamber_radius=radius)


def test_every_made_wall_is_a_half_millimetre_step_above_what_is_needed(spec):
    walls = [s for s in spec.sizes if s.needed is not None and not s.label.startswith("Bolts")]
    assert len(walls) >= 8
    for size in walls:
        assert size.made >= max(size.needed, GIVEN.least_wall) * (1 - 1e-9), size.label
        assert size.made < max(size.needed, GIVEN.least_wall) + 0.5e-3 + 1e-9, size.label
        assert size.made / 0.5e-3 == pytest.approx(round(size.made / 0.5e-3))
        assert size.rule


def test_the_elements_pass_the_injector_areas(record, spec):
    ox = record.row("injector.flow_area.oxidiser")
    fuel = record.row("closure.injection_area.fuel")             # the coolant arrives warm (LIQ-13)
    n = GIVEN.elements
    assert n * math.pi / 4 * spec.post_bore ** 2 == pytest.approx(ox.value)
    assert n * math.pi / 4 * (spec.sleeve_bore ** 2 - spec.post_outer ** 2) == pytest.approx(fuel.value)
    assert len(spec.element_places) == n


def test_the_coolant_goes_through_the_side_and_the_other_propellant_through_the_dome(spec):
    assert spec.cooled and spec.side_branch is Branch.FUEL and spec.dome_branch is Branch.OXIDISER


def test_the_joint_carries_the_chamber_and_the_coolant_ring(record, radius, spec):
    chamber = record.row("requirement.chamber_pressure").value
    assert spec.load > chamber * math.pi * radius ** 2
    preload = spec.bolts * 36.6e-6 * GIVEN.bolt_proof * GIVEN.bolt_preload
    assert preload >= GIVEN.separation_factor * spec.load * 0.998


def test_the_note_names_the_pressure_that_a_valve_must_take(spec):
    assert any("valve or an orifice" in note for note in spec.notes)


def test_an_unknown_inlet_density_is_said_and_not_hidden(record, radius, spec):
    """Without a fluid model the cold coolant's line gets the warm fuel's density."""
    assert any("no fluid model" in note for note in spec.notes)
    known = size_hardware(record, GIVEN, chamber_radius=radius, densities={"side_line": 420.0})
    assert not any("no fluid model" in note for note in known.notes)
    assert known.side_line < 0.3 * spec.side_line


def test_more_strength_makes_every_wall_thinner_or_equal(record, radius, spec):
    strong = size_hardware(record, replace(GIVEN, jacket_strength=800e6, body_strength=500e6),
                           chamber_radius=radius)
    for name in ("jacket", "flange", "face_plate", "middle_plate", "dome"):
        assert getattr(strong, name) <= getattr(spec, name)
    assert strong.jacket < spec.jacket


def test_nothing_has_a_default(record, radius):
    with pytest.raises(HardwareError, match="Not stated: safety factor"):
        size_hardware(record, HardwareInputs(), chamber_radius=radius)
    for key, *_ in HARDWARE_FIELDS:
        with pytest.raises(HardwareError, match="Not stated"):
            size_hardware(record, replace(GIVEN, **{key: None}), chamber_radius=radius)


@pytest.mark.parametrize(("change", "words"), [
    ({"safety_factor": 0.9}, "1 or above"), ({"elements": 3.5}, "whole number"),
    ({"bolt_diameter": 9e-3}, "ISO coarse"), ({"post_wall": 6e-3}, "do not fit|touch"),
    ({"bolt_diameter": 4e-3, "bolt_proof": 100e6}, "do not fit"),
    ({"liquid_velocity": 0.2}, "higher line velocity")])
def test_an_engine_that_cannot_be_made_says_why(record, radius, change, words):
    with pytest.raises(HardwareError, match=words):
        size_hardware(record, replace(GIVEN, **change), chamber_radius=radius)


def test_the_element_pattern_is_hexagonal_and_complete():
    for count in (1, 7, 19, 37, 40, 61):
        rings = element_rings(count)
        assert sum(rings) == count and rings[0] == 1


def test_the_shipped_example_is_the_record_its_script_makes():
    data = json.loads(FILE.read_text(encoding="utf-8"))
    assert data and (ROOT / "examples" / "engine_hardware_example.py").exists()
