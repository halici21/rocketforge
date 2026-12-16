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

    # 0. Engine Animation without a record: the lesson, and no number in it
    window.setProperty("themeMode", "light"); size(1366, 768)
    open_page("engineanimation")
    lesson, taught = anim.property("lesson"), anim.property("lessonTour")
    out["opens_on_lesson"] = [anim.property("lessonShown"),
                              named("schematicHonesty").property("text"),
                              named("animationHonesty").isVisible(), runs()]

    def lesson_texts():
        found = [named(n).property("text") for n in ("panelTitle", "panelText")]
        stack = [named("schematicDrawing"), named("schematicLegend")]
        while stack:
            for child in stack.pop().childItems():
                stack.append(child)
                text = child.property("text")
                if isinstance(text, str) and text and child.isVisible():
                    found.append(text)
        return found
    out["lessons"], out["lesson_texts"] = [], []
    for index, cycle in enumerate(("pressure_fed", "gas_generator", "expander",
                                   "staged_combustion", "full_flow_staged_combustion")):
        QMetaObject.invokeMethod(named("lessonCycle"), "selected", Q_ARG(int, index)); settle(0.3)
        for coolant in (1, 2):
            QMetaObject.invokeMethod(named("lessonCoolant"), "selected", Q_ARG(int, coolant))
            settle(0.2)
            press("tourWhole")
            for _ in range(taught.property("stepCount")):
                QMetaObject.invokeMethod(named("tourNext"), "clicked"); settle(0.05)
                out["lesson_texts"] += lesson_texts()
            out["lessons"].append([lesson.property("cycle"), cycle, lesson.property("coolant"),
                                   named("schematicTitle").property("text"),
                                   taught.property("stepCount"), runs()])
    out["lesson_values"] = sum(i.objectName().startswith(("schematicValue_", "panelValue_"))
                               for i in items())
    out["drive_choice"] = [named("lessonDrive").isVisible()]
    QMetaObject.invokeMethod(named("lessonCoolant"), "selected", Q_ARG(int, 0)); settle(0.2)
    press("animationCompare")
    table = named("compare_expander")
    out["table_in_view"] = 0 < table.mapToScene(QPointF(0, 0)).y() < 600
    spot = table.mapToScene(QPointF(60, 8)).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
    settle(0.4)
    out["row_opens"] = [lesson.property("cycle"), lesson.property("coolant")]
    QMetaObject.invokeMethod(named("lessonCycle"), "selected", Q_ARG(int, 3)); settle(0.3)
    out["drive_choice"].append(named("lessonDrive").isVisible())
    QMetaObject.invokeMethod(named("lessonDrive"), "selected", Q_ARG(int, 1)); settle(0.2)
    out["drive_picked"] = [lesson.property("drive"), named("schematicBox_kick") is not None]
    QMetaObject.invokeMethod(named("animationSource"), "selected", Q_ARG(int, 0)); settle(0.4)
    out["no_record"] = [named("animationEmpty").isVisible(), named("schematicDrawing") is None]
    open_page("home")
    out["page_left"] = named("schematicDrawing") is None

    # 0b. the part scenes of every lesson: no number, no row
    open_page("engineanimation")
    QMetaObject.invokeMethod(named("animationSource"), "selected", Q_ARG(int, 1)); settle(0.2)

    def scene_texts():
        return [i for i in items() if i.objectName().startswith(("sceneText_", "sceneValue_"))]

    def show_view(index):
        QMetaObject.invokeMethod(named("animationView"), "selected", Q_ARG(int, index)); settle(0.3)

    out["lesson_scenes"] = []
    for cycle in ("pressure_fed", "gas_generator", "expander", "staged_combustion",
                  "full_flow_staged_combustion"):
        anim.setLesson(cycle, "fuel", "fuel")
        for index in range(1, 7):
            show_view(index)
            drawn = named("sceneViewport").isVisible()
            out["lesson_scenes"].append([
                cycle, index, drawn, named("sceneMissing").isVisible(),
                named("sceneHonesty").property("text"),
                [i.property("textLabel") for i in scene_texts() if not i.property("fits")],
                [i.property("textLabel") for i in scene_texts()
                 if re.search(r"\d", i.property("textLabel")) or i.property("textValue")],
                named("motionPlay").isVisible()])
    show_view(0)
    QMetaObject.invokeMethod(named("animationSource"), "selected", Q_ARG(int, 0)); settle(0.2)

    # 1. the moving drawing on Engine Concept
    size(1920, 1080)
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

    # 5b. Engine Animation with a record: the same rows, in the panel too
    load("staged_fuel")
    open_page("engineanimation")
    out["record_page"] = [anim.property("lessonShown"), named("schematicTitle").property("text")]
    tour.pick("turbine"); settle(0.2)
    rows = {r["rowId"]: f"{r['valueText']} {r['valueUnit']}".rstrip()
            for r in concept.property("schematicValues").rows() if r["boxKey"] == "turbine"}
    out["panel_values"] = [{i.objectName()[11:]: i.property("text") for i in items()
                            if i.objectName().startswith("panelValue_") and i.isVisible()}, rows]
    tour.whole(); tour.goTo(0)
    spot = named("panelStep_3").mapToScene(QPointF(20, 8)).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
    settle(0.2)
    out["panel_step"] = tour.property("step")
    tour.whole()

    # 5c. the part scenes with a record: steps light, words fit, the clock runs, a press picks
    scene_tour = anim.property("sceneTour")

    scenes_seen = []
    for name in ("staged_fuel", "full_flow_fuel", "expander_fuel", "bell"):
        load(name)
        for theme, width, height in (("light", 1366, 768), ("dark", 1920, 1080)):
            window.setProperty("themeMode", theme); size(width, height)
            for index in range(1, 7):
                show_view(index)
                if not named("sceneViewport").isVisible():
                    continue
                steps = []
                for step in range(scene_tour.property("stepCount")):
                    scene_tour.goTo(step)
                    want = {k for k in scene_tour.property("litKeys").split("|") if k}
                    for _ in range(20):                   # the fade ends late on a busy machine
                        settle(0.1)
                        keys = {i.property("partKey") for i in items()
                                if i.objectName().startswith("scene") and i.property("partKey")
                                and i.opacity() > 0.95}
                        if keys == want:
                            break
                    steps.append(keys == want)
                scene_tour.whole(); settle(0.2)
                blades = [i for i in items() if i.objectName().startswith("sceneBlades_")]
                before = [b.rotation() for b in blades]
                settle(0.15)
                scenes_seen.append([
                    name, index, width, all(steps), len(steps),
                    [i.property("textLabel") for i in scene_texts() if not i.property("fits")],
                    sum(1 for i in scene_texts() if i.property("rowId")),
                    [i.property("rowId") for i in scene_texts() if i.property("rowId")
                     and f"{i.property('textValue')} {i.property('textUnit')}".rstrip()
                     not in [c.property("text") for c in i.childItems() if c.isVisible()]],
                    all(b.rotation() != a for a, b in zip(before, blades)), len(blades),
                    named("sceneHonesty").isVisible() and named("animationHonesty").isVisible()])
    out["scenes"] = scenes_seen
    window.setProperty("themeMode", "light"); size(1366, 768)
    load("staged_fuel"); show_view(1)

    def press_at(item_name):
        node = named(item_name)
        spot = node.mapToScene(QPointF(node.width() / 2, node.height() / 2)).toPoint()
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
        settle(0.3)
    press_at("sceneArea_turbine")
    out["scene_pick"] = [scene_tour.property("picked"),
                         named("panelValue_cycle.turbine_power").property("text"),
                         [f"{i.property('textValue')} {i.property('textUnit')}" for i in scene_texts()
                          if i.property("rowId") == "cycle.turbine_power"]]
    press_at("sceneArea_turbine")
    out["scene_pick"].append(scene_tour.property("picked"))
    scene_tour.goTo(3); settle(0.6)                       # the bars stand under the fold
    bars = named("sceneArea_balance")
    top = bars.mapToItem(named("sceneViewport"), QPointF(0, 0)).y()
    out["bars_in_view"] = 0 <= top and top + bars.height() <= named("sceneViewport").height() + 4
    anim.setPlaying(False); settle(0.1)
    blade = named("sceneBlades_turbine")
    angle = blade.rotation(); settle(0.3)
    out["scene_paused"] = blade.rotation() == angle
    anim.setPlaying(True)
    # 5d. the preview: nothing is called before Start, and leaving or another record ends it
    load("gas_generator_fuel"); show_view(1)
    out["calls_before_preview"] = dict(calls)
    sheet = [r for r in anim.property("scene").property("texts").rows()]
    press("animationPreview")
    out["preview_start"] = [named("previewTitle").isVisible(), named("tourPanel").isVisible(),
                            named("previewValue_cycle.turbine_flow").property("text"),
                            named("previewRecorded_cycle.turbine_flow").property("text")]
    slider = named("previewSlider_cycle.turbine_efficiency")
    slider.forceActiveFocus(); settle(0.1)
    for _ in range(5):
        QTest.keyClick(window, Qt.Key.Key_Left); settle(0.05)
    out["preview_moved"] = [slider.property("value"),
                            named("previewSliderText_cycle.turbine_efficiency").property("text"),
                            named("previewValue_cycle.turbine_flow").property("text"),
                            named("previewChange_cycle.turbine_flow").property("text"),
                            sheet == [r for r in anim.property("scene").property("texts").rows()]]
    press("previewReset")
    out["preview_reset"] = [slider.property("value"),
                            named("previewValue_cycle.turbine_flow").property("text")]
    out["preview_calls"] = {k: v for k, v in calls.items() if v}
    show_view(5)
    out["preview_away"] = [named("previewPanel").isVisible(), named("tourPanel").isVisible()]
    show_view(1)
    load("pressure_fed_none"); settle(0.2)
    out["preview_ended"] = [named("previewPanel").isVisible(), named("animationPreview").isVisible()]
    calls.clear()
    out["scene_missing"] = [named("sceneMissing").isVisible(), named("sceneViewport").isVisible(),
                            named("panelText").property("text"), named("motionPlay").isVisible()]
    load("staged_fuel")
    open_page("home")
    out["scene_left"] = named("sceneDrawing") is None
    open_page("engineanimation"); show_view(0)
    out["back_to_cycle"] = [named("schematicDrawing") is not None, named("sceneDrawing") is None]
    open_page("engineconcept")
    QMetaObject.invokeMethod(named("conceptView"), "selected", Q_ARG(int, 1)); settle(0.4)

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
    import test_engine_envelope as boxed
    out["bell"] = boxed.recorded(boxed.concept_tests.chain(with_feed=False))
    patch.undo()
    return out


