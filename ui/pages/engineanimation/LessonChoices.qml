import QtQuick
import RocketForge 1.0
import "../../theme"
import "../../components"

/*
 * The choices of a lesson: the cycle, the cooled branch and, for staged
 * combustion, the side the preburner is rich in.
 */
Flow {
    id: root

    readonly property var lesson: EngineAnimation.lesson
    readonly property var cycles: ["pressure_fed", "gas_generator", "expander",
                                   "staged_combustion", "full_flow_staged_combustion"]
    readonly property var coolants: ["", "fuel", "oxidiser"]
    readonly property bool expander: lesson.cycle === "expander"

    spacing: Metrics.spacing.m

    component Choice: Row {
        property alias label: label.text
        property alias model: control.model
        property alias currentIndex: control.currentIndex
        property alias disabledIndices: control.disabledIndices
        property alias disabledNote: control.disabledNote
        property alias name: control.objectName
        property real controlWidth: 240
        signal chosen(int index)
        spacing: Metrics.spacing.s
        Text {
            id: label
            anchors.verticalCenter: parent.verticalCenter
            color: Theme.textSecondary
            font.family: Typography.sans
            font.pixelSize: Typography.meta
        }
        RFSegmentedControl {
            id: control
            width: parent.controlWidth
            onSelected: index => parent.chosen(index)
            Accessible.role: Accessible.PageTabList
            Accessible.name: label.text
        }
    }

    Choice {
        label: "Cycle"
        name: "lessonCycle"
        controlWidth: 520
        model: ["Pressure-fed", "Gas generator", "Expander", "Staged", "Full-flow"]
        currentIndex: root.cycles.indexOf(root.lesson.cycle)
        onChosen: index => EngineAnimation.setLesson(root.cycles[index], root.lesson.coolant, root.lesson.drive)
    }
    Choice {
        label: "Cooling jacket"
        name: "lessonCoolant"
        controlWidth: 222
        model: ["None", "Fuel", "Oxidiser"]
        currentIndex: root.coolants.indexOf(root.lesson.coolant)
        disabledIndices: root.expander ? [0] : []
        disabledNote: "An expander has no drive gas without a coolant."
        onChosen: index => EngineAnimation.setLesson(root.lesson.cycle, root.coolants[index], root.lesson.drive)
    }
    Choice {
        visible: root.lesson.cycle === "staged_combustion"
        label: "Preburner"
        name: "lessonDrive"
        controlWidth: 210
        model: ["Fuel-rich", "Oxidiser-rich"]
        currentIndex: root.lesson.drive === "oxidiser" ? 1 : 0
        onChosen: index => EngineAnimation.setLesson(root.lesson.cycle, root.lesson.coolant, index === 1 ? "oxidiser" : "fuel")
    }
}
