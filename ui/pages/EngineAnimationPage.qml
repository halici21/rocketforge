import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RocketForge 1.0
import "../theme"
import "../components"
import "engineanimation"
import "engineconcept"

/*
 * Engine Animation - the engine concept explained by moving drawings
 * (docs/engineering/design/ENGINE_CONCEPT_ANIMATION.md).
 *
 * Two sources: the recorded concept with its ledger values, and all cycles,
 * which is a lesson without a record and without a number. Nothing here solves
 * or records, and a drawing exists only while the page shows it.
 */
Item {
    id: page

    signal workspaceRequested(int index)

    readonly property bool lesson: EngineAnimation.lessonShown
    readonly property bool empty: !lesson && !EngineConcept.hasResult
    readonly property var tour: lesson ? EngineAnimation.lessonTour : EngineAnimation.recordTour

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.pagePadding
        spacing: Metrics.spacing.m

        RFPageHeader {
            Layout.fillWidth: true
            title: "Engine Animation"
            subtitle: "The cycle and the parts of the engine concept, step by step"
            trailing: Component {
                RFSegmentedControl {
                    objectName: "animationSource"
                    implicitWidth: 300
                    model: ["Recorded concept", "All cycles"]
                    currentIndex: page.lesson ? 1 : 0
                    onSelected: index => EngineAnimation.showLesson(index === 1)
                    Accessible.role: Accessible.PageTabList
                    Accessible.name: "What the page explains"
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Metrics.spacing.m

            RFPanel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentSpacing: Metrics.spacing.s

                LessonChoices {
                    visible: page.lesson
                    Layout.fillWidth: true
                }

                Loader {
                    id: scene
                    objectName: "animationScene"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    active: !page.empty
                    visible: active
                    sourceComponent: page.lesson ? lessonCycle : recordedCycle
                }
                Component {
                    id: recordedCycle
                    CycleSchematic { controls: false }
                }
                Component {
                    id: lessonCycle
                    CycleSchematic {
                        controls: false
                        source: EngineAnimation.lesson
                        tour: EngineAnimation.lessonTour
                        footer: Component { CycleComparison {} }
                    }
                }

                Item { Layout.fillHeight: true; visible: page.empty }
                RFEmptyState {
                    objectName: "animationEmpty"
                    visible: page.empty
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: 520
                    title: "No engine concept recorded"
                    body: "Open the Engine Concept page and press Record concept, or look at All cycles, which needs no record."
                }
                Item { Layout.fillHeight: true; visible: page.empty }

                RFDivider { visible: !page.empty; Layout.fillWidth: true }
                MotionBar {
                    visible: !page.empty
                    Layout.fillWidth: true
                    tour: page.tour
                    playing: scene.item ? scene.item.playing : false
                }
                RowLayout {
                    visible: !page.empty
                    Layout.fillWidth: true
                    Text {
                        objectName: "animationHonesty"
                        Layout.fillWidth: true
                        text: EngineAnimation.motionLabel
                        wrapMode: Text.WordWrap
                        color: Theme.textSecondary
                        font.family: Typography.sans
                        font.pixelSize: Typography.meta
                    }
                    RFToolButton {
                        objectName: "animationCompare"
                        visible: page.lesson
                        text: "Compare the cycles"
                        onClicked: scene.item.showFooter()
                    }
                }
            }

            RFPanel {
                visible: !page.empty
                Layout.preferredWidth: Metrics.railWidth
                Layout.fillHeight: true
                TourPanel {
                    objectName: "tourPanel"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    tour: page.tour
                    emptyValues: page.lesson ? "This lesson has no values. Record a concept to see them." : ""
                }
            }
        }
    }
}
