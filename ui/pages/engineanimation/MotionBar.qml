import QtQuick
import QtQuick.Layouts
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * Play or Pause, the playback, and the walk through the steps of a tour.
 * It stands over a drawing, never on it.
 */
Flow {
    id: root

    property var tour: null
    property bool playing: false
    property bool stepping: true
    property bool picking: true

    spacing: Metrics.spacing.m

    Row {
        spacing: Metrics.spacing.xs
        RFToolButton {
            objectName: "motionPlay"
            width: 56                        // the same for both words
            text: root.playing ? "Pause" : "Play"
            tooltip: root.playing ? "Stop the marks where they are" : "Let the marks run"
            checked: root.playing
            onClicked: EngineAnimation.setPlaying(!root.playing)
        }
        Repeater {
            model: [0.5, 1, 2]
            delegate: RFToolButton {
                required property real modelData
                objectName: "motionSpeed_" + modelData
                text: modelData + "×"
                tooltip: "Playback only. It is no speed of a stream or a wheel."
                checked: EngineAnimation.speed === modelData
                onClicked: EngineAnimation.setSpeed(modelData)
            }
        }
    }

    Row {
        visible: root.stepping && root.tour !== null && root.tour.stepCount > 0
        spacing: Metrics.spacing.xs
        RFToolButton {
            objectName: "tourWhole"
            text: "Whole"
            tooltip: "Show everything, with no step"
            checked: root.tour !== null && root.tour.step < 0 && root.tour.picked === ""
            onClicked: root.tour.whole()
        }
        RFToolButton {
            objectName: "tourPrevious"
            text: "Previous"
            enabled: root.tour !== null && root.tour.step >= 0
            onClicked: root.tour.previous()
        }
        Text {
            objectName: "tourPlace"
            width: 78
            height: Metrics.controlHeightSmall
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            text: root.tour ? root.tour.place : ""
            color: Theme.text
            font.family: Typography.sans
            font.pixelSize: Typography.meta
            font.weight: Typography.semibold
        }
        RFToolButton {
            objectName: "tourNext"
            text: "Next"
            enabled: root.tour !== null && root.tour.step < root.tour.stepCount - 1
            onClicked: root.tour.next()
        }
    }

    RFComboBox {
        objectName: "tourSubject"
        visible: root.picking && root.tour !== null && root.tour.stepCount > 0
        width: 236
        height: 30                           // its hidden label leaves no gap
        model: root.tour ? root.tour.subjects : []
        currentIndex: root.tour ? root.tour.pickedIndex : 0
        onActivated: index => root.tour.pickIndex(index)
        Accessible.role: Accessible.ComboBox
        Accessible.name: "Part or stream to look at"
    }
}
