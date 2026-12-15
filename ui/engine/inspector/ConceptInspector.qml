import QtQuick
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * The inspector beside the recorded concept: the record itself, or the rows of
 * the component picked on the drawing, each with its state, source and reason.
 * Every text is the controller's; nothing here is edited or computed.
 */
Column {
    id: root

    property Item inspector: null
    property string boxKey: ""

    width: parent ? parent.width : 0
    spacing: Metrics.spacing.l

    component Caption: Text {
        width: parent ? parent.width : 0
        wrapMode: Text.WordWrap
        color: Theme.textSecondary
        font.family: Typography.sans
        font.pixelSize: Typography.meta
    }
    component Heading: Text {
        width: parent ? parent.width : 0
        wrapMode: Text.WordWrap
        color: Theme.text
        font.family: Typography.sans
        font.pixelSize: Typography.groupLabel + 3
        font.weight: Typography.semibold
    }

    // ---- the record ------------------------------------------------------

    Column {
        width: parent.width
        spacing: Metrics.spacing.s
        visible: root.boxKey === ""

        Heading { text: EngineConcept.hasResult ? EngineConcept.schematicTitle : "No concept recorded" }
        RFStatusChip {
            objectName: "designStatus"
            visible: EngineConcept.hasResult
            text: EngineConcept.statusLabel
            tone: EngineConcept.statusTone
        }
        Repeater {
            model: EngineConcept.staleReasons
            delegate: Caption {
                required property string modelData
                color: Theme.warning
                text: Notation.rich(modelData)
                textFormat: Notation.textFormat(modelData)
            }
        }
        Caption {
            visible: EngineConcept.hasResult
            text: "Select a component for its rows. The full ledger is on the Engine Concept page."
        }
    }

    // ---- the picked component --------------------------------------------

    Column {
        width: parent.width
        spacing: Metrics.spacing.s
        visible: root.boxKey !== ""

        Repeater {
            model: EngineConcept.schematicBoxes
            delegate: Column {
                id: picked
                required property string boxKey
                required property string boxTitle
                required property bool boxBoundary
                width: parent.width
                visible: boxKey === root.boxKey
                spacing: Metrics.spacing.xs
                Heading { objectName: "designPicked"; text: picked.boxTitle }
                Caption {
                    visible: picked.boxBoundary
                    text: "Boundary of the concept, not a component of it"
                }
            }
        }
        Caption {
            visible: EngineConcept.resultStale
            color: Theme.warning
            text: "Stale: the values are those of the record."
        }
        Repeater {
            model: EngineConcept.schematicValues
            delegate: Column {
                id: row
                required property string boxKey
                required property string rowId
                required property string fullLabel
                required property string valueText
                required property string valueUnit
                required property string valueState
                required property string valueSource
                required property string valueWhy
                required property bool valueKnown
                objectName: "designRow_" + rowId
                width: parent.width
                visible: boxKey === root.boxKey
                topPadding: Metrics.spacing.xs
                spacing: 2

                Caption {
                    text: Notation.rich(row.fullLabel)
                    textFormat: Notation.textFormat(row.fullLabel)
                }
                Text {
                    objectName: "designValue_" + row.rowId
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: row.valueText + (row.valueUnit !== "" ? " " + row.valueUnit : "")
                    textFormat: Text.PlainText
                    color: row.valueKnown ? Theme.text
                           : row.valueState === "Not applicable" ? Theme.textMuted : Theme.warning
                    font.family: row.valueKnown ? Typography.mono : Typography.sans
                    font.pixelSize: Typography.body
                }
                Caption {
                    text: [row.valueKnown ? row.valueState : "", row.valueSource]
                          .filter(t => t !== "").join(" · ")
                    visible: text !== ""
                    color: Theme.textMuted
                }
                Caption {
                    visible: row.valueWhy !== ""
                    text: Notation.rich(row.valueWhy)
                    textFormat: Notation.textFormat(row.valueWhy)
                }
            }
        }
    }

    RFButton {
        width: parent.width
        visible: EngineConcept.hasResult         // without a record the tab itself has it
        text: "Open Engine Concept"
        compact: true
        onClicked: if (root.inspector) root.inspector.conceptPageRequested()
    }
}
