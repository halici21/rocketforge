"""A page whose QML does not compile says so in the running shell, and every page compiles.

Two processes, because both need the real engine. Neither installs a message
handler written in Python: Qt reports "Cannot override FINAL property" from its
type-loader thread, which then waits for the GIL that the page switch holds.
"""

from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

import pytest

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
BROKEN = {"VehicleSizingPage.qml": "property real top: 1", "FinDesignPage.qml": "NoSuchType {}"}


def _drive(ui: pathlib.Path | None) -> dict:
    sys.path.insert(0, str(PROJECT_ROOT))
    from PySide6.QtCore import QCoreApplication, QEvent, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent

    import main as app_main

    if ui is not None:
        app_main.UI_DIR = ui
    app_main.configure_application()
    app = QGuiApplication(sys.argv[:1])
    engine, _env = app_main.build_engine(app)
    base = app_main.UI_DIR
    if ui is None:
        out = {}
        # the 3D views load only where there is a renderer, so no other test here would read them
        views = [p for p in (base / "pages" / "hardware").glob("*View3D.qml")]
        for page in sorted((base / "pages").glob("*.qml")) + sorted(views):
            component = QQmlComponent(engine, QUrl.fromLocalFile(str(page)))
            out[page.name] = component.errorString()
        return out

    engine.load(QUrl.fromLocalFile(str(base / "Main.qml")))
    window = engine.rootObjects()[0]
    probe = QQmlComponent(engine)
    probe.setData(b'import QtQuick\nimport "data" as D\nQtObject { property var nav: D.Navigation }',
                  QUrl.fromLocalFile(str(base / "_probe.qml")))
    holder = probe.create()
    nav = holder.property("nav")

    def named(name):
        stack = [window.contentItem()]
        while stack:
            node = stack.pop()
            if node.objectName() == name:
                return node
            stack.extend(node.childItems())
        return None

    def open_page(key):
        window.setProperty("currentPageIndex", nav.indexOfKey(key))
        end = time.perf_counter() + 0.5
        while time.perf_counter() < end:
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            time.sleep(0.005)
        reason = named("pageFailureReason")
        return None if reason is None else reason.property("text")

    return {key: open_page(key) for key in ("home", "vehiclesizing", "findesign", "isentropic")}


def _run(*arguments: str) -> dict:
    environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONUNBUFFERED="1")
    if sys.platform == "win32":
        environment.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
    completed = subprocess.run(
        [sys.executable, str(pathlib.Path(__file__).resolve()), *arguments], cwd=PROJECT_ROOT,
        env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=180)
    lines = [line for line in completed.stdout.splitlines() if line.startswith("RESULT ")]
    assert completed.returncode == 0 and lines, completed.stderr[-3000:]
    return json.loads(lines[-1][len("RESULT "):])


def test_every_page_compiles():
    found = _run()
    views = {"HardwareView3D.qml", "VehicleView3D.qml", "TankView3D.qml"}
    assert views <= set(found)
    if importlib.util.find_spec("PySide6.QtQuick3D") is None:       # the pages do not load them then
        assert all('"QtQuick3D" is not installed' in found.pop(name) for name in views)
    errors = {name: text for name, text in found.items() if text}
    assert errors == {}


@pytest.fixture(scope="module")
def shown(tmp_path_factory):
    ui = tmp_path_factory.mktemp("broken") / "ui"
    shutil.copytree(PROJECT_ROOT / "ui", ui)
    for name, line in BROKEN.items():
        page = ui / "pages" / name
        text = page.read_text(encoding="utf-8")
        page.write_text(text.replace("\nItem {\n", "\nItem {\n    " + line + "\n", 1),
                        encoding="utf-8")
        assert page.read_text(encoding="utf-8") != text
    return _run(str(ui))


def test_a_broken_page_gives_its_compile_error(shown):
    assert "VehicleSizingPage.qml" in shown["vehiclesizing"]
    assert "Cannot override FINAL property" in shown["vehiclesizing"]
    assert "FinDesignPage.qml" in shown["findesign"]
    assert "NoSuchType is not a type" in shown["findesign"]


def test_the_other_pages_still_open(shown):
    assert shown["home"] is None and shown["isentropic"] is None


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(pathlib.Path(sys.argv[1]) if sys.argv[1:] else None)),
          flush=True)
    os._exit(0)
