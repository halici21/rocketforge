"""The Engine Hardware service and controller (HW-1), without a window."""

from __future__ import annotations

from dataclasses import replace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QObject, Signal

from rocketforge.application.analysis import engine_hardware_service as service
from rocketforge.application.analysis.engine_hardware_controller import (
    EngineHardwareController,
)
from rocketforge.application.analysis.hardware_page import ROW_ROLES
from rocketforge.engine.cooling_channel import ChannelInputs
from rocketforge.engine.hardware import HARDWARE_FIELDS, HardwareError, HardwareInputs


class Concept(QObject):
    """What the page reads of EngineConceptController."""

    resultChanged = Signal()
    resultStale = False

    def __init__(self, record=None):
        super().__init__()
        self._record = record

    def result(self):
        return self._record


@pytest.fixture(scope="module")
def app():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture(scope="module")
def model():
    return service.build_engine(service.example_record(), service.EXAMPLE_INPUTS)


def test_the_page_offers_exactly_the_stated_inputs():
    assert [f[0] for f in service.FIELD_DISPLAY] == [f[0] for f in HARDWARE_FIELDS]
    assert service.with_field(HardwareInputs(), "least_wall", 2.0).least_wall == pytest.approx(2e-3)


def test_the_coolant_speed_is_the_record_s_own(model):
    """Continuity with the fluid model's density gives LIQ-15's highest velocity."""
    pytest.importorskip("CoolProp")
    stated = model.record.row("channel.highest_velocity").value
    assert model.channel.speed.max() == pytest.approx(stated, rel=0.02)


def test_the_gas_starts_and_ends_at_the_record_s_states(model):
    gas = model.gas
    chamber = model.record.row("requirement.chamber_pressure").value
    assert gas.pressure[0].mean() == pytest.approx(chamber, rel=0.05)
    assert gas.temperature.max() <= model.record.row("requirement.chamber_temperature").value * 1.001
    exit_mach = model.record.row("chamber.exit_mach").value
    i = int(abs(gas.x - gas.exit).argmin())
    assert gas.mach[i].mean() == pytest.approx(exit_mach, rel=0.06)
    throat = int(abs(gas.x).argmin())
    assert gas.mach[throat].mean() == pytest.approx(1.0, abs=0.15)


def test_readings_say_nothing_outside_the_flow(model):
    assert "nozzle" in model.read_gas(5.0, -100.0)
    assert "one-dimensional" in model.read_gas(5.0, 200.0)
    assert model.read_gas(500.0, 200.0) == ""
    assert model.read_gas(0.0, 5000.0) == ""
    along, words = model.read_channel(100.0)
    assert along > 0.0 and "gas side" in words
    assert model.read_channel(5000.0) == (-1.0, "")


def test_every_row_can_be_shown(model):
    for row in model.tables():
        assert set(row) == set(ROW_ROLES)
        assert "—" not in row["rowText"], row
    for place in model.places().values():
        assert type(place) is float                              # numpy numbers reach QML as nothing
    for pin in model.pins():
        assert type(pin["pinX"]) is float and type(pin["pinY"]) is float


def test_an_uncooled_engine_is_drawn_with_a_plain_wall():
    record = service.example_record()
    bare = replace(record, profile=(), inputs=replace(record.inputs, channel=ChannelInputs()))
    model = service.build_engine(bare, service.EXAMPLE_INPUTS)
    assert "liner" not in model.solids.names and "ring" not in model.solids.names
    assert model.channel is None and model.curves() == {}
    assert any("not checked" in note for note in model.spec.notes)
    for name in model.solids.names:
        assert model.shape(f"part:{name}:half").triangles > 0
    assert model.fluids["marks"] is None


def test_a_record_without_a_nozzle_says_what_is_missing():
    record = service.example_record()
    rows = tuple(r for r in record.rows if not r.id.startswith(("mass.", "contour.")))
    with pytest.raises(HardwareError, match="LIQ-11|length"):
        service.build_engine(replace(record, rows=rows), service.EXAMPLE_INPUTS)


def test_without_a_record_the_page_shows_the_example(app):
    page = EngineHardwareController(Concept())
    assert page.exampleShown and not page.hasModel               # nothing is built before it opens
    page.open()
    assert page.hasModel and page.message == "" and not page.inputsEditable
    page.setInput("least_wall", "9")
    assert page.model().inputs == service.EXAMPLE_INPUTS
    page.showExample(False)
    assert not page.hasModel and "Record concept" in page.message
    assert page.rows.rowCount() == 0 and page.scales == {}


def test_a_recorded_concept_asks_for_its_values_and_builds_once(app):
    page = EngineHardwareController(Concept(service.example_record()))
    page.open()
    assert not page.exampleShown and not page.hasModel
    assert "Not stated" in page.message and "13 values" in page.missing
    page.copyExampleValues()
    built = page.model()
    assert built is not None and page.missing == ""
    page.setInput("jacket_strength", "800")
    page._typing.stop(); page._refresh()
    assert page.model() is not built and page.model().spec.jacket < built.spec.jacket
    page.setInput("jacket_strength", "8e")                       # not a number yet
    page._typing.stop(); page._refresh()
    assert not page.hasModel and page.missing.startswith("Not stated: Jacket strength")


def test_the_gas_is_worked_out_on_demand_and_once(app):
    page = EngineHardwareController(Concept())
    page.open()
    assert not page.gasReady and "speed" not in page.scales
    page.needGas()
    assert page.gasReady and set(page.scales) == {"coolant", "speed", "temperature", "mach", "pressure"}
    gas = page.model().gas
    page.needGas()
    assert page.model().gas is gas
