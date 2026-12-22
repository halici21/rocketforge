import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import RocketForge 1.0
import "../theme"
import "../components"
import "engineconcept"

/*
 * Engine Concept - the Liquid Engine chain recorded as one engine at its
 * design point (LIQ-7), with the power balance of a gas generator (LIQ-8) or of
 * an expander or staged-combustion cycle (LIQ-10), and the first-order
 * regenerative-cooling estimate (LIQ-9), the engine length and envelope (LIQ-11),
 * the nozzle contour (LIQ-14) and the cooling channel (LIQ-15). The recorded
 * concept has its ledger, its cycle schematic (LIQ-12) and, when it has a solved
 * channel, that channel's profile. Export writes it as files for other programs
 * (LIQ-18).
 *
 * Nothing is recorded until Record concept is pressed. Opening the page,
 * editing an input, expanding the database context and changes upstream only
 * re-read the controller. Every number, unit, state and reason comes from the
 * EngineConcept controller; this file lays them out and computes nothing.
 *
 *   - Each row is Computed, Stated, Unresolved or Not applicable, with its
 *     source gate. An Unresolved row says why and is never shown as zero.
 *   - Only the engine mass with its basis, the two correction factors, the
 *     cooling and envelope inputs and, for a pump-fed engine with a stated cycle, that
 *     cycle's power-balance inputs are stated here; every other value is an
 *     upstream record's or a model's.
 *   - The database context lists recorded engines with the same pair and
 *     cycle. It is context, not a check: it gives the concept no value.
 */
