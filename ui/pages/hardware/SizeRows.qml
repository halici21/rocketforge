import QtQuick
import QtQuick.Layouts
import "../../theme"

/* The numbers beside a hardware view: titled rows, each with its value and the reason under it. */
ColumnLayout {
    id: root

    property alias model: rows.model
    property string mode: ""                      // rows whose rowView names it are shown
    spacing: Metrics.spacing.xs

    Repeater {
        id: rows
        ColumnLayout {
            id: row
            required property string rowView
            required property string rowTitle
            required property string rowLabel
            required property string rowText
            required property string rowWhy
            visible: rowView.split(" ").indexOf(root.mode) >= 0
            Layout.fillWidth: true
            spacing: 1
            Text {
                visible: row.rowTitle !== ""
                Layout.topMargin: Metrics.spacing.s
                text: row.rowTitle
                color: Theme.text
                font.family: Typography.sans
                font.pixelSize: Typography.groupLabel
                font.weight: Typography.semibold
            }
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: row.rowLabel
                    elide: Text.ElideRight
                    color: Theme.textSecondary
                    font.family: Typography.sans
                    font.pixelSize: Typography.bodySmall
                }
                Text {
                    text: row.rowText
                    color: Theme.text
                    font.family: Typography.mono
                    font.pixelSize: Typography.bodySmall
                }
            }
            Words { text: row.rowWhy }
        }
    }
}
