"""AER-12: the PID Design page and Pitch Control's computation in turns in the running application.

A subprocess starts the real shell, designs, picks on the map with a real mouse
click, walks, hands the gains over, and checks that no Qt/QML warning is printed.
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
        QCoreApplication,
        QEvent,
        QPointF,
        Qt,
        QtMsgType,
        QUrl,
        qInstallMessageHandler,
    )
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent
    from PySide6.QtTest import QTest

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
                  b'QtObject { property var nav: D.Navigation; property var d: PidDesign; property var c: ControlSurface; '
                  b'property var p: PitchControl; property var vs: VehicleStability }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_pid_design_runtime.qml")))
    holder = probe.create()
    nav, d, c, p, vs = (holder.property(k) for k in ("nav", "d", "c", "p", "vs"))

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

    out: dict = {}
    window.setProperty("currentPageIndex", nav.indexOfKey("piddesign"))
    settle(0.5)
    out["upstream"] = d.property("upstreamMessage")
    vs.loadExample("small")
    settle(0.2)
    c.compute()
    settle(0.3)

    # Pitch Control: the page lives while it computes
    window.setProperty("currentPageIndex", nav.indexOfKey("pitchcontrol"))
    settle(0.5)
    named("pitchMotor").selected.emit(1)
    settle(0.2)
    began = time.perf_counter()
    named("pitchCompute").clicked.emit()
    out["click"] = time.perf_counter() - began
    out["while"] = [p.property("busy"), named("pitchCompute").property("text"),
                    named("pitchStatus").property("text")]
    longest, last = 0.0, time.perf_counter()
    while p.property("busy") and last - began < 60:
        app.processEvents()
        now = time.perf_counter()
        longest, last = max(longest, now - last), now
    settle(0.3)
    out["pitch"] = [named("pitchCompute").property("text"), len(p.property("runNames")), longest]

    named("pitchToDesign").clicked.emit()
    settle(0.5)
    out["page"] = window.property("currentPageIndex") == nav.indexOfKey("piddesign")
    out["chooser"] = named("designMotor").property("currentIndex")
    out["before"] = named("pidDesignStatus").property("text")
    named("designCompute").clicked.emit()
    settle(0.6)
    out["status"] = named("pidDesignStatus").property("text")
    out["shown"] = d.property("shown")
    out["points"] = [named("designPoint_" + k).property("visible") for k in ("stated", "design")]
    out["rows"] = [named("designLoop_" + k) is not None
                   for k in ("stated", "design", "picked", "nichols", "lqr")]

    area = named("designMapArea")

    def at(share_x, share_y):
        spot = area.mapToScene(QPointF(share_x * area.width(), share_y * area.height()))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         spot.toPoint())
        settle(0.2)
        g = d.property("shownPoint")
        m = d.property("mapDrawing")
        return [g["kp"] / m["kpMax"], g["kd"] / m["kdMax"], d.property("shown")]

    out["picked"] = at(0.1, 0.9)
    out["picked_row"] = named("designLoop_picked") is not None
    out["use"] = [named("designUse").property("enabled")]
    at(0.9, 0.2)
    out["use"].append(named("designUse").property("enabled"))
    out["unstable"] = named("designShown").property("text")

    named("designWalk").clicked.emit()
    settle(1.2)
    out["walking"] = [d.property("walkIndex"), named("designWalk").property("text")]
    named("designWalk").clicked.emit()
    settle(0.2)
    stopped = d.property("walkIndex")
    settle(0.5)
    out["paused"] = [stopped, d.property("walkIndex")]
    named("designWalk").clicked.emit()
    settle(0.3)
    named("designShow").selected.emit(1)
    settle(0.5)
    out["back"] = d.property("shown")

    # the curve is cut to the plot in pixels
    plane = named("designNyquist")
    out["plane"] = [plane.property("xMin"), plane.property("xMax"), plane.property("yMax"),
                    named("designCircle").width()]
    named("designUse").clicked.emit()
    settle(0.3)
    out["used"] = [p.property("inputValues")["kp"], named("pidDesignStatus").property("text")]
    for theme in ("light", "dark"):
        window.setProperty("themeMode", theme)
        settle(0.3)
    window.setProperty("width", 1366)
    window.setProperty("height", 768)
    settle(0.4)
    left = named("designScroll")
    out["narrow"] = [named("designUse").mapToItem(left, QPointF(0, 0)).x()
                     + named("designUse").width(), left.width()]
    window.setProperty("currentPageIndex", nav.indexOfKey("pitchcontrol"))
    settle(0.5)
    button = named("pitchCompute")
    out["pitch_narrow"] = button.mapToScene(QPointF(button.width(), 0)).x()
    window.setProperty("currentPageIndex", nav.indexOfKey("piddesign"))
    settle(0.4)
    vs.loadExample("large")
    settle(0.2)
    c.compute()
    settle(0.3)
    out["hint"] = named("designHint").property("text")
    out["enabled"] = named("designCompute").property("enabled")
    window.setProperty("currentPageIndex", nav.indexOfKey("home"))
    settle(0.4)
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


def test_pitch_control_lives_while_it_computes(run):
    assert run["while"] == [True, "Computing…", "Computing"] and run["click"] < 0.5
    label, runs, longest = run["pitch"]
    assert label == "Compute" and runs == 10
    assert longest < 1.0                 # one turn; the whole took 2-3 s in one block


def test_the_design_page_follows_pitch_control(run):
    assert run["upstream"] and run["page"] and run["chooser"] == 1
    assert run["before"] == "Not computed" and run["status"] == "Designed, with warnings"
    assert run["shown"] == "design" and run["points"] == [True, True]
    assert run["rows"] == [True, True, False, True, True]


def test_a_click_on_the_map_picks_that_point(run):
    kp, kd, shown = run["picked"]
    assert kp == pytest.approx(0.1, abs=0.01) and kd == pytest.approx(0.1, abs=0.01)
    assert shown == "picked" and run["picked_row"]
    assert run["use"] == [True, False] and "unstable" in run["unstable"]


def test_the_walk_plays_pauses_and_yields(run):
    index, text = run["walking"]
    assert 1 <= index < 47 and text == "Pause"
    assert run["paused"][0] == run["paused"][1] and run["back"] == "design"


def test_the_plane_keeps_one_scale_and_the_gains_go_over(run):
    lo, hi, top, circle = run["plane"]
    assert (lo, hi) == (-2.7, 1.5) and top > 0.6 and circle > 50
    assert run["used"] == ["0.23", "Designed, with warnings"]


def test_nothing_leaves_a_narrow_window(run):
    right, width = run["narrow"]
    assert right <= width + 1
    assert run["pitch_narrow"] <= 1366


def test_a_thrust_vector_says_why_no_motor_can_turn_it(run):
    assert "gimbal" in run["hint"] and run["enabled"] is False


def test_no_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
