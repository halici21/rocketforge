import QtQuick
import QtQuick.Layouts
import RocketForge 1.0
import "../../theme"
import "../../components"
import "../../pages/engineconcept"

/*
 * The recorded engine concept in Engine Design (LIQ-12 section 7.2): the same
 * drawing as on the Engine Concept page, with selectable components.
 *
 * Read-only. Without a record it holds no drawing and names the page that makes
 * one.
 */
Item {
    id: root

    property string selectedKey: ""
    signal componentSelected(string key)
    signal conceptPageRequested()

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.spacing.l
        spacing: Metrics.spacing.m

        // Built only while the tab is on screen, from the record as it is then.
        Loader {
            objectName: "designSchematic"
            Layout.fillWidth: true
            Layout.fillHeight: true
            active: EngineConcept.hasResult && root.visible
            visible: active
            sourceComponent: CycleSchematic {
                selectable: true
                selectedKey: root.selectedKey
                onComponentSelected: key => root.componentSelected(key)
            }
        }

        Item { Layout.fillHeight: true; visible: !EngineConcept.hasResult }

        RFEmptyState {
            objectName: "designEmpty"
            visible: !EngineConcept.hasResult
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: Math.min(root.width - Metrics.spacing.l * 4, 520)
            title: "No engine concept recorded"
            body: "This tab shows the recorded concept and nothing else. Open the Engine Concept "
                  + "page in the Liquid Engine group and press Record concept."
        }
        RFButton {
            objectName: "designOpenConcept"
            visible: !EngineConcept.hasResult
            Layout.alignment: Qt.AlignHCenter
            text: "Open Engine Concept"
            variant: "primary"
            compact: true
            onClicked: root.conceptPageRequested()
        }

        Item { Layout.fillHeight: true; visible: !EngineConcept.hasResult }
    }
}
