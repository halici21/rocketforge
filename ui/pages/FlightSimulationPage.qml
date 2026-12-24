import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * Flight Simulation - the flight of the vehicle Vehicle Stability holds,
 * from the pad to apogee, with the drag build-up, wind and turbulence: in
 * the pitch plane (3-DOF, AER-6a) or in six degrees of freedom with a
 * launch azimuth, a wind direction and canted fins (6-DOF, AER-6b).
 *
 * Nothing is computed until Compute is pressed; changing the vehicle or an
 * input marks the result stale. Every number comes from the
 * FlightSimulation controller.
 *
 * Motion (scene graph, no timers in Canvas):
 *  - the trajectory view moves a marker along the stored path at the stored
 *    attitude θ(t);
 *  - the attitude view turns the vehicle about its CG by θ(t) and shows the
 *    air-relative velocity, the wind and the normal force of that frame;
 *  - in 6-DOF a ground track shows the path from above, and a rear view
 *    turns the fins by the roll angle of the frame.
 * The path and hull Canvases repaint only on a new result, theme or size.
 */
Item {
    id: page

    signal workspaceRequested(int index)
    property int section: 0
    property bool stretch: false
    property bool topView: false
    readonly property var track: FlightSimulation.groundTrack

    readonly property var traj: FlightSimulation.trajectory
    readonly property var view: FlightSimulation.drawing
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
            objectName: "flightRow_" + key
            readonly property bool wide: qrow.rowValue.length > 16
            Layout.fillWidth: true
            implicitHeight: wide ? 42 : 24
            HoverHandler { id: qHover }
            RFTooltip { visible: qHover.hovered && qrow.note !== ""; text: qrow.note }
            Text {
                anchors.left: parent.left
                y: qrow.wide ? 3 : (parent.height - height) / 2
                width: qrow.wide ? parent.width : parent.width * 0.55
                text: Notation.rich(qrow.label)
                textFormat: Notation.textFormat(qrow.label)
                color: Theme.textSecondary
                font.family: Typography.sans
                font.pixelSize: Typography.meta
                elide: Text.ElideRight
            }
            Text {
                objectName: "flightValue_" + qrow.key
                anchors.right: parent.right
                anchors.rightMargin: 44
                y: qrow.wide ? parent.height - height - 3 : (parent.height - height) / 2
                width: qrow.wide ? parent.width - 44 : parent.width * 0.45 - 48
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
                width: 40
                text: qrow.unit
                color: Theme.textMuted
                font.family: Typography.sans
                font.pixelSize: Typography.meta
            }
        }
    }

    component Input: RFNumberField {
        required property string key
        objectName: "flight_" + key
        Layout.fillWidth: false
        Layout.preferredWidth: 104
        text: FlightSimulation.inputValues[key] || ""
        onEdited: FlightSimulation.setInput(key, text)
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

    component Chart: RFPanel {
        id: chartPanel
        property alias series: chart.series
        property alias yLabel: chart.yLabel
        property alias xLabel: chart.xLabel
        property alias guides: chart.guides
        property alias chartName: chart.objectName
        property var legend: []
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredWidth: 100
        // equal rows whatever a legend adds
        Layout.preferredHeight: 100
        Layout.minimumHeight: 170
        RFLineChart {
            id: chart
            Layout.fillWidth: true
            Layout.fillHeight: true
            logScale: false
            xLabel: "Time  t  [s]"
        }
        Flow {
            Layout.fillWidth: true
            visible: chartPanel.legend.length > 0
            spacing: Metrics.spacing.m
            Repeater {
                model: chartPanel.legend
                delegate: Text {
                    required property var modelData
                    text: (modelData.dashed ? "╌ " : "— ") + modelData.label
                    color: modelData.color
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "Flight Simulation"
            subtitle: "The vehicle flown from the pad to apogee: thrust, drag build-up, gravity, wind and gusts, and the attitude it holds"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: (FlightSimulation.modelIndex === 1 ? "6-DOF" : "3-DOF pitch plane") + " · pad to apogee · RK4"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "flightStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: FlightSimulation.statusLabel
                        tone: FlightSimulation.statusTone
                    }
                }
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !FlightSimulation.hasVehicle
            tag: "AER-6a"
            title: "No vehicle yet"
            body: FlightSimulation.upstreamMessage
        }
        RFButton {
            visible: !FlightSimulation.hasVehicle
            text: "Open Vehicle Stability"
            onClicked: page.workspaceRequested(Navigation.indexOfKey("vehiclestability"))
        }

        // ---- stated inputs ---------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            visible: FlightSimulation.hasVehicle
            spacing: Metrics.spacing.m
            RFSegmentedControl {
                objectName: "flightModel"
                Layout.preferredWidth: 200
                model: ["3-DOF plane", "6-DOF"]
                currentIndex: FlightSimulation.modelIndex
                onSelected: function (index) { FlightSimulation.setModel(index) }
            }
            RFSegmentedControl {
                objectName: "flightSource"
                Layout.preferredWidth: 240
                model: ["Drag estimate", "Stated table"]
                currentIndex: FlightSimulation.sourceIndex
                onSelected: function (index) { FlightSimulation.setSource(index) }
            }
            Input { key: "site_altitude"; label: "Site altitude"; unit: "m"; step: 100; decimals: 0 }
            Input { key: "rail_length"; label: "Rail length"; unit: "m"; step: 0.5; decimals: 2 }
            Input { key: "rail_elevation_deg"; label: "Rail elevation"; unit: "°"; step: 1; decimals: 1 }
            Input { key: "wind_speed"; label: "Wind  U (+x)"; unit: "m/s"; step: 0.5; decimals: 1 }
            Input { key: "turbulence_pct"; label: "Turbulence  I_u"; unit: "%"; step: 1; decimals: 1 }
            Input { key: "seed"; label: "Gust seed"; unit: ""; step: 1; decimals: 0 }
            Item { Layout.fillWidth: true }
            RFButton {
                objectName: "flightCompute"
                Layout.alignment: Qt.AlignBottom
                text: "Compute"
                variant: "primary"
                enabled: FlightSimulation.canCompute
                onClicked: FlightSimulation.compute()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: FlightSimulation.hasVehicle
            spacing: Metrics.spacing.m
            RFComboBox {
                objectName: "flightRoughnessPreset"
                visible: FlightSimulation.sourceIndex === 0
                Layout.preferredWidth: 280
                label: "Surface (OpenRocket Table 3.2)"
                model: FlightSimulation.roughnessPresets
                currentIndex: FlightSimulation.roughnessPresetIndex
                onActivated: function (index) { FlightSimulation.setRoughnessPreset(index) }
            }
            Input {
                visible: FlightSimulation.sourceIndex === 0
                key: "roughness_um"; label: "Roughness  R_s"; unit: "µm"; step: 1; decimals: 1
            }
            RFSegmentedControl {
                objectName: "flightProfile"
                visible: FlightSimulation.sourceIndex === 0
                Layout.preferredWidth: 240
                model: ["Square", "Rounded", "Airfoil"]
                currentIndex: FlightSimulation.profileIndex
                onSelected: function (index) { FlightSimulation.setProfile(index) }
            }
            Input { key: "nozzle_exit_mm"; label: "Nozzle exit  d_e"; unit: "mm"; step: 1; decimals: 1
                    enabled: !FlightSimulation.conceptInUse }
            Input { key: "thrust_reference_kpa"; label: "Curve ambient  p_ref"; unit: "kPa"; step: 1; decimals: 2
                    enabled: !FlightSimulation.conceptInUse }
            Input { key: "jet_damping"; label: "Thrust damping  C_da"; unit: "N·m·s"; step: 0.1; decimals: 3 }
            Note {
                text: FlightSimulation.message !== "" ? FlightSimulation.message
                      : FlightSimulation.inputHint !== "" ? FlightSimulation.inputHint
                      : FlightSimulation.conceptInUse
                        ? "The motor is an engine concept: d_e and p_ref are the concept's nozzle exit and "
                          + "design ambient, and thrust follows F + (p_ref − p_a) A_e with altitude."
                      : FlightSimulation.sourceIndex === 0
                        ? "The estimate ends at M 0.8 for a Haack, power or parabolic nose and before M 1 for "
                          + "any vehicle. State d_e and p_ref for the altitude gain of thrust; the table is in the Aero table tab."
                        : "Edit the stated table in the Aero table tab. It must start at M = 0; the flight stops at its last row."
            }
        }

        RowLayout {
            Layout.fillWidth: true
            visible: FlightSimulation.hasVehicle && FlightSimulation.modelIndex === 1
            spacing: Metrics.spacing.m
            Input { key: "launch_azimuth_deg"; label: "Launch azimuth  ψ"; unit: "°"; step: 5; decimals: 1 }
            Input { key: "wind_from_deg"; label: "Wind from"; unit: "°"; step: 15; decimals: 0 }
            Input { key: "fin_cant_deg"; label: "Tail fin cant  δ_f"; unit: "°"; step: 0.5; decimals: 2 }
            Input { key: "roll_inertia"; label: "Roll inertia  I_x"; unit: "kg·m²"; step: 0.0001; decimals: 5 }
            Note {
                text: "Azimuths clockwise from north. Wind from: the direction it blows from; empty means "
                      + "along the launch azimuth with the signed U above. Cant rolls the vehicle (+p). "
                      + "Without I_x the fins' own roll inertia is used: a lower bound."
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: FlightSimulation.hasVehicle && !FlightSimulation.hasFlight
            title: FlightSimulation.hasResult ? "Refused" : "Not computed yet"
            body: FlightSimulation.hasResult
                  ? "The inputs are outside the model. The advisories on the right say why."
                  : "Press Compute. The page then flies the vehicle from the pad to apogee and plays the flight."
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: FlightSimulation.hasVehicle && FlightSimulation.hasResult
            spacing: Metrics.spacing.m

            Flickable {
                id: leftScroll
                objectName: "flightScroll"
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: FlightSimulation.hasFlight
                clip: true
                contentWidth: width
                contentHeight: leftColumn.height
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: RFScrollBar {}

            // below 720 px the column scrolls instead of crushing the charts
            ColumnLayout {
                id: leftColumn
                width: leftScroll.width
                height: Math.max(leftScroll.height, 720)
                spacing: Metrics.spacing.m

                RFPanel {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 280
                    title: "The flight · trajectory to scale and the attitude of the shown frame"

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: Metrics.spacing.m

                        // ---- trajectory, equal scales ---------------------
                        // ---- ground track, 6-DOF: east and north on one scale ----
                        Item {
                            id: trackView
                            objectName: "flightGroundTrack"
                            visible: FlightSimulation.sixDof && page.topView
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 3
                            clip: true
                            readonly property real pad: 34
                            readonly property real spanE: Math.max(1, (page.track.xMax || 0) - (page.track.xMin || 0))
                            readonly property real spanN: Math.max(1, (page.track.zMax || 0) - (page.track.zMin || 0))
                            readonly property real k: Math.min((width - 2 * pad) / spanE, (height - 2 * pad) / spanN)
                            readonly property real ox: (width - k * spanE) / 2 - k * (page.track.xMin || 0)
                            readonly property real oy: (height + k * spanN) / 2 + k * (page.track.zMin || 0)
                            function se(e) { return ox + k * e }
                            function sn(n) { return oy - k * n }
                            Canvas {
                                anchors.fill: parent
                                property var path: page.track.path
                                property real k: trackView.k
                                property real ox: trackView.ox
                                property real oy: trackView.oy
                                property color line: Theme.accent
                                onPathChanged: requestPaint()
                                onKChanged: requestPaint()
                                onOxChanged: requestPaint()
                                onOyChanged: requestPaint()
                                onLineChanged: requestPaint()
                                onPaint: {
                                    var ctx = getContext("2d")
                                    ctx.reset()
                                    if (path === undefined || path.length < 2) return
                                    ctx.strokeStyle = line
                                    ctx.lineWidth = 2
                                    ctx.beginPath()
                                    for (var i = 0; i < path.length; ++i) {
                                        var qx = trackView.se(path[i].x), qy = trackView.sn(path[i].z)
                                        if (i === 0) ctx.moveTo(qx, qy); else ctx.lineTo(qx, qy)
                                    }
                                    ctx.stroke()
                                }
                            }
                            Rectangle {   // the pad
                                id: padDot
                                x: trackView.se(0) - 5; y: trackView.sn(0) - 5
                                width: 10; height: 10; radius: 5
                                color: Theme.textSecondary
                            }
                            Text {
                                x: padDot.x + 14; y: padDot.y - 4
                                text: "pad"
                                color: Theme.textSecondary
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            Rectangle {   // the vehicle seen from above
                                objectName: "flightTrackMarker"
                                x: trackView.se(FlightSimulation.frameEast) - 5
                                y: trackView.sn(FlightSimulation.frameNorth) - 5
                                width: 10; height: 10; radius: 5
                                color: Theme.text
                            }
                            // the wind, blowing from its stated azimuth
                            Text {
                                visible: page.track.windFrom !== undefined
                                x: trackView.width - 50 - width / 2; y: 88
                                text: "wind from " + page.deg(page.track.windFrom || 0).toFixed(0) + "°"
                                color: Theme.accent
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            Arrow {
                                visible: page.track.windFrom !== undefined
                                readonly property real a: page.track.windFrom || 0
                                x1: trackView.width - 50 + 30 * Math.sin(a)
                                y1: 50 - 30 * Math.cos(a)
                                x2: trackView.width - 50 - 30 * Math.sin(a)
                                y2: 50 + 30 * Math.cos(a)
                                color: Theme.accent
                            }
                            Text {
                                x: 8; y: 6
                                text: "seen from above · north up · east " + (page.track.xMin || 0).toFixed(0)
                                      + " to " + (page.track.xMax || 0).toFixed(0) + " m · north "
                                      + (page.track.zMin || 0).toFixed(0) + " to " + (page.track.zMax || 0).toFixed(0) + " m"
                                color: Theme.textMuted
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                        }

                        Item {
                            id: trajView
                            objectName: "flightTrajectory"
                            visible: !(FlightSimulation.sixDof && page.topView)
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 3
                            clip: true
                            readonly property real pad: 34
                            // room beside the path for the longest event label, "Maximum q", on either side
                            readonly property real padX: 76
                            readonly property real spanX: Math.max(1, (page.traj.xMax || 0) - (page.traj.xMin || 0))
                            readonly property real spanZ: Math.max(1, page.traj.zMax || 1)
                            readonly property real k: Math.min((width - 2 * padX) / spanX, (height - 2 * pad) / spanZ)
                            // one scale both ways unless the reader stretches the downrange axis
                            readonly property real kx: page.stretch ? (width - 2 * padX) / spanX : k
                            readonly property real kz: page.stretch ? (height - 2 * pad) / spanZ : k
                            readonly property real ox: (width - kx * spanX) / 2 - kx * (page.traj.xMin || 0)
                            readonly property real oy: height - pad
                            function sx(x) { return ox + kx * x }
                            function sz(z) { return oy - kz * z }

                            Canvas {
                                anchors.fill: parent
                                property var path: page.traj.path
                                property real kx: trajView.kx
                                property real kz: trajView.kz
                                property real ox: trajView.ox
                                property color line: Theme.accent
                                property color ground: Theme.axisLine
                                onPathChanged: requestPaint()
                                onKxChanged: requestPaint()
                                onKzChanged: requestPaint()
                                onOxChanged: requestPaint()
                                onLineChanged: requestPaint()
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
                                    if (path === undefined || path.length < 2) return
                                    ctx.strokeStyle = line
                                    ctx.lineWidth = 2
                                    ctx.beginPath()
                                    for (var i = 0; i < path.length; ++i) {
                                        var qx = trajView.sx(path[i].x), qy = trajView.sz(path[i].z)
                                        if (i === 0) ctx.moveTo(qx, qy); else ctx.lineTo(qx, qy)
                                    }
                                    ctx.stroke()
                                }
                            }
                            // the pad
                            Rectangle {
                                x: trajView.sx(0) - 6; y: trajView.oy - 2
                                width: 12; height: 4
                                color: Theme.textSecondary
                            }
                            // event markers
                            Repeater {
                                model: page.traj.events || []
                                delegate: Item {
                                    required property var modelData
                                    objectName: "flightEventMarker"
                                    x: trajView.sx(modelData.x)
                                    y: trajView.sz(modelData.z)
                                    Rectangle {
                                        x: -4; y: -4; width: 8; height: 8; radius: 4
                                        color: Theme.surface
                                        border.width: 1.5
                                        border.color: Theme.textSecondary
                                    }
                                    Text {
                                        objectName: "flightEventLabel"
                                        x: modelData.left ? -width - 7 : 7
                                        y: -height / 2
                                        text: modelData.label
                                        color: Theme.textSecondary
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                    }
                                }
                            }
                            // the vehicle on its path, at its attitude
                            Item {
                                id: marker
                                objectName: "flightMarker"
                                x: trajView.sx(FlightSimulation.frameX)
                                y: trajView.sz(FlightSimulation.frameZ)
                                rotation: 90 - page.deg(FlightSimulation.frameTheta)
                                Behavior on rotation { NumberAnimation { duration: 40 } }
                                Rectangle {   // flame, aft of the body
                                    visible: FlightSimulation.frameThrusting
                                    x: -2.5; y: 8; width: 5; height: 12; radius: 2.5
                                    gradient: Gradient {
                                        GradientStop { position: 0.0; color: Theme.warning }
                                        GradientStop { position: 1.0; color: "transparent" }
                                    }
                                }
                                Rectangle {
                                    x: -3; y: -12; width: 6; height: 20; radius: 3
                                    color: Theme.text
                                }
                            }
                            Text {
                                x: 8; y: 6
                                text: "altitude " + (page.traj.zMax || 0).toFixed(0) + " m · downrange "
                                      + (page.traj.xMin || 0).toFixed(0) + " to " + (page.traj.xMax || 0).toFixed(0)
                                      + (page.stretch ? " m · downrange stretched" : " m · one scale both ways")
                                color: Theme.textMuted
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            Text {
                                visible: page.traj.completed === false
                                x: trajView.sx(FlightSimulation.frameCount > 0 ? page.traj.path[page.traj.path.length - 1].x : 0) + 8
                                y: trajView.sz(FlightSimulation.frameCount > 0 ? page.traj.path[page.traj.path.length - 1].z : 0) - height
                                text: "stopped: outside the model"
                                color: Theme.warning
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                        }

                        // ---- attitude about the CG ------------------------
                        Item {
                            id: attView
                            objectName: "flightAttitude"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 2
                            clip: true
                            readonly property real cx: width / 2
                            readonly property real cy: height / 2
                            readonly property real s: (page.view.length || 0) > 0
                                ? 0.78 * Math.min(width, height) / page.view.length : 0
                            // nose to the right: station x maps to cx + (x_cg − x) s
                            function bx(x) { return cx + (FlightSimulation.frameXcg - x) * s }

                            // the horizon
                            Rectangle { x: 8; y: attView.cy; width: attView.width - 16; height: 1; color: Theme.gridLine }

                            Item {
                                id: body
                                objectName: "flightBody"
                                anchors.fill: parent
                                transform: Rotation {
                                    origin.x: attView.cx
                                    origin.y: attView.cy
                                    // nose up is a counter-clockwise screen rotation
                                    angle: -page.deg(FlightSimulation.frameTheta)
                                    Behavior on angle { NumberAnimation { duration: 40 } }
                                }

                                // the hull, painted once per result with the nose at its right edge
                                Canvas {
                                    id: hull
                                    readonly property real len: (page.view.length || 0) * attView.s
                                    x: attView.cx - (page.view.length - FlightSimulation.frameXcg) * attView.s - 2
                                    y: attView.cy - height / 2
                                    width: len + 4
                                    height: 2 * (page.view.halfHeight || 0) * attView.s + 4
                                    property var shape: page.view
                                    property color lineColor: Theme.text
                                    property color fillColor: Theme.surfaceElevated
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
                                        function tx(x) { return 2 + (L - x) * s }
                                        for (var f = 0; f < shape.fins.length; ++f) {
                                            var fin = shape.fins[f]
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
                                                ctx.strokeStyle = lineColor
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
                                // exhaust while the motor burns
                                Rectangle {
                                    objectName: "flightPlume"
                                    visible: FlightSimulation.frameThrusting
                                    x: attView.bx(page.view.length || 0) - width
                                    y: attView.cy - height / 2
                                    width: 70; height: 8; radius: 3
                                    gradient: Gradient {
                                        orientation: Gradient.Horizontal
                                        GradientStop { position: 0.0; color: "transparent" }
                                        GradientStop { position: 1.0; color: Theme.warning }
                                    }
                                }
                                // normal force at the CP, along the body normal
                                Arrow {
                                    objectName: "flightNormalArrow"
                                    readonly property real ax: attView.bx(FlightSimulation.frameXcp)
                                    x1: ax; y1: attView.cy
                                    x2: ax; y2: attView.cy - 70 * FlightSimulation.frameNormalShare
                                    color: Theme.textSecondary
                                }
                                Rectangle {   // the CP
                                    x: attView.bx(FlightSimulation.frameXcp) - 5
                                    y: attView.cy - 5
                                    width: 10; height: 10; radius: 5
                                    color: "transparent"
                                    border.width: 2
                                    border.color: Theme.textSecondary
                                }
                                Text {
                                    x: attView.bx(FlightSimulation.frameXcp) - width / 2
                                    y: attView.cy + 8
                                    text: "CP"
                                    color: Theme.textSecondary
                                    font.family: Typography.sans
                                    font.pixelSize: Typography.meta
                                }
                            }

                            // air-relative velocity of the vehicle, at γ
                            Arrow {
                                id: velocity
                                objectName: "flightVelocityArrow"
                                readonly property real reach: Math.min(attView.width, attView.height) * 0.42
                                x1: attView.cx; y1: attView.cy
                                x2: attView.cx + reach * Math.cos(FlightSimulation.frameGamma)
                                y2: attView.cy - reach * Math.sin(FlightSimulation.frameGamma)
                                color: Theme.success
                            }
                            Text {
                                x: Math.min(attView.width - width - 4, velocity.x2 + 6)
                                y: Math.max(4, velocity.y2 - height - 2)
                                text: "V (air)"
                                color: Theme.success
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            // the wind of this frame, horizontal
                            Arrow {
                                objectName: "flightWindArrow"
                                x1: attView.cx - 40 * FlightSimulation.frameWindShare
                                y1: attView.height - 22
                                x2: attView.cx + 40 * FlightSimulation.frameWindShare
                                y2: attView.height - 22
                                color: Theme.accent
                            }
                            Text {
                                // the Arrow above hides itself below 3 px; so does its label
                                visible: 80 * Math.abs(FlightSimulation.frameWindShare) > 3
                                x: attView.cx + 46; y: attView.height - 22 - height / 2
                                text: FlightSimulation.sixDof ? "wind along ψ" : "wind"
                                color: Theme.accent
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            Rectangle {   // the CG, the rotation centre
                                objectName: "flightCg"
                                width: 14; height: 14; radius: 7
                                x: attView.cx - 7
                                y: attView.cy - 7
                                color: Theme.surface
                                border.width: 2
                                border.color: Theme.text
                            }
                            Text {
                                x: 8; y: 6
                                width: attView.width - 16
                                text: "θ " + page.deg(FlightSimulation.frameTheta).toFixed(1) + "° · α "
                                      + page.deg(FlightSimulation.frameAlpha).toFixed(2) + "°"
                                      + (FlightSimulation.frameOnRail ? " · on the rail" : "")
                                color: Theme.textSecondary
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                            }
                        }
                        // rear view, 6-DOF: the body from behind, turned by the roll angle
                        Item {
                            id: rear
                            objectName: "flightRearView"
                            visible: FlightSimulation.sixDof
                            Layout.preferredWidth: 96
                            Layout.fillHeight: true
                            readonly property real disc: Math.max(0, Math.min(84, width - 8, height - 40))
                            readonly property real cy: (height - 32) / 2
                            readonly property var spec: (page.view.rear || []).length > 0
                                                         ? page.view.rear[page.view.rear.length - 1] : ({})
                            readonly property real scale: disc / 2 / Math.max(1e-9, (page.view.radius || 0) + (spec.span || 0))
                            Rectangle {
                                x: rear.width / 2 - width / 2
                                y: rear.cy - height / 2
                                width: 2 * (page.view.radius || 0) * rear.scale
                                height: width; radius: width / 2
                                color: Theme.surfaceElevated
                                border.width: 1.2
                                border.color: Theme.text
                            }
                            Repeater {
                                model: rear.spec.count || 0
                                delegate: Rectangle {
                                    required property int index
                                    width: (rear.spec.span || 0) * rear.scale
                                    height: 3
                                    x: rear.width / 2 + (page.view.radius || 0) * rear.scale
                                    y: rear.cy - 1.5
                                    color: Theme.accent
                                    transform: Rotation {
                                        origin.x: -(page.view.radius || 0) * rear.scale
                                        origin.y: 1.5
                                        angle: index * 360 / (rear.spec.count || 1)
                                               + page.deg(FlightSimulation.frameRoll)
                                    }
                                }
                            }
                            Text {
                                anchors.bottom: parent.bottom
                                anchors.horizontalCenter: parent.horizontalCenter
                                horizontalAlignment: Text.AlignHCenter
                                text: "from behind\nroll " + page.deg(FlightSimulation.frameRoll).toFixed(0) + "°"
                                color: Theme.textMuted
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                        }
                    }

                    Note {
                        text: "Left: the path; the marker flies at the attitude θ. Right: the vehicle turns about "
                              + "its CG; the grey arrow is this frame's normal force, on one scale over the flight, "
                              + "and pushes the tail back toward the air flow (weathercocking)."
                    }
                    Text {
                        objectName: "flightFrameLabel"
                        Layout.fillWidth: true
                        text: FlightSimulation.frameLabel
                        color: Theme.textSecondary
                        font.family: Typography.mono
                        font.pixelSize: Typography.meta
                        elide: Text.ElideRight
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Metrics.spacing.s
                        RFButton {
                            objectName: "flightPlay"
                            text: player.running ? "Pause" : "Play flight"
                            onClicked: {
                                if (player.running) { player.stop(); return }
                                if (FlightSimulation.frameIndex >= FlightSimulation.frameCount - 1)
                                    page.playhead = 0
                                player.from = page.playhead
                                player.duration = page.playMs * (1 - page.playhead
                                                                 / Math.max(1, FlightSimulation.frameCount - 1))
                                player.start()
                            }
                        }
                        RFToggle {
                            objectName: "flightTopView"
                            visible: FlightSimulation.sixDof
                            text: "Ground track"
                            checked: page.topView
                            onToggled: page.topView = checked
                        }
                        RFToggle {
                            objectName: "flightStretch"
                            text: "Stretch downrange"
                            checked: page.stretch
                            onToggled: page.stretch = checked
                        }
                        Slider {
                            objectName: "flightScrub"
                            Layout.fillWidth: true
                            from: 0
                            to: Math.max(0, FlightSimulation.frameCount - 1)
                            stepSize: 1
                            value: FlightSimulation.frameIndex
                            onMoved: { player.stop(); page.playhead = value }
                        }
                        Text {
                            text: "plays " + FlightSimulation.duration.toPrecision(3) + " s in "
                                  + (page.playMs / 1000).toFixed(0) + " s"
                            color: Theme.textMuted
                            font.family: Typography.sans
                            font.pixelSize: Typography.meta
                        }
                    }
                }

                GridLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 380
                    columns: 3
                    rowSpacing: Metrics.spacing.m
                    columnSpacing: Metrics.spacing.m

                    Chart {
                        title: "Altitude above the site"
                        chartName: "flightAltitudeChart"
                        yLabel: "h [m]"
                        series: page.tinted(FlightSimulation.altitudeCurve, Theme.accent)
                        guides: FlightSimulation.eventGuides
                    }
                    Chart {
                        title: "Air speed"
                        chartName: "flightSpeedChart"
                        yLabel: "V [m/s]"
                        series: page.tinted(FlightSimulation.speedCurve, Theme.accent)
                        guides: FlightSimulation.eventGuides
                    }
                    Chart {
                        title: "Dynamic pressure"
                        chartName: "flightQChart"
                        yLabel: "q [kPa]"
                        series: page.tinted(FlightSimulation.qCurve, Theme.accent)
                        guides: FlightSimulation.eventGuides
                    }
                    Chart {
                        title: FlightSimulation.sixDof ? "Angle of attack α and sideslip β, rail exit to q < 1 % of its peak"
                                                       : "Angle of attack, rail exit to q < 1 % of its peak"
                        chartName: "flightAlphaChart"
                        yLabel: FlightSimulation.sixDof ? "α, β [°]" : "α [°]"
                        series: FlightSimulation.sixDof ? page.stacked(FlightSimulation.alphaCurve)
                                                        : page.tinted(FlightSimulation.alphaCurve, Theme.textSecondary)
                        legend: FlightSimulation.sixDof ? page.stacked(FlightSimulation.alphaCurve) : []
                        guides: FlightSimulation.eventGuides.concat([
                            { value: 10, axis: "y", label: "10°" }, { value: -10, axis: "y", label: "−10°" }])
                    }
                    Chart {
                        title: FlightSimulation.sixDof ? "Roll rate" : "Static margin"
                        chartName: "flightMarginChart"
                        yLabel: FlightSimulation.sixDof ? "p [°/s]" : "(X_CP − X_CG)/d [cal]"
                        series: FlightSimulation.sixDof ? page.tinted(FlightSimulation.rollCurve, Theme.success)
                                                        : page.tinted(FlightSimulation.marginCurve, Theme.success)
                        guides: FlightSimulation.sixDof ? FlightSimulation.eventGuides
                                : FlightSimulation.eventGuides.concat([{ value: 0, axis: "y", label: "neutral" }])
                    }
                    Chart {
                        title: FlightSimulation.sourceIndex === 0 ? "Zero-angle drag build-up, at the site"
                                                                  : "Zero-angle drag, stated"
                        chartName: "flightDragChart"
                        xLabel: "Mach number"
                        yLabel: "C_D0"
                        series: page.stacked(FlightSimulation.dragCurve)
                        legend: FlightSimulation.sourceIndex === 0 ? page.stacked(FlightSimulation.dragCurve) : []
                        guides: []
                    }
                }
            }
            }

            // ---- teaching layer -----------------------------------------
            RFPanel {
                Layout.preferredWidth: 460
                Layout.fillHeight: true
                title: "Teaching layer"

                RFSegmentedControl {
                    Layout.fillWidth: true
                    model: ["Results", "Equations", "Assumptions", "Aero table"]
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
                            RFSectionLabel { text: "Advisories"; visible: FlightSimulation.diagnosticModel.count > 0 }
                            Repeater {
                                model: FlightSimulation.diagnosticModel
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "flightDiagnostic"
                                    text: message
                                    color: tone === "warning" || tone === "error" ? Theme.warning : Theme.textMuted
                                }
                            }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "The flight"; visible: FlightSimulation.hasFlight }
                            QuantityRows { model: FlightSimulation.summaryModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Events · time · altitude · air speed"; visible: FlightSimulation.hasFlight }
                            QuantityRows { model: FlightSimulation.eventModel }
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
                                model: FlightSimulation.equationModel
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
                            RFSectionLabel { text: "What the flight model assumes" }
                            Repeater {
                                model: FlightSimulation.assumptionModel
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

                    ColumnLayout {
                        spacing: Metrics.spacing.s
                        Note {
                            text: FlightSimulation.sourceIndex === 1
                                  ? "One row per line: M  C_D0  C_Nα [1/rad]  X_CP [m from the nose]. The first row is "
                                    + "M = 0; Mach rises row by row; text after # is a comment."
                                  : "The drag estimate is in use. Choose Stated table above to fly on this table "
                                    + "(wind-tunnel, CFD or a published data set)."
                        }
                        Note {
                            visible: !FlightSimulation.tableReadable
                            text: "A line does not hold four numbers."
                            color: Theme.warning
                        }
                        ScrollView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            TextArea {
                                objectName: "flightTable"
                                text: FlightSimulation.tableText
                                enabled: FlightSimulation.sourceIndex === 1
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                                color: Theme.text
                                placeholderText: "0  0.40  10.0  0.95"
                                background: Rectangle {
                                    color: Theme.surfaceSunken
                                    border.width: 1
                                    border.color: Theme.controlBorder
                                    radius: 4
                                }
                                onEditingFinished: FlightSimulation.setTable(text)
                            }
                        }
                    }
                }
            }
        }
    }

    // Series colours; the data stay as the controller published them.
    function tinted(list, color) {
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push({ points: list[i].points, label: list[i].label, dashed: list[i].dashed, color: color })
        return out
    }
    function stacked(list) {
        var colors = [Theme.textMuted, Theme.textSecondary, Theme.warning, Theme.success, Theme.accent]
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push({ points: list[i].points, label: list[i].label, dashed: list[i].dashed,
                       color: list.length === 1 ? Theme.accent : colors[i % colors.length] })
        return out
    }

    // ---- the flight player: moves a stored frame index, computes nothing ----
    readonly property real playMs: Math.max(6000, Math.min(20000, FlightSimulation.duration * 250))
    property real playhead: 0
    onPlayheadChanged: FlightSimulation.setFrame(Math.round(playhead))
    NumberAnimation {
        id: player
        target: page
        property: "playhead"
        to: Math.max(0, FlightSimulation.frameCount - 1)
        easing.type: Easing.Linear
    }
    Connections {
        target: FlightSimulation
        function onResultChanged() {
            if (!player.running) page.playhead = FlightSimulation.frameIndex
        }
    }
}
