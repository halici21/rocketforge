"""Vehicle Stability (AER-1/AER-2) and its family pages in the running application.

A subprocess starts the real shell (``main.configure_application`` and
``main.build_engine``). Then: open the page, switch theme and window size,
leave and return -- **zero** evaluations; choose an example with the real
segmented control -- **one**; edit a fin span through the real field -- the CP
moves aft; play the burn -- the CG marker moves and no evaluation happens.
The run also checks that the page prints no Qt/QML warning and does not
accumulate page instances.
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

    from PySide6.QtCore import QCoreApplication, QEvent, QtMsgType, QUrl, qInstallMessageHandler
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
    window.setProperty("width", 1920); window.setProperty("height", 1080)
    probe = QQmlComponent(engine)
    probe.setData(b'import QtQuick\nimport RocketForge 1.0\nimport "data" as D\n'
                  b'QtObject { property var nav: D.Navigation; property var vs: VehicleStability; '
                  b'property var fd: FinDesign; property var cs: ControlSurface; '
                  b'property var pc: PitchControl; property var fs: FlightSimulation; property var fdisp: FlightDispersion }',
                  QUrl.fromLocalFile(str(app_main.UI_DIR / "_vehicle_stability_runtime.qml")))
    holder = probe.create()
    nav, vs = holder.property("nav"), holder.property("vs")

    def settle(seconds=0.3):
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            time.sleep(0.005)

    def items(root=None):
        out, stack = [], [root or window.contentItem()]
        while stack:
            node = stack.pop()
            for child in node.childItems():
                out.append(child)
                stack.append(child)
        return out

    def named(name):
        found = [i for i in items() if i.objectName() == name]
        return found[0] if found else None

    out: dict = {}
    index = nav.indexOfKey("vehiclestability")
    out["nav_index"] = index
    out["family"] = [f["groups"][0]["items"] for f in nav.property("families").toVariant()
                     if f["key"] == "vehicle"] if hasattr(nav.property("families"), "toVariant") else []
    window.setProperty("currentPageIndex", index); settle(0.8)

    # 1. browsing evaluates nothing
    out["status_before"] = named("vehicleStatus").property("text")
    for theme in ("dark", "light"):
        window.setProperty("themeMode", theme); settle(0.3)
    for w, h in ((1366, 768), (2560, 1440), (1920, 1080)):
        window.setProperty("width", w); window.setProperty("height", h); settle(0.3)
    counts = []
    for _ in range(3):
        window.setProperty("currentPageIndex", nav.indexOfKey("home")); settle(0.4)
        window.setProperty("currentPageIndex", index); settle(0.5)
        counts.append(sum(1 for i in items() if i.objectName() == "vehicleExample"))
    out["page_instances"] = counts
    controller = vs
    out["evaluations_while_browsing"] = _evaluations(controller)

    # 2. the real example selector
    selector = named("vehicleExample")
    selector.setProperty("currentIndex", 0)
    selector.selected.emit(0); settle(0.6)
    out["evaluations_after_example"] = _evaluations(controller)
    out["status_after"] = named("vehicleStatus").property("text")
    out["xcp_before"] = controller.property("xcp")
    out["cp_marker_x_before"] = named("vehicleCpMarker").property("x")
    out["margin_label"] = named("vehicleMarginLabel").property("text")

    # 3. a real input field: a larger tail-fin span moves the CP aft
    field = named("vehicleParam_fin:0:span")
    field.setProperty("text", "0.09")
    field.edited.emit(); settle(0.8)
    out["xcp_after"] = controller.property("xcp")
    out["cp_marker_x_after"] = named("vehicleCpMarker").property("x")
    evaluations = _evaluations(controller)

    # 4. the burn player moves the CG and evaluates nothing
    cg_start = named("vehicleCgMarker").property("x")
    controller.setFrame(controller.property("frameCount") - 1); settle(0.8)
    out["cg_moved"] = abs(named("vehicleCgMarker").property("x") - cg_start) > 1.0
    out["frame_label"] = named("vehicleFrameLabel").property("text")
    out["evaluations_during_playback"] = _evaluations(controller) - evaluations

    # 5. Fin Sizing & Flutter: browsing computes nothing; Compute is one action
    fins = holder.property("fd")
    fin_index = nav.indexOfKey("findesign")
    out["fin_nav_index"] = fin_index
    window.setProperty("currentPageIndex", fin_index); settle(0.8)
    for theme in ("dark", "light"):
        window.setProperty("themeMode", theme); settle(0.3)
    out["fin_computations_browsing"] = fins.computations
    out["fin_status_before"] = named("finStatus").property("text")
    target = named("finTarget")
    target.setProperty("text", "2"); target.edited.emit(); settle(0.3)
    out["fin_computations_after_edit"] = fins.computations
    named("finCompute").clicked.emit(); settle(1.5)
    out["fin_computations_after_compute"] = fins.computations
    out["fin_status_after"] = named("finStatus").property("text")
    out["fin_sized_text"] = named("finValue_sized_span").property("text")
    named("finApply").clicked.emit(); settle(0.8)
    out["margin_after_apply"] = controller.analysis().minimum_margin.margin
    out["fin_status_after_apply"] = named("finStatus").property("text")

    # 6. Control Surfaces: browsing and playing compute nothing; Compute is one action
    control = holder.property("cs")
    window.setProperty("currentPageIndex", nav.indexOfKey("controlsurface")); settle(0.8)
    out["ctl_nav_index"] = nav.indexOfKey("controlsurface")
    out["ctl_computations_browsing"] = control.computations
    out["ctl_status_before"] = named("ctlStatus").property("text")
    named("ctlCompute").clicked.emit(); settle(1.0)
    out["ctl_computations_after_compute"] = control.computations
    out["ctl_status_after"] = named("ctlStatus").property("text")
    out["ctl_cn_delta"] = named("ctlValue_cn_delta").property("text")
    control.setFrame(40); settle(0.5)
    out["ctl_frame_label"] = named("ctlFrameLabel").property("text")
    out["ctl_computations_after_play"] = control.computations

    # 7. Pitch Control: browsing and playing compute nothing; Compute is one action
    pitch = holder.property("pc")
    window.setProperty("currentPageIndex", nav.indexOfKey("pitchcontrol")); settle(0.8)
    out["pitch_nav_index"] = nav.indexOfKey("pitchcontrol")
    out["pitch_computations_browsing"] = pitch.computations
    out["pitch_status_before"] = named("pitchStatus").property("text")
    named("pitchCompute").clicked.emit()
    end = time.perf_counter() + 90            # it computes in turns (AER-12)
    while pitch.busy and time.perf_counter() < end:
        settle(0.05)
    settle(0.5)
    out["pitch_computations_after_compute"] = pitch.computations
    out["pitch_status_after"] = named("pitchStatus").property("text")
    out["pitch_m_delta"] = named("pitchValue_m_delta").property("text")
    out["pitch_poles"] = sum(1 for i in items() if i.objectName() == "pitchPole")
    pitch.setFrame(120); settle(0.5)
    out["pitch_frame_label"] = named("pitchFrameLabel").property("text")
    out["pitch_theta_mid"] = pitch.property("frameTheta")
    pitch.setRun(4); pitch.setFrame(60); settle(0.5)
    out["pitch_gust_label"] = named("pitchFrameLabel").property("text")
    out["pitch_computations_after_play"] = pitch.computations
    control.setInput("bandwidth", "12"); settle(0.3)
    out["pitch_status_after_upstream_edit"] = named("pitchStatus").property("text")
    out["pitch_computations_after_upstream_edit"] = pitch.computations

    # 8. Flight Simulation: browsing and playing compute nothing; Compute is one action
    flight = holder.property("fs")
    window.setProperty("currentPageIndex", nav.indexOfKey("flightsimulation")); settle(0.8)
    for theme in ("dark", "light"):
        window.setProperty("themeMode", theme); settle(0.3)
    out["flight_nav_index"] = nav.indexOfKey("flightsimulation")
    out["flight_computations_browsing"] = flight.computations
    out["flight_status_before"] = named("flightStatus").property("text")
    named("flightCompute").clicked.emit(); settle(1.5)
    out["flight_computations_after_compute"] = flight.computations
    out["flight_status_after"] = named("flightStatus").property("text")
    out["flight_apogee"] = named("flightValue_apogee").property("text")
    out["flight_event_markers"] = sum(1 for i in items() if i.objectName() == "flightEventMarker")
    marker = named("flightMarker")
    start = (marker.property("x"), marker.property("y"))
    flight.setFrame(flight.property("frameCount") // 2); settle(0.5)
    out["flight_marker_moved"] = (abs(marker.property("x") - start[0])
                                  + abs(marker.property("y") - start[1])) > 5.0
    out["flight_frame_label"] = named("flightFrameLabel").property("text")
    out["flight_theta_mid"] = flight.property("frameTheta")
    out["flight_computations_after_play"] = flight.computations
    # the event labels, in the coordinates of the trajectory view, at one scale and stretched
    stretch, view = named("flightStretch"), named("flightTrajectory")
    for key, on in (("flight_labels", False), ("flight_labels_stretched", True)):
        stretch.setProperty("checked", on); stretch.toggled.emit(); settle(0.5)
        labels = [i for i in items(view) if i.objectName() == "flightEventLabel"]
        out[key] = {i.property("text"): [i.mapToItem(view, i.boundingRect()).left(),
                                         i.mapToItem(view, i.boundingRect()).right(),
                                         view.property("width")] for i in labels}
    stretch.setProperty("checked", False); stretch.toggled.emit(); settle(0.3)
    named("flightSource").selected.emit(1); settle(0.3)
    out["flight_status_after_source"] = named("flightStatus").property("text")
    out["flight_computations_after_source"] = flight.computations

    # 9. Flight Simulation in 6-DOF: the model is one more question; the ground
    #    track and the rear view move with the frame and compute nothing
    named("flightSource").selected.emit(0)
    named("flightModel").selected.emit(1); settle(0.3)
    for key, text in (("launch_azimuth_deg", "30"), ("wind_from_deg", "120"),
                      ("fin_cant_deg", "1"), ("roll_inertia", "0.0003")):
        flight.setInput(key, text)
    settle(0.3)
    out["flight6_inputs_visible"] = named("flight_fin_cant_deg").property("visible")
    named("flightCompute").clicked.emit(); settle(2.5)
    out["flight6_computations"] = flight.computations
    out["flight6_status"] = named("flightStatus").property("text")
    out["flight6_six_dof"] = flight.property("sixDof")
    out["flight6_crossrange"] = named("flightValue_crossrange").property("text")
    out["flight6_rear_visible"] = named("flightRearView").property("visible")
    toggle = named("flightTopView")
    toggle.setProperty("checked", True); toggle.toggled.emit(); settle(0.5)
    out["flight6_track_visible"] = named("flightGroundTrack").property("visible")
    out["flight6_side_hidden"] = not named("flightTrajectory").property("visible")
    dot = named("flightTrackMarker")
    flight.setFrame(0); settle(0.3)
    start = (dot.property("x"), dot.property("y"))
    flight.setFrame(flight.property("frameCount") - 1); settle(0.5)
    out["flight6_track_moved"] = (abs(dot.property("x") - start[0])
                                  + abs(dot.property("y") - start[1])) > 5.0
    out["flight6_frame_label"] = named("flightFrameLabel").property("text")
    out["flight6_computations_after_play"] = flight.computations
    for theme in ("dark", "light"):
        window.setProperty("themeMode", theme); settle(0.3)

    # 10. Flight Dispersion: browsing runs nothing; Run flies one flight per
    #     turn and the views fill in; the 6-DOF nominal of step 9 is flown
    disp = holder.property("fdisp")
    window.setProperty("currentPageIndex", nav.indexOfKey("flightdispersion")); settle(0.8)
    out["disp_nav_index"] = nav.indexOfKey("flightdispersion")
    out["disp_started_browsing"] = disp.started
    out["disp_status_before"] = named("dispStatus").property("text")
    out["disp_has_nominal"] = disp.property("hasNominal")
    disp.setInput("runs", "3")
    named("dispIllustrative").clicked.emit(); settle(0.2)
    named("dispRun").clicked.emit()
    end = time.perf_counter() + 60
    while disp.property("busy") and time.perf_counter() < end:
        settle(0.2)
    settle(0.5)
    out["disp_started"] = disp.started
    out["disp_status_after"] = named("dispStatus").property("text")
    out["disp_runs_done"] = disp.property("runsDone")
    out["disp_apogee_values"] = named("dispSpreadValues_apogee").property("text")
    out["disp_scatter_points"] = len(disp.property("scatterPoints"))
    for theme in ("dark", "light"):
        window.setProperty("themeMode", theme); settle(0.3)

    # 11. AER-6d: paste an engine concept record through the real button;
    #     choosing the basis evaluates the vehicle once, and Flight and
    #     Dispersion turn stale without computing
    from PySide6.QtGui import QGuiApplication as _App
    record = (PROJECT_ROOT / "tests" / "engine" / "data"
              / "engine_concept_36kn_corrected.json").read_text(encoding="utf-8")
    window.setProperty("currentPageIndex", index); settle(0.6)
    flight_runs, disp_runs = flight.computations, disp.started
    out["concept_stale_before"] = flight.property("resultStale")
    evaluations = _evaluations(controller)
    _App.clipboard().setText(record)
    named("vehicleConceptPaste").clicked.emit(); settle(0.4)
    out["concept_evaluations_paste"] = _evaluations(controller) - evaluations
    out["concept_source_waiting"] = named("vehicleMotorSource").property("text")
    out["concept_basis_visible"] = named("vehicleThrustBasis").property("visible")
    out["concept_stale_after_paste"] = flight.property("resultStale")
    vs.setThrustBasis(1); settle(0.4)
    out["concept_stale_after_basis"] = flight.property("resultStale")
    out["concept_evaluations_basis"] = _evaluations(controller) - evaluations
    out["concept_source"] = named("vehicleMotorSource").property("text")
    out["concept_thrust_text"] = named("vehicleMotorValue_thrust").property("text")
    for theme in ("dark", "light"):
        window.setProperty("themeMode", theme); settle(0.3)
    window.setProperty("currentPageIndex", nav.indexOfKey("flightsimulation")); settle(0.6)
    out["concept_flight_status"] = named("flightStatus").property("text")
    out["concept_flight_exit_enabled"] = named("flight_nozzle_exit_mm").property("enabled")
    out["concept_flight_exit_text"] = named("flight_nozzle_exit_mm").property("text")
    window.setProperty("currentPageIndex", nav.indexOfKey("flightdispersion")); settle(0.6)
    out["concept_flight_runs"] = flight.computations - flight_runs
    out["concept_disp_runs"] = disp.started - disp_runs
    out["concept_evaluations_total"] = _evaluations(controller) - evaluations
    out["warnings"] = warnings
    return out


def _evaluations(controller) -> int:
    # The controller is a Python QObject; the singleton handed back to Python is
    # the same instance, so its plain attribute is readable.
    return int(getattr(controller, "evaluations", -1))


def _run() -> dict:
    completed = subprocess.run(
        [sys.executable, str(pathlib.Path(__file__).resolve())], cwd=PROJECT_ROOT,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONUNBUFFERED="1"),
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert completed.returncode == 0, completed.stderr[-3000:]
    lines = [line for line in completed.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, completed.stdout[-2000:] + completed.stderr[-2000:]
    return json.loads(lines[-1][len("RESULT "):])


@pytest.fixture(scope="module")
def run():
    return _run()


def test_the_page_is_in_the_vehicle_family(run):
    """Vehicle Sizing (AER-7) comes first; the pages that read a vehicle follow."""
    assert run["nav_index"] >= 0
    assert run["family"][0][1] == run["nav_index"]


def test_browsing_evaluates_nothing(run):
    assert run["evaluations_while_browsing"] == 0
    assert run["status_before"] == "No vehicle"


def test_choosing_an_example_evaluates_once(run):
    assert run["evaluations_after_example"] == 1
    assert run["status_after"].startswith("Evaluated")
    assert run["margin_label"].startswith("static margin ")


def test_a_larger_fin_moves_the_cp_aft_on_screen(run):
    assert run["xcp_after"] > run["xcp_before"]
    assert run["cp_marker_x_after"] > run["cp_marker_x_before"]


def test_playback_moves_the_cg_without_evaluating(run):
    assert run["cg_moved"]
    assert run["evaluations_during_playback"] == 0
    assert run["frame_label"].startswith("t = 1.5 s")


def test_fin_page_computes_only_on_compute_and_applies_the_span(run):
    assert run["fin_nav_index"] == run["family"][0][2]
    assert run["fin_computations_browsing"] == 0
    assert run["fin_computations_after_edit"] == 0
    assert run["fin_status_before"] == "Not computed"
    assert run["fin_computations_after_compute"] == 1
    assert run["fin_status_after"].startswith("Computed")
    assert float(run["fin_sized_text"]) > 0
    assert abs(run["margin_after_apply"] - 2.0) < 1e-4
    assert run["fin_status_after_apply"] == "Stale — compute again"


def test_control_page_computes_only_on_compute(run):
    assert run["ctl_nav_index"] == run["family"][0][3]
    assert run["ctl_computations_browsing"] == 0
    assert run["ctl_status_before"] == "Not computed"
    assert run["ctl_computations_after_compute"] == 1
    assert run["ctl_status_after"].startswith("Computed")
    assert float(run["ctl_cn_delta"]) > 0
    assert run["ctl_frame_label"].startswith("t = ")
    assert run["ctl_computations_after_play"] == 1


def test_pitch_page_computes_only_on_compute(run):
    assert run["pitch_nav_index"] == run["family"][0][5]
    assert run["pitch_computations_browsing"] == 0
    assert run["pitch_status_before"] == "Not computed"
    assert run["pitch_computations_after_compute"] == 1
    assert run["pitch_status_after"].startswith("Computed")
    assert float(run["pitch_m_delta"]) != 0.0
    assert run["pitch_poles"] >= 3 + 5 + 4
    assert run["pitch_frame_label"].startswith("Step · PID · t ")
    assert run["pitch_theta_mid"] > 0.0
    assert run["pitch_gust_label"].startswith("Gust · PID · t ")
    assert run["pitch_computations_after_play"] == 1
    # editing the actuator upstream makes this result stale, and computes nothing
    assert run["pitch_status_after_upstream_edit"] == "Stale — compute again"
    assert run["pitch_computations_after_upstream_edit"] == 1


def test_flight_page_computes_only_on_compute(run):
    assert run["flight_nav_index"] == run["family"][0][7]
    assert run["flight_computations_browsing"] == 0
    assert run["flight_status_before"] == "Not computed"
    assert run["flight_computations_after_compute"] == 1
    assert run["flight_status_after"].startswith("Computed")
    assert float(run["flight_apogee"]) > 100.0
    assert run["flight_event_markers"] == 3      # burnout, maximum q, apogee
    assert run["flight_marker_moved"]
    assert run["flight_frame_label"].startswith("t ")
    assert 0.5 < run["flight_theta_mid"] < 1.6
    assert run["flight_computations_after_play"] == 1
    # choosing the stated table makes this result stale, and computes nothing
    assert run["flight_status_after_source"] == "Stale — compute again"
    assert run["flight_computations_after_source"] == 1


def test_dispersion_page_runs_only_on_run(run):
    assert run["disp_nav_index"] == run["family"][0][10]
    assert run["disp_started_browsing"] == 0
    assert run["disp_status_before"] == "Not run"
    assert run["disp_has_nominal"]
    assert run["disp_started"] == 1
    assert run["disp_runs_done"] == 3
    assert run["disp_status_after"].startswith("Run")
    assert run["disp_apogee_values"].startswith("mean ")
    assert run["disp_scatter_points"] == 3


@pytest.mark.parametrize("scale", ["flight_labels", "flight_labels_stretched"])
def test_flight_event_labels_stay_inside_the_view(run, scale):
    assert len(run[scale]) == 3
    cut = {text: box for text, box in run[scale].items() if box[0] < 0 or box[1] > box[2]}
    assert cut == {}


def test_six_dof_flight_shows_the_ground_track_and_the_roll(run):
    assert run["flight6_inputs_visible"]
    assert run["flight6_computations"] == 2
    assert run["flight6_status"].startswith("Computed")
    assert run["flight6_six_dof"]
    assert abs(float(run["flight6_crossrange"])) > 1.0
    assert run["flight6_rear_visible"]
    assert run["flight6_track_visible"] and run["flight6_side_hidden"]
    assert run["flight6_track_moved"]
    assert "β" in run["flight6_frame_label"]
    assert run["flight6_computations_after_play"] == 2


def test_a_pasted_engine_concept_flies_after_its_basis_is_chosen(run):
    # The flight goes stale on the basis, not on the paste: until a basis is
    # chosen the example's motor is still the one flown.
    assert run["concept_stale_before"] is False
    assert run["concept_stale_after_paste"] is False
    assert run["concept_stale_after_basis"] is True
    assert run["concept_evaluations_paste"] == 1
    assert run["concept_source_waiting"].startswith("Own motor")
    assert run["concept_basis_visible"]
    assert run["concept_evaluations_basis"] == 2
    assert run["concept_source"].startswith("Engine concept ")
    assert run["concept_thrust_text"] == "36"
    assert run["concept_flight_status"].startswith("Stale")
    assert run["concept_flight_exit_enabled"] is False
    assert run["concept_flight_exit_text"] == "216.419"
    assert run["concept_flight_runs"] == 0 and run["concept_disp_runs"] == 0
    assert run["concept_evaluations_total"] == 2


def test_no_warning_and_no_accumulating_pages(run):
    assert run["warnings"] == [], run["warnings"]
    assert run["page_instances"] == [1, 1, 1]


if __name__ == "__main__":
    print("RESULT " + json.dumps(_drive(), default=str), flush=True)
