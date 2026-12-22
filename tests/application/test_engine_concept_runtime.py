"""LIQ-7 in the running application: only Record concept records (§8.8).

The real shell is started in a subprocess with the stub thermochemistry
provider (so the test needs no NASA CEA) and with every service entry point
wrapped in a counter, plus ``record_concept`` and the reference-engine loader.
Then:

1. **positive control** -- a real Isentropic solve registers calls;
2. **setup** -- requirement, trade, sizing, geometry and injector through their
   own controllers;
3. **browsing** -- open Engine Concept, type the stated inputs through the real
   fields, change theme and size, open the database context: **no** record and
   no solver call;
4. **Record concept** -- the real button records once;
5. **after recording** -- theme, size and re-entry record nothing; a changed
   stated input makes the concept stale and records nothing; opening the
   context reads the catalog and records nothing;
6. **a gas generator** (LIQ-8) -- the chain is rebuilt for a pump-fed
   gas-generator engine; the power section appears, typing its inputs through
   the real fields calls no solver, and one press of Record makes exactly one
   equilibrium call and closes the balance;
7. **staged combustion** (LIQ-10) -- the same section shows that cycle's inputs,
   keeps what was typed, and records only on Record;
8. **length and envelope** (LIQ-11) -- the section shows the field of the chosen
   shape only, and typing records nothing;
9. **the cycle schematic** (LIQ-12) -- the second view of the same record: the
   switch, the theme and the size record and solve nothing, its texts are the
   ledger's, and it keeps the recorded values while an input is edited;
10. **Engine Design** (LIQ-12 part 2) -- without a record its first tab is empty
    and leads to this page; with one it draws the same rows, a component is picked
    by mouse, list and keyboard, nothing is recorded or solved, and the sketch tab
    holds no value;
11. **negative control** -- another real solve registers calls again.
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


def _drive() -> dict:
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
    entry = re.compile(r"^(solve|generate|run|evaluate|compute|calculate|reanalyse)")
    named_calls = {"rocketforge.application.analysis.engine_concept_service": ("record_concept",),
                   "rocketforge.application.analysis.reference_engine_catalog":
                       ("load_reference_engines",)}
    calls: dict[str, int] = {}

    def wrap(original, key):
        @functools.wraps(original)
        def counted(*args, **kwargs):
            calls[key] = calls.get(key, 0) + 1
            return original(*args, **kwargs)
        return counted

    wrappers: dict[int, object] = {}
    for name, module in list(sys.modules.items()):
        if module is None or not (service_module.match(name) or name in named_calls):
            continue
        for attr, value in list(vars(module).items()):
            if not (inspect.isfunction(value) and value.__module__ == name):
                continue
            if entry.search(attr) or attr in named_calls.get(name, ()):
                wrappers[id(value)] = wrap(value, f"{name}.{attr}")
    for name, module in list(sys.modules.items()):
        if module is None or not (name.startswith("rocketforge") or name == "main"):
            continue
        for attr, value in list(vars(module).items()):
            if inspect.isfunction(value) and id(value) in wrappers:
                setattr(module, attr, wrappers[id(value)])

    from PySide6.QtCore import (
        Q_ARG, QCoreApplication, QEvent, QMetaObject, QPointF, Qt, QtMsgType, QUrl)
    from PySide6.QtCore import qInstallMessageHandler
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
    window.setProperty("width", 1920); window.setProperty("height", 1080)
    probe = QQmlComponent(engine)
    probe.setData(b'import QtQuick\nimport RocketForge 1.0\nimport "data" as D\n'
                  b'QtObject { property var nav: D.Navigation; property var iso: Isentropic;'
                  b' property var req: EngineRequirement; property var trade: PropellantTrade;'
                  b' property var sizing: ChamberSizing; property var geo: ChamberGeometry;'
                  b' property var inj: Injector; property var concept: EngineConcept }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_engine_concept_runtime.qml")))
    holder = probe.create()
    nav, iso, req, trade, sizing, geo, inj, concept = (
        holder.property(n) for n in ("nav", "iso", "req", "trade", "sizing", "geo", "inj",
                                     "concept"))

    def settle(seconds=0.3):
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            time.sleep(0.005)

    def items():
        out, stack = [], [window.contentItem()]
        while stack:
            node = stack.pop()
            for child in node.childItems():
                out.append(child)
                stack.append(child)
        return out

    def named(name):
        found = [i for i in items() if i.objectName() == name]
        return found[0] if found else None

    def type_into(name, text):
        field = named(name)
        field.setProperty("text", text)
        QMetaObject.invokeMethod(field, "edited"); settle()

    def total():
        # solver and service entry points only; recording and catalog reads count apart
        return sum(v for k, v in calls.items()
                   if not k.endswith(("load_reference_engines", "record_concept")))

    def recorded():
        return calls.get("rocketforge.application.analysis.engine_concept_service."
                         "record_concept", 0)

    def catalog_reads():
        return calls.get("rocketforge.application.analysis.reference_engine_catalog."
                         "load_reference_engines", 0)

    out: dict = {"wrapped": len(wrappers)}
    settle(0.8)
    calls.clear()
    iso.setMachAndSolve(2.5); settle()
    out["positive_control_calls"] = total()

    # 1. setup, through each page's own controller
    req.setThrust("1000"); req.setBurnTime("200"); req.setPair("sutton-o2-ch4"); settle()
    trade.setStudyPressure("10"); trade.setRatioMode("catalogue")
    trade.setPerformanceBasis("ideal_area_ratio"); trade.setAreaRatio("40")
    geo.setCharacteristicLength("1"); geo.setContractionRatio("3"); geo.setHalfAngle("25")
    for branch, dp, cd, rho in (("oxidiser", "20", "0.8", "1141"), ("fuel", "15", "0.75", "422.6")):
        inj.setValue(branch, "pressure_drop", dp); inj.setValue(branch, "discharge_coefficient", cd)
        inj.setValue(branch, "density", rho)

    def build_chain():
        trade.runTrade()
        deadline = time.perf_counter() + 120
        settle(0.2)
        while trade.property("busy") and time.perf_counter() < deadline:
            settle(0.1)
        trade.selectCandidate("sutton-o2-ch4"); settle()
        sizing.runSizing(); settle()
        geo.computeGeometry(); settle()
        inj.computeInjector(); settle()

    build_chain()
    out["chain_ok"] = [sizing.property("resultOk"), geo.property("resultOk"),
                       inj.property("resultOk")]

    # 2. browsing: nothing records, nothing solves
    calls.clear()
    index = nav.indexOfKey("engineconcept")
    out["nav_index"] = index
    out["family"] = [f["groups"][0]["items"] for f in nav.property("families").toVariant()
                     if f["key"] == "liquidengine"]
    window.setProperty("currentPageIndex", index); settle(0.8)
    out["status_before"] = named("conceptStatus").property("text")
    out["export_enabled"] = [named("conceptExport").property("enabled")]
    out["record_enabled_before"] = named("conceptRecord").property("enabled")
    type_into("conceptMass", "850")
    concept.setMassBasis(1); settle()
    type_into("conceptEtaCstar", "0.97"); type_into("conceptEtaCf", "0.98")
    for theme in ("dark", "light"):
        window.setProperty("themeMode", theme); settle(0.3)
    for w, h in ((1366, 768), (1920, 1080)):
        window.setProperty("width", w); window.setProperty("height", h); settle(0.3)
    QMetaObject.invokeMethod(named("conceptContextToggle"), "clicked"); settle(0.3)
    out["context_before_record"] = concept.property("contextNote")
    QMetaObject.invokeMethod(named("conceptContextToggle"), "clicked"); settle(0.3)

    # Engine Design without a record: empty, and its button leads back here
    window.setProperty("appMode", "engine"); settle(0.5)
    out["design_empty"] = [named("designEmpty").isVisible(), named("schematicDrawing") is None,
                           sum(i.objectName().startswith(("designRow_", "designItem_"))
                               for i in items())]
    out["design_empty_text"] = named("designEmpty").property("body")
    window.setProperty("currentPageIndex", nav.indexOfKey("injector")); settle(0.3)
    QMetaObject.invokeMethod(named("designOpenConcept"), "clicked"); settle(0.5)
    out["design_led_to"] = [window.property("appMode"),
                            window.property("currentPageIndex") == index]

    out["browse_records"], out["browse_calls"] = recorded(), total()
    out["browse_catalog_reads"] = catalog_reads()

    # 3. Record concept, through the real button
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["record_records"], out["record_calls"] = recorded(), total()
    open_feed_record = concept.property("recordJson")
    out["record_count"] = concept.property("recordCount")
    out["status_after"] = named("conceptStatus").property("text")
    out["ledger_rows"] = concept.property("ledgerModel").count()
    value = named("conceptValue_chamber.throat_diameter")
    out["throat_text"] = value.property("text") if value else None
    out["sizing_throat"] = sizing.result().quantities["throat_diameter"]
    state = named("conceptState_requirement.burn_time")
    out["burn_state"] = state.property("text") if state else None
    QMetaObject.invokeMethod(named("conceptCopy"), "clicked"); settle(0.2)
    out["copied_is_record"] = (QGuiApplication.clipboard().text()
                               == concept.property("recordJson"))
    out["copy_records"] = recorded()

    # 3b. the analysis package (LIQ-18), through the button and its folder dialog
    import pathlib
    import tempfile
    from PySide6.QtCore import QObject, QUrl
    from rocketforge.application.analysis import engine_package_service as packages

    def exported(target, export):
        kept, before = concept.property("recordJson"), recorded()
        export(QUrl.fromLocalFile(target)); settle(0.3)
        found = list(pathlib.Path(target).iterdir())
        message = concept.property("message")
        return [len(found), packages.read_package(found[0]).record.to_json() == kept,
                str(found[0]) in message, "The record is stale" in message,
                recorded() - before, concept.property("recordJson") == kept]

    dialog = next(o for o in window.findChildren(QObject) if o.objectName() == "conceptExportDialog")

    def through_dialog(url):
        QMetaObject.invokeMethod(named("conceptExport"), "clicked"); settle(0.3)
        out["export_dialog"] = dialog.property("visible")
        dialog.setProperty("selectedFolder", url)
        QMetaObject.invokeMethod(dialog, "accept"); settle(0.3)
        window.requestActivate(); settle(0.2)       # the offscreen platform does not hand it back

    out["export_enabled"].append(named("conceptExport").property("enabled"))
    with tempfile.TemporaryDirectory(prefix="rocket ü ") as target:
        out["export"] = exported(target, through_dialog)
        out["export_nowhere"] = [concept.exportPackage(target + "/missing"),
                                 concept.property("message")[:14]]

    # 4. after recording: browsing records nothing; a stated input makes it stale
    calls.clear()
    window.setProperty("themeMode", "dark"); settle(0.3)
    window.setProperty("currentPageIndex", nav.indexOfKey("injector")); settle(0.5)
    window.setProperty("currentPageIndex", index); settle(0.5)
    out["revisit_records"], out["revisit_calls"] = recorded(), total()
    type_into("conceptEtaCf", "0.95")
    out["stale_status"] = named("conceptStatus").property("text")
    with tempfile.TemporaryDirectory() as target:
        out["export_stale"] = exported(target, lambda url: concept.exportPackage(url.toString()))
    out["stale_reasons"] = [i.property("text") for i in items()
                            if i.objectName() == "conceptStaleReason"]
    QMetaObject.invokeMethod(named("conceptContextToggle"), "clicked"); settle(0.5)
    out["context_note"] = concept.property("contextNote")
    out["context_coverage"] = named("conceptCoverage").property("text")
    out["after_records"], out["after_calls"] = recorded(), total()
    out["after_catalog_reads"] = catalog_reads()
    out["record_count_after"] = concept.property("recordCount")

    # 5. the gas-generator engine (LIQ-8)
    provider = gateway._provider
    out["power_hidden_before"] = not named("conceptPowerSection").property("visible")
    req.setFeed("pump_fed"); req.setCycle("gas_generator"); settle()
    for branch in ("oxidiser", "fuel"):
        for term in ("feed_line_loss", "valve_loss", "cooling_jacket_loss", "dynamic_head",
                     "other_loss", "margin"):
            inj.setLossMode(branch, term, "not_applicable")
    build_chain()
    out["power_shown"] = named("conceptPowerSection").property("visible")
    calls.clear()
    solved = len(provider.calls)
    for key, text in (("oxidiser_inlet_pressure", "4"), ("fuel_inlet_pressure", "3"),
                      ("oxidiser_pump_efficiency", "0.7"), ("fuel_pump_efficiency", "0.65"),
                      ("drive_mixture_ratio", "0.35"), ("drive_pressure", "60"),
                      ("turbine_pressure_ratio", "16"), ("turbine_efficiency", "0.55"),
                      ("mechanical_efficiency", "0.98"), ("temperature_limit", "1000"),
                      ("exhaust_impulse", "100")):
        type_into("conceptPower_" + key, text)
    out["power_typed_calls"] = [total(), len(provider.calls) - solved, recorded()]
    out["power_field_text"] = named("conceptPower_drive_pressure").property("text")
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["power_record"] = [recorded(), len(provider.calls) - solved]
    power_record = concept.result()
    out["power_rows"] = {k: power_record.row(f"cycle.{k}").value
                         for k in ("turbine_flow", "turbine_power")}
    out["power_flow_text"] = named("conceptValue_cycle.turbine_flow").property("text")
    out["power_warning"] = [i.property("text") for i in items()
                            if i.objectName() == "conceptWarning"]
    out["power_status"] = named("conceptStatus").property("text")

    # 5b. the sensitivity of the recorded balance (LIQ-17): it records again and changes nothing
    calls.clear()
    solved, before = len(provider.calls), recorded()
    kept = concept.property("recordJson")
    views = list(named("conceptView").property("model").toVariant())
    QMetaObject.invokeMethod(named("conceptView"), "selected",
                             Q_ARG(int, views.index("Sensitivity"))); settle(0.4)
    out["sensitivity_views"] = views
    out["sensitivity_ready"] = [concept.property("canRunSensitivity"),
                                concept.property("sensitivityStatus"),
                                concept.property("sensitivityBlocker"),
                                not named("conceptLedger").property("visible")]
    ids = list(concept.property("sensitivityChoiceIds"))
    concept.chooseSensitivityOutput(ids.index("cycle.turbine_flow")); settle()
    type_into("sensitivityRange_power.turbine_efficiency", "0.05")
    type_into("sensitivityRange_power.drive_pressure", "-3")       # refused, said on its line
    out["sensitivity_before_run"] = [recorded() - before, concept.property("hasSensitivity")]
    QMetaObject.invokeMethod(named("sensitivityRun"), "clicked"); settle(0.05)
    out["sensitivity_running"] = [concept.property("sensitivityRunning"),
                                  named("sensitivityRun").property("text")]
    for _ in range(400):
        if not concept.property("sensitivityRunning"):
            break
        settle(0.05)
    lines = {r["inputKey"]: r for r in concept.property("sensitivityModel").rows()}
    out["sensitivity_lines"] = {k: [r["elasticityText"], r["lowText"], r["highText"], r["swingText"],
                                    r["rangeText"], r["rangeIssue"]] for k, r in lines.items()}
    out["sensitivity_first"] = next(iter(lines))
    out["sensitivity_shown"] = named("sensitivityElasticity_power.turbine_efficiency").property("text")
    out["sensitivity_done"] = [recorded() - before, len(provider.calls) - solved,
                               concept.property("sensitivityStatus"),
                               concept.property("recordJson") == kept, concept.property("recordCount")]
    type_into("sensitivityRange_power.turbine_efficiency", "0.04")
    out["sensitivity_stale"] = [concept.property("sensitivityStale"),
                                named("sensitivityTable").property("opacity") < 1]
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["sensitivity_cleared"] = [concept.property("hasSensitivity"),
                                  concept.property("sensitivityStale"),
                                  concept.property("sensitivityChoiceIds")[
                                      concept.property("sensitivityOutput")]]
    QMetaObject.invokeMethod(named("conceptView"), "selected", Q_ARG(int, 0)); settle(0.3)

    # 6. regenerative cooling (LIQ-9), through the same page
    calls.clear()
    solved, transport = len(provider.calls), len(provider.transport_calls)
    for key, text in (("wall_temperature", "800"), ("throat_curvature", "1.5"),
                      ("cooled_area_ratio", "6"), ("diverging_half_angle", "15"),
                      ("coolant_share", "100"), ("inlet_temperature", "120"),
                      ("coolant_cp", "3500")):
        type_into("conceptCooling_" + key, text)
    concept.setCoolant(1); settle()
    out["cooling_typed_calls"] = [total(), len(provider.transport_calls) - transport, recorded()]
    out["cooling_field_text"] = named("conceptCooling_diverging_half_angle").property("text")
    out["coolant_index"] = named("conceptCoolant").property("currentIndex")
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["cooling_record"] = [recorded(), len(provider.transport_calls) - transport,
                             len(provider.calls) - solved]
    out["cooling_flux"] = concept.result().row("cooling.throat_heat_flux").value
    out["cooling_flux_text"] = named("conceptValue_cooling.throat_heat_flux").property("text")
    out["cooling_version"] = concept.result().schema_version

    # 7. another cycle (LIQ-10): its own inputs on the same page, the typed ones kept
    def power_fields():
        return sorted(i.objectName()[13:] for i in items()
                      if i.objectName().startswith("conceptPower_"))
    out["gg_fields"] = power_fields()
    req.setCycle("staged_combustion"); settle()
    build_chain(); settle(0.3)
    out["staged_fields"] = power_fields()
    out["staged_title"] = named("conceptPowerSection").property("text")
    out["staged_kept_text"] = named("conceptPower_turbine_efficiency").property("text")
    calls.clear()
    solved, before = len(provider.calls), recorded()
    for key, text in (("preburner_share", "80"), ("preburner_drop", "15")):
        type_into("conceptPower_" + key, text)
    out["staged_typed_calls"] = [total(), len(provider.calls) - solved, recorded() - before]
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    staged_record = concept.result()
    out["staged_record"] = [recorded() - before, staged_record.schema_version]
    out["staged_pressure"] = staged_record.row("cycle.drive_pressure").value
    out["staged_pressure_text"] = named("conceptValue_cycle.drive_pressure").property("text")

    # 8. length and envelope (LIQ-11)
    def envelope_fields():
        return sorted(i.objectName()[16:] for i in items()
                      if i.objectName().startswith("conceptEnvelope_"))
    calls.clear()
    solved, before = len(provider.calls), recorded()
    out["envelope_fields"] = [envelope_fields()]
    for index in (1, 2):
        concept.setNozzleShape(index); settle()
        out["envelope_fields"].append(envelope_fields())
    type_into("conceptEnvelope_bell_fraction", "0")
    out["input_issue"] = [i.property("code") for i in items()
                          if i.objectName() == "conceptIssue"]
    out["blocked_text"] = named("conceptBlocked").property("text")
    for key, text in (("bell_fraction", "80"), ("forward_length", "350"),
                      ("radial_allowance", "120")):
        type_into("conceptEnvelope_" + key, text)
    out["envelope_typed_calls"] = [total(), len(provider.calls) - solved, recorded() - before]
    out["envelope_shape_index"] = named("conceptNozzleShape").property("currentIndex")
    out["envelope_field_text"] = named("conceptEnvelope_bell_fraction").property("text")
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["envelope_record"] = [recorded() - before, concept.result().schema_version]
    out["envelope_length"] = concept.result().row("mass.engine_length").value
    out["envelope_length_text"] = named("conceptValue_mass.engine_length").property("text")

    # a cone that is not the 15 degree one the cooling section holds
    concept.setNozzleShape(1); settle()
    type_into("conceptEnvelope_nozzle_half_angle", "18")
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["envelope_warning"] = [i.property("text") for i in items()
                               if i.objectName() == "conceptWarning"]

    # 8b. the nozzle contour (LIQ-14): it takes its shape from the envelope section
    def fields_of(prefix):
        return sorted(i.objectName()[len(prefix):] for i in items()
                      if i.objectName().startswith(prefix))
    calls.clear()
    solved, before = len(provider.calls), recorded()
    out["contour_fields"] = [fields_of("conceptContour_")]
    concept.setNozzleShape(2); settle()
    out["contour_fields"].append(fields_of("conceptContour_"))
    out["cone_field"] = ["diverging_half_angle" in fields_of("conceptCooling_")]
    for key, text in (("upstream_radius", "1"), ("downstream_radius", "0.4"),
                      ("initial_angle", "30"), ("exit_angle", "8.5")):
        type_into("conceptContour_" + key, text)
    out["cone_field"].append("diverging_half_angle" in fields_of("conceptCooling_"))
    out["contour_typed_calls"] = [total(), len(provider.calls) - solved, recorded() - before]
    out["contour_field_text"] = named("conceptContour_initial_angle").property("text")
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(1.2)
    out["contour_record"] = [recorded() - before, concept.result().schema_version]
    out["contour_efficiency"] = concept.result().row("contour.divergence_efficiency").value
    out["contour_efficiency_text"] = named(
        "conceptValue_contour.divergence_efficiency").property("text")
    out["contour_warning"] = [i.property("text") for i in items()
                              if i.objectName() == "conceptWarning"]

    # 8c. the cooling channel (LIQ-15): its route shows its inputs and hides the stated wall
    calls.clear()
    solved, before = len(provider.calls), recorded()
    out["channel_fields"] = [fields_of("conceptChannel_")]
    out["wall_field"] = ["wall_temperature" in fields_of("conceptCooling_")]
    out["channel_route_shown"] = []
    for index in (3, 1):                   # picked in the page's own box
        QMetaObject.invokeMethod(named("conceptChannelRoute"), "activated", Q_ARG(int, index)); settle()
        out["channel_route_shown"].append(named("conceptChannelRoute").property("currentIndex"))
        out["channel_fields"].append(fields_of("conceptChannel_"))
    out["wall_field"].append("wall_temperature" in fields_of("conceptCooling_"))
    type_into("conceptCooling_inlet_pressure", "400")
    for key, text in (("channels", "120"), ("rib", "1"), ("chamber_depth", "4"),
                      ("throat_depth", "2.5"), ("end_depth", "5"), ("wall_thickness", "0.8"),
                      ("wall_conductivity", "320"), ("roughness", "2"), ("wall_limit", "300"),
                      ("coolant_density", "420"), ("coolant_viscosity", "110"),
                      ("coolant_conductivity", "0.18")):
        type_into("conceptChannel_" + key, text)
    out["channel_typed_calls"] = [total(), len(provider.calls) - solved, recorded() - before]
    out["channel_tabs"] = [list(named("conceptView").property("model").toVariant())]
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(1.2)
    record = concept.result()
    out["channel_record"] = [recorded() - before, record.schema_version,
                             record.row("channel.highest_gas_wall").reason]
    calls.clear()                          # from here the record is only shown
    solved, before = len(provider.calls), recorded()
    out["channel_wall"] = record.row("channel.highest_gas_wall").value
    out["channel_wall_text"] = named("conceptValue_channel.highest_gas_wall").property("text")
    out["channel_warning"] = [i.property("text") for i in items()
                              if i.objectName() == "conceptWarning"]
    out["channel_tabs"].append(list(named("conceptView").property("model").toVariant()))
    out["channel_closed"] = named("channelTemperatures") is None
    QMetaObject.invokeMethod(named("conceptView"), "selected", Q_ARG(int, 2)); settle(0.6)
    drawn_series = named("channelTemperatures").property("series").toVariant()
    out["channel_curves"] = [[c["label"], len(c["points"]), c["dashed"]] for c in drawn_series]
    out["channel_hottest_drawn"] = max(p["y"] for p in drawn_series[0]["points"])
    out["channel_stations"] = len(record.profile)
    out["channel_caption"] = named("channelCaption").property("text")
    out["channel_calls"] = [total(), len(provider.calls) - solved, recorded() - before]
    # a record without a channel shows its ledger, and the typed wall temperature is back
    concept.setChannelRoute(0); settle()
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["channel_cleared"] = [concept.result().schema_version, named("channelTemperatures") is None,
                              named("conceptLedger").property("visible"),
                              named("conceptCooling_wall_temperature").property("text")]
    QMetaObject.invokeMethod(named("conceptView"), "selected", Q_ARG(int, 0)); settle(0.3)

    for key in ("upstream_radius", "downstream_radius", "initial_angle", "exit_angle"):
        type_into("conceptContour_" + key, "")
    out["cone_field"] += ["diverging_half_angle" in fields_of("conceptCooling_"),
                          named("conceptCooling_diverging_half_angle").property("text")]
    concept.setNozzleShape(1); settle()
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["contour_cleared"] = concept.result().schema_version

    # 8d. the turbopump (LIQ-16): with the power balance, typed in rpm and recorded in rad/s
    from rocketforge.application.analysis import fluid_property_provider as fluid_gateway
    calls.clear()
    solved, before = len(provider.calls), recorded()
    out["turbopump_fields"] = fields_of("conceptTurbopump_")
    pump_typed = (("fuel_speed", "30000"), ("fuel_stages", "1"), ("fuel_head_coefficient", "0.55"),
                  ("fuel_inlet_temperature", "112"), ("fuel_suction_limit", "100"),
                  ("turbine_speed", "30000"), ("turbine_diameter", "200"))
    for key, text in pump_typed:
        type_into("conceptTurbopump_" + key, text)
    out["turbopump_typed_calls"] = [total(), len(provider.calls) - solved, recorded() - before]
    out["turbopump_field_text"] = named("conceptTurbopump_fuel_speed").property("text")
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    record = concept.result()
    head = record.row("turbopump.isentropic_head.fuel")
    out["turbopump_record"] = [recorded() - before, record.schema_version,
                               [record.row("turbopump.pump_speed.fuel").value,
                                record.row("turbopump.turbine_speed").value],
                               named("conceptValue_turbopump.turbine_speed").property("text"),
                               head.state.value, head.reason, fluid_gateway.availability().is_usable]
    out["turbopump_warning"] = [i.property("text") for i in items()
                                if i.objectName() == "conceptWarning" and "suction" in i.property("text")]
    for key, _text in pump_typed:
        type_into("conceptTurbopump_" + key, "")
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["turbopump_cleared"] = [concept.result().schema_version, concept.result().rows_of("turbopump")]

    # 9. the cycle schematic (LIQ-12): the same record, drawn
    calls.clear()
    solved, before = len(provider.calls), recorded()

    def drawn():
        return {i.objectName()[15:]: (i.property("valueText"), i.property("valueUnit"),
                                      i.property("valueMark"))
                for i in items() if i.objectName().startswith("schematicValue_")}
    out["schematic_closed"] = [named("schematicDrawing") is None,
                               named("conceptLedger").property("visible")]
    QMetaObject.invokeMethod(named("conceptView"), "selected", Q_ARG(int, 1)); settle(0.6)
    out["schematic_open"] = [named("schematicDrawing") is not None,
                             not named("conceptLedger").property("visible")]
    out["schematic_title"] = named("schematicTitle").property("text")
    out["schematic_boxes"] = sorted(i.objectName()[13:] for i in items()
                                    if i.objectName().startswith("schematicBox_"))
    out["schematic_lines"] = sum(i.objectName().startswith("schematicLine_") for i in items())
    ledger = {x["rowKey"]: x for x in concept.property("ledgerModel").rows()}
    first = drawn()
    out["schematic_values"] = len(first)
    out["schematic_differs"] = []
    for key, (text, unit, _mark) in first.items():
        base, _, branch = key.rpartition(".")
        row, column = ((ledger[base], {"oxidiser": "oxValue", "fuel": "fuelValue"}[branch])
                       if branch in ("oxidiser", "fuel") else (ledger[key], "rowValue"))
        if (text, unit) not in ((row[column], row["rowUnit"]), ("Unresolved", "")):
            out["schematic_differs"].append([key, text, unit])
    out["schematic_unresolved"] = [sum(v[2] == "U" for v in first.values()),
                                   sum(v[0] == "Unresolved" for v in first.values())]
    cut, outside = [], []
    for theme, w, h in (("light", 1366, 768), ("dark", 1920, 1080), ("dark", 1366, 768)):
        window.setProperty("themeMode", theme)
        window.setProperty("width", w); window.setProperty("height", h); settle(0.5)
        cut += [i.objectName() for i in items()
                if i.objectName().startswith("schematicValue_") and not i.property("fits")]
        view = named("schematicViewport")
        outside.append(view.property("contentWidth") - view.property("width"))
    out["schematic_cut"], out["schematic_outside"] = cut, outside
    out["schematic_name"] = concept.property("schematicDescription")
    out["schematic_fresh"] = named("schematicStale").property("visible")
    type_into("conceptCooling_wall_temperature", "700")
    out["schematic_stale"] = named("schematicStale").property("visible")
    out["schematic_kept"] = drawn() == first
    out["schematic_calls"] = [total(), len(provider.calls) - solved, recorded() - before]
    QMetaObject.invokeMethod(named("conceptRecord"), "clicked"); settle(0.6)
    out["schematic_after_record"] = [drawn() != first, named("schematicStale").property("visible")]

    # 10. Engine Design reads the same record
    QMetaObject.invokeMethod(named("conceptView"), "selected", Q_ARG(int, 0)); settle(0.3)
    calls.clear()
    solved, before = len(provider.calls), recorded()
    on_page = {r["rowId"]: (r["valueText"], r["valueUnit"], r["valueMark"])
               for r in concept.property("schematicValues").rows()}
    box_rows: dict = {}
    for r in concept.property("schematicValues").rows():
        box_rows.setdefault(r["boxKey"], []).append(
            [r["rowId"], f"{r['valueText']} {r['valueUnit']}".rstrip()])
    window.setProperty("width", 1366); window.setProperty("height", 768)
    window.setProperty("appMode", "engine"); settle(0.8)
    space = next(i for i in items() if i.metaObject().className().startswith("EngineWorkspace"))
    out["design_drawn"] = [drawn() == on_page, named("designEmpty").isVisible(),
                           named("schematicStale").isVisible(), named("schematicTitle").isVisible()]
    out["design_status"] = named("designStatus").property("text")
    out["design_list"] = [i.objectName()[11:] for i in items()
                          if i.objectName().startswith("designItem_")]

    def click(item):
        spot = item.mapToScene(QPointF(item.width() / 2, 10)).toPoint()
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, spot); settle(0.4)

    def picked():
        """What the inspector shows: the title, then each row's value."""
        title = [i.property("text") for i in items()
                 if i.objectName() == "designPicked" and i.isVisible()]
        shown = sorted((i.mapToScene(QPointF(0, 0)).y(), i.objectName()[12:], i.property("text"))
                       for i in items()
                       if i.objectName().startswith("designValue_") and i.isVisible())
        return [title, [[key, text] for _y, key, text in shown]]

    def in_view(name):
        view, box = named("schematicViewport"), named(name)
        spot, size = box.mapToItem(view, QPointF(0, 0)), (box.width(), box.height())
        return (spot.x() >= 0 and spot.y() >= 0          # and clear of the 10 px scroll bars
                and spot.x() + size[0] <= view.width() - 10
                and spot.y() + size[1] <= view.height() - 10)
    click(named("schematicBox_turbine"))
    out["design_by_mouse"] = [picked(), [["Turbine"], box_rows["turbine"]]]
    out["design_nozzle_hidden"] = not in_view("schematicBox_nozzle")
    out["design_bar"] = named("schematicScrollX").height()
    click(named("designItem_nozzle"))
    out["design_by_list"] = [picked(), [["Nozzle"], box_rows["nozzle"]]]
    out["design_nozzle_shown"] = in_view("schematicBox_nozzle")
    named("schematicBox_jacket").forceActiveFocus(); settle(0.2)
    QTest.keyClick(window, Qt.Key.Key_Return); settle(0.4)
    out["design_by_keyboard"] = [picked(), [["Cooling jacket"], box_rows["jacket"]]]
    for theme in ("light", "dark"):
        window.setProperty("themeMode", theme); settle(0.3)
    concept.setCooling("wall_temperature", "650"); settle(0.4)
    out["design_stale"] = [named("schematicStale").isVisible(), drawn() == on_page,
                           named("schematicDrawing") is not None]

    def command(name):
        QMetaObject.invokeMethod(space, "runCommand", Q_ARG("QVariant", name)); settle(0.5)

    def texts():
        found, stack = [], [space]
        while stack:
            node = stack.pop()
            for child in node.childItems():
                if child.isVisible():
                    stack.append(child)
                    text = child.property("text")
                    if isinstance(text, str) and text.strip():
                        found.append(text.strip())
        return found
    command("engine.demo")
    out["design_tab_closed"] = named("schematicDrawing") is None   # not kept behind the sketch
    out["sketch_honesty"] = named("sketchHonesty").isVisible()
    out["sketch_texts"] = texts()
    for part in range(1, 8):
        QMetaObject.invokeMethod(space, "openComponentWorkspace", Q_ARG("QVariant", f"n{part}"))
        settle(0.3)
        out["sketch_texts"] += texts()
    out["design_calls"] = [total(), len(provider.calls) - solved, recorded() - before]
    command("open.concept")
    out["design_kept_pick"] = picked()[0]
    assert concept.loadRecordJson(open_feed_record); settle(0.5)
    # a record from elsewhere does not match the live upstream: its study would not be of it
    out["sensitivity_loaded"] = [concept.property("canRunSensitivity"),
                                 concept.property("sensitivityBlocker")]
    out["design_other_record"] = [space.property("conceptKey"), [i.objectName()[11:] for i in items()
                                                if i.objectName().startswith("designItem_")]]
    window.setProperty("appMode", "analysis"); settle(0.3)

    # 11. negative control
    calls.clear()
    iso.setMachAndSolve(3.0); settle()
    out["negative_control_calls"] = total()
    out["warnings"] = warnings
    return out


