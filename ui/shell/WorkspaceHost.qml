import QtQuick
import "../components"
import "../theme"
import "../data"

/*
 * Holds the current module page. One page is instantiated at a time, and each
 * arrival is a short rise and fade - enough to register that the workspace
 * changed, short enough not to be waited on. A page whose QML does not compile
 * gives its compile error instead of an empty workspace.
 */
Item {
    id: root

    property int currentIndex: 0

    // Bubbled from whichever page is loaded, when it has one: Home's rows and
    // the issue links on the Liquid Engine and Propulsion System pages. A
    // generic pass-through, so a new page that navigates needs no change here.
    signal workspaceRequested(int index)
    signal engineRequested()

    Loader {
        id: loader
        width: root.width
        height: root.height
        source: Qt.resolvedUrl("../pages/" + Navigation.pageSource(root.currentIndex))
        onLoaded: enter.restart()
    }

    Loader {
        anchors.centerIn: parent
        width: Math.min(root.width - Metrics.spacing.xl * 2, 720)
        active: loader.status === Loader.Error
        sourceComponent: Column {
            spacing: Metrics.spacing.m

            RFEmptyState {
                objectName: "pageFailure"
                width: parent.width
                tag: "Not loaded"
                title: "This page cannot be shown"
                body: "Its interface file has an error. The other pages are not affected."
            }

            // A Loader does not expose the reason; a Component for the same file does.
            TextEdit {
                objectName: "pageFailureReason"
                width: parent.width
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.Wrap
                horizontalAlignment: TextEdit.AlignHCenter
                text: Qt.createComponent(loader.source).errorString().trim()
                color: Theme.textSecondary
                selectionColor: Theme.accentSubtle
                selectedTextColor: Theme.text
                font.family: Typography.mono
                font.pixelSize: Typography.meta
            }
        }
    }

    Connections {
        target: loader.item
        ignoreUnknownSignals: true
        function onWorkspaceRequested(index) { root.workspaceRequested(index) }
        function onEngineRequested() { root.engineRequested() }
    }

    ParallelAnimation {
        id: enter

        NumberAnimation {
            target: loader
            property: "opacity"
            from: 0
            to: 1
            duration: Motion.base
            easing.type: Motion.standard
        }
        NumberAnimation {
            target: loader
            property: "y"
            from: Motion.spatial ? 6 : 0
            to: 0
            duration: Motion.slow
            easing.type: Motion.standard
        }
    }
}
