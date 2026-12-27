import QtQuick
import QtQuick.Layouts
import "../../theme"
import "../../components"

/* The card of the part that was clicked: its name, its sizes, and a way to hide it. */
Rectangle {
    id: root

    property var model
    property string selected: ""
    property string prefix: "hardware"
    signal hideRequested(string key)

    objectName: prefix + "Picked"
    width: 300
    height: column.implicitHeight + 2 * Metrics.spacing.m
    radius: Metrics.radius.m
    color: Theme.surfaceElevated
    border.width: Metrics.hairline
    border.color: Theme.border
    ColumnLayout {
        id: column
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: Metrics.spacing.m }
        spacing: Metrics.spacing.xs
        Repeater {
            model: root.model
            ColumnLayout {
                required property string partKey
                required property string partName
                required property string partText
                visible: partKey === root.selected
                Layout.fillWidth: true
                Words { text: parent.partName; color: Theme.text; font.pixelSize: Typography.body; font.weight: Typography.semibold }
                Words { text: parent.partText; color: Theme.textSecondary }
            }
        }
        RFToolButton {
            objectName: root.prefix + "Hide"
            text: "Hide this part"
            onClicked: root.hideRequested(root.selected)
        }
    }
}
