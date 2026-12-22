"""RFPlotSurface tick labels: a label reads back as the tick it marks.

The decimals come from the tick step. A step of 0.25 or 2.5 needs one decimal
more than its decade; without it the ticks at 0.25 and 0.75 read "0.3" and
"0.8", which states a position the gridline is not at.
"""

from __future__ import annotations

import json
import pathlib

import pytest
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, Qt, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine

UI = pathlib.Path(__file__).resolve().parents[2] / "ui"


@pytest.fixture(scope="module")
def axis(qt_app):
    """axis(lo, hi) -> [(tick value, x label, y label), ...]"""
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
    function axis(lo, hi) {
        s.xMin = lo; s.xMax = hi; s.yMin = lo; s.yMax = hi
        return JSON.stringify([s.xTicks.map(function (v) { return [v, s.xFormat(v)] }),
                               s.yTicks.map(function (v) { return [v, s.yFormat(v)] })])
    }
}''', QUrl.fromLocalFile(str(UI / "_plot_ticks_probe.qml")))
    surface = component.create()
    assert surface is not None, component.errorString()

    def call(lo, hi):
        # xMax may pass through a value below xMin; a second call is settled
        for _ in range(2):
            out = QMetaObject.invokeMethod(surface, "axis", Qt.DirectConnection,
                                           Q_RETURN_ARG("QVariant"),
                                           Q_ARG("QVariant", lo), Q_ARG("QVariant", hi))
        assert warnings == []
        return json.loads(out)

    yield call
    surface.deleteLater()
    engine.deleteLater()


@pytest.mark.parametrize("lo,hi,x_labels", [
    (0.0, 1.5, ["0.00", "0.25", "0.50", "0.75", "1.00", "1.25", "1.50"]),
    (0.0, 15.0, ["0.0", "2.5", "5.0", "7.5", "10.0", "12.5", "15.0"]),
    # steps that never needed the extra decimal do not gain one
    (0.0, 1.2, ["0.0", "0.2", "0.4", "0.6", "0.8", "1.0", "1.2"]),
    (0.0, 150.0, ["0", "25", "50", "75", "100", "125", "150"]),
    (1.91, 2.19, ["1.95", "2.00", "2.05", "2.10", "2.15"]),
])
def test_the_labels_of_a_known_axis(axis, lo, hi, x_labels):
    assert [label for _, label in axis(lo, hi)[0]] == x_labels


@pytest.mark.parametrize("decade", range(-9, 7))
@pytest.mark.parametrize("lead", [1, 2, 2.5, 5])
@pytest.mark.parametrize("first", [-3, 0, 7, 1234])
def test_every_label_is_its_tick(axis, decade, lead, first):
    """Every step niceTicks() can produce, on both axes, near zero and far from it."""
    step = lead * 10.0 ** decade
    for ticks in axis(first * step, (first + 6) * step):
        assert len(ticks) >= 3
        spacing = ticks[1][0] - ticks[0][0]
        for value, label in ticks:
            assert float(label) == pytest.approx(value, abs=1e-6 * spacing), label
        # one number of decimals per axis: the labels line up
        if "e" not in "".join(label for _, label in ticks):
            assert len({len(label.partition(".")[2]) for _, label in ticks}) == 1


def test_a_small_step_on_a_large_value_gains_no_false_digit(axis):
    """The step is a difference of two large numbers there, so it is not exact."""
    for ticks in axis(1.0e6, 1.0e6 + 0.0006):
        assert {len(label.partition(".")[2]) for _, label in ticks} == {4}
