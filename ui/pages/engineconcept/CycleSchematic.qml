import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * The cycle of the recorded concept as a drawing (LIQ-12): its components, the
 * streams between them, and ledger rows on each.
 *
 * Every box, line and value is a row of the EngineConcept controller's
 * schematic models, built when a concept is recorded or loaded. Positions are
 * presentation; the connections follow from the recorded cycle. This file
 * places them and computes nothing. It reads no input field, so it always shows
 * the concept as recorded, and it says when that concept is stale.
 *
 *   - A state is a letter named in the legend, and a missing value is a word.
 *     Neither depends on colour.
 *   - Streams differ by line pattern and by the names at their ends.
 *   - Nothing moves: the arrowheads give the direction.
 */
ColumnLayout {
    id: root

    // Engine Design lets a component be selected; the Engine Concept page does not.
    property bool selectable: false
    property string selectedKey: ""
    signal componentSelected(string key)

    spacing: Metrics.spacing.s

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
        visible: EngineConcept.resultStale
        color: Theme.warning
        text: "Stale: this is the concept as recorded, not the current inputs. Record it again."
    }

    Flickable {
        id: viewport
        objectName: "schematicViewport"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        // Where a bar stands over the drawing, the content ends past the bar.
        readonly property bool wide: drawing.width * drawing.zoom > width + 1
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

        function reveal(item) {
            var r = item.mapToItem(contentItem, -12, -12, item.width + 24, item.height + 24)
            contentX = Math.max(0, Math.min(r.x, Math.max(contentX, r.x + r.width - width)))
            contentY = Math.max(0, Math.min(r.y, Math.max(contentY, r.y + r.height - height)))
        }

        ColumnLayout {
            id: content
            width: viewport.width - 12
            spacing: Metrics.spacing.s

            Text {
                objectName: "schematicTitle"
                text: EngineConcept.schematicTitle
                color: Theme.text
                font.family: Typography.sans
                font.pixelSize: Typography.body
                font.weight: Typography.semibold
            }
            Caption {
                objectName: "schematicHonesty"
                text: "SCHEMATIC — CONNECTIONS FROM THE RECORDED CYCLE; POSITIONS AND SIZES CARRY NO MEANING"
            }

            Item {
                Layout.preferredWidth: drawing.width * drawing.zoom
                Layout.preferredHeight: drawing.height * drawing.zoom
                Layout.alignment: Qt.AlignLeft

                Item {
                    id: drawing
                    objectName: "schematicDrawing"
                    width: EngineConcept.schematicWidth
                    height: EngineConcept.schematicHeight
                    // Never below its natural size: smaller text could not be read.
                    readonly property real zoom: width > 0 && height > 0
                        ? Math.max(1, Math.min(1.5, (viewport.width - 12) / width,
                                               (viewport.height - 130) / height)) : 1
                    transform: Scale { xScale: drawing.zoom; yScale: drawing.zoom }
                    Accessible.role: Accessible.Graphic
                    Accessible.name: EngineConcept.schematicDescription

                    Repeater {
                        model: EngineConcept.schematicLines
                        delegate: Shape {
                            id: line
                            required property string lineKey
                            required property string lineKind
                            required property string linePath
                            required property string headPath
                            objectName: "schematicLine_" + lineKey
                            anchors.fill: parent
                            preferredRendererType: Shape.CurveRenderer

                            ShapePath {
                                strokeColor: root.ink(line.lineKind)
                                strokeWidth: root.weight(line.lineKind)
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
                        model: EngineConcept.schematicBoxes
                        delegate: Item {
                            id: box
                            required property string boxKey
                            required property string boxTitle
                            required property bool boxBoundary
                            required property real bx
                            required property real by
                            required property real bw
                            required property real bh
                            readonly property bool selected: root.selectable && root.selectedKey === boxKey
                            objectName: "schematicBox_" + boxKey
                            x: bx
                            y: by
                            width: bw
                            height: bh

                            onSelectedChanged: if (selected) viewport.reveal(box)
                            onActiveFocusChanged: if (activeFocus) viewport.reveal(box)
                            function pick() { root.componentSelected(selected ? "" : boxKey) }

                            activeFocusOnTab: root.selectable
                            Accessible.ignored: !root.selectable
                            Accessible.role: Accessible.Button
                            Accessible.name: boxTitle + (selected ? ", selected" : "")
                            Accessible.onPressAction: pick()
                            Keys.onReturnPressed: pick()
                            Keys.onSpacePressed: pick()
                            Keys.onEscapePressed: root.componentSelected("")
                            TapHandler { enabled: root.selectable; onTapped: box.pick() }
                            HoverHandler {
                                enabled: root.selectable
                                cursorShape: Qt.PointingHandCursor
                            }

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
                                width: parent.width - 16
                                text: box.boxTitle
                                elide: Text.ElideRight
                                color: Theme.text
                                font.family: Typography.sans
                                font.pixelSize: Typography.meta
                                font.weight: Typography.semibold
                            }
                        }
                    }

                    Repeater {
                        model: EngineConcept.schematicValues
                        delegate: Item {
                            id: value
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
                    model: EngineConcept.schematicKinds
                    delegate: Row {
                        id: kind
                        required property string kindKey
                        required property string kindWord
                        spacing: Metrics.spacing.xs
                        Shape {
                            width: 26
                            height: 14
                            preferredRendererType: Shape.CurveRenderer
                            ShapePath {
                                strokeColor: root.ink(kind.kindKey)
                                strokeWidth: root.weight(kind.kindKey)
                                strokeStyle: root.dash(kind.kindKey).length ? ShapePath.DashLine
                                                                            : ShapePath.SolidLine
                                dashPattern: root.dash(kind.kindKey).length ? root.dash(kind.kindKey) : [1, 0]
                                fillColor: "transparent"
                                capStyle: ShapePath.FlatCap
                                PathSvg { path: "M 0 7 L 26 7" }
                            }
                        }
                        Text {
                            text: kind.kindWord
                            color: Theme.textSecondary
                            font.family: Typography.sans
                            font.pixelSize: Typography.meta
                        }
                    }
                }
                Text {
                    visible: EngineConcept.schematicHasBoundary
                    text: "Dashed box: boundary of the concept, not a component"
                    color: Theme.textSecondary
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                }
                Text {
                    text: "C computed · S stated · U unresolved · N not applicable"
                    color: Theme.textSecondary
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                }
            }

            Repeater {
                model: EngineConcept.schematicNotes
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
                model: EngineConcept.schematicOpen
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
