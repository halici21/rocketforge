"""Actuators (AER-10) in the running application.

A subprocess starts the real shell. Browsing computes nothing; the real
buttons compute, play the step and hand a motor back to Control Surfaces.
The run also checks that no Qt/QML warning is printed.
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
                  b'QtObject { property var nav: D.Navigation; property var a: Actuators; '
                  b'property var cs: ControlSurface; property var vs: VehicleStability }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_actuator_runtime.qml")))
    holder = probe.create()
    nav, a, cs, vs = (holder.property(k) for k in ("nav", "a", "cs", "vs"))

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

    out: dict = {"nav_index": nav.indexOfKey("actuators"),
                 "family": [nav.indexOfKey(k) for k in ("controlsurface", "actuators",
                                                        "pitchcontrol")]}
    window.setProperty("currentPageIndex", out["nav_index"])
    settle(0.8)
    out["status_before"] = named("actStatus").property("text")

    vs.loadExample("small")
    settle(0.3)
    out["upstream_before"] = a.property("hasUpstream")
    cs.compute()
    settle(0.3)
    out["upstream_after"] = a.property("hasUpstream")
    out["computations_browsing"] = a.computations
    out["field"] = named("act_servo_t60").property("text")
    named("actCompute").clicked.emit()
    settle(0.4)
    out["status_small"] = named("actStatus").property("text")
    out["computations"] = a.computations

    a.setFrame(60)
    settle(0.2)
    out["servo_drawn"] = [named("actServoView").property("angle"), a.property("frameServoDeg")]
    out["stepper_drawn"] = [named("actStepperView").property("angle"),
                            a.property("frameStepperDeg")]
    out["label"] = named("actFrameLabel").property("text")
    named("actPlay").clicked.emit()
    settle(0.6)
    out["plays"] = a.property("frameIndex") != 60
    named("actPlay").clicked.emit()
    settle(0.1)
    paused = a.property("frameIndex")
    settle(0.3)
    out["pauses"] = a.property("frameIndex") == paused
    out["computations_after_play"] = a.computations

    named("actApplyServo").clicked.emit()
    settle(0.3)
    out["control_stale"] = cs.property("resultStale")
    out["own_status_after_apply"] = named("actStatus").property("text")

    for w, h in ((1366, 768), (2560, 1440), (1920, 1080)):
        window.setProperty("width", w)
        window.setProperty("height", h)
        settle(0.3)
    for theme in ("light", "dark"):
        window.setProperty("themeMode", theme)
        settle(0.3)
    named("actScroll").setProperty("contentY", 600)
    settle(0.2)
    named("actScroll").setProperty("contentY", 0)

    vs.loadExample("large")
    settle(0.3)
    cs.compute()
    settle(0.3)
    out["status_large_before"] = named("actStatus").property("text")
    named("actCompute").clicked.emit()
    settle(0.5)
    out["status_large"] = named("actStatus").property("text")
    window.setProperty("currentPageIndex", nav.indexOfKey("home"))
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


def test_the_page_sits_between_control_surfaces_and_pitch_control(run):
    ctl, act, pitch = run["family"]
    assert run["nav_index"] == act and ctl < act < pitch


def test_browsing_computes_nothing(run):
    assert run["status_before"] == "Not computed"
    assert run["upstream_before"] is False and run["upstream_after"] is True
    assert run["computations_browsing"] == 0
    assert float(run["field"]) == pytest.approx(0.12)


def test_compute_from_the_button(run):
    assert run["computations"] == 1 and run["status_small"].startswith("Computed")


def test_the_panels_turn_to_the_stored_angles(run):
    for drawn, stored in (run["servo_drawn"], run["stepper_drawn"]):
        assert drawn == pytest.approx(stored, abs=1e-9) and stored > 1.0
    assert run["label"].startswith("t = ")


def test_the_player_moves_and_computes_nothing(run):
    assert run["plays"] and run["pauses"]
    assert run["computations_after_play"] == 1


def test_handing_the_servo_back_stales_only_control_surfaces(run):
    assert run["control_stale"] is True
    assert run["own_status_after_apply"].startswith("Computed")


def test_a_new_vehicle_is_stale_until_computed(run):
    assert run["status_large_before"].startswith("Stale")
    assert run["status_large"].startswith("Computed")


def test_no_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
