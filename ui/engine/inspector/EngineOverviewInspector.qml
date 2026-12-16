import QtQuick
import "../../theme"
import "../../components"
import "../model"

/*
 * What the inspector shows when nothing is selected: the sketch itself. An
 * empty properties panel would waste the most valuable column on screen.
 */
Column {
    id: root

    property Item inspector: null

    readonly property int componentCount: EngineModel.nodes.count
    readonly property int connectionCount: EngineModel.connections.count
    readonly property int problemCount: EngineModel.problems.length

    width: parent ? parent.width : 0
    spacing: Metrics.spacing.xl

    // ---- header ----------------------------------------------------------

    Column {
        width: parent.width
        spacing: Metrics.spacing.s

        Text {
            width: parent.width
            text: EngineModel.engineName
            elide: Text.ElideRight
            color: Theme.text
            font.family: Typography.sans
            font.pixelSize: Typography.groupLabel + 3
            font.weight: Typography.semibold
        }

        RFStatusChip {
            text: root.componentCount === 0 ? "Empty sketch" : "Sketch"
            tone: "neutral"
            showDot: false
        }
    }

    // ---- architecture ----------------------------------------------------

    InspectorSection {
        title: "Architecture"

        InspectorRow { label: "Cycle"; value: EngineModel.architecture || "Not named" }
    }

    InspectorSection {
        title: "Contents"

        InspectorRow { label: "Components"; value: root.componentCount + ""; numeric: true }
        InspectorRow { label: "Connections"; value: root.connectionCount + ""; numeric: true }
        InspectorRow {
            label: "Structural issues"
            value: root.problemCount + ""
            numeric: true
            highlighted: root.problemCount > 0
        }
    }

    Text {
        width: parent.width
        text: "A sketch holds no values. The recorded engine is on the Engine Concept tab."
        wrapMode: Text.WordWrap
        lineHeight: Typography.proseLineHeight
        lineHeightMode: Text.ProportionalHeight
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.meta
    }

    // ---- actions ---------------------------------------------------------

    Column {
        width: parent.width
        spacing: Metrics.spacing.s

        RFButton {
            width: parent.width
            text: "New sketch…"
            compact: true
            onClicked: { if (root.inspector) root.inspector.newEngineRequested() }
        }

        RFButton {
            width: parent.width
            text: EngineModel.nodes.count > 0 ? "Reload example sketch" : "Load example sketch"
            variant: "quiet"
            compact: true
            onClicked: { if (root.inspector) root.inspector.demoRequested() }
        }
    }
}
