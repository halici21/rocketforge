import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * Pitch Control - the linear pitch-plane model of the vehicle, a PID and an
 * LQR attitude loop with the stated actuator, and their step and gust
 * responses (AER-5).
 *
 * Nothing is computed until Compute is pressed. The vehicle is the one held
 * by Vehicle Stability and the control power and actuator are the ones
 * Control Surfaces last computed; changing either marks this result stale.
 * Every number comes from the PitchControl controller.
 *
 * Motion (scene graph, no timers in Canvas):
 *  - the side view plays a stored response: the vehicle rotates by θ(t)
 *    about its CG, the relative-wind arrow shows α(t), the control panel or
 *    nozzle deflects by δ(t), and arrows show the aerodynamic and control
 *    normal forces of that frame;
 *  - the pole map's markers are placed from the stored poles.
 * The hull Canvas repaints only on a new result, theme or size.
 */
Item {
    id: page

    signal workspaceRequested(int index)
    property int section: 0

    readonly property var view: PitchControl.drawing
    readonly property bool stepRun: PitchControl.stepRun
    readonly property real pxPerM: view.length === undefined ? 0
        : Math.min((sideView.width - 200) / view.length, (sideView.height - 60) / (2 * view.halfHeight))
    readonly property real cgX: sideView.width / 2
    readonly property real axisY: sideView.height / 2
    function px(x) { return page.cgX + (x - (page.view.xcg || 0)) * page.pxPerM }
    function deg(rad) { return rad * 180 / Math.PI }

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
            objectName: "pitchRow_" + key
            // a long value (a mode, a response summary) goes under its label
            readonly property bool wide: qrow.rowValue.length > 16
            Layout.fillWidth: true
            implicitHeight: wide ? 42 : 24
            HoverHandler { id: qHover }
            RFTooltip { visible: qHover.hovered && qrow.note !== ""; text: qrow.note }
            Text {
                anchors.left: parent.left
                y: qrow.wide ? 3 : (parent.height - height) / 2
                width: qrow.wide ? parent.width : parent.width * 0.5
                text: Notation.rich(qrow.label)
                textFormat: Notation.textFormat(qrow.label)
                color: Theme.textSecondary
                font.family: Typography.sans
                font.pixelSize: Typography.meta
                elide: Text.ElideRight
            }
            Text {
                objectName: "pitchValue_" + qrow.key
                anchors.right: parent.right
                anchors.rightMargin: 56
                y: qrow.wide ? parent.height - height - 3 : (parent.height - height) / 2
                width: qrow.wide ? parent.width - 56 : parent.width * 0.5 - 60
                horizontalAlignment: Text.AlignRight
                text: qrow.rowValue
                color: qrow.rowValue === "Unresolved" ? Theme.warning : Theme.text
                font.family: Typography.mono
                font.pixelSize: Typography.meta
                elide: Text.ElideLeft
            }
            Text {
                anchors.right: parent.right
                y: qrow.wide ? parent.height - height - 3 : (parent.height - height) / 2
                width: 50
                text: qrow.unit
                color: Theme.textMuted
                font.family: Typography.sans
                font.pixelSize: Typography.meta
            }
        }
    }

    component Input: RFNumberField {
        required property string key
        objectName: "pitch_" + key
        Layout.fillWidth: false
        Layout.preferredWidth: 112
        text: PitchControl.inputValues[key] || ""
        onEdited: PitchControl.setInput(key, text)
    }

    // A straight arrow from (x1, y1) to (x2, y2), drawn as a scene-graph shape.
    component Arrow: Shape {
        id: arrow
        property real x1: 0
        property real y1: 0
        property real x2: 0
        property real y2: 0
        property color color: Theme.accent
        readonly property real len: Math.hypot(x2 - x1, y2 - y1)
        readonly property real ux: len > 0 ? (x2 - x1) / len : 0
        readonly property real uy: len > 0 ? (y2 - y1) / len : 0
        visible: len > 3
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: arrow.color
            strokeWidth: 2
            fillColor: "transparent"
            startX: arrow.x1; startY: arrow.y1
            PathLine { x: arrow.x2; y: arrow.y2 }
        }
        ShapePath {
            strokeColor: arrow.color
            fillColor: arrow.color
            startX: arrow.x2; startY: arrow.y2
            PathLine { x: arrow.x2 - 9 * arrow.ux + 4.5 * arrow.uy; y: arrow.y2 - 9 * arrow.uy - 4.5 * arrow.ux }
            PathLine { x: arrow.x2 - 9 * arrow.ux - 4.5 * arrow.uy; y: arrow.y2 - 9 * arrow.uy + 4.5 * arrow.ux }
            PathLine { x: arrow.x2; y: arrow.y2 }
        }
    }

    // A dashed line through (cx, cy) at a screen angle (rad, nose to the left).
    component Ray: Shape {
        id: ray
        property real cx: 0
        property real cy: 0
        property real angle: 0
        property real length: 200
        property color color: Theme.axisLine
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: ray.color
            strokeWidth: 1.2
            strokeStyle: ShapePath.DashLine
            dashPattern: [5, 4]
            fillColor: "transparent"
            startX: ray.cx + ray.length * Math.cos(ray.angle)
            startY: ray.cy + ray.length * Math.sin(ray.angle)
            PathLine { x: ray.cx - ray.length * Math.cos(ray.angle); y: ray.cy - ray.length * Math.sin(ray.angle) }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "Pitch Control"
            subtitle: "How the airframe answers a disturbance, and how a PID or an LQR loop with the stated actuator holds the attitude"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "linear pitch plane · frozen q · rigid body"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "pitchStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: PitchControl.statusLabel
                        tone: PitchControl.statusTone
                    }
                }
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !PitchControl.hasVehicle || !PitchControl.hasControl
            tag: "AER-5"
            title: !PitchControl.hasVehicle ? "No vehicle yet" : "Control Surfaces first"
            body: PitchControl.upstreamMessage
        }
        RFButton {
            visible: !PitchControl.hasVehicle || !PitchControl.hasControl
            text: PitchControl.hasVehicle ? "Open Control Surfaces" : "Open Vehicle Stability"
            onClicked: page.workspaceRequested(Navigation.indexOfKey(
                PitchControl.hasVehicle ? "controlsurface" : "vehiclestability"))
        }

        // ---- stated inputs ---------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            visible: PitchControl.hasVehicle && PitchControl.hasControl
            spacing: Metrics.spacing.m
            RFSegmentedControl {
                objectName: "pitchEffector"
                Layout.preferredWidth: 220
                model: ["Fins", "Thrust vector"]
                currentIndex: PitchControl.effectorIndex
                onSelected: function (index) { PitchControl.setEffector(index) }
            }
            Input { key: "time"; label: "Burn instant  t"; unit: "s"; step: 0.1; decimals: 2 }
            Input { key: "step_deg"; label: "Attitude step  θ_c"; unit: "°"; step: 0.5; decimals: 1 }
            Input { key: "gust"; label: "Crosswind gust  w"; unit: "m/s"; step: 1; decimals: 1 }
            Input { key: "jet_damping"; label: "Thrust damping  C_da"; unit: "N·m·s"; step: 0.1; decimals: 3 }
            // what moves the panel: the three stated numbers, or a motor of Actuators
            RFSegmentedControl {
                objectName: "pitchMotor"
                Layout.preferredWidth: 320
                model: PitchControl.motorNames
                currentIndex: PitchControl.motorIndex
                onSelected: function (index) { PitchControl.setMotor(index) }
            }
            Item { Layout.fillWidth: true }
            RFButton {
                objectName: "pitchCompute"
                Layout.alignment: Qt.AlignBottom
                text: PitchControl.busy ? "Computing…" : "Compute"
                variant: "primary"
                enabled: PitchControl.canCompute
                onClicked: PitchControl.start()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: PitchControl.hasVehicle && PitchControl.hasControl
            spacing: Metrics.spacing.m
            Input { key: "kp"; label: "PID  K_p"; unit: "°/°"; step: 0.1; decimals: 2 }
            Input { key: "ki"; label: "PID  K_i"; unit: "1/s"; step: 0.1; decimals: 2 }
            Input { key: "kd"; label: "PID  K_d"; unit: "s"; step: 0.01; decimals: 3 }
            RFButton {
                objectName: "pitchToDesign"
                Layout.alignment: Qt.AlignBottom
                text: "Design PID"
                onClicked: page.workspaceRequested(Navigation.indexOfKey("piddesign"))
            }
            Input { key: "theta_max_deg"; label: "LQR  θ_max"; unit: "°"; step: 0.5; decimals: 1 }
            Input { key: "alpha_max_deg"; label: "LQR  α_max"; unit: "°"; step: 0.5; decimals: 1 }
            Input { key: "rate_max_deg"; label: "LQR  ω_max"; unit: "°/s"; step: 5; decimals: 0 }
            Input { key: "delta_max_deg"; label: "LQR  δ_max"; unit: "°"; step: 1; decimals: 1 }
            Note {
                objectName: "pitchHint"
                color: PitchControl.motorHint !== "" ? Theme.warning : Theme.textMuted
                text: PitchControl.motorHint !== "" ? PitchControl.motorHint
                      : PitchControl.message !== "" ? PitchControl.message
                      : "Example gains are illustrative. LQR weights are 1/(maximum)²; leave α_max or ω_max "
                        + "empty for no weight, C_da empty for aerodynamic damping only."
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: PitchControl.hasVehicle && PitchControl.hasControl && !PitchControl.hasAnalysis
            title: PitchControl.hasResult ? "Refused" : "Not computed yet"
            body: PitchControl.hasResult
                  ? "The inputs are outside the model. The advisories on the right say why."
                  : "Press Compute. The page then forms the pitch model at the chosen burn instant, "
                    + "closes the PID and LQR loops and plays their responses."
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: PitchControl.hasVehicle && PitchControl.hasControl && PitchControl.hasResult
            spacing: Metrics.spacing.m

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Metrics.spacing.m
                visible: PitchControl.hasAnalysis

                // ---- the vehicle playing a response ---------------------
                RFPanel {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 250
                    title: "Side view · the vehicle playing a response"

                    Item {
                        id: sideView
                        objectName: "pitchSideView"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true

                        // the initial flight path (screen horizontal)
                        Ray {
                            cx: page.cgX; cy: page.axisY; angle: 0
                            length: sideView.width
                            color: Theme.gridLine
                        }
                        // the commanded attitude of a step run
                        Ray {
                            objectName: "pitchCommandLine"
                            visible: page.stepRun
                            cx: page.cgX; cy: page.axisY
                            angle: (page.view.step || 0)
                            length: sideView.width / 2.4
                            color: Theme.success
                        }

                        Item {
                            id: body
                            objectName: "pitchBody"
                            anchors.fill: parent
                            // nose to the left: a nose-up attitude is a clockwise screen rotation
                            transform: Rotation {
                                origin.x: page.cgX
                                origin.y: page.axisY
                                angle: page.deg(PitchControl.frameTheta)
                                Behavior on angle { NumberAnimation { duration: 40 } }
                            }

                            Canvas {
                                anchors.fill: parent
                                property var shape: page.view
                                property real s: page.pxPerM
                                property real ox: page.cgX
                                property color line: Theme.text
                                property color fill: Theme.surfaceElevated
                                property color control: Theme.accent
                                onShapeChanged: requestPaint()
                                onSChanged: requestPaint()
                                onOxChanged: requestPaint()
                                onLineChanged: requestPaint()
                                onFillChanged: requestPaint()
                                onPaint: {
                                    var ctx = getContext("2d")
                                    ctx.reset()
                                    if (shape.outline === undefined || s <= 0) return
                                    var cy = page.axisY
                                    function toX(x) { return page.px(x) }
                                    for (var f = 0; f < shape.fins.length; ++f) {
                                        var fin = shape.fins[f]
                                        for (var side = -1; side <= 1; side += 2) {
                                            ctx.beginPath()
                                            for (var k = 0; k < fin.points.length; ++k) {
                                                var p = fin.points[k]
                                                var qx = toX(p.x), qy = cy + side * p.y * s
                                                if (k === 0) ctx.moveTo(qx, qy); else ctx.lineTo(qx, qy)
                                            }
                                            ctx.closePath()
                                            var isControl = fin.control && shape.effector === "fins"
                                            ctx.fillStyle = isControl ? Qt.rgba(control.r, control.g, control.b, 0.18) : fill
                                            ctx.fill()
                                            ctx.strokeStyle = isControl ? control : line
                                            ctx.lineWidth = 1.2
                                            ctx.stroke()
                                        }
                                    }
                                    var o = shape.outline
                                    ctx.beginPath()
                                    for (var i = 0; i < o.length; ++i) {
                                        if (i === 0) ctx.moveTo(toX(o[i].x), cy - o[i].r * s)
                                        else ctx.lineTo(toX(o[i].x), cy - o[i].r * s)
                                    }
                                    for (var j = o.length - 1; j >= 0; --j)
                                        ctx.lineTo(toX(o[j].x), cy + o[j].r * s)
                                    ctx.closePath()
                                    ctx.fillStyle = fill
                                    ctx.fill()
                                    ctx.strokeStyle = line
                                    ctx.lineWidth = 1.5
                                    ctx.stroke()
                                }
                            }

                            // all-moving pitch pair, edge-on, pivoting about its hinge
                            Rectangle {
                                id: panelBar
                                objectName: "pitchPanelBar"
                                visible: page.view.effector === "fins"
                                readonly property real hingeX: page.px(page.view.hingeX || 0)
                                x: page.px(page.view.panelLe || 0)
                                y: page.axisY - height / 2
                                width: (page.view.panelChord || 0) * page.pxPerM
                                height: 5
                                radius: 2.5
                                color: Theme.accent
                                transform: Rotation {
                                    origin.x: panelBar.hingeX - panelBar.x
                                    origin.y: panelBar.height / 2
                                    // positive δ: leading edge up (clockwise with the nose to the left)
                                    angle: page.deg(PitchControl.frameDelta)
                                    Behavior on angle { NumberAnimation { duration: 40 } }
                                }
                            }

                            // gimballed nozzle with its plume
                            Item {
                                id: nozzle
                                objectName: "pitchNozzle"
                                visible: page.view.effector === "tvc"
                                x: page.px(page.view.gimbalX || 0)
                                y: page.axisY
                                // positive δ: exhaust down, thrust force up
                                rotation: page.deg(PitchControl.frameDelta)
                                Behavior on rotation { NumberAnimation { duration: 40 } }
                                Rectangle {
                                    x: 0; y: -height / 2
                                    width: 14; height: Math.max(8, (page.view.radius || 0) * page.pxPerM * 1.1)
                                    color: Theme.surfaceSunken
                                    border.width: 1.2
                                    border.color: Theme.text
                                }
                                Rectangle {
                                    x: 14; y: -height / 2
                                    height: 8
                                    width: 70
                                    radius: 3
                                    gradient: Gradient {
                                        orientation: Gradient.Horizontal
                                        GradientStop { position: 0.0; color: Theme.warning }
                                        GradientStop { position: 1.0; color: "transparent" }
                                    }
                                }
                            }

                            // aerodynamic normal force at the CP (Z_α α), body frame
                            Arrow {
                                objectName: "pitchAeroArrow"
                                readonly property real ax: page.px(page.view.xcp || 0)
                                x1: ax; y1: page.axisY
                                x2: ax; y2: page.axisY - 80 * PitchControl.frameAeroShare
                                color: Theme.textSecondary
                            }
                            // control normal force at the control station (Z_δ δ)
                            Arrow {
                                objectName: "pitchControlArrow"
                                readonly property real ax: page.px(page.view.xControl || 0)
                                x1: ax; y1: page.axisY
                                x2: ax; y2: page.axisY - 80 * PitchControl.frameControlShare
                                color: Theme.accent
                            }
                            Text {
                                x: page.px(page.view.xcp || 0) + 4
                                y: page.axisY + 6
                                text: "CP"
                                color: Theme.textSecondary
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            Text {
                                visible: Math.abs(PitchControl.frameAeroShare) > 0.08
                                x: page.px(page.view.xcp || 0) - width - 4
                                y: page.axisY - 80 * PitchControl.frameAeroShare - height / 2
                                text: Notation.rich("Z_α α")
                                textFormat: Notation.textFormat("Z_α α")
                                color: Theme.textSecondary
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            Text {
                                visible: Math.abs(PitchControl.frameControlShare) > 0.08
                                x: page.px(page.view.xControl || 0) + 6
                                y: page.axisY - 80 * PitchControl.frameControlShare - height / 2
                                text: Notation.rich("Z_δ δ")
                                textFormat: Notation.textFormat("Z_δ δ")
                                color: Theme.accent
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                        }

                        // relative wind: the flight path at θ − α, ahead of the nose
                        Arrow {
                            id: wind
                            objectName: "pitchWindArrow"
                            readonly property real gamma: PitchControl.frameTheta - PitchControl.frameAlpha
                            readonly property real reach: (page.view.xcg || 0) * page.pxPerM + 70
                            x1: page.cgX; y1: page.axisY
                            x2: page.cgX - reach * Math.cos(gamma)
                            y2: page.axisY - reach * Math.sin(gamma)
                            color: Theme.success
                        }
                        Text {
                            x: Math.max(4, wind.x2 - width / 2)
                            y: wind.y2 - height - 8
                            text: "V (flight path)"
                            color: Theme.success
                            font.family: Typography.sans
                            font.pixelSize: Typography.meta
                        }
                        Text {
                            visible: page.stepRun
                            x: page.cgX + sideView.width / 2.4 * Math.cos(page.view.step || 0) - width
                            y: page.axisY + sideView.width / 2.4 * Math.sin(page.view.step || 0) + 4
                            text: Notation.rich("command θ_c")
                            textFormat: Notation.textFormat("command θ_c")
                            color: Theme.success
                            font.family: Typography.sans
                            font.pixelSize: Typography.meta
                        }

                        Rectangle {   // the CG, the rotation centre
                            objectName: "pitchCg"
                            width: 16; height: 16; radius: 8
                            x: page.cgX - 8
                            y: page.axisY - 8
                            color: Theme.surface
                            border.width: 2
                            border.color: Theme.text
                        }

                        Column {
                            x: 8; y: 6
                            spacing: 2
                            Text {
                                objectName: "pitchFrameLabel"
                                text: PitchControl.frameLabel
                                color: Theme.textSecondary
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                            }
                            Text {
                                text: "The vehicle turns about its CG; the arrows are the normal forces of this "
                                      + "frame, drawn to one scale over the run."
                                color: Theme.textMuted
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Metrics.spacing.s
                        RFComboBox {
                            objectName: "pitchRun"
                            Layout.preferredWidth: 240
                            model: PitchControl.runNames
                            currentIndex: PitchControl.runIndex
                            onActivated: function (index) { player.stop(); PitchControl.setRun(index); page.playhead = 0 }
                        }
                        RFButton {
                            objectName: "pitchPlay"
                            text: player.running ? "Pause" : "Play response"
                            onClicked: {
                                if (player.running) { player.stop(); return }
                                if (PitchControl.frameIndex >= PitchControl.frameCount - 1)
                                    page.playhead = 0
                                player.from = page.playhead
                                player.duration = page.playMs * (1 - page.playhead
                                                                 / Math.max(1, PitchControl.frameCount - 1))
                                player.start()
                            }
                        }
                        Slider {
                            Layout.fillWidth: true
                            from: 0
                            to: Math.max(0, PitchControl.frameCount - 1)
                            stepSize: 1
                            value: PitchControl.frameIndex
                            onMoved: { player.stop(); page.playhead = value }
                        }
                        Text {
                            text: "plays " + PitchControl.duration.toPrecision(3) + " s in "
                                  + (page.playMs / 1000).toFixed(0) + " s"
                            color: Theme.textMuted
                            font.family: Typography.sans
                            font.pixelSize: Typography.meta
                        }
                    }
                }

                GridLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 290
                    columns: 4
                    rowSpacing: Metrics.spacing.m
                    columnSpacing: Metrics.spacing.m

                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 100
                        title: page.stepRun ? "Attitude θ(t) · step" : "Attitude θ(t) · gust"
                        RFLineChart {
                            objectName: "pitchThetaChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            logScale: false
                            xLabel: "Time  t  [s]"
                            yLabel: "θ [°]"
                            series: page.colored(page.stepRun ? PitchControl.stepTheta : PitchControl.gustTheta)
                            guides: page.stepRun ? [{ value: PitchControl.commandDeg, axis: "y", label: "command" }] : []
                        }
                    }
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 100
                        title: "Deflection δ(t) · limits dashed"
                        RFLineChart {
                            objectName: "pitchDeltaChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            logScale: false
                            xLabel: "Time  t  [s]"
                            yLabel: "δ [°]"
                            series: page.colored(page.stepRun ? PitchControl.stepDelta : PitchControl.gustDelta)
                            guides: [{ value: PitchControl.limitDeg, axis: "y", label: "+δ_max" },
                                     { value: -PitchControl.limitDeg, axis: "y", label: "−δ_max" }]
                        }
                    }
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 100
                        title: "Poles · × open · ● PID · ■ LQR"
                        Item {
                            id: poleMap
                            objectName: "pitchPoleMap"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            readonly property real ex: PitchControl.poleExtent.re * 1.1
                            readonly property real ey: Math.max(PitchControl.poleExtent.im, 0.3 * PitchControl.poleExtent.re) * 1.1
                            readonly property real ox: width - 36
                            readonly property real oy: height / 2
                            readonly property real kx: ex > 0 ? (width - 60) / ex : 0
                            readonly property real ky: ey > 0 ? (height / 2 - 18) / ey : 0
                            Rectangle { x: 12; y: poleMap.oy; width: poleMap.width - 24; height: 1; color: Theme.axisLine }
                            Rectangle { x: poleMap.ox; y: 8; width: 1; height: poleMap.height - 16; color: Theme.axisLine }
                            Shape {
                                anchors.fill: parent
                                preferredRendererType: Shape.CurveRenderer
                                ShapePath {
                                    strokeColor: Theme.warning
                                    strokeWidth: 1
                                    strokeStyle: ShapePath.DashLine
                                    dashPattern: [4, 4]
                                    fillColor: "transparent"
                                    startX: poleMap.ox + 2000 * (page.view.zetaRay ? page.view.zetaRay.re : 0) * poleMap.kx / Math.max(poleMap.kx, poleMap.ky)
                                    startY: poleMap.oy - 2000 * (page.view.zetaRay ? page.view.zetaRay.im : 0) * poleMap.ky / Math.max(poleMap.kx, poleMap.ky)
                                    PathLine { x: poleMap.ox; y: poleMap.oy }
                                    PathLine {
                                        x: poleMap.ox + 2000 * (page.view.zetaRay ? page.view.zetaRay.re : 0) * poleMap.kx / Math.max(poleMap.kx, poleMap.ky)
                                        y: poleMap.oy + 2000 * (page.view.zetaRay ? page.view.zetaRay.im : 0) * poleMap.ky / Math.max(poleMap.kx, poleMap.ky)
                                    }
                                }
                            }
                            Repeater {
                                model: PitchControl.poleModel
                                delegate: Text {
                                    required property string kind
                                    required property real re
                                    required property real im
                                    objectName: "pitchPole"
                                    x: poleMap.ox + re * poleMap.kx - width / 2
                                    y: poleMap.oy - im * poleMap.ky - height / 2
                                    text: kind === "open loop" ? "×" : (kind === "PID" ? "●" : "■")
                                    color: kind === "open loop" ? Theme.textSecondary : (kind === "PID" ? Theme.accent : Theme.success)
                                    font.pixelSize: kind === "open loop" ? 20 : 15
                                }
                            }
                            Text {
                                x: 12; y: 4
                                text: "dashed: ζ = 0.2 · Re to " + (-poleMap.ex).toPrecision(3) + " /s · Im ±" + poleMap.ey.toPrecision(3) + " rad/s"
                                color: Theme.textMuted
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                        }
                    }
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 100
                        title: "Least ζ over the burn"
                        RFLineChart {
                            objectName: "pitchBurnChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            logScale: false
                            xLabel: "Time  t  [s]"
                            yLabel: "ζ"
                            series: page.burnSeries(PitchControl.burnCurves)
                            guides: [{ value: 0.2, axis: "y", label: "ζ = 0.2" }]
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
                            RFSectionLabel { text: "Advisories"; visible: PitchControl.diagnosticModel.count > 0 }
                            Repeater {
                                model: PitchControl.diagnosticModel
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "pitchDiagnostic"
                                    text: message
                                    color: tone === "warning" || tone === "error" ? Theme.warning : Theme.textMuted
                                }
                            }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Responses"; visible: PitchControl.hasAnalysis }
                            QuantityRows { model: PitchControl.responseModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "The airframe at the burn instant"; visible: PitchControl.hasAnalysis }
                            QuantityRows { model: PitchControl.modelRowsModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Actuator and controllers"; visible: PitchControl.hasAnalysis }
                            QuantityRows { model: PitchControl.controllerModel }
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
                                model: PitchControl.equationModel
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
                            RFSectionLabel { text: "What the pitch model assumes" }
                            Repeater {
                                model: PitchControl.assumptionModel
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

    // Series colours by controller; the data stay as the controller published them.
    function colored(list) {
        var out = []
        var moved = list.some(function (s) { return s.motor })
        for (var i = 0; i < list.length; ++i) {
            var s = list[i]
            var c = s.label.indexOf("LQR") === 0 ? Theme.success
                    : (s.label.indexOf("open") === 0 ? Theme.textSecondary : Theme.accent)
            // a motor's lines are heavy and pale, under the thin ones of the stated actuator
            if (s.motor) c = Qt.rgba(c.r, c.g, c.b, 0.4)
            out.push({ points: s.points, label: s.label, dashed: s.dashed, color: c,
                       width: s.motor ? 3 : (moved ? 1.2 : 2) })
        }
        return !moved ? out : out.filter(function (s) { return s.width === 3 })
                                 .concat(out.filter(function (s) { return s.width !== 3 }))
    }
    function burnSeries(list) {
        var colors = [Theme.textSecondary, Theme.accent, Theme.warning, Theme.success]
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push({ points: list[i].points, label: list[i].label, color: colors[i % 4],
                       dashed: i === 2 })
        return out
    }

    // ---- the response player: moves a stored frame index, computes nothing ----
    readonly property real playMs: Math.max(4000, Math.min(12000, PitchControl.duration * 1000))
    property real playhead: 0
    onPlayheadChanged: PitchControl.setFrame(Math.round(playhead))
    NumberAnimation {
        id: player
        target: page
        property: "playhead"
        to: Math.max(0, PitchControl.frameCount - 1)
        easing.type: Easing.Linear
    }
    Connections {
        target: PitchControl
        function onResultChanged() {
            if (!player.running) page.playhead = PitchControl.frameIndex
        }
    }
}
