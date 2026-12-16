"""The engine concept animations in the running application
(``docs/engineering/design/ENGINE_CONCEPT_ANIMATION.md`` §9.8).

The real shell runs in a subprocess with the stub provider and with every service
entry point wrapped in a counter, as in ``test_engine_concept_runtime``. Records of
every cycle are written by the fixtures here and loaded through the controller.

A positive control first (a real solve is counted), then playing, pausing, stepping,
picking and browsing, which must count nothing, and a negative control last.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys
import time

import pytest

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _drive(folder: pathlib.Path) -> dict:
    sys.path.insert(0, str(PROJECT_ROOT))
    sys.path.insert(0, str(PROJECT_ROOT / "tests" / "application"))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32":
        os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
    import functools
    import importlib
    import inspect
    import pkgutil

    import rocketforge

    for info in pkgutil.walk_packages(rocketforge.__path__, "rocketforge."):
        try:
            importlib.import_module(info.name)
        except Exception:
            pass
    from conftest import StubProvider
    from rocketforge.application.analysis import thermochemistry_provider as gateway

    gateway._availability = gateway.ProviderAvailability(
        status="available", usable=True, version="stub", library_version="0.0-stub")
    gateway._provider = StubProvider()

    service_module = re.compile(r"^rocketforge\.application\.analysis\.\w+_service$")
    entry = re.compile(r"^(solve|generate|run|evaluate|compute|calculate|reanalyse|record_concept)")
    calls: dict[str, int] = {}

    def wrap(original, key):
        @functools.wraps(original)
        def counted(*args, **kwargs):
            calls[key] = calls.get(key, 0) + 1
            return original(*args, **kwargs)
        return counted

    wrappers: dict[int, object] = {}
    for name, module in list(sys.modules.items()):
        if module is not None and service_module.match(name):
            for attr, value in list(vars(module).items()):
                if inspect.isfunction(value) and value.__module__ == name and entry.search(attr):
                    wrappers[id(value)] = wrap(value, f"{name}.{attr}")
    for name, module in list(sys.modules.items()):
        if module is not None and (name.startswith("rocketforge") or name == "main"):
            for attr, value in list(vars(module).items()):
                if inspect.isfunction(value) and id(value) in wrappers:
                    setattr(module, attr, wrappers[id(value)])

    from PySide6.QtCore import (
        Q_ARG, QCoreApplication, QEvent, QMetaObject, QPointF, Qt, QtMsgType, QUrl,
        qInstallMessageHandler)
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
    probe = QQmlComponent(engine)
    probe.setData(b'import QtQuick\nimport RocketForge 1.0\nimport "data" as D\nimport "theme"\n'
                  b'QtObject { property var nav: D.Navigation; property var iso: Isentropic;'
                  b' property var concept: EngineConcept; property var anim: EngineAnimation;'
                  b' property var motion: Motion }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_engine_animation_runtime.qml")))
    holder = probe.create()
    nav, iso, concept, anim, motion = (holder.property(n)
                                       for n in ("nav", "iso", "concept", "anim", "motion"))
    tour = anim.property("recordTour")

    def settle(seconds=0.3):
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def items():
        stack = [window.contentItem()]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(node.childItems())

    def named(name):
        return next((i for i in items() if i.objectName() == name), None)

    def press(name):
        QMetaObject.invokeMethod(named(name), "clicked"); settle(0.25)

    def size(width, height):
        window.setProperty("width", width); window.setProperty("height", height); settle(0.4)

    def load(name):
        assert concept.loadRecordJson((folder / f"{name}.json").read_text("utf-8")), name
        settle(0.4)

    def open_page(key):
        window.setProperty("currentPageIndex", nav.indexOfKey(key)); settle(0.6)

    def view():
        """The CycleSchematic: the nearest parent of the drawing that has a clock."""
        node = named("schematicDrawing")
        while node is not None and node.property("clock") is None:
            node = node.parentItem()
        return node

    def clock():
        return view().property("clock")

    def runs():
        before = clock(); settle(0.35)
        return clock() != before

    def click_at(x, y):
        spot = named("schematicDrawing").mapToScene(QPointF(x, y)).toPoint()
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
        settle(0.3)

    out: dict = {}
    iso.setMachAndSolve(2.0); settle()
    out["positive_control"] = sum(calls.values())
    calls.clear()

    # 1. the moving drawing on Engine Concept
    window.setProperty("themeMode", "light"); size(1920, 1080)
    load("staged_fuel")
    open_page("engineconcept")
    QMetaObject.invokeMethod(named("conceptView"), "selected", Q_ARG(int, 1)); settle(0.6)
    out["label"] = [named("motionHonesty").isVisible(), named("motionHonesty").property("text")]
    out["plays_in_full"] = [motion.property("mode"), runs()]
    press("motionPlay")
    out["paused"] = [anim.property("playChoice"), runs(), named("motionPlay").property("text")]
    press("motionPlay")
    out["played_again"] = [anim.property("playChoice"), runs()]
    out["mark_rate"] = []
    for speed in ("0.5", "2", "1"):
        press(f"motionSpeed_{speed}")
        out["mark_rate"].append(anim.property("markRate"))

    # 2. the motion setting decides the start, a press wins
    anim.setPlaying(False)
    motion.setProperty("mode", "off"); settle()
    press("motionPlay")
    out["press_wins_over_off"] = runs()
    motion.setProperty("mode", "full")

    # 3. steps: what is lit, and the words
    steps, count = [], tour.property("stepCount")
    press("tourWhole")
    for theme, width, height in (("light", 1366, 768), ("dark", 1920, 1080)):
        window.setProperty("themeMode", theme); size(width, height)
        press("tourWhole")
        for _ in range(count):
            press("tourNext")
            lit = {i.objectName() for i in items()
                   if re.match(r"schematic(Box|Line)_", i.objectName()) and i.opacity() > 0.95}
            steps.append([tour.property("title"), named("tourTitle").property("text"),
                          named("tourText").property("truncated"),
                          named("tourRelation").property("truncated"), len(lit),
                          tour.property("litKeys").count("|") - 1])
    out["steps"], out["step_count"] = steps, count
    out["next_at_end"] = named("tourNext").property("enabled")
    press("tourWhole")
    out["dim_after_whole"] = [i.objectName() for i in items()
                              if re.match(r"schematic(Box|Line)_", i.objectName())
                              and i.opacity() < 0.95]

    # 4. picking a stream and a component with the pointer, and from the list
    line = next(r for r in concept.property("schematicLines").rows()
                if r["lineKey"] == "pump.oxidiser>injector:oxidiser")
    click_at(line["midX"], line["midY"])
    out["picked_stream"] = [tour.property("picked"), named("tourText").property("text")]
    kick = next(r for r in concept.property("schematicLines").rows()
                if r["lineKey"] == "kick>burner:oxidiser")
    click_at(kick["midX"], kick["midY"])
    ledger = {r["rowId"]: [r["valueText"], r["valueUnit"]]
              for r in concept.property("schematicValues").rows()}
    out["stream_values"] = [named("tourValue_cycle.kick_pump_flow.oxidiser").property("text"),
                            " ".join(ledger["cycle.kick_pump_flow.oxidiser"])]
    box = next(r for r in concept.property("schematicBoxes").rows() if r["boxKey"] == "turbine")
    click_at(box["bx"] + 20, box["by"] + 10)
    out["picked_box"] = [tour.property("picked"), tour.property("pickedBox")]
    click_at(box["bx"] + 20, box["by"] + 10)
    out["picked_again"] = tour.property("picked")
    QMetaObject.invokeMethod(named("tourSubject"), "activated", Q_ARG(int, 1)); settle(0.2)
    out["picked_from_list"] = [tour.property("picked"), named("tourSubject").property("currentText")]

    # 5. another record: the place is dropped, the pick only when it is gone
    tour.pick("kick"); tour.goTo(2); tour.pick("kick"); settle(0.2)
    load("gas_generator_none")
    out["other_record"] = [tour.property("picked"), tour.property("step"), tour.property("title")]
    texts = {}
    for name in sorted(p.stem for p in folder.glob("*.json")):
        load(name)
        texts[name] = [concept.property("schematicTitle"), tour.property("stepCount"), runs()]
    out["every_record"] = texts

    # 6. hidden: no drawing, so no clock
    load("staged_fuel")
    QMetaObject.invokeMethod(named("conceptView"), "selected", Q_ARG(int, 0)); settle(0.4)
    out["hidden_view"] = named("schematicDrawing") is None
    out["calls"] = dict(calls)
    out["records"] = concept.property("recordCount")

    iso.setMachAndSolve(3.0); settle()
    out["negative_control"] = sum(calls.values())
    out["warnings"] = warnings
    return out


@pytest.fixture(scope="module")
def run(tmp_path_factory, request):
    folder = tmp_path_factory.mktemp("records")
    for name, record in request.getfixturevalue("drawn_records").items():
        (folder / f"{name}.json").write_text(record.to_json(), encoding="utf-8")
    done = subprocess.run([sys.executable, "-B", str(pathlib.Path(__file__).resolve()), str(folder)],
                          capture_output=True, text=True, encoding="utf-8", timeout=600,
                          cwd=str(PROJECT_ROOT))
    line = next((x for x in done.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line is not None, done.stdout[-2000:] + done.stderr[-4000:]
    return json.loads(line[7:])


@pytest.fixture(scope="module")
def drawn_records():
    """One record of each cycle, with and without a jacket, and the two open ones."""
    from dataclasses import replace

    import test_engine_closed_cycle as closed
    import test_engine_schematic as drawn
    from rocketforge.application.analysis import thermochemistry_provider as gateway
    from conftest import StubProvider

    patch = pytest.MonkeyPatch()
    patch.setattr(gateway, "_availability", gateway.ProviderAvailability(
        status="available", usable=True, version="stub", library_version="0.0-stub"))
    patch.setattr(gateway, "_provider", StubProvider())
    feed, cycle, inputs = drawn.FeedArchitecture, drawn.CyclePreference, drawn.ConceptInputs
    out = {"open_feed": drawn.recorded(feed.AUTO),
           "open_cycle": drawn.recorded(feed.PUMP_FED, cycle.AUTO)}
    for coolant in (None, "fuel"):
        cooling = replace(closed.COOLING, coolant=coolant)
        name = coolant or "none"
        out[f"pressure_fed_{name}"] = drawn.recorded(feed.PRESSURE_FED,
                                                     inputs=inputs(cooling=cooling))
        out[f"gas_generator_{name}"] = drawn.recorded(
            feed.PUMP_FED, cycle.GAS_GENERATOR, inputs(power=drawn.GG, cooling=cooling))
        out[f"staged_{name}"] = drawn.recorded(
            feed.PUMP_FED, cycle.STAGED_COMBUSTION,
            inputs(power=replace(closed.RICH, preburner_share=0.8), cooling=cooling))
        out[f"full_flow_{name}"] = drawn.recorded(
            feed.PUMP_FED, cycle.FULL_FLOW_STAGED_COMBUSTION,
            inputs(power=closed.TWO, cooling=cooling))
        out[f"expander_{name}"] = drawn.recorded(
            feed.PUMP_FED, cycle.EXPANDER, inputs(power=closed.PUMPS, cooling=cooling))
    patch.undo()
    return out


def test_the_instrument_is_live(run):
    assert run["positive_control"] > 0 and run["negative_control"] > 0


def test_the_label_is_always_there(run):
    shown, text = run["label"]
    assert shown and "DIRECTION ONLY" in text and "NOT A FLOW RATE OR A VELOCITY" in text


def test_play_pause_and_the_motion_setting(run):
    assert run["plays_in_full"] == ["full", True]
    assert run["paused"] == ["pause", False, "Play"]
    assert run["played_again"] == ["play", True]
    assert run["press_wins_over_off"] is True
    half, double, one = run["mark_rate"]
    assert (half, double) == pytest.approx((one / 2, one * 2))


def test_a_step_lights_its_parts_and_its_words_fit(run):
    assert run["step_count"] >= 8 and len(run["steps"]) == 2 * run["step_count"]
    for title, shown, cut, relation_cut, lit, wanted in run["steps"]:
        assert title == shown and not cut and not relation_cut, title
        assert lit == wanted > 0, title
    assert run["next_at_end"] is False and run["dim_after_whole"] == []


def test_picking(run):
    assert run["picked_stream"][0] == "pump.oxidiser>injector:oxidiser"
    assert "main injector" in run["picked_stream"][1]
    assert run["stream_values"][0] == run["stream_values"][1] != ""
    assert run["picked_box"] == ["turbine", "turbine"] and run["picked_again"] == ""
    assert run["picked_from_list"] == ["supply.oxidiser", "Oxidiser supply"]


def test_another_record_drops_what_it_lacks(run):
    assert run["other_record"] == ["", -1, "Gas generator"]


def test_every_cycle_moves(run):
    titles = {title for title, _count, _runs in run["every_record"].values()}
    assert {"Pressure-fed", "Gas generator", "Closed expander", "Staged combustion",
            "Full-flow staged combustion"} <= titles
    assert all(runs for _title, _count, runs in run["every_record"].values())


def test_nothing_is_solved_or_recorded(run):
    assert run["calls"] == {} and run["records"] == 0
    assert run["hidden_view"] is True


def test_no_qml_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(pathlib.Path(sys.argv[1])), default=str), flush=True)
