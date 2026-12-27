"""RocketForge - application bootstrap.

This module is deliberately thin. It starts Qt, publishes the objects QML
cannot construct for itself, and loads the interface from ``ui/``.

Ten singletons reach QML:

* ``App`` -- product name, version, stage, platform colour scheme;
* ``Isentropic``, ``MassFlow``, ``NormalShock``, ``PrandtlMeyer``,
  ``ObliqueShock``, ``Fanno``, ``Rayleigh``, ``Nozzle`` -- the analysis
  controllers, which adapt the verified physics in
  ``rocketforge.physics.compressible`` into display-ready state;
* ``Thermochemistry`` -- the chamber-equilibrium workspace, which adapts a
  thermochemistry **provider**'s results into display-ready state.

``Thermochemistry`` is constructed like the others, but constructing it costs
nothing: its provider gateway defers every provider import to first use, so a
launch that never opens that workspace never loads NASA CEA and never reads a
thermodynamic database.

No engineering equation lives here or in QML. Every analysis page shows
computed results or, for the Equation Library, reference relations as text;
``ui/data/MockData.qml`` holds only that text. Engine Design shows the recorded
engine concept, and a sketch that has no values.
"""

from __future__ import annotations

import functools
import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
from PySide6.QtQuickControls2 import QQuickStyle

from rocketforge.application.analysis.isentropic_controller import IsentropicController
from rocketforge.application.analysis.mass_flow_controller import MassFlowController
from rocketforge.application.analysis.normal_shock_controller import NormalShockController
from rocketforge.application.analysis.oblique_shock_controller import ObliqueShockController
from rocketforge.application.analysis.fanno_controller import FannoController
from rocketforge.application.analysis.prandtl_meyer_controller import PrandtlMeyerController
from rocketforge.application.analysis.nozzle_controller import NozzleController
from rocketforge.application.analysis.rayleigh_controller import RayleighController
from rocketforge.application.analysis.vehicle_hardware_controller import (
    VehicleHardwareController,
)
from rocketforge.application.analysis.vehicle_stability_controller import (
    VehicleStabilityController,
)
from rocketforge.application.analysis.fin_design_controller import FinDesignController
from rocketforge.application.analysis.vehicle_sizing_controller import VehicleSizingController
from rocketforge.application.analysis.control_surface_controller import (
    ControlSurfaceController,
)
from rocketforge.application.analysis.pid_design_controller import PidDesignController
from rocketforge.application.analysis.pitch_control_controller import (
    PitchControlController,
)
from rocketforge.application.analysis.actuator_controller import ActuatorController
from rocketforge.application.analysis.controlled_flight_controller import (
    ControlledFlightController,
)
from rocketforge.application.analysis.three_axis_controller import ThreeAxisController
from rocketforge.application.analysis.dispersion_controller import FlightDispersionController
from rocketforge.application.analysis.flight_controller import FlightController
from rocketforge.application.analysis.performance_controller import (
    RocketPerformanceController,
)
from rocketforge.application.analysis.engine_requirement_controller import (
    EngineRequirementController,
)
from rocketforge.application.analysis.propellant_trade_controller import (
    PropellantTradeController,
)
from rocketforge.application.analysis.chamber_sizing_controller import (
    ChamberSizingController,
)
from rocketforge.application.analysis.chamber_geometry_controller import (
    ChamberGeometryController,
)
from rocketforge.application.analysis.injector_controller import (
    InjectorController,
)
from rocketforge.application.analysis.propellant_inventory_controller import (
    PropellantInventoryController,
)
from rocketforge.application.analysis.propellant_tanks_controller import (
    PropellantTanksController,
)
from rocketforge.application.analysis.propellant_management_controller import (
    PropellantManagementController,
)
from rocketforge.application.analysis.tank_pressurization_controller import (
    TankPressurizationController,
)
from rocketforge.application.analysis.tank_hardware_controller import (
    TankHardwareController,
)
from rocketforge.application.analysis.feed_network_controller import (
    FeedNetworkController,
)
from rocketforge.application.analysis.engine_animation_controller import (
    EngineAnimationController,
)
from rocketforge.application.analysis.engine_concept_controller import (
    EngineConceptController,
)
from rocketforge.application.analysis.engine_hardware_controller import (
    EngineHardwareController,
)
from rocketforge.application.analysis.fluid_property_controller import (
    FluidPropertyController,
)
from rocketforge.application.analysis.line_controller import LineController
from rocketforge.application.analysis.propulsion_evidence_controller import (
    PropulsionEvidenceController,
)
from rocketforge.application.analysis.reference_case_controller import (
    ReferenceCaseController,
)
from rocketforge.application.analysis.reference_engine_controller import (
    ReferenceEngineController,
)
from rocketforge.application.analysis.trade_study_controller import (
    TradeStudyController,
)
from rocketforge.application.analysis.thermochemistry_controller import (
    ThermochemistryController,
)
from rocketforge.application.visualization.session import AnalysisSession
from rocketforge.application.visualization.viewport_support import (
    Viewport3DSupport,
    register_viewport_types,
)
from rocketforge.application import build_identity

