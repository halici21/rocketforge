import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * One component scene (ENGINE_CONCEPT_ANIMATION.md 6). Every outline, stream,
 * wheel and text is a row of `scene`, which says where it stands and which part
 * it belongs to. This file draws the rows and computes nothing.
 *
 * The label over the drawing says what is to scale and what is not. A step or a
 * pick dims the rest. Nothing is hidden.
 */
ColumnLayout {
    id: root

    property var scene: EngineAnimation.scene
    property var tour: EngineAnimation.sceneTour
    property bool stale: false
    property alias playing: ticker.playing
    property alias clock: ticker.value       // a test or a capture sets a frame with it

    readonly property real dimmed: 0.4
    spacing: Metrics.spacing.s

    function pick(key) { tour.pick(key === tour.picked ? "" : key) }
    function lit(key) { return key === "" || tour.litKeys === "" || tour.litKeys.indexOf("|" + key + "|") >= 0 }
    function shapeInk(name) {
        switch (name) {
        case "": return "transparent"
        case "wall": return Theme.text
        case "thin": return Theme.textSecondary
        case "part": return Theme.surfaceSubtle
        case "accent": return Theme.accent
        }
        return look.ink(name)
    }

    StreamStyle { id: look }
    MotionClock { id: ticker; objectName: "sceneClock"; shown: root.visible && root.Window.visibility !== Window.Minimized }

    component Caption: Text {
        Layout.fillWidth: true
        color: Theme.textSecondary
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }

    Caption {
        objectName: "sceneStale"
        visible: root.stale
        color: Theme.warning
        text: "Stale: this is the concept as recorded, not the current inputs. Record it again."
    }
    RowLayout {
        visible: root.scene.missing === ""
        Layout.fillWidth: true
        spacing: Metrics.spacing.m
        Text {
            objectName: "sceneTitle"
            Layout.alignment: Qt.AlignTop
            text: root.scene.title
            color: Theme.text
            font.family: Typography.sans
            font.pixelSize: Typography.body
            font.weight: Typography.semibold
        }
        Caption {
            objectName: "sceneHonesty"
            text: root.scene.honesty
        }
    }

    Item { Layout.fillHeight: true; visible: root.scene.missing !== "" }
    RFEmptyState {
        objectName: "sceneMissing"
        visible: root.scene.missing !== ""
        Layout.alignment: Qt.AlignHCenter
        Layout.preferredWidth: 520
        title: "No drawing: " + root.scene.title
        body: root.scene.missing
    }
    Item { Layout.fillHeight: true; visible: root.scene.missing !== "" }

    DrawingViewport {
        id: viewport
        objectName: "sceneViewport"
        visible: root.scene.missing === ""
        Layout.fillWidth: true
        Layout.fillHeight: true
        tour: root.tour
        drawing: drawing
        drawnWidth: drawing.width * drawing.zoom
        contentHeight: drawing.height * drawing.zoom + (wide ? 12 : 0)

        Item {
            id: drawing
            objectName: "sceneDrawing"
            width: root.scene.sceneWidth
            height: root.scene.sceneHeight
            // Never below its natural size: smaller text could not be read.
            readonly property real zoom: width > 0 && height > 0
                ? Math.max(1, Math.min(1.5, (viewport.width - 12) / width, viewport.height / height)) : 1
            transform: Scale { xScale: drawing.zoom; yScale: drawing.zoom }
            Accessible.role: Accessible.Graphic
            Accessible.name: root.scene.description

            TapHandler {
                onTapped: point => root.pick(root.tour.keyAt(point.position.x, point.position.y))
            }

            Repeater {
                model: root.scene.shapes
                delegate: Shape {
                    id: outline
                    required property string shapeKey
                    required property string partKey
                    required property string shapePath
                    required property string shapeInk
                    required property string shapeFill
                    required property real shapeWidth
                    required property bool shapeDashed
                    objectName: "sceneShape_" + shapeKey
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer
                    opacity: root.lit(partKey) ? 1 : root.dimmed
                    Behavior on opacity { NumberAnimation { duration: Motion.base; easing.type: Motion.standard } }
                    ShapePath {
                        strokeColor: root.shapeInk(outline.shapeInk)
                        strokeWidth: outline.shapeWidth
                        strokeStyle: outline.shapeDashed ? ShapePath.DashLine : ShapePath.SolidLine
                        dashPattern: [4, 3]
                        capStyle: ShapePath.FlatCap
                        joinStyle: ShapePath.MiterJoin
                        fillColor: root.shapeInk(outline.shapeFill)
                        PathSvg { path: outline.shapePath }
                    }
                }
            }

            Repeater {
                model: root.scene.streams
                delegate: Shape {
                    id: line
                    required property string lineKey
                    required property string partKey
                    required property string lineKind
                    required property string linePath
                    required property string headPath
                    required property real midX
                    required property real midY
                    required property int markCount
                    required property bool lineShown
                    objectName: "sceneLine_" + lineKey
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer
                    opacity: root.lit(partKey) ? 1 : root.dimmed
                    Behavior on opacity { NumberAnimation { duration: Motion.base; easing.type: Motion.standard } }

                    StreamMarks {
                        kind: line.lineKind
                        path: line.linePath
                        count: line.markCount
                        clock: ticker.value
                        ink: look.ink(line.lineKind)
                    }
                    ShaftMark {
                        visible: line.lineKind === "shaft"
                        x: line.midX - width / 2
                        y: line.midY - height / 2
                        turn: ticker.turn
                        ink: look.ink("shaft")
                    }
                    ShapePath {
                        strokeColor: line.lineShown ? look.ink(line.lineKind) : "transparent"
                        strokeWidth: look.weight(line.lineKind)
                        strokeStyle: look.dash(line.lineKind).length ? ShapePath.DashLine : ShapePath.SolidLine
                        dashPattern: look.dash(line.lineKind).length ? look.dash(line.lineKind) : [1, 0]
                        fillColor: "transparent"
                        capStyle: ShapePath.FlatCap
                        PathSvg { path: line.linePath }
                    }
                    ShapePath {
                        strokeColor: "transparent"
                        strokeWidth: 0
                        fillColor: look.ink(line.lineKind)
                        PathSvg { path: line.headPath }
                    }
                }
            }

            Repeater {
                model: root.scene.wheels
                delegate: Item {
                    id: wheel
                    required property string partKey
                    required property real wx
                    required property real wy
                    required property real wsize
                    required property string outlinePath
                    required property string wheelPath
                    objectName: "sceneWheel_" + partKey
                    x: wx
                    y: wy
                    width: wsize
                    height: wsize
                    opacity: root.lit(partKey) ? 1 : root.dimmed
                    Behavior on opacity { NumberAnimation { duration: Motion.base; easing.type: Motion.standard } }
                    Shape {
                        anchors.fill: parent
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath {
                            strokeColor: Theme.textSecondary
                            strokeWidth: 2
                            fillColor: Theme.surface
                            PathSvg { path: wheel.outlinePath }
                        }
                    }
                    Shape {
                        objectName: "sceneBlades_" + wheel.partKey
                        anchors.fill: parent
                        rotation: ticker.turn
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath {
                            strokeColor: Theme.text
                            strokeWidth: 2.4
                            capStyle: ShapePath.RoundCap
                            fillColor: "transparent"
                            PathSvg { path: wheel.wheelPath }
                        }
                    }
                }
            }

            // Where a part can be pressed, and where the keyboard finds it.
            Repeater {
                model: root.scene.areas
                delegate: Item {
                    id: area
                    required property string boxKey
                    required property string boxTitle
                    required property real bx
                    required property real by
                    required property real bw
                    required property real bh
                    readonly property bool selected: root.tour.picked === boxKey
                    objectName: "sceneArea_" + boxKey
                    x: bx
                    y: by
                    width: bw
                    height: bh
                    activeFocusOnTab: true
                    onActiveFocusChanged: if (activeFocus) viewport.reveal(area)
                    Accessible.role: Accessible.Button
                    Accessible.name: boxTitle + (selected ? ", selected" : "")
                    Accessible.onPressAction: root.pick(boxKey)
                    Keys.onReturnPressed: root.pick(boxKey)
                    Keys.onSpacePressed: root.pick(boxKey)
                    Keys.onEscapePressed: root.tour.pick("")
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    Rectangle {
                        anchors.fill: parent
                        visible: area.activeFocus
                        radius: Metrics.radius.s
                        color: "transparent"
                        border.width: 1
                        border.color: Theme.accent
                    }
                }
            }

            Repeater {
                model: root.scene.texts
                delegate: Item {
                    id: entry
                    required property string textKey
                    required property string partKey
                    required property real tx
                    required property real ty
                    required property real tw
                    required property real th
                    required property string textRole
                    required property string textAlign
                    required property string textLabel
                    required property string textValue
                    required property string textUnit
                    required property string textMark
                    required property bool textKnown
                    required property string rowId
                    readonly property bool row: textRole === "value"
                    // Nothing on the drawing may be cut: the runtime test reads this.
                    readonly property bool fits: row ? words.implicitWidth + number.implicitWidth + 22 <= width
                                                     : words.implicitHeight <= height + 4 && words.paintedWidth <= width + 1
                    objectName: rowId !== "" ? "sceneValue_" + rowId : "sceneText_" + textKey
                    x: tx
                    y: ty
                    width: tw
                    height: th
                    opacity: root.lit(partKey) ? 1 : root.dimmed
                    Behavior on opacity { NumberAnimation { duration: Motion.base; easing.type: Motion.standard } }

                    Text {
                        id: words
                        width: entry.row ? implicitWidth : parent.width
                        text: Notation.rich(entry.textLabel)
                        textFormat: Notation.textFormat(entry.textLabel)
                        wrapMode: entry.row ? Text.NoWrap : Text.WordWrap
                        horizontalAlignment: entry.textAlign === "right" ? Text.AlignRight
                                             : entry.textAlign === "center" ? Text.AlignHCenter : Text.AlignLeft
                        color: entry.textRole === "title" || entry.textRole === "symbol" ? Theme.text : Theme.textSecondary
                        font.family: Typography.sans
                        font.pixelSize: Typography.meta
                        font.weight: entry.textRole === "title" || entry.textRole === "symbol" ? Typography.semibold : Typography.regular
                    }
                    Text {
                        id: number
                        visible: entry.row
                        anchors.right: letter.left
                        anchors.rightMargin: 4
                        anchors.baseline: words.baseline
                        text: entry.textValue + (entry.textUnit !== "" ? " " + entry.textUnit : "")
                        textFormat: Text.PlainText
                        color: entry.textKnown ? Theme.text : entry.textMark === "N" ? Theme.textMuted : Theme.warning
                        font.family: entry.textKnown ? Typography.mono : Typography.sans
                        font.pixelSize: Typography.meta
                    }
                    Text {
                        id: letter
                        visible: entry.row
                        width: 10
                        anchors.right: parent.right
                        anchors.baseline: words.baseline
                        horizontalAlignment: Text.AlignRight
                        text: entry.textMark
                        color: entry.textMark === "U" ? Theme.warning : Theme.textMuted
                        font.family: Typography.sans
                        font.pixelSize: Typography.meta
                        font.weight: Typography.semibold
                    }
                }
            }
        }
    }
}
