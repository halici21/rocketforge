"""The Vehicle Hardware shapes, service and controller (HW-2), without a window."""

from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QObject, Signal

from rocketforge.application.analysis import engine_hardware_service as engines
from rocketforge.application.analysis import vehicle_hardware_service as service
from rocketforge.application.analysis.engine_hardware_controller import (
    EngineHardwareController,
)
from rocketforge.application.analysis.hardware_page import ROW_ROLES
from rocketforge.application.analysis.vehicle_hardware_controller import (
    VehicleHardwareController,
)
from rocketforge.application.analysis.vehicle_stability_controller import (
    VehicleStabilityController,
)
from rocketforge.engine.vehicle import small_example
from rocketforge.engine.vehicle_hardware import VEHICLE_HARDWARE_FIELDS, newtons
from rocketforge.engineering.vehicle import mass_properties


def enclosed(mesh) -> float:
    """The volume of a closed mesh, every triangle turned to its stored normal."""
    v, t = mesh.vertices.astype(float), mesh.indices.reshape(-1, 3)
    p = v[:, :3][t]
    cross = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    sign = np.sign(np.einsum("ij,ij->i", cross, v[:, 3:6][t].mean(1)))
    return abs(float((sign * np.einsum("ij,ij->i", p[:, 0], cross)).sum() / 6.0))


@pytest.fixture(scope="module")
def app():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture(scope="module")
def model():
    engine = engines.build_engine(engines.example_record(), engines.EXAMPLE_INPUTS)
    return service.build_vehicle(service.example_vehicle(), service.EXAMPLE_INPUTS, liquid=True, engine=engine)


class Concept(QObject):
    resultChanged = Signal()
    resultStale = False

    def result(self):
        return None


@pytest.fixture
def page(app):
    vehicle = VehicleStabilityController()
    made = VehicleHardwareController(vehicle, EngineHardwareController(Concept()))
    made.vehicle_page = vehicle
    return made


# -- the shapes ------------------------------------------------------------------------------------

def test_the_metal_of_the_skin_is_its_mass(model):
    """The solid model holds the metal that the sizing weighed, so the drawn walls are the made ones."""
    drawn = sum(enclosed(model.shape(f"part:{z.key}:whole")) for z in model.hardware.zones)
    metal = drawn / model.solids.scale ** 3 * service.EXAMPLE_INPUTS.skin_density
    # a tank's ends are drawn with its stretch of skin
    assert metal == pytest.approx(model.hardware.skin_mass + model.hardware.ends_mass, rel=0.02)


def test_every_part_is_drawn_whole_and_halved(model):
    for name in model.solids.names:
        whole, half = model.shape(f"part:{name}:whole"), model.shape(f"part:{name}:half")
        assert whole.triangles > 0 and np.isfinite(whole.vertices).all(), name
        assert half.vertices[:, 2].max() <= 1e-3, name


@pytest.mark.parametrize("share", [1.0, 0.6, 0.15])
def test_the_drawn_liquid_is_the_liquid_that_is_left(model, share):
    for index, tank in enumerate(model.hardware.tanks):
        half, cap = (model.liquid(f"{tank.key}:{how}", share) for how in ("half", "cap"))
        assert cap is not None and half.vertices[:, 2].max() <= 1e-3
        drawn = 2.0 * enclosed(half) / model.solids.scale ** 3
        assert drawn == pytest.approx(share * tank.liquid / tank.density, rel=0.03), index
    assert model.liquid("fuel:half", 0.0) is None


def test_the_engine_fits_the_scene(model):
    pytest.importorskip("CoolProp")                              # without it the fuel line is oversized
    scale = model.places()["engineScale"]
    assert scale * model.engine.solids.scale == pytest.approx(model.solids.scale)     # one metre is one metre
    names = [p["partKey"] for p in model.engine_parts()]
    assert set(names) == set(model.engine.solids.names)


# -- the words ---------------------------------------------------------------------------------------

def test_the_page_offers_exactly_the_stated_inputs():
    assert {f[0] for f in service.FIELD_DISPLAY} == {f[0] for f in VEHICLE_HARDWARE_FIELDS}


def test_every_row_can_be_shown(model):
    for row in model.tables():
        assert set(row) == set(ROW_ROLES) and "nan" not in row["rowText"], row
    for place in model.places().values():
        assert type(place) is float                              # numpy numbers reach QML as nothing
    for pin in model.pins():
        assert type(pin["pinX"]) is float and type(pin["pinY"]) is float


def test_the_burn_starts_and_ends_at_the_vehicles_own_masses(model):
    vehicle = model.hardware.vehicle
    first, last = model.at_time(0.0), model.at_time(model.burn)
    assert first["mass"] == pytest.approx(mass_properties(vehicle, 0.0).mass)
    assert first["cg"] == pytest.approx(mass_properties(vehicle, 0.0).x_cg, abs=1e-6)
    assert last["mass"] == pytest.approx(mass_properties(vehicle, model.burn).mass)
    assert last["share"] == pytest.approx(0.0, abs=1e-12)


def test_a_reading_is_the_load_at_that_place(model):
    x = 4.0
    along, words = model.read_loads(float(model.solids.y(x)))
    assert along == pytest.approx(x, abs=0.05) and "kN" in words
    assert model.read_loads(5000.0) == (-1.0, "")


def test_a_small_force_is_written_in_newtons():
    assert newtons(5.53) == "5.53 N" and newtons(2160.0, per=" m") == "2.16 kN m"
    assert newtons(-999.6) == "-1 kN"


# -- the page ----------------------------------------------------------------------------------------

def test_without_a_vehicle_the_page_shows_the_example(page):
    assert page.exampleShown and not page.hasModel               # nothing is built before it opens
    page.open()
    assert page.hasModel and page.message == "" and page.liquid
    assert page.hasEngine or any("does not fit" in note for note in page.notes)
    page.setLiquid(False)
    assert page.liquid
    page.showExample(False)
    assert not page.hasModel and "Vehicle Stability" in page.message
    assert page.engineParts.rowCount() == 0 and page.burn == {}


def test_the_slider_moves_the_centre_of_gravity(page):
    page.open()
    start = page.burn
    page.setTime(30.0)
    middle = page.burn
    page.setTime(1.0e9)
    assert page.time == page.burnTime
    assert start["massText"] != middle["massText"] and start["cg"] != middle["cg"]
    assert page.liquids.mesh("fuel:half") is None                # burnt out


def test_the_vehicle_in_use_asks_for_its_values(page):
    page.vehicle_page.loadExample("small")
    if page.vehicle_page.vehicle() is None:
        pytest.fail("Vehicle Stability gave no example")
    page.open()
    assert not page.exampleShown and not page.hasModel and "values are not stated" in page.missing
    page.setLiquid(False)
    keys = [page.fields.data(page.fields.index(i, 0), next(k for k, v in page.fields.roleNames().items()
                                                         if bytes(v) == b"fieldKey"))
            for i in range(page.fields.rowCount())]
    assert "propellant_density" in keys and "mixture_ratio" not in keys
    page.copyExampleValues()
    page.setInput("propellant_density", "1700")
    page.setInput("mach", "0.5")
    page.setInput("time", "0.5")
    page.setInput("altitude", "0.3") if "altitude" in keys else None
    page._typing.stop(); page._refresh()
    assert page.hasModel, page.message
    assert not page.hasEngine and any("thrust curve" in n for n in page.notes)
    assert page.model().hardware.vehicle == small_example()
    assert math.isfinite(page.burn["cg"])
