"""RFPlotSurface on an axis whose ends differ only by rounding.

Its tick loop adds the step until it passes the end of the axis. A step too
small to change the value made that loop endless and froze the window.
"""

from __future__ import annotations

import json
import math
import pathlib
import threading

import pytest
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, Qt, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine

UI = pathlib.Path(__file__).resolve().parents[2] / "ui"


@pytest.fixture(scope="module")
def axis(qt_app):
    """axis(lo, hi) -> [x ticks, y ticks], each [[tick value, label], ...]"""
    engine = QQmlEngine()
    warnings: list[str] = []
    engine.warnings.connect(lambda found: warnings.extend(w.toString() for w in found))
    component = QQmlComponent(engine)
    component.setData(b'''
import QtQuick
import "components"
RFPlotSurface {
    id: s
    width: 600; height: 400
    // the limits in the order that never passes through a reversed axis
    function axis(lo, hi) {
        s.xMin = -1e300; s.xMax = hi; s.xMin = lo
        s.yMin = -1e300; s.yMax = hi; s.yMin = lo
        return JSON.stringify([s.xTicks.map(function (v) { return [v, s.xFormat(v)] }),
                               s.yTicks.map(function (v) { return [v, s.yFormat(v)] })])
    }
}''', QUrl.fromLocalFile(str(UI / "_plot_constant_probe.qml")))
    surface = component.create()
    assert surface is not None, component.errorString()

    def call(lo, hi):
        # a loop that never ends is stopped and fails, instead of hanging the run
        guard = threading.Timer(5, lambda: engine.setInterrupted(True))
        guard.start()
        try:
            out = QMetaObject.invokeMethod(surface, "axis", Qt.DirectConnection,
                                           Q_RETURN_ARG("QVariant"),
                                           Q_ARG("QVariant", lo), Q_ARG("QVariant", hi))
        finally:
            guard.cancel()
            stopped = engine.isInterrupted()
            engine.setInterrupted(False)
        assert not stopped, f"axis({lo!r}, {hi!r}) did not return"
        assert warnings == []
        return json.loads(out)

    yield call
    surface.deleteLater()
    engine.deleteLater()


@pytest.mark.parametrize("value", [300.0, 1.4, 101325.0, 3614.97, 1024.0, -300.0, -1024.0, 1e12])
@pytest.mark.parametrize("ulps", [1, 2, 3, 4, 8, 50])
def test_a_constant_but_for_rounding_ends(axis, value, ulps):
    hi = value
    for _ in range(ulps):
        hi = math.nextafter(hi, math.inf)
    for ticks in axis(value, hi):
        assert 1 <= len(ticks) <= 9
        for tick, label in ticks:
            assert float(label) == pytest.approx(tick, rel=1e-3)


def test_an_ordinary_axis_keeps_its_ticks(axis):
    for ticks in axis(0.0, 100.0):
        assert [tick for tick, _ in ticks] == [0, 20, 40, 60, 80, 100]
