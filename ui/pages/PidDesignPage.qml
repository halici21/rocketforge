import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * PID Design - which gains Pitch Control could state, read from the distance
 * between the loop's Nyquist curve and -1 (AER-12).
 *
 * The gain map shows, for every K_p and K_d, whether the loop is stable and
 * how far it stays from -1. Design computes the map and the gains its rule
 * picks; a click on the map, or the walk up it, evaluates that one point on
 * the stored model. Every number comes from the PidDesign controller; this
 * page only places stored points.
 *
 * Motion: the walk raises K_p along the best K_d. The point moves on the map
 * while the Nyquist curve grows towards -1 and the response quickens, rings
 * and runs away. The map's Canvas repaints only on a new result, theme or size.
 */
Item {
    id: page

    signal workspaceRequested(int index)
    property int section: 0

    readonly property var map: PidDesign.mapDrawing
    readonly property bool ready: PidDesign.upstreamMessage === ""
    readonly property color shownColor: PidDesign.shown === "design" ? Theme.accent
        : PidDesign.shown === "picked" ? Theme.success : Theme.textSecondary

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
    component Input: RFNumberField {
        required property string key
        objectName: "design_" + key
        Layout.fillWidth: false
        Layout.preferredWidth: 130
        text: PidDesign.inputValues[key] || ""
        onEdited: PidDesign.setInput(key, text)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "PID Design"
            subtitle: "Which gains hold the attitude, and how much room they leave before the loop runs away"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "linear loop · one flight condition"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "pidDesignStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: PidDesign.statusLabel
                        tone: PidDesign.statusTone
                    }
                }
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !page.ready
            tag: "AER-12"
            title: "Something is missing upstream"
            body: PidDesign.upstreamMessage
        }
        RFButton {
            visible: !page.ready
            text: !PitchControl.hasVehicle ? "Open Vehicle Stability"
                  : !PitchControl.hasControl ? "Open Control Surfaces" : "Open Pitch Control"
            onClicked: page.workspaceRequested(Navigation.indexOfKey(
                !PitchControl.hasVehicle ? "vehiclestability"
                : !PitchControl.hasControl ? "controlsurface" : "pitchcontrol"))
        }

        // ---- stated inputs ---------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            visible: page.ready
            spacing: Metrics.spacing.m
            Input { key: "integral_time"; label: "Integral time  T_i"; unit: "s"; step: 0.1; decimals: 2 }
            Input { key: "sensitivity_limit"; label: "Largest  M_s"; unit: ""; step: 0.1; decimals: 2 }
            RFSegmentedControl {
                objectName: "designMotor"
                Layout.preferredWidth: 320
                model: PidDesign.motorNames
                currentIndex: PidDesign.motorIndex
                onSelected: function (index) { PidDesign.setMotor(index) }
            }
            Note {
                objectName: "designHint"
                color: PidDesign.inputHint !== "" ? Theme.warning : Theme.textMuted
                text: PidDesign.inputHint !== "" ? PidDesign.inputHint
                      : PidDesign.message !== "" ? PidDesign.message
                      : Notation.rich("From Pitch Control: " + PidDesign.caseLabel + ". M_s is 1 for a loop far from "
                        + "instability; 1.25 to 2 is called reasonable. The motor choice is the one of Pitch Control.")
                textFormat: PidDesign.inputHint === "" && PidDesign.message === "" ? Text.RichText : Text.PlainText
            }
            RFButton {
                objectName: "designCompute"
                Layout.alignment: Qt.AlignBottom
                text: "Design"
                variant: "primary"
                enabled: PidDesign.canCompute
                onClicked: { walker.stop(); PidDesign.compute() }
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: page.ready && !PidDesign.hasDesign
            title: PidDesign.hasResult ? "Refused" : "Not designed yet"
            body: PidDesign.hasResult
                  ? (PidDesign.diagnosticModel.count > 0 ? refusals.reasons() : "")
                  : "Press Design. The page then maps every K_p and K_d, marks where the loop is stable, "
                    + "and picks the gains that keep M_s under your limit."
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: page.ready && PidDesign.hasDesign
            spacing: Metrics.spacing.m

            Flickable {
                id: left
                objectName: "designScroll"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: Math.max(height, 1010)
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: RFScrollBar {}

                ColumnLayout {
                    width: left.width - (left.contentHeight > left.height ? Metrics.spacing.m : 0)
                    height: left.contentHeight
                    spacing: Metrics.spacing.m

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 330
                        spacing: Metrics.spacing.m

                        // ---- the gain map ------------------------------------
                        RFPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 100
                            title: "Gain map · click to try a point"

                            RFPlotSurface {
                                id: gains
                                objectName: "designMap"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                xMin: 0
                                xMax: page.map.kpMax || 1
                                yMin: 0
                                yMax: page.map.kdMax || 1
                                // four names wrap to a second line on a narrow screen
                                topPadding: legend.length > 3 && width < 560 ? 60 : 12 + legendHeight
                                // a step of 0.25 needs its second decimal
                                xFormat: function (v) { return String(Number(v.toPrecision(4))) }
                                yFormat: function (v) { return String(Number(v.toPrecision(4))) }
                                xTitle: "K_p  [°/°]"
                                yTitle: "K_d  [s]"
                                legend: {
                                    var out = [{ name: "stable", color: Theme.borderStrong, shape: "circle" },
                                               { name: "M_s ≤ " + PidDesign.sensitivityLimit.toPrecision(3),
                                                 color: regions.within, shape: "circle" }]
                                    if (page.map.calm && page.map.calm.length > 0)
                                        out.push({ name: "M_s ≤ 1.25", color: regions.calm, shape: "circle" })
                                    if (page.map.statedEdge && page.map.statedEdge.length > 0)
                                        out.push({ name: "stable behind the stated actuator", color: Theme.warning, dashed: true })
                                    return out
                                }

                                Canvas {
                                    id: regions
                                    anchors.fill: parent
                                    property var drawing: page.map
                                    readonly property color stable: Theme.surfaceHover
                                    readonly property color within: Qt.tint(Theme.surfaceHover, Qt.rgba(Theme.success.r, Theme.success.g, Theme.success.b, 0.35))
                                    readonly property color calm: Qt.tint(Theme.surfaceHover, Qt.rgba(Theme.success.r, Theme.success.g, Theme.success.b, 0.65))
                                    readonly property color edge: Theme.warning
                                    readonly property color walkLine: Theme.textMuted
                                    onDrawingChanged: requestPaint()
                                    onStableChanged: requestPaint()
                                    onEdgeChanged: requestPaint()
                                    onPaint: {
                                        var ctx = getContext("2d")
                                        ctx.reset()
                                        if (drawing.stable === undefined) return
                                        function fill(polygons, color) {
                                            // the stroke closes the hairline between two polygons
                                            ctx.fillStyle = color
                                            ctx.strokeStyle = color
                                            ctx.lineWidth = 1
                                            ctx.beginPath()
                                            for (var i = 0; i < polygons.length; ++i) {
                                                var p = polygons[i]
                                                ctx.moveTo(gains.mapX(p[0]), gains.mapY(p[1]))
                                                for (var k = 2; k < p.length; k += 2)
                                                    ctx.lineTo(gains.mapX(p[k]), gains.mapY(p[k + 1]))
                                                ctx.closePath()
                                            }
                                            ctx.fill()
                                            ctx.stroke()
                                        }
                                        fill(drawing.stable, stable)
                                        fill(drawing.within, within)
                                        fill(drawing.calm, calm)
                                        ctx.strokeStyle = edge
                                        ctx.lineWidth = 1.6
                                        for (var e = 0; e < drawing.statedEdge.length; ++e) {
                                            if (e % 3 === 2) continue            // a dashed edge
                                            var s = drawing.statedEdge[e]
                                            ctx.beginPath()
                                            ctx.moveTo(gains.mapX(s[0]), gains.mapY(s[1]))
                                            ctx.lineTo(gains.mapX(s[2]), gains.mapY(s[3]))
                                            ctx.stroke()
                                        }
                                        ctx.strokeStyle = walkLine
                                        ctx.lineWidth = 1
                                        ctx.beginPath()
                                        for (var w = 0; w < drawing.ridge.length; ++w) {
                                            var q = drawing.ridge[w]
                                            if (w === 0) ctx.moveTo(gains.mapX(q.x), gains.mapY(q.y))
                                            else ctx.lineTo(gains.mapX(q.x), gains.mapY(q.y))
                                        }
                                        ctx.stroke()
                                        if (drawing.kpLimit <= gains.xMax) {
                                            var x = gains.mapX(drawing.kpLimit)
                                            ctx.beginPath()
                                            for (var y = 0; y < height; y += 9) {
                                                ctx.moveTo(x, y)
                                                ctx.lineTo(x, y + 5)
                                            }
                                            ctx.stroke()
                                        }
                                    }
                                }
                                MouseArea {
                                    objectName: "designMapArea"
                                    anchors.fill: parent
                                    cursorShape: Qt.CrossCursor
                                    function choose(mouse) {
                                        walker.stop()
                                        PidDesign.pick(gains.unmapX(mouse.x),
                                                       gains.yMax * (1 - mouse.y / Math.max(1, height)))
                                    }
                                    onPressed: function (mouse) { choose(mouse) }
                                    onPositionChanged: function (mouse) { choose(mouse) }
                                }
                                Text {
                                    visible: page.map.kpLimit !== undefined && page.map.kpLimit <= gains.xMax
                                    x: gains.mapX(page.map.kpLimit || 0) - width - 4
                                    y: 2
                                    text: Notation.rich("step fills δ_max")
                                    textFormat: Notation.textFormat("step fills δ_max")
                                    color: Theme.textMuted
                                    font.family: Typography.sans
                                    font.pixelSize: Typography.meta
                                }
                                // the two fixed points
                                Repeater {
                                    model: ["stated", "design"]
                                    delegate: Item {
                                        id: mark
                                        required property string modelData
                                        readonly property var at: PidDesign.points[modelData]
                                        objectName: "designPoint_" + modelData
                                        visible: at !== undefined
                                        x: gains.mapX(at ? at.kp : 0)
                                        y: gains.mapY(at ? at.kd : 0)
                                        Rectangle {
                                            anchors.centerIn: parent
                                            width: 11; height: 11
                                            radius: mark.modelData === "stated" ? 0 : 5.5
                                            color: mark.modelData === "stated" ? Theme.textSecondary : Theme.accent
                                            border.width: 1.5
                                            border.color: Theme.background
                                        }
                                        Text {
                                            x: mark.x > gains.plotArea.width - 90 ? -width - 10 : 10
                                            y: mark.modelData === "stated" ? 4 : -height - 2
                                            text: mark.modelData === "stated" ? "stated" : "design"
                                            color: mark.modelData === "stated" ? Theme.textSecondary : Theme.accent
                                            font.family: Typography.sans
                                            font.pixelSize: Typography.meta
                                        }
                                    }
                                }
                                Rectangle {   // the loop on show
                                    objectName: "designShownPoint"
                                    visible: PidDesign.shownPoint.kp !== undefined
                                    width: 21; height: 21; radius: 10.5
                                    x: gains.mapX(PidDesign.shownPoint.kp || 0) - width / 2
                                    y: gains.mapY(PidDesign.shownPoint.kd || 0) - height / 2
                                    color: "transparent"
                                    border.width: 2
                                    border.color: PidDesign.shownStable ? Theme.text : Theme.error
                                }
                            }
                        }

                        // ---- the Nyquist curve -------------------------------
                        RFPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 100
                            title: "Nyquist curve · keep out of the circle about −1"

                            RFPlotSurface {
                                id: plane
                                objectName: "designNyquist"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                xMin: -2.7
                                xMax: 1.5
                                // one scale both ways, so the circle is a circle
                                readonly property real half: plotArea.width > 0 ? 2.1 * plotArea.height / plotArea.width : 1.5
                                yMin: -half
                                yMax: half
                                xTitle: "Re L"
                                yTitle: "Im L"
                                readonly property real unit: plotArea.width / (xMax - xMin)
                                // The pieces of a curve inside the plot, in pixels. A Shape is
                                // not reliably cut by a clip inside a scrolled Flickable, so the
                                // line is cut here. `side` -1 mirrors it (negative frequencies).
                                function pieces(list, side) {
                                    var out = [], run = [], w = plotArea.width, h = plotArea.height
                                    for (var i = 1; i < list.length; ++i) {
                                        var x0 = mapX(list[i - 1].x), y0 = mapY(side * list[i - 1].y)
                                        var dx = mapX(list[i].x) - x0, dy = mapY(side * list[i].y) - y0
                                        var from = 0, to = 1
                                        var edges = [[-dx, x0], [dx, w - x0], [-dy, y0], [dy, h - y0]]
                                        for (var k = 0; k < 4 && from <= to; ++k) {
                                            var p = edges[k][0], q = edges[k][1]
                                            if (p === 0) { if (q < 0) to = -1 }
                                            else if (p < 0) from = Math.max(from, q / p)
                                            else to = Math.min(to, q / p)
                                        }
                                        if (from > to) {
                                            if (run.length > 1) out.push(run)
                                            run = []
                                            continue
                                        }
                                        if (run.length === 0) run.push(Qt.point(x0 + from * dx, y0 + from * dy))
                                        run.push(Qt.point(x0 + to * dx, y0 + to * dy))
                                        if (to < 1) { out.push(run); run = [] }
                                    }
                                    if (run.length > 1) out.push(run)
                                    return out
                                }

                                Item {
                                    anchors.fill: parent
                                    clip: true
                                    Rectangle {   // the forbidden circle, radius 1/M_s
                                        objectName: "designCircle"
                                        readonly property real r: plane.unit / PidDesign.sensitivityLimit
                                        x: plane.mapX(-1) - r; y: plane.mapY(0) - r
                                        width: 2 * r; height: 2 * r; radius: r
                                        color: Qt.rgba(Theme.error.r, Theme.error.g, Theme.error.b, 0.12)
                                        border.width: 1
                                        border.color: Theme.error
                                    }
                                    Rectangle { x: 0; y: plane.mapY(0); width: parent.width; height: 1; color: Theme.axisLine }
                                    Rectangle { x: plane.mapX(0); y: 0; width: 1; height: parent.height; color: Theme.axisLine }
                                    Shape {
                                        anchors.fill: parent
                                        preferredRendererType: Shape.CurveRenderer
                                        ShapePath {
                                            strokeColor: Theme.textMuted
                                            strokeWidth: 1.2
                                            strokeStyle: ShapePath.DashLine
                                            dashPattern: [4, 3]
                                            fillColor: "transparent"
                                            PathMultiline { paths: PidDesign.shown === "stated" ? [] : plane.pieces(PidDesign.statedNyquist, 1) }
                                        }
                                        ShapePath {
                                            strokeColor: Qt.rgba(page.shownColor.r, page.shownColor.g, page.shownColor.b, 0.35)
                                            strokeWidth: 1.4
                                            fillColor: "transparent"
                                            PathMultiline { paths: plane.pieces(PidDesign.nyquistCurve, -1) }
                                        }
                                        ShapePath {
                                            strokeColor: PidDesign.shownStable ? page.shownColor : Theme.error
                                            strokeWidth: 2.4
                                            fillColor: "transparent"
                                            PathMultiline { paths: plane.pieces(PidDesign.nyquistCurve, 1) }
                                        }
                                        ShapePath {   // the shortest distance
                                            strokeColor: Theme.text
                                            strokeWidth: 1.4
                                            fillColor: "transparent"
                                            startX: plane.mapX(-1); startY: plane.mapY(0)
                                            PathLine {
                                                x: plane.mapX(PidDesign.nearest.x === undefined ? -1 : PidDesign.nearest.x)
                                                y: plane.mapY(PidDesign.nearest.y || 0)
                                            }
                                        }
                                    }
                                    Rectangle {
                                        width: 9; height: 9; radius: 4.5
                                        x: plane.mapX(-1) - 4.5; y: plane.mapY(0) - 4.5
                                        color: Theme.error
                                    }
                                    Text {
                                        x: plane.mapX(-1) - width - 8; y: plane.mapY(0) + 4
                                        text: "−1"
                                        color: Theme.error
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.meta
                                    }
                                }
                            }
                        }
                    }

                    // ---- what is on show, and the walk --------------------------
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Metrics.spacing.m
                        RFSegmentedControl {
                            objectName: "designShow"
                            Layout.preferredWidth: 300
                            model: ["Stated", "Design", "Picked"]
                            currentIndex: ["stated", "design", "picked"].indexOf(PidDesign.shown)
                            onSelected: function (index) { walker.stop(); PidDesign.show(["stated", "design", "picked"][index]) }
                        }
                        RFButton {
                            objectName: "designWalk"
                            text: walker.running ? "Pause" : "Raise K_p step by step"
                            onClicked: {
                                if (walker.running) { walker.stop(); return }
                                page.walk = PidDesign.walkIndex >= 0 && PidDesign.walkIndex < PidDesign.walkCount - 1
                                            ? PidDesign.walkIndex : 0
                                PidDesign.walkTo(Math.round(page.walk))
                                walker.from = page.walk
                                walker.duration = 9000 * (1 - page.walk / Math.max(1, PidDesign.walkCount - 1))
                                walker.start()
                            }
                        }
                        Slider {
                            objectName: "designWalkSlider"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 80
                            from: 0
                            to: Math.max(0, PidDesign.walkCount - 1)
                            stepSize: 1
                            value: Math.max(0, PidDesign.walkIndex)
                            onMoved: { walker.stop(); PidDesign.walkTo(Math.round(value)) }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Metrics.spacing.m
                        Caption {
                            objectName: "designShown"
                            Layout.fillWidth: true
                            text: Notation.rich(PidDesign.shownLabel)
                            textFormat: Notation.textFormat(PidDesign.shownLabel)
                            color: PidDesign.shownStable ? Theme.text : Theme.error
                            elide: Text.ElideRight
                        }
                        RFButton {
                            objectName: "designUse"
                            text: "Use on Pitch Control"
                            enabled: PidDesign.canUse
                            onClicked: { walker.stop(); PidDesign.useGains() }
                        }
                    }

                    // ---- the step response --------------------------------------
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 250
                        spacing: Metrics.spacing.m
                        RFPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 100
                            title: "Attitude θ(t) after a step · linear"
                            RFLineChart {
                                objectName: "designThetaChart"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                logScale: false
                                fillUnder: false
                                xLabel: "Time  t  [s]"
                                yLabel: "θ [°]"
                                xMin: 0
                                xMax: PidDesign.window
                                yMin: -0.4 * PidDesign.stepDeg
                                yMax: 2 * PidDesign.stepDeg
                                series: page.pair("theta")
                                guides: [{ value: PidDesign.stepDeg, axis: "y", label: "command" }]
                            }
                        }
                        RFPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 100
                            title: "Deflection δ(t) · limits dashed"
                            RFLineChart {
                                objectName: "designDeltaChart"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                logScale: false
                                fillUnder: false
                                xLabel: "Time  t  [s]"
                                yLabel: "δ [°]"
                                xMin: 0
                                xMax: PidDesign.window
                                yMin: -1.15 * PidDesign.limitDeg
                                yMax: 1.15 * PidDesign.limitDeg
                                series: page.pair("delta")
                                guides: [{ value: PidDesign.limitDeg, axis: "y", label: "+δ_max" },
                                         { value: -PidDesign.limitDeg, axis: "y", label: "−δ_max" }]
                            }
                        }
                    }

                    // ---- five loops side by side --------------------------------
                    RFPanel {
                        Layout.fillWidth: true
                        title: "Side by side · margins as gain, phase and delay"
                        ColumnLayout {
                            objectName: "designTable"
                            Layout.fillWidth: true
                            spacing: 0
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Metrics.spacing.s
                                Item { Layout.preferredWidth: 170 }
                                Repeater {
                                    model: ["K_p", "K_i  [1/s]", "K_d  [s]", "M_s", "Gain  [×]", "Phase  [°]",
                                            "Delay  [ms]", "Over  [%]", "Settles  [s]"]
                                    delegate: Caption {
                                        required property string modelData
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 10
                                        horizontalAlignment: Text.AlignRight
                                        text: Notation.rich(modelData)
                                        textFormat: Notation.textFormat(modelData)
                                        color: Theme.textMuted
                                        elide: Text.ElideRight
                                    }
                                }
                            }
                            Repeater {
                                model: PidDesign.loopModel
                                delegate: RowLayout {
                                    id: loop
                                    required property string key
                                    required property string label
                                    required property bool stable
                                    required property string kp
                                    required property string ki
                                    required property string kd
                                    required property string ms
                                    required property string gm
                                    required property string pm
                                    required property string delay
                                    required property string overshoot
                                    required property string settles
                                    objectName: "designLoop_" + key
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 22
                                    spacing: Metrics.spacing.s
                                    Caption {
                                        Layout.preferredWidth: 170
                                        text: loop.label
                                        color: loop.key === PidDesign.shown ? page.shownColor : Theme.text
                                        font.bold: loop.key === PidDesign.shown
                                        elide: Text.ElideRight
                                    }
                                    Repeater {
                                        model: [loop.kp, loop.ki, loop.kd, loop.ms, loop.gm, loop.pm, loop.delay,
                                                loop.overshoot, loop.settles]
                                        delegate: Text {
                                            required property string modelData
                                            required property int index
                                            Layout.fillWidth: true
                                            Layout.preferredWidth: 10
                                            horizontalAlignment: Text.AlignRight
                                            text: modelData
                                            color: index === 3 && !loop.stable ? Theme.error : Theme.text
                                            font.family: Typography.mono
                                            font.pixelSize: Typography.meta
                                            elide: Text.ElideRight
                                        }
                                    }
                                }
                            }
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
                            spacing: 4
                            RFSectionLabel { text: "Advisories"; visible: PidDesign.diagnosticModel.count > 0 }
                            Repeater {
                                id: refusals
                                model: PidDesign.diagnosticModel
                                function reasons() {
                                    var out = []
                                    for (var i = 0; i < count; ++i) if (itemAt(i)) out.push(itemAt(i).message)
                                    return out.join(" ")
                                }
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "designDiagnostic"
                                    text: Notation.rich(message)
                                    textFormat: Notation.textFormat(message)
                                    color: tone === "warning" || tone === "error" ? Theme.warning : Theme.textMuted
                                }
                            }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "The design" }
                            Repeater {
                                model: PidDesign.resultModel
                                delegate: Item {
                                    id: qrow
                                    required property string key
                                    required property string label
                                    required property string rowValue
                                    required property string unit
                                    required property string note
                                    objectName: "pidDesignRow_" + key
                                    Layout.fillWidth: true
                                    implicitHeight: 24
                                    HoverHandler { id: qHover }
                                    RFTooltip { visible: qHover.hovered && qrow.note !== ""; text: qrow.note }
                                    Caption {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: parent.width - 170
                                        text: Notation.rich(qrow.label)
                                        textFormat: Notation.textFormat(qrow.label)
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        anchors.right: parent.right
                                        anchors.rightMargin: 36
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: qrow.rowValue
                                        color: Theme.text
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.meta
                                    }
                                    Caption {
                                        anchors.right: parent.right
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: 30
                                        text: qrow.unit
                                        color: Theme.textMuted
                                    }
                                }
                            }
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
                                model: PidDesign.equationModel
                                delegate: ColumnLayout {
                                    id: eq
                                    required property string title
                                    required property string equation
                                    required property string source
                                    required property string substituted
                                    Layout.fillWidth: true
                                    spacing: Metrics.spacing.xs
                                    RFSectionLabel { text: eq.title }
                                    RFEquationBlock { Layout.fillWidth: true; equation: Notation.rich(eq.equation) }
                                    // the block's own caption does not wrap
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
                            RFSectionLabel { text: "What the design assumes" }
                            Repeater {
                                model: PidDesign.assumptionModel
                                delegate: ColumnLayout {
                                    id: arow
                                    required property string text
                                    required property string consequence
                                    Layout.fillWidth: true
                                    spacing: 0
                                    Note { text: "· " + Notation.rich(arow.text); textFormat: Notation.textFormat(arow.text); color: Theme.text }
                                    Note {
                                        Layout.leftMargin: Metrics.spacing.m
                                        text: Notation.rich(arow.consequence)
                                        textFormat: Notation.textFormat(arow.consequence)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // The shown loop over the dashed one of the stated gains.
    function pair(key) {
        var out = []
        if (PidDesign.shown !== "stated" && PidDesign.statedResponse[key] && PidDesign.statedResponse[key].length > 0)
            out.push({ points: PidDesign.statedResponse[key], label: "stated gains", dashed: true,
                       color: Theme.textMuted, width: 1.4 })
        if (PidDesign.shownResponse[key] && PidDesign.shownResponse[key].length > 0)
            out.push({ points: PidDesign.shownResponse[key], label: PidDesign.shown + " gains", dashed: false,
                       color: PidDesign.shownStable ? page.shownColor : Theme.error, width: 2.2 })
        return out
    }

    // ---- the walk: moves a stored index; each stop is evaluated once ----
    property real walk: 0
    onWalkChanged: if (walker.running) PidDesign.walkTo(Math.round(walk))
    NumberAnimation {
        id: walker
        target: page
        property: "walk"
        to: Math.max(0, PidDesign.walkCount - 1)
        easing.type: Easing.Linear
    }
}
