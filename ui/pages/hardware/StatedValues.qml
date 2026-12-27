import QtQuick
import QtQuick.Layouts
import "../../theme"
import "../../components"

/* The stated values of a hardware page: fixed for the example, typed for the described object. */
ColumnLayout {
    id: root

    property var controller
    property string prefix: "hardware"            // of the fields' object names
    spacing: Metrics.spacing.xs

    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: "Stated values"
            color: Theme.text
            font.family: Typography.sans
            font.pixelSize: Typography.groupLabel
            font.weight: Typography.semibold
        }
        RFToolButton {
            objectName: root.prefix + "CopyExample"
            visible: root.controller.inputsEditable
            text: "Use example values"
            tooltip: "Illustrative values, not a material specification"
            onClicked: root.controller.copyExampleValues()
        }
    }
    Words {
        text: root.controller.inputsEditable ? root.controller.missing
                                             : "The example's values are illustrative and fixed."
    }
    GridLayout {
        Layout.fillWidth: true
        columns: 2
        columnSpacing: Metrics.spacing.s
        rowSpacing: Metrics.spacing.s
        Repeater {
            model: root.controller.fields
            ColumnLayout {
                id: cell
                required property int index
                required property string fieldKey
                required property string fieldGroup
                required property string fieldLabel
                required property string fieldUnit
                required property real fieldStep
                required property string fieldText
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.alignment: Qt.AlignBottom
                spacing: Metrics.spacing.xs
                Text {
                    visible: cell.fieldGroup !== ""
                    text: cell.fieldGroup
                    color: Theme.textSecondary
                    font.family: Typography.sans
                    font.pixelSize: Typography.bodySmall
                    font.weight: Typography.semibold
                }
                RFNumberField {
                    objectName: root.prefix + "_" + cell.fieldKey
                    Layout.fillWidth: true
                    label: cell.fieldLabel
                    unit: cell.fieldUnit
                    step: cell.fieldStep
                    text: cell.fieldText
                    readOnly: !root.controller.inputsEditable
                    onEdited: root.controller.setInput(cell.fieldKey, text)
                }
            }
        }
    }
}
