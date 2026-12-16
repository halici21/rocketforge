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
 * which is a lesson without a record and without a number. Seven views of each:
 * the cycle, and a scene for every part that a model stands behind. Nothing here
 * solves or records, and a drawing exists only while the page shows it.
 */
Item {
    id: page

    signal workspaceRequested(int index)

    readonly property bool lesson: EngineAnimation.lessonShown
    readonly property bool empty: !lesson && !EngineConcept.hasResult
    readonly property bool parts: EngineAnimation.view > 0
    // The balance concerns the cycle, the turbopump and the drive gas (views 0 to 2).
    readonly property bool balance: !lesson && EngineAnimation.view <= 2
    readonly property bool previewable: balance && EngineAnimation.preview.why === "" && !EngineAnimation.preview.running
    readonly property bool previewing: balance && EngineAnimation.preview.running
    readonly property bool drawn: !empty && !(parts && EngineAnimation.scene.missing !== "")
    readonly property var tour: parts ? EngineAnimation.sceneTour
                                : lesson ? EngineAnimation.lessonTour : EngineAnimation.recordTour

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

                RFSegmentedControl {
                    objectName: "animationView"
                    visible: !page.empty
                    Layout.fillWidth: true
                    model: EngineAnimation.views
                    currentIndex: EngineAnimation.view
                    onSelected: index => EngineAnimation.showView(index)
                    Accessible.role: Accessible.PageTabList
                    Accessible.name: "Cycle or part of the engine"
                }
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
                    sourceComponent: page.parts ? partScene : page.lesson ? lessonCycle : recordedCycle
                }
                Component {
                    id: recordedCycle
                    CycleSchematic { controls: false }
                }
                Component {
                    id: partScene
                    SceneView { stale: !page.lesson && EngineConcept.resultStale }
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

                RFDivider { visible: page.drawn; Layout.fillWidth: true }
                MotionBar {
                    visible: page.drawn
                    Layout.fillWidth: true
                    tour: page.tour
                    stepping: !page.previewing        // the panel of their words is away
                    picking: stepping
                    playing: scene.item ? scene.item.playing : false
                }
                RowLayout {
                    visible: page.drawn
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
                    Text {
                        objectName: "animationLetters"
                        visible: page.parts && !page.lesson
                        text: "C computed · S stated · U unresolved · N not applicable"
                        color: Theme.textSecondary
                        font.family: Typography.sans
                        font.pixelSize: Typography.meta
                    }
                    RFToolButton {
                        objectName: "animationPreview"
                        visible: page.previewable
                        text: "Start preview"
                        tooltip: "What if: other efficiencies or another turbine pressure ratio, on the recorded balance"
                        onClicked: EngineAnimation.preview.start()
                    }
                    RFToolButton {
                        objectName: "animationCompare"
                        visible: page.lesson && !page.parts
                        text: "Compare the cycles"
                        onClicked: scene.item.showFooter()
                    }
                }
            }

            RFPanel {
                visible: !page.empty
                Layout.preferredWidth: Metrics.railWidth
                Layout.fillHeight: true
                PreviewPanel {
                    objectName: "previewPanel"
                    visible: page.previewing
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                }
                TourPanel {
                    objectName: "tourPanel"
                    visible: !page.previewing
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    tour: page.tour
                    emptyValues: page.lesson ? "This lesson has no values. Record a concept to see them." : ""
                }
            }
        }
    }
}
