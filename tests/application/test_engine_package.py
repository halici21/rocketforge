"""LIQ-18: the package built from a record, and its folder (``LIQ18_ANALYSIS_PACKAGE.md`` §2-§6).

The chain is the LIQ-7 test chain with the stub provider. Expected values come
from the upstream records and from each table itself (state equation, mass
flow, areas), not from the service.
"""

from __future__ import annotations

import csv
import json
import math
import pathlib
from dataclasses import replace

import pytest

import test_engine_channel as channel_tests  # noqa: E402  (same directory)
import test_engine_concept as concept_tests  # noqa: E402
import test_engine_contour as contour_tests  # noqa: E402
import test_injector as injector_tests  # noqa: E402
from test_engine_cooling import with_jacket  # noqa: E402

from rocketforge.application.analysis import engine_package_service as packages
from rocketforge.engine.concept import ConceptInputs, ConceptRecord, RowState
from rocketforge.engine.contour import ContourInputs
from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.engine.envelope import EnvelopeInputs
from rocketforge.engine.requirement import RequirementFormatError
from rocketforge.engineering.heat_transfer import adiabatic_wall_temperature, heat_flux
from rocketforge.engineering.nozzle_contour import bell_wall, converging_wall, march_nozzle
from rocketforge.physics.compressible import FlowBranch, PerfectGas
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio

S, C, U = RowState.STATED, RowState.COMPUTED, RowState.UNRESOLVED
RU = 8.31446261815324
FILES = {"manifest.json", "conditions.json", "concept_record.json"}


@pytest.fixture()
def engine(stub_gateway):
    return concept_tests.chain(with_feed=False, fuel=with_jacket(concept_tests.FUEL))


_RECORDS: dict[str, ConceptRecord] = {}


def once(make, c, changed) -> ConceptRecord:
    """Recording marches the nozzle, and the same inputs give the same record."""
    key = f"{make.__module__} {changed!r}"
    if key not in _RECORDS:
        _RECORDS[key] = make(c, **changed)
    return _RECORDS[key]


def heated(c, **changed):
    """A bell with one stated wall temperature (LIQ-9)."""
    return once(contour_tests.recorded, c, changed)


def cooled(c, **changed):
    """The same with a LIQ-15 channel."""
    return once(channel_tests.recorded, c, changed)


def rows(package, file):
    table = package.table(file)
    assert table is not None, dict(package.absent).get(file)
    return [dict(zip([col.name for col in table.columns], row)) for row in table.rows]


def number(record, key):
    return record.row(key).value


def edited(record, key, value):
    """A record that another version of a model wrote: one number is not this version's.

    A file with a changed number does not load at all: a record has a fingerprint.
    """
    row = record.row(key)
    return replace(record, rows=tuple(replace(r, value=value) if r is row else r for r in record.rows))


# ===========================================================================
# the gas
# ===========================================================================

def test_the_gas_is_the_one_that_sized_the_engine(engine):
    package = packages.build_package(heated(engine))
    point = engine.sizing.definition.point
    metrics = engine.trade.candidate(injector_tests.KEY).metrics
    gamma = metrics[f"gamma_{point.gamma_basis}"]
    molar = number(package.record, "requirement.molar_mass")
    got = {c.key: c for c in package.conditions if c.group == "gas"}
    assert got["gamma"].value == pytest.approx(gamma, rel=1e-13)
    assert got["gas_constant"].value == pytest.approx(RU / molar, rel=1e-12)
    assert got["one_gamma_cp"].value == pytest.approx(gamma * RU / molar / (gamma - 1.0), rel=1e-11)
    assert got["chamber_sound_speed"].value == pytest.approx(
        math.sqrt(gamma * RU / molar * metrics["chamber_temperature"]), rel=1e-12)
    assert got["viscosity_exponent"].value == 0.6
    assert {got[k].state for k in ("gamma", "gas_constant")} == {C}
    assert got["gamma"].source == "LIQ-18" and got["total_temperature"].source == "LIQ-3"


