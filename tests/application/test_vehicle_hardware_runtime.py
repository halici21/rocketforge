"""The Vehicle Hardware page in the running application (HW2_VEHICLE_HARDWARE.md section 7).

The real shell runs in a subprocess. The offscreen platform has no 3D renderer, so this also
checks what the page says there: the sizes stay, and the reason for the missing picture stands
in its place.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _drive() -> dict:
    sys.path.insert(0, str(ROOT))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32":
        os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
    from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QtMsgType, QUrl, qInstallMessageHandler
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent

    import main as app_main

    warnings: list[str] = []
    qInstallMessageHandler(lambda kind, _c, message: warnings.append(str(message))
                           if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg) else None)
    app_main.configure_application()
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    engine, _env = app_main.build_engine(app)
    engine.load(QUrl.fromLocalFile(str(app_main.UI_DIR / "Main.qml")))
    window = engine.rootObjects()[0]
    probe = QQmlComponent(engine)
    probe.setData(b'import QtQuick\nimport RocketForge 1.0\nimport "data" as D\n'
                  b'QtObject { property var nav: D.Navigation; property var hw: VehicleHardware;'
                  b' property var vehicle: VehicleStability }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_vehicle_hardware_runtime.qml")))
    holder = probe.create()
    nav, hw, vehicle = (holder.property(n) for n in ("nav", "hw", "vehicle"))

    def settle(seconds=0.3):
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def until(true, seconds=60.0):
        end = time.perf_counter() + seconds
        while not true() and time.perf_counter() < end:
            settle(0.05)
        return bool(true())

    def items():
        stack = [window.contentItem()]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(node.childItems())

    def named(name):
        return next((i for i in items() if i.objectName() == name), None)

    def words():
        """Every text on the page, and those that are wider than their place."""
        texts, cut = [], []
        for node in items():
            text = node.property("text")
            if isinstance(text, str) and text and node.property("paintedWidth") is not None and node.isVisible():
                texts.append(text)
                if node.property("truncated"):
                    cut.append(text)
        return texts, cut

    out: dict = {"before": hw.property("hasModel")}
    window.setProperty("width", 1366)
    window.setProperty("height", 768)
    window.setProperty("currentPageIndex", nav.indexOfKey("vehiclehardware"))
    out["example"] = until(lambda: hw.property("hasModel"))
    settle()
    texts, cut = words()
    out["body_texts"], out["cut"] = texts, {"example": cut}
    out["scene"] = named("vehicleHardwareScene") is not None
    view = named("vehicleHardwareView")
    view.selected.emit(1)
    settle()
    out["burn"] = [named("vehicleHardwareBurn_cgText").property("text")]
    QMetaObject.invokeMethod(named("vehicleHardwarePlay"), "clicked")
    out["played"] = until(lambda: hw.property("time") >= hw.property("burnTime"), 90.0)
    settle()
    out["burn"].append(named("vehicleHardwareBurn_cgText").property("text"))
    out["cut"]["burn"] = words()[1]
    view.selected.emit(2)
    settle()
    out["load_texts"], out["cut"]["loads"] = words()
    out["charts"] = [named("vehicleHardwareCurve_" + k) is not None for k in ("moment", "compression")]

    view.selected.emit(0)
    vehicle.loadExample("small")
    hw.showExample(False)
    settle()
    out["waits"] = [hw.property("hasModel"), hw.property("missing")]
    named("vehicleHardwareKind").selected.emit(1)
    settle()
    out["solid"] = [hw.property("liquid"), named("vehicleHardware_propellant_density") is not None,
                    named("vehicleHardware_mixture_ratio") is None]
    QMetaObject.invokeMethod(named("vehicleHardwareCopyExample"), "clicked")
    settle()
    for key, text in (("mach", "0.5"), ("altitude", "300"), ("time", "0.5"), ("propellant_density", "1700")):
        field = named("vehicleHardware_" + key)
        field.setProperty("text", text)
        QMetaObject.invokeMethod(field, "edited")
        settle(0.1)
    out["own"] = until(lambda: hw.property("hasModel"), 20.0)
    settle()
    out["own_message"] = hw.property("message")
    out["own_texts"], out["cut"]["own"] = words()

    window.setProperty("currentPageIndex", nav.indexOfKey("vehiclestability"))
    settle(0.6)
    out["left"] = named("vehicleHardwareView") is None
    window.setProperty("currentPageIndex", nav.indexOfKey("vehiclehardware"))
    settle(0.8)
    out["back"] = hw.property("hasModel")
    out["warnings"] = warnings
    return out


@pytest.fixture(scope="module")
def run() -> dict:
    done = subprocess.run([sys.executable, "-X", "faulthandler", __file__], capture_output=True, text=True,
                          encoding="utf-8", timeout=420, cwd=ROOT)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert done.returncode == 0 and lines, done.stdout[-2000:] + done.stderr[-4000:]
    return json.loads(lines[-1][7:])


def test_the_example_is_built_when_the_page_opens_and_not_before(run):
    assert run["before"] is False and run["example"] is True


def test_without_a_3d_renderer_the_sizes_stay_and_the_reason_is_given(run):
    assert run["scene"] is False
    assert "No 3D view here" in run["body_texts"] and "Oxidiser tank, barrel" in run["body_texts"]


def test_the_burn_plays_to_its_end_and_moves_the_centre_of_gravity(run):
    assert run["played"] is True
    assert run["burn"][0] != run["burn"][1]


def test_the_loads_have_their_numbers_and_curves(run):
    assert "Largest bending moment" in run["load_texts"] and run["charts"] == [True, True]


def test_the_vehicle_in_use_waits_for_its_values_and_is_then_sized(run):
    built, missing = run["waits"]
    assert built is False and "19 values" in missing
    assert run["solid"] == [False, True, True]
    assert run["own"] is True, run["own_message"]
    assert any("thrust curve" in text for text in run["own_texts"])


def test_the_page_comes_back(run):
    assert run["left"] and run["back"]


def test_no_text_is_cut(run):
    assert {k: v for k, v in run["cut"].items() if v} == {}


def test_no_qml_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
