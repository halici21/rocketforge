import QtQuick
import "../theme"
import "../components"
import "model"
import "visuals"

/*
 * EngineNode - one physical component on the canvas.
 *
 * There is a single node implementation rather than one file per component
 * type: everything that differs between a tank and a turbine (glyph, ports)
 * is registry data. Adding a component type is a
 * registry entry, not a new QML file, which is what lets the palette grow to
 * the twenty or thirty parts a real engine model needs.
 *
 * A node shows only enough to identify the component and how it is connected.
 * It has no value, because a sketch has none.
 *
 * Two densities. `normal` shows the name over the component type; `compact`
 * shows the name alone.
 */
Item {
    id: node

    property Item canvas: null
    property string nodeId: ""
    property string type: ""
    property string name: ""
    property bool nodeEnabled: true

    readonly property var definition: ComponentRegistry.definition(type)
    readonly property var geometry: ComponentRegistry.nodeSize(EngineModel.detailLevel)
    readonly property bool compact: EngineModel.detailLevel === "compact"

    readonly property bool selected: {
        EngineModel.selectedNodes
        return EngineModel.isNodeSelected(nodeId)
    }
    readonly property string status: {
        EngineModel.graphRevision
        return EngineModel.nodeStatus(nodeId)
    }

    width: geometry.width
    height: geometry.height
    opacity: nodeEnabled ? 1 : 0.45

    Behavior on opacity { NumberAnimation { duration: Motion.base } }

    // ---- surface ---------------------------------------------------------

    Rectangle {
        id: surface
        anchors.fill: parent
        radius: Metrics.radius.l
        color: node.selected ? Theme.accentSubtle
             : hover.hovered ? Theme.surfaceElevated
             : Theme.surface
        border.width: node.selected ? 1.5 : Metrics.hairline
        border.color: node.selected ? Theme.accent
                    : hover.hovered ? Theme.borderStrong
                    : Theme.border

        Behavior on color { ColorAnimation { duration: Motion.fast } }
        Behavior on border.color { ColorAnimation { duration: Motion.fast } }
    }

    // ---- header ----------------------------------------------------------

    Item {
        id: header
        width: parent.width
        height: parent.height

        ComponentGlyph {
            id: glyph
            x: Metrics.spacing.m - 2
            anchors.verticalCenter: parent.verticalCenter
            width: node.compact ? 19 : 23
            height: width
            glyph: node.definition ? node.definition.glyph : ""
            color: node.selected ? Theme.accent
                 : node.nodeEnabled ? Theme.textSecondary : Theme.textDisabled
        }

        Column {
            anchors.left: glyph.right
            anchors.leftMargin: Metrics.spacing.s
            anchors.right: statusMark.left
            anchors.rightMargin: Metrics.spacing.s
            anchors.verticalCenter: parent.verticalCenter
            spacing: 0

            Text {
                width: parent.width
                text: node.name
                elide: Text.ElideRight
                color: node.nodeEnabled ? Theme.text : Theme.textDisabled
                font.family: Typography.sans
                // The name is the one thing that must survive at any density.
                font.pixelSize: node.compact ? Typography.bodySmall : Typography.body
                font.weight: node.compact ? Typography.medium : Typography.semibold
            }

            Text {
                width: parent.width
                visible: !node.compact
                text: node.definition ? node.definition.displayName : ""
                elide: Text.ElideRight
                color: Theme.textMuted
                font.family: Typography.sans
                font.pixelSize: Typography.meta
            }
        }

        // Status marker: shape and colour, never colour alone.
        Item {
            id: statusMark
            anchors.right: parent.right
            anchors.rightMargin: Metrics.spacing.m - 2
            anchors.verticalCenter: parent.verticalCenter
            width: 9
            height: 9

            Rectangle {
                anchors.centerIn: parent
                width: node.status === "disabled" ? 9 : 8
                height: node.status === "disabled" ? 2 : 8
                rotation: node.status === "problem" ? 45 : 0
                radius: node.status === "configured" || node.status === "unconfigured" ? width / 2 : 0.5
                color: node.status === "configured" ? Theme.success
                     : node.status === "problem" ? Theme.warning
                     : node.status === "disabled" ? Theme.textDisabled
                     : "transparent"
                border.width: node.status === "unconfigured" ? 1.4 : 0
                border.color: Theme.textMuted

                Behavior on color { ColorAnimation { duration: Motion.base } }
            }

            HoverHandler { id: statusHover }
            RFTooltip {
                text: node.status === "configured" ? "All ports connected"
                    : node.status === "problem" ? "A required port is unconnected"
                    : node.status === "disabled" ? "Component disabled"
                    : "Not fully connected"
                visible: statusHover.hovered
                x: -width + parent.width
                y: parent.height + 4
            }
        }
    }

    // ---- ports -----------------------------------------------------------

    Repeater {
        model: node.definition ? node.definition.ports : []

        delegate: EnginePort {
            required property var modelData

            readonly property var offset: ComponentRegistry.portOffset(
                                              node.type, modelData.id, EngineModel.detailLevel)

            canvas: node.canvas
            nodeId: node.nodeId
            portSpec: modelData
            x: offset.x - width / 2
            y: offset.y - height / 2
        }
    }

    // ---- interaction -----------------------------------------------------

    HoverHandler {
        id: hover
        cursorShape: Qt.OpenHandCursor
    }

    TapHandler {
        acceptedButtons: Qt.LeftButton
        onTapped: function (point, button) {
            EngineModel.selectNode(node.nodeId, point.modifiers & Qt.ShiftModifier)
        }
        onDoubleTapped: {
            if (node.canvas)
                node.canvas.openComponentWorkspace(node.nodeId)
        }
    }

    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: function (point) {
            if (!EngineModel.isNodeSelected(node.nodeId))
                EngineModel.selectNode(node.nodeId, false)
            if (node.canvas)
                node.canvas.requestNodeMenu(node.nodeId, node.mapToItem(node.canvas, point.position))
        }
    }

    DragHandler {
        id: dragHandler
        target: null
        property var origins: ({})

        onActiveChanged: {
            if (active) {
                if (!EngineModel.isNodeSelected(node.nodeId))
                    EngineModel.selectNode(node.nodeId, false)
                origins = {}
                var ids = EngineModel.selectedNodes
                for (var i = 0; i < ids.length; ++i) {
                    var n = EngineModel.node(ids[i])
                    if (n)
                        origins[ids[i]] = { x: n.x, y: n.y }
                }
            }
        }

        onActiveTranslationChanged: {
            if (!active)
                return
            for (var id in origins) {
                var start = origins[id]
                node.canvas.placeNode(id,
                                      start.x + activeTranslation.x,
                                      start.y + activeTranslation.y)
            }
        }
    }
}
