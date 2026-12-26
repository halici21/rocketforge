import QtQuick
import "../../theme"

/* A colour scale with its ends and its middle. `info` comes from EngineHardware.scales. */
Column {
    id: root

    property var info: null
    readonly property var stops: info ? info.stops : []

    spacing: Metrics.spacing.xs
    visible: info !== null && info !== undefined

    Text {
        text: root.info ? root.info.label : ""
        color: Theme.text
        font.family: Typography.sans
        font.pixelSize: Typography.groupLabel
        font.weight: Typography.semibold
    }
    Row {
        Repeater {
            model: Math.max(0, root.stops.length - 1)
            Rectangle {
                required property int index
                width: root.width / Math.max(1, root.stops.length - 1)
                height: 10
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: root.stops[index] }
                    GradientStop { position: 1; color: root.stops[index + 1] }
                }
            }
        }
    }
    Item {
        width: root.width
        height: 16
        Repeater {
            model: root.info ? 3 : 0
            Text {
                required property int index
                readonly property real shown: root.info.low + index * (root.info.high - root.info.low) / 2
                x: index * (root.width - width) / 2
                text: Number(shown.toPrecision(4)) + (root.info.unit !== "" ? " " + root.info.unit : "")
                color: Theme.textMuted
                font.family: Typography.mono
                font.pixelSize: Typography.meta
            }
        }
    }
}
