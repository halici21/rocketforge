import QtQuick
import QtQuick.Controls
import "../../theme"
import "../../components"

/*
 * The window onto a drawing. A step that lights something past the edge brings
 * it in, its start first; a bar that stays on says that the drawing goes on.
 */
Flickable {
    id: root

    property var tour: null
    property Item drawing: null
    property real drawnWidth: 0              // as shown, its zoom included
    property bool following: false
    // Where a bar stands over the drawing, the content ends past the bar.
    readonly property bool wide: drawnWidth > width + 1

    clip: true
    contentWidth: wide ? drawnWidth + 12 : width
    boundsBehavior: Flickable.StopAtBounds
    Behavior on contentX { enabled: root.following; NumberAnimation { duration: Motion.data; easing.type: Motion.emphasized } }
    Behavior on contentY { enabled: root.following; NumberAnimation { duration: Motion.data; easing.type: Motion.emphasized } }
    ScrollBar.vertical: RFScrollBar {
        policy: root.contentHeight > root.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
    }
    ScrollBar.horizontal: RFScrollBar {
        objectName: "schematicScrollX"
        implicitHeight: 10                   // the shared bar sets only a width
        policy: root.wide ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
    }

    function bring(r) {
        contentX = Math.max(0, Math.min(r.x, Math.max(contentX, r.x + r.width - width)))
        contentY = Math.max(0, Math.min(r.y, Math.max(contentY, r.y + r.height - height)))
    }
    function reveal(item) { bring(item.mapToItem(contentItem, -12, -12, item.width + 24, item.height + 24)) }
    function follow() {
        var t = root.tour
        if (t.litWidth === 0 || t.picked !== "")
            return
        following = true
        bring(drawing.mapToItem(contentItem, t.litX - 12, t.litY - 12, t.litWidth + 24, t.litHeight + 24))
        following = false
    }
    Connections {
        target: root.tour
        function onChanged() { root.follow() }
        function onDrawingChanged() { root.contentX = 0; root.contentY = 0 }
    }
}
