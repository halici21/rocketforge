"""RFLineChart tick labels: a label reads back as the tick it marks.

The digits come from the step between ticks, with and without an exponent.
They once came from the value alone at 100000 and above and below 0.001, so
the axis 0..300000 read "0 50000 1e+5 2e+5 2e+5 3e+5 3e+5" and the tick at
0.000125 read "1.3e-4".
"""

from __future__ import annotations

import json
import math
import pathlib
import threading

import pytest
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, Qt, QUrl
from PySide6.QtGui import QFontDatabase
from PySide6.QtQml import QQmlComponent, QQmlEngine

UI = pathlib.Path(__file__).resolve().parents[2] / "ui"

#: Characters the left gutter holds, a minus sign not counted. Labels are
#: checked against this and not in pixels: a CI machine may have no font at
#: all. test_the_gutter_holds_the_label_budget ties the count to the pixels.
BUDGET = 10


@pytest.fixture(scope="module")
def chart(qt_app):
    engine = QQmlEngine()
    warnings: list[str] = []
    engine.warnings.connect(lambda found: warnings.extend(w.toString() for w in found))
    component = QQmlComponent(engine)
    component.setData(b'''
import QtQuick
import "components"
import "theme"
RFLineChart {
    id: c
    width: 600; height: 400
    TextMetrics { id: tm; font.family: Typography.mono; font.pixelSize: Typography.axisTick }
    function labelled(ticks, logAxis) {
        return JSON.stringify(ticks.map(function (v) {
            var label = c.tickLabel(v, c.labelStep(v, ticks, logAxis))
            return [v, label]
        }))
    }
    // the width of n digits, and what the gutter leaves beside the 10 px
    // the paint pass keeps between a label and the axis
    function gutter(n) {
        tm.text = "0".repeat(n)
        return JSON.stringify([[tm.advanceWidth, String(c.padLeft - 10)]])
    }
    function yAxis(lo, hi) { return c.labelled(c.niceTicks(lo, hi, 5), false) }
    function xAxis(lo, hi) { return c.labelled(c.niceTicks(lo, hi, 6), false) }
    function stride(widest, spacing) {
        var n = c.labelStride(widest, spacing)
        return JSON.stringify([[n, String(n)]])
    }
    function log(lo, hi) { return c.labelled(c.niceLogTicks(lo, hi), true) }
}''', QUrl.fromLocalFile(str(UI / "_line_ticks_probe.qml")))
    item = component.create()
    assert item is not None, component.errorString()

    def call(axis, *args):
        """[(tick value, label), ...], every label checked against the budget"""
        # a loop that never ends is stopped and fails, instead of hanging the run
        guard = threading.Timer(5, lambda: engine.setInterrupted(True))
        guard.start()
        try:
            out = QMetaObject.invokeMethod(
                item, axis, Qt.DirectConnection, Q_RETURN_ARG("QVariant"),
                *(Q_ARG("QVariant", float(arg)) for arg in args))
        finally:
            guard.cancel()
            stopped = engine.isInterrupted()
            engine.setInterrupted(False)
        assert not stopped, f"{axis}{args!r} did not return"
        assert warnings == []
        out = [(value, label) for value, label in json.loads(out)]
        assert all(len(label.lstrip("-")) <= BUDGET for _, label in out), out
        return out

    yield call
    item.deleteLater()
    engine.deleteLater()


def test_the_gutter_holds_the_label_budget(chart):
    if not QFontDatabase.families():
        pytest.skip("no font is installed, so a text width means nothing")
    width, room = chart("gutter", BUDGET)[0]
    assert width <= float(room)


def labels(ticks):
    return [label for _, label in ticks]


@pytest.mark.parametrize("lo,hi,expected", [
    # the three axes the defect was measured on
    (0, 300000, ["0", "50000", "100000", "150000", "200000", "250000", "300000"]),
    (100000, 160000, ["100000", "110000", "120000", "130000", "140000", "150000", "160000"]),
    (0, 0.00015, ["0", "2.5e-5", "5.0e-5", "7.5e-5", "1.00e-4", "1.25e-4", "1.50e-4"]),
    # one notation up the axis when the step itself needs an exponent
    (0, 1.2e6, ["0", "2e+5", "4e+5", "6e+5", "8e+5", "1.0e+6", "1.2e+6"]),
    (0, 1.5e6, ["0", "2.5e+5", "5.0e+5", "7.5e+5", "1.00e+6", "1.25e+6", "1.50e+6"]),
    # ordinary axes are unchanged
    (0, 1.5, ["0", "0.25", "0.50", "0.75", "1.00", "1.25", "1.50"]),
    (0, 15, ["0", "2.5", "5.0", "7.5", "10.0", "12.5", "15.0"]),
    (0, 120, ["0", "20", "40", "60", "80", "100", "120"]),
    (-0.01, 0.01, ["-0.010", "-0.005", "0", "0.005", "0.010"]),
])
def test_the_labels_of_a_known_axis(chart, lo, hi, expected):
    assert labels(chart("xAxis", lo, hi)) == expected