def test_the_one_dimensional_gas_carries_the_recorded_flow_at_every_point(engine):
    record = heated(engine)
    package = packages.build_package(record)
    wall, gas = rows(package, "contour.csv"), rows(package, "gas_along_wall.csv")
    assert [w["x_m"] for w in wall] == [g["x_m"] for g in gas] and len(gas) > 100
    molar, flow = number(record, "requirement.molar_mass"), number(record, "chamber.mass_flow")
    gamma = package.condition("gas.gamma").value
    r = RU / molar
    for w, g in zip(wall, gas):
        area = math.pi * w["r_m"] ** 2
        assert g["density_kg_m3"] * g["speed_m_s"] * area == pytest.approx(flow, rel=1e-6)
        assert g["pressure_Pa"] == pytest.approx(g["density_kg_m3"] * r * g["temperature_K"], rel=1e-12)
        # the energy equation, with the cp the package names for one gamma
        assert g["temperature_K"] + g["speed_m_s"] ** 2 / (2.0 * package.condition(
            "gas.one_gamma_cp").value) == pytest.approx(number(record, "requirement.chamber_temperature"))
        assert g["mach"] == pytest.approx(g["speed_m_s"] / math.sqrt(gamma * r * g["temperature_K"]))
        assert (g["mach"] - 1.0) * w["x_m"] >= 0.0          # subsonic ahead, supersonic behind
    throat = next(g for g in gas if g["x_m"] == 0.0)
    assert throat["mach"] == 1.0
    assert gas[-1]["pressure_Pa"] == pytest.approx(number(record, "chamber.exit_pressure"), rel=1e-9)
    assert gas[-1]["temperature_K"] == pytest.approx(number(record, "chamber.exit_temperature"), rel=1e-9)
    assert gas[-1]["mach"] == pytest.approx(number(record, "chamber.exit_mach"), rel=1e-9)


# ===========================================================================
# the walls and the tables on them
# ===========================================================================

def walls(c):
    q, g = c.sizing.quantities, c.geometry.quantities
    rt = q["throat_diameter"] / 2.0
    return (converging_wall(rt, g["chamber_volume"], g["contraction_ratio"],
                            g["converging_half_angle"], 1.0),
            bell_wall(rt, q["area_ratio"], 0.8, 0.4, 30.0 * contour_tests.DEG,
                      8.5 * contour_tests.DEG))


def test_the_contour_is_the_engines_from_the_injector_to_the_exit(engine):
    record = heated(engine)
    package = packages.build_package(record)
    ahead, behind = walls(engine)
    found = rows(package, "contour.csv")
    first, last = found[0], found[-1]
    assert first["x_m"] == pytest.approx(-number(record, "contour.injector_to_throat_length"))
    assert 2.0 * first["r_m"] == pytest.approx(number(record, "chamber.chamber_diameter"))
    assert last["x_m"] == pytest.approx(behind.length)
    assert 2.0 * last["r_m"] == pytest.approx(number(record, "chamber.exit_diameter"))
    assert last["area_ratio"] == pytest.approx(number(record, "chamber.area_ratio"))
    for p in found:
        if 0.0 < p["x_m"] < behind.length:
            assert p["r_m"] == pytest.approx(behind.radius(p["x_m"]), rel=1e-12)
        assert p["area_ratio"] == pytest.approx((p["r_m"] / ahead.throat_radius) ** 2, rel=1e-14)
    assert [s["name"] for s in package.segments] == [
        "cylinder", "converging cone", "throat arc, ahead", "throat arc, behind", "nozzle parabola"]
    assert "radius" in package.segments[2] and "centre" in package.segments[2]
    assert "control" in package.segments[4] and "radius" not in package.segments[4]


