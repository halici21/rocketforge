import QtQuick
import QtQuick.Layouts
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * The recorded cooling channel along the wall (LIQ-15): temperatures, heat flux
 * and coolant pressure over the distance from the throat. Every point comes
 * from the record, through the EngineConcept controller; nothing is computed
 * here. With more than one pass, the first one is dashed.
 */
ColumnLayout {
    id: root

    spacing: Metrics.spacing.s

    readonly property var quantities: [
        { key: "gas_wall", name: "Wall, gas side", color: Theme.series[5] },
        { key: "coolant_wall", name: "Wall, coolant side", color: Theme.series[3] },
        { key: "coolant_temperature", name: "Coolant", color: Theme.series[0] }]

    function curves(key, color, name) {
        var passes = EngineConcept.channelSeries[key] || []
        return passes.map(function (pass) {
            return { points: pass.points, color: color, label: name,
                     dashed: passes.length > 1 && pass.passage === 1 }
        })
    }

    function temperatures() {
        var out = []
        for (var i = 0; i < quantities.length; ++i)
            out = out.concat(curves(quantities[i].key, quantities[i].color, quantities[i].name))
        return out
    }

    /* The top of an axis: room for the guide's label above the highest curve. */
    function headroom(shown, least) {
        var top = isNaN(least) ? 0 : least
        for (var i = 0; i < shown.length; ++i)
            for (var j = 0; j < shown[i].points.length; ++j)
                top = Math.max(top, shown[i].points[j].y)
        return 1.12 * top
    }

    readonly property var throatLine: [{ value: 0, axis: "x", label: "throat" }]

    component Caption: Text {
        Layout.fillWidth: true
        color: Theme.textSecondary
        font.family: Typography.sans
        font.pixelSize: Typography.meta
        wrapMode: Text.WordWrap
    }

    Caption {
        objectName: "channelCaption"
        text: EngineConcept.channelCaption
    }

    Flow {
        Layout.fillWidth: true
        spacing: Metrics.spacing.m
        Text {
            text: "From top to bottom:"
            color: Theme.textSecondary
            font.family: Typography.sans
            font.pixelSize: Typography.meta
        }
        Repeater {
            model: root.quantities
            delegate: Row {
                required property var modelData
                spacing: Metrics.spacing.xs
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 18; height: 3; radius: 1
                    color: parent.modelData.color
                }
                Text {
                    text: parent.modelData.name
                    color: Theme.textSecondary
                    font.family: Typography.sans
                    font.pixelSize: Typography.meta
                }
            }
        }
    }

    RFLineChart {
        objectName: "channelTemperatures"
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredHeight: 3
        Layout.minimumHeight: 170
        logScale: false
        fillUnder: false
        yMin: 0
        yMax: root.headroom(series, EngineConcept.channelWallLimit)
        xLabel: "Distance from the throat  x  [mm]"
        yLabel: "Temperature [K]"
        series: root.temperatures()
        guides: isNaN(EngineConcept.channelWallLimit) ? root.throatLine
                : root.throatLine.concat([{ value: EngineConcept.channelWallLimit, axis: "y",
                                            label: "stated wall limit" }])
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredHeight: 2
        Layout.minimumHeight: 150
        spacing: Metrics.spacing.s
        RFLineChart {
            objectName: "channelFlux"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            logScale: false
            yMin: 0
            yMax: root.headroom(series, NaN)
            xLabel: "x  [mm]"
            yLabel: "Heat flux [MW/m²]"
            series: root.curves("heat_flux", Theme.series[5], "Heat flux")
            guides: root.throatLine
        }
        RFLineChart {
            objectName: "channelPressure"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            logScale: false
            fillUnder: false
            xLabel: "x  [mm]"
            yLabel: "Coolant pressure [bar]"
            series: root.curves("pressure", Theme.series[0], "Pressure")
            guides: root.throatLine
        }
    }
}
