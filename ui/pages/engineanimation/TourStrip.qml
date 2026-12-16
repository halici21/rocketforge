import QtQuick
import QtQuick.Layouts
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * The words of the step or the picked thing: its title, what happens and why,
 * then the relation with its document or the ledger rows of a stream.
 *
 * Its height is fixed for a given width, so the drawing under it stays where it
 * is while the steps change.
 */
Item {
    id: root

    property var tour: null
    // The drawing already shows a component's rows, so only a stream's come here.
    property bool allValues: false
    readonly property bool narrow: width < 720
    readonly property bool listing: tour !== null && tour.picked !== ""
                                    && (allValues || tour.pickedBox === "")

    implicitHeight: 17 + (narrow ? 3 : 2) * 15 + 18

    Text {
        id: title
        objectName: "tourTitle"
        width: parent.width
        text: root.tour ? root.tour.title : ""
        elide: Text.ElideRight
        color: Theme.text
        font.family: Typography.sans
        font.pixelSize: Typography.body
        font.weight: Typography.semibold
    }
    Text {
        id: body
        objectName: "tourText"
        anchors.top: title.bottom
        width: parent.width
        height: (root.narrow ? 3 : 2) * 15
        text: root.tour ? root.tour.text : ""
        wrapMode: Text.WordWrap
        lineHeightMode: Text.FixedHeight
        lineHeight: 15
        elide: Text.ElideRight
        color: Theme.textSecondary
        font.family: Typography.sans
        font.pixelSize: Typography.bodySmall
    }
    Text {
        objectName: "tourRelation"
        anchors.top: body.bottom
        width: parent.width
        visible: !root.listing && text !== ""
        text: root.tour && root.tour.relation !== ""
              ? root.tour.relation + "   (" + root.tour.relationSource + ")" : ""
        elide: Text.ElideRight
        color: Theme.text
        font.family: Typography.mono
        font.pixelSize: Typography.meta
    }
    Row {
        anchors.top: body.bottom
        visible: root.listing
        spacing: Metrics.spacing.l
        Repeater {
            model: root.listing ? root.tour.values : null
            delegate: Row {
                id: item
                required property string rowId
                required property string shortLabel
                required property string fullLabel
                required property string valueText
                required property string valueUnit
                required property string valueMark
                required property bool valueKnown
                spacing: Metrics.spacing.xs
                Text {
                    height: 15
                    verticalAlignment: Text.AlignVCenter
                    text: Notation.rich(item.shortLabel)
                    textFormat: Notation.textFormat(item.shortLabel)
                    color: Theme.textSecondary
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                }
                Text {
                    height: 15
                    verticalAlignment: Text.AlignVCenter
                    objectName: "tourValue_" + item.rowId
                    text: item.valueText + (item.valueUnit !== "" ? " " + item.valueUnit : "")
                    textFormat: Text.PlainText
                    color: item.valueKnown ? Theme.text : Theme.warning
                    font.family: item.valueKnown ? Typography.mono : Typography.sans
                    font.pixelSize: Typography.meta
                }
                Text {
                    height: 15
                    verticalAlignment: Text.AlignVCenter
                    text: item.valueMark
                    color: Theme.textMuted
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                    font.weight: Typography.semibold
                }
            }
        }
    }
}