def test_the_nozzle_wall_pressure_is_the_two_dimensional_march(engine):
    record = heated(engine)
    package = packages.build_package(record)
    _ahead, behind = walls(engine)
    unit = bell_wall(1.0, engine.sizing.quantities["area_ratio"], 0.8, 0.4, 30.0 * contour_tests.DEG,
                     8.5 * contour_tests.DEG)
    flow = march_nozzle(PerfectGas(contour_tests.gamma(engine)), unit.radius, unit.slope, unit.length)
    pc = engine.sizing.definition.point.chamber_pressure
    found = rows(package, "nozzle_wall_pressure.csv")
    assert len(found) == len(flow.wall)
    for p, (x, r, ratio) in zip(found, flow.wall):
        assert p["x_m"] == pytest.approx(x * behind.throat_radius, abs=1e-11)
        assert p["r_m"] == pytest.approx(r * behind.throat_radius, rel=1e-9)
        assert p["pressure_Pa"] == pytest.approx(ratio * pc, rel=1e-6)
    assert min(p["pressure_Pa"] for p in found) == pytest.approx(
        number(record, "contour.lowest_wall_pressure"), rel=1e-9)


def test_the_wall_heat_adds_up_to_the_recorded_heat_load(engine):
    record = heated(engine)
    package = packages.build_package(record)
    found = rows(package, "wall_heat.csv")
    assert found[-1]["area_ratio"] == pytest.approx(6.0, rel=1e-12)      # exactly the cooled end
    assert {p["gas_side_wall_K"] for p in found} == {800.0}
    total = 0.0
    for p, q in zip(found, found[1:]):
        area = math.pi * (p["r_m"] + q["r_m"]) * math.hypot(q["x_m"] - p["x_m"], q["r_m"] - p["r_m"])
        total += area * (p["heat_flux_W_m2"] + q["heat_flux_W_m2"]) / 2.0
    assert total == pytest.approx(number(record, "cooling.heat_load"), rel=2e-3)
    for p in found:
        assert p["heat_flux_W_m2"] == pytest.approx(p["gas_side_coefficient_W_m2K"] * (
            p["adiabatic_wall_temperature_K"] - 800.0), rel=1e-12)
    at = next(p for p in found if p["x_m"] == 0.0)
    assert at["heat_flux_W_m2"] == pytest.approx(number(record, "cooling.throat_heat_flux"))


def test_a_stated_factor_scales_the_flux_and_the_coefficient(engine):
    plain = rows(packages.build_package(heated(engine)), "wall_heat.csv")
    factor = replace(contour_tests.COOLING, bartz_factor=0.8)
    scaled = rows(packages.build_package(heated(engine, cooling=factor)), "wall_heat.csv")
    for p, q in zip(plain, scaled, strict=True):
        for key in ("heat_flux_W_m2", "gas_side_coefficient_W_m2K"):
            assert q[key] == pytest.approx(0.8 * p[key], rel=1e-12)
        assert q["adiabatic_wall_temperature_K"] == p["adiabatic_wall_temperature_K"]


def test_a_wall_cooled_to_the_throat_ends_there(engine):
    cooling = replace(contour_tests.COOLING, cooled_area_ratio=1.0)
    found = rows(packages.build_package(heated(engine, cooling=cooling)), "wall_heat.csv")
    assert (found[-1]["x_m"], found[-1]["area_ratio"]) == (0.0, 1.0)
    assert found[-1]["r_m"] == pytest.approx(engine.sizing.quantities["throat_diameter"] / 2.0)
    # and it needs no nozzle
    contour = replace(contour_tests.CONTOUR, downstream_radius=None)
    record = contour_tests.recorded(engine, cooling=cooling, contour=contour)
    assert rows(packages.build_package(record), "wall_heat.csv") == found


@pytest.mark.parametrize("route, extra", [
    (ChannelRoute.FROM_NOZZLE, {}), (ChannelRoute.FROM_INJECTOR, {}), (ChannelRoute.TWO_PASS, {}),
    (ChannelRoute.PASS_AND_A_HALF, {"inlet_area_ratio": 3.0})])
