"""A Route capture shows the end state of a transition, not a moment of it.

Qt advances an animation per drawn frame, so on a busy machine a fade outlasts
a fixed delay. A capture step therefore waits until no transition is running,
and fails, naming what still runs, when that takes too long.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402

from rocketforge.application import navsmoke  # noqa: E402

#: Three Repeater delegates that fade for 400 ms, beside motion without an end.
SCENE = b"""
import QtQuick
Window {
    id: win
    visible: true; width: 90; height: 60
    property color band: "#ff0000"
    Row {
        Repeater {
            model: 3
            Rectangle {
                width: 30; height: 30; color: win.band
                Behavior on color { ColorAnimation { duration: 400 } }
            }
        }
    }
    Item {
        id: mover
        SequentialAnimation {
            running: true; loops: Animation.Infinite
            NumberAnimation { target: mover; property: "x"; to: 9; duration: 200 }
        }
        FrameAnimation { running: true }
    }
}
"""


@pytest.fixture()
def window(qt_app):
    engine = QQmlApplicationEngine()
    engine.loadData(SCENE)
    window = engine.rootObjects()[0]
    assert isinstance(window, QQuickWindow)
    yield window
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _route(window, action):
    """A Route of the scene: only the shell lookups of the constructor are left out."""
    route = navsmoke.Route.__new__(navsmoke.Route)
    route.window = window
    route.steps = [("fade", lambda: window.setProperty("band", "#0000ff")),
                   ("capture:end", action)]
    return route


def test_a_capture_waits_for_the_fades_of_repeater_delegates(qt_app, window):
    seen = []

    def capture():
        image = window.grabWindow()
        seen.extend(image.pixelColor(x, 15).name() for x in (15, 45, 75))

    result = _route(window, capture).run(qt_app, 20, [])
    assert result["status"] == "ok", result
    assert seen == ["#0000ff"] * 3


def test_a_transition_that_does_not_end_fails_the_capture(qt_app, window, monkeypatch):
    monkeypatch.setattr(navsmoke, "SETTLE_LIMIT_S", 0.1)
    taken = []
    result = _route(window, lambda: taken.append(True)).run(qt_app, 20, [])
    assert result["status"] == "step-failed"
    assert result["step"] == "capture:end"
    assert "3 transition(s) still running" in result["error"]
    assert taken == []
