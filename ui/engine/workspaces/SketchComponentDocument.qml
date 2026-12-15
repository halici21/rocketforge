import QtQuick
import QtQuick.Layouts
import "../../theme"
import "../../components"
import "../model"
import "../visuals"

/*
 * The tab of one sketch component: what it is, and that it has no values.
 *
 * The injector and nozzle once had forms here, filled with numbers that nothing
 * read. The program sizes those two on the Injector and Chamber Geometry pages,
 * and the recorded result is on the Engine Concept tab (LIQ-12 section 7.3).
 */
Item {
    id: root

    property string nodeId: ""

    readonly property var node: {
        EngineModel.graphRevision
        return EngineModel.node(nodeId)
    }
    readonly property var definition: node ? ComponentRegistry.definition(node.type) : null

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.spacing.l
        spacing: Metrics.spacing.m

        RowLayout {
            Layout.fillWidth: true
            spacing: Metrics.spacing.s

            ComponentGlyph {
                Layout.preferredWidth: 22
                Layout.preferredHeight: 22
                glyph: root.definition ? root.definition.glyph : ""
                color: Theme.accent
            }
            Text {
                text: root.node ? root.node.name : ""
                color: Theme.text
                font.family: Typography.sans
                font.pixelSize: Typography.groupLabel + 4
                font.weight: Typography.semibold
            }
            RFStatusChip {
                text: root.definition ? root.definition.displayName : ""
                showDot: false
            }
            Item { Layout.fillWidth: true }
        }

        Item { Layout.fillHeight: true }

        RFEmptyState {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: Math.min(root.width - Metrics.spacing.l * 4, 520)
            title: "A sketch component has no values"
            body: "It has a name, a type and connections. The Liquid Engine pages size the "
                  + "engine, and the Engine Concept tab shows the recorded result."
        }

        Item { Layout.fillHeight: true }
    }
}
