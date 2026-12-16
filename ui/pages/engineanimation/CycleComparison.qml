import QtQuick
import QtQuick.Layouts
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * The five cycles side by side, in words and counts. The counts come from the
 * drawings themselves. A row opens its cycle.
 */
ColumnLayout {
    id: root

    spacing: 0

    readonly property var shares: [0.2, 0.18, 0.25, 0.14, 0.07, 0.08, 0.08]

    component Cells: Row {
        id: cells
        property var texts: []
        property bool head: false
        property bool strong: false
        Repeater {
            model: cells.texts.length
            delegate: Text {
                required property int index
                width: cells.width * root.shares[index]
                rightPadding: Metrics.spacing.s
                text: cells.texts[index]
                wrapMode: Text.WordWrap
                horizontalAlignment: index > 3 ? Text.AlignRight : Text.AlignLeft
                color: cells.head ? Theme.textSecondary : Theme.text
                font.family: Typography.sans
                font.pixelSize: Typography.meta
                font.weight: cells.strong && index === 0 ? Typography.semibold : Typography.regular
            }
        }
    }

    RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "The cycles side by side" }
    Cells {
        Layout.fillWidth: true
        Layout.topMargin: Metrics.spacing.s
        Layout.leftMargin: 8
        head: true
        texts: ["Cycle", "Power for the pumps", "Drive gas from", "Turbine exhaust", "Pumps", "Turbines", "Burners"]
    }
    Repeater {
        model: EngineAnimation.comparison
        delegate: Rectangle {
            id: row
            required property string cycleKey
            required property string cycleTitle
            required property string energyFrom
            required property string gasFrom
            required property string exhaustTo
            required property string pumpCount
            required property string turbineCount
            required property string burnerCount
            readonly property bool current: EngineAnimation.lesson.cycle === cycleKey
            objectName: "compare_" + cycleKey
            Layout.fillWidth: true
            implicitHeight: cells.implicitHeight + 12
            color: current ? Theme.accentSubtle : pointer.hovered ? Theme.surfaceHover : "transparent"
            activeFocusOnTab: true
            border.width: activeFocus ? 1 : 0
            border.color: Theme.accent
            function open() {
                EngineAnimation.setLesson(cycleKey, EngineAnimation.lesson.coolant, EngineAnimation.lesson.drive)
            }
            Accessible.role: Accessible.Button
            Accessible.name: cycleTitle + (current ? ", shown" : "")
            Accessible.onPressAction: open()
            Keys.onReturnPressed: open()
            Keys.onSpacePressed: open()
            TapHandler { onTapped: row.open() }
            HoverHandler { id: pointer; cursorShape: Qt.PointingHandCursor }
            Rectangle { width: parent.width; height: 1; color: Theme.divider }
            Rectangle { visible: row.current; width: 3; height: parent.height; color: Theme.accent }
            Cells {
                id: cells
                x: 8
                width: parent.width - 8
                anchors.verticalCenter: parent.verticalCenter
                strong: row.current
                texts: [row.cycleTitle, row.energyFrom, row.gasFrom, row.exhaustTo,
                        row.pumpCount, row.turbineCount, row.burnerCount]
            }
        }
    }
    Text {
        Layout.fillWidth: true
        Layout.topMargin: Metrics.spacing.s
        Layout.leftMargin: 8
        text: "Counted on each drawing. The pumps include the small kick pump of staged combustion. A cooling jacket is a choice, so it is not counted; the expander always has one."
        wrapMode: Text.WordWrap
        color: Theme.textSecondary
        font.family: Typography.sans
        font.pixelSize: Typography.meta
    }
}
