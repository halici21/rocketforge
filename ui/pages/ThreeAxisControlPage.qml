import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * Three-Axis Control - pitch, yaw and roll control inside the 6-DOF flight
 * (AER-9). Four flights of one launch, each with one controlled axis more.
 *
 * Nothing flies until Fly is pressed; the flights land one per event-loop
 * turn and Cancel keeps what has landed. Every number comes from the
 * ThreeAxisControl controller.
 *
 * Both body views are seen from behind, looking forward: right on the screen
 * is the right of the launch direction, and a positive roll turns clockwise.
 *
 * Motion (scene graph, no timers in Canvas):
 *  - the path view moves all vehicles at one time, height over drift;
 *  - the pointing view moves the nose against its command, fixed in space;
 *  - the rear view turns the body by its roll angle and draws at each panel
 *    the force its deflection makes, beside the commanded one.
 * The path and target Canvases repaint only on a new result, selection,
 * theme or size.
 *
 * Colour means the flight: grey none, gold pitch (dashed) and pitch with yaw
 * (solid), green all three. Charts of the chosen flight colour its axes
 * instead: gold pitch, green yaw, plain roll; their legends name them.
 */
Item {
    id: page

    signal workspaceRequested(int index)
    property int section: 0
    property bool stretch: true
    property bool showAlone: false

    readonly property var traj: ThreeAxisControl.trajectory
    readonly property var view: ThreeAxisControl.drawing
    readonly property var frame: ThreeAxisControl.frame   // read once per frame
    readonly property var trail: ThreeAxisControl.trail
    readonly property string selected: ThreeAxisControl.selectedKey
    readonly property bool fins: view.fins === true
    readonly property var modeKeys: ["none", "pitch", "pitch_yaw", "three_axis"]
    // Qt's software renderer draws a Shape that is scrolled wholly out of its clip, so the
    // Shapes of the flight views hide themselves then. The hardware renderers clip them.
    readonly property bool viewsInSight: leftScroll.contentY < flightPanel.height - 110
    function deg(rad) { return (rad || 0) * 180 / Math.PI }

    function runColor(key) {
        return key === "pitch" || key === "pitch_yaw" ? Theme.accent
             : key === "three_axis" ? Theme.success : Theme.textMuted
    }
    function runDashed(key) { return key === "pitch" }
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
    // the axes of one flight: pitch gold, yaw green, roll plain
    function axisSeries(list) {
        var tints = [Theme.accent, Theme.success, Theme.text]
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push({ points: list[i].points, label: list[i].label, dashed: false,
                       color: tints[i % 3], width: 1.8 })
        return out
    }
    // panels 1 and 3 steer pitch, 2 and 4 yaw; the second of a pair is dashed
    function effectorSeries(list) {
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push({ points: list[i].points, label: list[i].label, dashed: i > 1,
                       color: i % 2 === 0 ? Theme.accent : Theme.success, width: 1.6 })
        return out
    }
    function couplingSeries(list) {
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push({ points: list[i].points, label: list[i].label, dashed: i === 0,
                       color: i === 0 ? Theme.error : page.runColor(page.selected), width: 2 })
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
            objectName: "axisRow_" + key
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
                objectName: "axisValue_" + qrow.key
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
        objectName: "axis_" + key
        Layout.fillWidth: false
        Layout.preferredWidth: 112
        text: ThreeAxisControl.inputValues[key] || ""
        onEdited: ThreeAxisControl.setInput(key, text)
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

    component Chart: RFPanel {
        id: chartPanel
        property alias series: chart.series
        property alias yLabel: chart.yLabel
        property alias guides: chart.guides
        property alias chartName: chart.objectName
        property alias xLabel: chart.xLabel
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
            title: "Three-Axis Control"
            subtitle: "A side wind and crooked fins push the vehicle out of its plane: what pitch, yaw and roll control each add"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "6-DOF · perfect sensors"
                              + (ThreeAxisControl.effectorLabel !== "" ? " · " + ThreeAxisControl.effectorLabel : "")
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "axisStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: ThreeAxisControl.statusLabel
                        tone: ThreeAxisControl.statusTone
                    }
                }
            }
        }

        // ---- what is missing upstream ------------------------------------
        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !ThreeAxisControl.ready && !ThreeAxisControl.hasResult
            tag: "AER-9"
            title: ThreeAxisControl.hasVehicle ? "A step before this one is missing" : "No vehicle yet"
            body: ThreeAxisControl.upstreamMessage
        }
        Note {
            visible: !ThreeAxisControl.ready && ThreeAxisControl.hasResult
            text: ThreeAxisControl.upstreamMessage
            color: Theme.warning
        }
        RowLayout {
            visible: !ThreeAxisControl.ready
            spacing: Metrics.spacing.s
            RFButton {
                objectName: "axisUpstream"
                visible: ThreeAxisControl.canComputeUpstream
                text: "Compute the missing steps"
                variant: "primary"
                onClicked: ThreeAxisControl.computeUpstream()
            }
            RFButton {
                objectName: "axisOpenUpstream"
                visible: ThreeAxisControl.upstreamPage !== ""
                text: "Open " + (Navigation.indexOfKey(ThreeAxisControl.upstreamPage) >= 0
                                 ? Navigation.items[Navigation.indexOfKey(ThreeAxisControl.upstreamPage)].label : "")
                onClicked: page.workspaceRequested(Navigation.indexOfKey(ThreeAxisControl.upstreamPage))
            }
            Note { text: ThreeAxisControl.ready ? "" : ThreeAxisControl.message }
        }

        // ---- the disturbances and the roll controller --------------------
        RowLayout {
            Layout.fillWidth: true
            visible: ThreeAxisControl.ready || ThreeAxisControl.hasResult
            spacing: Metrics.spacing.s
            Input { key: "wind_from_deg"; label: "Wind from"; unit: "°"; step: 15; decimals: 0 }
            Input { key: "cant_deg"; label: "Fins crooked by"; unit: "°"; step: 0.1; decimals: 2 }
            Input { key: "roll_inertia"; label: "Roll inertia  I_x"; unit: "kg·m²"; step: 0.0001; decimals: 5; Layout.preferredWidth: 138 }
            Input { visible: !rollNote.refused; key: "roll_kp"; label: "Roll  K_φ"; unit: ""; step: 0.005; decimals: 3 }
            Input { visible: !rollNote.refused; key: "roll_ki"; label: "Roll  K_i"; unit: "1/s"; step: 0.01; decimals: 3 }
            Input { visible: !rollNote.refused; key: "roll_kd"; label: "Roll  K_ω"; unit: "s"; step: 0.001; decimals: 4 }
            Input { visible: !rollNote.refused; key: "roll_limit_deg"; label: "Roll limit"; unit: "°"; step: 1; decimals: 1 }
            Caption {
                id: rollNote
                objectName: "axisRollNote"
                readonly property bool refused: ThreeAxisControl.rollRefusal !== ""
                readonly property string words: refused ? ThreeAxisControl.rollRefusal : ThreeAxisControl.rollHint
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignBottom
                text: Notation.rich(words)
                textFormat: Notation.textFormat(words)
                wrapMode: Text.WordWrap
                color: words.indexOf("unstable") >= 0 ? Theme.warning : Theme.textMuted
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: ThreeAxisControl.ready || ThreeAxisControl.hasResult
            spacing: Metrics.spacing.m
            Caption { text: "Law of pitch and yaw" }
            RFSegmentedControl {
                objectName: "axisLaw"
                Layout.preferredWidth: 330
                model: ThreeAxisControl.lawLabels
                currentIndex: ThreeAxisControl.lawIndex
                onSelected: function (index) { ThreeAxisControl.setLaw(index) }
            }
            Note {
                objectName: "axisHint"
                readonly property bool wrong: ThreeAxisControl.ready
                    && (ThreeAxisControl.message !== "" || ThreeAxisControl.inputHint !== "")
                text: ThreeAxisControl.ready && ThreeAxisControl.message !== "" ? ThreeAxisControl.message
                      : ThreeAxisControl.inputHint !== "" ? ThreeAxisControl.inputHint
                      : "90° is a wind from the right of the launch. The wind speed comes from Flight Simulation, "
                        + "the turn from Controlled Flight. The example values are illustrative."
                color: wrong ? Theme.warning : Theme.textMuted
            }
            RFButton {
                objectName: "axisFly"
                text: ThreeAxisControl.busy ? "Cancel" : "Fly"
                variant: ThreeAxisControl.busy ? "default" : "primary"
                enabled: ThreeAxisControl.busy || ThreeAxisControl.canRun
                onClicked: ThreeAxisControl.busy ? ThreeAxisControl.cancel() : ThreeAxisControl.run()
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: ThreeAxisControl.ready && !ThreeAxisControl.hasResult
            title: ThreeAxisControl.busy ? "Flying the airframe alone" : "Not flown yet"
            body: ThreeAxisControl.busy ? ""
                  : "Press Fly. The page flies one launch four times: the airframe alone, then with pitch, "
                    + "with pitch and yaw, and with pitch, yaw and roll control."
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: ThreeAxisControl.hasResult
            spacing: Metrics.spacing.m

            Flickable {
                id: leftScroll
                objectName: "axisScroll"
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
                    height: Math.max(leftScroll.height, 1270)
                    spacing: Metrics.spacing.m

                    RFPanel {
                        id: flightPanel
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 400
                        title: "Seen from behind · the flights together, and " + ThreeAxisControl.selectedLabel + " from close up"

                        RFSegmentedControl {
                            objectName: "axisSelect"
                            Layout.fillWidth: true
                            Layout.maximumWidth: 620
                            model: ["Airframe alone", "Pitch", "Pitch and yaw", "Pitch, yaw and roll"]
                            currentIndex: page.modeKeys.indexOf(page.selected)
                            onSelected: function (index) { ThreeAxisControl.select(page.modeKeys[index]) }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: Metrics.spacing.m

                            // ---- height over drift, all flights ---------------------
                            Item {
                                id: trajView
                                objectName: "axisTrajectory"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.preferredWidth: 1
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
                                        // straight up from the pad: no drift
                                        ctx.setLineDash([3, 4])
                                        ctx.beginPath()
                                        ctx.moveTo(trajView.sx(0), trajView.oy); ctx.lineTo(trajView.sx(0), 26)
                                        ctx.stroke()
                                        if (paths === undefined) return
                                        for (var r = 0; r < paths.length; ++r) {
                                            var pts = paths[r].points
                                            if (pts.length < 2) continue
                                            ctx.strokeStyle = page.runColor(paths[r].runKey)
                                            ctx.lineWidth = paths[r].runKey === selected ? 2.6 : 1.2
                                            ctx.setLineDash(page.runDashed(paths[r].runKey) ? [5, 4] : [])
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
                                Repeater {
                                    model: ThreeAxisControl.markerModel
                                    delegate: Item {
                                        id: vehicle
                                        required property string runKey
                                        required property real mx
                                        required property real mz
                                        required property bool thrusting
                                        objectName: "axisMarker_" + runKey
                                        z: runKey === page.selected ? 2 : 1
                                        x: trajView.sx(mx)
                                        y: trajView.sz(mz)
                                        Rectangle {
                                            anchors.centerIn: parent
                                            visible: vehicle.thrusting
                                            width: 18; height: 18; radius: 9
                                            color: "transparent"
                                            border.width: 2
                                            border.color: Theme.warning
                                        }
                                        Rectangle {
                                            anchors.centerIn: parent
                                            width: 10; height: 10; radius: 5
                                            color: page.runColor(vehicle.runKey)
                                            border.width: vehicle.runKey === page.selected ? 1 : 0
                                            border.color: Theme.text
                                        }
                                    }
                                }
                                Caption {
                                    x: 8; y: 6
                                    width: parent.width - 16
                                    text: "height " + (page.traj.zMax || 0).toFixed(0) + " m · drift "
                                          + (page.traj.xMin || 0).toFixed(0) + " to " + (page.traj.xMax || 0).toFixed(0)
                                          + " m"
                                    color: Theme.textMuted
                                    elide: Text.ElideRight
                                }
                                Caption {
                                    anchors.bottom: parent.bottom
                                    width: parent.width
                                    horizontalAlignment: Text.AlignHCenter
                                    text: "left  ·  drift  ·  right"
                                    color: Theme.textMuted
                                }
                            }

                            // ---- the nose against its command, fixed in space -------
                            Item {
                                id: target
                                objectName: "axisTarget"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.preferredWidth: 1
                                clip: true
                                readonly property real cx: width / 2
                                readonly property real cy: height / 2
                                readonly property real reach: Math.max(10, Math.min(width, height) / 2 - 30)
                                readonly property real ring: {
                                    var top = 0.1
                                    for (var i = 0; i < page.trail.length; ++i)
                                        top = Math.max(top, Math.hypot(page.trail[i].x, page.trail[i].y))
                                    var pow = Math.pow(10, Math.floor(Math.log(top / 3) / Math.LN10))
                                    var f = top / 3 / pow
                                    return pow * (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10)
                                }
                                readonly property real k: reach / (3 * ring)
                                Canvas {
                                    anchors.fill: parent
                                    property var trail: page.trail
                                    property real k: target.k
                                    property color grid: Theme.axisLine
                                    property color tint: page.runColor(page.selected)
                                    onTrailChanged: requestPaint()
                                    onKChanged: requestPaint()
                                    onGridChanged: requestPaint()
                                    onTintChanged: requestPaint()
                                    onWidthChanged: requestPaint()
                                    onHeightChanged: requestPaint()
                                    onPaint: {
                                        var ctx = getContext("2d")
                                        ctx.reset()
                                        ctx.lineWidth = 1
                                        ctx.strokeStyle = grid
                                        for (var r = 1; r <= 3; ++r) {
                                            ctx.beginPath()
                                            ctx.arc(target.cx, target.cy, target.reach * r / 3, 0, 2 * Math.PI)
                                            ctx.stroke()
                                        }
                                        ctx.beginPath()
                                        ctx.moveTo(target.cx - target.reach, target.cy); ctx.lineTo(target.cx + target.reach, target.cy)
                                        ctx.moveTo(target.cx, target.cy - target.reach); ctx.lineTo(target.cx, target.cy + target.reach)
                                        ctx.stroke()
                                        if (trail.length < 2) return
                                        ctx.strokeStyle = tint
                                        ctx.globalAlpha = 0.7
                                        ctx.lineWidth = 1.4
                                        ctx.beginPath()
                                        for (var i = 0; i < trail.length; ++i) {
                                            var qx = target.cx + k * trail[i].x, qy = target.cy - k * trail[i].y
                                            if (i === 0) ctx.moveTo(qx, qy); else ctx.lineTo(qx, qy)
                                        }
                                        ctx.stroke()
                                    }
                                }
                                Repeater {
                                    model: ThreeAxisControl.markerModel
                                    delegate: Rectangle {
                                        required property string runKey
                                        required property real nx
                                        required property real ny
                                        objectName: "axisNose_" + runKey
                                        // a nose outside the shown scale is left out
                                        visible: Math.hypot(nx, ny) * target.k < target.reach + 20
                                        z: runKey === page.selected ? 2 : 1
                                        width: runKey === page.selected ? 12 : 8
                                        height: width; radius: width / 2
                                        x: target.cx + target.k * nx - width / 2
                                        y: target.cy - target.k * ny - height / 2
                                        color: page.runColor(runKey)
                                        border.width: runKey === page.selected ? 1 : 0
                                        border.color: Theme.text
                                    }
                                }
                                Caption {
                                    objectName: "axisErrorLabel"
                                    x: 8; y: 6
                                    text: "nose off its command: "
                                          + (page.frame.onRail ? "on the rail" : page.deg(page.frame.error).toFixed(2) + "°")
                                }
                                Caption {
                                    anchors.bottom: parent.bottom
                                    width: parent.width
                                    horizontalAlignment: Text.AlignHCenter
                                    text: "rings every " + Number(target.ring.toPrecision(2)) + "° · centre: the command"
                                    color: Theme.textMuted
                                }
                            }

                            // ---- the body from behind -------------------------------
                            Item {
                                id: rear
                                objectName: "axisRear"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.preferredWidth: 1
                                clip: true
                                readonly property real cx: width / 2
                                readonly property real cy: height / 2
                                readonly property real room: Math.max(20, Math.min(width, height) / 2 - 44)
                                // body radius and panel span at one scale, as in the vehicle
                                readonly property real radius: room / (1 + (page.view.spanRatio || 1))
                                // the largest deflection of this flight fills the length of a bar
                                readonly property real fullBar: Math.max(1e-6, page.frame.fullBar || 0)
                                readonly property real forceLength: 0.6 * room
                                readonly property color tint: page.runColor(page.selected)

                                // up in space: the body's own mark turns away from it
                                Rectangle { x: rear.cx - 1; y: rear.cy - rear.room - 30; width: 2; height: 10; color: Theme.text }
                                Item {
                                    id: rolled
                                    objectName: "axisBody"
                                    x: rear.cx; y: rear.cy
                                    rotation: page.deg(page.frame.roll)
                                    Repeater {
                                        model: page.view.panelAngles || []
                                        delegate: Item {
                                            id: finItem
                                            required property real modelData
                                            required property int index
                                            readonly property bool steers: page.fins && page.frame.panels !== undefined
                                                                           && page.frame.panels.length === 4
                                            readonly property real now: steers ? page.frame.panels[index] : 0
                                            readonly property real goal: steers ? page.frame.wanted[index] : 0
                                            readonly property color pairColor: index % 2 === 0 ? Theme.accent : Theme.success
                                            readonly property real mid: -(rear.radius + rear.room) / 2
                                            objectName: "axisPanel_" + (index + 1)
                                            rotation: page.deg(modelData)   // panel 1 to the left, 2 up: clockwise
                                            Rectangle {
                                                x: -rear.room; y: -2.5
                                                width: rear.room - rear.radius; height: 5; radius: 2
                                                color: page.fins ? finItem.pairColor : Theme.surfaceElevated
                                                border.width: page.fins ? 0 : 1
                                                border.color: Theme.textSecondary
                                            }
                                            Rectangle {   // the force of the deflection, as a share of the limit
                                                id: push
                                                objectName: "axisPush_" + (finItem.index + 1)
                                                readonly property real size: rear.forceLength * finItem.now / rear.fullBar
                                                visible: Math.abs(size) > 1
                                                x: finItem.mid - 2; width: 4
                                                y: Math.min(0, -size); height: Math.abs(size)
                                                color: finItem.pairColor
                                                Rectangle {
                                                    width: 9; height: 9; radius: 1; rotation: 45
                                                    x: -2.5; y: push.size > 0 ? -4.5 : push.height - 4.5
                                                    color: finItem.pairColor
                                                }
                                            }
                                            Rectangle {   // where the controller wants it
                                                visible: page.fins && page.frame.active === true && page.selected !== "none"
                                                x: finItem.mid - 9; width: 18; height: 2
                                                y: -rear.forceLength * finItem.goal / rear.fullBar - 1
                                                color: Theme.text
                                            }
                                            Caption {
                                                visible: page.fins
                                                x: -rear.room - 12 - width / 2; y: -height / 2
                                                rotation: -finItem.rotation - rolled.rotation
                                                text: finItem.index + 1
                                            }
                                        }
                                    }
                                    Rectangle {   // the body
                                        width: 2 * rear.radius; height: width; radius: width / 2
                                        x: -rear.radius; y: -rear.radius
                                        color: Theme.surfaceElevated
                                        border.width: 1.4
                                        border.color: Theme.text
                                    }
                                    Rectangle {   // the mark that shows the roll angle
                                        x: -1; y: -rear.radius; width: 2; height: 0.35 * rear.radius
                                        color: Theme.text
                                    }
                                    Rectangle {   // the nozzle exit; it moves against the force it makes
                                        objectName: "axisNozzle"
                                        visible: !page.fins
                                        width: 0.9 * rear.radius; height: width; radius: width / 2
                                        x: 0.5 * rear.radius * (page.frame.dYaw || 0) / rear.fullBar - width / 2
                                        y: 0.5 * rear.radius * (page.frame.dPitch || 0) / rear.fullBar - height / 2
                                        color: page.frame.thrusting === true ? Theme.warning : "transparent"
                                        opacity: 0.75
                                        border.width: 2
                                        border.color: Theme.textSecondary
                                    }
                                    Item {   // what the effectors add up to, sideways
                                        x: -rear.width; y: -rear.height
                                        width: 2 * rear.width; height: 2 * rear.height
                                        Arrow {
                                            objectName: "axisForceArrow"
                                            x1: rear.width; y1: rear.height
                                            x2: rear.width + rear.forceLength * (page.frame.forceRight || 0)
                                            y2: rear.height - rear.forceLength * (page.frame.forceUp || 0)
                                            color: rear.tint
                                        }
                                    }
                                }
                                Caption {
                                    objectName: "axisRollLabel"
                                    x: 8; y: 6
                                    text: "roll " + Math.round(page.deg(page.frame.roll)) + "° · "
                                          + Math.round(page.deg(page.frame.rollRate)) + "°/s"
                                          + (page.frame.limited ? " · at a limit" : "")
                                    font.family: Typography.mono
                                    color: page.frame.limited ? Theme.warning : Theme.textSecondary
                                }
                                Caption {
                                    anchors.bottom: parent.bottom
                                    width: parent.width
                                    horizontalAlignment: Text.AlignHCenter
                                    text: page.selected === "none" ? "nothing steers this flight"
                                          : page.fins ? "bar: panel force, longest at " + page.deg(rear.fullBar).toFixed(1) + "° · line: command"
                                                      : "nozzle exit, moved against its force"
                                    color: Theme.textMuted
                                    elide: Text.ElideRight
                                }
                            }
                        }

                        Text {
                            objectName: "axisFrameLabel"
                            Layout.fillWidth: true
                            text: Notation.rich(ThreeAxisControl.frameLabel)
                            textFormat: Notation.textFormat(ThreeAxisControl.frameLabel)
                            color: Theme.textSecondary
                            font.family: Typography.mono
                            font.pixelSize: Typography.meta
                            elide: Text.ElideRight
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.s
                            RFButton {
                                objectName: "axisPlay"
                                text: player.running ? "Pause" : "Play flights"
                                onClicked: {
                                    if (player.running) { player.stop(); return }
                                    if (ThreeAxisControl.frameIndex >= ThreeAxisControl.frameCount - 1)
                                        page.playhead = 0
                                    player.from = page.playhead
                                    player.duration = page.playMs * (1 - page.playhead
                                                                     / Math.max(1, ThreeAxisControl.frameCount - 1))
                                    player.start()
                                }
                            }
                            RFToggle {
                                objectName: "axisStretch"
                                text: "Stretch drift"
                                checked: page.stretch
                                onToggled: page.stretch = checked
                            }
                            Slider {
                                objectName: "axisScrub"
                                Layout.fillWidth: true
                                from: 0
                                to: Math.max(0, ThreeAxisControl.frameCount - 1)
                                stepSize: 1
                                value: ThreeAxisControl.frameIndex
                                onMoved: { player.stop(); page.playhead = value }
                            }
                            Caption {
                                text: "plays " + ThreeAxisControl.duration.toPrecision(3) + " s in "
                                      + (page.playMs / 1000).toFixed(0) + " s"
                                color: Theme.textMuted
                            }
                        }
                    }

                    // ---- the flights side by side -----------------------------
                    RFPanel {
                        Layout.fillWidth: true
                        title: "Side by side · errors, roll and loads inside the control window"
                        ColumnLayout {
                            id: table
                            objectName: "axisTable"
                            Layout.fillWidth: true
                            spacing: 0
                            readonly property var heads: ["Apogee", "Drift, right +", "Peak pointing error", "Error at burnout",
                                                          "Peak roll rate", "Peak qα", "Peak |δ|", "At a limit"]
                            readonly property var units: ["m", "m", "°", "°", "°/s", "kPa·°", "°", "% of time"]
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Metrics.spacing.s
                                Item { Layout.preferredWidth: 160 }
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
                                    Layout.preferredWidth: 150
                                    Layout.leftMargin: Metrics.spacing.m
                                    Layout.alignment: Qt.AlignBottom
                                    text: "Ended"
                                    color: Theme.textMuted
                                }
                            }
                            Repeater {
                                model: ThreeAxisControl.comparisonModel
                                delegate: Rectangle {
                                    id: crow
                                    required property string runKey
                                    required property string runLabel
                                    required property string outcome
                                    required property string tone
                                    required property string apogee
                                    required property string drift
                                    required property string maxError
                                    required property string burnoutError
                                    required property string rollRate
                                    required property string qAlpha
                                    required property string peakDeflection
                                    required property string limited
                                    objectName: "axisRun_" + runKey
                                    Layout.fillWidth: true
                                    implicitHeight: 26
                                    color: crow.runKey === page.selected ? Theme.accentSubtle
                                           : rowHover.hovered ? Theme.surfaceHover : "transparent"
                                    HoverHandler { id: rowHover }
                                    TapHandler { onTapped: ThreeAxisControl.select(crow.runKey) }
                                    RowLayout {
                                        anchors.fill: parent
                                        spacing: Metrics.spacing.s
                                        Item {
                                            Layout.preferredWidth: 160
                                            Layout.fillHeight: true
                                            Row {   // the line of this flight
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
                                            model: [crow.apogee, crow.drift, crow.maxError, crow.burnoutError,
                                                    crow.rollRate, crow.qAlpha, crow.peakDeflection, crow.limited]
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
                                            Layout.preferredWidth: 150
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

                    GridLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 520
                        columns: 3
                        rowSpacing: Metrics.spacing.m
                        columnSpacing: Metrics.spacing.m

                        Chart {
                            title: "Pointing error"
                            chartName: "axisPointingChart"
                            yLabel: "error [°]"
                            series: page.tinted(ThreeAxisControl.pointingCurves, !page.showAlone)
                            guides: ThreeAxisControl.eventGuides
                            RFToggle {
                                objectName: "axisShowAlone"
                                text: "Show the airframe alone"
                                checked: page.showAlone
                                onToggled: page.showAlone = checked
                            }
                        }
                        Chart {
                            title: "Roll rate"
                            chartName: "axisRollRateChart"
                            yLabel: "p [°/s]"
                            series: page.tinted(ThreeAxisControl.rollRateCurves, false)
                            guides: ThreeAxisControl.eventGuides
                            note: "Crooked fins spin the vehicle; only roll control stops it."
                        }
                        Chart {
                            title: (page.fins ? "Panels · " : "Gimbal · ") + ThreeAxisControl.selectedLabel
                            chartName: "axisEffectorChart"
                            yLabel: "δ [°]"
                            series: page.effectorSeries(ThreeAxisControl.effectorCurves)
                            guides: ThreeAxisControl.eventGuides
                            note: "Gold pushes up and down, green left and right, in the turning body."
                        }
                        Chart {
                            title: "Commands · " + ThreeAxisControl.selectedLabel
                            chartName: "axisCommandChart"
                            yLabel: "δ commanded [°]"
                            series: page.axisSeries(ThreeAxisControl.commandCurves)
                            guides: ThreeAxisControl.eventGuides
                            note: page.fins ? "Gold pitch, green yaw, plain roll. A panel carries pitch or yaw, plus roll."
                                             : "Gold pitch, green yaw."
                        }
                        Chart {
                            title: "Flown and critical roll rate"
                            chartName: "axisCouplingChart"
                            yLabel: "|p| [°/s]"
                            series: page.couplingSeries(ThreeAxisControl.couplingCurves)
                            guides: ThreeAxisControl.eventGuides
                            note: page.selected === "pitch" || page.selected === "none"
                                  ? "Only flights with both pitch and yaw control have a critical roll rate."
                                  : "Above the dashed line the pitch and yaw loops drive each other."
                        }
                        Chart {
                            title: "How fast may it spin?"
                            chartName: "axisGrowthChart"
                            xLabel: "Roll rate  |p|  [°/s]"
                            yLabel: "growth [1/s]"
                            series: [{ points: ThreeAxisControl.growthCurve, label: "pitch–yaw loop",
                                       dashed: false, color: Theme.accent, width: 2 }]
                            guides: [{ value: 0, axis: "y", label: "grows above" }].concat(
                                ThreeAxisControl.flownRollRateDeg > 0
                                // beside the axis the word would cover its numbers
                                ? [{ value: ThreeAxisControl.flownRollRateDeg, axis: "x",
                                     label: 20 * ThreeAxisControl.flownRollRateDeg > ThreeAxisControl.criticalRollRateDeg ? "flown" : "" }]
                                : [])
                            note: ThreeAxisControl.criticalRollRateDeg < 0
                                  ? "At the design point no roll rate below the search limit makes it grow."
                                  : "At the design point it grows above " + ThreeAxisControl.criticalRollRateDeg.toFixed(0) + "°/s."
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
                    objectName: "axisSection"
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
                            RFSectionLabel { text: "Advisories · " + ThreeAxisControl.selectedLabel }
                            Note { text: advisories.count === 0 ? "None for this flight." : "" }
                            Repeater {
                                id: advisories
                                model: ThreeAxisControl.diagnosticModel
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "axisDiagnostic"
                                    Layout.bottomMargin: Metrics.spacing.xs
                                    text: message
                                    color: tone === "warning" || tone === "error" ? Theme.warning : Theme.textMuted
                                }
                            }
                            RFSectionLabel {
                                Layout.topMargin: Metrics.spacing.m
                                text: ThreeAxisControl.selectedLabel
                            }
                            QuantityRows { model: ThreeAxisControl.runRowModel }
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
                                model: ThreeAxisControl.equationModel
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
                            RFSectionLabel { text: "What the three-axis flight assumes" }
                            Repeater {
                                model: ThreeAxisControl.assumptionModel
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
    readonly property real playMs: Math.max(6000, Math.min(20000, ThreeAxisControl.duration * 400))
    property real playhead: 0
    onPlayheadChanged: ThreeAxisControl.setFrame(Math.round(playhead))
    NumberAnimation {
        id: player
        target: page
        property: "playhead"
        to: Math.max(0, ThreeAxisControl.frameCount - 1)
        easing.type: Easing.Linear
    }
    Connections {
        target: ControlledFlight
        function onResultChanged() {
            if (!player.running) page.playhead = ThreeAxisControl.frameIndex
        }
    }
}
