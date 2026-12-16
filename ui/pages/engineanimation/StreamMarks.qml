import QtQuick
import "../../theme"

/*
 * The marks that run along one stream's path. They show its direction and
 * nothing else: their number and spacing come from the length of the line.
 */
Item {
    id: root

    property string kind: ""
    property string path: ""
    property int count: 0
    property real clock: 0                   // in mark spacings
    property color ink: Theme.text

    readonly property real phase: clock - Math.floor(clock)

    Path {
        id: route
        PathSvg { path: root.path }
    }

    Repeater {
        model: root.count
        delegate: Item {
            id: mark
            required property int index
            x: spot.x
            y: spot.y
            rotation: root.kind === "gas" ? spot.angle : 0

            PathInterpolator {
                id: spot
                path: route
                progress: (mark.index + root.phase) / root.count
            }
            StreamMark {
                anchors.centerIn: parent
                kind: root.kind
                ink: root.ink
            }
        }
    }
}
