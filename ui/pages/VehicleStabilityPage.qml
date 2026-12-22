import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../theme"
import "../components"

/*
 * Vehicle Stability - Barrowman centre of pressure, centre of gravity over the
 * burn and static margin of a stated vehicle (AER-1/AER-2).
 *
 * Opening the page computes nothing. Choosing an example, editing an input or
 * the Mach number evaluates in the controller. Every number, label and
 * equation comes from the VehicleStability controller; this file lays them
 * out and places pixels.
 *
 * Drawing discipline (rf-qml-architecture rule 4): the vehicle itself is a
 * Canvas repainted only when the result, the theme or the size changes. The
 * CP and CG markers, the margin bracket, the component CP ticks and the
 * exhaust are scene-graph items, so their motion costs no Canvas repaint:
 *   - an edited input moves the markers to the new result (the same vehicle,
 *     changed), and
 *   - the burn player steps through the controller's stored frames, so the CG
 *     travels as the propellant leaves. QML never interpolates a quantity;
 *     the marker only eases between two backend positions.
 */
Item {
    id: page

    signal workspaceRequested(int index)

    property int section: 0
    // Pixel mapping of the side view, metres -> pixels. Presentation only.
    readonly property var view: VehicleStability.drawing
    readonly property real viewPad: 28
    // Room behind the nozzle for the exhaust, so it is never clipped.
    readonly property real plumeRoom: 96
    readonly property real pxPerM: (view.length === undefined || sideView.width <= 0) ? 0
        : Math.min((sideView.width - 2 * viewPad - plumeRoom) / view.length,
                   (sideView.height - 2 * viewPad - 46) / (2 * view.halfHeight))
    readonly property real originX: view.length === undefined ? 0
        : viewPad + (sideView.width - 2 * viewPad - plumeRoom - view.length * pxPerM) / 2
    readonly property real axisY: (sideView.height - 46) / 2 + 6
    function px(x) { return originX + x * pxPerM }

    component Note: Text {
        Layout.fillWidth: true
        visible: text !== ""
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }

    component Marker: Item {
        id: marker
        property real target: 0
        property string label: ""
        property color tint: Theme.accent
        property bool checkered: false
        property bool above: true
        property bool glide: true
        width: 22; height: 22
        x: page.px(target) - width / 2
        y: page.axisY - height / 2
        Behavior on x {
            enabled: marker.glide
            NumberAnimation { duration: Motion.slow * 2; easing.type: Easing.OutCubic }
        }
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: Theme.surface
            border.width: 2
            border.color: marker.tint
        }
        // CG convention: a quartered disc. CP: a ring with a centre dot.
        Rectangle {
            visible: marker.checkered
            x: 4; y: 4; width: 7; height: 7
            color: marker.tint
        }
        Rectangle {
            visible: marker.checkered
            x: 11; y: 11; width: 7; height: 7
            color: marker.tint
        }
        Rectangle {
            visible: !marker.checkered
            anchors.centerIn: parent
            width: 8; height: 8; radius: 4
            color: marker.tint
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            y: marker.above ? -height - 4 : parent.height + 4
            text: marker.label
            color: marker.tint
            font.family: Typography.mono
            font.pixelSize: Typography.meta
            font.weight: Typography.semibold
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "Vehicle Stability"
            subtitle: "Where the centre of pressure sits, where the centre of gravity goes during the burn, and the margin between them"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "Barrowman · subsonic · static only"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "vehicleStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: VehicleStability.statusLabel
                        tone: VehicleStability.statusTone
                    }
                }
            }
        }

        // ---- vehicle, nose and flight condition ------------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: Metrics.spacing.l
            RFSegmentedControl {
                objectName: "vehicleExample"
                Layout.preferredWidth: 420
                model: VehicleStability.examples.map(function (e) { return e.label })
                currentIndex: VehicleStability.examples.map(function (e) { return e.key })
                              .indexOf(VehicleStability.exampleKey)
                onSelected: function (index) {
                    VehicleStability.loadExample(VehicleStability.examples[index].key)
                }
            }
            RFSegmentedControl {
                objectName: "vehicleNoseShape"
                Layout.preferredWidth: 460
                visible: VehicleStability.hasVehicle
                model: VehicleStability.noseShapes
                currentIndex: VehicleStability.noseShapeIndex
                onSelected: function (index) { VehicleStability.setNoseShape(index) }
            }
            RFNumberField {
                objectName: "vehicleMach"
                Layout.fillWidth: false
                Layout.preferredWidth: 150
                label: "Evaluation Mach  M"
                step: 0.05
                decimals: 2
                text: VehicleStability.machText
                onEdited: VehicleStability.setMach(text)
            }
            Item { Layout.fillWidth: true }
            RFButton {
                text: "Reset edits"
                variant: "quiet"
                visible: VehicleStability.hasVehicle
                onClicked: VehicleStability.resetEdits()
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !VehicleStability.hasVehicle
            tag: "AER-1 · AER-2"
            title: "Choose a vehicle"
            body: "Pick the small rocket or the sounding rocket above. Both are illustrative, "
                  + "in RocketForge's own numbers. Then change the fins, the nose or the ballast "
                  + "and watch the centre of pressure and the centre of gravity move."
            bullets: ["Centre of pressure by Barrowman's method, per component",
                      "Centre of gravity and mass over the stated thrust curve",
                      "Static margin in calibers, with every equation and assumption shown"]
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: VehicleStability.hasVehicle
            spacing: Metrics.spacing.m

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Metrics.spacing.m

                // ---- the side view ---------------------------------------
                RFPanel {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 300
                    title: VehicleStability.vehicleName === "" ? "Side view"
                           : "Side view · " + VehicleStability.vehicleName

                    Note {
                        objectName: "vehicleMessage"
                        color: Theme.warning
                        text: VehicleStability.message
                    }

                    Item {
                        id: sideView
                        objectName: "vehicleSideView"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: VehicleStability.hasResult
                        clip: true

                        Canvas {
                            id: hull
                            anchors.fill: parent
                            property var shape: page.view
                            property real s: page.pxPerM
                            property color line: Theme.text
                            property color fill: Theme.surfaceElevated
                            property color canard: Theme.accent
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
                                // fins first, so the body covers their roots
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
                                        ctx.fillStyle = fin.canard ? Qt.rgba(canard.r, canard.g, canard.b, 0.28)
                                                                   : fill
                                        ctx.fill()
                                        ctx.strokeStyle = fin.canard ? canard : line
                                        ctx.lineWidth = 1.4
                                        ctx.stroke()
                                    }
                                }
                                // body: upper profile, then the lower mirrored back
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
                                ctx.lineWidth = 1.6
                                ctx.stroke()
                            }
                        }

                        // exhaust: length follows the current frame's thrust share
                        Rectangle {
                            id: plume
                            readonly property real share: VehicleStability.frameThrustShare
                            visible: share > 0 && page.view.length !== undefined
                            x: page.px(page.view.length === undefined ? 0 : page.view.length)
                            y: page.axisY - height / 2
                            height: Math.max(6, page.view.radius * page.pxPerM * 1.2)
                            width: share * page.plumeRoom
                            radius: height / 3
                            Behavior on width { NumberAnimation { duration: 90 } }
                            gradient: Gradient {
                                orientation: Gradient.Horizontal
                                GradientStop { position: 0.0; color: Theme.warning }
                                GradientStop { position: 1.0; color: "transparent" }
                            }
                        }

                        // each component's own CP, sized by its share of CNα
                        Repeater {
                            model: VehicleStability.cpTickModel
                            delegate: Item {
                                id: tick
                                required property string label
                                required property real xm
                                required property real share
                                readonly property real size: 6 + 12 * Math.min(1, Math.abs(share))
                                width: size; height: size
                                x: page.px(tick.xm) - tick.size / 2
                                y: page.axisY + (page.view.halfHeight || 0) * page.pxPerM + 10
                                Behavior on x { NumberAnimation { duration: Motion.slow * 2; easing.type: Easing.OutCubic } }
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: parent.size * 0.72; height: width
                                    rotation: 45
                                    color: tick.share < 0 ? "transparent" : Theme.accentSubtle
                                    border.width: 1.2
                                    border.color: Theme.accent
                                }
                                HoverHandler { id: tickHover }
                                RFTooltip {
                                    visible: tickHover.hovered
                                    text: tick.label + ": its own centre of pressure, "
                                          + (100 * tick.share).toFixed(1) + " % of the total CNα"
                                }
                            }
                        }

                        // margin bracket between CG and CP, above the body
                        Item {
                            id: bracket
                            readonly property real a: cgMarker.x + cgMarker.width / 2
                            readonly property real b: cpMarker.x + cpMarker.width / 2
                            readonly property bool stable: VehicleStability.frameMargin >= 0
                            x: Math.min(a, b)
                            width: Math.abs(b - a)
                            y: page.axisY - (page.view.halfHeight || 0) * page.pxPerM - 30
                            height: 20
                            Rectangle {
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width; height: 1.5
                                color: bracket.stable ? Theme.textSecondary : Theme.warning
                            }
                            Rectangle { width: 1.5; height: 12; anchors.verticalCenter: parent.verticalCenter
                                        color: bracket.stable ? Theme.textSecondary : Theme.warning }
                            Rectangle { x: parent.width - 1.5; width: 1.5; height: 12
                                        anchors.verticalCenter: parent.verticalCenter
                                        color: bracket.stable ? Theme.textSecondary : Theme.warning }
                            Text {
                                objectName: "vehicleMarginLabel"
                                anchors.horizontalCenter: parent.horizontalCenter
                                anchors.bottom: parent.top
                                text: "static margin " + VehicleStability.frameMarginText
                                      + (bracket.stable ? "" : " · CP ahead of CG")
                                color: bracket.stable ? Theme.text : Theme.warning
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                            }
                        }

                        Marker {
                            id: cgMarker
                            objectName: "vehicleCgMarker"
                            target: VehicleStability.frameXcg
                            label: "CG"
                            tint: Theme.text
                            checkered: true
                            above: false
                            glide: !player.running
                        }
                        Marker {
                            id: cpMarker
                            objectName: "vehicleCpMarker"
                            target: VehicleStability.xcp
                            label: "CP"
                            tint: Theme.accent
                            above: false
                        }

                        // ---- burn player ---------------------------------
                        RowLayout {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 40
                            spacing: Metrics.spacing.m
                            RFButton {
                                objectName: "vehiclePlay"
                                text: player.running ? "Pause" : "Play burn"
                                compact: true
                                enabled: VehicleStability.frameCount > 1
                                onClicked: {
                                    if (player.running) { player.stop(); return }
                                    if (VehicleStability.frameIndex >= VehicleStability.frameCount - 1)
                                        page.playhead = 0
                                    player.from = page.playhead
                                    player.duration = 6000 * (1 - page.playhead
                                                              / Math.max(1, VehicleStability.frameCount - 1))
                                    player.start()
                                }
                            }
                            RFSlider {
                                objectName: "vehicleFrameSlider"
                                Layout.fillWidth: true
                                from: 0
                                to: Math.max(1, VehicleStability.frameCount - 1)
                                stepSize: 1
                                showTicks: false
                                value: VehicleStability.frameIndex
                                onMoved: { player.stop(); page.playhead = value }
                            }
                            Text {
                                objectName: "vehicleFrameLabel"
                                Layout.preferredWidth: 430
                                text: VehicleStability.frameLabel
                                color: Theme.textSecondary
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                                elide: Text.ElideRight
                            }
                        }
                    }
                    Note {
                        visible: sideView.visible
                        text: "To scale. Two fins of each set are drawn in the plane of the view; "
                              + "canards are tinted. Diamonds mark each component's own centre of "
                              + "pressure, sized by its share of the normal force; hollow ones pull "
                              + "the CP forward."
                    }
                }

                // ---- margin over the burn -------------------------------
                RFPanel {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 230
                    visible: VehicleStability.hasResult
                    title: "Static margin over the burn"
                    RFLineChart {
                        objectName: "vehicleMarginChart"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        logScale: false
                        points: VehicleStability.marginPoints
                        xLabel: "Time  t  [s]"
                        yLabel: "Static margin [cal]"
                        guides: [{ value: 0, axis: "y", label: "neutral stability" }]
                        markers: VehicleStability.frameCount > 0
                                 ? [{ x: VehicleStability.frameTime, y: VehicleStability.frameMargin,
                                      label: VehicleStability.frameMarginText }] : []
                    }
                }
            }

            // ---- inputs, results, equations, assumptions ----------------
            RFPanel {
                Layout.preferredWidth: 470
                Layout.fillHeight: true
                title: "Teaching layer"

                RFSegmentedControl {
                    Layout.fillWidth: true
                    model: ["Inputs", "Results", "Equations", "Assumptions"]
                    currentIndex: page.section
                    onSelected: function (index) { page.section = index }
                }

                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: page.section

                    // Inputs
                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: inputs.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: inputs
                            width: parent.width - Metrics.spacing.m
                            spacing: Metrics.spacing.xs
                            Note {
                                text: "Each edit evaluates at once. Lengthening the nose moves "
                                      + "everything behind it. Ballast is a point mass; empty means none."
                            }

                            // AER-6d: the motor, from the example or an engine concept record.
                            RFSectionLabel { text: "Motor" }
                            Text {
                                objectName: "vehicleMotorSource"
                                Layout.fillWidth: true
                                text: VehicleStability.motorSourceText
                                color: Theme.text
                                font.family: Typography.sans
                                font.pixelSize: Typography.body
                                elide: Text.ElideRight
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Metrics.spacing.s
                                RFButton {
                                    objectName: "vehicleConceptPaste"
                                    text: "Paste engine concept"
                                    variant: "quiet"
                                    onClicked: VehicleStability.pasteConcept()
                                }
                                RFButton {
                                    objectName: "vehicleConceptClear"
                                    visible: VehicleStability.conceptLoaded
                                    text: "Use the vehicle's own motor"
                                    variant: "quiet"
                                    onClicked: VehicleStability.useExampleMotor()
                                }
                                Item { Layout.fillWidth: true }
                            }
                            RFComboBox {
                                objectName: "vehicleThrustBasis"
                                visible: VehicleStability.conceptLoaded
                                Layout.fillWidth: true
                                label: "Thrust basis"
                                model: VehicleStability.thrustBases
                                currentIndex: VehicleStability.thrustBasisIndex
                                onActivated: function (index) { VehicleStability.setThrustBasis(index) }
                            }
                            Note {
                                objectName: "vehicleConceptMessage"
                                color: VehicleStability.conceptMessage.indexOf("CONCEPT_") >= 0
                                       || VehicleStability.conceptMessage.indexOf("Not loaded") === 0
                                       ? Theme.warning : Theme.textMuted
                                text: VehicleStability.conceptLoaded || VehicleStability.conceptMessage !== ""
                                      ? VehicleStability.conceptMessage
                                      : "Copy record on the Engine Concept page, then paste it here to fly "
                                        + "that engine: constant thrust at its design point, its flow for its burn time."
                            }
                            Repeater {
                                model: VehicleStability.motorModel
                                delegate: Item {
                                    id: mrow
                                    required property string key
                                    required property string label
                                    required property string rowValue
                                    required property string unit
                                    required property string note
                                    objectName: "vehicleMotor_" + key
                                    Layout.fillWidth: true
                                    implicitHeight: 22
                                    HoverHandler { id: mHover }
                                    RFTooltip { visible: mHover.hovered && mrow.note !== ""; text: mrow.note }
                                    Text {
                                        anchors.left: parent.left
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: parent.width - 170
                                        text: Notation.rich(mrow.label)
                                        textFormat: Notation.textFormat(mrow.label)
                                        color: Theme.textSecondary
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        objectName: "vehicleMotorValue_" + mrow.key
                                        anchors.right: parent.right
                                        anchors.rightMargin: 56
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: mrow.rowValue
                                        color: Theme.text
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.meta
                                    }
                                    Text {
                                        anchors.right: parent.right
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: 50
                                        text: mrow.unit
                                        color: Theme.textMuted
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                    }
                                }
                            }
                            Repeater {
                                model: VehicleStability.parameterModel
                                delegate: ColumnLayout {
                                    id: param
                                    required property string group
                                    required property bool groupStart
                                    required property string key
                                    required property string label
                                    required property string unit
                                    required property string fieldText
                                    required property real step
                                    Layout.fillWidth: true
                                    spacing: Metrics.spacing.xs
                                    RFSectionLabel {
                                        visible: param.groupStart
                                        Layout.topMargin: Metrics.spacing.s
                                        text: param.group
                                    }
                                    RFNumberField {
                                        objectName: "vehicleParam_" + param.key
                                        Layout.fillWidth: true
                                        label: param.label
                                        unit: param.unit
                                        step: param.step
                                        decimals: 4
                                        text: param.fieldText
                                        onEdited: VehicleStability.setParameter(param.key, text)
                                    }
                                }
                            }
                        }
                    }

                    // Results
                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: results.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: results
                            width: parent.width - Metrics.spacing.m
                            spacing: 2
                            RFSectionLabel { text: "Vehicle" }
                            Repeater {
                                model: VehicleStability.summaryModel
                                delegate: Item {
                                    id: srow
                                    required property string key
                                    required property string label
                                    required property string rowValue
                                    required property string unit
                                    required property string note
                                    objectName: "vehicleRow_" + key
                                    Layout.fillWidth: true
                                    implicitHeight: 24
                                    HoverHandler { id: sHover }
                                    RFTooltip { visible: sHover.hovered && srow.note !== ""; text: srow.note }
                                    Text {
                                        anchors.left: parent.left
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: parent.width - 170
                                        text: Notation.rich(srow.label)
                                        textFormat: Notation.textFormat(srow.label)
                                        color: Theme.textSecondary
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        objectName: "vehicleValue_" + srow.key
                                        anchors.right: parent.right
                                        anchors.rightMargin: 56
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: srow.rowValue
                                        color: Theme.text
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.meta
                                    }
                                    Text {
                                        anchors.right: parent.right
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: 50
                                        text: srow.unit
                                        color: Theme.textMuted
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                    }
                                }
                            }

                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Where the normal force comes from" }
                            Repeater {
                                model: VehicleStability.componentModel
                                delegate: ColumnLayout {
                                    id: crow
                                    required property string label
                                    required property string cna
                                    required property string xcp
                                    required property string share
                                    required property real shareValue
                                    required property string note
                                    Layout.fillWidth: true
                                    spacing: 2
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text {
                                            Layout.fillWidth: true
                                            text: crow.label
                                            color: Theme.textSecondary
                                            font.family: Typography.sans
                                            font.pixelSize: Typography.meta
                                            elide: Text.ElideRight
                                        }
                                        Text {
                                            text: "CNα " + crow.cna + "   X " + crow.xcp + " m   " + crow.share
                                            color: Theme.text
                                            font.family: Typography.mono
                                            font.pixelSize: Typography.meta
                                        }
                                    }
                                    // share bar: length is the component's share of CNα
                                    Rectangle {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 4
                                        color: Theme.surfaceSunken
                                        radius: 2
                                        Rectangle {
                                            height: parent.height
                                            radius: 2
                                            width: parent.width * Math.min(1, Math.abs(crow.shareValue))
                                            color: crow.shareValue < 0 ? Theme.warning : Theme.accent
                                            Behavior on width { NumberAnimation { duration: Motion.slow * 2; easing.type: Easing.OutCubic } }
                                        }
                                    }
                                    Note { text: crow.note }
                                }
                            }

                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Advisories" }
                            Repeater {
                                model: VehicleStability.diagnosticModel
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "vehicleDiagnostic"
                                    text: message
                                    color: tone === "warning" || tone === "error" ? Theme.warning : Theme.textMuted
                                }
                            }
                            Repeater {
                                model: VehicleStability.vehicleNotes
                                delegate: Note { required property var modelData; text: modelData }
                            }
                        }
                    }

                    // Equations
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
                            Note {
                                text: "Equation numbers are those of the OpenRocket technical "
                                      + "documentation (S. Niskanen, 2013), which restates Barrowman's "
                                      + "1967 method. Each line below puts this vehicle's numbers in."
                            }
                            Repeater {
                                model: VehicleStability.equationModel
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

                    // Assumptions and validity
                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: assume.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: assume
                            width: parent.width - Metrics.spacing.m
                            spacing: Metrics.spacing.s
                            RFSectionLabel { text: "Is this vehicle inside the model?" }
                            Repeater {
                                model: VehicleStability.validityModel
                                delegate: RowLayout {
                                    id: vrow
                                    required property string label
                                    required property string verdict
                                    required property string note
                                    objectName: "vehicleValidity"
                                    Layout.fillWidth: true
                                    spacing: Metrics.spacing.s
                                    RFStatusChip {
                                        Layout.alignment: Qt.AlignTop
                                        text: vrow.verdict === "ok" ? "inside" : vrow.verdict === "warning" ? "outside" : "note"
                                        tone: vrow.verdict === "ok" ? "success" : vrow.verdict === "warning" ? "warning" : "neutral"
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 0
                                        Text {
                                            Layout.fillWidth: true
                                            text: vrow.label
                                            color: Theme.text
                                            font.family: Typography.sans
                                            font.pixelSize: Typography.meta
                                            wrapMode: Text.WordWrap
                                        }
                                        Note { text: vrow.note }
                                    }
                                }
                            }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "What Barrowman's method assumes" }
                            Repeater {
                                model: VehicleStability.assumptionModel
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

    // Playback position in frames. The animation runs a frame index, never a
    // physical quantity; the controller returns the stored frame for it.
    property real playhead: 0
    onPlayheadChanged: VehicleStability.setFrame(Math.round(playhead))
    NumberAnimation {
        id: player
        target: page
        property: "playhead"
        to: Math.max(0, VehicleStability.frameCount - 1)
        easing.type: Easing.Linear
    }
    Connections {
        target: VehicleStability
        function onResultChanged() {
            if (!player.running) page.playhead = VehicleStability.frameIndex
        }
    }
}
