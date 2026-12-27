import QtQuick
import "../../theme"

/* A few words on a small card over a 3D view. */
Rectangle {
    property alias text: words.text
    width: words.implicitWidth + 2 * Metrics.spacing.s
    height: words.implicitHeight + Metrics.spacing.s
    radius: Metrics.radius.s
    color: Theme.surfaceElevated
    border.width: Metrics.hairline
    border.color: Theme.border
    Text {
        id: words
        anchors.centerIn: parent
        color: Theme.text
        font.family: Typography.sans
        font.pixelSize: Typography.bodySmall
    }
}
