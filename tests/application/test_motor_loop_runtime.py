"""AER-11: the motor choosers of Pitch Control and Controlled Flight in the running application.

A subprocess starts the real shell, chooses the motors with the real controls,
computes and flies, and checks that no Qt/QML warning is printed.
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
                  b'QtObject { property var nav: D.Navigation; property var s: ControlledFlight; '
                  b'property var p: PitchControl; property var vs: VehicleStability }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_motor_loop_runtime.qml")))
    holder = probe.create()
    nav, s, p, vs = (holder.property(k) for k in ("nav", "s", "p", "vs"))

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
    vs.loadExample("small")
    settle(0.2)
    window.setProperty("currentPageIndex", nav.indexOfKey("controlledflight"))
    settle(0.6)
    named("ctrlUpstream").clicked.emit()
    settle(0.3)
    out["switch_before"] = named("ctrlShowMotor").property("visible")
    named("ctrlMotor").selected.emit(2)
    settle(0.2)
    out["chooser"] = [named("ctrlMotor").property("currentIndex"), s.property("motorIndex")]
    named("ctrlFly").clicked.emit()
    end = time.perf_counter() + 90
    while s.property("busy") and time.perf_counter() < end:
        settle(0.05)
    settle(0.4)
    out["switch_after"] = named("ctrlShowMotor").property("visible")
    out["rows"] = [named("ctrlMotorRun_" + k) is not None
                   for k in ("pid", "pid_scheduled", "lqr", "lqr_scheduled")]
    named("ctrlSelect").selected.emit(1)
    s.setFrame(40)
    settle(0.2)
    out["motor_label"] = named("ctrlMotorLabel").property("text")
    named("ctrlShowMotor").selected.emit(0)
    settle(0.2)
    out["stated_label"] = named("ctrlMotorLabel").property("text")
    out["shows"] = s.property("showMotor")
    out["started"] = s.started
    named("ctrlShowMotor").selected.emit(1)

    window.setProperty("currentPageIndex", nav.indexOfKey("pitchcontrol"))
    settle(0.6)
    named("pitchMotor").selected.emit(1)
    settle(0.2)
    out["pitch_stale"] = named("pitchStatus").property("text")
    named("pitchCompute").clicked.emit()       # computes in turns of the event loop
    end = time.perf_counter() + 60
    while p.property("busy") and time.perf_counter() < end:
        settle(0.05)
    settle(0.3)
    out["pitch_runs"] = len(p.property("runNames"))
    p.setRun(8)
    p.setFrame(30)
    settle(0.3)
    out["pitch_frame"] = named("pitchFrameLabel").property("text")
    for theme in ("light", "dark"):
        window.setProperty("themeMode", theme)
        settle(0.2)
    window.setProperty("width", 1366)
    window.setProperty("height", 768)
    settle(0.3)
    vs.loadExample("large")
    settle(0.2)
    s.computeUpstream()
    settle(0.3)
    out["pitch_hint"] = named("pitchHint").property("text")
    out["compute_enabled"] = named("pitchCompute").property("enabled")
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


def test_the_motor_flights_land_and_the_switch_shows_one_set(run):
    assert run["chooser"] == [2, 2]
    assert run["switch_before"] is False and run["switch_after"] is True
    assert run["rows"] == [True] * 4
    assert run["motor_label"].startswith("load angle") and run["stated_label"] == ""
    assert run["shows"] is False and run["started"] == 1


def test_pitch_control_plays_the_motors_responses(run):
    assert run["pitch_stale"] == "Stale — compute again" and run["pitch_runs"] == 10
    assert run["pitch_frame"].startswith("Gust · PID, DC servo · t ")


def test_a_thrust_vector_says_why_no_motor_can_fly(run):
    assert "gimbal" in run["pitch_hint"] and run["compute_enabled"] is False


def test_no_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