# The product name is provisional; it is referenced from QML through the App
# singleton so that renaming it is a one-line change.
APP_NAME = "RocketForge"
APP_VERSION = "0.1.0"
APP_STAGE = "UI preview"
ORG_NAME = "RocketForge"
QML_URI = "RocketForge"

def resource_root() -> Path:
    """The directory the interface and its assets are read from.

    Running from source, that is simply the folder holding this file. A frozen
    build unpacks its data somewhere else entirely and sets ``sys._MEIPASS`` to
    say where, so the two cases are asked separately rather than assuming the
    source layout survives packaging. Neither branch consults the working
    directory: the executable has to work when launched from a shortcut, from
    another drive, or from a path with a space in it.
    """
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled)
    return Path(__file__).resolve().parent


UI_DIR = resource_root() / "ui"
# The product mark, resolved the same way as ui/ so the window, the task
# switcher and the taskbar all get it in both a source run and a frozen
# one (packaging/RocketForge.spec carries it into the bundle's datas).
BRAND_ICON = resource_root() / "assets" / "branding" / "rocketforge.ico"

#: Diagnostic: write this process's build identity as JSON and exit.
BUILD_INFO_FLAG = "--build-info"


@functools.lru_cache(maxsize=1)
def current_build() -> build_identity.BuildIdentity:
    """Which RocketForge this process is, established once.

    A packaged build reads the manifest beside its executable and never looks
    for a repository; a source run asks git. See
    rocketforge/application/build_identity.py and
    docs/engineering/release/BUILD_AND_LAUNCH.md.
    """
    frozen = bool(getattr(sys, "frozen", False))
    return build_identity.identity_for_process(
        product=APP_NAME, version=APP_VERSION, frozen=frozen,
        executable_dir=Path(sys.executable).resolve().parent,
        source_root=Path(__file__).resolve().parent)


