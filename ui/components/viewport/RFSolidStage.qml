import QtQuick
import QtQuick3D
import RocketForge.Viewport3D 1.0
import "../../theme"

/*
 * RFSolidStage - one object made of solid parts: orbit, pan, zoom, section, explode, pick, read.
 *
 * It draws only. `shapes` gives every mesh by key, `partModel` lists the parts, `pinModel` the
 * labels that stay on the object. A page adds its own 3D things as children and its own readings
 * through `reader`. The camera is the only arithmetic here.
 */
Item {
    id: root

    default property alias extras: extra.data     // 3D nodes of the page
    property alias overlay: flat.data             // its flat items, over the picture
    property var shapes
    property var partModel
    property var pinModel
    property string partPrefix: "part:"
    property bool partsShown: true
    property bool cut: false                      // the front half away
    property bool clear: false                    // see-through shells, for what flows inside
    property real explode: 0
    property bool settled: false                  // a captured picture: no easing
    property string selected: ""                  // a part's key
    property bool picking: true
    property var hiddenParts: ({})
    property string pinView: ""
    property var reader: null                     // (x, y, hit) -> words, or undefined for the part's own
    property bool ready: false                    // the first picture has been drawn
    property bool marksMoving: false
    property alias phase: clock.phase
    property real nearest: 110

    signal partPicked(string key)
    signal pointerLeft()
    signal reset()

    // ---- camera -------------------------------------------------------------
    property real yaw: -32
    property real pitch: -14
    property real distance: 2600
    property vector3d target: Qt.vector3d(0, 280, 0)
    property bool turning: false
    property bool lying: false                    // the axis across the picture, its top end to the left
    property real roll: lying ? -90 : 0
    property real apart: 1                        // how much longer the object is, taken apart
    property real apartShift: 0

    function aim(yawTo, pitchTo, low, high, wide) {
        yaw = yawTo; pitch = pitchTo
        target = Qt.vector3d(0, (low + high) / 2, 0)
        // the field of view is 24 degrees: half its tangent is 0.2126
        var shape = Math.max(0.4, root.width / Math.max(1, root.height))
        var tall = lying ? Math.max(wide, (high - low) / shape) : Math.max(high - low, wide / shape)
        distance = 1.12 * tall / (2 * 0.2126)
    }

    readonly property bool eased: !settled && !turning
    Behavior on yaw { enabled: root.eased; NumberAnimation { duration: Motion.camera; easing.type: Motion.emphasized } }
    Behavior on pitch { enabled: root.eased; NumberAnimation { duration: Motion.camera; easing.type: Motion.emphasized } }
    Behavior on roll { enabled: root.eased; NumberAnimation { duration: Motion.camera; easing.type: Motion.emphasized } }
    Behavior on distance { enabled: root.eased; NumberAnimation { duration: Motion.camera; easing.type: Motion.standard } }
    Behavior on target { enabled: root.eased; Vector3dAnimation { duration: Motion.camera; easing.type: Motion.emphasized } }

    FrameAnimation {
        id: clock
        property real phase: 0.3
        running: root.marksMoving && !root.settled && Motion.animated && root.visible
        onTriggered: phase = (phase + 0.55 * frameTime) % 1000
    }

    View3D {
        id: view
        anchors.fill: parent
        camera: eye
        environment: SceneEnvironment {
            backgroundMode: SceneEnvironment.Transparent
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.High
            lightProbe: Texture { source: "studio.hdr"; mappingMode: Texture.LightProbe }
            tonemapMode: SceneEnvironment.TonemapModeLinear
            aoEnabled: !root.clear
            aoStrength: 55
            aoDistance: 14
            aoSoftness: 30
            aoSampleRate: 4
        }

        Node {
            position: root.target.plus(Qt.vector3d(0, root.apartShift * root.explode, 0))
            eulerRotation: Qt.vector3d(root.pitch, root.yaw, 0)
            PerspectiveCamera {
                id: eye
                z: root.distance * (1 + (root.apart - 1) * root.explode)
                eulerRotation.z: root.roll
                fieldOfView: 24
                clipNear: 10
                clipFar: 20000
            }
        }
        DirectionalLight {
            eulerRotation: Qt.vector3d(-42, -48, 0)
            brightness: 0.85
            castsShadow: true
            shadowFactor: 45
            shadowMapQuality: Light.ShadowMapQualityVeryHigh
            shadowMapFar: 6000
            softShadowQuality: Light.PCF16
            pcfFactor: 3
            shadowBias: 12
        }
        RFSolidParts {
            visible: root.partsShown
            shapes: root.shapes
            partModel: root.partModel
            prefix: root.partPrefix
            cut: root.cut
            clear: root.clear
            explode: root.explode
            selected: root.selected
            hiddenParts: root.hiddenParts
        }
        Node { id: extra }
    }

    // ---- pointer -----------------------------------------------------------------
    property string reading: ""
    property point pointer

    /* Where the pointer meets the section plane. */
    function onPlane(px, py) {
        var a = view.mapTo3DScene(Qt.vector3d(px, py, 20))
        var b = view.mapTo3DScene(Qt.vector3d(px, py, 4000))
        var k = a.z / (a.z - b.z)
        return Qt.vector3d(a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k, 0)
    }
    function read(px, py) {
        pointer = Qt.point(px, py)
        var hit = view.pick(px, py)
        var words = reader ? reader(px, py, hit.objectHit ? hit : null) : undefined
        if (words === undefined) {
            var shown = hit.objectHit ? hit.objectHit.parent : null
            words = shown && shown.partName !== undefined
                  ? shown.partName + (shown.partText !== "" ? "\n" + shown.partText : "") : ""
        }
        reading = words
    }
    MouseArea {
        id: mouse
        objectName: "stageMouse"
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
        property point last
        property point first
        onPressed: e => {
            last = first = Qt.point(e.x, e.y)
            root.reading = ""
            root.turning = true
        }
        onReleased: e => {
            root.turning = false
            if (Math.abs(e.x - first.x) + Math.abs(e.y - first.y) < 4 && root.picking) {
                var hit = view.pick(e.x, e.y)
                var part = hit.objectHit ? hit.objectHit.parent : null
                root.partPicked(part && part.partKey !== undefined ? part.partKey : "")
            }
        }
        onCanceled: root.turning = false
        onPositionChanged: e => {
            if (!pressed) {
                root.read(e.x, e.y)
                return
            }
            var dx = e.x - last.x, dy = e.y - last.y
            last = Qt.point(e.x, e.y)
            if (pressedButtons & Qt.LeftButton) {
                var c = Math.cos(root.roll * Math.PI / 180), s = Math.sin(root.roll * Math.PI / 180)
                root.yaw -= 0.32 * (dx * c + dy * s)
                root.pitch = Math.max(-89, Math.min(89, root.pitch + 0.32 * (dx * s - dy * c)))
            } else {
                var k = eye.z * 2 * 0.2126 / root.height
                root.target = root.target.minus(eye.right.times(dx * k)).plus(eye.up.times(dy * k))
            }
        }
        onExited: { root.reading = ""; root.pointerLeft() }
        onWheel: e => root.distance = Math.max(root.nearest, Math.min(8000, root.distance * Math.pow(0.86, e.angleDelta.y / 120)))
        onDoubleClicked: root.reset()
    }

    // ---- labels pinned to the object ------------------------------------------------
    // They move after the camera has moved, not with the wish to move it.
    property int moved: 0
    function follow() { moved++ }
    function onScreen(x, y) {
        moved; width; height
        if (!ready)
            return Qt.vector3d(0, 0, 0)
        return view.mapFrom3DScene(Qt.vector3d(x, y, 0))
    }
    Connections {
        target: eye
        function onSceneTransformChanged() { Qt.callLater(root.follow) }
    }
    Connections {
        target: root.Window.window
        enabled: !root.ready
        property int pictures: 0
        function onFrameSwapped() {
            if (++pictures < 3)
                return
            root.ready = true
            Qt.callLater(root.follow)
        }
    }
    Repeater {
        model: root.pinModel
        RFPin {
            required property string pinView
            required property real pinX
            required property real pinY
            required property string pinText
            required property real pinDx
            required property real pinDy
            stage: root
            sceneX: pinX; sceneY: pinY; words: pinText
            dx: root.lying ? pinDy : pinDx; dy: root.lying ? -pinDx : pinDy
            visible: root.ready && root.pinView === pinView
        }
    }
    Item { id: flat; anchors.fill: parent }
    RFNote {
        objectName: "stageReading"
        visible: root.reading !== ""
        x: Math.min(root.pointer.x + 18, root.width - width - 10)
        y: Math.max(8, root.pointer.y - height - 12)
        text: root.reading
    }
    Text {
        objectName: "stagePreparing"
        visible: !root.ready
        anchors.centerIn: parent
        text: "Preparing the 3D view"
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.body
    }
}
