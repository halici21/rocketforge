import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../../theme"
import "../../components"
import "../engineanimation"

/*
 * A cycle as a moving drawing (LIQ-12, ENGINE_CONCEPT_ANIMATION.md): its
 * components, the streams between them, and ledger rows on each.
 *
 * Every box, line and value is a row of `source`: the EngineConcept controller
 * for the recorded concept, or the lesson, which has no value. Positions are
 * presentation; the connections follow from the cycle. This file places them and
 * computes nothing. It reads no input field, so it always shows the concept as
 * recorded, and it says when that concept is stale.
 *
 *   - A state is a letter named in the legend, and a missing value is a word.
 *     Neither depends on colour.
 *   - Streams differ by the shape of their marks, by line pattern and by the
 *     names at their ends.
 *   - The marks show direction only, all at one speed, and the label says so.
 *     Paused, they and the arrowheads still give the direction.
 *   - A step or a pick dims what it does not concern. Nothing is hidden.
 */
ColumnLayout {
    id: root

    property var source: EngineConcept
    property var tour: EngineAnimation.recordTour
    readonly property bool lesson: source !== EngineConcept
    // The Engine Animation page has its own bar and panel for these.
    property bool controls: true
    property Component footer: null             // stands under the legend
    property alias playing: ticker.playing
    property alias clock: ticker.value            // a test or a capture sets a frame with it

    // Engine Design keeps the picked component as its own selection.
    property bool selectable: false
    property string selectedKey: ""
    signal componentSelected(string key)

    spacing: Metrics.spacing.s

    function showFooter() {
        viewport.following = true
        viewport.contentY = Math.max(0, Math.min(under.y - 4, viewport.contentHeight - viewport.height))
        viewport.following = false
    }
    function pick(key) { tour.pick(key === tour.picked ? "" : key) }
    function lit(key) { return tour.litKeys === "" || tour.litKeys.indexOf("|" + key + "|") >= 0 }
    readonly property real dimmed: 0.4

    onSelectedKeyChanged: if (selectable && selectedKey !== tour.pickedBox) tour.pick(selectedKey)
    Component.onCompleted: {
        if (!selectable)
            return
        if (selectedKey !== "")
            tour.pick(selectedKey)
        else if (tour.pickedBox !== "")
            componentSelected(tour.pickedBox)
    }
    Connections {
        target: root.selectable ? root.tour : null
        function onChanged() {
            if (root.tour.pickedBox !== root.selectedKey)
                root.componentSelected(root.tour.pickedBox)
        }
    }

    MotionClock { id: ticker; objectName: "schematicClock"; shown: root.visible && root.Window.visibility !== Window.Minimized }

    component Caption: Text {
        Layout.fillWidth: true
        color: Theme.textSecondary
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }

    function ink(kind) {
        switch (kind) {
        case "oxidiser": return Theme.series[0]
        case "fuel": return Theme.series[3]
        case "gas": return Theme.series[5]
        case "shaft": return Theme.series[2]
        }
        return Theme.textSecondary
    }
    function weight(kind) { return kind === "gas" ? 3 : kind === "heat" ? 1.5 : 2 }
    // In units of the line's width; the legend repeats it.
    function dash(kind) { return kind === "shaft" ? [4, 2] : kind === "heat" ? [1, 2] : [] }

    Caption {
        objectName: "schematicStale"
        visible: root.source.resultStale
        color: Theme.warning
        text: "Stale: this is the concept as recorded, not the current inputs. Record it again."
    }

    MotionBar {
        visible: root.controls
        Layout.fillWidth: true
        tour: root.tour
        playing: ticker.playing
    }
    TourStrip {
        visible: root.controls
        Layout.fillWidth: true
        tour: root.tour
    }
    Caption {
        objectName: "motionHonesty"
        visible: root.controls
        text: EngineAnimation.motionLabel
    }

    Flickable {
        id: viewport
        objectName: "schematicViewport"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        // Where a bar stands over the drawing, the content ends past the bar.
        readonly property bool wide: drawing.width * drawing.zoom > width + 1
        Behavior on contentX { enabled: viewport.following; NumberAnimation { duration: Motion.data; easing.type: Motion.emphasized } }
        Behavior on contentY { enabled: viewport.following; NumberAnimation { duration: Motion.data; easing.type: Motion.emphasized } }
        property bool following: false
        contentWidth: wide ? drawing.width * drawing.zoom + 12 : width
        contentHeight: content.implicitHeight + (wide ? 12 : 0)
        boundsBehavior: Flickable.StopAtBounds
        // A bar that stays on says that the drawing goes on past the edge.
        ScrollBar.vertical: RFScrollBar {
            policy: viewport.contentHeight > viewport.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        }
        ScrollBar.horizontal: RFScrollBar {
            objectName: "schematicScrollX"
            implicitHeight: 10         // the shared bar sets only a width
            policy: viewport.wide ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        }

        // A step may light something past the edge: bring it in, its start first.
        function follow() {
            var t = root.tour
            if (t.litKeys === "" || t.picked !== "")
                return
            var r = drawing.mapToItem(contentItem, t.litX - 12, t.litY - 12, t.litWidth + 24, t.litHeight + 24)
            following = true
            contentX = Math.max(0, Math.min(r.x, Math.max(contentX, r.x + r.width - width)))
            contentY = Math.max(0, Math.min(r.y, Math.max(contentY, r.y + r.height - height)))
            following = false
        }
        Connections {
            target: root.tour
            function onChanged() { viewport.follow() }
            function onDrawingChanged() { viewport.contentX = 0; viewport.contentY = 0 }
        }

        function reveal(item) {
            var r = item.mapToItem(contentItem, -12, -12, item.width + 24, item.height + 24)
            contentX = Math.max(0, Math.min(r.x, Math.max(contentX, r.x + r.width - width)))
            contentY = Math.max(0, Math.min(r.y, Math.max(contentY, r.y + r.height - height)))
        }

        ColumnLayout {
            id: content
            width: viewport.width - 12
            spacing: Metrics.spacing.s

            RowLayout {
                Layout.fillWidth: true
                spacing: Metrics.spacing.m
                Text {
                    objectName: "schematicTitle"
                    Layout.alignment: Qt.AlignTop
                    text: root.source.schematicTitle
                    color: Theme.text
                    font.family: Typography.sans
                    font.pixelSize: Typography.body
                    font.weight: Typography.semibold
                }
                Caption {
                    objectName: "schematicHonesty"
                text: root.lesson
                      ? "SCHEMATIC — THE CYCLE AS THE PROGRAM MODELS IT, NOT A RECORDED ENGINE; POSITIONS AND SIZES CARRY NO MEANING"
                      : "SCHEMATIC — CONNECTIONS FROM THE RECORDED CYCLE; POSITIONS AND SIZES CARRY NO MEANING"
                }
            }

            Item {
                Layout.preferredWidth: drawing.width * drawing.zoom
                Layout.preferredHeight: drawing.height * drawing.zoom
                Layout.alignment: Qt.AlignLeft

                Item {
                    id: drawing
                    objectName: "schematicDrawing"
                    width: root.source.schematicWidth
                    height: root.source.schematicHeight
                    // Never below its natural size: smaller text could not be read.
                    readonly property real zoom: width > 0 && height > 0
                        ? Math.max(1, Math.min(1.5, (viewport.width - 12) / width,
                                               (viewport.height - 130) / height)) : 1
                    transform: Scale { xScale: drawing.zoom; yScale: drawing.zoom }
                    Accessible.role: Accessible.Graphic
                    Accessible.name: root.source.schematicDescription

                    TapHandler {
                        onTapped: point => root.pick(root.tour.keyAt(point.position.x, point.position.y))
                    }

                    Repeater {
                        model: root.source.schematicLines
                        delegate: Shape {
                            id: line
                            required property string lineKey
                            required property string lineKind
                            required property string linePath
                            required property string headPath
                            required property real midX
                            required property real midY
                            required property int markCount
                            readonly property bool picked: root.tour.picked === lineKey
                            objectName: "schematicLine_" + lineKey
                            anchors.fill: parent
                            preferredRendererType: Shape.CurveRenderer
                            opacity: root.lit(lineKey) ? 1 : root.dimmed
                            Behavior on opacity { NumberAnimation { duration: Motion.base; easing.type: Motion.standard } }

                            StreamMarks {
                                kind: line.lineKind
                                path: line.linePath
                                count: line.markCount
                                clock: ticker.value
                                ink: root.ink(line.lineKind)
                            }
                            ShaftMark {
                                visible: line.lineKind === "shaft"
                                x: line.midX - width / 2
                                y: line.midY - height / 2
                                turn: ticker.turn
                                ink: root.ink("shaft")
                            }

                            ShapePath {
                                strokeColor: root.ink(line.lineKind)
                                strokeWidth: root.weight(line.lineKind) + (line.picked ? 2 : 0)
                                strokeStyle: root.dash(line.lineKind).length ? ShapePath.DashLine
                                                                             : ShapePath.SolidLine
                                dashPattern: root.dash(line.lineKind).length ? root.dash(line.lineKind) : [1, 0]
                                fillColor: "transparent"
                                capStyle: ShapePath.FlatCap
                                PathSvg { path: line.linePath }
                            }
                            ShapePath {
                                strokeColor: "transparent"
                                strokeWidth: 0
                                fillColor: root.ink(line.lineKind)
                                PathSvg { path: line.headPath }
                            }
                        }
                    }

                    Repeater {
                        model: root.source.schematicBoxes
                        delegate: Item {
                            id: box
                            required property string boxKey
                            required property string boxTitle
                            required property bool boxBoundary
                            required property real bx
                            required property real by
                            required property real bw
                            required property real bh
                            required property real figureX
                            required property real figureY
                            required property real figureSize
                            required property string figurePath
                            required property string wheelPath
                            readonly property bool selected: root.tour.picked === boxKey
                            objectName: "schematicBox_" + boxKey
                            x: bx
                            y: by
                            width: bw
                            height: bh
                            opacity: root.lit(boxKey) ? 1 : root.dimmed
                            Behavior on opacity { NumberAnimation { duration: Motion.base; easing.type: Motion.standard } }

                            onSelectedChanged: if (selected) viewport.reveal(box)
                            onActiveFocusChanged: if (activeFocus) viewport.reveal(box)
                            function pick() { root.pick(boxKey) }

                            activeFocusOnTab: true
                            Accessible.role: Accessible.Button
                            Accessible.name: boxTitle + (selected ? ", selected" : "")
                            Accessible.onPressAction: pick()
                            Keys.onReturnPressed: pick()
                            Keys.onSpacePressed: pick()
                            Keys.onEscapePressed: root.tour.pick("")
                            HoverHandler { cursorShape: Qt.PointingHandCursor }

                            Rectangle {
                                anchors.fill: parent
                                radius: Metrics.radius.s
                                color: box.boxBoundary ? "transparent" : Theme.surfaceSubtle
                                border.width: box.boxBoundary ? 0 : 1
                                border.color: Theme.borderStrong
                            }
                            // A boundary of the concept, not a component of it.
                            RFDashedFrame {
                                anchors.fill: parent
                                visible: box.boxBoundary
                                radius: Metrics.radius.s
                                strokeColor: Theme.textMuted
                            }
                            // Selected: a solid ring. Keyboard focus: a thin one outside it.
                            Rectangle {
                                anchors.fill: parent
                                anchors.margins: -2
                                visible: box.selected
                                radius: Metrics.radius.s + 2
                                color: "transparent"
                                border.width: 2
                                border.color: Theme.accent
                            }
                            Rectangle {
                                anchors.fill: parent
                                anchors.margins: -5
                                visible: box.activeFocus
                                radius: Metrics.radius.s + 5
                                color: "transparent"
                                border.width: 1
                                border.color: Theme.accent
                            }
                            Text {
                                x: 8
                                y: 4
                                width: parent.width - 16 - (box.figureY < 10 ? box.figureSize : 0)
                                text: box.boxTitle
                                elide: Text.ElideRight
                                color: Theme.text
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                                font.weight: Typography.semibold
                            }
                            // A sign for the kind of part. Its wheel turns when the part does.
                            Item {
                                visible: box.figureSize > 0
                                x: box.figureX
                                y: box.figureY
                                width: box.figureSize
                                height: box.figureSize
                                Shape {
                                    anchors.fill: parent
                                    preferredRendererType: Shape.CurveRenderer
                                    ShapePath {
                                        strokeColor: Theme.textSecondary
                                        strokeWidth: box.figureSize > 30 ? 1.8 : 1.2
                                        fillColor: "transparent"
                                        PathSvg { path: box.figurePath }
                                    }
                                }
                                Shape {
                                    visible: box.wheelPath !== ""
                                    anchors.fill: parent
                                    rotation: ticker.turn
                                    preferredRendererType: Shape.CurveRenderer
                                    ShapePath {
                                        strokeColor: Theme.text
                                        strokeWidth: box.figureSize > 30 ? 2 : 1.4
                                        capStyle: ShapePath.RoundCap
                                        fillColor: "transparent"
                                        PathSvg { path: box.wheelPath }
                                    }
                                }
                            }
                        }
                    }

                    Repeater {
                        model: root.source.schematicValues
                        delegate: Item {
                            id: value
                            required property string boxKey
                            required property string rowId
                            required property string shortLabel
                            required property string valueText
                            required property string valueUnit
                            required property string valueMark
                            required property bool valueKnown
                            required property string detail
                            required property real bx
                            required property real by
                            required property real bw
                            required property real bh
                            // Nothing on the drawing may be cut: the runtime test reads this.
                            readonly property bool fits: label.implicitWidth + number.implicitWidth + 30 <= width
                            objectName: "schematicValue_" + rowId
                            x: bx
                            y: by
                            width: bw
                            height: bh
                            opacity: root.lit(boxKey) ? 1 : root.dimmed
                            Behavior on opacity { NumberAnimation { duration: Motion.base; easing.type: Motion.standard } }

                            HoverHandler { id: hover }
                            RFTooltip {
                                visible: hover.hovered
                                text: Notation.plain(value.detail)
                            }

                            Text {
                                id: label
                                x: 8
                                anchors.verticalCenter: parent.verticalCenter
                                text: Notation.rich(value.shortLabel)
                                textFormat: Notation.textFormat(value.shortLabel)
                                color: Theme.textSecondary
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            Text {
                                id: number
                                anchors.right: mark.left
                                anchors.rightMargin: 4
                                anchors.verticalCenter: parent.verticalCenter
                                text: value.valueText + (value.valueUnit !== "" ? " " + value.valueUnit : "")
                                textFormat: Text.PlainText
                                color: value.valueKnown ? Theme.text
                                       : value.valueMark === "N" ? Theme.textMuted : Theme.warning
                                font.family: value.valueKnown ? Typography.mono : Typography.sans
                                font.pixelSize: Typography.meta
                            }
                            Text {
                                id: mark
                                width: 10
                                anchors.right: parent.right
                                anchors.rightMargin: 6
                                anchors.verticalCenter: parent.verticalCenter
                                horizontalAlignment: Text.AlignRight
                                text: value.valueMark
                                color: value.valueMark === "U" ? Theme.warning : Theme.textMuted
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                                font.weight: Typography.semibold
                            }
                        }
                    }
                }
            }

            // ---- legend: every pattern and letter, in words ------------------
            Flow {
                objectName: "schematicLegend"
                Layout.fillWidth: true
                spacing: Metrics.spacing.m

                Repeater {
                    model: root.source.schematicKinds
                    delegate: Row {
                        id: sample
                        required property string kindKey
                        required property string kindWord
                        spacing: Metrics.spacing.xs
                        Shape {
                            width: 34
                            height: 14
                            preferredRendererType: Shape.CurveRenderer
                            StreamMark {
                                anchors.centerIn: parent
                                visible: sample.kindKey !== "shaft"
                                kind: sample.kindKey
                                ink: root.ink(sample.kindKey)
                            }
                            ShapePath {
                                strokeColor: root.ink(sample.kindKey)
                                strokeWidth: root.weight(sample.kindKey)
                                strokeStyle: root.dash(sample.kindKey).length ? ShapePath.DashLine
                                                                            : ShapePath.SolidLine
                                dashPattern: root.dash(sample.kindKey).length ? root.dash(sample.kindKey) : [1, 0]
                                fillColor: "transparent"
                                capStyle: ShapePath.FlatCap
                                PathSvg { path: "M 0 7 L 34 7" }
                            }
                        }
                        Text {
                            text: sample.kindWord
                            color: Theme.textSecondary
                            font.family: Typography.sans
                            font.pixelSize: Typography.meta
                        }
                    }
                }
                Text {
                    visible: root.source.schematicHasBoundary
                    text: "Dashed box: boundary of the concept, not a component"
                    color: Theme.textSecondary
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                }
                Text {
                    visible: !root.lesson
                    text: "C computed · S stated · U unresolved · N not applicable"
                    color: Theme.textSecondary
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                }
            }

            Loader {
                id: under
                Layout.fillWidth: true
                active: root.footer !== null
                visible: active
                sourceComponent: root.footer
            }

            Repeater {
                model: root.source.schematicNotes
                delegate: Caption {
                    required property string noteText
                    objectName: "schematicNote"
                    text: noteText
                }
            }

            // ---- every value the drawing lacks, with its reason --------------
            RFSectionLabel {
                objectName: "schematicOpenTitle"
                Layout.topMargin: Metrics.spacing.s
                visible: openList.count > 0
                text: "Unresolved on this drawing"
            }
            Repeater {
                id: openList
                model: root.source.schematicOpen
                delegate: ColumnLayout {
                    id: open
                    required property string openNames
                    required property string openReason
                    objectName: "schematicOpen"
                    Layout.fillWidth: true
                    spacing: 0
                    Caption {
                        color: Theme.text
                        text: Notation.rich(open.openNames)
                        textFormat: Notation.textFormat(open.openNames)
                    }
                    Caption {
                        Layout.leftMargin: Metrics.spacing.m
                        text: Notation.rich(open.openReason)
                        textFormat: Notation.textFormat(open.openReason)
                    }
                }
            }
        }
    }
}
