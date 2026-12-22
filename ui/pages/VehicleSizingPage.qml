import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * Vehicle Sizing - the smallest one-stage rocket that carries a stated payload
 * to a stated apogee (AER-7).
 *
 * Nothing is computed until Size is pressed; the trade runs only on its own
 * button. Every number, label and equation comes from the VehicleSizing
 * controller; this file lays them out and places pixels.
 *
 * Motion: the search player steps through the rockets the search really flew.
 * The drawing is one rocket whose length, diameter and fins ease from one
 * stored trial to the next, so growing the propellant is seen to grow the
 * body. It is a Shape; no Canvas repaints on a timer (rf-qml-architecture
 * rule 4).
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

    function budgetColor(key) {
        return key === "speed" ? Theme.accent : key === "gravity" ? Theme.textSecondary : Theme.warning
    }

    component Ease: NumberAnimation {
        duration: Motion.slow
        easing.type: Easing.OutCubic
    }

    component FieldGroup: ColumnLayout {
        id: fieldGroup
        property string title: ""
        Layout.fillWidth: true
        spacing: Metrics.spacing.s
        RFSectionLabel { Layout.topMargin: Metrics.spacing.s; text: fieldGroup.title }
        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: Metrics.spacing.l
            rowSpacing: Metrics.spacing.s
            uniformCellWidths: true
            Repeater {
                model: VehicleSizing.fieldModel(fieldGroup.title)
                delegate: RFNumberField {
                    required property string key
                    required property string fieldText
                    required label
                    required unit
                    required step
                    objectName: "sizingField_" + key
                    Layout.fillWidth: true
                    decimals: 4
                    text: fieldText
                    onEdited: VehicleSizing.setInput(key, text)
                }
            }
        }
    }

    component QuantityRows: Repeater {
        delegate: Item {
            id: qrow
            required property string key
            required property string label
            required property string rowValue
            required property string unit
            required property string note
            objectName: "sizingRow_" + key
            Layout.fillWidth: true
            implicitHeight: 24
            HoverHandler { id: qHover }
            RFTooltip { visible: qHover.hovered && qrow.note !== ""; text: qrow.note }
            Text {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 150
                text: Notation.rich(qrow.label)
                textFormat: Notation.textFormat(qrow.label)
                color: Theme.textSecondary
                font.family: Typography.sans
                font.pixelSize: Typography.meta
                elide: Text.ElideRight
            }
            Text {
                objectName: "sizingValue_" + qrow.key
                anchors.right: parent.right
                anchors.rightMargin: 48
                anchors.verticalCenter: parent.verticalCenter
                text: qrow.rowValue
                color: Theme.text
                font.family: Typography.mono
                font.pixelSize: Typography.meta
            }
            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: 42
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
            title: "Vehicle Sizing"
            subtitle: "The smallest one-stage rocket that carries your payload to your apogee"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "One stage · strength not checked"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "sizingStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: VehicleSizing.statusLabel
                        tone: VehicleSizing.statusTone
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Metrics.spacing.l
            RFSegmentedControl {
                objectName: "sizingExample"
                Layout.preferredWidth: 420
                model: VehicleSizing.examples.map(function (e) { return e.label })
                currentIndex: VehicleSizing.examples.map(function (e) { return e.key })
                              .indexOf(VehicleSizing.exampleKey)
                onSelected: function (index) {
                    VehicleSizing.loadExample(VehicleSizing.examples[index].key)
                }
            }
            Text {
                objectName: "sizingMessage"
                Layout.fillWidth: true
                text: VehicleSizing.inputHint !== "" ? VehicleSizing.inputHint : VehicleSizing.message
                color: VehicleSizing.statusTone === "error" ? Theme.warning : Theme.textMuted
                font.family: Typography.sans
                font.pixelSize: Typography.meta
                wrapMode: Text.WordWrap
            }
            RFButton {
                objectName: "sizingUse"
                text: "Use this rocket"
                enabled: VehicleSizing.canUseVehicle
                onClicked: {
                    if (VehicleSizing.useVehicle())
                        page.workspaceRequested(Navigation.indexOfKey("vehiclestability"))
                }
            }
            RFButton {
                objectName: "sizingSize"
                text: "Size"
                variant: "primary"
                enabled: VehicleSizing.canSize
                onClicked: {
                    player.stop()
                    VehicleSizing.size()
                    if (VehicleSizing.hasResult) {
                        page.section = 1
                        page.replay()
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Metrics.spacing.m

            RFEmptyState {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !VehicleSizing.hasResult
                tag: "AER-7"
                title: "No rocket yet"
                body: "State the mission and the propulsion on the right, or load an example "
                      + "above, then press Size. Both examples are illustrative, in RocketForge's "
                      + "own numbers."
                bullets: ["One unknown is left: the propellant mass",
                          "Every trial rocket gets its own body, fins and flight",
                          "The structural coefficient is yours to state; it is never estimated"]
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: VehicleSizing.hasResult
                opacity: VehicleSizing.resultStale ? 0.5 : 1.0
                spacing: Metrics.spacing.m

                // ---- the rocket, to one scale for every trial --------------
                RFPanel {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 190
                    title: "The search: more propellant, a larger rocket"

                    Item {
                        id: stage
                        objectName: "sizingStage"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true

                        readonly property var trial: VehicleSizing.frame
                        readonly property bool ready: trial.length !== undefined
                        readonly property real k: !ready || width <= 0 ? 0
                            : Math.max(0, Math.min((width - 40) / VehicleSizing.largestLength,
                                                   (height - 84) / (2 * VehicleSizing.largestHalfHeight)))
                        readonly property real axisY: (height - 46) / 2 + 8
                        readonly property real x0: (width - VehicleSizing.largestLength * k) / 2

                        property real bodyLength: ready ? trial.length : 0
                        property real radius: ready ? trial.radius : 0
                        property real noseLength: ready ? trial.noseLength : 0
                        property real motorFront: ready ? trial.motorFront : 0
                        property real root: ready ? trial.root : 0
                        property real tip: ready ? trial.tip : 0
                        property real sweep: ready ? trial.sweep : 0
                        property real span: ready ? trial.span : 0
                        Behavior on bodyLength { Ease {} }
                        Behavior on radius { Ease {} }
                        Behavior on noseLength { Ease {} }
                        Behavior on motorFront { Ease {} }
                        Behavior on root { Ease {} }
                        Behavior on tip { Ease {} }
                        Behavior on sweep { Ease {} }
                        Behavior on span { Ease {} }

                        function px(x) { return x0 + x * k }
                        function hull() {
                            var nose = VehicleSizing.noseProfile
                            var upper = [], lower = []
                            for (var i = 0; i < nose.length; ++i) {
                                var x = px(nose[i].x * noseLength), r = nose[i].r * radius * k
                                upper.push(Qt.point(x, axisY - r))
                                lower.unshift(Qt.point(x, axisY + r))
                            }
                            upper.push(Qt.point(px(bodyLength), axisY - radius * k))
                            upper.push(Qt.point(px(bodyLength), axisY + radius * k))
                            return upper.concat(lower)
                        }
                        function fin(side) {
                            var front = bodyLength - root
                            function y(r) { return axisY + side * r * k }
                            return [Qt.point(px(front), y(radius)),
                                    Qt.point(px(front + sweep), y(radius + span)),
                                    Qt.point(px(front + sweep + tip), y(radius + span)),
                                    Qt.point(px(bodyLength), y(radius)),
                                    Qt.point(px(front), y(radius))]
                        }

                        Shape {
                            anchors.fill: parent
                            preferredRendererType: Shape.CurveRenderer
                            ShapePath {
                                strokeColor: Theme.text
                                strokeWidth: 1.4
                                fillColor: Theme.surfaceElevated
                                PathPolyline { path: stage.fin(-1) }
                            }
                            ShapePath {
                                strokeColor: Theme.text
                                strokeWidth: 1.4
                                fillColor: Theme.surfaceElevated
                                PathPolyline { path: stage.fin(1) }
                            }
                            ShapePath {
                                strokeColor: Theme.text
                                strokeWidth: 1.6
                                fillColor: Theme.surfaceElevated
                                PathPolyline { path: stage.hull() }
                            }
                        }
                        // the propulsion section: the part the propellant mass decides
                        Rectangle {
                            x: stage.px(stage.motorFront)
                            y: stage.axisY - stage.radius * stage.k + 1
                            width: Math.max(0, (stage.bodyLength - stage.motorFront) * stage.k - 1)
                            height: Math.max(0, 2 * stage.radius * stage.k - 2)
                            color: Theme.accentSubtle
                            border.width: 1
                            border.color: Theme.accent
                        }
                        Text {
                            x: Math.min(stage.px(stage.motorFront), stage.width - width - 4)
                            y: stage.axisY - (stage.radius + stage.span) * stage.k - height - 4
                            text: "propulsion section"
                            color: Theme.accent
                            font.family: Typography.sans
                            font.pixelSize: Typography.meta
                        }

                        RowLayout {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 40
                            spacing: Metrics.spacing.m
                            RFButton {
                                objectName: "sizingPlay"
                                text: player.running ? "Pause" : "Play search"
                                compact: true
                                enabled: VehicleSizing.frameCount > 1
                                onClicked: player.running ? player.stop() : page.replay()
                            }
                            RFSlider {
                                objectName: "sizingFrameSlider"
                                Layout.fillWidth: true
                                Layout.minimumWidth: 80
                                from: 0
                                to: Math.max(1, VehicleSizing.frameCount - 1)
                                stepSize: 1
                                showTicks: false
                                value: VehicleSizing.frameIndex
                                onMoved: { player.stop(); VehicleSizing.setFrame(Math.round(value)) }
                            }
                            Text {
                                objectName: "sizingFrameLabel"
                                Layout.maximumWidth: stage.width * 0.66
                                text: stage.ready ? stage.trial.label : ""
                                color: Theme.textSecondary
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                                elide: Text.ElideRight
                            }
                        }
                    }
                }

                // ---- where the ideal speed went ----------------------------
                RFPanel {
                    Layout.fillWidth: true
                    title: "Where the ideal speed, " + VehicleSizing.idealSpeedText + ", went up to burnout"
                    Item {
                        id: budget
                        objectName: "sizingBudget"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 14
                        Row {
                            spacing: 2
                            Repeater {
                                model: VehicleSizing.budgetModel
                                delegate: Item {
                                    id: part
                                    required property string key
                                    required property real share
                                    width: Math.max(0, (budget.width - 4) * share)
                                    height: 14
                                    Behavior on width { Ease {} }
                                    Rectangle {
                                        anchors.fill: parent
                                        radius: 3
                                        color: page.budgetColor(part.key)
                                    }
                                }
                            }
                        }
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: Metrics.spacing.l
                        Repeater {
                            model: VehicleSizing.budgetModel
                            delegate: Row {
                                id: entry
                                required property string key
                                required property string label
                                required property string speed
                                spacing: Metrics.spacing.s
                                Rectangle {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 10; height: 10; radius: 2
                                    color: page.budgetColor(entry.key)
                                }
                                Text {
                                    text: entry.label + "  " + entry.speed
                                    color: Theme.textSecondary
                                    font.family: Typography.sans
                                    font.pixelSize: Typography.meta
                                }
                            }
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 200
                    spacing: Metrics.spacing.m
                    uniformCellSizes: true
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        title: "Apogee of every rocket flown"
                        RFLineChart {
                            objectName: "sizingSearchChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            logScale: false
                            showPoints: true
                            points: VehicleSizing.searchCurve
                            xLabel: "Propellant mass [kg]"
                            yLabel: "Apogee [m]"
                            guides: [{ value: VehicleSizing.targetApogee, axis: "y", label: "target" }]
                            markers: stage.ready && stage.trial.apogee !== null
                                     && stage.trial.apogee !== undefined
                                     ? [{ x: stage.trial.propellant, y: stage.trial.apogee, label: "" }]
                                     : []
                        }
                    }
                    RFPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        title: "Liftoff mass trade"
                        trailing: Component {
                            Row {
                                spacing: Metrics.spacing.s
                                RFComboBox {
                                    objectName: "sizingTradeChoice"
                                    width: 150
                                    model: VehicleSizing.tradeChoices
                                    currentIndex: VehicleSizing.tradeIndex
                                    onActivated: function (index) { VehicleSizing.setTrade(index) }
                                }
                                RFButton {
                                    objectName: "sizingTradeRun"
                                    compact: true
                                    text: VehicleSizing.tradeBusy ? "Cancel" : "Run"
                                    enabled: VehicleSizing.tradeBusy || VehicleSizing.canRunTrade
                                    onClicked: VehicleSizing.tradeBusy ? VehicleSizing.cancelTrade()
                                                                       : VehicleSizing.runTrade()
                                }
                            }
                        }
                        Note { objectName: "sizingTradeText"; text: VehicleSizing.tradeText }
                        RFLineChart {
                            objectName: "sizingTradeChart"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            visible: VehicleSizing.hasTrade
                            showPoints: true
                            points: VehicleSizing.tradePoints
                            xLabel: VehicleSizing.tradeAxis
                            yLabel: "Liftoff mass [kg]"
                            guides: [{ value: VehicleSizing.tradeStated, axis: "x", label: "stated" }]
                        }
                        Note {
                            Layout.fillHeight: true
                            visible: !VehicleSizing.hasTrade
                            text: "Run sizes the rocket again for 0.6 to 1.6 times the stated value. "
                                  + "Everything else stays as stated."
                        }
                    }
                }
            }

            // ---- inputs and teaching layer ---------------------------------
            RFPanel {
                Layout.preferredWidth: 440
                Layout.fillHeight: true
                title: "Statements and teaching layer"

                RFSegmentedControl {
                    objectName: "sizingSection"
                    Layout.fillWidth: true
                    model: ["Inputs", "Results", "Equations", "Assumptions"]
                    currentIndex: page.section
                    onSelected: function (index) { page.section = index }
                }
                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: page.section

                    Flickable {
                        objectName: "sizingInputs"
                        clip: true
                        contentWidth: width
                        contentHeight: inputs.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: inputs
                            width: parent.width - Metrics.spacing.m
                            spacing: Metrics.spacing.s
                            FieldGroup { title: "Mission" }
                            FieldGroup { title: "Propulsion" }
                            FieldGroup { title: "Body" }
                            Note { text: "State the body length in diameters or the diameter, one of them." }
                            RFSegmentedControl {
                                objectName: "sizingNose"
                                Layout.fillWidth: true
                                model: VehicleSizing.noseShapes
                                currentIndex: VehicleSizing.noseShapeIndex
                                onSelected: function (index) { VehicleSizing.setNoseShape(index) }
                            }
                            FieldGroup { title: "Tail fins, in diameters" }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.s; text: "Drag source" }
                            RFSegmentedControl {
                                objectName: "sizingDrag"
                                Layout.fillWidth: true
                                model: VehicleSizing.dragSources
                                currentIndex: VehicleSizing.dragSourceIndex
                                onSelected: function (index) { VehicleSizing.setDragSource(index) }
                            }
                            FieldGroup {
                                title: "Drag"
                                visible: VehicleSizing.dragSourceIndex === 0
                            }
                            RFSegmentedControl {
                                objectName: "sizingFinProfile"
                                Layout.fillWidth: true
                                visible: VehicleSizing.dragSourceIndex === 0
                                model: VehicleSizing.finProfiles
                                currentIndex: VehicleSizing.finProfileIndex
                                onSelected: function (index) { VehicleSizing.setFinProfile(index) }
                            }
                            Note {
                                visible: VehicleSizing.dragIsTable
                                text: "One row per line: M  C_D, on the body's cross-section. The first row is M = 0."
                            }
                            TextArea {
                                objectName: "sizingTable"
                                Layout.fillWidth: true
                                Layout.preferredHeight: 230
                                visible: VehicleSizing.dragIsTable
                                text: VehicleSizing.dragTableText
                                font.family: Typography.mono
                                font.pixelSize: Typography.meta
                                color: Theme.text
                                placeholderText: "0  0.42"
                                background: Rectangle {
                                    color: Theme.surfaceSunken
                                    border.width: 1
                                    border.color: Theme.controlBorder
                                    radius: 4
                                }
                                onEditingFinished: VehicleSizing.setDragTable(text)
                            }
                        }
                    }

                    Flickable {
                        objectName: "sizingResults"
                        clip: true
                        contentWidth: width
                        contentHeight: res.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: res
                            width: parent.width - Metrics.spacing.m
                            spacing: 2
                            Note { visible: !VehicleSizing.hasResult; text: "Press Size to fill this list." }
                            RFSectionLabel { text: "The sized rocket"; visible: VehicleSizing.hasResult }
                            QuantityRows { model: VehicleSizing.summaryModel }
                            RFSectionLabel {
                                Layout.topMargin: Metrics.spacing.m
                                text: "Compared, never adjusted"
                                visible: VehicleSizing.hasResult
                            }
                            QuantityRows { model: VehicleSizing.checkModel }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Advisories" }
                            Repeater {
                                model: VehicleSizing.diagnosticModel
                                delegate: Note {
                                    required property string message
                                    required property string tone
                                    objectName: "sizingDiagnostic"
                                    Layout.bottomMargin: Metrics.spacing.s
                                    text: message
                                    color: tone === "info" ? Theme.textMuted : Theme.warning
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
                            Note {
                                visible: !VehicleSizing.hasResult
                                text: "The equations appear with the numbers of your rocket."
                            }
                            Repeater {
                                model: VehicleSizing.equationModel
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
                            RFSectionLabel { text: "What the sizing assumes" }
                            Repeater {
                                model: VehicleSizing.assumptionModel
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

    // ---- the search player: moves a stored frame index, computes nothing ----
    function replay() {
        if (VehicleSizing.frameCount < 2) return
        VehicleSizing.setFrame(0)
        player.restart()
    }
    Timer {
        id: player
        interval: 550
        repeat: true
        onTriggered: {
            if (VehicleSizing.frameIndex >= VehicleSizing.frameCount - 1) { player.stop(); return }
            VehicleSizing.setFrame(VehicleSizing.frameIndex + 1)
        }
    }
}
