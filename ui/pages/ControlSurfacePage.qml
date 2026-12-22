import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * Control Surfaces - control power of all-moving fins, trim over the burn,
 * hinge moments, the actuator check and thrust-vector control (AER-4).
 *
 * Nothing is computed until Compute is pressed. The vehicle is the one held
 * by Vehicle Stability; editing it there marks this result stale. Every
 * number comes from the ControlSurface controller.
 *
 * Motion (scene graph, no timers in Canvas):
 *  - the side view's control panel rotates to the trim deflection of the
 *    burn frame shown, about its hinge; the CG marker and exhaust follow the
 *    frame; arrows show the fin and TVC moments of that frame;
 *  - the plan view's CP dot travels between its M 0 and stated-Mach
 *    positions, the travel that sets the hinge moment.
 * The hull Canvas repaints only on a new result, theme or size.
 */
Item {
    id: page

    signal workspaceRequested(int index)
    property int section: 0
    property bool showTvc: true

    readonly property var view: ControlSurface.drawing
    readonly property real plumeRoom: 80
    readonly property real pxPerM: view.length === undefined ? 0
        : Math.min((sideView.width - 48 - plumeRoom) / view.length,
                   (sideView.height - 60) / (2 * view.halfHeight))
    readonly property real axisY: sideView.height / 2
    function px(x) { return 24 + x * pxPerM }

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
            objectName: "ctlRow_" + key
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
                objectName: "ctlValue_" + qrow.key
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
            }
        }
    }

    component Input: RFNumberField {
        required property string key
        objectName: "ctl_" + key
        Layout.fillWidth: false
        Layout.preferredWidth: 118
        text: ControlSurface.inputValues[key] || ""
        onEdited: ControlSurface.setInput(key, text)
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

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "Control Surfaces"
            subtitle: "How hard a deflected fin or a gimballed nozzle turns the vehicle, what the hinge carries, and whether the actuator keeps up"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "Report 1307 · subsonic · all-moving panels"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "ctlStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: ControlSurface.statusLabel
                        tone: ControlSurface.statusTone
                    }
                }
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !ControlSurface.hasVehicle
            tag: "AER-4"
            title: "No vehicle yet"
            body: "This page studies a fin set of the vehicle on Vehicle Stability as an "
                  + "all-moving control surface. Choose or edit a vehicle there first."
        }
        RFButton {
            visible: !ControlSurface.hasVehicle
            text: "Open Vehicle Stability"
            onClicked: page.workspaceRequested(Navigation.indexOfKey("vehiclestability"))
        }

        // ---- stated inputs ---------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            visible: ControlSurface.hasVehicle
            spacing: Metrics.spacing.m
            RFSegmentedControl {
                objectName: "ctlFinSet"
                Layout.preferredWidth: 260
                model: ControlSurface.finSets
                currentIndex: ControlSurface.finSetIndex
                onSelected: function (index) { ControlSurface.setFinSet(index) }
            }
            Input { key: "hinge"; label: "Hinge aft of root LE"; unit: "m"; step: 0.005; decimals: 3 }
            Input { key: "max_deflection_deg"; label: "Max deflection  δ_max"; unit: "°"; step: 1; decimals: 1 }
            Input { key: "mach"; label: "Flight Mach  M"; step: 0.05; decimals: 2 }
            Input { key: "altitude"; label: "Altitude  h"; unit: "m"; step: 100; decimals: 0 }
            Input { key: "alpha_deg"; label: "Angle of attack  α"; unit: "°"; step: 0.5; decimals: 1 }
            Item { Layout.fillWidth: true }
            RFButton {
                objectName: "ctlCompute"
                Layout.alignment: Qt.AlignBottom
                text: "Compute"
                variant: "primary"
                enabled: ControlSurface.canCompute
                onClicked: ControlSurface.compute()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: ControlSurface.hasVehicle
            spacing: Metrics.spacing.m
            Input { key: "torque"; label: "Actuator torque"; unit: "N·m"; step: 0.5; decimals: 2 }
            Input { key: "rate_deg"; label: "Actuator rate"; unit: "°/s"; step: 10; decimals: 0 }
            Input { key: "bandwidth"; label: "Actuator bandwidth"; unit: "Hz"; step: 1; decimals: 1 }
            Input { key: "gimbal_x"; label: "Gimbal point  x_g"; unit: "m"; step: 0.05; decimals: 3 }
            Input { key: "gimbal_deg"; label: "Gimbal angle  δ_T"; unit: "°"; step: 0.5; decimals: 1 }
            Note {
                text: ControlSurface.message !== "" ? ControlSurface.message
                      : "Example inputs are illustrative. Leave an actuator field empty to keep it Unresolved; "
                        + "leave the gimbal empty for no thrust-vector control."
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: ControlSurface.hasVehicle && !ControlSurface.hasAnalysis
            title: ControlSurface.hasResult ? "Refused" : "Not computed yet"
            body: ControlSurface.hasResult
                  ? "The inputs are outside the model. The advisories on the right say why."
                  : "Press Compute. The page then trims the vehicle over the burn, sizes the hinge "
                    + "moment and checks the stated actuator."
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: ControlSurface.hasVehicle && ControlSurface.hasResult
            spacing: Metrics.spacing.m

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Metrics.spacing.m
                visible: ControlSurface.hasAnalysis

                // ---- side view with the trimmed panel -------------------
                RFPanel {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 240
                    title: "Side view · trim over the burn"

                    Item {
                        id: sideView
                        objectName: "ctlSideView"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true

                        Canvas {
                            anchors.fill: parent
                            property var shape: page.view
                            property real s: page.pxPerM
                            property color line: Theme.text
                            property color fill: Theme.surfaceElevated
                            property color control: Theme.accent
                            property color axis: Theme.axisLine
                            onShapeChanged: requestPaint()
                            onSChanged: requestPaint()
                            onLineChanged: requestPaint()
                            onFillChanged: requestPaint()
                            onPaint: {
                                var ctx = getContext("2d")
                                ctx.reset()
                                if (shape.outline === undefined || s <= 0) return
                                var cy = page.axisY
                                function X(x) { return page.px(x) }
                                ctx.strokeStyle = axis
                                ctx.lineWidth = 1
                                ctx.setLineDash([6, 5])
                                ctx.beginPath()
                                ctx.moveTo(X(0) - 12, cy); ctx.lineTo(X(shape.length) + 12, cy)
                                ctx.stroke()
                                ctx.setLineDash([])
                                // the yaw pair of every set, seen in planform
                                for (var f = 0; f < shape.fins.length; ++f) {
                                    var fin = shape.fins[f]
                                    for (var side = -1; side <= 1; side += 2) {
                                        ctx.beginPath()
                                        for (var k = 0; k < fin.points.length; ++k) {
                                            var p = fin.points[k]
                                            var qx = X(p.x), qy = cy + side * p.y * s
                                            if (k === 0) ctx.moveTo(qx, qy); else ctx.lineTo(qx, qy)
                                        }
                                        ctx.closePath()
                                        ctx.fillStyle = fin.control ? Qt.rgba(control.r, control.g, control.b, 0.18) : fill
                                        ctx.fill()
                                        ctx.strokeStyle = fin.control ? control : line
                                        ctx.lineWidth = 1.2
                                        ctx.stroke()
                                    }
                                }
                                var o = shape.outline
                                ctx.beginPath()
                                for (var i = 0; i < o.length; ++i) {
                                    if (i === 0) ctx.moveTo(X(o[i].x), cy - o[i].r * s)
                                    else ctx.lineTo(X(o[i].x), cy - o[i].r * s)
                                }
                                for (var j = o.length - 1; j >= 0; --j)
                                    ctx.lineTo(X(o[j].x), cy + o[j].r * s)
                                ctx.closePath()
                                ctx.fillStyle = fill
                                ctx.fill()
                                ctx.strokeStyle = line
                                ctx.lineWidth = 1.5
                                ctx.stroke()
                            }
                        }

                        // the pitch pair, edge-on: a bar pivoting about the hinge
                        Rectangle {
                            id: panelBar
                            objectName: "ctlPanelBar"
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
                                // nose-up deflection drawn trailing edge down (screen y down)
                                angle: ControlSurface.frameDelta * 180 / Math.PI
                                Behavior on angle { NumberAnimation { duration: 120 } }
                            }
                        }
                        Rectangle {   // the hinge pin
                            x: panelBar.hingeX - 4
                            y: page.axisY - 4
                            width: 8; height: 8; radius: 4
                            color: Theme.surface
                            border.width: 2
                            border.color: Theme.text
                        }

                        // control force of the frame: up for a nose-up tail load, scaled to the moment
                        Arrow {
                            objectName: "ctlFinArrow"
                            readonly property real cx: page.px(page.view.xDelta || 0)
                            readonly property real sense: ControlSurface.frameDelta >= 0 ? -1 : 1
                            x1: cx; y1: page.axisY
                            x2: cx; y2: page.axisY + sense * 70 * ControlSurface.frameFinShare
                            color: Theme.accent
                        }

                        // CG marker of the frame
                        Rectangle {
                            objectName: "ctlCg"
                            width: 16; height: 16; radius: 8
                            x: page.px(ControlSurface.frameXcg) - 8
                            y: page.axisY - 8
                            color: Theme.surface
                            border.width: 2
                            border.color: Theme.text
                            Behavior on x { NumberAnimation { duration: 90 } }
                            Text {
                                anchors.top: parent.bottom
                                anchors.horizontalCenter: parent.horizontalCenter
                                anchors.topMargin: 4
                                text: "CG"
                                color: Theme.textSecondary
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                        }

                        // the gimballed nozzle and its thrust line
                        Item {
                            id: nozzle
                            visible: page.showTvc && page.view.gimbalX !== undefined && page.view.gimbalX !== null
                            x: page.px(page.view.gimbalX || 0)
                            y: page.axisY
                            // gimballed to its stated angle while there is thrust
                            rotation: ControlSurface.frameThrustShare > 0
                                      ? -(page.view.gimbalAngle || 0) * 180 / Math.PI : 0
                            Behavior on rotation { NumberAnimation { duration: 150 } }
                            Rectangle {
                                x: 0; y: -height / 2
                                width: 14; height: Math.max(8, (page.view.radius || 0) * page.pxPerM * 1.1)
                                color: Theme.surfaceSunken
                                border.width: 1.2
                                border.color: Theme.text
                            }
                            Rectangle {   // exhaust
                                x: 14; y: -height / 2
                                height: 8
                                width: ControlSurface.frameThrustShare * page.plumeRoom
                                radius: 3
                                Behavior on width { NumberAnimation { duration: 90 } }
                                gradient: Gradient {
                                    orientation: Gradient.Horizontal
                                    GradientStop { position: 0.0; color: Theme.warning }
                                    GradientStop { position: 1.0; color: "transparent" }
                                }
                            }
                        }

                        Text {
                            objectName: "ctlFrameLabel"
                            x: 8; y: 6
                            text: ControlSurface.frameLabel
                            color: Theme.textSecondary
                            font.family: Typography.mono
                            font.pixelSize: Typography.meta
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Metrics.spacing.s
                        RFButton {
                            objectName: "ctlPlay"
                            text: player.running ? "Pause" : "Play burn"
                            onClicked: {
                                if (player.running) { player.stop(); return }
                                if (ControlSurface.frameIndex >= ControlSurface.frameCount - 1)
                                    page.playhead = 0
                                player.from = page.playhead
                                player.duration = 6000 * (1 - page.playhead
                                                          / Math.max(1, ControlSurface.frameCount - 1))
                                player.start()
                            }
                        }
                        Slider {
                            Layout.fillWidth: true
                            from: 0
                            to: Math.max(0, ControlSurface.frameCount - 1)
                            stepSize: 1
                            value: ControlSurface.frameIndex
                            onMoved: { player.stop(); page.playhead = value }
                        }
                        RFToggle {
                            text: "Show TVC"
                            checked: page.showTvc
                            onToggled: page.showTvc = checked
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 300
                    spacing: Metrics.spacing.m

                    // ---- one panel in plan: hinge line and CP travel -----
                    RFPanel {
                        Layout.preferredWidth: 380
                        Layout.fillHeight: true
                        title: "One panel · hinge and CP travel"
                        Item {
                            id: plan
                            objectName: "ctlPlan"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            readonly property real ext: Math.max(page.view.planRoot || 0,
                                (page.view.planSweep || 0) + (page.view.planTip || 0))
                            readonly property real k: ext <= 0 ? 0
                                : Math.min((width - 40) / ext, (height - 50) / (page.view.planSpan || 1))
                            function toX(x) { return 20 + x * k }
                            function toY(y) { return height - 20 - y * k }
                            Shape {
                                anchors.fill: parent
                                preferredRendererType: Shape.CurveRenderer
                                ShapePath {
                                    strokeColor: Theme.accent
                                    strokeWidth: 1.6
                                    fillColor: Theme.accentSubtle
                                    startX: plan.toX(0); startY: plan.toY(0)
                                    PathLine { x: plan.toX(page.view.planSweep || 0); y: plan.toY(page.view.planSpan || 0) }
                                    PathLine { x: plan.toX((page.view.planSweep || 0) + (page.view.planTip || 0)); y: plan.toY(page.view.planSpan || 0) }
                                    PathLine { x: plan.toX(page.view.planRoot || 0); y: plan.toY(0) }
                                    PathLine { x: plan.toX(0); y: plan.toY(0) }
                                }
                                ShapePath {   // hinge line
                                    strokeColor: Theme.text
                                    strokeWidth: 1.4
                                    strokeStyle: ShapePath.DashLine
                                    dashPattern: [4, 3]
                                    fillColor: "transparent"
                                    startX: plan.toX(page.view.planHinge || 0); startY: plan.toY(-0.04 * (page.view.planSpan || 0))
                                    PathLine { x: plan.toX(page.view.planHinge || 0); y: plan.toY(1.06 * (page.view.planSpan || 0)) }
                                }
                            }
                            Text {
                                x: plan.toX(page.view.planHinge || 0) + 4
                                y: plan.toY(1.06 * (page.view.planSpan || 0)) - 2
                                text: "hinge"
                                color: Theme.textSecondary
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            // the CP dot travels from its M 0 to its stated-Mach position
                            Rectangle {
                                id: cpDot
                                objectName: "ctlCpDot"
                                property real xm: page.view.planCpLow || 0
                                width: 12; height: 12; radius: 6
                                x: plan.toX(xm) - 6
                                y: plan.toY(page.view.planMacY || 0) - 6
                                color: Theme.warning
                                SequentialAnimation on xm {
                                    running: page.visible && ControlSurface.hasAnalysis
                                    loops: Animation.Infinite
                                    NumberAnimation { to: page.view.planCp || 0; duration: 1600; easing.type: Easing.InOutSine }
                                    PauseAnimation { duration: 500 }
                                    NumberAnimation { to: page.view.planCpLow || 0; duration: 1600; easing.type: Easing.InOutSine }
                                    PauseAnimation { duration: 500 }
                                }
                            }
                            Text {
                                x: 6; y: 4
                                width: parent.width - 12
                                text: "CP at M 0 → stated M · design |H| = "
                                      + ControlSurface.designHingeMoment.toPrecision(3) + " N·m"
                                color: Theme.textSecondary
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        title: "CP travel with Mach (Eqs. 3.34–3.36)"
                        RFLineChart {
                            objectName: "ctlCpChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            logScale: false
                            points: ControlSurface.cpCurve
                            xLabel: "Mach number  M"
                            yLabel: "X_f / c̄"
                            // keep the hinge line in view when it sits ahead of 25 % MAC
                            yMin: isNaN(ControlSurface.hingeFraction) ? NaN
                                  : Math.min(0.24, ControlSurface.hingeFraction - 0.02)
                            guides: isNaN(ControlSurface.hingeFraction) ? []
                                    : [{ value: ControlSurface.hingeFraction, axis: "y", label: "hinge" },
                                       { value: 1.0, axis: "x", label: "AER-4 ends" }]
                        }
                    }
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        title: "Control moment over the burn · solid: fins at δ_max · dashed: TVC at δ_T"
                        RFLineChart {
                            objectName: "ctlMomentChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            logScale: false
                            xLabel: "Time  t  [s]"
                            yLabel: "|M| [N·m]"
                            series: [{ points: ControlSurface.finMomentCurve, color: Theme.accent, label: "fins at δ_max" },
                                     { points: ControlSurface.tvcMomentCurve, color: Theme.warning, dashed: true, label: "TVC at δ_T" }]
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
                            RFSectionLabel { text: "Advisories"; visible: ControlSurface.diagnosticModel.count > 0 }
                            Repeater {
                                model: ControlSurface.diagnosticModel
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "ctlDiagnostic"
                                    text: message
                                    color: tone === "warning" || tone === "error" ? Theme.warning : Theme.textMuted
                                }
                            }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Control power"; visible: ControlSurface.hasAnalysis }
                            QuantityRows { model: ControlSurface.powerModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Trim at the stated q"; visible: ControlSurface.hasAnalysis }
                            QuantityRows { model: ControlSurface.trimModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Hinge moment, one panel"; visible: ControlSurface.hasAnalysis }
                            QuantityRows { model: ControlSurface.hingeModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Actuator and thrust vector"; visible: ControlSurface.hasAnalysis }
                            QuantityRows { model: ControlSurface.actuatorModel }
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
                                model: ControlSurface.equationModel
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
                            RFSectionLabel { text: "What the control model assumes" }
                            Repeater {
                                model: ControlSurface.assumptionModel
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

    // ---- the burn player: moves a stored frame index, computes nothing ----
    property real playhead: 0
    onPlayheadChanged: ControlSurface.setFrame(Math.round(playhead))
    NumberAnimation {
        id: player
        target: page
        property: "playhead"
        to: Math.max(0, ControlSurface.frameCount - 1)
        easing.type: Easing.Linear
    }
    Connections {
        target: ControlSurface
        function onResultChanged() {
            if (!player.running) page.playhead = ControlSurface.frameIndex
        }
    }
}
