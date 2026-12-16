import QtQuick
import QtQuick.Controls
import RocketForge 1.0
import "../theme"
import "../components"

/*
 * The components of the recorded concept, in the order of the record. Selection
 * is shared with the drawing. Without a record the list is empty and says so.
 */
Flickable {
    id: root

    property string selectedKey: ""
    signal componentSelected(string key)

    contentWidth: width
    contentHeight: column.implicitHeight
    boundsBehavior: Flickable.StopAtBounds
    clip: true
    ScrollBar.vertical: RFScrollBar {}

    Column {
        id: column
        width: parent.width

        Text {
            x: Metrics.spacing.m + Metrics.spacing.xs
            width: parent.width - x * 2
            bottomPadding: Metrics.spacing.s
            wrapMode: Text.WordWrap
            text: EngineConcept.hasResult ? EngineConcept.schematicTitle : "No concept recorded."
            color: EngineConcept.hasResult ? Theme.text : Theme.textMuted
            font.family: Typography.sans
            font.pixelSize: Typography.body
            font.weight: EngineConcept.hasResult ? Typography.semibold : Typography.regular
        }
        Repeater {
            model: EngineConcept.schematicBoxes
            delegate: RFNavItem {
                required property string boxKey
                required property string boxTitle
                objectName: "designItem_" + boxKey
                width: column.width
                indent: Metrics.spacing.m
                label: boxTitle
                current: boxKey === root.selectedKey
                onActivated: root.componentSelected(current ? "" : boxKey)
            }
        }
    }
}
