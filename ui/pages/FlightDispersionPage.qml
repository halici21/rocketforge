import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../theme"
import "../components"
import "../data"

/*
 * Flight Dispersion - the nominal flight of Flight Simulation flown many
 * times with stated inputs drawn from normal distributions (AER-6c): how far
 * the apogee, its position and the peak loads spread, and how well the run
 * count pins the mean.
 *
 * The page computes nothing: Run starts the controller's timer, which flies
 * one flight per event-loop turn; the charts fill in as the runs land and
 * Cancel keeps what has landed. Every number, bin and ellipse point is
 * published by the controller.
 */
Item {
    id: page

    signal workspaceRequested(int index)
    property int section: 0

    component Note: Text {
        Layout.fillWidth: true
        visible: text !== ""
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }

    component Input: RFNumberField {
        required property string key
        objectName: "disp_" + key
        Layout.fillWidth: false
        Layout.preferredWidth: 104
        text: FlightDispersion.inputValues[key] || ""
        onEdited: FlightDispersion.setInput(key, text)
    }

    component Chart: RFPanel {
        id: chartPanel
        property alias series: chart.series
        property alias points: chart.referencePoints
        property alias markers: chart.markers
        property alias yLabel: chart.yLabel
        property alias xLabel: chart.xLabel
        property alias guides: chart.guides
        property alias chartName: chart.objectName
        property alias pointsAlone: chart.pointsAlone
        property alias fillUnder: chart.fillUnder
        property alias minLineWidth: chart.minLineWidth
        property alias pointColor: chart.pointColor
        property string note: ""
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredWidth: 100
        Layout.preferredHeight: 100
        Layout.minimumHeight: 220
        RFLineChart {
            id: chart
            Layout.fillWidth: true
            Layout.fillHeight: true
            logScale: false
        }
        Note { text: chartPanel.note }
    }

    function tinted(list, color) {
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push({ points: list[i].points, label: list[i].label, dashed: list[i].dashed,
                       color: color, width: list[i].width })
        return out
    }
    function faint(list) {
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push({ points: list[i].points, label: "", dashed: false, color: Theme.textMuted, width: 0.8 })
        return out
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.l

        RFPageHeader {
            Layout.fillWidth: true
            title: "Flight Dispersion"
            subtitle: "The nominal flight flown again with stated input spreads: how sure the apogee is, not what it is"
            trailing: Component {
                Row {
                    spacing: Metrics.spacing.s
                    RFStatusChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: (FlightDispersion.sixDof ? "6-DOF" : "3-DOF pitch plane") + " · Monte Carlo · seeded"
                        showDot: false
                    }
                    RFStatusChip {
                        objectName: "dispStatus"
                        anchors.verticalCenter: parent.verticalCenter
                        text: FlightDispersion.statusLabel
                        tone: FlightDispersion.statusTone
                    }
                }
            }
        }

        RFEmptyState {
            Layout.fillWidth: true
            Layout.fillHeight: !FlightDispersion.hasResult
            visible: !FlightDispersion.hasNominal && !FlightDispersion.hasResult
            tag: "AER-6c"
            title: "No nominal flight yet"
            body: FlightDispersion.upstreamMessage
        }
        RFButton {
            visible: !FlightDispersion.hasNominal && !FlightDispersion.hasResult
            text: "Open Flight Simulation"
            onClicked: page.workspaceRequested(Navigation.indexOfKey("flightsimulation"))
        }

        // ---- the run ------------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            visible: FlightDispersion.hasNominal || FlightDispersion.hasResult
            spacing: Metrics.spacing.m
            Input { key: "runs"; label: "Runs  n"; unit: ""; step: 10; decimals: 0 }
            Input { key: "seed"; label: "Seed"; unit: ""; step: 1; decimals: 0 }
            Input { key: "min_rail_speed"; label: "Least rail exit speed"; unit: "m/s"; step: 1; decimals: 1 }
            RFToggle {
                objectName: "dispGusts"
                Layout.alignment: Qt.AlignBottom
                text: "New gusts each run"
                checked: FlightDispersion.gusts
                onToggled: FlightDispersion.setGusts(checked)
            }
            Item { Layout.fillWidth: true }
            ColumnLayout {
                Layout.alignment: Qt.AlignBottom
                spacing: 2
                Text {
                    objectName: "dispProgressText"
                    text: FlightDispersion.busy
                          ? FlightDispersion.runsDone + " of " + FlightDispersion.runsPlanned + " flown"
                          : "about " + Math.ceil(FlightDispersion.estimatedSeconds) + " s for these runs"
                    color: Theme.textMuted
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                }
                Rectangle {
                    objectName: "dispProgress"
                    Layout.preferredWidth: 180
                    height: 4
                    radius: 2
                    color: Theme.surfaceSunken
                    Rectangle {
                        width: parent.width * FlightDispersion.progressFraction
                        height: parent.height
                        radius: 2
                        color: Theme.accent
                    }
                }
            }
            RFButton {
                objectName: "dispRun"
                Layout.alignment: Qt.AlignBottom
                text: FlightDispersion.busy ? "Cancel" : "Run"
                variant: FlightDispersion.busy ? "default" : "primary"
                enabled: FlightDispersion.busy || FlightDispersion.canRun
                onClicked: FlightDispersion.busy ? FlightDispersion.cancel() : FlightDispersion.run()
            }
        }

        // ---- the spreads ----------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            visible: FlightDispersion.hasNominal || FlightDispersion.hasResult
            spacing: Metrics.spacing.m
            Input { key: "thrust_pct"; label: "Thrust  σ"; unit: "%"; step: 0.5; decimals: 2 }
            Input { key: "drag_pct"; label: "C_D0  σ"; unit: "%"; step: 1; decimals: 2 }
            Input { key: "dry_mass_pct"; label: "Dry mass  σ"; unit: "%"; step: 0.5; decimals: 2 }
            Input { key: "dry_cg_mm"; label: "Dry CG  σ"; unit: "mm"; step: 1; decimals: 1 }
            Input { key: "elevation_deg"; label: "Elevation  σ"; unit: "°"; step: 0.1; decimals: 2 }
            Input { key: "azimuth_deg"; label: "Azimuth  σ"; unit: "°"; step: 0.5; decimals: 2; visible: FlightDispersion.sixDof }
            Input { key: "wind_speed"; label: "Wind  σ"; unit: "m/s"; step: 0.5; decimals: 2 }
            Input { key: "wind_direction_deg"; label: "Wind from  σ"; unit: "°"; step: 5; decimals: 1; visible: FlightDispersion.sixDof }
            RFButton {
                objectName: "dispIllustrative"
                Layout.alignment: Qt.AlignBottom
                text: "Illustrative set"
                onClicked: FlightDispersion.useIllustrative()
            }
            RFButton {
                Layout.alignment: Qt.AlignBottom
                text: "Clear"
                onClicked: FlightDispersion.clearSpreads()
            }
            Item { Layout.fillWidth: true }
        }
        Note {
            visible: FlightDispersion.hasNominal || FlightDispersion.hasResult
            text: FlightDispersion.message !== "" ? FlightDispersion.message
                  : FlightDispersion.inputHint !== "" ? FlightDispersion.inputHint
                  : "One standard deviation per input; each run draws every input from a normal distribution "
                    + "around the nominal value. The illustrative set shows the method and is not sourced: state "
                    + "the motor's certification spread or your build tolerance instead."
        }

        // ---- views ------------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: FlightDispersion.hasResult
            spacing: Metrics.spacing.l

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: Math.max(height, 480)
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: RFScrollBar {}

                GridLayout {
                    width: parent.width
                    height: Math.max(parent.height, 480)
                    columns: 2
                    rowSpacing: Metrics.spacing.l
                    columnSpacing: Metrics.spacing.l

                    Chart {
                        title: "Apogee, runs per bin"
                        chartName: "dispHistogram"
                        xLabel: "Apogee above the site  [m]"
                        yLabel: "runs"
                        series: page.tinted(FlightDispersion.histogramSeries, Theme.accent)
                        guides: FlightDispersion.histogramGuides
                        note: FlightDispersion.coarse ? "Fewer than 20 runs: the 5 % and 95 % lines rest on the extreme one or two runs." : ""
                    }
                    Chart {
                        title: FlightDispersion.sixDof ? "Apogee positions and the 95 % ellipse" : "Apogee against its downrange"
                        chartName: "dispScatter"
                        xLabel: "Downrange at apogee  [m]"
                        yLabel: FlightDispersion.sixDof ? "Crossrange  [m]" : "Apogee  [m]"
                        series: page.tinted(FlightDispersion.scatterSeries, Theme.textSecondary)
                        points: FlightDispersion.scatterPoints
                        pointsAlone: true
                        pointColor: Theme.accent
                        markers: FlightDispersion.scatterMarkers
                    }
                    Chart {
                        title: FlightDispersion.sixDof ? "Paths seen from above (first 60 runs)" : "Paths in the launch plane (first 60 runs)"
                        chartName: "dispPaths"
                        xLabel: "Downrange  [m]"
                        yLabel: FlightDispersion.sixDof ? "Crossrange  [m]" : "Altitude  [m]"
                        series: page.faint(FlightDispersion.pathSeries)
                        fillUnder: false
                        minLineWidth: 0.8
                    }
                    Chart {
                        title: "How the mean apogee settles"
                        chartName: "dispConvergence"
                        xLabel: "Runs that reached apogee"
                        yLabel: "Mean apogee  [m]"
                        series: page.tinted(FlightDispersion.convergenceSeries, Theme.success)
                        note: "The band is ± 2 standard errors of the mean: it narrows as 1/√n."
                    }
                }
            }

            // ---- teaching layer -----------------------------------------
            RFPanel {
                Layout.preferredWidth: 460
                Layout.fillHeight: true
                title: "Teaching layer"

                RFSegmentedControl {
                    Layout.fillWidth: true
                    model: ["Results", "Equations", "Assumptions"]
                    currentIndex: page.section
                    onSelected: function (index) { page.section = index }
                }
                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: page.section

                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: res.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: res
                            width: parent.width - Metrics.spacing.m
                            spacing: Metrics.spacing.s
                            RFSectionLabel { text: "Spread over the runs that reached apogee" }
                            Repeater {
                                model: FlightDispersion.spreadModel
                                delegate: ColumnLayout {
                                    id: srow
                                    required property string key
                                    required property string label
                                    required property string unit
                                    required property string nominal
                                    required property string mean
                                    required property string deviation
                                    required property string standardError
                                    required property string p05
                                    required property string p50
                                    required property string p95
                                    required property string minimum
                                    required property string maximum
                                    objectName: "dispSpread_" + key
                                    Layout.fillWidth: true
                                    spacing: 0
                                    Text {
                                        Layout.fillWidth: true
                                        text: srow.label + (srow.unit !== "" ? "  [" + srow.unit + "]" : "")
                                              + "   nominal " + srow.nominal
                                        color: Theme.textSecondary
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                    }
                                    Text {
                                        objectName: "dispSpreadValues_" + srow.key
                                        Layout.fillWidth: true
                                        text: "mean " + srow.mean + " ± " + srow.standardError + " · s " + srow.deviation
                                              + " · 5/50/95 % " + srow.p05 + " / " + srow.p50 + " / " + srow.p95
                                        color: Theme.text
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.meta
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }
                            RFSectionLabel { Layout.topMargin: Metrics.spacing.m; text: "Counts" }
                            Repeater {
                                model: FlightDispersion.fractionModel
                                delegate: RowLayout {
                                    id: frow
                                    required property string key
                                    required property string label
                                    required property string rowValue
                                    required property string unit
                                    required property string note
                                    objectName: "dispFraction_" + key
                                    Layout.fillWidth: true
                                    Text {
                                        Layout.fillWidth: true
                                        text: frow.label
                                        color: Theme.textSecondary
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        text: frow.rowValue + "   " + frow.unit
                                        color: Theme.text
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.meta
                                    }
                                }
                            }
                        }
                    }

                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: eqs.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: eqs
                            width: parent.width - Metrics.spacing.m
                            spacing: Metrics.spacing.s
                            Repeater {
                                model: FlightDispersion.equationModel
                                delegate: ColumnLayout {
                                    id: eq
                                    required property string title
                                    required property string equation
                                    required property string source
                                    required property string substituted
                                    Layout.fillWidth: true
                                    spacing: Metrics.spacing.xs
                                    RFSectionLabel { text: eq.title }
                                    RFEquationBlock {
                                        Layout.fillWidth: true
                                        equation: eq.equation
                                        caption: eq.source
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: Notation.rich(eq.substituted)
                                        textFormat: Notation.textFormat(eq.substituted)
                                        color: Theme.textSecondary
                                        font.family: Typography.mono
                                        font.pixelSize: Typography.meta
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }
                        }
                    }

                    Flickable {
                        clip: true
                        contentWidth: width
                        contentHeight: asm.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: RFScrollBar {}
                        ColumnLayout {
                            id: asm
                            width: parent.width - Metrics.spacing.m
                            spacing: Metrics.spacing.s
                            RFSectionLabel { text: "What the dispersion assumes" }
                            Repeater {
                                model: FlightDispersion.assumptionModel
                                delegate: ColumnLayout {
                                    id: arow
                                    required property string text
                                    required property string consequence
                                    Layout.fillWidth: true
                                    spacing: 0
                                    Text {
                                        Layout.fillWidth: true
                                        text: "· " + arow.text
                                        color: Theme.text
                                        font.family: Typography.sans
                                        font.pixelSize: Typography.meta
                                        wrapMode: Text.WordWrap
                                    }
                                    Note { Layout.leftMargin: Metrics.spacing.m; text: arow.consequence }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
