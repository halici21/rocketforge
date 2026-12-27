import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../theme"
import "../components"
import "../components/viewport"
import "hardware"

/*
 * Tank Hardware - the two propellant tanks and their gas bottles as solid parts, their expulsion
 * and the stress of their pressure (docs/engineering/design/HW3_TANK_HARDWARE.md).
 *
 * The volumes and pressures are the Propulsion System pages'; the walls and the lines are sized
 * here. Nothing here changes those results.
 */
Item {
    id: page

    signal workspaceRequested(int index)

    readonly property var modes: ["parts", "expulsion", "stress"]
    readonly property var tones: ({ oxidiser: Theme.series[0], fuel: Theme.series[5] })
    property int view: 0
    readonly property string mode: modes[view]
    property string selected: ""
    property var hiddenParts: ({})
    property bool started: false
    readonly property bool shown: started && TankHardware.hasModel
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
    Timer { interval: 60; running: true; onTriggered: { page.started = true; TankHardware.open() } }
    Component.onDestruction: TankHardware.close()
    Connections {
        target: TankHardware
        function onChanged() { page.selected = "" }
    }
    // An expulsion plays in ten seconds, whatever it lasts.
    FrameAnimation {
        id: player
        onTriggered: {
            TankHardware.setShare(TankHardware.share + frameTime / 10)
            if (TankHardware.share >= 1)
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
            title: "Tank Hardware"
            subtitle: "Tanks, gas bottles and lines as solid parts, the liquid that leaves, and the stress in the walls"
            trailing: Component {
                RFSegmentedControl {
                    objectName: "tankHardwareSource"
                    implicitWidth: 300
                    model: ["Computed tanks", "Example tanks"]
                    currentIndex: TankHardware.exampleShown ? 1 : 0
                    onSelected: index => TankHardware.showExample(index === 1)
                    Accessible.role: Accessible.PageTabList
                    Accessible.name: "Which tanks the page shows"
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Metrics.spacing.m

            // ---- the tanks ------------------------------------------------------
            RFPanel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentSpacing: Metrics.spacing.s

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.m
                    RFSegmentedControl {
                        objectName: "tankHardwareView"
                        implicitWidth: 330
                        model: ["Parts", "Expulsion", "Stress"]
                        currentIndex: page.view
                        onSelected: index => page.show(index)
                        Accessible.role: Accessible.PageTabList
                        Accessible.name: "What the view shows"
                    }
                    Text {
                        objectName: "tankHardwareTitle"
                        Layout.fillWidth: true
                        text: TankHardware.exampleShown ? "Example: " + TankHardware.title : TankHardware.title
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
                        objectName: "tankHardwareViewport"
                        anchors.fill: parent
                        active: page.shown && gpu.available
                        source: Qt.resolvedUrl("hardware/TankView3D.qml")
                        onLoaded: {
                            item.objectName = "tankHardwareScene"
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
                        objectName: "tankHardwareEmpty"
                        visible: !viewport.active
                        anchors.centerIn: parent
                        width: Math.min(560, parent.width - 40)
                        title: !page.started ? "Building the solid model"
                             : !TankHardware.hasModel ? "No tanks to draw"
                             : "No 3D view here"
                        body: !page.started ? ""
                            : !TankHardware.hasModel ? TankHardware.message
                            : gpu.reason + " The sizes beside it are the same."
                    }
                    PickedPart {
                        visible: page.selected !== "" && page.mode === "parts"
                        anchors.left: parent.left
                        anchors.bottom: parent.bottom
                        prefix: "tankHardware"
                        model: TankHardware.parts
                        selected: page.selected
                        onHideRequested: key => { page.setHidden(key, true); page.selected = "" }
                    }
                }

                RowLayout {                              // the expulsion
                    visible: page.shown && page.mode !== "parts"
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.m
                    RFToolButton {
                        objectName: "tankHardwarePlay"
                        implicitWidth: 64
                        text: player.running ? "Pause" : "Play"
                        tooltip: "The whole expulsion in ten seconds"
                        checked: player.running
                        onClicked: {
                            if (player.running) { player.stop(); return }
                            if (TankHardware.share >= 1)
                                TankHardware.setShare(0)
                            player.start()
                        }
                    }
                    RFSlider {
                        objectName: "tankHardwareShare"
                        Layout.fillWidth: true
                        showTicks: false
                        value: TankHardware.share
                        onMoved: { player.stop(); TankHardware.setShare(value) }
                        Accessible.name: "Share of the liquid that is out"
                    }
                    Text {
                        objectName: "tankHardwareClock"
                        Layout.preferredWidth: 76
                        horizontalAlignment: Text.AlignRight
                        text: Math.round(100 * TankHardware.share) + " % out"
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
                        visible: page.mode === "parts"
                        spacing: Metrics.spacing.xs
                        RFToolButton {
                            objectName: "tankHardwareSection"
                            text: "Section"
                            tooltip: "Cut the tanks open along their axes"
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
                            objectName: "tankHardwareExplode"
                            implicitWidth: 150
                            showTicks: false
                            value: page.scene ? page.scene.explode : 0
                            onMoved: page.scene.explode = value
                            Accessible.name: "Explode"
                        }
                        RFToolButton {
                            objectName: "tankHardwareShowAll"
                            visible: Object.keys(page.hiddenParts).length > 0
                            text: "Show all parts"
                            onClicked: page.hiddenParts = ({})
                        }
                    }
                    Row {
                        spacing: Metrics.spacing.xs
                        Repeater {
                            model: [{ key: "", text: "Whole" }, { key: "bottles", text: "Gas bottles" },
                                    { key: "outlets", text: "Outlets" }]
                            RFToolButton {
                                required property var modelData
                                objectName: "tankHardwareLook_" + modelData.text
                                visible: modelData.key !== "bottles" || TankHardware.places.bottles !== undefined
                                text: modelData.text
                                onClicked: page.scene.look(modelData.key)
                            }
                        }
                    }
                }
                Words {
                    visible: viewport.active
                    text: "Drag to turn, drag with the right button to move, scroll to zoom. "
                          + (page.mode === "stress" ? "Point at a wall to read its stress."
                             : page.mode === "expulsion" ? "Point at a part for its sizes." : "Click a part for its sizes.")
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
                    objectName: "tankHardwareNumbers"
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
                            objectName: "tankHardwareScale"
                            Layout.fillWidth: true
                            Layout.bottomMargin: Metrics.spacing.s
                            info: page.mode === "stress" ? (TankHardware.scales.stress || null) : null
                        }
                        SizeRows {                       // the tanks at this moment
                            objectName: "tankHardwareNow"
                            Layout.fillWidth: true
                            model: TankHardware.now
                            mode: page.mode
                        }
                        SizeRows {
                            Layout.fillWidth: true
                            model: TankHardware.rows
                            mode: page.mode
                        }

                        Repeater {                       // pressures during the expulsion
                            model: [{ key: "tank", label: "Tank pressure, bar" },
                                    { key: "bottle", label: "Bottle pressure, bar" }]
                            ColumnLayout {
                                id: chart
                                required property var modelData
                                readonly property var lines: TankHardware.curves[modelData.key] || []
                                visible: page.shown && page.mode === "expulsion" && lines.length > 0
                                Layout.fillWidth: true
                                Layout.topMargin: Metrics.spacing.s
                                spacing: Metrics.spacing.xs
                                RFLineChart {
                                    objectName: "tankHardwareCurve_" + chart.modelData.key
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 190
                                    xLabel: "Liquid out, %"
                                    yLabel: chart.modelData.label
                                    fillUnder: false
                                    logScale: false
                                    markerRegions: false
                                    yMin: 0
                                    series: chart.lines.map((line, k) => ({ points: line.points, label: line.label,
                                                                            color: page.tones[line.key], dashed: k === 1 }))
                                    markerX: 100 * TankHardware.share
                                }
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: Metrics.spacing.m
                                    Repeater {
                                        model: chart.lines
                                        Row {
                                            required property var modelData
                                            spacing: Metrics.spacing.xs
                                            Rectangle { width: 14; height: 3; anchors.verticalCenter: parent.verticalCenter; color: page.tones[parent.modelData.key] }
                                            Text { text: parent.modelData.label; color: Theme.textSecondary; font.family: Typography.sans; font.pixelSize: Typography.meta }
                                        }
                                    }
                                }
                            }
                        }

                        Words {
                            objectName: "tankHardwareHonesty"
                            Layout.topMargin: Metrics.spacing.s
                            visible: TankHardware.hasModel
                            text: page.mode === "stress"
                                  ? "The colours are the thin wall's stress at the highest pressure. Bending where an end meets the barrel is in the ends' thickness but not in the colours. Not covered: openings, welds, supports, flight loads, cold and fatigue."
                                  : page.mode === "expulsion"
                                  ? "The gas is a perfect gas without heat from the walls or the liquid. The liquid is drawn at rest, and both tanks empty together."
                                  : "Chosen, not calculated: the tanks stand side by side under their bottles, the lines are short and straight. Not drawn, because nothing calculates them: regulators, valves, supports, baffles, insulation, and the thicker rings around openings."
                        }
                        Repeater {
                            model: page.mode === "expulsion" ? [] : TankHardware.notes
                            Words { required property string modelData; text: modelData; color: Theme.warning }
                        }

                        // ---- stated values ----
                        StatedValues {
                            visible: page.mode === "parts"
                            Layout.fillWidth: true
                            Layout.topMargin: Metrics.spacing.m
                            controller: TankHardware
                            prefix: "tankHardware"
                        }
                    }
                }
            }
        }
    }
}
