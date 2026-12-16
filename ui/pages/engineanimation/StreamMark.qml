import QtQuick
import "../../theme"

/*
 * The mark of one kind of stream: round for oxidiser, a diamond for fuel, a bar
 * along the line for gas, a ring for heat. The kinds differ without colour.
 */
Rectangle {
    property string kind: ""
    property color ink: Theme.text

    readonly property bool bar: kind === "gas"
    readonly property bool ring: kind === "heat"

    width: bar ? 12 : ring ? 9 : 8
    height: bar ? 7 : ring ? 9 : 8
    radius: bar ? 1 : kind === "fuel" ? 0 : width / 2
    rotation: kind === "fuel" ? 45 : 0
    antialiasing: true
    color: ring ? Theme.surface : ink
    border.width: ring ? 2 : 1
    border.color: ring ? ink : Theme.surface
}
