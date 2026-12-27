"""The Tank Hardware shapes, service and controller (HW-3), without a window."""

from __future__ import annotations

import math

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QObject, Signal

from rocketforge.application.analysis import tank_hardware_service as service
from rocketforge.application.analysis.hardware_page import ROW_ROLES
from rocketforge.application.analysis.tank_hardware_controller import TankHardwareController
from rocketforge.engine.hardware import HardwareError
from rocketforge.engine.tank_hardware import BOTTLE_FIELDS, TANK_HARDWARE_FIELDS, duties_of_records

from test_propellant_inventory import inventory  # noqa: E402  (same directory)
from test_propellant_management import management  # noqa: E402
from test_propellant_tanks import tank_study  # noqa: E402
from test_tank_pressurization import BLOWDOWN, study  # noqa: E402
from test_vehicle_hardware import enclosed  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture(scope="module")
def model():
    return service.build_tanks(service.example_duties(), service.EXAMPLE_INPUTS, "example")


@pytest.fixture
def records(stub_gateway):
    inv = inventory()
    tanks = tank_study(inv=inv)
    return inv, tanks, study(mgmt=management(inv=inv, tanks=tanks))


class Source(QObject):
    resultChanged = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.record, self.stale = None, False

    def result(self):
        return self.record

    def property(self, name):
        return self.stale if name == "resultStale" else super().property(name)


@pytest.fixture
def page(app):
    sources = [Source() for _ in range(3)]
    controller = TankHardwareController(*sources)
    controller.sources = sources
    return controller


def give(page, records) -> None:
    for source, record in zip(page.sources, records):
        source.record = record
    page.sources[2].resultChanged.emit()


# -- shapes ------------------------------------------------------------------------------


def test_the_drawn_metal_is_the_calculated_mass(model):
    for tank in model.hardware.tanks:
        shell = sum(enclosed(model.solids.part(f"{tank.duty.key}.{p}").mesh()) for p in ("lower", "barrel", "upper"))
        assert shell / model.solids.scale ** 3 * 2700.0 == pytest.approx(tank.shell_mass, rel=0.01)       # openings
        bottle = enclosed(model.solids.part(f"{tank.duty.key}.bottle").mesh())
        assert bottle / model.solids.scale ** 3 * 4430.0 == pytest.approx(tank.bottle.mass, rel=0.01)


def test_every_part_is_drawn_whole_and_halved(model):
    for part in model.parts():
        assert part["partText"], part["partKey"]
        for how in ("whole", "half", "cap", "edges", "half_edges"):
            assert model.shape(f"part:{part['partKey']}:{how}") is not None, (part["partKey"], how)


@pytest.mark.parametrize("share", [0.0, 0.4, 1.0])
def test_the_drawn_liquid_is_the_liquid_that_is_left(model, share):
    for tank in model.hardware.tanks:
        d, k = tank.duty, model.solids.scale
        line = math.pi * (0.5 * tank.outlet) ** 2 * model.solids.at[d.key]["low"]
        drawn = enclosed(model.solids.liquid(d.key, share).mesh()) / k ** 3
        assert drawn == pytest.approx(d.liquid_left(share) + line, rel=0.005)


def test_the_tanks_stand_apart_inside_the_picture(model):
    s = model.solids
    boxes = {k: [s.part(n).mesh() for n in s.names if n.startswith(k)] for k in ("oxidiser", "fuel")}
    assert max(m.high[0] for m in boxes["oxidiser"]) < min(m.low[0] for m in boxes["fuel"])
    every = boxes["oxidiser"] + boxes["fuel"]
    assert min(m.low[1] for m in every) == pytest.approx(0.0, abs=1e-3)
    assert max(m.high[1] for m in every) == pytest.approx(1000.0, abs=0.1)
    assert max(m.high[0] for m in every) == pytest.approx(s.half_width, abs=0.1)


# -- words --------------------------------------------------------------------------------


def test_the_page_offers_exactly_the_stated_inputs():
    assert [f[0] for f in service.FIELD_DISPLAY] == [f[0] for f in TANK_HARDWARE_FIELDS]


def test_every_row_can_be_shown(model):
    for row in model.tables() + model.now(0.3):
        assert set(row) == set(ROW_ROLES)
        assert row["rowView"] in ("parts", "expulsion", "stress") and row["rowLabel"] and row["rowText"]


