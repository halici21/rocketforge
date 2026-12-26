import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../theme"
import "../components"
import "../components/viewport"
import "enginehardware"

/*
 * Engine Hardware - the engine concept as solid parts, with its coolant and its gas
 * (docs/engineering/design/HW1_ENGINE_HARDWARE.md).
 *
 * Every size that carries a load, heat or a flow is calculated; the page says which rule made
 * it and what was only chosen. Nothing here records or changes a concept.
 */
Item {
    id: page

    signal workspaceRequested(int index)

    readonly property var modes: ["engine", "cooling", "gas"]
    property int view: 0
    readonly property string mode: modes[view]
    property string quantity: "speed"
    property string selected: ""
    property var hiddenParts: ({})
    property bool started: false
    readonly property bool shown: started && EngineHardware.hasModel
    readonly property var scene: viewport.item

    function setHidden(key, away) {
        var next = Object.assign({}, hiddenParts)
        next[key] = away
        hiddenParts = next
    }
    function show(index) {
        view = index
        selected = ""
        if (modes[index] === "gas" && EngineHardware.hasModel && !EngineHardware.gasReady)
            gasLater.start()
    }

    // The solid model takes a second or two: the page draws its frame first.
    Timer { id: firstPicture; interval: 60; running: true; onTriggered: { page.started = true; EngineHardware.open() } }
    Timer { id: gasLater; interval: 60; onTriggered: EngineHardware.needGas() }
    Component.onDestruction: EngineHardware.close()
    Connections {
        target: EngineHardware
        function onChanged() {
            if (page.mode === "cooling" && !EngineHardware.cooled)
                page.view = 0
            page.selected = ""
            if (page.mode === "gas" && EngineHardware.hasModel && !EngineHardware.gasReady)
                gasLater.start()
        }
    }

    RFViewportAvailability { id: gpu }

    component Words: Text {
        Layout.fillWidth: true
        visible: text !== ""
        wrapMode: Text.WordWrap
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.meta
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.m

        RFPageHeader {
            Layout.fillWidth: true
            title: "Engine Hardware"
            subtitle: "The engine concept as solid parts, its coolant and its hot gas"
            trailing: Component {
                RFSegmentedControl {
                    objectName: "hardwareSource"
                    implicitWidth: 300
                    model: ["Recorded concept", "Example engine"]
                    currentIndex: EngineHardware.exampleShown ? 1 : 0
                    onSelected: index => EngineHardware.showExample(index === 1)
                    Accessible.role: Accessible.PageTabList
                    Accessible.name: "Which engine the page shows"
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Metrics.spacing.m

            // ---- the engine -------------------------------------------------------
            RFPanel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentSpacing: Metrics.spacing.s

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.m
                    RFSegmentedControl {
                        objectName: "hardwareView"
                        implicitWidth: 330
                        model: ["Engine", "Cooling", "Hot gas"]
                        currentIndex: page.view
                        disabledIndices: EngineHardware.hasModel && !EngineHardware.cooled ? [1] : []
                        disabledNote: "This engine has no recorded cooling channel."
                        onSelected: index => page.show(index)
                        Accessible.role: Accessible.PageTabList
                        Accessible.name: "What the view shows"
                    }
                    Text {
                        objectName: "hardwareTitle"
                        Layout.fillWidth: true
                        text: EngineHardware.exampleShown ? "Example: " + EngineHardware.title : EngineHardware.title
                        visible: page.shown
                        elide: Text.ElideRight
                        color: Theme.textSecondary
                        font.family: Typography.sans
                        font.pixelSize: Typography.body
                    }
                    RFStatusChip {
                        visible: EngineHardware.stale
                        text: "Concept changed since it was recorded"
                        tone: "warning"
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Loader {
                        id: viewport
                        objectName: "hardwareViewport"
                        anchors.fill: parent
                        active: page.shown && gpu.available
                        source: Qt.resolvedUrl("enginehardware/HardwareView3D.qml")
                        onLoaded: {
                            item.objectName = "hardwareScene"
                            item.mode = Qt.binding(() => page.mode)
                            item.quantity = Qt.binding(() => page.quantity)
                            item.selected = Qt.binding(() => page.selected)
                            item.hiddenParts = Qt.binding(() => page.hiddenParts)
                            item.look("")
                        }
                    }
                    Connections {
                        target: viewport.item
                        ignoreUnknownSignals: true
                        function onPartPicked(key) { page.selected = key === page.selected ? "" : key }
                    }
                    RFEmptyState {
                        objectName: "hardwareEmpty"
                        visible: !viewport.active
                        anchors.centerIn: parent
                        width: Math.min(560, parent.width - 40)
                        title: !page.started ? "Building the solid model"
                             : !EngineHardware.hasModel ? "No engine to draw"
                             : "No 3D view here"
                        body: !page.started ? ""
                            : !EngineHardware.hasModel ? EngineHardware.message
                            : gpu.reason + " The sizes beside it are the same."
                    }
                    Rectangle {                      // the picked part
                        objectName: "hardwarePicked"
                        visible: page.selected !== "" && page.mode === "engine"
                        anchors.left: parent.left
                        anchors.bottom: parent.bottom
                        width: 300
                        height: picked.implicitHeight + 2 * Metrics.spacing.m
                        radius: Metrics.radius.m
                        color: Theme.surfaceElevated
                        border.width: Metrics.hairline
                        border.color: Theme.border
                        ColumnLayout {
                            id: picked
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: Metrics.spacing.m }
                            spacing: Metrics.spacing.xs
                            Repeater {
                                model: EngineHardware.parts
                                ColumnLayout {
                                    required property string partKey
                                    required property string partName
                                    required property string partText
                                    visible: partKey === page.selected
                                    Layout.fillWidth: true
                                    Words { text: parent.partName; color: Theme.text; font.pixelSize: Typography.body; font.weight: Typography.semibold }
                                    Words { text: parent.partText; color: Theme.textSecondary }
                                }
                            }
                            RFToolButton {
                                objectName: "hardwareHide"
                                text: "Hide this part"
                                onClicked: { page.setHidden(page.selected, true); page.selected = "" }
                            }
                        }
                    }
                }

                Flow {
                    visible: viewport.active
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.m
                    Row {
                        visible: page.mode === "engine"
                        spacing: Metrics.spacing.xs
                        RFToolButton {
                            objectName: "hardwareSection"
                            text: "Section"
                            tooltip: "Cut the engine open along its axis"
                            checked: page.scene ? page.scene.section : false
                            onClicked: page.scene.section = !page.scene.section
                        }
                        Text {
                            height: Metrics.controlHeightSmall
                            leftPadding: Metrics.spacing.s
                            rightPadding: Metrics.spacing.xs
                            verticalAlignment: Text.AlignVCenter
                            text: "Explode"
                            color: Theme.textSecondary
                            font.family: Typography.sans
                            font.pixelSize: Typography.bodySmall
                        }
                        RFSlider {
                            objectName: "hardwareExplode"
                            implicitWidth: 150
                            showTicks: false
                            value: page.scene ? page.scene.explode : 0
                            onMoved: page.scene.explode = value
                            Accessible.name: "Explode"
                        }
                        RFToolButton {
                            objectName: "hardwareShowAll"
                            visible: Object.keys(page.hiddenParts).length > 0
                            text: "Show all parts"
                            onClicked: page.hiddenParts = ({})
                        }
                    }
                    Row {
                        visible: page.mode === "gas"
                        spacing: Metrics.spacing.xs
                        Repeater {
                            model: [{ key: "speed", text: "Speed" }, { key: "temperature", text: "Temperature" },
                                    { key: "mach", text: "Mach" }, { key: "pressure", text: "Pressure" }]
                            RFToolButton {
                                required property var modelData
                                objectName: "hardwareGas_" + modelData.key
                                text: modelData.text
                                checked: page.quantity === modelData.key
                                onClicked: page.quantity = modelData.key
                            }
                        }
                    }
                    RFToolButton {
                        objectName: "hardwarePlay"
                        visible: page.mode !== "engine"
                        width: 56
                        text: page.scene && page.scene.playing ? "Pause" : "Play"
                        tooltip: "The marks move with the calculated speed, slowed down"
                        checked: page.scene ? page.scene.playing : false
                        onClicked: page.scene.playing = !page.scene.playing
                    }
                    Row {
                        spacing: Metrics.spacing.xs
                        Repeater {
                            model: [{ key: "", text: "Whole" }, { key: "throat", text: "Throat" }, { key: "injector", text: "Injector" }]
                            RFToolButton {
                                required property var modelData
                                objectName: "hardwareLook_" + modelData.text
                                text: modelData.text
                                onClicked: page.scene.look(modelData.key)
                            }
                        }
                    }
                }
                Words {
                    objectName: "hardwareHint"
                    visible: viewport.active
                    text: page.mode === "gas" && !EngineHardware.gasReady
                          ? (EngineHardware.gasNote !== "" ? EngineHardware.gasNote : "Working out the gas flow")
                          : "Drag to turn, drag with the right button to move, scroll to zoom. "
                            + (page.mode === "engine" ? "Click a part for its sizes." : "Point at the flow to read it.")
                }
            }

            // ---- the numbers ---------------------------------------------------------
            RFPanel {
                Layout.preferredWidth: 372
                Layout.fillHeight: true
                visible: page.started
                contentSpacing: Metrics.spacing.s

                Flickable {
                    id: side
                    objectName: "hardwareNumbers"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: width
                    contentHeight: numbers.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: side.contentHeight > side.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }

                    ColumnLayout {
                        id: numbers
                        width: side.width - Metrics.spacing.m
                        spacing: Metrics.spacing.xs

                        ScaleBar {
                            objectName: "hardwareScale"
                            Layout.fillWidth: true
                            Layout.bottomMargin: Metrics.spacing.s
                            info: page.mode === "cooling" ? (EngineHardware.scales.coolant || null)
                                : page.mode === "gas" ? (EngineHardware.scales[page.quantity] || null) : null
                        }
                        Repeater {
                            model: EngineHardware.rows
                            ColumnLayout {
                                id: row
                                required property string rowView
                                required property string rowTitle
                                required property string rowLabel
                                required property string rowText
                                required property string rowWhy
                                visible: rowView.split(" ").indexOf(page.mode) >= 0
                                Layout.fillWidth: true
                                spacing: 1
                                Text {
                                    visible: row.rowTitle !== ""
                                    Layout.topMargin: Metrics.spacing.s
                                    text: row.rowTitle
                                    color: Theme.text
                                    font.family: Typography.sans
                                    font.pixelSize: Typography.groupLabel
                                    font.weight: Typography.semibold
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    Text {
                                        Layout.fillWidth: true
                                        text: row.rowLabel
                                        elide: Text.ElideRight
                                        color: Theme.textSecondary
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.bodySmall
                                    }
                                    Text {
                                        text: row.rowText
                                        color: Theme.text
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.bodySmall
                                    }
                                }
                                Words { text: row.rowWhy }
                            }
                        }

                        // the channel's temperatures, with the place under the pointer
                        RFLineChart {
                            objectName: "hardwareCurve"
                            visible: page.mode === "cooling" && EngineHardware.cooled
                            Layout.fillWidth: true
                            Layout.topMargin: Metrics.spacing.s
                            Layout.preferredHeight: 230
                            readonly property var curves: EngineHardware.curves
                            xLabel: "Distance from the injector, mm"
                            yLabel: "Temperature, K"
                            fillUnder: false
                            logScale: false
                            markerRegions: false
                            yMin: 0
                            yMax: curves.top || NaN
                            series: curves.wall ? [
                                { points: curves.wall, color: Theme.series[5], label: "Wall, gas side" },
                                { points: curves.coolant, color: Theme.series[0], label: curves.coolantName }] : []
                            guides: curves.wall ? [{ value: curves.throat, axis: "x", label: "throat" }]
                                    .concat(curves.limit > 0 ? [{ value: curves.limit, axis: "y", label: "limit" }] : []) : []
                            markerX: page.scene && page.scene.channelMark >= 0 ? page.scene.channelMark : NaN
                        }

                        Words {
                            objectName: "hardwareHonesty"
                            Layout.topMargin: Metrics.spacing.s
                            visible: EngineHardware.hasModel
                            text: page.mode === "gas" ? EngineHardware.gasNote
                                : page.mode === "cooling" ? "One-dimensional channel (LIQ-15). Expected accuracy 10 to 20 %. Nothing here is measured."
                                : "Chosen, not calculated: fitting shapes, line lengths, corner radii and bolt lengths. Not drawn, because nothing calculates them: igniter, valves, sensors, thrust mount."
                        }
                        Repeater {
                            model: page.mode === "gas" ? [] : EngineHardware.notes
                            Words { required property string modelData; text: modelData; color: Theme.warning }
                        }

                        // ---- stated values ----
                        RowLayout {
                            visible: page.mode === "engine"
                            Layout.fillWidth: true
                            Layout.topMargin: Metrics.spacing.m
                            Text {
                                Layout.fillWidth: true
                                text: "Stated values"
                                color: Theme.text
                                font.family: Typography.sans
                                font.pixelSize: Typography.groupLabel
                                font.weight: Typography.semibold
                            }
                            RFToolButton {
                                objectName: "hardwareCopyExample"
                                visible: EngineHardware.inputsEditable
                                text: "Use example values"
                                tooltip: "Illustrative values, not a material specification"
                                onClicked: EngineHardware.copyExampleValues()
                            }
                        }
                        Words {
                            visible: page.mode === "engine"
                            text: EngineHardware.inputsEditable
                                  ? EngineHardware.missing
                                  : "The example's values are illustrative and fixed."
                        }
                        GridLayout {
                            visible: page.mode === "engine"
                            Layout.fillWidth: true
                            columns: 2
                            columnSpacing: Metrics.spacing.s
                            rowSpacing: Metrics.spacing.s
                            Repeater {
                                model: EngineHardware.fields
                                RFNumberField {
                                    required property string fieldKey
                                    required property string fieldLabel
                                    required property string fieldUnit
                                    required property real fieldStep
                                    required property string fieldText
                                    objectName: "hardware_" + fieldKey
                                    Layout.fillWidth: true
                                    label: fieldLabel
                                    unit: fieldUnit
                                    step: fieldStep
                                    text: fieldText
                                    readOnly: !EngineHardware.inputsEditable
                                    onEdited: EngineHardware.setInput(fieldKey, text)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
