import QtQuick
import QtQuick.Shapes
import "../../theme"

/*
 * Two arrows round a shaft: power passes through it by turning. It has no
 * speed to show, so it turns with every other wheel.
 */
Item {
    id: root

    property real turn: 0
    property color ink: Theme.text

    width: 16
    height: 16

    Rectangle {
        anchors.fill: parent
        radius: 8
        color: Theme.surface
    }
    Shape {
        anchors.fill: parent
        rotation: root.turn
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: root.ink
            strokeWidth: 1.5
            fillColor: "transparent"
            PathSvg { path: "M 2.5 8 A 5.5 5.5 0 0 1 11.9 4.1 M 13.5 8 A 5.5 5.5 0 0 1 4.1 11.9" }
        }
        ShapePath {
            strokeColor: "transparent"
            strokeWidth: 0
            fillColor: root.ink
            PathSvg { path: "M 13.9 6.3 L 9.9 5.6 L 13.2 2.2 Z M 2.1 9.7 L 6.1 10.4 L 2.8 13.8 Z" }
        }
    }
}