def test_large_and_small_numbers_are_written_out():
    assert [service.plain(v) for v in (57450.4, 323.71, 0.21234)] == ["57,450", "323.7", "0.2123"]
    assert [service.litres(v) for v in (52.996, 0.29861)] == ["53.00 m³", "298.6 L"]


def test_a_reading_is_the_stress_at_that_place(model):
    s, tank = model.solids, model.hardware.tanks[1]
    height = 0.6
    words = model.read_stress(s.x["fuel"] + 5.0, float(s.y("fuel", height)), 0.0)
    used = float(model.hardware.used(tank, 0.0, height))
    assert words.startswith("Fuel tank, 0.60 m") and f"{100 * used:.0f} %" in words
    assert "Oxidiser gas bottle\n300 bar" in model.read_stress(s.x["oxidiser"], 990.0, 0.0)


# -- the chain's own tanks -----------------------------------------------------------------


def test_the_duties_are_the_chains_results(records):
    inv, tanks, gas = records
    ox, fuel = duties_of_records(*records)
    assert ox.sphere and ox.barrel == 0.0 and ox.ratio == 1.0 and ox.gas.bottled
    assert ox.radius == 0.5 * tanks.oxidiser.value("diameter")
    assert ox.gas.volume == gas.oxidiser.value("bottle_volume_with_reserve")
    assert ox.mass_flow == inv.definition.basis.oxidiser_mass_flow
    assert not fuel.gas.bottled and fuel.end == tanks.fuel.value("dome_height")
    assert fuel.gas_state(1.0)["tank"] == pytest.approx(gas.fuel.value("final_pressure"), rel=1e-9)
    # the reserve stays in the bottle, so it ends above the regulator's lowest pressure
    assert ox.gas_state(1.0)["bottle"] > gas.oxidiser.value("bottle_final_pressure")


def test_tanks_of_another_chain_are_refused(records, stub_gateway):
    inv, tanks, gas = records
    from dataclasses import replace

    from test_propellant_tanks import OX
    other = tank_study(ox=replace(OX, ullage_value=0.2), inv=inv)
    with pytest.raises(HardwareError, match="not about the same tanks"):
        duties_of_records(inv, other, gas)


# -- the controller ------------------------------------------------------------------------


def test_without_results_the_page_shows_the_example(page):
    assert page.exampleShown and not page.hasModel
    page.open()
    assert page.hasModel and not page.inputsEditable
    page.showExample(False)
    assert not page.hasModel and "Tank Pressurization" in page.message


def test_the_computed_tanks_ask_for_their_values_and_are_then_sized(page, records):
    page.open()
    give(page, records)
    assert not page.exampleShown and not page.hasModel and "14 values" in page.missing
    page.copyExampleValues()
    assert page.hasModel, page.message
    assert page.title == records[2].definition.basis.pair_label
    assert not any("e+" in row["rowText"] for row in page.model().tables() + page.model().now(0.5))
    names = page.model().solids.names
    assert "oxidiser.barrel" not in names and "fuel.bottle" not in names and "fuel.barrel" in names
    page.sources[1].stale = True
    page.sources[1].resultChanged.emit()
    assert page.exampleShown                                     # stale tanks are not drawn as if they were current


def test_two_blowdown_tanks_do_not_ask_for_bottle_values(page, records):
    inv, tanks, _gas = records
    page.open()
    give(page, (inv, tanks, study(ox=BLOWDOWN, mgmt=management(inv=inv, tanks=tanks))))
    shown = {page.fields.data(page.fields.index(i, 0), r) for i in range(page.fields.rowCount())
             for r, name in page.fields.roleNames().items() if bytes(name) == b"fieldKey"}
    assert shown and not shown & set(BOTTLE_FIELDS)
    page.copyExampleValues()
    assert page.hasModel and page.curves["bottle"] == []


def test_the_slider_empties_the_tanks(page):
    page.open()
    seen = []
    page.moving.changed.connect(lambda: seen.append(page.share))
    full = page.moving.mesh("fuel:half").high[1]
    page.setShare(0.5)
    assert seen == [0.5] and page.moving.mesh("fuel:half").high[1] < full - 100.0
    page.setShare(7.0)
    assert page.share == 1.0
    assert page.moving.mesh("stress") is not None
