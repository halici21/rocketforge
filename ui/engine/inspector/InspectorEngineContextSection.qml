import QtQuick
import "../../theme"
import "../../components"
import "../model"

/*
 * The sketch a component belongs to. Shown inside a component's own tab, where
 * the sketch has gone off screen.
 */
InspectorSection {
    id: root

    property string nodeId: ""

    readonly property var node: {
        EngineModel.graphRevision
        return EngineModel.node(nodeId)
    }
    readonly property var definition: node ? ComponentRegistry.definition(node.type) : null

    title: "Sketch"

    InspectorRow { label: "Name"; value: EngineModel.engineName }
    InspectorRow { label: "Cycle"; value: EngineModel.architecture || "Not named" }
    InspectorRow {
        label: "Subsystem"
        value: root.definition ? ComponentRegistry.subsystemLabel(root.definition.category) : "—"
    }
}
