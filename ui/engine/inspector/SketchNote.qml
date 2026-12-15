import QtQuick
import "../../theme"

/*
 * Said once for every component of the sketch: there is no value to look for
 * here, and where the recorded engine is.
 */
Text {
    width: parent ? parent.width : 0
    text: "A sketch component holds no values. Recorded values are on the Engine Concept tab."
    wrapMode: Text.WordWrap
    lineHeight: Typography.proseLineHeight
    lineHeightMode: Text.ProportionalHeight
    color: Theme.textMuted
    font.family: Typography.sans
    font.pixelSize: Typography.meta
}
