import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * How the recorded concept answers the stated inputs of its page (LIQ-17): for
 * the row followed, one line per input with its elasticity and, where a range
 * is typed, the row at both ends and the swing beside its linear estimate.
 * The study records the concept again in the backend, one record per turn;
 * every number here comes from the EngineConcept controller.
 */
ColumnLayout {
    id: root

    spacing: Metrics.spacing.s

    readonly property int valueWidth: 76
    readonly property int barWidth: 70
    readonly property int numberWidth: 62
    readonly property int rangeWidth: 96
    readonly property int endWidth: 78

    component Caption: Text {
        Layout.fillWidth: true
        visible: text !== ""
        color: Theme.textSecondary
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }
    component Cell: Text {
        color: Theme.text
        font.family: Typography.mono
        font.pixelSize: Typography.meta
        elide: Text.ElideRight
        horizontalAlignment: Text.AlignRight
        verticalAlignment: Text.AlignVCenter
    }
    // A compact field for the range: one table line high, in the input's own unit.
    component RangeField: Item {
        id: field
        property string unit: ""
        property alias text: input.text
        signal edited()
        implicitHeight: 24
        TextInput {
            id: input
            anchors.left: parent.left
            anchors.right: unitLabel.visible ? unitLabel.left : parent.right
            anchors.rightMargin: unitLabel.visible ? 4 : 0
            anchors.verticalCenter: parent.verticalCenter
            horizontalAlignment: Text.AlignRight
            color: field.enabled ? Theme.text : Theme.textDisabled
            font.family: Typography.mono
            font.pixelSize: Typography.meta
            selectByMouse: true
            selectionColor: Theme.accent
            selectedTextColor: Theme.accentContrast
            activeFocusOnTab: true
            clip: true
            validator: DoubleValidator { locale: "C"; bottom: 0 }
            onEditingFinished: field.edited()
            Accessible.role: Accessible.EditableText
            Accessible.name: field.Accessible.name
        }
        Text {
            id: unitLabel
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            visible: field.unit !== ""
            text: field.unit
            color: Theme.textMuted
            font.family: Typography.sans
            font.pixelSize: Typography.meta
        }
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: !field.enabled ? Theme.divider
                 : input.activeFocus ? Theme.accent : Theme.controlBorder
        }
    }
    component Head: Text {
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        horizontalAlignment: Text.AlignRight
        elide: Text.ElideRight
    }

    Caption {
        objectName: "sensitivityNote"
        text: EngineConcept.sensitivityNote
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Metrics.spacing.m
        RFComboBox {
            objectName: "sensitivityOutput"
            Layout.fillWidth: true
            label: "Row followed"
            model: EngineConcept.sensitivityChoices
            currentIndex: EngineConcept.sensitivityOutput
            onActivated: function (index) { EngineConcept.chooseSensitivityOutput(index) }
        }
        ColumnLayout {
            Layout.alignment: Qt.AlignBottom
            spacing: 2
            Text {
                objectName: "sensitivityStatus"
                Layout.preferredWidth: 240
                horizontalAlignment: Text.AlignRight
                text: EngineConcept.sensitivityStatus
                color: EngineConcept.sensitivityStale ? Theme.warning : Theme.textMuted
                font.family: Typography.sans
                font.pixelSize: Typography.meta
                elide: Text.ElideRight
            }
            Rectangle {
                objectName: "sensitivityProgress"
                Layout.preferredWidth: 240
                height: 4
                radius: 2
                visible: EngineConcept.sensitivityRunning
                color: Theme.surfaceSunken
                Rectangle {
                    width: parent.width * EngineConcept.sensitivityProgress
                    height: parent.height
                    radius: 2
                    color: Theme.accent
                }
            }
        }
        RFButton {
            objectName: "sensitivityRun"
            Layout.alignment: Qt.AlignBottom
            text: EngineConcept.sensitivityRunning ? "Cancel" : "Run"
            variant: EngineConcept.sensitivityRunning ? "default" : "primary"
            enabled: EngineConcept.sensitivityRunning || EngineConcept.canRunSensitivity
            onClicked: EngineConcept.sensitivityRunning ? EngineConcept.cancelSensitivity()
                                                       : EngineConcept.runSensitivity()
        }
    }
    Caption {
        objectName: "sensitivityBlocker"
        color: Theme.warning
        text: EngineConcept.sensitivityBlocker
    }

    // ---- the table: header, then one line per input ----------------------
    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: Metrics.spacing.s
        Layout.rightMargin: 12
        spacing: Metrics.spacing.s
        Head { Layout.fillWidth: true; horizontalAlignment: Text.AlignLeft; text: "Input" }
        Head { Layout.preferredWidth: root.valueWidth; text: "Value" }
        Head {
            Layout.preferredWidth: root.barWidth + root.numberWidth + Metrics.spacing.s
            text: "Elasticity"
        }
        Head { Layout.preferredWidth: root.rangeWidth; text: "Range ±" }
        Head { Layout.preferredWidth: root.endWidth; text: "At −Δ" }
        Head { Layout.preferredWidth: root.endWidth; text: "At +Δ" }
        Head { Layout.preferredWidth: root.endWidth; text: "Swing" }
        Head { Layout.preferredWidth: root.endWidth; text: "Linear" }
    }
    RFDivider { Layout.fillWidth: true }

    Flickable {
        objectName: "sensitivityTable"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: width
        contentHeight: lines.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        opacity: EngineConcept.sensitivityStale ? 0.55 : 1
        ScrollBar.vertical: RFScrollBar {}

        ColumnLayout {
            id: lines
            width: parent.width - 12
            spacing: 0

            Repeater {
                model: EngineConcept.sensitivityModel
                delegate: ColumnLayout {
                    id: line
                    required property string inputKey
                    required property string inputLabel
                    required property string inputUnit
                    required property string inputValue
                    required property string elasticityText
                    required property real barFraction
                    required property string effectReason
                    required property string rangeText
                    required property string rangeIssue
                    required property string lowText
                    required property string highText
                    required property string swingText
                    required property string linearText
                    required property string endReason
                    required property string outputUnit
                    Layout.fillWidth: true
                    spacing: 0

                    RowLayout {
                        objectName: "sensitivityLine_" + line.inputKey
                        Layout.fillWidth: true
                        Layout.preferredHeight: 30
                        spacing: Metrics.spacing.s
                        Text {
                            Layout.fillWidth: true
                            text: Notation.rich(line.inputLabel)
                            textFormat: Notation.textFormat(line.inputLabel)
                            color: Theme.textSecondary
                            font.family: Typography.sans
                            font.pixelSize: Typography.meta
                            elide: Text.ElideRight
                            clip: true
                        }
                        Cell {
                            Layout.preferredWidth: root.valueWidth
                            text: line.inputValue + (line.inputUnit === "" ? "" : " " + line.inputUnit)
                            color: Theme.textSecondary
                        }
                        // The bar is the elasticity against the largest of this row; its sign is the text's.
                        Item {
                            Layout.preferredWidth: root.barWidth
                            Layout.fillHeight: true
                            Rectangle {
                                anchors.verticalCenter: parent.verticalCenter
                                x: parent.width / 2 - 0.5
                                width: 1
                                height: 14
                                color: Theme.border
                            }
                            Rectangle {
                                anchors.verticalCenter: parent.verticalCenter
                                height: 8
                                width: Math.abs(line.barFraction) * parent.width / 2
                                x: line.barFraction < 0 ? parent.width / 2 - width : parent.width / 2
                                color: line.barFraction < 0 ? Theme.series[5] : Theme.series[0]
                            }
                        }
                        Cell {
                            objectName: "sensitivityElasticity_" + line.inputKey
                            Layout.preferredWidth: root.numberWidth
                            text: line.elasticityText
                            color: text === "—" ? Theme.textMuted : Theme.text
                        }
                        RangeField {
                            objectName: "sensitivityRange_" + line.inputKey
                            Layout.preferredWidth: root.rangeWidth
                            Layout.alignment: Qt.AlignVCenter
                            Accessible.name: "Range of " + line.inputKey
                            unit: line.inputUnit
                            text: line.rangeText
                            enabled: !EngineConcept.sensitivityRunning
                            onEdited: EngineConcept.setSensitivityRange(line.inputKey, text)
                        }
                        Cell {
                            Layout.preferredWidth: root.endWidth
                            text: line.lowText
                            color: text === "—" ? Theme.textMuted : Theme.text
                        }
                        Cell {
                            Layout.preferredWidth: root.endWidth
                            text: line.highText
                            color: text === "—" ? Theme.textMuted : Theme.text
                        }
                        Cell {
                            objectName: "sensitivitySwing_" + line.inputKey
                            Layout.preferredWidth: root.endWidth
                            text: line.swingText
                            color: text === "—" ? Theme.textMuted : Theme.text
                        }
                        Cell {
                            Layout.preferredWidth: root.endWidth
                            text: line.linearText
                            color: Theme.textMuted
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        Layout.leftMargin: Metrics.spacing.m
                        Layout.bottomMargin: 2
                        visible: text !== ""
                        text: [line.rangeIssue, line.effectReason, line.endReason]
                              .filter(function (s) { return s !== "" }).join(" · ")
                        color: line.rangeIssue !== "" ? Theme.warning : Theme.textMuted
                        font.family: Typography.sans
                        font.pixelSize: Typography.meta
                        wrapMode: Text.WordWrap
                    }
                }
            }
        }
    }
    Caption {
        objectName: "sensitivityUnits"
        visible: EngineConcept.hasSensitivity && EngineConcept.sensitivityOutput >= 0
        color: Theme.textMuted
        text: "Elasticity: the share the row moves for a share of the input. The ends, the swing and "
              + "the linear estimate 2Δ·∂y/∂x are in the row's unit"
              + (EngineConcept.sensitivityUnit === "" ? "." : ", " + EngineConcept.sensitivityUnit + ".")
    }
}