@pytest.mark.parametrize("decade", range(-12, 13))
@pytest.mark.parametrize("lead", [1, 2, 2.5, 5])
@pytest.mark.parametrize("first", [-1234, -3, 0, 7, 1234])
def test_every_label_is_its_tick(chart, decade, lead, first):
    """Every step niceTicks() can produce, near zero and far from it."""
    step = lead * 10.0 ** decade
    # just under a whole number of steps, so rounding cannot pick the next step
    for axis, count in (("yAxis", 5), ("xAxis", 6)):
        ticks = chart(axis, first * step, (first + count - 0.1) * step)
        spacing = ticks[1][0] - ticks[0][0]
        assert len(ticks) == count and spacing == pytest.approx(step)
        for value, label in ticks:
            assert float(label) == pytest.approx(value, abs=1e-6 * spacing), label
        assert len(set(labels(ticks))) == len(ticks)


@pytest.mark.parametrize("lo,hi,expected", [
    (1e-6, 1.0, ["1e-6", "1e-5", "1e-4", "0.001", "0.01", "0.1", "1"]),
    (1e-4, 1e-2, ["1e-4", "2e-4", "5e-4", "0.001", "0.002", "0.005", "0.01"]),
    (2e3, 1e6, ["2000", "5000", "10000", "20000", "50000",
                "1e+5", "2e+5", "5e+5", "1e+6"]),
    # zoomed in until no two decade ticks are left: the ends are labelled
    (3.14159, 4.2, ["3.14", "4.20"]),
    (101325, 198760, ["101325", "198760"]),
])
def test_the_labels_of_a_log_axis(chart, lo, hi, expected):
    assert labels(chart("log", lo, hi)) == expected


@pytest.mark.parametrize("decade", range(-12, 12))
def test_every_log_label_is_its_tick(chart, decade):
    for span in (1, 3, 6):
        for value, label in chart("log", 10.0 ** decade, 10.0 ** (decade + span)):
            assert float(label) == pytest.approx(value, rel=1e-9), label


@pytest.mark.parametrize("value,expected", [
    (0, "0"), (101325, "101325"), (0.5, "0.5000"), (2.5e-5, "2.5000e-5"), (-300, "-300.0"),
])
def test_a_constant_keeps_its_value(chart, value, expected):
    assert labels(chart("yAxis", value, value)) == [expected]


@pytest.mark.parametrize("lo,span", [(1.0e6, 6e-4), (300.0, 1e-9), (-1.0e12, 1e4), (0.5, 1e-12)])
def test_a_deep_zoom_loses_last_digits_and_never_the_first(chart, lo, span):
    """More digits than the gutter holds. The fixture checks the length."""
    for value, label in chart("yAxis", lo, lo + span):
        assert float(label) == pytest.approx(value, rel=1e-3), label


@pytest.mark.parametrize("widest,spacing,expected", [
    (40, 45, 1), (49, 45, 2), (66, 34, 3), (40, 0, 1),
])
def test_x_labels_are_thinned_before_they_touch(chart, widest, spacing, expected):
    assert chart("stride", widest, spacing)[0][0] == expected


@pytest.mark.parametrize("value", [300.0, 1.4, 101325.0, 3614.97, 1024.0, -300.0, -1024.0, 1e-7, 1e12])
@pytest.mark.parametrize("ulps", [1, 2, 3, 4, 8, 50])
def test_a_curve_constant_but_for_rounding_ends(chart, value, ulps):
    """A step too small to change the value once made the loop endless, and
    the paint pass that called it froze the window."""
    hi = value
    for _ in range(ulps):
        hi = math.nextafter(hi, math.inf)
    for axis in ("yAxis", "xAxis"):
        ticks = chart(axis, value, hi)
        assert 1 <= len(ticks) <= 9
        assert [v for v, _ in ticks] == sorted({v for v, _ in ticks})
        for tick, label in ticks:
            assert float(label) == pytest.approx(tick, rel=1e-3)