def test_the_instrument_is_live(run):
    assert run["positive_control"] > 0 and run["negative_control"] > 0


def test_without_a_record_the_page_teaches(run):
    shown, honesty, label, moving = run["opens_on_lesson"]
    assert shown and label and moving and "NOT A RECORDED ENGINE" in honesty
    assert run["no_record"] == [True, True] and run["page_left"]


def test_the_lesson_shows_every_cycle_and_no_number(run):
    for got, wanted, _coolant, title, steps, moving in run["lessons"]:
        assert got == wanted and title and steps >= 4 and moving
    assert len(run["lessons"]) == 10
    assert run["lesson_values"] == 0 and len(run["lesson_texts"]) > 400
    assert [t for t in run["lesson_texts"] if re.search(r"\d", t)] == []


def test_the_lessons_choices(run):
    assert run["table_in_view"]
    assert run["row_opens"] == ["expander", "fuel"]       # an expander always has a coolant
    assert run["drive_choice"] == [False, True] and run["drive_picked"] == ["oxidiser", True]


def test_the_page_with_a_record_shows_its_rows(run):
    assert run["record_page"] == [False, "Staged combustion"]
    shown, rows = run["panel_values"]
    assert shown == rows and len(rows) == 5
    assert run["panel_step"] == 3


def test_the_lessons_part_scenes(run):
    """Six scenes of five cycles; a pressure-fed engine lacks two, and no text holds a number."""
    assert len(run["lesson_scenes"]) == 30
    for cycle, index, drawn, missing, honesty, cut, numbers, controls in run["lesson_scenes"]:
        assert drawn != missing and controls == drawn
        assert missing == (cycle == "pressure_fed" and index in (1, 2)), (cycle, index)
        assert cut == [] and numbers == [], (cycle, index)
        assert not drawn or honesty.startswith(("SCHEMATIC", "ILLUSTRATIVE OUTLINE"))