class AppEnvironment(QObject):
    """Application-level facts exposed to QML as the ``App`` singleton."""

    systemDarkChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._following_system = True
        self._system_dark = self._read_system_dark()

        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._on_system_scheme_changed)

    # ---- product identity ------------------------------------------------

    @Property(str, constant=True)
    def name(self) -> str:
        return APP_NAME

    @Property(str, constant=True)
    def version(self) -> str:
        return APP_VERSION

    @Property(str, constant=True)
    def stage(self) -> str:
        return APP_STAGE

    # ---- build identity: which RocketForge this is ------------------------

    @Property(str, constant=True)
    def buildId(self) -> str:
        return current_build().build_id

    @Property(str, constant=True)
    def buildChannel(self) -> str:
        return current_build().channel

    @Property(str, constant=True)
    def buildMode(self) -> str:
        return current_build().mode

    @Property(str, constant=True)
    def buildCommit(self) -> str:
        return current_build().commit

    @Property(str, constant=True)
    def buildTimestamp(self) -> str:
        return current_build().build_timestamp_utc

    @Property(str, constant=True)
    def runtimeVersions(self) -> str:
        build = current_build()
        return f"Qt {build.qt} · PySide6 {build.pyside6} · Python {build.python}"

    @Property(str, constant=True)
    def buildSummary(self) -> str:
        return current_build().summary()

    @Property(str, constant=True)
    def windowTitle(self) -> str:
        return current_build().window_title(APP_NAME)

    @Slot()
    def copyBuildInfo(self) -> None:
        """Put the build summary on the clipboard, for a bug report."""
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(current_build().summary())

    # ---- platform colour scheme -----------------------------------------

    @Property(bool, notify=systemDarkChanged)
    def systemDark(self) -> bool:
        return self._system_dark

    @Slot(str)
    def applyColorScheme(self, mode: str) -> None:
        """Keep the native window frame in step with the in-app theme.

        Qt paints the title bar from the style hint, so setting it here is what
        stops a light frame from sitting on top of a dark workspace.
        """
        hints = QGuiApplication.styleHints()
        if not hasattr(hints, "setColorScheme"):
            return
        try:
            if mode == "dark":
                scheme = Qt.ColorScheme.Dark
            elif mode == "light":
                scheme = Qt.ColorScheme.Light
            else:
                scheme = Qt.ColorScheme.Unknown
            self._following_system = mode == "system"
            hints.setColorScheme(scheme)
            if self._following_system:
                self._set_system_dark(hints.colorScheme() == Qt.ColorScheme.Dark)
        except (AttributeError, TypeError):
            pass

    def _on_system_scheme_changed(self, *_args) -> None:
        if self._following_system:
            self._set_system_dark(self._read_system_dark())

    def _set_system_dark(self, value: bool) -> None:
        if value != self._system_dark:
            self._system_dark = value
            self.systemDarkChanged.emit()

    @staticmethod
    def _read_system_dark() -> bool:
        try:
            return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        except (AttributeError, TypeError):
            return True


def configure_application() -> None:
    """Global Qt settings that must be applied before the application exists."""
    # The design system styles every control itself, so pin the neutral style
    # rather than inheriting whatever QT_QUICK_CONTROLS_STYLE happens to be.
    QQuickStyle.setStyle("Basic")

    # Collect the QML heap in one pass rather than incrementally. The
    # incremental collector Qt 6.8 made the default freed objects that were
    # still in use under Qt 6.10.2: switching Nozzle Lab to Thermochemistry
    # crashed in Qt6Qml, and a long mixed session still showed the same
    # warning signature after the allocation that provoked the crash was
    # removed. Neither happens in one-pass mode, which is how Qt 6.7 and
    # earlier always collected; a full cycle here takes about 13 ms, 21 ms at
    # most. An explicit QV4_GC_TIMELIMIT in the environment still wins, so
    # the incremental collector can be tested on a newer Qt. Read by the QML
    # engine when it is created, so this must run first. See
    # docs/engineering/implementation/NOTATION_NAVIGATION_CRASH.md.
    os.environ.setdefault("QV4_GC_TIMELIMIT", "0")


