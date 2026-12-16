"""Controlled Flight (AER-8) in the running application.

A subprocess starts the real shell. Browsing flies nothing; the real buttons
compute the missing upstream steps, fly the five runs, play them and open the
page that is missing. The run also checks that no Qt/QML warning is printed.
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
                  b'property var vs: VehicleStability; property var f: FlightSimulation }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_controlled_flight_runtime.qml")))
    holder = probe.create()
    nav, s, vs, f = (holder.property(k) for k in ("nav", "s", "vs", "f"))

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
        named("ctrlFly").clicked.emit()
        settle(0.05)
        seen = named("ctrlFly").property("text")
        end = time.perf_counter() + 60
        while s.property("busy") and time.perf_counter() < end:
            settle(0.05)
        settle(0.4)
        return seen

    def angle_of(name):
        return named(name).property("rotation")

    out: dict = {"nav_index": nav.indexOfKey("controlledflight")}
    window.setProperty("currentPageIndex", out["nav_index"])
    settle(0.8)
    out["status_before"] = named("ctrlStatus").property("text")
    out["upstream_button_without_vehicle"] = named("ctrlUpstream").property("visible")
    out["open_without_vehicle"] = named("ctrlOpenUpstream").property("text")

    vs.loadExample("small")
    settle(0.3)
    out["upstream_button"] = named("ctrlUpstream").property("visible")
    named("ctrlUpstream").clicked.emit()
    settle(0.3)
    out["ready"] = s.property("ready")
    out["flights_browsing"] = s.started
    out["field"] = named("ctrl_final_deg").property("text")
    out["button_while_flying"] = fly()
    out["status_small"] = named("ctrlStatus").property("text")
    out["rows"] = [named("ctrlRun_" + k) is not None
                   for k in ("none", "pid", "pid_scheduled", "lqr", "lqr_scheduled")]

    # the real slider path: frames move every vehicle, and compute nothing
    s.setFrame(0)
    settle(0.2)
    start = {k: named("ctrlMarker_" + k).property("y") for k in ("none", "lqr")}
    s.setFrame(200)
    settle(0.2)
    out["markers_climb"] = all(named("ctrlMarker_" + k).property("y") < y - 20
                               for k, y in start.items())

    # the panel is drawn at the deflection of its frame, the thin line at the command
    named("ctrlSelect").selected.emit(3)
    settle(0.2)
    out["selected"] = s.property("selectedKey")
    worst, at = 0.0, 0
    for i in range(0, 80):
        s.setFrame(i)
        frame = s.property("frame")
        if abs(frame["wanted"] - frame["delta"]) > worst:
            worst, at = abs(frame["wanted"] - frame["delta"]), i
    s.setFrame(at)
    settle(0.2)
    frame = s.property("frame")
    out["wanted_drawn"] = [angle_of("ctrlWanted"), -57.29577951308232 * frame["wanted"]]
    out["delta_text"] = named("ctrlDeltaLabel").property("text")
    out["delta_deg"] = 57.29577951308232 * frame["delta"]
    out["panel_visible"] = named("ctrlPanel").property("visible")
    out["nozzle_visible_fins"] = named("ctrlNozzle").property("visible")

    named("ctrlPlay").clicked.emit()
    settle(0.6)
    out["plays"] = s.property("frameIndex") > at
    named("ctrlPlay").clicked.emit()
    settle(0.1)
    paused = s.property("frameIndex")
    settle(0.4)
    out["pauses"] = s.property("frameIndex") == paused
    out["flights_after_play"] = s.started

    # a Shape scrolled out of sight is hidden: the software renderer does not clip it
    named("ctrlScroll").setProperty("contentY", 400)
    settle(0.2)
    out["shapes_hidden_when_scrolled_out"] = not named("ctrlWindArrow").property("visible")
    named("ctrlScroll").setProperty("contentY", 0)
    settle(0.2)
    out["shapes_back"] = named("ctrlWindArrow").property("visible")

    for w, h in ((1366, 768), (2560, 1440), (1920, 1080)):
        window.setProperty("width", w)
        window.setProperty("height", h)
        settle(0.3)
    for theme in ("light", "dark"):
        window.setProperty("themeMode", theme)
        settle(0.3)
    for section in (1, 2, 0):
        named("ctrlSection").selected.emit(section)
        settle(0.3)

    # the large example: stale, computed upstream again, flown on its thrust vector
    vs.loadExample("large")
    settle(0.4)
    out["status_stale"] = named("ctrlStatus").property("text")
    out["fly_enabled_stale_upstream"] = named("ctrlFly").property("enabled")
    named("ctrlUpstream").clicked.emit()
    settle(0.3)
    fly()
    out["status_large"] = named("ctrlStatus").property("text")
    out["nozzle_visible_tvc"] = named("ctrlNozzle").property("visible")

    f.setModel(1)
    settle(0.2)
    out["open_six_dof"] = named("ctrlOpenUpstream").property("text")
    named("ctrlOpenUpstream").clicked.emit()
    settle(0.6)
    out["page_after_open"] = window.property("currentPageIndex") == nav.indexOfKey("flightsimulation")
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
    assert run["upstream_button_without_vehicle"] is False
    assert run["open_without_vehicle"] == "Open Vehicle Stability"
    assert run["flights_browsing"] == 0


def test_one_button_computes_the_missing_steps(run):
    assert run["upstream_button"] is True and run["ready"] is True
    assert run["field"] == "90"


def test_the_flights_land_from_the_button(run):
    assert run["button_while_flying"] == "Cancel"
    assert run["status_small"] == "Flown" and run["rows"] == [True] * 5


def test_the_player_moves_every_vehicle_and_computes_nothing(run):
    assert run["markers_climb"] and run["plays"] and run["pauses"]
    assert run["flights_after_play"] == 1


def test_the_close_up_draws_the_stored_angles(run):
    drawn, stored = run["wanted_drawn"]
    assert run["selected"] == "lqr" and drawn == pytest.approx(stored, abs=1e-6)
    assert abs(stored + run["delta_deg"]) > 0.1          # the panel lags its command there
    assert run["delta_text"].startswith(f"δ = {run['delta_deg']:.2f}°")
    assert run["panel_visible"] and not run["nozzle_visible_fins"]
    assert run["nozzle_visible_tvc"]


def test_scrolled_out_shapes_are_hidden(run):
    assert run["shapes_hidden_when_scrolled_out"] and run["shapes_back"]


def test_another_vehicle_is_stale_until_flown(run):
    assert run["status_stale"] == "Stale — fly again"
    assert run["fly_enabled_stale_upstream"] is False
    assert run["status_large"] == "Flown"


def test_six_dof_points_to_flight_simulation(run):
    assert run["open_six_dof"] == "Open Flight Simulation" and run["page_after_open"]


def test_no_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
