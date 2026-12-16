"""Vehicle Sizing (AER-7) in the running application.

A subprocess starts the real shell. Browsing sizes nothing; the real controls
load an example, size it, play the search and hand the rocket over. The run
also checks that no Qt/QML warning is printed.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time

import pytest

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _drive() -> dict:
    sys.path.insert(0, str(PROJECT_ROOT))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32":
        os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

    from PySide6.QtCore import (
        Q_ARG,
        QCoreApplication,
        QEvent,
        QMetaObject,
        Qt,
        QtMsgType,
        QUrl,
        qInstallMessageHandler,
    )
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
    window.setProperty("width", 1920)
    window.setProperty("height", 1080)
    probe = QQmlComponent(engine)
    probe.setData(b'import QtQuick\nimport RocketForge 1.0\nimport "data" as D\n'
                  b'QtObject { property var nav: D.Navigation; property var s: VehicleSizing; '
                  b'property var vs: VehicleStability }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_vehicle_sizing_runtime.qml")))
    holder = probe.create()
    nav, s, vs = (holder.property(k) for k in ("nav", "s", "vs"))

    def settle(seconds=0.3):
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            time.sleep(0.005)

    def named(name):
        stack = [window.contentItem()]
        while stack:
            node = stack.pop()
            if node.objectName() == name:
                return node
            stack.extend(node.childItems())
        return None

    out: dict = {"nav_index": nav.indexOfKey("vehiclesizing")}
    window.setProperty("currentPageIndex", out["nav_index"])
    settle(0.8)
    out["status_before"] = named("sizingStatus").property("text")
    out["size_enabled_empty"] = named("sizingSize").property("enabled")
    out["hint"] = named("sizingMessage").property("text")
    for theme in ("dark", "light"):
        window.setProperty("themeMode", theme)
        settle(0.3)

    # an example fills the real fields; a stepper press then another example must not leave
    # the stepped value standing
    named("sizingExample").selected.emit(0)
    settle()
    out["payload_small"] = named("sizingField_payload_mass").property("text")
    field = named("sizingField_payload_mass")
    QMetaObject.invokeMethod(field, "nudge", Qt.ConnectionType.DirectConnection,
                             Q_ARG("QVariant", 1))
    settle(0.1)
    out["payload_stepped"] = field.property("text")
    named("sizingExample").selected.emit(1)
    settle()
    out["payload_large"] = named("sizingField_payload_mass").property("text")
    out["computations_browsing"] = s.computations

    named("sizingSize").clicked.emit()
    settle(0.2)
    out["status_after"] = named("sizingStatus").property("text")
    out["frame_started_at"] = s.property("frameIndex")
    stage = named("sizingStage")
    short = stage.property("bodyLength")
    end = time.perf_counter() + 20
    while s.property("frameIndex") < s.property("frameCount") - 1 and time.perf_counter() < end:
        settle(0.1)
    settle(0.6)
    out["frame_ended_at"] = s.property("frameIndex")
    out["frame_count"] = s.property("frameCount")
    out["body_grew"] = stage.property("bodyLength") > short
    out["frame_label"] = named("sizingFrameLabel").property("text")
    out["liftoff"] = named("sizingValue_liftoff_mass").property("text")
    out["computations_after_play"] = s.computations

    # the trade through its real button
    named("sizingTradeRun").clicked.emit()
    settle(0.1)
    out["trade_button_busy"] = named("sizingTradeRun").property("text")
    end = time.perf_counter() + 90
    while s.property("tradeBusy") and time.perf_counter() < end:
        settle(0.1)
    settle(0.3)
    out["trade_chart_visible"] = named("sizingTradeChart").property("visible")
    out["trade_text"] = named("sizingTradeText").property("text")

    for w, h in ((1366, 768), (2560, 1440), (1920, 1080)):
        window.setProperty("width", w)
        window.setProperty("height", h)
        settle(0.3)
    for section in (2, 3, 0):
        named("sizingSection").selected.emit(section)
        settle(0.3)

    # the hand-over opens Vehicle Stability on the sized rocket
    named("sizingUse").clicked.emit()
    settle(0.8)
    out["page_after_use"] = window.property("currentPageIndex")
    out["stability_index"] = nav.indexOfKey("vehiclestability")
    out["stability_vehicle"] = vs.property("vehicleName")
    out["stability_example"] = named("vehicleExample").property("currentIndex")
    for key in ("findesign", "controlsurface", "pitchcontrol", "flightsimulation",
                "flightdispersion"):
        window.setProperty("currentPageIndex", nav.indexOfKey(key))
        settle(0.5)
    out["warnings"] = warnings
    return out


@pytest.fixture(scope="module")
def run():
    completed = subprocess.run(
        [sys.executable, str(pathlib.Path(__file__).resolve())], cwd=PROJECT_ROOT,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONUNBUFFERED="1"),
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert completed.returncode == 0, completed.stderr[-3000:]
    lines = [line for line in completed.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, completed.stdout[-2000:] + completed.stderr[-2000:]
    return json.loads(lines[-1][len("RESULT "):])


def test_browsing_and_typing_size_nothing(run):
    assert run["nav_index"] >= 0
    assert run["status_before"] == "Not sized" and run["size_enabled_empty"] is False
    assert run["hint"].startswith("State: Payload mass")
    assert run["computations_browsing"] == 0


def test_loading_an_example_replaces_a_stepped_value(run):
    assert run["payload_small"] == "0.5" and float(run["payload_stepped"]) == 0.6
    assert run["payload_large"] == "100"


def test_sizing_plays_the_search_and_ends_on_the_answer(run):
    assert run["status_after"] == "Sized with warnings"
    assert run["frame_started_at"] == 0
    assert run["frame_ended_at"] == run["frame_count"] - 1 > 3
    assert run["body_grew"]
    assert run["frame_label"].startswith(f"Trial {run['frame_count']} of {run['frame_count']}")
    assert float(run["liftoff"]) > 100.0
    assert run["computations_after_play"] == 1


def test_the_trade_runs_from_its_button(run):
    assert run["trade_button_busy"] == "Cancel"
    assert run["trade_chart_visible"] is True
    assert "give no rocket" in run["trade_text"]        # two low thrust-to-weight values


def test_the_rocket_is_used_on_vehicle_stability(run):
    assert run["page_after_use"] == run["stability_index"]
    assert run["stability_vehicle"] == "Sized rocket" and run["stability_example"] == 2


def test_no_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