def test_the_part_scenes_of_a_record(run):
    assert len(run["scenes"]) == 2 * (3 * 6 + 3)          # the bell record has no feed
    for name, index, width, lit, steps, cut, rows, unshown, turning, wheels, label in run["scenes"]:
        place = (name, index, width)
        assert lit and steps >= 2 and label, place
        assert rows >= (3 if index == 6 and name != "bell" else 8), place   # no envelope stated
        assert cut == [] and unshown == [], place        # what the reader sees is the row
        assert turning and bool(wheels) == (index in (1, 2)), place


def test_a_part_scene_is_picked_paused_and_left(run):
    picked, panel, sheet, again = run["scene_pick"]
    assert picked == "turbine" and [panel] == sheet and again == ""
    assert run["bars_in_view"] and run["scene_paused"]
    missing, drawn, words, controls = run["scene_missing"]
    assert missing and not drawn and not controls and "no pump" in words
    assert run["scene_left"] and run["back_to_cycle"] == [True, True]


def test_the_preview_is_explicit_and_leaves_the_record(run):
    assert run["calls_before_preview"] == {}
    shown, tour_panel, value, recorded = run["preview_start"]
    assert shown and not tour_panel and value == recorded != ""
    at, text, moved, change, same_drawing = run["preview_moved"]
    assert at < 0.72 and text == f"{at:g}" and moved != recorded and change.startswith("+")
    assert same_drawing
    assert run["preview_reset"] == [pytest.approx(0.72), recorded]
    service = "rocketforge.application.analysis.engine_preview_service.evaluate_preview"
    assert list(run["preview_calls"]) == [service] and run["preview_calls"][service] == 7
    assert run["preview_away"] == [False, True] and run["preview_ended"] == [False, False]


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
