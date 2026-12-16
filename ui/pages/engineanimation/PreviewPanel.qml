import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * What-if preview of a recorded gas generator (ENGINE_CONCEPT_ANIMATION.md 8).
 * Each change calls the LIQ-8 balance in Python. The panel shows the answer
 * beside the record and says, always, that nothing is recorded.
 */
Flickable {
    id: root

    property var preview: EngineAnimation.preview

    clip: true
    contentWidth: width
    contentHeight: column.implicitHeight
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: RFScrollBar {}

    component Note: Text {
        Layout.fillWidth: true
        visible: text !== ""
        color: Theme.textSecondary
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }
    component Figure: Text {
        Layout.preferredWidth: 92
        horizontalAlignment: Text.AlignRight
        textFormat: Text.PlainText
        color: Theme.text
        font.family: Typography.mono
        font.pixelSize: Typography.meta
    }

    ColumnLayout {
        id: column
        width: root.width - 12
        spacing: Metrics.spacing.s

        Text {
            objectName: "previewTitle"
            Layout.fillWidth: true
            text: "Preview, not recorded"
            color: Theme.warning
            font.family: Typography.sans
            font.pixelSize: Typography.groupLabel + 3
            font.weight: Typography.semibold
        }
        Note {
            objectName: "previewHonesty"
            text: "The gas-generator balance of LIQ-8 §3.3 with your values. The drive gas, the chamber flows and the pressure rises stay as recorded. The drawing and the record do not change."
        }

        Repeater {
            model: root.preview.sliders
            delegate: ColumnLayout {
                id: knob
                required property string sliderKey
                required property string sliderTitle
                required property real sliderLow
                required property real sliderHigh
                required property real sliderValue
                required property string sliderText
                required property string recordedText
                Layout.fillWidth: true
                spacing: 0
                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: knob.sliderTitle
                        color: Theme.text
                        font.family: Typography.sans
                        font.pixelSize: Typography.meta
                    }
                    Text {
                        objectName: "previewSliderText_" + knob.sliderKey
                        text: knob.sliderText
                        color: Theme.text
                        font.family: Typography.mono
                        font.pixelSize: Typography.meta
                        font.weight: Typography.semibold
                    }
                }
                RFSlider {
                    objectName: "previewSlider_" + knob.sliderKey
                    Layout.fillWidth: true
                    from: knob.sliderLow
                    to: knob.sliderHigh
                    value: knob.sliderValue
                    stepSize: (to - from) / 100
                    onMoved: root.preview.change(knob.sliderKey, value)
                    Accessible.name: knob.sliderTitle
                }
                Note { text: "recorded " + knob.recordedText }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: Metrics.spacing.s
            spacing: Metrics.spacing.s
            RFSectionLabel { text: "Result"; Layout.fillWidth: true }
            Note { text: "Recorded"; Layout.fillWidth: false; Layout.preferredWidth: 92; horizontalAlignment: Text.AlignRight }
            Note { text: "Preview"; Layout.fillWidth: false; Layout.preferredWidth: 92; horizontalAlignment: Text.AlignRight }
        }
        Note {
            objectName: "previewRefusal"
            color: Theme.warning
            text: root.preview.refusal
        }
        Repeater {
            model: root.preview.rows
            delegate: ColumnLayout {
                id: entry
                required property string rowId
                required property string rowTitle
                required property string recordedText
                required property string previewText
                required property string changeText
                Layout.fillWidth: true
                spacing: 0
                RowLayout {
                    Layout.fillWidth: true
                    Note { text: entry.rowTitle }
                    Note {
                        objectName: "previewChange_" + entry.rowId
                        Layout.fillWidth: false
                        text: entry.changeText
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.s
                    Item { Layout.fillWidth: true }
                    Figure { objectName: "previewRecorded_" + entry.rowId; text: entry.recordedText; color: Theme.textSecondary }
                    Figure { objectName: "previewValue_" + entry.rowId; text: entry.previewText; font.weight: Typography.semibold }
                }
            }
        }

        RowLayout {
            Layout.topMargin: Metrics.spacing.s
            spacing: Metrics.spacing.xs
            RFToolButton {
                objectName: "previewReset"
                text: "Recorded values"
                enabled: root.preview.moved
                onClicked: root.preview.reset()
            }
            RFToolButton {
                objectName: "previewEnd"
                text: "End preview"
                onClicked: root.preview.end()
            }
        }
    }
}
