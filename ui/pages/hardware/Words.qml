import QtQuick
import QtQuick.Layouts
import "../../theme"

/* A sentence that takes no room when it is empty. */
Text {
    Layout.fillWidth: true
    visible: text !== ""
    wrapMode: Text.WordWrap
    color: Theme.textMuted
    font.family: Typography.sans
    font.pixelSize: Typography.meta
}
