import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * Fin Sizing & Flutter - span for a stated static margin, the load on one fin,
 * and the NACA TN 4197 bending-torsion flutter screen (AER-3).
 *
 * Nothing is computed until Compute is pressed. The vehicle is the one held by
 * Vehicle Stability; editing it there marks this result stale. Every number
 * comes from the FinDesign controller.
 *
 * Motion: the planform is a Shape whose span eases from the stated span to the
 * sized span when a result arrives -- the same fin, resized -- and the speed
 * bars ease to the new flight speed and flutter-speed index. Both are scene-
 * graph items; no Canvas repaints on a timer (rf-qml-architecture rule 4).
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
            objectName: "finRow_" + key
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
                objectName: "finValue_" + qrow.key
                anchors.right: parent.right
                anchors.rightMargin: 56
                anchors.verticalCenter: parent.verticalCenter
                text: qrow.rowValue
                color: Theme.text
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

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "Fin Sizing & Flutter"
            subtitle: "The span that gives a stated static margin, what one fin carries, and where the flutter boundary sits"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "NACA TN 4197 screen · never a clearance"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "finStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: FinDesign.statusLabel
                        tone: FinDesign.statusTone
                    }
                }
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !FinDesign.hasVehicle
            tag: "AER-3"
            title: "No vehicle yet"
            body: "This page sizes a fin set of the vehicle on Vehicle Stability. Choose or "
                  + "edit a vehicle there first."
        }
        RFButton {
            visible: !FinDesign.hasVehicle
            text: "Open Vehicle Stability"
            onClicked: page.workspaceRequested(Navigation.indexOfKey("vehiclestability"))
        }

        // ---- stated inputs ---------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            visible: FinDesign.hasVehicle
            spacing: Metrics.spacing.l
            RFSegmentedControl {
                objectName: "finSetChoice"
                Layout.preferredWidth: 300
                model: FinDesign.finSets
                currentIndex: FinDesign.finSetIndex
                onSelected: function (index) { FinDesign.setFinSet(index) }
            }
            RFNumberField {
                objectName: "finMach"
                Layout.fillWidth: false
                Layout.preferredWidth: 120
                label: "Flight Mach  M"
                step: 0.05
                decimals: 2
                text: FinDesign.machText
                onEdited: FinDesign.setMach(text)
            }
            RFNumberField {
                objectName: "finAltitude"
                Layout.fillWidth: false
                Layout.preferredWidth: 140
                label: "Altitude  h"
                unit: "m"
                step: 100
                decimals: 0
                text: FinDesign.altitudeText
                onEdited: FinDesign.setAltitude(text)
            }
            RFNumberField {
                objectName: "finAlpha"
                Layout.fillWidth: false
                Layout.preferredWidth: 120
                label: "Angle of attack  α"
                unit: "°"
                step: 0.5
                decimals: 1
                text: FinDesign.angleOfAttackText
                onEdited: FinDesign.setAngleOfAttack(text)
            }
            RFNumberField {
                objectName: "finTarget"
                Layout.fillWidth: false
                Layout.preferredWidth: 150
                label: "Target lowest margin"
                unit: "cal"
                step: 0.1
                decimals: 2
                text: FinDesign.targetMarginText
                onEdited: FinDesign.setTargetMargin(text)
            }
            Item { Layout.fillWidth: true }
            RFButton {
                objectName: "finApply"
                Layout.alignment: Qt.AlignBottom
                text: "Apply sized span"
                enabled: FinDesign.hasSizedSpan && !FinDesign.resultStale
                onClicked: FinDesign.applySizedSpan()
            }
            RFButton {
                objectName: "finCompute"
                Layout.alignment: Qt.AlignBottom
                text: "Compute"
                variant: "primary"
                enabled: FinDesign.canCompute
                onClicked: FinDesign.compute()
            }
        }
        Note {
            visible: FinDesign.hasVehicle
            text: FinDesign.message !== "" ? FinDesign.message
                  : "The flight condition of an example is illustrative and stands in for a trajectory (AER-6)."
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: FinDesign.hasVehicle && !FinDesign.hasResult
            title: "Not computed yet"
            body: "State a target margin to size the span, then press Compute. Without a "
                  + "target the page still screens flutter and the fin load."
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: FinDesign.hasVehicle && FinDesign.hasResult
            spacing: Metrics.spacing.m

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Metrics.spacing.m

                RFPanel {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 300
                    title: "Planform and the flutter screen"

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: Metrics.spacing.l

                        // ---- the fin, to scale --------------------------
                        Item {
                            id: planform
                            objectName: "finPlanform"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 320
                            Layout.fillHeight: true
                            // Span drawn: eases to the sized span (one object, resized).
                            property real drawnSpan: FinDesign.hasSizedSpan ? FinDesign.sizedSpan
                                                                           : FinDesign.statedSpan
                            Behavior on drawnSpan {
                                NumberAnimation { duration: Motion.slow * 4; easing.type: Easing.OutCubic }
                            }
                            readonly property real extentX: Math.max(FinDesign.rootChord,
                                FinDesign.sweepDistance + FinDesign.tipChord) * 1.15
                            readonly property real extentY: Math.max(FinDesign.statedSpan,
                                FinDesign.sizedSpan) * 1.15 + FinDesign.bodyRadius * 0.4
                            readonly property real k: extentX <= 0 ? 0
                                : Math.min((width - 40) / extentX, (height - 40) / extentY)
                            readonly property real x0: 20
                            readonly property real y0: height - 24
                            function px(x) { return x0 + x * k }
                            function py(y) { return y0 - y * k }

                            Rectangle {   // body wall the root sits on
                                x: planform.px(-0.05 * planform.extentX)
                                y: planform.y0
                                width: planform.extentX * planform.k * 1.1
                                height: 10
                                color: Theme.surfaceSunken
                                border.width: 1
                                border.color: Theme.border
                            }
                            Shape {   // the stated span, dashed
                                anchors.fill: parent
                                preferredRendererType: Shape.CurveRenderer
                                ShapePath {
                                    strokeColor: Theme.textMuted
                                    strokeWidth: 1.2
                                    strokeStyle: ShapePath.DashLine
                                    dashPattern: [4, 4]
                                    fillColor: "transparent"
                                    startX: planform.px(0); startY: planform.py(0)
                                    PathLine { x: planform.px(FinDesign.sweepDistance); y: planform.py(FinDesign.statedSpan) }
                                    PathLine { x: planform.px(FinDesign.sweepDistance + FinDesign.tipChord); y: planform.py(FinDesign.statedSpan) }
                                    PathLine { x: planform.px(FinDesign.rootChord); y: planform.py(0) }
                                }
                            }
                            Shape {   // the drawn (sized) span, filled
                                anchors.fill: parent
                                preferredRendererType: Shape.CurveRenderer
                                ShapePath {
                                    id: sizedPath
                                    strokeColor: Theme.accent
                                    strokeWidth: 2
                                    fillColor: Theme.accentSubtle
                                    // Sizing changes the span only (record F6): chords and the
                                    // sweep distance stay as stated, so the tip moves straight up.
                                    readonly property real sweep: FinDesign.sweepDistance
                                    startX: planform.px(0); startY: planform.py(0)
                                    PathLine { x: planform.px(sizedPath.sweep); y: planform.py(planform.drawnSpan) }
                                    PathLine { x: planform.px(sizedPath.sweep + FinDesign.tipChord); y: planform.py(planform.drawnSpan) }
                                    PathLine { x: planform.px(FinDesign.rootChord); y: planform.py(0) }
                                }
                            }
                            Text {
                                x: 4; y: 2
                                text: FinDesign.hasSizedSpan
                                      ? "dashed: stated span " + FinDesign.statedSpan.toPrecision(3) + " m · filled: sized span "
                                        + FinDesign.sizedSpan.toPrecision(3) + " m"
                                      : "stated span " + FinDesign.statedSpan.toPrecision(3) + " m"
                                color: Theme.textSecondary
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                            }
                        }

                        // ---- the speed bars -----------------------------
                        ColumnLayout {
                            id: bars
                            objectName: "finSpeedBars"
                            // A layout with a fillWidth child fills by default; this one must not.
                            Layout.fillWidth: false
                            Layout.preferredWidth: 380
                            Layout.fillHeight: true
                            spacing: Metrics.spacing.s
                            readonly property real scaleTop: Math.max(FinDesign.flightSpeed, FinDesign.flutterSpeed) * 1.1
                            readonly property bool below: FinDesign.flutterSpeed < FinDesign.flightSpeed
                            RFSectionLabel { text: "Flight speed against the flutter-speed index" }
                            Repeater {
                                model: [
                                    { label: "Flight speed V", value: FinDesign.flightSpeed, tone: "flight" },
                                    { label: "Flutter-speed index V_f", value: FinDesign.flutterSpeed, tone: "flutter" }
                                ]
                                delegate: ColumnLayout {
                                    id: bar
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        text: Notation.rich(bar.modelData.label) + "   "
                                              + bar.modelData.value.toFixed(0) + " m/s"
                                        textFormat: Text.RichText
                                        color: Theme.textSecondary
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                    }
                                    Rectangle {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 14
                                        radius: 3
                                        color: Theme.surfaceSunken
                                        Rectangle {
                                            height: parent.height
                                            radius: 3
                                            width: bars.scaleTop > 0 ? parent.width * bar.modelData.value / bars.scaleTop : 0
                                            color: bar.modelData.tone === "flight" ? Theme.textSecondary
                                                   : bars.below ? Theme.warning : Theme.accent
                                            Behavior on width {
                                                NumberAnimation { duration: Motion.slow * 3; easing.type: Easing.OutCubic }
                                            }
                                        }
                                    }
                                }
                            }
                            Text {
                                objectName: "finRatio"
                                Layout.fillWidth: true
                                text: FinDesign.flightSpeed > 0
                                      ? "V_f / V = " + (FinDesign.flutterSpeed / FinDesign.flightSpeed).toFixed(2)
                                        + (bars.below ? " · inside the flutter region by this criterion"
                                                      : " · a screen, not a clearance")
                                      : ""
                                color: bars.below ? Theme.warning : Theme.text
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                                wrapMode: Text.WordWrap
                            }
                            Item { Layout.fillHeight: true }
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: Metrics.spacing.m
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        title: "Lowest margin against span"
                        RFLineChart {
                            objectName: "finMarginChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            logScale: false
                            points: FinDesign.marginCurve
                            xLabel: "Span  s  [m]"
                            yLabel: "Lowest margin [cal]"
                            guides: isNaN(FinDesign.targetMargin) ? [{ value: 0, axis: "y", label: "neutral" }]
                                    : [{ value: FinDesign.targetMargin, axis: "y", label: "target" },
                                       { value: FinDesign.statedSpan, axis: "x", label: "stated" }]
                            markers: FinDesign.hasSizedSpan
                                     ? [{ x: FinDesign.sizedSpan, y: FinDesign.targetMargin, label: "sized" }] : []
                        }
                    }
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        title: "Flutter-speed index against span"
                        RFLineChart {
                            objectName: "finFlutterSpanChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            logScale: false
                            points: FinDesign.flutterSpanCurve
                            xLabel: "Span  s  [m]"
                            yLabel: "V_f [m/s]"
                            guides: [{ value: FinDesign.flightSpeed, axis: "y", label: "flight speed" },
                                     { value: FinDesign.statedSpan, axis: "x", label: "stated" }]
                        }
                    }
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        title: "Flutter-speed index against altitude"
                        RFLineChart {
                            objectName: "finFlutterAltitudeChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            logScale: false
                            points: FinDesign.flutterAltitudeCurve
                            xLabel: "Altitude  h  [km]"
                            yLabel: "V_f [m/s]"
                            markers: [{ x: FinDesign.flightAltitude / 1000, y: FinDesign.flightSpeed,
                                        label: "flight point" }]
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
                            RFSectionLabel { text: "Span sizing"; visible: FinDesign.hasSizedSpan }
                            QuantityRows { model: FinDesign.sizingModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Flutter screen" }
                            QuantityRows { model: FinDesign.flutterModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "One fin at the stated condition" }
                            QuantityRows { model: FinDesign.loadModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Advisories" }
                            Repeater {
                                model: FinDesign.diagnosticModel
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "finDiagnostic"
                                    text: message
                                    color: tone === "warning" || tone === "error" ? Theme.warning : Theme.textMuted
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
                                model: FinDesign.equationModel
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
                            RFSectionLabel { text: "What the flutter criterion assumes" }
                            Repeater {
                                model: FinDesign.assumptionModel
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
}