def test_the_channel_is_the_recorded_march_with_its_section(engine, route, extra):
    deep = (6.0e-3, 5.0e-3, 8.0e-3)                     # two passes fit only in deep channels
    record = cooled(engine, channel=replace(
        channel_tests.CHANNEL, route=route, chamber_depth=deep[0], throat_depth=deep[1],
        end_depth=deep[2], **extra))
    package = packages.build_package(record)
    gas, throat, _ahead, march = channel_tests.solution(engine, route=route, depths=deep, **extra)
    found = rows(package, "cooling_channel.csv")
    assert len(found) == len(record.profile) == len(march.stations)
    for p, station in zip(found, record.profile):
        assert (p["x_m"], p["heat_flux_W_m2"], p["gas_side_wall_K"], p["coolant_side_wall_K"],
                p["coolant_temperature_K"], p["coolant_pressure_Pa"], p["pass"]) == (
            station.x, station.heat_flux, station.gas_wall, station.coolant_wall,
            station.coolant_temperature, station.pressure, station.passage)
        # ribs and channels together fill the section
        assert p["channels_around"] * (p["width_m"] + 1.0e-3) == pytest.approx(
            2.0 * math.pi * (p["r_m"] + 0.8e-3), rel=1e-12)
        assert p["heat_flux_W_m2"] == pytest.approx(p["gas_side_coefficient_W_m2K"] * (
            p["adiabatic_wall_temperature_K"] - p["gas_side_wall_K"]), rel=1e-12)
        mach = 1.0 if p["area_ratio"] == 1.0 else mach_from_area_ratio(
            p["area_ratio"], PerfectGas(gas.gamma),
            FlowBranch.SUBSONIC if p["x_m"] < 0.0 else FlowBranch.SUPERSONIC).value
        assert p["adiabatic_wall_temperature_K"] == pytest.approx(
            adiabatic_wall_temperature(mach, gas), rel=1e-9)
    assert math.fsum(p["wall_area_m2"] * p["heat_flux_W_m2"] for p in found) == pytest.approx(
        number(record, "cooling.heat_load"), rel=1e-9)
    assert math.fsum(p["wall_area_m2"] for p in found) == pytest.approx(
        number(record, "cooling.cooled_wall_area"), rel=1e-9)
    at = min((p for p in found if p["x_m"] >= 0.0), key=lambda p: p["area_ratio"])
    assert at["heat_flux_W_m2"] == pytest.approx(
        heat_flux(1.0, gas, throat, at["gas_side_wall_K"]), rel=2e-2)
    assert dict(package.absent) == {
        "wall_heat.csv": "the wall temperature varies along the LIQ-15 channel; see cooling_channel.csv"}


# ===========================================================================
# the values
# ===========================================================================

def test_every_copied_value_is_the_records_row(engine):
    record = cooled(engine)
    package = packages.build_package(record)
    copied = [c for c in package.conditions if c.row]
    assert len(copied) == len(packages.COPIED)
    for c in copied:
        row = record.row(c.row)
        assert row is not None, c.row                   # a full record has every row it may copy
        assert (c.label, c.state, c.value, c.text, c.unit, c.source, c.reason, c.note) == (
            row.label, row.state, row.value, row.text, row.unit, row.source, row.reason, row.note)
    assert package.condition("inlet.total_pressure").value == number(record, "requirement.chamber_pressure")
    assert package.condition("outlet.ambient_pressure").value == engine.sizing.definition.point.ambient_pressure
    assert package.condition("coolant.inlet_temperature").value == 120.0


def test_the_manifest_carries_what_a_reader_must_know(engine):
    text = " ".join(packages.build_package(heated(engine)).notes)
    for words in ("Nothing here is measured", "ideal ones of LIQ-4", "no friction", "total pressure at "
                  "the nozzle inlet", "Mach 1.01", "Bartz", "design point's", "as stored"):
        assert words in text


# ===========================================================================
# what is absent
# ===========================================================================

def test_without_a_contour_there_are_values_and_no_table(engine):
    package = packages.build_package(concept_tests.record(engine, ConceptInputs()))
    assert package.tables == () and package.segments == ()
    assert [name for name, _why in package.absent] == list(packages.TABLES)
    assert {why for _name, why in package.absent} == {"no LIQ-14 nozzle contour in this record"}
    assert package.condition("gas.gamma").value > 1.0
    assert package.condition("coolant.route").state is U
    assert package.condition("coolant.route").reason == "this record has no row channel.route"


