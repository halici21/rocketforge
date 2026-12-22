import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * Actuators - a DC servo and a hybrid stepper motor drive one fin panel
 * against the hinge load that Control Surfaces computed (AER-10).
 *
 * Nothing is computed until Compute is pressed. Every number comes from the
 * Actuators controller; the page only draws stored frames.
 *
 * Motion (scene graph, no Canvas):
 *  - each panel turns about its hinge pin to the angle of the frame shown,
 *    with the command drawn as a dashed line;
 *  - the stepper's rotor turns with its teeth, and the load-angle bar shows
 *    how far the rotor trails its command: past 90° el. the torque falls,
 *    past 180° el. the rotor drops a whole electrical cycle (four steps).
 *
 * Colour: gold the servo, green the stepper, grey the command.
 */
Item {
    id: page

    signal workspaceRequested(int index)
    property int section: 0

    component Note: Text {
        Layout.fillWidth: true
        visible: text !== ""
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }

    component QuantityRows: Repeater {
        delegate: Item {
            id: qrow
            required property string key
            required property string label
            required property string rowValue
            required property string unit
            required property string note
            objectName: "actRow_" + key
            Layout.fillWidth: true
            implicitHeight: 24
            HoverHandler { id: qHover }
            RFTooltip { visible: qHover.hovered && qrow.note !== ""; text: qrow.note }
            Text {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 170
                text: Notation.rich(qrow.label)
                textFormat: Notation.textFormat(qrow.label)
                color: Theme.textSecondary
                font.family: Typography.sans
                font.pixelSize: Typography.meta
                elide: Text.ElideRight
            }
            Text {
                objectName: "actValue_" + qrow.key
                anchors.right: parent.right
                anchors.rightMargin: 56
                anchors.verticalCenter: parent.verticalCenter
                text: qrow.rowValue
                color: qrow.rowValue === "Unresolved" ? Theme.warning : Theme.text
                font.family: Typography.mono
                font.pixelSize: Typography.meta
            }
            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: 50
                text: qrow.unit
                color: Theme.textMuted
                font.family: Typography.sans
                font.pixelSize: Typography.meta
                elide: Text.ElideRight
            }
        }
    }

    component Input: RFNumberField {
        required property string key
        objectName: "act_" + key
        width: 138
        text: Actuators.inputValues[key] || ""
        onEdited: Actuators.setInput(key, text)
    }

    // One panel seen edge-on, turning about its hinge pin; the command is dashed.
    component PanelView: Item {
        id: pv
        property real angle: 0          // degrees, drawn trailing edge down
        property real command: 0        // degrees
        property color tone: Theme.accent
        readonly property real chord: Math.min(width * 0.62, 240)
        readonly property real hingeShare: 0.35
        readonly property real pinX: width / 2
        readonly property real pinY: height / 2
        Rectangle {
            objectName: "actPanelBar"
            x: pv.pinX - pv.hingeShare * pv.chord
            y: pv.pinY - height / 2
            width: pv.chord
            height: 8
            radius: 4
            color: Qt.rgba(pv.tone.r, pv.tone.g, pv.tone.b, 0.85)
            transform: Rotation {
                origin.x: pv.hingeShare * pv.chord
                origin.y: 4
                angle: pv.angle
            }
        }
        Item {   // the command: a dashed line through the pin, longer than the panel
            readonly property real len: pv.chord * 1.25
            x: pv.pinX - pv.hingeShare * pv.chord
            y: pv.pinY - 1
            width: len
            height: 2
            transform: Rotation { origin.x: pv.hingeShare * pv.chord; origin.y: 1; angle: pv.command }
            Row {
                spacing: 4
                Repeater {
                    model: Math.max(0, Math.floor(parent.parent.len / 10))
                    Rectangle { width: 6; height: 2; color: Theme.textSecondary }
                }
            }
        }
        Rectangle {   // the hinge pin
            x: pv.pinX - 5; y: pv.pinY - 5
            width: 10; height: 10; radius: 5
            color: Theme.surface
            border.width: 2
            border.color: Theme.text
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "Actuators"
            subtitle: "What a DC servo and a stepper motor do with one fin panel against its hinge load"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "DC servo · hybrid stepper · one panel"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "actStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: Actuators.statusLabel
                        tone: Actuators.statusTone
                    }
                }
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !Actuators.hasVehicle || !Actuators.hasUpstream
            tag: "AER-10"
            title: !Actuators.hasVehicle ? "No vehicle yet" : "No hinge load yet"
            body: !Actuators.hasVehicle
                  ? "This page drives a control panel of the vehicle on Vehicle Stability. Choose or edit a vehicle there first."
                  : "The motors work against the hinge load of one panel. Compute it on Control Surfaces first; "
                    + "an edit of the panel or the flight condition there needs a new Compute."
        }
        RFButton {
            visible: !Actuators.hasVehicle || !Actuators.hasUpstream
            text: !Actuators.hasVehicle ? "Open Vehicle Stability" : "Open Control Surfaces"
            onClicked: page.workspaceRequested(Navigation.indexOfKey(
                           !Actuators.hasVehicle ? "vehiclestability" : "controlsurface"))
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: Actuators.hasVehicle && Actuators.hasUpstream
            spacing: Metrics.spacing.m

            Flickable {
                id: leftScroll
                objectName: "actScroll"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: leftColumn.height
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: RFScrollBar {}

                ColumnLayout {
                    id: leftColumn
                    width: leftScroll.width - Metrics.spacing.m
                    spacing: Metrics.spacing.m

                    // ---- stated motors ---------------------------------------
                    RFPanel {
                        Layout.fillWidth: true
                        title: "Stated motors"
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.m
                            Input { key: "step_deg"; label: "Commanded step"; unit: "°"; step: 1; decimals: 1 }
                            Note {
                                Layout.alignment: Qt.AlignBottom
                                text: Actuators.message !== "" ? Actuators.message
                                      : "Example motors are illustrative, not products. A motor with an empty field is "
                                        + "left out; the servo's current limit may stay empty."
                            }
                            RFButton {
                                objectName: "actCompute"
                                Layout.alignment: Qt.AlignBottom
                                text: "Compute"
                                variant: "primary"
                                enabled: Actuators.canCompute
                                onClicked: Actuators.compute()
                            }
                        }
                        RFSectionLabel {
                            Layout.topMargin: Metrics.spacing.s
                            text: "DC servo, at its output shaft" + (Actuators.servoStated ? "" : " · not stated")
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.m
                            Input { key: "servo_v"; label: "Supply  V"; unit: "V"; step: 0.5; decimals: 1 }
                            Input { key: "servo_stall"; label: "Stall torque  T_s"; unit: "N·m"; step: 0.1; decimals: 3 }
                            Input { key: "servo_t60"; label: "No-load speed"; unit: "s/60°"; step: 0.01; decimals: 3 }
                            Input { key: "servo_eff"; label: "Efficiency  η"; step: 0.05; decimals: 2 }
                            Input { key: "servo_inertia"; label: "Rotor + gears at output"; unit: "kg·m²"; step: 0.0005; decimals: 5 }
                            Input { key: "servo_kp"; label: "Position gain  K_p"; unit: "1/rad"; step: 1; decimals: 2 }
                            Input { key: "servo_kd"; label: "Rate gain  K_d"; unit: "s"; step: 0.005; decimals: 3 }
                            Input { key: "servo_deadband_deg"; label: "Deadband"; unit: "°"; step: 0.1; decimals: 2 }
                            Input { key: "servo_ilim"; label: "Current limit"; unit: "A"; step: 0.5; decimals: 2 }
                        }
                        RFSectionLabel {
                            Layout.topMargin: Metrics.spacing.s
                            text: "Hybrid stepper with a chopper drive and a gearbox" + (Actuators.stepperStated ? "" : " · not stated")
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.m
                            Input { key: "st_steps"; label: "Full steps per turn"; step: 4; decimals: 0 }
                            Input { key: "st_micro"; label: "Microsteps  μ"; step: 1; decimals: 0 }
                            Input { key: "st_hold"; label: "Holding torque  T_H"; unit: "N·m"; step: 0.01; decimals: 3 }
                            Input { key: "st_current"; label: "Drive current  I"; unit: "A"; step: 0.1; decimals: 2 }
                            Input { key: "st_r"; label: "Phase resistance  R"; unit: "Ω"; step: 0.1; decimals: 2 }
                            Input { key: "st_l_mh"; label: "Phase inductance  L"; unit: "mH"; step: 0.1; decimals: 2 }
                            Input { key: "st_v"; label: "Supply  V"; unit: "V"; step: 1; decimals: 1 }
                            Input { key: "st_inertia_gcm2"; label: "Rotor inertia"; unit: "g·cm²"; step: 1; decimals: 1 }
                            Input { key: "st_gear"; label: "Gear ratio  N"; step: 1; decimals: 2 }
                            Input { key: "st_eff"; label: "Gear efficiency  η"; step: 0.05; decimals: 2 }
                            Input { key: "st_damping"; label: "Damping"; unit: "N·m·s/rad"; step: 0.0001; decimals: 5 }
                            Input { key: "st_rate"; label: "Step rate"; unit: "steps/s"; step: 100; decimals: 0 }
                            Input { key: "st_accel"; label: "Step acceleration"; unit: "steps/s²"; step: 1000; decimals: 0 }
                        }
                    }

                    RFEmptyState {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 220
                        visible: !Actuators.hasAnalysis
                        title: Actuators.hasResult ? "Refused" : "Not computed yet"
                        body: Actuators.hasResult
                              ? "The inputs are outside the model. The advisories on the right say why."
                              : "Press Compute. Each motor then takes the commanded step against the hinge load, "
                                + "and the page shows how fast it arrives and where it stops."
                    }

                    // ---- the two motors at work ---------------------------
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 330
                        visible: Actuators.hasAnalysis
                        title: "One panel, driven two ways · dashed: the command"
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: Metrics.spacing.m

                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                visible: Actuators.hasServo
                                spacing: Metrics.spacing.xs
                                RFSectionLabel { text: "DC servo" }
                                PanelView {
                                    objectName: "actServoView"
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    angle: Actuators.frameServoDeg
                                    command: Actuators.commandDeg
                                    tone: Theme.accent
                                }
                                Text {
                                    objectName: "actServoLabel"
                                    Layout.fillWidth: true
                                    text: "δ " + Actuators.frameServoDeg.toFixed(2) + "° · current "
                                          + Actuators.frameServoCurrent.toFixed(2) + " A"
                                    color: Theme.textSecondary
                                    font.family: Typography.mono
                                    font.pixelSize: Typography.meta
                                    elide: Text.ElideRight
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                visible: Actuators.hasStepper
                                spacing: Metrics.spacing.xs
                                RFSectionLabel { text: "Stepper" }
                                Item {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    PanelView {
                                        objectName: "actStepperView"
                                        anchors.left: parent.left
                                        anchors.top: parent.top
                                        anchors.bottom: parent.bottom
                                        width: parent.width - rotor.width - Metrics.spacing.m
                                        angle: Actuators.frameStepperDeg
                                        command: Actuators.frameStepperCommandDeg
                                        tone: Theme.success
                                    }
                                    // the rotor at the motor, N_r teeth, turning N times the panel
                                    Item {
                                        id: rotor
                                        objectName: "actRotor"
                                        anchors.right: parent.right
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: Math.min(110, parent.height - 10)
                                        height: width
                                        Rectangle {
                                            anchors.fill: parent
                                            radius: width / 2
                                            color: Theme.surfaceSunken
                                            border.width: 1.5
                                            border.color: Theme.textMuted
                                        }
                                        Item {
                                            anchors.fill: parent
                                            rotation: Actuators.frameRotorDeg
                                            Repeater {
                                                model: Actuators.rotorTeeth
                                                Rectangle {
                                                    required property int index
                                                    x: rotor.width / 2 - 1
                                                    y: 2
                                                    width: 2
                                                    height: 7
                                                    color: index === 0 ? Theme.success : Theme.textMuted
                                                    transform: Rotation {
                                                        origin.x: 1
                                                        origin.y: rotor.height / 2 - 2
                                                        angle: 360 * index / Math.max(1, Actuators.rotorTeeth)
                                                    }
                                                }
                                            }
                                        }
                                        Text {
                                            anchors.top: parent.bottom
                                            anchors.horizontalCenter: parent.horizontalCenter
                                            anchors.topMargin: 2
                                            text: "rotor " + Actuators.frameRotorDeg.toFixed(1) + "°"
                                            color: Theme.textMuted
                                            font.family: Typography.mono
                                            font.pixelSize: Typography.meta
                                        }
                                    }
                                }
                                // load angle: how far the rotor trails its command, electrical degrees
                                Item {
                                    id: gauge
                                    objectName: "actLoadAngle"
                                    Layout.fillWidth: true
                                    implicitHeight: 34
                                    readonly property real span: 360
                                    function toX(deg) {
                                        var d = Math.max(-180, Math.min(180, deg))
                                        return (d + 180) / span * width
                                    }
                                    Rectangle {
                                        y: 6; width: parent.width; height: 8; radius: 4
                                        color: Theme.surfaceSunken
                                    }
                                    Rectangle {   // the stable half of the torque-angle curve
                                        x: gauge.toX(-90); y: 6
                                        width: gauge.toX(90) - gauge.toX(-90); height: 8
                                        color: Qt.rgba(Theme.success.r, Theme.success.g, Theme.success.b, 0.35)
                                    }
                                    Rectangle {
                                        x: gauge.toX(Actuators.frameLoadAngleDeg) - 2
                                        y: 2; width: 4; height: 16; radius: 2
                                        color: Math.abs(Actuators.frameLoadAngleDeg) > 90 ? Theme.warning : Theme.text
                                    }
                                    Text {
                                        y: 20
                                        width: parent.width
                                        text: "load angle " + Actuators.frameLoadAngleDeg.toFixed(1)
                                              + "° el. · green: torque rises with lag · past 180° a step is lost"
                                        color: Theme.textMuted
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                        elide: Text.ElideRight
                                    }
                                }
                                Text {
                                    objectName: "actStepperLabel"
                                    Layout.fillWidth: true
                                    text: "δ " + Actuators.frameStepperDeg.toFixed(2) + "° · command "
                                          + Actuators.frameStepperCommandDeg.toFixed(2) + "°"
                                    color: Theme.textSecondary
                                    font.family: Typography.mono
                                    font.pixelSize: Typography.meta
                                    elide: Text.ElideRight
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.s
                            RFButton {
                                objectName: "actPlay"
                                text: player.running ? "Pause" : "Play step"
                                onClicked: {
                                    if (player.running) { player.stop(); return }
                                    if (Actuators.frameIndex >= Actuators.frameCount - 1)
                                        page.playhead = 0
                                    player.from = page.playhead
                                    player.duration = 5000 * (1 - page.playhead
                                                              / Math.max(1, Actuators.frameCount - 1))
                                    player.start()
                                }
                            }
                            Slider {
                                Layout.fillWidth: true
                                from: 0
                                to: Math.max(0, Actuators.frameCount - 1)
                                stepSize: 1
                                value: Actuators.frameIndex
                                onMoved: { player.stop(); page.playhead = value }
                            }
                            Text {
                                objectName: "actFrameLabel"
                                text: Actuators.frameLabel + " · slowed for the eye"
                                color: Theme.textSecondary
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                            }
                        }
                    }

                    // ---- charts ----------------------------------------------
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 320
                        visible: Actuators.hasAnalysis
                        spacing: Metrics.spacing.m
                        RFPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 100
                            title: "Panel angle · gold servo, green stepper, grey its microstep command"
                            RFLineChart {
                                objectName: "actResponseChart"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                logScale: false
                                fillUnder: false
                                minLineWidth: 1.2
                                xLabel: "Time  t  [ms]"
                                yLabel: "δ [°]"
                                series: [{ points: Actuators.stepperCommand, color: Theme.textMuted, dashed: true, label: "stepper command" },
                                         { points: Actuators.servoResponse, color: Theme.accent, label: "servo" },
                                         { points: Actuators.stepperResponse, color: Theme.success, label: "stepper" }]
                                guides: [{ value: Actuators.commandDeg, axis: "y", label: "command" }]
                            }
                        }
                        RFPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 100
                            title: "Torque against speed at the panel · gold servo line, green stepper pull-out"
                            RFLineChart {
                                objectName: "actTorqueChart"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                logScale: false
                                fillUnder: false
                                minLineWidth: 1.2
                                xLabel: "Panel speed  [°/s]"
                                yLabel: "Torque [N·m]"
                                yMin: 0
                                series: [{ points: Actuators.servoTorqueCurve, color: Theme.accent, label: "servo at full duty" },
                                         { points: Actuators.stepperTorqueCurve, color: Theme.success, label: "stepper pull-out" }]
                                guides: [{ value: Actuators.designHingeMoment, axis: "y", label: "design |H|" }]
                            }
                        }
                    }

                    // ---- what AER-4 and AER-5 read ------------------------------
                    RFPanel {
                        Layout.fillWidth: true
                        visible: Actuators.hasAnalysis
                        title: "The three numbers Control Surfaces and Pitch Control read"
                        RowLayout {
                            objectName: "actCompare"
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.l
                            Repeater {
                                model: ["", "Stated there", "DC servo", "Stepper"]
                                Text {
                                    required property string modelData
                                    Layout.preferredWidth: 110
                                    text: modelData
                                    color: Theme.textMuted
                                    font.family: Typography.sans
                                    font.pixelSize: Typography.meta
                                }
                            }
                            Item { Layout.fillWidth: true }
                        }
                        Repeater {
                            model: Actuators.compareModel
                            delegate: RowLayout {
                                id: crow
                                required property string key
                                required property string label
                                required property string unit
                                required property string stated
                                required property string servo
                                required property string stepper
                                objectName: "actCompare_" + key
                                Layout.fillWidth: true
                                spacing: Metrics.spacing.l
                                Text { Layout.preferredWidth: 110; text: crow.label; color: Theme.textSecondary; font.family: Typography.sans; font.pixelSize: Typography.meta }
                                Text { Layout.preferredWidth: 110; text: crow.stated; color: Theme.text; font.family: Typography.mono; font.pixelSize: Typography.meta }
                                Text { Layout.preferredWidth: 110; text: crow.servo; color: Theme.accent; font.family: Typography.mono; font.pixelSize: Typography.meta }
                                Text { Layout.preferredWidth: 110; text: crow.stepper; color: Theme.success; font.family: Typography.mono; font.pixelSize: Typography.meta }
                                Text { Layout.fillWidth: true; text: crow.unit; color: Theme.textMuted; font.family: Typography.sans; font.pixelSize: Typography.meta }
                            }
                        }
                        Note {
                            text: "Torque: the largest the motor gives at the panel. Rate: its speed at the design hinge moment. "
                                  + "Bandwidth: the servo's −3 dB loop frequency; for the stepper 0.35 / rise time, "
                                  + "the first-order lag with the same rise. Handing them over makes Control Surfaces "
                                  + "stale until it is computed again; this page stays as it is."
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.s
                            RFButton {
                                objectName: "actApplyServo"
                                text: "State the servo on Control Surfaces"
                                enabled: Actuators.hasServo && !Actuators.resultStale
                                onClicked: Actuators.applyServo()
                            }
                            RFButton {
                                objectName: "actApplyStepper"
                                text: "State the stepper on Control Surfaces"
                                enabled: Actuators.hasStepper && !Actuators.resultStale
                                onClicked: Actuators.applyStepper()
                            }
                            Item { Layout.fillWidth: true }
                        }
                    }
                }
            }

            // ---- teaching layer -----------------------------------------
            RFPanel {
                Layout.preferredWidth: 470
                Layout.fillHeight: true
                title: "Teaching layer"

                RFSegmentedControl {
                    Layout.fillWidth: true
                    model: ["Results", "Equations", "Assumptions"]
                    currentIndex: page.section
                    onSelected: function (index) { page.section = index }
                }
                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: page.section

                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: res.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: res
                            width: parent.width - Metrics.spacing.m
                            spacing: 2
                            RFSectionLabel { text: "Advisories"; visible: Actuators.diagnosticModel.count > 0 }
                            Repeater {
                                model: Actuators.diagnosticModel
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "actDiagnostic"
                                    text: message
                                    color: tone === "warning" || tone === "error" ? Theme.warning : Theme.textMuted
                                }
                            }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Hinge load, one panel"; visible: Actuators.hasAnalysis }
                            QuantityRows { model: Actuators.loadModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "DC servo"; visible: Actuators.hasServo }
                            QuantityRows { model: Actuators.servoModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Stepper"; visible: Actuators.hasStepper }
                            QuantityRows { model: Actuators.stepperModel }
                        }
                    }

                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: eqs.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: eqs
                            width: parent.width - Metrics.spacing.m
                            spacing: Metrics.spacing.s
                            Repeater {
                                model: Actuators.equationModel
                                delegate: ColumnLayout {
                                    id: eq
                                    required property string title
                                    required property string equation
                                    required property string source
                                    required property string substituted
                                    Layout.fillWidth: true
                                    spacing: Metrics.spacing.xs
                                    RFSectionLabel { text: eq.title }
                                    RFEquationBlock {
                                        Layout.fillWidth: true
                                        equation: eq.equation
                                        caption: eq.source
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: Notation.rich(eq.substituted)
                                        textFormat: Notation.textFormat(eq.substituted)
                                        color: Theme.textSecondary
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.meta
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }
                        }
                    }

                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: asm.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: asm
                            width: parent.width - Metrics.spacing.m
                            spacing: Metrics.spacing.s
                            RFSectionLabel { text: "What the actuator model assumes" }
                            Repeater {
                                model: Actuators.assumptionModel
                                delegate: ColumnLayout {
                                    id: arow
                                    required property string text
                                    required property string consequence
                                    Layout.fillWidth: true
                                    spacing: 0
                                    Text {
                                        Layout.fillWidth: true
                                        text: "· " + arow.text
                                        color: Theme.text
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                        wrapMode: Text.WordWrap
                                    }
                                    Note { Layout.leftMargin: Metrics.spacing.m; text: arow.consequence }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- the step player: moves a stored frame index, computes nothing ----
    property real playhead: 0
    onPlayheadChanged: Actuators.setFrame(Math.round(playhead))
    NumberAnimation {
        id: player
        target: page
        property: "playhead"
        to: Math.max(0, Actuators.frameCount - 1)
        easing.type: Easing.Linear
    }
    Connections {
        target: Actuators
        function onResultChanged() {
            if (!player.running) page.playhead = Actuators.frameIndex
        }
        // a frame chosen elsewhere (the slider, a test) is where the next play starts
        function onFrameChanged() {
            if (!player.running) page.playhead = Actuators.frameIndex
        }
    }
}