def _run() -> dict:
    completed = subprocess.run(
        [sys.executable, str(pathlib.Path(__file__).resolve())], cwd=PROJECT_ROOT,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONUNBUFFERED="1"),
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=400)
    assert completed.returncode == 0, completed.stderr[-3000:]
    lines = [line for line in completed.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, completed.stdout[-2000:] + completed.stderr[-2000:]
    return json.loads(lines[-1][len("RESULT "):])


@pytest.fixture(scope="module")
def run():
    return _run()


def test_the_instrument_is_live(run):
    assert run["wrapped"] > 20 and run["positive_control_calls"] > 0
    assert run["negative_control_calls"] > 0


def test_the_chain_was_built_through_its_pages(run):
    assert run["chain_ok"] == [True, True, True]


def test_the_page_is_the_sixth_liquid_engine_step(run):
    assert run["nav_index"] >= 0 and run["family"][0][5] == run["nav_index"]


def test_browsing_records_and_solves_nothing(run):
    assert run["status_before"] == "Not recorded" and run["record_enabled_before"]
    assert run["browse_records"] == 0 and run["browse_calls"] == 0
    assert run["browse_catalog_reads"] == 0          # no record yet: the catalog is not read
    assert run["context_before_record"].startswith("Record a concept")


def test_one_press_records_once(run):
    assert run["record_records"] == 1 and run["record_count"] == 1
    assert run["record_calls"] == 0                  # recording solves nothing
    assert run["status_after"].startswith("Recorded with") and run["ledger_rows"] > 50
    assert run["throat_text"] == format(run["sizing_throat"] * 1e3, ",.2f")
    assert run["burn_state"] == "Stated"
    assert run["copied_is_record"] and run["copy_records"] == 1   # copying records nothing


def test_the_export_button_writes_the_record_into_the_picked_folder(run):
    assert run["export_enabled"] == [False, True]         # nothing to export before a record
    assert run["export_dialog"] is True
    #   one folder, reads back, named in the message, stale?, nothing recorded, record kept
    assert run["export"] == [1, True, True, False, 0, True]
    assert run["export_nowhere"] == [False, "Not exported: "]
    assert run["export_stale"] == [1, True, True, True, 0, True]


def test_after_recording_nothing_records_and_an_input_makes_it_stale(run):
    assert run["revisit_records"] == 0 and run["revisit_calls"] == 0
    assert run["stale_status"] == "Stale — record again"
    assert run["stale_reasons"] == ["• a stated input on this page changed"]
    assert run["after_records"] == 0 and run["after_calls"] == 0
    assert run["record_count_after"] == 1
    assert run["after_catalog_reads"] == 1           # opening the context reads, once
    assert run["context_note"] == "No list is formed: feed architecture open in LIQ-2."
    assert "configurations record a pair and a cycle" in run["context_coverage"]


def test_a_gas_generator_engine_records_its_balance_with_one_equilibrium_call(run):
    assert run["power_hidden_before"] and run["power_shown"]
    assert run["power_typed_calls"] == [0, 0, 0]     # typing solves and records nothing
    assert run["power_field_text"] == "60"
    assert run["power_record"] == [1, 1]
    flow = run["power_rows"]["turbine_flow"]
    assert flow > 0.0 and run["power_rows"]["turbine_power"] > 0.0
    assert run["power_flow_text"] == format(flow, ",.4f")
    assert len(run["power_warning"]) == 1 and "turbine-inlet limit" in run["power_warning"][0]
    assert run["power_status"].startswith("Recorded with")


def test_the_sensitivity_view_records_again_and_leaves_the_record_alone(run):
    assert run["sensitivity_views"] == ["Ledger", "Cycle", "Sensitivity"]
    assert run["sensitivity_ready"] == [True, "14 inputs: about 56 records", "", True]
    assert run["sensitivity_before_run"] == [0, False]       # choosing and typing record nothing
    assert run["sensitivity_running"] == [True, "Cancel"]
    # four records per input and two for the range; one equilibrium call each; Record not pressed
    assert run["sensitivity_done"] == [58, 58, "58 records", True, 2]
    lines = run["sensitivity_lines"]
    assert run["sensitivity_first"] == "power.turbine_efficiency"            # the one range first
    eta = lines["power.turbine_efficiency"]
    assert eta[0] == run["sensitivity_shown"] and float(eta[0]) < 0          # a better turbine, less gas
    assert eta[4] == "0.05" and eta[1] != "—" and eta[2] != "—"
    assert float(eta[3]) == pytest.approx(float(eta[2]) - float(eta[1]), abs=1e-4)
    assert lines["power.drive_pressure"][4:] == ["-3", "A range must be finite and above zero."]
    assert lines["power.exhaust_impulse"][0] == "0"                          # not the flow's input
    assert run["sensitivity_stale"] == [True, True]
    assert run["sensitivity_cleared"] == [False, False, "cycle.turbine_flow"]
    assert run["sensitivity_loaded"] == [
        False, "The upstream records changed since this record: record again first."]


def test_cooling_is_typed_without_a_solve_and_recorded_with_one_transport_call(run):
    assert run["cooling_typed_calls"] == [0, 0, 0]
    assert run["cooling_field_text"] == "15" and run["coolant_index"] == 1
    # one transport solve, and the gas generator's one equilibrium
    assert run["cooling_record"] == [1, 1, 1]
    assert run["cooling_flux"] > 0.0
    assert run["cooling_flux_text"] == format(run["cooling_flux"] * 1e-6, ",.4g")
    assert run["cooling_version"] == 6


def test_another_cycle_shows_its_own_inputs_and_keeps_what_was_typed(run):
    """LIQ-10: the same section, other fields; nothing is solved until Record."""
    assert len(run["gg_fields"]) == 14 and len(run["staged_fields"]) == 13
    assert set(run["staged_fields"]) - set(run["gg_fields"]) == {"preburner_share",
                                                                 "preburner_drop"}
    assert run["staged_title"] == "Power balance · staged combustion"
    assert run["staged_kept_text"] == "0.55"
    assert run["staged_typed_calls"] == [0, 0, 0]
    assert run["staged_record"] == [1, 6]
    assert run["staged_pressure"] > 0.0
    assert run["staged_pressure_text"] == format(run["staged_pressure"] * 1e-5, ",.4f")


def test_the_envelope_section_shows_one_shape_and_records_only_on_record(run):
    """LIQ-11."""
    common = ["forward_length", "radial_allowance"]
    assert run["envelope_fields"] == [common, common[:1] + ["nozzle_half_angle"] + common[1:],
                                      ["bell_fraction"] + common]
    assert run["input_issue"] == ["ENVELOPE_INPUT_INVALID"]
    assert run["blocked_text"] == "1 issue stops the record; listed under the inputs."
    assert run["envelope_typed_calls"] == [0, 0, 0]
    assert run["envelope_shape_index"] == 2 and run["envelope_field_text"] == "80"
    assert run["envelope_record"] == [1, 6]
    assert run["envelope_length"] > 0.35
    assert run["envelope_length_text"] == format(run["envelope_length"] * 1e3, ",.1f")
    assert sum("two cones" in t for t in run["envelope_warning"]) == 1


def test_the_contour_section_follows_the_shape_and_replaces_the_cooled_cone(run):
    """LIQ-14."""
    radii = ["downstream_radius", "upstream_radius"]
    assert run["contour_fields"] == [radii, radii[:1] + ["exit_angle", "initial_angle"]
                                     + radii[1:]]
    assert run["cone_field"] == [True, False, True, "15"]      # hidden, not forgotten
    assert run["contour_typed_calls"] == [0, 0, 0]
    assert run["contour_field_text"] == "30"
    assert run["contour_record"] == [1, 7]
    assert 0.97 < run["contour_efficiency"] < 1.0
    assert run["contour_efficiency_text"] == format(run["contour_efficiency"], ".4f")
    assert run["contour_cleared"] == 6
    # the cooling section holds a throat curvature of 1.5, outside the wall's 0.4 to 1
    assert sum("two wall radii" in t for t in run["contour_warning"]) == 1


def test_the_channel_section_follows_its_route_and_draws_its_record(run):
    everything = sorted(["channels", "rib", "chamber_depth", "throat_depth", "end_depth",
                         "wall_thickness", "wall_conductivity", "roughness", "wall_limit",
                         "coolant_density", "coolant_viscosity", "coolant_conductivity"])
    assert run["channel_fields"] == [[], sorted([*everything, "inlet_area_ratio"]), everything]
    assert run["channel_route_shown"] == [3, 1]
    assert run["wall_field"] == [True, False]
    assert run["channel_typed_calls"] == [0, 0, 0]
    assert run["channel_record"] == [1, 8, ""]
    assert run["channel_wall_text"] == format(run["channel_wall"], ",.1f")
    assert sum("above the stated limit of 300 K" in t for t in run["channel_warning"]) == 1
    assert run["channel_tabs"] == [["Ledger", "Cycle", "Sensitivity"],
                                   ["Ledger", "Cycle", "Channel", "Sensitivity"]]
    assert run["channel_closed"]
    assert run["channel_curves"] == [[name, run["channel_stations"], False] for name in (
        "Wall, gas side", "Wall, coolant side", "Coolant")]
    assert run["channel_hottest_drawn"] == run["channel_wall"]
    assert run["channel_caption"].startswith("One pass, from the nozzle end.")
    assert run["channel_calls"] == [0, 0, 0]
    assert run["channel_cleared"] == [7, True, True, "800"]


def test_the_turbopump_section_is_typed_in_rpm_and_recorded_in_rad_per_s(run):
    """LIQ-16: the section of a pump-fed engine with a modelled cycle; staged combustion has one turbine."""
    import math
    pumps = [f"{branch}_{key}" for branch in ("oxidiser", "fuel")
             for key in ("speed", "stages", "head_coefficient", "inlet_temperature", "suction_limit")]
    assert run["turbopump_fields"] == sorted([*pumps, "turbine_speed", "turbine_diameter"])
    assert run["turbopump_typed_calls"] == [0, 0, 0]
    assert run["turbopump_field_text"] == "30000"
    count, version, speed, shown, state, reason, fluids_usable = run["turbopump_record"]
    assert (count, version) == (1, 9)
    assert speed == [30000.0 * (2.0 * math.pi / 60.0)] * 2 and shown == "30,000"   # rpm times the page factor
    if fluids_usable:
        assert (state, reason) == ("computed", "")
        assert len(run["turbopump_warning"]) == 1 and "above the stated limit of 100" in run["turbopump_warning"][0]
    else:
        assert state == "unresolved" and reason
    assert run["turbopump_cleared"] == [6, []]


def test_the_schematic_draws_the_record_and_records_nothing(run):
    """LIQ-12."""
    assert run["schematic_closed"] == [True, True] and run["schematic_open"] == [True, True]
    assert run["schematic_title"] == "Staged combustion"
    assert run["schematic_boxes"] == sorted([
        "supply.oxidiser", "supply.fuel", "pump.oxidiser", "pump.fuel", "kick", "burner",
        "turbine", "jacket", "injector", "chamber", "nozzle"])
    assert run["schematic_lines"] == 14              # 10 streams, 3 shafts, 1 heat line
    assert run["schematic_values"] > 35 and run["schematic_differs"] == []
    assert run["schematic_unresolved"][0] == run["schematic_unresolved"][1]
    assert run["schematic_cut"] == [] and max(run["schematic_outside"]) <= 0
    assert run["schematic_name"].startswith("Cycle schematic, Staged combustion.")
    assert run["schematic_calls"] == [0, 0, 0]


def test_the_schematic_is_of_the_record_not_of_the_inputs(run):
    """The stale-against-solved fixture: an edited input changes nothing that is drawn."""
    assert not run["schematic_fresh"] and run["schematic_stale"] and run["schematic_kept"]
    assert run["schematic_after_record"] == [True, False]


def test_engine_design_without_a_record_names_the_page_to_open(run):
    """LIQ-12 §7.4."""
    assert run["design_empty"] == [True, True, 0]
    assert "Open the Engine Concept page in the Liquid Engine group" in run["design_empty_text"]
    assert run["design_led_to"] == ["analysis", True]


def test_engine_design_shows_the_record_and_records_nothing(run):
    assert run["design_drawn"] == [True, False, False, True]
    assert run["design_status"].startswith("Recorded with")
    assert sorted(run["design_list"]) == run["schematic_boxes"]
    for way in ("mouse", "list", "keyboard"):
        shown, expected = run[f"design_by_{way}"]
        assert shown == expected, way
    assert run["design_stale"] == [True, True, True]
    assert run["design_calls"] == [0, 0, 0]
    assert run["design_tab_closed"] and run["design_kept_pick"] == ["Cooling jacket"]


def test_a_picked_component_is_brought_into_view(run):
    """At 1366 px the drawing is wider than the tab: a bar says so, a pick scrolls to it."""
    assert run["design_nozzle_hidden"] and run["design_bar"] >= 8
    assert run["design_nozzle_shown"]


def test_a_component_the_new_record_lacks_is_not_kept(run):
    assert run["design_other_record"] == ["", ["injector", "chamber", "nozzle"]]


def test_the_sketch_holds_no_value(run):
    """No em dash waiting for a number, and no digit but a count or the zoom (§8.11)."""
    assert run["sketch_honesty"] and "Main Chamber" in run["sketch_texts"]
    assert "Not connected" in run["sketch_texts"]
    counted = re.compile(r"\d+( components?)?|\d+%")
    for text in run["sketch_texts"]:
        assert text not in ("—", "-"), run["sketch_texts"]
        assert not re.search(r"\d", text) or counted.fullmatch(text), text
        for word in ("pintle", "regen", "fuel rich", "ox rich", "centrifugal", "LOX", "Vacuum",
                     "gas generator"):
            assert word.lower() not in text.lower(), text


def test_no_mock_value_is_left_in_engine_design():
    ui = PROJECT_ROOT / "ui"
    assert not list(ui.rglob("MockEngineData.qml"))
    for path in [*(ui / "engine").rglob("*.qml"), ui / "engine" / "model" / "qmldir"]:
        text = path.read_text(encoding="utf-8")
        for name in ("MockEngineData", "MockData", "readout:", "subtitle:", 'value: "—"'):
            assert name not in text, (path.name, name)
    data = (ui / "data" / "MockData.qml").read_text(encoding="utf-8")
    assert re.findall(r"property \w+ (\w+)", data) == ["equationEntries"]


def test_no_qml_warning(run):
    assert run["warnings"] == [], run["warnings"]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