def test_a_missing_radius_leaves_the_other_half_of_the_wall(engine):
    contour = replace(contour_tests.CONTOUR, downstream_radius=None)
    package = packages.build_package(heated(engine, contour=contour))
    found = rows(package, "contour.csv")
    assert found[-1]["x_m"] == 0.0 and found[-1]["r_m"] == min(p["r_m"] for p in found)
    assert "not stated" in dict(package.absent)["nozzle_wall_pressure.csv"]
    assert "not stated" in dict(package.absent)["wall_heat.csv"]           # cooled past the throat
    assert any("behind the throat is not in the package" in n for n in package.notes)

    contour = ContourInputs(downstream_radius=0.4, initial_angle=30.0 * contour_tests.DEG,
                            exit_angle=8.5 * contour_tests.DEG)
    package = packages.build_package(heated(engine, contour=contour))
    assert rows(package, "contour.csv")[0]["x_m"] == 0.0
    assert package.table("nozzle_wall_pressure.csv") is not None
    assert any("ahead of the throat is not in the package" in n for n in package.notes)


def test_without_gas_properties_the_gas_table_says_what_it_leaves_out(engine):
    package = packages.build_package(concept_tests.record(engine, ConceptInputs(
        contour=contour_tests.CONTOUR, envelope=contour_tests.BELL)))
    names = [c.name for c in package.table("gas_along_wall.csv").columns]
    assert "adiabatic_wall_temperature_K" not in names and "mach" in names
    assert any(n.startswith("gas_along_wall.csv has no adiabatic wall temperature") for n in package.notes)
    assert package.condition("gas.viscosity_exponent").state is U
    whole = packages.build_package(heated(engine)).table("gas_along_wall.csv")
    assert whole.columns[-1].name == "adiabatic_wall_temperature_K"


@pytest.mark.parametrize("key, withheld", [
    ("chamber.characteristic_velocity", {"gas_along_wall.csv", "nozzle_wall_pressure.csv", "wall_heat.csv"}),
    ("contour.chamber_wall_area", {"wall_heat.csv"}),
    ("contour.nozzle_wall_area", {"nozzle_wall_pressure.csv", "wall_heat.csv"}),
    ("contour.lowest_wall_pressure", {"nozzle_wall_pressure.csv"}),
    ("contour.exit_wall_pressure", {"nozzle_wall_pressure.csv"}),
    ("cooling.throat_heat_flux", {"wall_heat.csv"})])
def test_a_table_that_does_not_reproduce_the_record_is_withheld(engine, key, withheld):
    good = heated(engine)
    changed = packages.build_package(edited(good, key, number(good, key) * 1.00001))
    absent = dict(changed.absent)
    assert set(absent) == withheld | {"cooling_channel.csv"}
    assert all("does not reproduce the record" in absent[name] for name in withheld)
    assert [c.ok for c in changed.checks].count(False) == 1
    # within the tolerance it is the same record to rounding
    same = packages.build_package(edited(good, key, number(good, key) * (1.0 + 1e-7)))
    assert set(dict(same.absent)) == {"cooling_channel.csv"} and all(c.ok for c in same.checks)


def test_a_check_that_has_no_number_withholds_and_still_writes(engine, tmp_path, monkeypatch):
    monkeypatch.setattr(packages, "characteristic_velocity", lambda gas, temperature: math.nan)
    package = packages.build_package(heated(engine))
    assert "not a finite number" in dict(package.absent)["gas_along_wall.csv"]
    assert package.table("contour.csv") is not None
    assert packages.read_package(packages.write_package(package, tmp_path)) == package


def test_a_channel_that_is_not_the_records_is_withheld(engine):
    good = cooled(engine)
    load = packages.build_package(edited(good, "cooling.heat_load", number(good, "cooling.heat_load") * 1.001))
    assert "heat into the channel" in dict(load.absent)["cooling_channel.csv"]
    first, *rest = good.profile
    for profile in ((first, *rest[:-1]), (first._replace(x=first.x + 1e-3), *rest),
                    (first._replace(area_ratio=first.area_ratio * 1.01), *rest),
                    (first._replace(passage=2), *rest)):
        moved = packages.build_package(replace(good, profile=profile))
        assert "channel station" in dict(moved.absent)["cooling_channel.csv"]


