"""The Tank Hardware page in the running application (HW3_TANK_HARDWARE.md section 7).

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
                  b'QtObject { property var nav: D.Navigation; property var hw: TankHardware }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_tank_hardware_runtime.qml")))
    holder = probe.create()
    nav, hw = holder.property("nav"), holder.property("hw")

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

    out: dict = {"before": hw.property("hasModel"), "cut": {}}
    window.setProperty("width", 1366)
    window.setProperty("height", 768)
    window.setProperty("currentPageIndex", nav.indexOfKey("tankhardware"))
    out["example"] = until(lambda: hw.property("hasModel"))
    settle()
    out["part_texts"], out["cut"]["parts"] = words()
    out["scene"] = named("tankHardwareScene") is not None
    view = named("tankHardwareView")
    view.selected.emit(1)
    settle()
    out["start_texts"], out["cut"]["expulsion"] = words()
    out["charts"] = [named("tankHardwareCurve_" + k) is not None for k in ("tank", "bottle")]
    QMetaObject.invokeMethod(named("tankHardwarePlay"), "clicked")
    out["played"] = until(lambda: hw.property("share") >= 1.0, 90.0)
    settle()
    out["end_texts"] = words()[0]
    view.selected.emit(2)
    settle()
    out["stress_texts"], out["cut"]["stress"] = words()
    view.selected.emit(0)
    hw.showExample(False)
    settle()
    out["empty_texts"], out["cut"]["empty"] = words()
    window.setProperty("currentPageIndex", nav.indexOfKey("feednetwork"))
    settle(0.6)
    out["left"] = named("tankHardwareView") is None
    hw.showExample(True)
    window.setProperty("currentPageIndex", nav.indexOfKey("tankhardware"))
    out["back"] = until(lambda: hw.property("hasModel"))
    settle()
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
    assert "No 3D view here" in run["part_texts"] and "0.74 → 0.8 mm" in run["part_texts"]


def test_the_expulsion_plays_until_the_bottle_is_at_its_lowest_pressure(run):
    assert run["charts"] == [True, True]
    assert "300 bar" in run["start_texts"] and "0 % out" in run["start_texts"]
    assert run["played"] is True and "20 bar" in run["end_texts"] and "100 % out" in run["end_texts"]


def test_the_stress_view_says_what_its_colours_leave_out(run):
    assert "Allowed stress, tanks" in run["stress_texts"]
    assert any("not in the colours" in text for text in run["stress_texts"])


def test_without_computed_tanks_the_page_says_what_to_compute(run):
    assert any("Compute Tank Geometry" in text for text in run["empty_texts"])


def test_the_page_comes_back(run):
    assert run["left"] and run["back"]


def test_no_text_is_cut(run):
    assert {view: texts for view, texts in run["cut"].items() if texts} == {}


def test_qt_is_quiet(run):
    assert run["warnings"] == []


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
