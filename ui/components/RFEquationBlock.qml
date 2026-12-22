import QtQuick
import "../theme"

/*
 * RFEquationBlock - a relation shown for reference.
 *
 * The relation is set in notation: italic variables, real subscripts and
 * exponents. A caller passes either authored markup (the Equation Library),
 * which Notation leaves untouched, or a plain relation ("δ_c = K_p e"), which
 * Notation sets by the rules every label uses. Nothing is evaluated; this is
 * the surface that the equation/reference module will grow into.
 */
Rectangle {
    id: root

    property string equation: ""
    property string caption: ""

    implicitHeight: column.implicitHeight + Metrics.spacing.l * 2
    color: Theme.surfaceSubtle
    radius: Metrics.radius.l
    border.width: Metrics.hairline
    border.color: Theme.divider

    Behavior on color { ColorAnimation { duration: Motion.fast } }

    Column {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.leftMargin: Metrics.spacing.l
        anchors.rightMargin: Metrics.spacing.l
        spacing: Metrics.spacing.s

        Text {
            width: parent.width
            text: Notation.rich(root.equation)
            textFormat: Notation.textFormat(root.equation)
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: Theme.text
            font.family: Typography.sans
            font.pixelSize: Typography.body + 2
        }

        Text {
            width: parent.width
            visible: root.caption !== ""
            text: Notation.rich(root.caption)
            textFormat: Notation.textFormat(root.caption)
            horizontalAlignment: Text.AlignHCenter
            // A source is a sentence, and the teaching panels are 420 px wide.
            wrapMode: Text.Wrap
            color: Theme.textMuted
            font.family: Typography.sans
            font.pixelSize: Typography.meta
        }
    }
}
