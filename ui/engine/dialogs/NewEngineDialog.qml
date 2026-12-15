import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"
import "../model"
import "../visuals"

/*
 * Starting a sketch: a name and a cycle, nothing more. It starts an empty canvas
 * with a cycle in mind; it does not lay one out, and no engine follows from it.
 * Engines are sized in the Liquid Engine group and recorded on Engine Concept.
 */
Popup {
    id: root

    signal created(string name, string architecture)

    property int selectedIndex: 5     // Custom: no cycle is chosen for the user

    readonly property var template_: cycleTemplates[selectedIndex]

    // Interface text: a thumbnail and one sentence per cycle.
    readonly property var cycleTemplates: [
        {
            id: "pressure-fed", name: "Pressure-Fed",
            description: "Tank pressure feeds the injector directly. No turbomachinery.",
            boxes: [ { label: "F tank", col: 0, row: 0 }, { label: "O tank", col: 0, row: 1 },
                     { label: "Inj", col: 1, row: 0.5 }, { label: "Cc", col: 2, row: 0.5 },
                     { label: "Noz", col: 3, row: 0.5 } ],
            links: [ [0, 2], [1, 2], [2, 3], [3, 4] ]
        },
        {
            id: "gas-generator", name: "Gas Generator",
            description: "A small gas generator drives the turbopump and exhausts overboard.",
            boxes: [ { label: "F tank", col: 0, row: 0 }, { label: "O tank", col: 0, row: 1.6 },
                     { label: "Pump", col: 1, row: 0 }, { label: "Pump", col: 1, row: 1.6 },
                     { label: "GG", col: 1.9, row: 2.5 }, { label: "Turb", col: 2.8, row: 2.5 },
                     { label: "Inj", col: 2, row: 0.8 }, { label: "Cc", col: 2.9, row: 0.8 },
                     { label: "Noz", col: 3.8, row: 0.8 } ],
            links: [ [0, 2], [1, 3], [2, 6], [3, 6], [6, 7], [7, 8], [2, 4], [3, 4], [4, 5] ]
        },
        {
            id: "expander", name: "Expander",
            description: "Fuel heated in the cooling jacket drives the turbine before injection.",
            boxes: [ { label: "F tank", col: 0, row: 0 }, { label: "O tank", col: 0, row: 1.6 },
                     { label: "Pump", col: 1, row: 0 }, { label: "Pump", col: 1, row: 1.6 },
                     { label: "Jkt", col: 1.9, row: 0 }, { label: "Turb", col: 2.8, row: 0 },
                     { label: "Inj", col: 2.4, row: 1.6 }, { label: "Cc", col: 3.3, row: 1.6 },
                     { label: "Noz", col: 4.2, row: 1.6 } ],
            links: [ [0, 2], [1, 3], [2, 4], [4, 5], [5, 6], [3, 6], [6, 7], [7, 8] ]
        },
        {
            id: "staged", name: "Staged Combustion",
            description: "A fuel-rich preburner drives the turbine; its exhaust is burned in the chamber.",
            boxes: [ { label: "F tank", col: 0, row: 0 }, { label: "O tank", col: 0, row: 1.6 },
                     { label: "Pump", col: 1, row: 0 }, { label: "Pump", col: 1, row: 1.6 },
                     { label: "PB", col: 1.9, row: 0.4 }, { label: "Turb", col: 2.7, row: 0.4 },
                     { label: "Inj", col: 3.4, row: 1.1 }, { label: "Cc", col: 4.2, row: 1.1 },
                     { label: "Noz", col: 5, row: 1.1 } ],
            links: [ [0, 2], [1, 3], [2, 4], [3, 4], [4, 5], [5, 6], [3, 6], [6, 7], [7, 8] ]
        },
        {
            id: "full-flow", name: "Full-Flow Staged",
            description: "Two preburners drive separate turbopumps; both streams enter the chamber.",
            boxes: [ { label: "F tank", col: 0, row: 0 }, { label: "O tank", col: 0, row: 2 },
                     { label: "Pump", col: 1, row: 0 }, { label: "Pump", col: 1, row: 2 },
                     { label: "PB f", col: 1.9, row: 0 }, { label: "PB o", col: 1.9, row: 2 },
                     { label: "Trb", col: 2.7, row: 0 }, { label: "Trb", col: 2.7, row: 2 },
                     { label: "Inj", col: 3.5, row: 1 }, { label: "Cc", col: 4.3, row: 1 },
                     { label: "Noz", col: 5.1, row: 1 } ],
            links: [ [0, 2], [1, 3], [2, 4], [3, 5], [4, 6], [5, 7], [6, 8], [7, 8], [8, 9], [9, 10] ]
        },
        {
            id: "custom", name: "Custom",
            description: "Start from an empty canvas and place components yourself.",
            boxes: [],
            links: []
        }
    ]

    width: 680
    height: 460
    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    closePolicy: Popup.CloseOnEscape
    padding: Metrics.spacing.xxl

    Overlay.modal: Rectangle {
        color: Qt.rgba(0, 0, 0, Theme.isDark ? 0.55 : 0.28)
    }

    background: Rectangle {
        color: Theme.surface
        radius: Metrics.radius.xl
        border.width: Metrics.hairline
        border.color: Theme.border
    }

    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Motion.base }
            NumberAnimation { property: "scale"; from: 0.985; to: 1; duration: Motion.base
                              easing.type: Motion.standard }
        }
    }
    exit: Transition {
        NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Motion.fast }
    }

    onOpened: nameField.forceActiveFocus()

    ColumnLayout {
        anchors.fill: parent
        spacing: Metrics.spacing.l

        Column {
            Layout.fillWidth: true
            spacing: 2

            Text {
                text: "New sketch"
                color: Theme.text
                font.family: Typography.sans
                font.pixelSize: Typography.pageTitle - 3
                font.weight: Typography.semibold
            }
            Text {
                text: "Name the sketch and choose the cycle it is about."
                color: Theme.textMuted
                font.family: Typography.sans
                font.pixelSize: Typography.bodySmall
            }
        }

        RFTextField {
            id: nameField
            Layout.preferredWidth: 280
            label: "Name"
            text: "Sketch"
        }

        RFSectionLabel { text: "Architecture" }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Metrics.spacing.l

            // ---- cycle list ----
            Rectangle {
                Layout.preferredWidth: 210
                Layout.fillHeight: true
                color: Theme.surfaceSubtle
                radius: Metrics.radius.l
                border.width: Metrics.hairline
                border.color: Theme.border

                Column {
                    anchors.fill: parent
                    anchors.margins: Metrics.spacing.xs

                    Repeater {
                        model: root.cycleTemplates

                        delegate: RFNavItem {
                            required property var modelData
                            required property int index
                            width: parent.width
                            indent: Metrics.spacing.s
                            label: modelData.name
                            current: index === root.selectedIndex
                            onActivated: root.selectedIndex = index
                        }
                    }
                }
            }

            // ---- preview ----
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: Theme.surfaceSubtle
                radius: Metrics.radius.l
                border.width: Metrics.hairline
                border.color: Theme.border

                CycleThumbnail {
                    anchors.fill: parent
                    anchors.margins: Metrics.spacing.l
                    anchors.bottomMargin: description.height + Metrics.spacing.l
                    boxes: root.template_.boxes
                    links: root.template_.links
                }

                Text {
                    id: description
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.margins: Metrics.spacing.l
                    text: root.template_.description
                    wrapMode: Text.WordWrap
                    lineHeight: Typography.proseLineHeight
                    lineHeightMode: Text.ProportionalHeight
                    color: Theme.textMuted
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Metrics.spacing.s

            Text {
                Layout.fillWidth: true
                text: "The cycle is a name on the sketch. Components are not placed for you."
                color: Theme.textMuted
                font.family: Typography.sans
                font.pixelSize: Typography.meta
            }

            RFButton {
                text: "Cancel"
                variant: "quiet"
                compact: true
                onClicked: root.close()
            }

            RFButton {
                text: "Create sketch"
                variant: "primary"
                compact: true
                onClicked: {
                    root.created(nameField.text, root.template_.name)
                    root.close()
                }
            }
        }
    }
}
