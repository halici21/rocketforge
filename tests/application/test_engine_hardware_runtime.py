"""The Engine Hardware page in the running application (HW1_ENGINE_HARDWARE.md section 9).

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
EXAMPLE = ROOT / "rocketforge" / "data" / "engines" / "example_lox_methane_20kn.json"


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
                  b'QtObject { property var nav: D.Navigation; property var hw: EngineHardware;'
                  b' property var concept: EngineConcept }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_engine_hardware_runtime.qml")))
    holder = probe.create()
    nav, hw, concept = (holder.property(n) for n in ("nav", "hw", "concept"))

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
    window.setProperty("currentPageIndex", nav.indexOfKey("enginehardware"))
    out["example"] = until(lambda: hw.property("hasModel"))
    settle()
    texts, cut = words()
    out["empty_title"] = [t for t in texts if t in ("No 3D view here", "Building the solid model")]
    out["scene"] = named("hardwareScene") is not None
    out["texts"], out["cut"] = texts, {"example": cut}
    view = named("hardwareView")
    for index, name in ((1, "cooling"), (2, "gas")):
        view.selected.emit(index)
        settle()
        if name == "gas":
            out["gas"] = until(lambda: hw.property("gasReady"))
            settle()
        texts, cut = words()
        out[name + "_texts"], out["cut"][name] = texts, cut
    out["chart"] = named("hardwareCurve") is not None

    view.selected.emit(0)
    assert concept.loadRecordJson(EXAMPLE.read_text("utf-8"))
    hw.showExample(False)
    settle()
    out["recorded_waits"] = [hw.property("hasModel"), hw.property("missing"), hw.property("message")]
    out["cut"]["waiting"] = words()[1]
    QMetaObject.invokeMethod(named("hardwareCopyExample"), "clicked")
    out["recorded"] = until(lambda: hw.property("hasModel"))
    field = named("hardware_jacket_strength")
    field.setProperty("text", "800")
    QMetaObject.invokeMethod(field, "edited")
    settle(1.0)
    until(lambda: hw.property("hasModel"))
    out["after_edit"] = [t for t in words()[0] if "→" in t][:2]

    window.setProperty("currentPageIndex", nav.indexOfKey("engineconcept"))
    settle(0.6)
    out["left"] = named("hardwareView") is None
    window.setProperty("currentPageIndex", nav.indexOfKey("enginehardware"))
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
    assert run["empty_title"] == ["No 3D view here"]
    assert "Jacket wall" in run["texts"] and "Dome" in run["texts"]


def test_each_view_has_its_own_numbers(run):
    assert "Heat taken up" in run["cooling_texts"] and "Jacket wall" not in run["cooling_texts"]
    assert run["chart"] and run["gas"]
    assert "Flow speed" in run["gas_texts"]
    assert any("without friction" in text for text in run["gas_texts"])


def test_a_recorded_concept_waits_for_its_values(run):
    built, missing, message = run["recorded_waits"]
    assert built is False and "13 values" in missing and "Not stated" in message
    assert run["recorded"] is True
    assert run["after_edit"] and run["after_edit"] != ["3.55 → 4.0 mm"]


def test_the_page_comes_back(run):
    assert run["left"] and run["back"]


def test_no_text_is_cut(run):
    assert {k: v for k, v in run["cut"].items() if v} == {}


def test_no_qml_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