Item {
    id: page

    // Bubbled by WorkspaceHost: an issue's link opens its upstream page.
    signal workspaceRequested(int index)

    // The recorded concept's view, by name: the ledger, the cycle schematic,
    // the cooling channel (LIQ-15) and the sensitivity study (LIQ-17). A record
    // without a channel shows its ledger in place of the channel.
    property string chosenView: "ledger"
    readonly property var viewNames: EngineConcept.hasChannelProfile
                                     ? ["ledger", "cycle", "channel", "sensitivity"]
                                     : ["ledger", "cycle", "sensitivity"]
    readonly property var viewTitles: ({ ledger: ["Ledger", "Ledger"], cycle: ["Cycle", "Cycle schematic"],
                                         channel: ["Channel", "Cooling channel"],
                                         sensitivity: ["Sensitivity", "Sensitivity"] })
    readonly property string resultView: viewNames.indexOf(chosenView) >= 0 ? chosenView : "ledger"

    // LIQ-18: the user picks the folder; the package becomes a new folder inside it.
    FolderDialog {
        id: exportDialog
        objectName: "conceptExportDialog"
        title: "Choose where the analysis package's folder goes"
        acceptLabel: "Export here"
        onAccepted: EngineConcept.exportPackage(selectedFolder)
    }

    component Note: Text {
        Layout.fillWidth: true
        visible: text !== ""
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }

    component Cell: Text {
        color: Theme.text
        font.family: Typography.mono
        font.pixelSize: Typography.meta
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }

    // The value columns are wide enough for a per-branch pair; the rest share
    // what is left.
    readonly property int valueWidth: 120
    readonly property int unitWidth: 64
    readonly property int stateWidth: 160
    readonly property int sourceWidth: 52

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "Engine Concept"
            subtitle: "The Liquid Engine chain recorded as one engine at its design point"

            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: EngineConcept.powerApplies ? "Record · power balance, cooling and envelope"
                                                         : "Record · cooling estimate"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "conceptStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: EngineConcept.statusLabel
                        tone: EngineConcept.statusTone
                    }
                }
            }
        }

        RFDesignChainStrip {
            Layout.fillWidth: true
            chain: "liquidengine"
            currentKey: "engineconcept"
            onOpenRequested: (index) => page.workspaceRequested(index)
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Metrics.spacing.m

            // ---- the record action and what it reads ------------------------
            RFPanel {
                Layout.preferredWidth: 380
                Layout.fillHeight: true
                title: "Record"

                Flickable {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: width
                    contentHeight: side.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: RFScrollBar {}

                    ColumnLayout {
                        id: side
                        width: parent.width
                        spacing: Metrics.spacing.s

                        // Nothing can be recorded while another page blocks this one, so
                        // that and its link come before the long list of inputs.
                        Repeater {
                            id: upstreamList
                            model: EngineConcept.upstreamIssues
                            delegate: RFIssueLine {
                                objectName: "conceptIssue"
                                required property var modelData
                                required property int index
                                Layout.fillWidth: true
                                text: modelData.message
                                code: modelData.code
                                showLink: firstForPage(upstreamList.model, index)
                                onOpenRequested: (target) => page.workspaceRequested(target)
                            }
                        }
                        Note {
                            text: "Every value comes from an upstream record or from what is "
                                  + "stated here. No input has a default."
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.m
                            RFNumberField {
                                objectName: "conceptMass"
                                Layout.fillWidth: true
                                label: "Engine mass"
                                unit: "kg"
                                step: 1
                                text: EngineConcept.engineMassText
                                onEdited: EngineConcept.setEngineMass(text)
                            }
                            RFComboBox {
                                objectName: "conceptMassBasis"
                                Layout.fillWidth: true
                                label: "Mass basis"
                                model: EngineConcept.massBasisOptions
                                currentIndex: EngineConcept.massBasisIndex
                                onActivated: function (index) { EngineConcept.setMassBasis(index) }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.m
                            RFNumberField {
                                objectName: "conceptEtaCstar"
                                Layout.fillWidth: true
                                label: "η<sub>c*</sub> = c*<sub>real</sub> / c*<sub>ideal</sub>"
                                step: 0.01
                                text: EngineConcept.etaCstarText
                                onEdited: EngineConcept.setEtaCstar(text)
                            }
                            RFNumberField {
                                objectName: "conceptEtaCf"
                                Layout.fillWidth: true
                                label: "η<sub>CF</sub> = CF<sub>real</sub> / CF<sub>ideal</sub>"
                                step: 0.01
                                text: EngineConcept.etaCfText
                                onEdited: EngineConcept.setEtaCf(text)
                            }
                        }

                        // ---- LIQ-8, LIQ-10: the stated cycle's power balance ----
                        RFSectionLabel {
                            objectName: "conceptPowerSection"
                            visible: EngineConcept.powerApplies
                            text: EngineConcept.powerTitle
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            visible: EngineConcept.powerApplies
                            columns: 2
                            columnSpacing: Metrics.spacing.m
                            rowSpacing: Metrics.spacing.s
                            Repeater {
                                model: EngineConcept.powerModel
                                delegate: RFNumberField {
                                    required property string fieldKey
                                    required property string fieldLabel
                                    required property string fieldUnit
                                    required property real fieldStep
                                    required property string fieldText
                                    objectName: "conceptPower_" + fieldKey
                                    Layout.fillWidth: true
                                    label: fieldLabel
                                    unit: fieldUnit
                                    step: fieldStep
                                    text: fieldText
                                    onEdited: EngineConcept.setPower(fieldKey, text)
                                }
                            }
                        }
                        Note {
                            visible: EngineConcept.powerApplies
                            text: EngineConcept.powerNote
                        }

                        // ---- LIQ-16: the turbopump, with the power balance ----
                        RFSectionLabel {
                            objectName: "conceptTurbopumpSection"
                            visible: EngineConcept.powerApplies
                            text: "Turbopump · first order"
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            visible: EngineConcept.powerApplies
                            columns: 2
                            columnSpacing: Metrics.spacing.m
                            rowSpacing: Metrics.spacing.s
                            Repeater {
                                model: EngineConcept.turbopumpModel
                                delegate: RFNumberField {
                                    required property string fieldKey
                                    required property string fieldLabel
                                    required property string fieldUnit
                                    required property real fieldStep
                                    required property string fieldText
                                    objectName: "conceptTurbopump_" + fieldKey
                                    Layout.fillWidth: true
                                    label: fieldLabel
                                    unit: fieldUnit
                                    step: fieldStep
                                    text: fieldText
                                    onEdited: EngineConcept.setTurbopump(fieldKey, text)
                                }
                            }
                        }
                        Note {
                            visible: EngineConcept.powerApplies
                            text: EngineConcept.turbopumpNote
                        }

                        // ---- LIQ-9: regenerative cooling, any engine ----
                        RFSectionLabel {
                            objectName: "conceptCoolingSection"
                            text: "Regenerative cooling · first order"
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2
                            columnSpacing: Metrics.spacing.m
                            rowSpacing: Metrics.spacing.s
                            RFComboBox {
                                objectName: "conceptCoolant"
                                Layout.fillWidth: true
                                label: "Coolant"
                                model: EngineConcept.coolantOptions
                                currentIndex: EngineConcept.coolantIndex
                                onActivated: function (index) { EngineConcept.setCoolant(index) }
                            }
                            Repeater {
                                model: EngineConcept.coolingModel
                                delegate: RFNumberField {
                                    required property string fieldKey
                                    required property string fieldLabel
                                    required property string fieldUnit
                                    required property real fieldStep
                                    required property string fieldText
                                    objectName: "conceptCooling_" + fieldKey
                                    Layout.fillWidth: true
                                    label: fieldLabel
                                    unit: fieldUnit
                                    step: fieldStep
                                    text: fieldText
                                    onEdited: EngineConcept.setCooling(fieldKey, text)
                                }
                            }
                        }
                        Note { text: EngineConcept.coolingNote }

                        // ---- LIQ-11: length and envelope --------------------------
                        RFSectionLabel {
                            objectName: "conceptEnvelopeSection"
                            text: "Engine envelope"
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2
                            columnSpacing: Metrics.spacing.m
                            rowSpacing: Metrics.spacing.s
                            RFComboBox {
                                objectName: "conceptNozzleShape"
                                Layout.fillWidth: true
                                label: "Nozzle shape"
                                model: EngineConcept.nozzleShapeOptions
                                currentIndex: EngineConcept.nozzleShapeIndex
                                onActivated: function (index) { EngineConcept.setNozzleShape(index) }
                            }
                            Repeater {
                                model: EngineConcept.envelopeModel
                                delegate: RFNumberField {
                                    required property string fieldKey
                                    required property string fieldLabel
                                    required property string fieldUnit
                                    required property real fieldStep
                                    required property string fieldText
                                    objectName: "conceptEnvelope_" + fieldKey
                                    Layout.fillWidth: true
                                    label: fieldLabel
                                    unit: fieldUnit
                                    step: fieldStep
                                    text: fieldText
                                    onEdited: EngineConcept.setEnvelope(fieldKey, text)
                                }
                            }
                        }
                        Note { text: EngineConcept.envelopeNote }

                        // ---- LIQ-14: the nozzle contour ---------------------------
                        RFSectionLabel {
                            objectName: "conceptContourSection"
                            text: "Nozzle contour"
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2
                            columnSpacing: Metrics.spacing.m
                            rowSpacing: Metrics.spacing.s
                            Repeater {
                                model: EngineConcept.contourModel
                                delegate: RFNumberField {
                                    required property string fieldKey
                                    required property string fieldLabel
                                    required property string fieldUnit
                                    required property real fieldStep
                                    required property string fieldText
                                    objectName: "conceptContour_" + fieldKey
                                    Layout.fillWidth: true
                                    label: fieldLabel
                                    unit: fieldUnit
                                    step: fieldStep
                                    text: fieldText
                                    onEdited: EngineConcept.setContour(fieldKey, text)
                                }
                            }
                        }
                        Note { text: EngineConcept.contourNote }

                        // ---- LIQ-15: the cooling channel --------------------------
                        RFSectionLabel {
                            objectName: "conceptChannelSection"
                            text: "Cooling channel"
                        }
                        RFComboBox {
                            objectName: "conceptChannelRoute"
                            Layout.fillWidth: true
                            label: "Coolant route"
                            model: EngineConcept.channelRouteOptions
                            currentIndex: EngineConcept.channelRouteIndex
                            onActivated: function (index) { EngineConcept.setChannelRoute(index) }
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            visible: EngineConcept.channelRouteIndex > 0
                            columns: 2
                            columnSpacing: Metrics.spacing.m
                            rowSpacing: Metrics.spacing.s
                            Repeater {
                                model: EngineConcept.channelModel
                                delegate: RFNumberField {
                                    required property string fieldKey
                                    required property string fieldLabel
                                    required property string fieldUnit
                                    required property real fieldStep
                                    required property string fieldText
                                    objectName: "conceptChannel_" + fieldKey
                                    Layout.fillWidth: true
                                    label: fieldLabel
                                    unit: fieldUnit
                                    step: fieldStep
                                    text: fieldText
                                    onEdited: EngineConcept.setChannel(fieldKey, text)
                                }
                            }
                        }
                        Note { text: EngineConcept.channelNote }

                        Repeater {
                            id: inputIssueList
                            model: EngineConcept.inputIssues
                            delegate: RFIssueLine {
                                objectName: "conceptIssue"
                                required property var modelData
                                Layout.fillWidth: true
                                text: modelData.message
                                code: modelData.code
                            }
                        }
                        Repeater {
                            model: EngineConcept.warnings
                            delegate: Note {
                                required property var modelData
                                objectName: "conceptWarning"
                                color: Theme.warning
                                text: "• " + modelData.message
                            }
                        }

                        RFSectionLabel {
                            visible: EngineConcept.staleReasons.length > 0
                            text: "What changed since the record"
                        }
                        Repeater {
                            model: EngineConcept.staleReasons
                            delegate: Note {
                                required property var modelData
                                objectName: "conceptStaleReason"
                                color: Theme.warning
                                text: "• " + modelData
                            }
                        }

                        RFSectionLabel {
                            visible: EngineConcept.hasResult
                            text: "Read from"
                        }
                        Repeater {
                            model: EngineConcept.upstreamModel
                            delegate: RowLayout {
                                required property string gate
                                required property string name
                                required property string identity
                                required property string rowStatus
                                Layout.fillWidth: true
                                spacing: Metrics.spacing.s
                                Cell { text: gate; Layout.preferredWidth: 48; color: Theme.textMuted }
                                Text {
                                    Layout.fillWidth: true
                                    text: name + " · " + rowStatus
                                    color: Theme.text
                                    font.family: Typography.sans
                                    font.pixelSize: Typography.meta
                                    wrapMode: Text.WordWrap
                                }
                                Cell { text: identity; color: Theme.textMuted }
                            }
                        }
                    }
                }

                // The action stays in view however long the inputs are.
                Note {
                    objectName: "conceptBlocked"
                    readonly property int count: upstreamList.count + inputIssueList.count
                    visible: count > 0
                    color: Theme.warning
                    text: count + (count === 1 ? " issue stops" : " issues stop") + " the record; listed "
                          + (inputIssueList.count === 0 ? "above" : upstreamList.count === 0 ? "under"
                                                                                             : "above and under")
                          + " the inputs."
                }
                Note { objectName: "conceptMessage"; text: EngineConcept.message; wrapMode: Text.Wrap }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Metrics.spacing.s
                    RFButton {
                        objectName: "conceptCopy"
                        text: "Copy record"
                        variant: "quiet"
                        enabled: EngineConcept.hasResult
                        onClicked: EngineConcept.copyRecord()
                    }
                    RFButton {
                        objectName: "conceptExport"
                        text: "Export…"
                        variant: "quiet"
                        enabled: EngineConcept.hasResult
                        Accessible.role: Accessible.Button
                        Accessible.name: "Export analysis package"
                        Accessible.description: "Write the recorded concept as files for CFD and other programs"
                        onClicked: exportDialog.open()
                    }
                    Item { Layout.fillWidth: true }
                    RFButton {
                        objectName: "conceptRecord"
                        text: "Record concept"
                        variant: "primary"
                        enabled: EngineConcept.canRecord
                        onClicked: EngineConcept.recordConcept()
                    }
                }
            }

            // ---- the ledger --------------------------------------------------
            RFPanel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                title: page.viewTitles[page.resultView][1]
                trailing: Component {
                    RFSegmentedControl {
                        objectName: "conceptView"
                        visible: EngineConcept.hasResult
                        implicitWidth: 90 * page.viewNames.length
                        model: page.viewNames.map(name => page.viewTitles[name][0])
                        currentIndex: page.viewNames.indexOf(page.resultView)
                        onSelected: index => page.chosenView = page.viewNames[index]
                        Accessible.role: Accessible.PageTabList
                        Accessible.name: "View of the recorded concept"
                    }
                }

                RFEmptyState {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: !EngineConcept.hasResult
                    title: "Not recorded yet"
                    body: "Compute the sizing, the chamber geometry and the injector study, "
                          + "then press Record concept."
                }

                // Built only while it is shown, from the same record.
                Loader {
                    objectName: "conceptSchematic"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    active: EngineConcept.hasResult && page.resultView === "cycle"
                    visible: active
                    sourceComponent: CycleSchematic {}
                }
                Loader {
                    objectName: "conceptChannelProfile"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    active: page.resultView === "channel"
                    visible: active
                    sourceComponent: ChannelProfile {}
                }
                Loader {
                    objectName: "conceptSensitivity"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    active: EngineConcept.hasResult && page.resultView === "sensitivity"
                    visible: active
                    sourceComponent: SensitivityView {}
                }

                Flickable {
                    objectName: "conceptLedger"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: EngineConcept.hasResult && page.resultView === "ledger"
                    clip: true
                    contentWidth: width
                    contentHeight: ledger.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: RFScrollBar {}

                    ColumnLayout {
                        id: ledger
                        width: parent.width - 12
                        spacing: 2

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Metrics.spacing.s
                            Repeater {
                                model: [["Quantity", -1, false],
                                        ["Value", 2 * page.valueWidth + Metrics.spacing.s, true],
                                        ["Unit", page.unitWidth, false],
                                        ["State", page.stateWidth, false],
                                        ["Source", page.sourceWidth, false]]
                                delegate: Text {
                                    required property var modelData
                                    Layout.fillWidth: modelData[1] < 0
                                    Layout.preferredWidth: modelData[1] < 0 ? -1 : modelData[1]
                                    horizontalAlignment: modelData[2] ? Text.AlignRight : Text.AlignLeft
                                    text: modelData[0]
                                    color: Theme.textMuted
                                    font.family: Typography.sans
                                    font.pixelSize: Typography.meta
                                }
                            }
                        }

                        Repeater {
                            model: EngineConcept.ledgerModel
                            delegate: ColumnLayout {
                                id: line
                                required property string rowKey
                                required property string groupTitle
                                required property bool firstInGroup
                                required property bool groupBranched
                                required property string rowLabel
                                required property bool branched
                                required property string rowValue
                                required property string oxValue
                                required property string fuelValue
                                required property string rowUnit
                                required property string rowState
                                required property string oxState
                                required property string fuelState
                                required property bool known
                                required property string rowSource
                                required property string rowReason
                                required property string rowNote
                                Layout.fillWidth: true
                                spacing: 0

                                RFSectionLabel {
                                    Layout.topMargin: Metrics.spacing.s
                                    visible: line.firstInGroup
                                    text: line.groupTitle
                                }
                                // A group with per-branch rows names its two value columns.
                                RowLayout {
                                    visible: line.firstInGroup && line.groupBranched
                                    Layout.fillWidth: true
                                    spacing: Metrics.spacing.s
                                    Item { Layout.fillWidth: true; implicitHeight: 1 }
                                    Repeater {
                                        model: ["Oxidiser", "Fuel"]
                                        delegate: Text {
                                            required property string modelData
                                            Layout.preferredWidth: page.valueWidth
                                            horizontalAlignment: Text.AlignRight
                                            text: modelData
                                            color: Theme.textMuted
                                            font.family: Typography.sans
                                            font.pixelSize: Typography.meta
                                        }
                                    }
                                    Item {
                                        Layout.preferredWidth: page.unitWidth + page.stateWidth
                                                               + page.sourceWidth + 3 * Metrics.spacing.s
                                        implicitHeight: 1
                                    }
                                }
                                RowLayout {
                                    objectName: "conceptRow_" + line.rowKey
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 22
                                    spacing: Metrics.spacing.s
                                    HoverHandler { id: hover }
                                    RFTooltip {
                                        visible: hover.hovered && line.rowNote !== ""
                                        text: line.rowNote
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: Notation.rich(line.rowLabel)
                                        textFormat: Notation.textFormat(line.rowLabel)
                                        color: Theme.textSecondary
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                        elide: Text.ElideRight
                                    }
                                    Cell {
                                        objectName: "conceptValue_" + line.rowKey
                                        Layout.preferredWidth: line.branched ? page.valueWidth
                                                                             : 2 * page.valueWidth + Metrics.spacing.s
                                        horizontalAlignment: Text.AlignRight
                                        text: line.branched ? line.oxValue : line.rowValue
                                        color: text === "—" ? Theme.textMuted : Theme.text
                                    }
                                    Cell {
                                        visible: line.branched
                                        Layout.preferredWidth: page.valueWidth
                                        horizontalAlignment: Text.AlignRight
                                        text: line.fuelValue
                                        color: text === "—" ? Theme.textMuted : Theme.text
                                    }
                                    Cell {
                                        Layout.preferredWidth: page.unitWidth
                                        text: line.rowUnit
                                        color: Theme.textMuted
                                    }
                                    Text {
                                        objectName: "conceptState_" + line.rowKey
                                        Layout.preferredWidth: page.stateWidth
                                        text: !line.branched ? line.rowState
                                              : line.oxState === line.fuelState ? line.oxState
                                              : line.oxState + " · " + line.fuelState
                                        color: line.known ? Theme.textSecondary : Theme.warning
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                        elide: Text.ElideRight
                                    }
                                    Cell {
                                        Layout.preferredWidth: page.sourceWidth
                                        text: line.rowSource
                                        color: Theme.textMuted
                                    }
                                }
                                Note {
                                    Layout.leftMargin: Metrics.spacing.m
                                    Layout.bottomMargin: 2
                                    text: line.rowReason
                                }
                            }
                        }

                        Note {
                            objectName: "conceptUnderSizing"
                            Layout.topMargin: Metrics.spacing.s
                            visible: EngineConcept.correctedShown
                            color: Theme.textSecondary
                            text: EngineConcept.underSizingNote
                        }

                        // ---- the database context: collapsed, context only ----
                        RFButton {
                            objectName: "conceptContextToggle"
                            Layout.topMargin: Metrics.spacing.m
                            text: (EngineConcept.contextOpen ? "▾ " : "▸ ") + "Context, not a check"
                            variant: "quiet"
                            onClicked: EngineConcept.setContextOpen(!EngineConcept.contextOpen)
                        }
                        Note {
                            visible: EngineConcept.contextOpen
                            text: "Reference engines whose record states the same propellant pair "
                                  + "and the same cycle. Their values are shown as printed; no "
                                  + "difference or ratio is formed, and the concept takes nothing "
                                  + "from them."
                        }
                        Note { objectName: "conceptContextNote"; text: EngineConcept.contextNote }
                        Repeater {
                            model: EngineConcept.contextOpen ? EngineConcept.contextModel : null
                            delegate: ColumnLayout {
                                required property string configurationId
                                required property string label
                                required property string valuesText
                                objectName: "conceptContext_" + configurationId
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    text: label + "  ·  " + configurationId
                                    color: Theme.text
                                    font.family: Typography.sans
                                    font.pixelSize: Typography.meta
                                    font.weight: Font.DemiBold
                                }
                                Note { text: valuesText }
                            }
                        }
                        Note { objectName: "conceptCoverage"; text: EngineConcept.contextCoverage }
                    }
                }
            }
        }
    }
}
