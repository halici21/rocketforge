"""Three-Axis Control (AER-9) in the running application.

A subprocess starts the real shell. Browsing flies nothing; the real buttons
compute the missing upstream steps, fly the runs, play them and choose the
flight. The run also checks that no Qt/QML warning is printed.
"""

from __future__ import annotations

import json
import math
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
                  b'QtObject { property var nav: D.Navigation; property var s: ThreeAxisControl; '
                  b'property var vs: VehicleStability }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_three_axis_runtime.qml")))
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

    def fly():
        named("axisFly").clicked.emit()
        settle(0.05)
        seen = named("axisFly").property("text")
        end = time.perf_counter() + 90
        while s.property("busy") and time.perf_counter() < end:
            settle(0.05)
        settle(0.4)
        return seen

    out: dict = {"nav_index": nav.indexOfKey("threeaxiscontrol")}
    window.setProperty("currentPageIndex", out["nav_index"])
    settle(0.8)
    out["status_before"] = named("axisStatus").property("text")
    out["open_without_vehicle"] = named("axisOpenUpstream").property("text")

    vs.loadExample("small")
    settle(0.3)
    named("axisUpstream").clicked.emit()
    settle(0.3)
    out["ready"] = s.property("ready")
    out["flights_browsing"] = s.started
    out["field"] = named("axis_cant_deg").property("text")
    out["roll_field_visible"] = named("axis_roll_kp").property("visible")
    out["button_while_flying"] = fly()
    out["status_small"] = named("axisStatus").property("text")
    out["rows"] = [named("axisRun_" + k) is not None
                   for k in ("none", "pitch", "pitch_yaw", "three_axis")]

    # the body turns by the stored roll angle, the panels carry their stored deflections
    named("axisSelect").selected.emit(2)
    settle(0.2)
    out["selected"] = s.property("selectedKey")
    s.setFrame(45)
    settle(0.2)
    frame = s.property("frame")
    out["body_rotation"] = [named("axisBody").property("rotation"), math.degrees(frame["roll"])]
    out["panel_rotations"] = [named(f"axisPanel_{k}").property("rotation") for k in (1, 2, 3, 4)]
    sizes = [named(f"axisPush_{k}").property("size") for k in (1, 2, 3, 4)]
    largest = max(range(4), key=lambda k: abs(sizes[k]))
    out["push_shares"] = [[a / sizes[largest], b / frame["panels"][largest]]
                          for a, b in zip(sizes, frame["panels"])]
    out["nozzle_visible_fins"] = named("axisNozzle").property("visible")
    nose, target = named("axisNose_pitch_yaw"), named("axisTarget")
    out["nose_drawn"] = [
        (nose.property("x") + nose.property("width") / 2 - target.property("cx"))
        / target.property("k"),
        (target.property("cy") - nose.property("y") - nose.property("height") / 2)
        / target.property("k")]
    out["nose_stored"] = [frame["right"], frame["up"]]

    marker = named("axisMarker_three_axis").property("y")
    named("axisPlay").clicked.emit()
    # The player starts at its own playhead, so wait for the frame, not for a time.
    end = time.perf_counter() + 20
    while s.property("frameIndex") <= 45 and time.perf_counter() < end:
        settle(0.05)
    settle(0.1)
    out["plays"] = s.property("frameIndex") > 45
    named("axisPlay").clicked.emit()
    settle(0.1)
    paused = s.property("frameIndex")
    settle(0.4)
    out["pauses"] = s.property("frameIndex") == paused
    out["marker_climbs"] = named("axisMarker_three_axis").property("y") < marker
    out["flights_after_play"] = s.started

    # a Shape scrolled out of sight is hidden: the software renderer does not clip it
    s.setFrame(45)
    settle(0.2)
    out["arrow_before"] = named("axisForceArrow").property("visible")
    named("axisScroll").setProperty("contentY", 480)
    settle(0.2)
    out["arrow_scrolled_out"] = named("axisForceArrow").property("visible")
    named("axisScroll").setProperty("contentY", 0)

    for w, h in ((1366, 768), (2560, 1440), (1920, 1080)):
        window.setProperty("width", w)
        window.setProperty("height", h)
        settle(0.3)
    for theme in ("light", "dark"):
        window.setProperty("themeMode", theme)
        settle(0.3)
    for section in (1, 2, 0):
        named("axisSection").selected.emit(section)
        settle(0.2)
    named("axisLaw").selected.emit(2)
    settle(0.2)
    out["status_after_law"] = named("axisStatus").property("text")

    vs.loadExample("large")
    settle(0.4)
    named("axisUpstream").clicked.emit()
    settle(0.3)
    out["roll_field_visible_tvc"] = named("axis_roll_kp").property("visible")
    out["roll_note_tvc"] = named("axisRollNote").property("text")
    fly()
    out["status_large"] = named("axisStatus").property("text")
    out["nozzle_visible_tvc"] = named("axisNozzle").property("visible")
    out["selected_tvc"] = s.property("selectedKey")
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


def test_browsing_flies_nothing_and_names_the_missing_page(run):
    assert run["nav_index"] >= 0 and run["status_before"] == "Not flown"
    assert run["open_without_vehicle"] == "Open Vehicle Stability"
    assert run["ready"] is True and run["flights_browsing"] == 0 and run["field"] == "0.5"


def test_the_flights_land_from_the_button(run):
    assert run["button_while_flying"] == "Cancel"
    assert run["status_small"] == "Flown" and run["rows"] == [True] * 4


def test_the_rear_view_draws_the_stored_angles(run):
    assert run["selected"] == "pitch_yaw"
    drawn, stored = run["body_rotation"]
    assert drawn == pytest.approx(stored, abs=1e-6) and abs(stored) > 5.0
    assert run["panel_rotations"] == pytest.approx([0.0, 90.0, 180.0, 270.0])
    for drawn, stored in run["push_shares"]:
        assert drawn == pytest.approx(stored, abs=1e-6)
    assert run["nozzle_visible_fins"] is False and run["nozzle_visible_tvc"] is True


def test_the_nose_sits_where_it_points(run):
    assert run["nose_drawn"] == pytest.approx(run["nose_stored"], abs=1e-6)


def test_the_player_moves_every_vehicle_and_computes_nothing(run):
    assert run["plays"] and run["pauses"] and run["marker_climbs"]
    assert run["flights_after_play"] == 1


def test_scrolled_out_shapes_are_hidden(run):
    assert run["arrow_before"] is True and run["arrow_scrolled_out"] is False


def test_another_law_is_stale_and_a_thrust_vector_hides_the_roll_fields(run):
    assert run["status_after_law"] == "Stale — fly again"
    assert run["roll_field_visible"] is True and run["roll_field_visible_tvc"] is False
    assert "thrust line" in run["roll_note_tvc"]
    assert run["status_large"] == "Flown" and run["selected_tvc"] == "pitch_yaw"


def test_no_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