def build_engine(parent: QObject | None = None) -> tuple[QQmlApplicationEngine, AppEnvironment]:
    """Create the QML engine with the application's import paths and singletons."""
    environment = AppEnvironment(parent)
    qmlRegisterSingletonInstance(AppEnvironment, QML_URI, 1, 0, "App", environment)

    # The analysis controllers are constructed here rather than in QML so that
    # the interface never owns a physics object, and so a headless test can
    # drive exactly the controllers the interface uses.
    isentropic = IsentropicController(parent)
    qmlRegisterSingletonInstance(IsentropicController, QML_URI, 1, 0, "Isentropic", isentropic)

    mass_flow = MassFlowController(parent)
    qmlRegisterSingletonInstance(MassFlowController, QML_URI, 1, 0, "MassFlow", mass_flow)

    normal_shock = NormalShockController(parent)
    qmlRegisterSingletonInstance(NormalShockController, QML_URI, 1, 0, "NormalShock", normal_shock)

    prandtl_meyer = PrandtlMeyerController(parent)
    qmlRegisterSingletonInstance(PrandtlMeyerController, QML_URI, 1, 0,
                                 "PrandtlMeyer", prandtl_meyer)

    oblique_shock = ObliqueShockController(parent)
    qmlRegisterSingletonInstance(ObliqueShockController, QML_URI, 1, 0,
                                 "ObliqueShock", oblique_shock)

    fanno = FannoController(parent)
    qmlRegisterSingletonInstance(FannoController, QML_URI, 1, 0, "Fanno", fanno)

    rayleigh = RayleighController(parent)
    qmlRegisterSingletonInstance(RayleighController, QML_URI, 1, 0, "Rayleigh", rayleigh)

    nozzle = NozzleController(parent)
    qmlRegisterSingletonInstance(NozzleController, QML_URI, 1, 0, "Nozzle", nozzle)

    # The chemistry workspace. Its provider is resolved lazily, so this line
    # does not import NASA CEA and a normal launch pays nothing for it.
    thermochemistry = ThermochemistryController(parent)
    qmlRegisterSingletonInstance(ThermochemistryController, QML_URI, 1, 0,
                                 "Thermochemistry", thermochemistry)

    # The performance workspace, wired to the chemistry workspace it starts
    # from. The dependency is one-way and explicit: performance reads a chamber
    # state, chemistry knows nothing about performance. Constructed here rather
    # than found through a lookup so the wiring is visible in one place, and so
    # a headless test can build the same pair.
    rocket_performance = RocketPerformanceController(thermochemistry, parent)
    qmlRegisterSingletonInstance(RocketPerformanceController, QML_URI, 1, 0,
                                 "RocketPerformance", rocket_performance)

    # The trade-study workspace, wired to the two workspaces a study's baseline
    # is snapshotted from. The dependencies run one way -- a study reads a
    # chamber case and a nozzle configuration, and neither of those knows a
    # study exists.
    trade_study = TradeStudyController(thermochemistry, rocket_performance,
                                       parent)
    qmlRegisterSingletonInstance(TradeStudyController, QML_URI, 1, 0,
                                 "TradeStudy", trade_study)

    # The fluid-property workspace. It depends on nothing else in the
    # application: a property inspection needs no chamber and no nozzle, which
    # is exactly what makes physics.fluids the fundamental layer it is.
    fluid_properties = FluidPropertyController(parent)
    qmlRegisterSingletonInstance(FluidPropertyController, QML_URI, 1, 0,
                                 "FluidProperties", fluid_properties)

    # The line workspace. It depends on the fluid-property gateway and on
    # nothing else in the application: a line needs a fluid state, not a
    # chamber and not a nozzle.
    line = LineController(parent)
    qmlRegisterSingletonInstance(LineController, QML_URI, 1, 0, "Line", line)

    # The Propulsion Database: the shipped evidence corpus, read-only. It
    # loads the evidence files once, here, and browsing solves nothing -- it
    # imports no provider, no physics and no comparison code. Only the explicit
    # CEA compatibility check (EV-3) loads the bridge, and it probes, never
    # solves; Open in Thermochemistry loads the case into the Thermochemistry
    # controller below and leaves Calculate to the user.
    propulsion_evidence = PropulsionEvidenceController(parent, thermochemistry=thermochemistry)
    qmlRegisterSingletonInstance(PropulsionEvidenceController, QML_URI, 1, 0,
                                 "PropulsionEvidence", propulsion_evidence)

    # The Reference Engines database (DB-3A): the shipped reference-engine
    # corpus, read-only. It loads and admits the corpus once, here; browsing,
    # filtering, inspecting and drawing a topology solve nothing and import no
    # provider, physics or comparison code. No record drives a design or a solver.
    reference_engines = ReferenceEngineController(parent)
    qmlRegisterSingletonInstance(ReferenceEngineController, QML_URI, 1, 0,
                                 "ReferenceEngines", reference_engines)

    # Reference Cases (DB-4C display): the four 1985 TDK ideal reference points.
    # The printed values need nothing; step A and step B are computed only on
    # the page's explicit Run, through the DB-4C runner, and kept until the next
    # Run. The provider's availability is read when the page first asks for it.
    reference_cases = ReferenceCaseController(parent)
    qmlRegisterSingletonInstance(ReferenceCaseController, QML_URI, 1, 0,
                                 "ReferenceCases", reference_cases)

    # The liquid-engine requirement (LIQ-2): design intent, not a calculation.
    # It references the LIQ-1 propellant catalogue by key and calls no
    # provider, physics or engineering function -- editing it solves nothing.
    engine_requirement = EngineRequirementController(parent)
    qmlRegisterSingletonInstance(EngineRequirementController, QML_URI, 1, 0,
                                 "EngineRequirement", engine_requirement)

    # The liquid propellant trade (LIQ-3). It reads the requirement above and
    # solves only from its explicit Run action, through the same thermochemistry
    # and performance services as the workspaces before it.
    propellant_trade = PropellantTradeController(engine_requirement, parent)
    qmlRegisterSingletonInstance(PropellantTradeController, QML_URI, 1, 0,
                                 "PropellantTrade", propellant_trade)

    # Thrust-chamber and nozzle sizing (LIQ-4). It reads the candidate selected
    # in the trade above and sizes only from its explicit Size action.
    chamber_sizing = ChamberSizingController(propellant_trade, parent)
    qmlRegisterSingletonInstance(ChamberSizingController, QML_URI, 1, 0,
                                 "ChamberSizing", chamber_sizing)

    # Combustion-chamber geometry (LIQ-5). It extends the accepted sizing's
    # throat upstream and computes only from its explicit Compute action.
    chamber_geometry = ChamberGeometryController(chamber_sizing, parent)
    qmlRegisterSingletonInstance(ChamberGeometryController, QML_URI, 1, 0,
                                 "ChamberGeometry", chamber_geometry)

    # Injector hydraulics and feed pressure budget (LIQ-6). It reads the
    # accepted sizing's flows and computes only from its explicit Compute action.
    injector = InjectorController(chamber_sizing, parent)
    qmlRegisterSingletonInstance(InjectorController, QML_URI, 1, 0,
                                 "Injector", injector)

    # Propellant inventory (SYS-1). It reads the accepted sizing's flows and the
    # trade's requirement burn time and computes only from its Compute action.
    propellant_inventory = PropellantInventoryController(chamber_sizing, propellant_trade,
                                                         parent)
    qmlRegisterSingletonInstance(PropellantInventoryController, QML_URI, 1, 0,
                                 "PropellantInventory", propellant_inventory)

    # Tank geometry and packaging (SYS-2). It reads the complete inventory and
    # computes only from its Compute action.
    propellant_tanks = PropellantTanksController(propellant_inventory, parent)
    qmlRegisterSingletonInstance(PropellantTanksController, QML_URI, 1, 0,
                                 "PropellantTanks", propellant_tanks)

    # Propellant management (SYS-3). It reads the inventory and the tanks and
    # computes only from its Compute action.
    propellant_management = PropellantManagementController(propellant_inventory, propellant_tanks, parent)
    qmlRegisterSingletonInstance(PropellantManagementController, QML_URI, 1, 0,
                                 "PropellantManagement", propellant_management)

    # Tank pressurization (SYS-4). It reads propellant management and, for a
    # required pressure from LIQ-6, the injector; computes only on Compute.
    tank_pressurization = TankPressurizationController(propellant_management, injector, parent)
    qmlRegisterSingletonInstance(TankPressurizationController, QML_URI, 1, 0,
                                 "TankPressurization", tank_pressurization)

    # Liquid feed network (SYS-5). It reads the tank pressurization and the
    # injector ledger and computes only from its Compute action.
    feed_network = FeedNetworkController(tank_pressurization, injector, parent)
    qmlRegisterSingletonInstance(FeedNetworkController, QML_URI, 1, 0,
                                 "FeedNetwork", feed_network)

    # Tank Hardware (HW-3). It draws the computed tanks, or an example, as solid
    # parts; it reads those results and changes none of them.
    tank_hardware = TankHardwareController(propellant_inventory, propellant_tanks, tank_pressurization, parent)
    qmlRegisterSingletonInstance(TankHardwareController, QML_URI, 1, 0,
                                 "TankHardware", tank_hardware)

    # Engine concept (LIQ-7). It reads the trade, sizing, geometry, injector
    # and, when consistent, the feed network, and records only from its
    # Record concept action; it adds no physics.
    engine_concept = EngineConceptController(propellant_trade, chamber_sizing, chamber_geometry,
                                             injector, feed_network, parent)
    qmlRegisterSingletonInstance(EngineConceptController, QML_URI, 1, 0,
                                 "EngineConcept", engine_concept)

    # Engine concept animations: the steps, the lesson cycles and the play state.
    # It reads the recorded concept and never records one.
    engine_animation = EngineAnimationController(engine_concept, parent)
    qmlRegisterSingletonInstance(EngineAnimationController, QML_URI, 1, 0,
                                 "EngineAnimation", engine_animation)

    # Engine Hardware (HW-1): the recorded concept, or a shipped example, as solid
    # parts with calculated sizes. It builds only while its page is open.
    engine_hardware = EngineHardwareController(engine_concept, parent)
    qmlRegisterSingletonInstance(EngineHardwareController, QML_URI, 1, 0,
                                 "EngineHardware", engine_hardware)

    # Vehicle Stability (AER-1/AER-2): Barrowman CP, CG over the burn and the
    # static margin of a stated vehicle. Closed-form algebra; it evaluates on
    # a user action only (an example, an edit, the Mach number).
    vehicle_stability = VehicleStabilityController(parent)
    qmlRegisterSingletonInstance(VehicleStabilityController, QML_URI, 1, 0,
                                 "VehicleStability", vehicle_stability)

    # Vehicle Hardware (HW-2): the vehicle in use, or a shipped example, as solid
    # parts with calculated walls. It builds only while its page is open.
    vehicle_hardware = VehicleHardwareController(vehicle_stability, engine_hardware, parent)
    qmlRegisterSingletonInstance(VehicleHardwareController, QML_URI, 1, 0,
                                 "VehicleHardware", vehicle_hardware)

    # Vehicle Sizing (AER-7): a rocket from its payload and apogee. It sizes
    # only on its Size action and hands the rocket to Vehicle Stability.
    vehicle_sizing = VehicleSizingController(vehicle_stability, parent)
    qmlRegisterSingletonInstance(VehicleSizingController, QML_URI, 1, 0, "VehicleSizing",
                                 vehicle_sizing)

    # Fin Sizing & Flutter (AER-3). It reads the vehicle Vehicle Stability
    # holds and computes only from its Compute action.
    fin_design = FinDesignController(vehicle_stability, parent)
    qmlRegisterSingletonInstance(FinDesignController, QML_URI, 1, 0, "FinDesign", fin_design)

    # Control Surfaces (AER-4): control power, trim, hinge moments, actuator
    # and TVC for the same vehicle; computes only from its Compute action.
    control_surface = ControlSurfaceController(vehicle_stability, parent)
    qmlRegisterSingletonInstance(ControlSurfaceController, QML_URI, 1, 0, "ControlSurface",
                                 control_surface)

    # Actuators (AER-10): a DC servo and a stepper motor against the hinge load
    # Control Surfaces computed; computes only from its Compute action.
    actuators = ActuatorController(vehicle_stability, control_surface, parent)
    qmlRegisterSingletonInstance(ActuatorController, QML_URI, 1, 0, "Actuators", actuators)

    # Pitch Control (AER-5): the linear pitch-plane model, PID and LQR with
    # the actuator Control Surfaces states; computes only from its Compute action.
    pitch_control = PitchControlController(vehicle_stability, control_surface, parent, actuators)
    qmlRegisterSingletonInstance(PitchControlController, QML_URI, 1, 0, "PitchControl",
                                 pitch_control)

    # PID Design (AER-12): the gains Pitch Control could state, from the loop's
    # distance to instability; computes only from its Design action.
    pid_design = PidDesignController(vehicle_stability, pitch_control, parent)
    qmlRegisterSingletonInstance(PidDesignController, QML_URI, 1, 0, "PidDesign", pid_design)

    # Flight Simulation (AER-6a): the 3-DOF pad-to-apogee flight of the same
    # vehicle; computes only from its Compute action.
    flight = FlightController(vehicle_stability, parent)
    qmlRegisterSingletonInstance(FlightController, QML_URI, 1, 0, "FlightSimulation", flight)
    # Controlled Flight (AER-8): the controllers of Pitch Control inside that
    # flight, beside the airframe alone; flies only from its Fly action.
    controlled_flight = ControlledFlightController(vehicle_stability, flight, control_surface,
                                                   pitch_control, parent, actuators)
    qmlRegisterSingletonInstance(ControlledFlightController, QML_URI, 1, 0, "ControlledFlight",
                                 controlled_flight)
    # Three-Axis Control (AER-9): the same controllers in pitch and yaw, and a
    # roll loop, in the 6-DOF flight; flies only from its Fly action.
    three_axis = ThreeAxisController(vehicle_stability, flight, control_surface, pitch_control,
                                     controlled_flight, parent)
    qmlRegisterSingletonInstance(ThreeAxisController, QML_URI, 1, 0, "ThreeAxisControl",
                                 three_axis)
    dispersion = FlightDispersionController(flight, parent)
    qmlRegisterSingletonInstance(FlightDispersionController, QML_URI, 1, 0, "FlightDispersion",
                                 dispersion)

    # Interactive views. Viewport3D says whether Qt Quick 3D is installed (the
    # optional requirements-3d.txt profile); the QML host adds the second
    # condition, a 3D-capable renderer, and without both the 2D engineering
    # view stays the view. AnalysisSession keeps the session's pinned plot
    # snapshots. Neither holds or solves physics.
    available_3d, reason_3d = register_viewport_types()
    viewport_3d = Viewport3DSupport(available_3d, reason_3d, parent)
    qmlRegisterSingletonInstance(Viewport3DSupport, QML_URI, 1, 0, "Viewport3D", viewport_3d)
    analysis_session = AnalysisSession(parent)
    qmlRegisterSingletonInstance(AnalysisSession, QML_URI, 1, 0, "AnalysisSession",
                                 analysis_session)

    # The application icon is global rather than per-window, so one call
    # covers the QML window, the Alt-Tab entry and the taskbar button. It
    # must happen after the QGuiApplication exists -- setWindowIcon is a
    # static on the instance, and calling it from configure_application()
    # (which by contract runs before the application is constructed)
    # aborts the process rather than failing softly. A missing file is not
    # an error: the interface still runs, just without a custom icon.
    if QGuiApplication.instance() is not None and BRAND_ICON.exists():
        QGuiApplication.setWindowIcon(QIcon(str(BRAND_ICON)))

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(UI_DIR))
    return engine, environment


