import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * The side panel of Engine Animation: the words of the current step or pick,
 * its relation and document, its ledger rows, and the list of steps.
 */
Flickable {
    id: root

    property var tour: null
    property string emptyValues: ""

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

    ColumnLayout {
        id: column
        width: root.width - 12
        spacing: Metrics.spacing.s

        Note {
            objectName: "panelPlace"
            text: !root.tour ? "" : root.tour.picked !== "" ? "Picked" : root.tour.place
        }
        Text {
            objectName: "panelTitle"
            Layout.fillWidth: true
            text: root.tour ? root.tour.title : ""
            wrapMode: Text.WordWrap
            color: Theme.text
            font.family: Typography.sans
            font.pixelSize: Typography.groupLabel + 3
            font.weight: Typography.semibold
        }
        Text {
            objectName: "panelText"
            Layout.fillWidth: true
            text: root.tour ? root.tour.text : ""
            wrapMode: Text.WordWrap
            color: Theme.text
            font.family: Typography.sans
            font.pixelSize: Typography.body
            lineHeight: 1.15
        }
        Text {
            objectName: "panelRelation"
            Layout.fillWidth: true
            visible: text !== ""
            text: root.tour ? root.tour.relation : ""
            wrapMode: Text.WordWrap
            color: Theme.text
            font.family: Typography.mono
            font.pixelSize: Typography.bodySmall
        }
        Note { text: root.tour && root.tour.relationSource !== "" ? "From " + root.tour.relationSource : "" }

        // ---- the rows of what is picked ------------------------------------
        RFSectionLabel {
            Layout.topMargin: Metrics.spacing.s
            visible: root.tour !== null && rows.count > 0
            text: "From the record"
        }
        Repeater {
            id: rows
            model: root.tour ? root.tour.values : null
            delegate: ColumnLayout {
                id: row
                required property string rowId
                required property string fullLabel
                required property string valueText
                required property string valueUnit
                required property string valueState
                required property bool valueKnown
                required property string valueWhy
                Layout.fillWidth: true
                spacing: 0
                Note { text: row.fullLabel }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.s
                    Text {
                        objectName: "panelValue_" + row.rowId
                        text: row.valueText + (row.valueUnit !== "" ? " " + row.valueUnit : "")
                        textFormat: Text.PlainText
                        color: row.valueKnown ? Theme.text : Theme.warning
                        font.family: row.valueKnown ? Typography.mono : Typography.sans
                        font.pixelSize: Typography.readoutSmall
                    }
                    Note { text: row.valueKnown ? row.valueState : "" }
                }
                Note { text: row.valueKnown ? "" : row.valueWhy }
            }
        }
        Note {
            visible: text !== "" && root.tour !== null && root.tour.picked !== "" && rows.count === 0
            text: root.emptyValues
        }

        // ---- the steps -----------------------------------------------------
        RFSectionLabel {
            Layout.topMargin: Metrics.spacing.s
            visible: steps.count > 0
            text: "Step by step"
        }
        Repeater {
            id: steps
            model: root.tour ? root.tour.stepTitles : []
            delegate: Rectangle {
                id: step
                required property int index
                required property string modelData
                readonly property bool current: root.tour.step === index && root.tour.picked === ""
                objectName: "panelStep_" + index
                Layout.fillWidth: true
                implicitHeight: words.implicitHeight + 10
                radius: Metrics.radius.s
                color: current ? Theme.accentSubtle : pointer.hovered ? Theme.surfaceHover : "transparent"
                activeFocusOnTab: true
                border.width: activeFocus ? 1 : 0
                border.color: Theme.accent
                Accessible.role: Accessible.Button
                Accessible.name: "Step " + (index + 1) + ": " + modelData + (current ? ", shown" : "")
                Accessible.onPressAction: root.tour.goTo(index)
                Keys.onReturnPressed: root.tour.goTo(index)
                Keys.onSpacePressed: root.tour.goTo(index)
                TapHandler { onTapped: root.tour.goTo(step.index) }
                HoverHandler { id: pointer; cursorShape: Qt.PointingHandCursor }
                Text {
                    id: words
                    x: 8
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - 16
                    text: (step.index + 1) + "  " + step.modelData
                    wrapMode: Text.WordWrap
                    color: step.current ? Theme.text : Theme.textSecondary
                    font.family: Typography.sans
                    font.pixelSize: Typography.bodySmall
                    font.weight: step.current ? Typography.semibold : Typography.regular
                }
            }
        }

        // ---- what the motion means -----------------------------------------
        RFSectionLabel {
            Layout.topMargin: Metrics.spacing.s
            text: "What the motion means"
        }
        Note { text: EngineAnimation.wheelLabel }
        Note { text: "The marks of every stream keep one distance and one speed. Playback changes the film, not the engine." }
    }
}
