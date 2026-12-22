import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * Controlled Flight - the PID and LQR loops of Pitch Control inside the
 * flight of Flight Simulation, beside the airframe alone (AER-8): with fixed
 * gains, with the PID scheduled on the control's effectiveness, and with an
 * LQR gain table.
 *
 * Nothing flies until Fly is pressed; the five flights land one per
 * event-loop turn and Cancel keeps what has landed. Every number comes from
 * the ControlledFlight controller. With a motor of Actuators chosen (AER-11)
 * the four controllers fly once more with it, and a switch shows one of the
 * two sets everywhere on the page.
 *
 * Motion (scene graph, no timers in Canvas):
 *  - the path view moves all vehicles along their stored paths at one time;
 *  - the attitude view turns the selected vehicle about its CG, beside the
 *    commanded attitude, the air flow and this frame's forces;
 *  - the close-up turns the panel or the nozzle by δ at its true angle, with
 *    the commanded deflection and the limits.
 * The path and hull Canvases repaint only on a new result, theme or size.
 *
 * One colour rule on the whole page: gold is the PID, green the LQR; a dashed
 * line has fixed gains, a solid one gains that follow the flight.
 */
Item {
    id: page

    signal workspaceRequested(int index)
    property int section: 0
    property bool stretch: false
    property bool showAlone: false

    readonly property var traj: ControlledFlight.trajectory
    readonly property var view: ControlledFlight.drawing
    readonly property var frame: ControlledFlight.frame   // read once per frame
    readonly property string selected: ControlledFlight.selectedKey
    readonly property bool fins: view.effector === "fins"
    readonly property var controllerKeys: ["none", "pid", "pid_scheduled", "lqr", "lqr_scheduled"]
    // Qt's software renderer draws a Shape that is scrolled wholly out of its clip, so the
    // Shapes of the flight views hide themselves then. The hardware renderers clip them.
    readonly property bool viewsInSight: leftScroll.contentY < flightPanel.height - 110
    function deg(rad) { return (rad || 0) * 180 / Math.PI }

    function runColor(key) {
        return key === "pid" || key === "pid_scheduled" ? Theme.accent
             : key === "lqr" || key === "lqr_scheduled" ? Theme.success
             : key === "command" ? Theme.text : Theme.textMuted
    }
    function runDashed(key) { return key === "pid" || key === "lqr" || key === "command" }
    function tinted(list, skipAlone) {
        var out = []
        for (var i = 0; i < list.length; ++i) {
            var s = list[i]
            if (skipAlone && s.runKey === "none") continue
            out.push({ points: s.points, label: s.label, dashed: runDashed(s.runKey),
                       color: runColor(s.runKey), width: s.runKey === page.selected ? 3 : 1.6 })
        }
        return out
    }
    function scheduleSeries(list) {
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push({ points: list[i].points, label: list[i].label, dashed: list[i].dashed,
                       color: list[i].dashed ? Theme.textSecondary : Theme.accent, width: 2 })
        return out
    }

    component Note: Text {
        Layout.fillWidth: true
        visible: text !== ""
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }

    component Caption: Text {
        color: Theme.textSecondary
        font.family: Typography.sans
        font.pixelSize: Typography.meta
    }

    component QuantityRows: Repeater {
        delegate: Item {
            id: qrow
            required property string key
            required property string label
            required property string rowValue
            required property string unit
            required property string note
            objectName: "ctrlRow_" + key
            readonly property bool wide: qrow.rowValue.length > 16
            Layout.fillWidth: true
            implicitHeight: wide ? 42 : 24
            HoverHandler { id: qHover }
            RFTooltip { visible: qHover.hovered && qrow.note !== ""; text: qrow.note }
            Caption {
                anchors.left: parent.left
                y: qrow.wide ? 3 : (parent.height - height) / 2
                width: qrow.wide ? parent.width : parent.width * 0.62
                text: Notation.rich(qrow.label)
                textFormat: Notation.textFormat(qrow.label)
                elide: Text.ElideRight
            }
            Text {
                objectName: "ctrlValue_" + qrow.key
                anchors.right: parent.right
                anchors.rightMargin: 48
                y: qrow.wide ? parent.height - height - 3 : (parent.height - height) / 2
                width: qrow.wide ? parent.width - 48 : parent.width * 0.38 - 52
                horizontalAlignment: Text.AlignRight
                text: qrow.rowValue
                color: qrow.rowValue === "Unresolved" ? Theme.warning : Theme.text
                font.family: Typography.mono
                font.pixelSize: Typography.meta
                elide: Text.ElideLeft
            }
            Caption {
                anchors.right: parent.right
                y: qrow.wide ? parent.height - height - 3 : (parent.height - height) / 2
                width: 44
                text: qrow.unit
                color: Theme.textMuted
            }
        }
    }

    component Input: RFNumberField {
        required property string key
        objectName: "ctrl_" + key
        Layout.fillWidth: false
        Layout.preferredWidth: 124
        text: ControlledFlight.inputValues[key] || ""
        onEdited: ControlledFlight.setInput(key, text)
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
        visible: len > 3 && page.viewsInSight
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

    // A dashed segment from (x1, y1), `length` px long at `angle` from the vertical, clockwise.
    component Ray: Shape {
        id: ray
        property real x1: 0
        property real y1: 0
        property real angle: 0
        property real length: 100
        property color color: Theme.axisLine
        visible: page.viewsInSight
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: ray.color
            strokeWidth: 1.4
            strokeStyle: ShapePath.DashLine
            dashPattern: [5, 4]
            fillColor: "transparent"
            startX: ray.x1; startY: ray.y1
            PathLine { x: ray.x1 + ray.length * Math.sin(ray.angle); y: ray.y1 - ray.length * Math.cos(ray.angle) }
        }
    }

    component Chart: RFPanel {
        id: chartPanel
        property alias series: chart.series
        property alias yLabel: chart.yLabel
        property alias guides: chart.guides
        property alias chartName: chart.objectName
        property string note: ""
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredWidth: 100
        Layout.preferredHeight: 100
        Layout.minimumHeight: 200
        RFLineChart {
            id: chart
            Layout.fillWidth: true
            Layout.fillHeight: true
            logScale: false
            fillUnder: false
            minLineWidth: 1.2
            xLabel: "Time  t  [s]"
        }
        Note { text: chartPanel.note }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "Controlled Flight"
            subtitle: "The controllers of Pitch Control fly the vehicle: what the loop does when speed, air and mass change under it"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "3-DOF pitch plane · perfect sensors"
                              + (ControlledFlight.effectorLabel !== "" ? " · " + ControlledFlight.effectorLabel : "")
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "ctrlStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: ControlledFlight.statusLabel
                        tone: ControlledFlight.statusTone
                    }
                }
            }
        }

        // ---- what is missing upstream ------------------------------------
        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !ControlledFlight.ready && !ControlledFlight.hasResult
            tag: "AER-8"
            title: ControlledFlight.hasVehicle ? "A step before this one is missing" : "No vehicle yet"
            body: ControlledFlight.upstreamMessage
        }
        Note {
            visible: !ControlledFlight.ready && ControlledFlight.hasResult
            text: ControlledFlight.upstreamMessage
            color: Theme.warning
        }
        RowLayout {
            visible: !ControlledFlight.ready
            spacing: Metrics.spacing.s
            RFButton {
                objectName: "ctrlUpstream"
                visible: ControlledFlight.canComputeUpstream
                text: "Compute the missing steps"
                variant: "primary"
                onClicked: ControlledFlight.computeUpstream()
            }
            RFButton {
                objectName: "ctrlOpenUpstream"
                visible: ControlledFlight.upstreamPage !== ""
                text: "Open " + (Navigation.indexOfKey(ControlledFlight.upstreamPage) >= 0
                                 ? Navigation.items[Navigation.indexOfKey(ControlledFlight.upstreamPage)].label : "")
                onClicked: page.workspaceRequested(Navigation.indexOfKey(ControlledFlight.upstreamPage))
            }
            Note { text: ControlledFlight.ready ? "" : ControlledFlight.message }
        }

        // ---- the stated autopilot ----------------------------------------
        RowLayout {
            Layout.fillWidth: true
            visible: ControlledFlight.ready || ControlledFlight.hasResult
            spacing: Metrics.spacing.m
            Input { key: "turn_start"; label: "Turn starts  t₀"; unit: "s"; step: 0.5; decimals: 2 }
            Input { key: "turn_rate_deg"; label: "Turn rate  r"; unit: "°/s"; step: 0.5; decimals: 2 }
            Input { key: "final_deg"; label: "Final attitude  θ_f"; unit: "°"; step: 1; decimals: 1 }
            Input { key: "schedule_limit"; label: "Largest factor  s_max"; unit: ""; step: 1; decimals: 1 }
            Input { key: "tracking_gain"; label: "Anti-windup  k_t"; unit: "1/s"; step: 0.1; decimals: 2 }
            Note {
                objectName: "ctrlHint"
                readonly property bool wrong: ControlledFlight.ready
                    && (ControlledFlight.message !== "" || ControlledFlight.inputHint !== "")
                Layout.alignment: Qt.AlignBottom
                text: ControlledFlight.ready && ControlledFlight.message !== "" ? ControlledFlight.message
                      : ControlledFlight.inputHint !== "" ? ControlledFlight.inputHint
                      : "The attitude command holds the rail's elevation, then turns to the final attitude and holds it. "
                        + "Leave the anti-windup gain empty for none. The example values are illustrative."
                color: wrong ? Theme.warning : Theme.textMuted
            }
            RFButton {
                objectName: "ctrlFly"
                Layout.alignment: Qt.AlignBottom
                text: ControlledFlight.busy ? "Cancel" : "Fly"
                variant: ControlledFlight.busy ? "default" : "primary"
                enabled: ControlledFlight.busy || ControlledFlight.canRun
                onClicked: ControlledFlight.busy ? ControlledFlight.cancel() : ControlledFlight.run()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            visible: ControlledFlight.ready || ControlledFlight.hasResult
            spacing: Metrics.spacing.m
            Caption { text: "Panel moved by" }
            RFSegmentedControl {
                objectName: "ctrlMotor"
                Layout.preferredWidth: 320
                enabled: !ControlledFlight.busy
                model: ControlledFlight.motorNames
                currentIndex: ControlledFlight.motorIndex
                onSelected: function (index) { ControlledFlight.setMotor(index) }
            }
            Note {
                text: ControlledFlight.motorIndex === 0
                      ? "The stated actuator is the first-order lag of Control Surfaces. A motor is the one stated on Actuators."
                      : "Flies the four controllers twice: with the stated actuator, then with the motor. The gains stay the same."
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: ControlledFlight.ready && !ControlledFlight.hasResult
            title: ControlledFlight.busy ? "Flying the airframe alone" : "Not flown yet"
            body: ControlledFlight.busy ? ""
                  : "Press Fly. The page flies the airframe alone, then the PID and the LQR of Pitch Control, "
                    + "each with fixed gains and with gains that follow the flight."
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: ControlledFlight.hasResult
            spacing: Metrics.spacing.m

            Flickable {
                id: leftScroll
                objectName: "ctrlScroll"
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
                    height: Math.max(leftScroll.height, ControlledFlight.hasMotorFlights ? 1370 : 1160)
                    spacing: Metrics.spacing.m

                    RFPanel {
                        id: flightPanel
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 380
                        title: "The flights together, and " + ControlledFlight.selectedLabel + " from close up"

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.m
                            RFSegmentedControl {
                                objectName: "ctrlSelect"
                                Layout.fillWidth: true
                                Layout.maximumWidth: 640
                                model: ["Airframe alone", "PID", "PID, scheduled", "LQR", "LQR, gain table"]
                                currentIndex: page.controllerKeys.indexOf(page.selected)
                                onSelected: function (index) { ControlledFlight.select(page.controllerKeys[index]) }
                            }
                            RFSegmentedControl {   // which set of flights the page shows
                                objectName: "ctrlShowMotor"
                                visible: ControlledFlight.hasMotorFlights
                                Layout.preferredWidth: 240
                                model: ["Stated actuator", ControlledFlight.motorLabel]
                                currentIndex: ControlledFlight.showMotor ? 1 : 0
                                onSelected: function (index) { ControlledFlight.setShowMotor(index === 1) }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: Metrics.spacing.m

                            // ---- all paths, one scale -----------------------------
                            Item {
                                id: trajView
                                objectName: "ctrlTrajectory"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.preferredWidth: 3
                                clip: true
                                readonly property real pad: 34
                                readonly property real spanX: Math.max(1, (page.traj.xMax || 0) - (page.traj.xMin || 0))
                                readonly property real spanZ: Math.max(1, page.traj.zMax || 1)
                                readonly property real k: Math.min((width - 2 * pad) / spanX, (height - 2 * pad) / spanZ)
                                readonly property real kx: page.stretch ? (width - 2 * pad) / spanX : k
                                readonly property real kz: page.stretch ? (height - 2 * pad) / spanZ : k
                                readonly property real ox: (width - kx * spanX) / 2 - kx * (page.traj.xMin || 0)
                                readonly property real oy: height - pad
                                function sx(x) { return ox + kx * x }
                                function sz(z) { return oy - kz * z }

                                Canvas {
                                    anchors.fill: parent
                                    property var paths: page.traj.paths
                                    property real kx: trajView.kx
                                    property real kz: trajView.kz
                                    property real ox: trajView.ox
                                    property string selected: page.selected
                                    property color ground: Theme.axisLine
                                    onPathsChanged: requestPaint()
                                    onKxChanged: requestPaint()
                                    onKzChanged: requestPaint()
                                    onOxChanged: requestPaint()
                                    onSelectedChanged: requestPaint()
                                    onGroundChanged: requestPaint()
                                    onWidthChanged: requestPaint()
                                    onHeightChanged: requestPaint()
                                    onPaint: {
                                        var ctx = getContext("2d")
                                        ctx.reset()
                                        ctx.strokeStyle = ground
                                        ctx.lineWidth = 1
                                        ctx.beginPath()
                                        ctx.moveTo(8, trajView.oy); ctx.lineTo(width - 8, trajView.oy)
                                        ctx.stroke()
                                        if (paths === undefined) return
                                        for (var r = 0; r < paths.length; ++r) {
                                            var pts = paths[r].points
                                            if (pts.length < 2) continue
                                            ctx.strokeStyle = page.runColor(paths[r].runKey)
                                            ctx.lineWidth = paths[r].runKey === selected ? 2.6 : 1.2
                                            ctx.beginPath()
                                            for (var i = 0; i < pts.length; ++i) {
                                                var qx = trajView.sx(pts[i].x), qy = trajView.sz(pts[i].z)
                                                if (i === 0) ctx.moveTo(qx, qy); else ctx.lineTo(qx, qy)
                                            }
                                            ctx.stroke()
                                        }
                                    }
                                }
                                Rectangle {   // the pad
                                    x: trajView.sx(0) - 6; y: trajView.oy - 2
                                    width: 12; height: 4
                                    color: Theme.textSecondary
                                }
                                // every vehicle at the shown time, at its attitude
                                Repeater {
                                    model: ControlledFlight.markerModel
                                    delegate: Item {
                                        id: vehicle
                                        required property string runKey
                                        required property real mx
                                        required property real mz
                                        required property real theta
                                        required property bool thrusting
                                        objectName: "ctrlMarker_" + runKey
                                        z: runKey === page.selected ? 2 : 1
                                        x: trajView.sx(mx)
                                        y: trajView.sz(mz)
                                        rotation: 90 - page.deg(theta)
                                        Rectangle {
                                            visible: vehicle.thrusting
                                            x: -2; y: 8; width: 4; height: 10; radius: 2
                                            gradient: Gradient {
                                                GradientStop { position: 0.0; color: Theme.warning }
                                                GradientStop { position: 1.0; color: "transparent" }
                                            }
                                        }
                                        Rectangle {
                                            x: -2.5; y: -11; width: 5; height: 19; radius: 2.5
                                            color: page.runColor(vehicle.runKey)
                                            border.width: vehicle.runKey === page.selected ? 1 : 0
                                            border.color: Theme.text
                                        }
                                    }
                                }
                                Caption {
                                    x: 8; y: 6
                                    width: parent.width - 16
                                    text: "altitude " + (page.traj.zMax || 0).toFixed(0) + " m · downrange "
                                          + (page.traj.xMin || 0).toFixed(0) + " to " + (page.traj.xMax || 0).toFixed(0)
                                          + (page.stretch ? " m · downrange stretched" : " m · one scale both ways")
                                    color: Theme.textMuted
                                    wrapMode: Text.WordWrap
                                }
                            }

                            // ---- the selected vehicle about its CG ----------------
                            Item {
                                id: attView
                                objectName: "ctrlAttitude"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.preferredWidth: 3
                                clip: true
                                readonly property real cx: width / 2
                                readonly property real cy: height / 2 + 8
                                readonly property real s: (page.view.length || 0) > 0
                                    ? 0.74 * Math.min(width, height) / page.view.length : 0
                                readonly property real xcg: page.frame.xcg || 0
                                readonly property real rayLength: 0.62 * Math.min(width, height)
                                // nose to the right before the turn: station x maps to cx + (x_cg − x) s
                                function bx(x) { return cx + (xcg - x) * s }

                                Rectangle { x: 8; y: attView.cy; width: attView.width - 16; height: 1; color: Theme.gridLine }
                                Ray {   // the commanded attitude
                                    objectName: "ctrlCommandRay"
                                    x1: attView.cx; y1: attView.cy
                                    angle: Math.PI / 2 - (page.frame.command || 0)
                                    length: attView.rayLength
                                    color: Theme.text
                                }

                                Item {
                                    objectName: "ctrlBody"
                                    anchors.fill: parent
                                    transform: Rotation {
                                        origin.x: attView.cx
                                        origin.y: attView.cy
                                        angle: -page.deg(page.frame.theta)   // nose up is counter-clockwise
                                    }
                                    Canvas {
                                        readonly property real len: (page.view.length || 0) * attView.s
                                        x: attView.cx - ((page.view.length || 0) - attView.xcg) * attView.s - 2
                                        y: attView.cy - height / 2
                                        width: len + 4
                                        height: 2 * (page.view.halfHeight || 0) * attView.s + 4
                                        property var shape: page.view
                                        property color lineColor: Theme.text
                                        property color fillColor: Theme.surfaceElevated
                                        property color control: Theme.accent
                                        onShapeChanged: requestPaint()
                                        onWidthChanged: requestPaint()
                                        onHeightChanged: requestPaint()
                                        onLineColorChanged: requestPaint()
                                        onFillColorChanged: requestPaint()
                                        onPaint: {
                                            var ctx = getContext("2d")
                                            ctx.reset()
                                            if (shape.outline === undefined || attView.s <= 0) return
                                            var s = attView.s, L = shape.length, cy = height / 2
                                            function tx(x) { return width - 2 - x * s }
                                            for (var f = 0; f < shape.fins.length; ++f) {
                                                var fin = shape.fins[f]
                                                var moving = fin.control && shape.effector === "fins"
                                                for (var side = -1; side <= 1; side += 2) {
                                                    ctx.beginPath()
                                                    for (var k = 0; k < fin.points.length; ++k) {
                                                        var p = fin.points[k]
                                                        if (k === 0) ctx.moveTo(tx(p.x), cy + side * p.y * s)
                                                        else ctx.lineTo(tx(p.x), cy + side * p.y * s)
                                                    }
                                                    ctx.closePath()
                                                    ctx.fillStyle = fillColor
                                                    ctx.fill()
                                                    ctx.strokeStyle = moving ? control : lineColor
                                                    ctx.lineWidth = 1.1
                                                    ctx.stroke()
                                                }
                                            }
                                            var o = shape.outline
                                            ctx.beginPath()
                                            for (var i = 0; i < o.length; ++i) {
                                                if (i === 0) ctx.moveTo(tx(o[i].x), cy - o[i].r * s)
                                                else ctx.lineTo(tx(o[i].x), cy - o[i].r * s)
                                            }
                                            for (var j = o.length - 1; j >= 0; --j)
                                                ctx.lineTo(tx(o[j].x), cy + o[j].r * s)
                                            ctx.closePath()
                                            ctx.fillStyle = fillColor
                                            ctx.fill()
                                            ctx.strokeStyle = lineColor
                                            ctx.lineWidth = 1.4
                                            ctx.stroke()
                                        }
                                    }
                                    Item {   // the exhaust; it turns with a thrust vector
                                        visible: page.frame.thrusting === true
                                        x: attView.bx(page.fins ? (page.view.length || 0) : (page.view.gimbalX || 0))
                                        y: attView.cy
                                        rotation: page.fins ? 0 : -page.deg(page.frame.delta)
                                        Rectangle {
                                            x: -width; y: -height / 2
                                            width: 56; height: 7; radius: 3
                                            gradient: Gradient {
                                                orientation: Gradient.Horizontal
                                                GradientStop { position: 0.0; color: "transparent" }
                                                GradientStop { position: 1.0; color: Theme.warning }
                                            }
                                        }
                                    }
                                    // the aerodynamic normal force at the CP, along the body normal
                                    Arrow {
                                        objectName: "ctrlNormalArrow"
                                        readonly property real ax: attView.bx(page.frame.xcp || 0)
                                        x1: ax; y1: attView.cy
                                        x2: ax; y2: attView.cy - 60 * (page.frame.normalShare || 0)
                                        color: Theme.textSecondary
                                    }
                                    // the control force at the control station
                                    Arrow {
                                        objectName: "ctrlForceArrow"
                                        readonly property real ax: attView.bx(page.view.xControl || 0)
                                        x1: ax; y1: attView.cy
                                        x2: ax; y2: attView.cy - 60 * (page.frame.controlShare || 0)
                                        color: page.runColor(page.selected)
                                    }
                                    Rectangle {   // the CP
                                        x: attView.bx(page.frame.xcp || 0) - 4
                                        y: attView.cy - 4
                                        width: 8; height: 8; radius: 4
                                        color: "transparent"
                                        border.width: 2
                                        border.color: Theme.textSecondary
                                    }
                                }

                                // the velocity through the air, at γ
                                Arrow {
                                    id: velocity
                                    objectName: "ctrlVelocityArrow"
                                    readonly property real reach: Math.min(attView.width, attView.height) * 0.44
                                    x1: attView.cx; y1: attView.cy
                                    x2: attView.cx + reach * Math.cos(page.frame.gamma || 0)
                                    y2: attView.cy - reach * Math.sin(page.frame.gamma || 0)
                                    color: Theme.error
                                }
                                Caption {
                                    x: Math.min(attView.width - width - 4, velocity.x2 + 10)
                                    y: Math.max(24, Math.min(attView.height - 2 * height, velocity.y2))
                                    text: "V (air)"
                                    color: Theme.error
                                }
                                Caption {
                                    x: Math.max(4, attView.cx - width - 10
                                                + attView.rayLength * Math.cos(page.frame.command || 0) * 0.7)
                                    y: Math.max(24, attView.cy - 0.7 * attView.rayLength * Math.sin(page.frame.command || 0))
                                    text: Notation.rich("command θ_c")
                                    textFormat: Notation.textFormat("command θ_c")
                                    color: Theme.text
                                }
                                Arrow {   // the wind of this frame
                                    id: windArrow
                                    objectName: "ctrlWindArrow"
                                    x1: attView.cx - 36 * (page.frame.windShare || 0)
                                    y1: attView.height - 12
                                    x2: attView.cx + 36 * (page.frame.windShare || 0)
                                    y2: attView.height - 12
                                    color: Theme.textSecondary
                                }
                                Caption {
                                    visible: windArrow.visible
                                    x: attView.cx + 44; y: attView.height - 12 - height / 2
                                    text: "wind"
                                }
                                Rectangle {   // the CG, the centre of rotation
                                    width: 12; height: 12; radius: 6
                                    x: attView.cx - 6; y: attView.cy - 6
                                    color: Theme.surface
                                    border.width: 2
                                    border.color: Theme.text
                                }
                                Caption {
                                    objectName: "ctrlErrorLabel"
                                    x: 8; y: 6
                                    text: Notation.rich("θ_c − θ = " + page.deg(page.frame.error).toFixed(2) + "°"
                                                        + (page.frame.onRail ? " · on the rail" : ""))
                                    textFormat: Notation.textFormat("θ_c")
                                    font.family: Typography.mono
                                }
                            }

                            // ---- the control, close up, in the body frame ----------
                            Item {
                                id: closeUp
                                objectName: "ctrlCloseUp"
                                visible: page.selected !== "none"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.preferredWidth: 2
                                clip: true
                                readonly property real cx: width / 2
                                readonly property real cy: page.fins ? height / 2 - 6 : height * 0.3
                                readonly property real arm: Math.max(20, Math.min(height * 0.36, 130))
                                readonly property real limitAngle: page.view.deflectionLimit || 0
                                readonly property color tint: page.runColor(page.selected)
                                Rectangle {   // the body axis
                                    x: closeUp.cx - 0.5; y: 28
                                    width: 1; height: Math.max(0, closeUp.height - 72)
                                    color: Theme.gridLine
                                }
                                // the limits; positive δ is counter-clockwise with the nose up
                                Repeater {
                                    model: [-1, 1]
                                    delegate: Ray {
                                        required property int modelData
                                        x1: closeUp.cx; y1: closeUp.cy
                                        angle: modelData * closeUp.limitAngle + (page.fins ? 0 : Math.PI)
                                        length: closeUp.arm
                                        color: page.frame.limited ? Theme.warning : Theme.axisLine
                                    }
                                }
                                Rectangle {   // an all-moving panel seen along its hinge
                                    id: panel
                                    objectName: "ctrlPanel"
                                    visible: page.fins
                                    readonly property real chord: 1.5 * closeUp.arm
                                    readonly property real ahead: (page.view.panelChord || 0) > 0
                                        ? ((page.view.hingeX || 0) - (page.view.panelLe || 0)) / page.view.panelChord : 0.5
                                    width: 11; height: chord; radius: 5.5
                                    x: closeUp.cx - width / 2
                                    y: closeUp.cy - ahead * chord
                                    color: Qt.rgba(closeUp.tint.r, closeUp.tint.g, closeUp.tint.b, 0.35)
                                    border.width: 1.5
                                    border.color: closeUp.tint
                                    transform: Rotation {
                                        origin.x: panel.width / 2
                                        origin.y: panel.ahead * panel.chord
                                        angle: -page.deg(page.frame.delta)
                                    }
                                }
                                Item {   // a gimballed nozzle
                                    objectName: "ctrlNozzle"
                                    visible: !page.fins
                                    x: closeUp.cx; y: closeUp.cy
                                    rotation: -page.deg(page.frame.delta)
                                    Rectangle {
                                        visible: page.frame.thrusting === true
                                        x: -11; y: 56; width: 22; height: closeUp.arm * 0.8; radius: 8
                                        gradient: Gradient {
                                            GradientStop { position: 0.0; color: Theme.warning }
                                            GradientStop { position: 1.0; color: "transparent" }
                                        }
                                    }
                                    Shape {
                                        visible: page.viewsInSight
                                        preferredRendererType: Shape.CurveRenderer
                                        ShapePath {
                                            strokeColor: closeUp.tint
                                            strokeWidth: 2
                                            fillColor: Theme.surfaceElevated
                                            startX: -7; startY: 0
                                            PathLine { x: 7; y: 0 }
                                            PathLine { x: 5; y: 14 }
                                            PathLine { x: 22; y: 58 }
                                            PathLine { x: -22; y: 58 }
                                            PathLine { x: -5; y: 14 }
                                            PathLine { x: -7; y: 0 }
                                        }
                                    }
                                }
                                Rectangle {   // where the controller wants it
                                    objectName: "ctrlWanted"
                                    visible: page.frame.active === true
                                    width: 2; height: closeUp.arm
                                    x: closeUp.cx - 1
                                    y: page.fins ? closeUp.cy - height : closeUp.cy
                                    color: Theme.text
                                    transformOrigin: page.fins ? Item.Bottom : Item.Top
                                    rotation: -page.deg(page.frame.wanted)
                                }
                                Rectangle {   // the hinge or the gimbal
                                    width: 10; height: 10; radius: 5
                                    x: closeUp.cx - 5; y: closeUp.cy - 5
                                    color: Theme.surface
                                    border.width: 2
                                    border.color: Theme.text
                                }
                                Caption {
                                    objectName: "ctrlDeltaLabel"
                                    x: 8; y: 6
                                    text: "δ = " + page.deg(page.frame.delta).toFixed(2) + "°"
                                          + (page.frame.limited ? " · at a limit" : "")
                                    font.family: Typography.mono
                                    color: page.frame.limited ? Theme.warning : Theme.textSecondary
                                }
                                Caption {
                                    objectName: "ctrlMotorLabel"
                                    x: 8; y: 24
                                    width: parent.width - 16
                                    text: ControlledFlight.frameMotor
                                    font.family: Typography.mono
                                    color: text.indexOf("slipped") === 0 ? Theme.error : Theme.textSecondary
                                    wrapMode: Text.WordWrap
                                }
                                Caption {
                                    anchors.bottom: parent.bottom
                                    width: parent.width
                                    horizontalAlignment: Text.AlignHCenter
                                    text: (page.fins ? "control panel" : "nozzle") + ", nose up\nthin line: commanded δ"
                                    color: Theme.textMuted
                                }
                            }
                        }

                        Text {
                            objectName: "ctrlFrameLabel"
                            Layout.fillWidth: true
                            text: Notation.rich(ControlledFlight.frameLabel)
                            textFormat: Notation.textFormat(ControlledFlight.frameLabel)
                            color: Theme.textSecondary
                            font.family: Typography.mono
                            font.pixelSize: Typography.meta
                            elide: Text.ElideRight
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.s
                            RFButton {
                                objectName: "ctrlPlay"
                                text: player.running ? "Pause" : "Play flights"
                                onClicked: {
                                    if (player.running) { player.stop(); return }
                                    if (ControlledFlight.frameIndex >= ControlledFlight.frameCount - 1)
                                        page.playhead = 0
                                    player.from = page.playhead
                                    player.duration = page.playMs * (1 - page.playhead
                                                                     / Math.max(1, ControlledFlight.frameCount - 1))
                                    player.start()
                                }
                            }
                            RFToggle {
                                objectName: "ctrlStretch"
                                text: "Stretch downrange"
                                checked: page.stretch
                                onToggled: page.stretch = checked
                            }
                            Slider {
                                objectName: "ctrlScrub"
                                Layout.fillWidth: true
                                from: 0
                                to: Math.max(0, ControlledFlight.frameCount - 1)
                                stepSize: 1
                                value: ControlledFlight.frameIndex
                                onMoved: { player.stop(); page.playhead = value }
                            }
                            Caption {
                                text: "plays " + ControlledFlight.duration.toPrecision(3) + " s in "
                                      + (page.playMs / 1000).toFixed(0) + " s"
                                color: Theme.textMuted
                            }
                        }
                    }

                    // ---- the flights side by side -----------------------------
                    RFPanel {
                        Layout.fillWidth: true
                        title: "Side by side" + (ControlledFlight.hasMotorFlights
                               ? " · " + (ControlledFlight.showMotor ? ControlledFlight.motorLabel : "stated actuator") : "")
                               + " · errors and loads inside the control window"
                        ColumnLayout {
                            id: table
                            objectName: "ctrlTable"
                            Layout.fillWidth: true
                            spacing: 0
                            readonly property var heads: ["Apogee", "Peak error", "Error at burnout", "Peak q|α|",
                                                          "Peak |δ|", "Travel", "At a limit"]
                            readonly property var units: ["m", "°", "°", "kPa·°", "°", "°", "% of time"]
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Metrics.spacing.s
                                Item { Layout.preferredWidth: 150 }
                                Repeater {
                                    model: table.heads
                                    delegate: Caption {
                                        required property string modelData
                                        required property int index
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 10
                                        Layout.alignment: Qt.AlignBottom
                                        horizontalAlignment: Text.AlignRight
                                        text: modelData + "\n" + table.units[index]
                                        color: Theme.textMuted
                                        wrapMode: Text.WordWrap
                                    }
                                }
                                Caption {
                                    Layout.preferredWidth: 170
                                    Layout.leftMargin: Metrics.spacing.m
                                    Layout.alignment: Qt.AlignBottom
                                    text: "Ended"
                                    color: Theme.textMuted
                                }
                            }
                            Repeater {
                                model: ControlledFlight.comparisonModel
                                delegate: Rectangle {
                                    id: crow
                                    required property string runKey
                                    required property string runLabel
                                    required property string outcome
                                    required property string tone
                                    required property string apogee
                                    required property string maxError
                                    required property string burnoutError
                                    required property string qAlpha
                                    required property string peakDeflection
                                    required property string travel
                                    required property string limited
                                    objectName: "ctrlRun_" + runKey
                                    Layout.fillWidth: true
                                    implicitHeight: 26
                                    color: crow.runKey === page.selected ? Theme.accentSubtle
                                           : rowHover.hovered ? Theme.surfaceHover : "transparent"
                                    HoverHandler { id: rowHover }
                                    TapHandler { onTapped: ControlledFlight.select(crow.runKey) }
                                    RowLayout {
                                        anchors.fill: parent
                                        spacing: Metrics.spacing.s
                                        Item {
                                            Layout.preferredWidth: 150
                                            Layout.fillHeight: true
                                            Row {   // the line of this flight, dashed with fixed gains
                                                x: 6
                                                spacing: 4
                                                anchors.verticalCenter: parent.verticalCenter
                                                Repeater {
                                                    model: page.runDashed(crow.runKey) ? 3 : 1
                                                    delegate: Rectangle {
                                                        width: page.runDashed(crow.runKey) ? 5 : 23
                                                        height: 2
                                                        color: page.runColor(crow.runKey)
                                                    }
                                                }
                                            }
                                            Caption {
                                                x: 36
                                                anchors.verticalCenter: parent.verticalCenter
                                                text: crow.runLabel
                                                color: Theme.text
                                            }
                                        }
                                        Repeater {
                                            model: [crow.apogee, crow.maxError, crow.burnoutError, crow.qAlpha,
                                                    crow.peakDeflection, crow.travel, crow.limited]
                                            delegate: Text {
                                                required property string modelData
                                                Layout.fillWidth: true
                                                Layout.preferredWidth: 10
                                                horizontalAlignment: Text.AlignRight
                                                text: modelData
                                                color: Theme.text
                                                font.family: Typography.mono
                                                font.pixelSize: Typography.meta
                                            }
                                        }
                                        Caption {
                                            Layout.preferredWidth: 170
                                            Layout.leftMargin: Metrics.spacing.m
                                            text: crow.outcome
                                            color: crow.tone === "error" ? Theme.error
                                                   : crow.tone === "warning" ? Theme.warning : Theme.textSecondary
                                            elide: Text.ElideRight
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // ---- the same gains, two actuators ------------------------
                    RFPanel {
                        Layout.fillWidth: true
                        visible: ControlledFlight.hasMotorFlights
                        title: "What the motor changes · stated actuator → " + ControlledFlight.motorLabel
                        ColumnLayout {
                            objectName: "ctrlMotorTable"
                            Layout.fillWidth: true
                            spacing: 0
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Metrics.spacing.s
                                Item { Layout.preferredWidth: 150 }
                                Repeater {
                                    model: ["Peak error  [°]", "Travel  [°]", "Ended", "The motor"]
                                    delegate: Caption {
                                        required property string modelData
                                        required property int index
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: index < 2 ? 10 : 18
                                        horizontalAlignment: index < 2 ? Text.AlignRight : Text.AlignLeft
                                        leftPadding: index < 2 ? 0 : Metrics.spacing.m
                                        text: modelData
                                        color: Theme.textMuted
                                    }
                                }
                            }
                            Repeater {
                                model: ControlledFlight.motorModel
                                delegate: RowLayout {
                                    id: mrow
                                    required property string runKey
                                    required property string runLabel
                                    required property string statedOutcome
                                    required property string motorOutcome
                                    required property string tone
                                    required property string statedError
                                    required property string motorError
                                    required property string statedTravel
                                    required property string motorTravel
                                    required property string motorNote
                                    objectName: "ctrlMotorRun_" + runKey
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 24
                                    spacing: Metrics.spacing.s
                                    Caption {
                                        Layout.preferredWidth: 150
                                        leftPadding: 36
                                        text: mrow.runLabel
                                        color: Theme.text
                                    }
                                    Repeater {
                                        model: [mrow.statedError + " → " + mrow.motorError,
                                                mrow.statedTravel + " → " + mrow.motorTravel]
                                        delegate: Text {
                                            required property string modelData
                                            Layout.fillWidth: true
                                            Layout.preferredWidth: 10
                                            horizontalAlignment: Text.AlignRight
                                            text: modelData
                                            color: Theme.text
                                            font.family: Typography.mono
                                            font.pixelSize: Typography.meta
                                        }
                                    }
                                    Caption {
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 18
                                        leftPadding: Metrics.spacing.m
                                        text: mrow.statedOutcome === mrow.motorOutcome ? mrow.motorOutcome
                                              : mrow.statedOutcome + " → " + mrow.motorOutcome
                                        color: mrow.tone === "error" ? Theme.error
                                               : mrow.tone === "warning" ? Theme.warning : Theme.textSecondary
                                        elide: Text.ElideRight
                                    }
                                    Caption {
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 18
                                        leftPadding: Metrics.spacing.m
                                        text: mrow.motorNote
                                        elide: Text.ElideRight
                                    }
                                }
                            }
                        }
                    }

                    GridLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 520
                        columns: 3
                        rowSpacing: Metrics.spacing.m
                        columnSpacing: Metrics.spacing.m

                        Chart {
                            title: "Attitude and its command"
                            chartName: "ctrlAttitudeChart"
                            yLabel: "θ [°]"
                            series: page.tinted(ControlledFlight.attitudeCurves, false)
                            guides: ControlledFlight.eventGuides
                        }
                        Chart {
                            title: "Attitude error"
                            chartName: "ctrlErrorChart"
                            yLabel: "θ_c − θ [°]"
                            series: page.tinted(ControlledFlight.errorCurves, !page.showAlone)
                            guides: ControlledFlight.eventGuides
                            RFToggle {
                                objectName: "ctrlShowAlone"
                                text: "Show the airframe alone"
                                checked: page.showAlone
                                onToggled: page.showAlone = checked
                            }
                        }
                        Chart {
                            title: "Deflection"
                            chartName: "ctrlDeflectionChart"
                            yLabel: "δ [°]"
                            series: page.tinted(ControlledFlight.deflectionCurves, false)
                            guides: ControlledFlight.eventGuides.concat([
                                { value: ControlledFlight.limitDeg, axis: "y", label: "limit" },
                                { value: -ControlledFlight.limitDeg, axis: "y", label: "limit" }])
                        }
                        Chart {
                            title: "Why gains must change"
                            chartName: "ctrlScheduleChart"
                            yLabel: "times the design value"
                            series: page.scheduleSeries(ControlledFlight.scheduleCurves)
                            guides: ControlledFlight.eventGuides
                            note: "Grey dashes: how strongly the control turns the vehicle. Gold: the factor s that undoes it."
                        }
                        Chart {
                            title: "Damping of the frozen loop"
                            chartName: "ctrlDampingChart"
                            yLabel: "least ζ"
                            series: page.tinted(ControlledFlight.dampingCurves, false)
                            guides: ControlledFlight.eventGuides.concat([{ value: 0, axis: "y", label: "unstable below" }])
                            note: "The flight stopped at one instant: the least-damped mode there."
                        }
                        Chart {
                            title: "Authority used against the wind"
                            chartName: "ctrlAuthorityChart"
                            yLabel: "|α| / |α| balanced"
                            series: page.tinted(ControlledFlight.authorityCurves, false)
                            guides: ControlledFlight.eventGuides.concat([{ value: 1, axis: "y", label: "full deflection" }])
                            note: "Above 1 the full deflection cannot balance the moment of the flown α."
                        }
                    }
                }
            }

            // ---- teaching layer -----------------------------------------
            RFPanel {
                Layout.preferredWidth: 420
                Layout.fillHeight: true
                title: "Teaching layer"

                RFSegmentedControl {
                    objectName: "ctrlSection"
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
                            RFSectionLabel { text: "Advisories · " + ControlledFlight.selectedLabel }
                            Note { text: advisories.count === 0 ? "None for this flight." : "" }
                            Repeater {
                                id: advisories
                                model: ControlledFlight.diagnosticModel
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "ctrlDiagnostic"
                                    Layout.bottomMargin: Metrics.spacing.xs
                                    text: message
                                    color: tone === "warning" || tone === "error" ? Theme.warning : Theme.textMuted
                                }
                            }
                            RFSectionLabel {
                                Layout.topMargin: Metrics.spacing.m
                                text: ControlledFlight.selectedLabel
                                visible: ControlledFlight.selectedFlown
                            }
                            QuantityRows { model: ControlledFlight.runRowModel }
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
                                model: ControlledFlight.equationModel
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
                                        equation: Notation.rich(eq.equation)
                                    }
                                    Note { text: Notation.rich(eq.source); textFormat: Notation.textFormat(eq.source) }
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
                            RFSectionLabel { text: "What the controlled flight assumes" }
                            Repeater {
                                model: ControlledFlight.assumptionModel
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

    // ---- the flight player: moves a stored frame index, computes nothing ----
    readonly property real playMs: Math.max(6000, Math.min(20000, ControlledFlight.duration * 400))
    property real playhead: 0
    onPlayheadChanged: ControlledFlight.setFrame(Math.round(playhead))
    NumberAnimation {
        id: player
        target: page
        property: "playhead"
        to: Math.max(0, ControlledFlight.frameCount - 1)
        easing.type: Easing.Linear
    }
    Connections {
        target: ControlledFlight
        function onResultChanged() {
            if (!player.running) page.playhead = ControlledFlight.frameIndex
        }
    }
}
