import QtQuick
import "../../theme"

/* A label with a leader to a point of the section plane of an RFSolidStage. */
Item {
    id: pin

    property var stage
    property real sceneX: 0
    property real sceneY: 0
    property string words: ""
    property real dx: 60
    property real dy: -30
    property color tint: Theme.text
    readonly property vector3d spot: stage ? stage.onScreen(sceneX, sceneY) : Qt.vector3d(0, 0, 0)

    Rectangle {
        x: pin.spot.x - 4; y: pin.spot.y - 4
        width: 8; height: 8; radius: 4
        color: pin.tint
        border.color: Theme.surface
    }
    Rectangle {
        x: pin.spot.x; y: pin.spot.y
        width: Math.hypot(pin.dx, pin.dy); height: 1.2
        color: pin.tint
        antialiasing: true
        transformOrigin: Item.TopLeft
        rotation: Math.atan2(pin.dy, pin.dx) * 180 / Math.PI
    }
    RFNote {
        x: Math.max(4, Math.min((pin.stage ? pin.stage.width : 0) - width - 4,
                                pin.spot.x + pin.dx - (pin.dx < 0 ? width : 0)))
        y: pin.spot.y + pin.dy - height / 2
        text: pin.words
    }
}
