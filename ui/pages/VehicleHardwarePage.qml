import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../theme"
import "../components"
import "../components/viewport"
import "hardware"

/*
 * Vehicle Hardware - the vehicle as solid parts, its liquids during the burn and the loads of
 * its flight (docs/engineering/design/HW2_VEHICLE_HARDWARE.md).
 *
 * The skin, the tanks and the fins are sized; what the vehicle model does not know is not drawn.
 * Nothing here changes the vehicle.
 */
Item {
    id: page

    signal workspaceRequested(int index)

    readonly property var modes: ["body", "burn", "loads"]
    property int view: 0
    readonly property string mode: modes[view]
    property string selected: ""
    property var hiddenParts: ({})
    property bool started: false
    readonly property bool shown: started && VehicleHardware.hasModel
    readonly property var scene: viewport.item

    function setHidden(key, away) {
        var next = Object.assign({}, hiddenParts)
        next[key] = away
        hiddenParts = next
    }
    function show(index) {
        view = index
        selected = ""
        player.stop()
    }

    // The solid model takes a second or two: the page draws its frame first.
    Timer { interval: 60; running: true; onTriggered: { page.started = true; VehicleHardware.open() } }
    Component.onDestruction: VehicleHardware.close()
    Connections {
        target: VehicleHardware
        function onChanged() { page.selected = "" }
    }
    // A burn plays in ten seconds, whatever it lasts.
    FrameAnimation {
        id: player
        onTriggered: {
            var next = VehicleHardware.time + frameTime * VehicleHardware.burnTime / 10
            VehicleHardware.setTime(next)
            if (next >= VehicleHardware.burnTime)
                stop()
        }
    }

    RFViewportAvailability { id: gpu }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.m

        RFPageHeader {
            Layout.fillWidth: true
            title: "Vehicle Hardware"
            subtitle: "The vehicle as solid parts, its liquids during the burn and the loads of its flight"
            trailing: Component {
                RFSegmentedControl {
                    objectName: "vehicleHardwareSource"
                    implicitWidth: 300
                    model: ["Vehicle in use", "Example vehicle"]
                    currentIndex: VehicleHardware.exampleShown ? 1 : 0
                    onSelected: index => VehicleHardware.showExample(index === 1)
                    Accessible.role: Accessible.PageTabList
                    Accessible.name: "Which vehicle the page shows"
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Metrics.spacing.m

            // ---- the vehicle ------------------------------------------------------
            RFPanel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentSpacing: Metrics.spacing.s

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.m
                    RFSegmentedControl {
                        objectName: "vehicleHardwareView"
                        implicitWidth: 330
                        model: ["Body", "Burn", "Loads"]
                        currentIndex: page.view
                        onSelected: index => page.show(index)
                        Accessible.role: Accessible.PageTabList
                        Accessible.name: "What the view shows"
                    }
                    Text {
                        objectName: "vehicleHardwareTitle"
                        Layout.fillWidth: true
                        text: VehicleHardware.exampleShown ? "Example: " + VehicleHardware.title : VehicleHardware.title
                        visible: page.shown
                        elide: Text.ElideRight
                        color: Theme.textSecondary
                        font.family: Typography.sans
                        font.pixelSize: Typography.body
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Loader {
                        id: viewport
                        objectName: "vehicleHardwareViewport"
                        anchors.fill: parent
                        active: page.shown && gpu.available
                        source: Qt.resolvedUrl("hardware/VehicleView3D.qml")
                        onLoaded: {
                            item.objectName = "vehicleHardwareScene"
                            item.mode = Qt.binding(() => page.mode)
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
                        objectName: "vehicleHardwareEmpty"
                        visible: !viewport.active
                        anchors.centerIn: parent
                        width: Math.min(560, parent.width - 40)
                        title: !page.started ? "Building the solid model"
                             : !VehicleHardware.hasModel ? "No vehicle to draw"
                             : "No 3D view here"
                        body: !page.started ? ""
                            : !VehicleHardware.hasModel ? VehicleHardware.message
                            : gpu.reason + " The sizes beside it are the same."
                    }
                    PickedPart {
                        visible: page.selected !== "" && page.mode === "body"
                        anchors.left: parent.left
                        anchors.bottom: parent.bottom
                        prefix: "vehicleHardware"
                        model: VehicleHardware.parts
                        selected: page.selected
                        onHideRequested: key => { page.setHidden(key, true); page.selected = "" }
                    }
                }

                RowLayout {                              // the burn
                    visible: page.shown && page.mode === "burn"
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.m
                    RFToolButton {
                        objectName: "vehicleHardwarePlay"
                        implicitWidth: 64
                        text: player.running ? "Pause" : "Play"
                        tooltip: "The whole burn in ten seconds"
                        checked: player.running
                        onClicked: {
                            if (player.running) { player.stop(); return }
                            if (VehicleHardware.time >= VehicleHardware.burnTime)
                                VehicleHardware.setTime(0)
                            player.start()
                        }
                    }
                    RFSlider {
                        objectName: "vehicleHardwareTime"
                        Layout.fillWidth: true
                        from: 0
                        to: Math.max(0.001, VehicleHardware.burnTime)
                        showTicks: false
                        value: VehicleHardware.time
                        onMoved: { player.stop(); VehicleHardware.setTime(value) }
                        Accessible.name: "Time of the burn"
                    }
                    Text {
                        objectName: "vehicleHardwareClock"
                        Layout.preferredWidth: 64
                        horizontalAlignment: Text.AlignRight
                        text: VehicleHardware.burn.timeText || ""
                        color: Theme.text
                        font.family: Typography.mono
                        font.pixelSize: Typography.bodySmall
                    }
                }
                Flow {
                    visible: viewport.active
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.m
                    Row {
                        visible: page.mode === "body"
                        spacing: Metrics.spacing.xs
                        RFToolButton {
                            objectName: "vehicleHardwareSection"
                            text: "Section"
                            tooltip: "Cut the vehicle open along its axis"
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
                            objectName: "vehicleHardwareExplode"
                            implicitWidth: 150
                            showTicks: false
                            value: page.scene ? page.scene.explode : 0
                            onMoved: page.scene.explode = value
                            Accessible.name: "Explode"
                        }
                        RFToolButton {
                            objectName: "vehicleHardwareShowAll"
                            visible: Object.keys(page.hiddenParts).length > 0
                            text: "Show all parts"
                            onClicked: page.hiddenParts = ({})
                        }
                    }
                    Row {
                        spacing: Metrics.spacing.xs
                        Repeater {
                            model: [{ key: "", text: "Whole" }, { key: "nose", text: "Nose" },
                                    { key: "tanks", text: "Tanks" }, { key: "engine", text: "Engine" }]
                            RFToolButton {
                                required property var modelData
                                objectName: "vehicleHardwareLook_" + modelData.text
                                visible: modelData.key !== "tanks" || VehicleHardware.places.tankTop !== undefined
                                text: modelData.key === "engine" && !VehicleHardware.hasEngine ? "Aft end" : modelData.text
                                onClicked: page.scene.look(modelData.key)
                            }
                        }
                    }
                }
                Words {
                    visible: viewport.active
                    text: "Drag to turn, drag with the right button to move, scroll to zoom. "
                          + (page.mode === "loads" ? "Point at the skin to read its loads."
                             : page.mode === "burn" ? "Point at a part for its sizes." : "Click a part for its sizes.")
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
                    objectName: "vehicleHardwareNumbers"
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
                            objectName: "vehicleHardwareScale"
                            Layout.fillWidth: true
                            Layout.bottomMargin: Metrics.spacing.s
                            info: page.mode === "loads" ? (VehicleHardware.scales.loads || null) : null
                        }
                        ColumnLayout {                   // the burn's own numbers
                            visible: page.shown && page.mode === "burn"
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.xs
                            Repeater {
                                model: [{ label: "Time", key: "timeText" }, { label: "Mass", key: "massText" },
                                        { label: "Centre of gravity, from the nose", key: "cgText" },
                                        { label: "Centre of pressure", key: "cpText" },
                                        { label: "Static margin", key: "marginText" }]
                                RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.label
                                        color: Theme.textSecondary
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.bodySmall
                                    }
                                    Text {
                                        objectName: "vehicleHardwareBurn_" + modelData.key
                                        text: VehicleHardware.burn[modelData.key] || ""
                                        color: Theme.text
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.bodySmall
                                    }
                                }
                            }
                            Words {
                                visible: VehicleHardware.liquid
                                text: "The liquids sink in their tanks, so the centre of gravity differs from Vehicle Stability, "
                                      + "which keeps the propellant's centre at one place."
                            }
                        }
                        SizeRows {
                            Layout.fillWidth: true
                            model: VehicleHardware.rows
                            mode: page.mode
                        }

                        Repeater {                       // loads along the body
                            model: [{ key: "moment", tone: 5 }, { key: "compression", tone: 0 }]
                            RFLineChart {
                                required property var modelData
                                objectName: "vehicleHardwareCurve_" + modelData.key
                                visible: page.shown && page.mode === "loads"
                                Layout.fillWidth: true
                                Layout.topMargin: Metrics.spacing.s
                                Layout.preferredHeight: 190
                                readonly property var points: VehicleHardware.curves[modelData.key] || null
                                readonly property string words: VehicleHardware.curves[modelData.key + "Label"] || ""
                                xLabel: "Distance from the nose, m"
                                yLabel: words
                                fillUnder: false
                                logScale: false
                                markerRegions: false
                                yMin: 0
                                series: points ? [{ points: points, color: Theme.series[modelData.tone], label: words }] : []
                                markerX: page.scene && page.scene.loadMark >= 0 ? page.scene.loadMark : NaN
                            }
                        }

                        Words {
                            objectName: "vehicleHardwareHonesty"
                            Layout.topMargin: Metrics.spacing.s
                            visible: VehicleHardware.hasModel
                            text: page.mode === "loads"
                                  ? "One instant of a rigid vehicle below Mach 1. Not covered: gusts, bending vibration, a turned engine, separation, landing, and speeds above Mach 1, where the loads can be higher."
                                  : page.mode === "burn"
                                  ? (VehicleHardware.liquid ? "The liquids are drawn at rest: no sloshing."
                                                            : "The propellant is drawn full: its burning surface is not known here.")
                                  : !VehicleHardware.liquid
                                  ? "Chosen, not calculated: the propellant is a full cylinder without a bore, fin edges are square. Not drawn, because nothing calculates them: payload, avionics, frames, joints, motor case and nozzle."
                                  : "Chosen, not calculated: the oxidiser tank is ahead, tank ends are 2:1 ellipses, fin edges are square. Not drawn, because nothing calculates them: payload, avionics, frames, joints, pipes between the tanks and the engine."
                        }
                        Repeater {
                            model: page.mode === "burn" ? [] : VehicleHardware.notes
                            Words { required property string modelData; text: modelData; color: Theme.warning }
                        }

                        // ---- stated values ----
                        RFSegmentedControl {
                            objectName: "vehicleHardwareKind"
                            visible: page.mode === "body" && VehicleHardware.inputsEditable
                            Layout.fillWidth: true
                            Layout.topMargin: Metrics.spacing.m
                            model: ["Two liquid tanks", "Solid propellant"]
                            currentIndex: VehicleHardware.liquid ? 0 : 1
                            onSelected: index => VehicleHardware.setLiquid(index === 0)
                            Accessible.name: "Kind of propellant"
                        }
                        StatedValues {
                            visible: page.mode === "body"
                            Layout.fillWidth: true
                            Layout.topMargin: Metrics.spacing.s
                            controller: VehicleHardware
                            prefix: "vehicleHardware"
                        }
                    }
                }
            }
        }
    }
}