def main() -> int:
    configure_application()

    app = QGuiApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    # The window title is the build-aware title (App.windowTitle). Qt appends the
    # display name to any title that does not already end with it, so the two
    # are the same string: "RocketForge", or "RocketForge [DEV 3f7836c]".
    app.setApplicationDisplayName(current_build().window_title(APP_NAME))
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(ORG_NAME)

    engine, _environment = build_engine(app)
    engine.quit.connect(app.quit)
    engine.load(QUrl.fromLocalFile(str(UI_DIR / "Main.qml")))

    if not engine.rootObjects():
        print(f"Failed to load {UI_DIR / 'Main.qml'}", file=sys.stderr)
        return 1

    return app.exec()


if __name__ == "__main__":
    # Non-interactive diagnostics, dispatched before the interface starts.
    # They exist so that claims about the *packaged* application are checkable
    # rather than assumed: that the bundled provider can load its native
    # library and find its thermodynamic database, and that the bundled
    # interface loads, navigates and shows the same numbers the source build
    # shows. None has a window that outlives it, a menu entry or any other
    # user-facing surface.
    from rocketforge.application.selftest import (
        SELFTEST_FLAG,
        run_thermochemistry_selftest,
    )
    from rocketforge.application.perfsmoke import (
        PERF_SMOKE_FLAG,
        run_performance_smoke,
    )
    from rocketforge.application.shellsmoke import (
        SHELL_SMOKE_FLAG,
        run_shell_smoke,
    )
    from rocketforge.application.studysmoke import (
        STUDY_SMOKE_FLAG,
        run_study_smoke,
    )
    from rocketforge.application.fluidsmoke import (
        COUPLING_SMOKE_FLAG,
        FLUID_SMOKE_FLAG,
        run_coupling_smoke,
        run_fluid_smoke,
    )
    from rocketforge.application.linesmoke import (
        LINE_SMOKE_FLAG,
        run_line_smoke,
    )
    from rocketforge.application.uismoke import UI_SMOKE_FLAG, run_ui_smoke
    from rocketforge.application.navsmoke import (
        NAVIGATION_SMOKE_FLAG,
        run_navigation_smoke,
    )
    from rocketforge.application.sciencedigest import (
        SCIENCE_DIGEST_FLAG,
        run_science_digest,
    )

    if BUILD_INFO_FLAG in sys.argv:
        # A packaged build has no console, so the answer goes to a file.
        position = sys.argv.index(BUILD_INFO_FLAG)
        target = Path(sys.argv[position + 1]) if len(sys.argv) > position + 1 \
            else Path.cwd() / "rocketforge_build_info.json"
        build = current_build()
        target.write_text(json.dumps({**build.to_dict(),
                                      "window_title": build.window_title(APP_NAME),
                                      "summary": build.summary()}, indent=2),
                          encoding="utf-8")
        sys.exit(0)
    if NAVIGATION_SMOKE_FLAG in sys.argv:
        position = sys.argv.index(NAVIGATION_SMOKE_FLAG)
        sys.exit(run_navigation_smoke(sys.argv[position + 1:],
                                      configure_application, build_engine, UI_DIR))
    if SCIENCE_DIGEST_FLAG in sys.argv:
        position = sys.argv.index(SCIENCE_DIGEST_FLAG)
        configure_application()
        sys.exit(run_science_digest(sys.argv[position + 1:],
                                    current_build().to_dict()))
    if SELFTEST_FLAG in sys.argv:
        sys.exit(run_thermochemistry_selftest())
    if UI_SMOKE_FLAG in sys.argv:
        position = sys.argv.index(UI_SMOKE_FLAG)
        sys.exit(run_ui_smoke(sys.argv[position + 1:],
                              configure_application, build_engine, UI_DIR))
    if PERF_SMOKE_FLAG in sys.argv:
        position = sys.argv.index(PERF_SMOKE_FLAG)
        sys.exit(run_performance_smoke(sys.argv[position + 1:],
                                       configure_application, build_engine, UI_DIR))
    if STUDY_SMOKE_FLAG in sys.argv:
        position = sys.argv.index(STUDY_SMOKE_FLAG)
        sys.exit(run_study_smoke(sys.argv[position + 1:],
                                 configure_application, build_engine, UI_DIR))
    if FLUID_SMOKE_FLAG in sys.argv:
        position = sys.argv.index(FLUID_SMOKE_FLAG)
        sys.exit(run_fluid_smoke(sys.argv[position + 1:],
                                 configure_application, build_engine, UI_DIR))
    if COUPLING_SMOKE_FLAG in sys.argv:
        position = sys.argv.index(COUPLING_SMOKE_FLAG)
        sys.exit(run_coupling_smoke(sys.argv[position + 1:],
                                    configure_application, build_engine, UI_DIR))
    if LINE_SMOKE_FLAG in sys.argv:
        position = sys.argv.index(LINE_SMOKE_FLAG)
        sys.exit(run_line_smoke(sys.argv[position + 1:],
                                configure_application, build_engine, UI_DIR))
    if SHELL_SMOKE_FLAG in sys.argv:
        position = sys.argv.index(SHELL_SMOKE_FLAG)
        sys.exit(run_shell_smoke(sys.argv[position + 1:],
                                 configure_application, build_engine, UI_DIR))

    sys.exit(main())
