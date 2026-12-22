"""Two layout defects of the Trade Study workspace, checked on rendered items.

1. **The table's width loop.** RFEngineeringTable bound a cell's ``width`` to
   its own ``implicitWidth`` while the same cell also switched ``elide``. When
   a second study brought other columns, live word cells became number cells and
   Qt reported "Binding loop detected for property width".
2. **The flattened Pareto plot.** At 1366x768, with a note that wraps and one
   best-point row per objective, the plot was left with whatever height
   remained: the y tick labels printed over each other and the rotated axis
   title was cut.

Both scenes run in one fresh process (this file, run as a script) against a
stand-in ``TradeStudy``: the subject is layout, so no chemistry is needed and
the test is the same in both environments. Its numbers are made up.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

import pytest

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
UI = PROJECT_ROOT / "ui"

#: The room StudyPareto gets inside the shell at each window size (measured).
VIEWS = {"1366x768": (1257, 460), "1920x1080": (1811, 772)}
LONG_NOTE = ("Each marker is one evaluated design, not a point on a continuous curve. " * 4).strip()
LONG_WORDS = "infeasible because the chamber temperature is too high for the wall material"


def _drive() -> dict:
    sys.path.insert(0, str(PROJECT_ROOT))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32":
        os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
    from PySide6.QtCore import (Property, QAbstractTableModel, QModelIndex, QObject, Qt,
                                QtMsgType, QUrl, qInstallMessageHandler)
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine, qmlRegisterSingletonInstance

    import main as app_main

    warnings: list[str] = []
    qInstallMessageHandler(lambda kind, _context, message: warnings.append(str(message))
                           if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg,
                                       QtMsgType.QtFatalMsg) else None)
    app_main.configure_application()
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])

    axes = [{"key": key, "label": label} for key, label in (
        ("oxidiser_fuel_ratio", "Mixture ratio  O/F"),
        ("characteristic_velocity", "Characteristic velocity  c*"))]
    points = [{"index": i, "x": 2.5 + 0.1 * i, "y": 3180.0 + 22.0 * i, "status": "Evaluated",
               "feasibility": "Feasible", "pareto": True, "score": ""} for i in range(20)]
    best = [{"objective": f"Minimize objective {i}", "value": "1714.05 m/s",
             "point": "Mixture ratio O/F 4.5", "index": i} for i in range(5)]
    facts = {
        "paretoSeries": [{"key": "efficient", "points": points}],
        "paretoAvailable": True, "hasResult": True, "resultComplete": True,
        "rankingNote": "", "objectiveAxisOptions": axes,
        "paretoXIndex": 0, "paretoYIndex": 1,
        "paretoXTitle": "Mixture ratio  O/F",
        # the longest title an axis of this workspace carries
        "paretoYTitle": "Characteristic velocity  c* [m/s]",
        "paretoNote": LONG_NOTE, "bestRows": best, "selectedIndices": [],
    }
    StandIn = type("StandInTradeStudy", (QObject,), {
        name: Property("QVariant", (lambda value: lambda self: value)(value), constant=True)
        for name, value in facts.items()})
    study = StandIn()
    qmlRegisterSingletonInstance(StandIn, "RocketForge", 1, 0, "TradeStudy", study)

    class Rows(QAbstractTableModel):
        rows: list = []

        def rowCount(self, parent=QModelIndex()):
            return len(self.rows)

        def columnCount(self, parent=QModelIndex()):
            return len(self.rows[0]) if self.rows else 0

        def data(self, index, role=Qt.ItemDataRole.DisplayRole):
            row = self.rows[index.row()] if 0 <= index.row() < len(self.rows) else []
            return row[index.column()] if 0 <= index.column() < len(row) else None

        def put(self, rows):
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()

    engine = QQmlEngine()
    components = []         # a window goes with the component that made it

    def create(source: str):
        component = QQmlComponent(engine)
        components.append(component)
        component.setData(source.encode(), QUrl.fromLocalFile(str(UI / "_layout_probe.qml")))
        window = component.create()
        assert window is not None, component.errorString()
        return window

    def settle():
        for _ in range(8):
            app.processEvents()

    def items(root):
        yield root
        for child in root.childItems():
            yield from items(child)

    def has(item, name):
        return item.metaObject().indexOfProperty(name) >= 0

    # ---- 1. the table, through changes of its columns ------------------------
    table_source = '''import QtQuick
import QtQuick.Window
import "components"
Window { width: 900; height: 300; visible: true
  property var cols: []
  property var rows: null
  RFEngineeringTable { anchors.fill: parent; columns: cols; model: rows } }'''

    def columns(*aligns, species=-1):
        return [{"key": "species" if i == species else f"c{i}", "label": f"c{i}", "align": align}
                for i, align in enumerate(aligns)]

    narrow = columns("left", "right", "left")
    wide = columns("left", "right", "right", "right", "left")
    narrow_rows = [[str(i), "2.5", LONG_WORDS] for i in range(8)]
    wide_rows = [[str(i), "2.5", "3180.4", "1836.08", LONG_WORDS] for i in range(8)]
    steps = [
        ("first study", narrow, narrow_rows),
        ("more columns", wide, wide_rows),
        ("fewer columns", narrow, narrow_rows),
        ("more columns again", wide, wide_rows),
        ("a word column turned to numbers", columns("left", "right", "right", "right", "right"),
         [row[:4] + ["7.5"] for row in wide_rows]),
        ("a species column", columns("left", "right", "right", "right", "left", species=4),
         [row[:4] + ["H2O"] for row in wide_rows]),
        ("back to words", wide, wide_rows),
    ]

    def walk(measure):
        window, model, seen = create(table_source), Rows(), []
        window.setProperty("rows", model)
        for name, cols, rows in steps:
            before = len(warnings)
            # Columns first: the live cells change kind while they hold the old rows.
            window.setProperty("cols", cols)
            settle()
            model.put(rows)
            settle()
            seen.append({"step": name, "aligns": [c["align"] for c in cols],
                         "species": [c["key"] == "species" for c in cols],
                         "cells": measured(window) if measure else [],
                         "warnings": warnings[before:]})
        window.close()
        return seen

    def measured(window):
        return [{"column": item.parentItem().property("index"), "text": item.property("raw"),
                 "x": item.x(), "width": item.width(), "implicit": item.implicitWidth(),
                 "room": item.parentItem().width(), "elided": item.property("truncated")}
                for item in items(window.contentItem())
                if has(item, "raw") and has(item, "truncated") and item.isVisible()]

    # Twice, and never merged: a Text works out its implicit width on the first
    # read, so measuring a cell beforehand hides the loop this test is for.
    changes, table = walk(measure=False), walk(measure=True)

    # ---- 2. the Pareto view, in the room it has at each window size ----------
    before = len(warnings)
    pareto = {}
    pareto_window = create('''import QtQuick
import QtQuick.Window
import "pages/tradestudy"
Window { visible: true; StudyPareto { anchors.fill: parent } }''')
    for size, (width, height) in VIEWS.items():
        pareto_window.setProperty("width", width)
        pareto_window.setProperty("height", height)
        settle()
        found = {item.objectName(): item for item in items(pareto_window.contentItem())
                 if item.objectName()}
        plot, scroll = found["paretoPlot"], found["paretoScroll"]
        area = plot.property("plotArea")
        texts = [item for item in items(plot) if item.isVisible() and has(item, "textFormat")]
        ticks = sorted(({"y": item.y(), "height": item.height()} for item in texts
                        if has(item, "value") and item.x() < area.x() - 1
                        and item.y() < area.y() + area.height()), key=lambda t: t["y"])
        title = next(item for item in texts if item.rotation() == -90)
        middle = title.y() + title.height() / 2
        end = scroll.property("contentHeight") - scroll.height()
        scroll.setProperty("contentY", end)
        settle()
        last = [item for item in items(pareto_window.contentItem())
                if item.isVisible() and has(item, "text") and item.property("text") == "Compare"][-1]
        bottom = last.mapToItem(scroll, 0, last.height()).y()
        pareto[size] = {"plot": plot.height(), "surface_ticks": ticks,
                        "title": [middle - title.width() / 2, middle + title.width() / 2],
                        "overflow": end, "last_row_bottom": bottom, "view": scroll.height()}
        scroll.setProperty("contentY", 0)
        settle()
    return {"changes": changes, "table": table, "pareto": pareto, "pareto_warnings": warnings[before:],
            "warnings": warnings}


@pytest.fixture(scope="module")
def scene() -> dict:
    run = subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve())],
                         capture_output=True, text=True, encoding="utf-8", timeout=120,
                         cwd=PROJECT_ROOT)
    assert run.returncode == 0, run.stdout + run.stderr
    return json.loads(run.stdout.strip().splitlines()[-1])


def test_changing_columns_makes_no_binding_loop(scene):
    assert {step["step"]: step["warnings"] for step in scene["changes"] if step["warnings"]} == {}


def test_cells_sit_where_their_column_says_after_every_change(scene):
    margins = set()
    for step in scene["table"]:
        assert len(step["cells"]) == 8 * len(step["aligns"]), step["step"]
        for cell in step["cells"]:
            left = step["aligns"][cell["column"]] == "left"
            word = left and not step["species"][cell["column"]]
            where = (step["step"], cell)
            if left:
                margins.add(round(cell["x"], 3))
            else:
                margins.add(round(cell["room"] - cell["x"] - cell["width"], 3))
            if word:
                assert cell["width"] == pytest.approx(cell["room"] - 2 * cell["x"]), where
                assert cell["elided"] == (cell["text"] == LONG_WORDS), where
            else:
                assert cell["width"] == pytest.approx(cell["implicit"]), where
                assert not cell["elided"], where
    assert len(margins) == 1 and margins.pop() > 0


@pytest.mark.parametrize("size", VIEWS)
def test_pareto_plot_stays_readable(scene, size):
    view = scene["pareto"][size]
    assert view["plot"] >= 240
    ticks = view["surface_ticks"]
    assert len(ticks) >= 3
    for above, below in zip(ticks, ticks[1:]):
        assert below["y"] - above["y"] >= above["height"], "y tick labels overlap"
    top, bottom = view["title"]
    assert top >= 0 and bottom <= view["plot"], "the rotated axis title is cut"


def test_pareto_view_scrolls_only_when_it_must_and_reaches_the_last_row(scene):
    small, large = scene["pareto"]["1366x768"], scene["pareto"]["1920x1080"]
    assert small["overflow"] > 0
    assert large["overflow"] == pytest.approx(0)
    assert large["plot"] > small["plot"], "the plot no longer uses the room there is"
    for view in (small, large):
        assert view["last_row_bottom"] <= view["view"]


def test_no_qml_warning(scene):
    assert scene["warnings"] == []


if __name__ == "__main__":
    print(json.dumps(_drive()))