def test_a_number_that_a_model_refuses_is_a_reason_not_a_crash(engine):
    good = heated(engine)
    for key, value in (("chamber.exit_mach", 0.0), ("chamber.area_ratio", 0.5),
                       ("requirement.molar_mass", -1.0)):
        package = packages.build_package(edited(good, key, value))
        assert package.absent and all(why.strip() for _name, why in package.absent)


# ===========================================================================
# the folder
# ===========================================================================

@pytest.mark.parametrize("make", [heated, cooled])
def test_the_folder_reads_back_as_the_same_values(engine, tmp_path, make):
    package = packages.build_package(make(engine), "RocketForge 0")
    folder = packages.write_package(package, tmp_path)
    assert folder.name == f"rocketforge-engine-{package.record.fingerprint[:12]}"
    assert {p.name for p in folder.iterdir()} == FILES | {t.file for t in package.tables}
    assert packages.read_package(folder) == package
    # and without this program: the plain csv module and float()
    for table in package.tables:
        with open(folder / table.file, encoding="utf-8", newline="") as handle:
            head, *lines = csv.reader(handle)
        assert head == [c.name for c in table.columns]
        for line, row in zip(lines, table.rows, strict=True):
            assert [cell if c.kind is str else c.kind(cell) for cell, c in zip(line, table.columns)] \
                == list(row)
    values = json.loads((folder / "conditions.json").read_text("utf-8"))["conditions"]
    assert values["gas"][0]["key"] == "gamma"
    again = ConceptRecord.from_json((folder / "concept_record.json").read_text("utf-8"))
    assert again == package.record


def test_an_existing_folder_is_never_touched(engine, tmp_path):
    package = packages.build_package(heated(engine))
    first = packages.write_package(package, tmp_path)
    (first / "mesh.txt").write_text("the user's own file", "utf-8")
    before = {p.name: p.read_bytes() for p in first.iterdir()}
    second = packages.write_package(package, tmp_path)
    third = packages.write_package(package, tmp_path)
    assert [second.name, third.name] == [f"{first.name}-2", f"{first.name}-3"]
    assert {p.name: p.read_bytes() for p in first.iterdir()} == before
    assert packages.read_package(first) == package               # a file of the user's does not matter
    assert (second / "manifest.json").read_bytes() == before["manifest.json"]


def test_a_failed_write_leaves_nothing_behind(engine, tmp_path, monkeypatch):
    package = packages.build_package(heated(engine))
    real, seen = pathlib.Path.write_bytes, []

    def full(self, data):
        seen.append(self.name)
        if len(seen) == 4:
            real(self, data[:10])
            raise OSError("No space left on device")
        return real(self, data)
    monkeypatch.setattr(pathlib.Path, "write_bytes", full)
    with pytest.raises(OSError, match="No space"):
        packages.write_package(package, tmp_path)
    assert len(seen) == 4 and list(tmp_path.iterdir()) == []


def test_a_disk_that_changes_a_byte_is_noticed(engine, tmp_path, monkeypatch):
    package = packages.build_package(heated(engine))
    real = pathlib.Path.write_bytes
    monkeypatch.setattr(pathlib.Path, "write_bytes", lambda self, data: real(
        self, data.replace(b"1", b"2", 1) if self.name == "contour.csv" else data))
    with pytest.raises(OSError, match="contour.csv was changed"):
        packages.write_package(package, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_folder_that_is_no_package_is_refused(tmp_path):
    with pytest.raises(RequirementFormatError, match="no manifest.json"):
        packages.read_package(tmp_path)
    (tmp_path / "manifest.json").write_text("not json", "utf-8")
    with pytest.raises(RequirementFormatError, match="malformed"):
        packages.read_package(tmp_path)

