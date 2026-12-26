import QtQuick
import QtQuick3D
import RocketForge 1.0
import RocketForge.Viewport3D 1.0
import "../../theme"
import "../../components"

/*
 * The engine in three dimensions: orbit, pan, zoom, section, explode, pick and read.
 *
 * It draws only. Every shape comes from EngineHardware.shapes and every word under the pointer
 * from EngineHardware, which read the recorded concept (HW1_ENGINE_HARDWARE.md). The camera is
 * the only arithmetic here.
 */
Item {
    id: root

    property string mode: "engine"                // engine | cooling | gas
    property bool section: true
    property real explode: 0
    property string quantity: "speed"
    property bool playing: true
    property bool settled: false                  // a captured picture: no easing
    property string selected: ""                  // a part's key
    property var hiddenParts: ({})
    property real channelMark: -1                 // mm from the injector, while the pointer reads the channel

    readonly property bool cut: mode === "gas" || (mode === "engine" && section)
    readonly property bool clear: mode === "cooling"
    readonly property var at: EngineHardware.places
    property bool ready: false                    // the first picture has been drawn

    signal partPicked(string key)

    // ---- camera -------------------------------------------------------------
    property real yaw: -32
    property real pitch: -14
    property real distance: 2600
    property vector3d target: Qt.vector3d(0, 280, 0)
    property bool turning: false

    function aim(yawTo, pitchTo, low, high, wide) {
        yaw = yawTo; pitch = pitchTo
        target = Qt.vector3d(0, (low + high) / 2, 0)
        // the field of view is 24 degrees: half its tangent is 0.2126
        var tall = Math.max(high - low, wide / Math.max(0.4, root.width / Math.max(1, root.height)))
        distance = 1.12 * tall / (2 * 0.2126)
    }
    function look(name) {
        if (at.top === undefined)
            return
        reading = ""
        channelMark = -1
        if (name === "throat")
            aim(-14, -8, -1.6 * at.throat, 1.9 * at.throat, 4 * at.throat)
        else if (name === "injector")
            aim(-24, -16, at.face - 1.0 * at.rim, at.top, 2.4 * at.rim)
        else if (mode === "gas")
            aim(-16, -7, at.bottom - 9 * at.throat, at.top, 2 * at.wide)
        else
            aim(-32, -14, at.bottom, at.top, 2 * at.wide)
    }
    onModeChanged: { explode = 0; reading = ""; channelMark = -1; look("") }
    onAtChanged: look("")
    onWidthChanged: if (!ready) look("")
    onHeightChanged: if (!ready) look("")

    // Taken apart, the engine is longer and its middle moves.
    readonly property real apart: at.top === undefined ? 1 : (at.apartHigh - at.apartLow) / (at.top - at.bottom)
    readonly property real apartShift: at.top === undefined ? 0 : (at.apartHigh + at.apartLow - at.top - at.bottom) / 2

    readonly property bool eased: !settled && !turning
    Behavior on yaw { enabled: root.eased; NumberAnimation { duration: Motion.camera; easing.type: Motion.emphasized } }
    Behavior on pitch { enabled: root.eased; NumberAnimation { duration: Motion.camera; easing.type: Motion.emphasized } }
    Behavior on distance { enabled: root.eased; NumberAnimation { duration: Motion.camera; easing.type: Motion.standard } }
    Behavior on target { enabled: root.eased; Vector3dAnimation { duration: Motion.camera; easing.type: Motion.emphasized } }

    FrameAnimation {
        id: clock
        property real phase: 0.3
        running: root.playing && !root.settled && Motion.animated && root.visible && root.mode !== "engine"
        onTriggered: phase = (phase + 0.55 * frameTime) % 1000
    }

    // ---- looks ---------------------------------------------------------------
    // The metals themselves, the same in both themes.
    readonly property var metals: ({
        steel: { tone: "#b4b1ab", rough: 0.38 }, copper: { tone: "#d08a62", rough: 0.32 },
        brass: { tone: "#d9c48c", rough: 0.28 }, bolt: { tone: "#585b61", rough: 0.42 },
        seal: { tone: "#17181a", rough: 0.70 }, oxidiser: { tone: "#3f78c9", rough: 0.30 },
        fuel: { tone: "#d9772b", rough: 0.30 }
    })

    component Marks: CustomMaterial {
        property real phase: clock.phase
        property real period: 1
        shadingMode: CustomMaterial.Unshaded
        cullMode: Material.NoCulling
        depthDrawMode: Material.NeverDepthDraw
        sourceBlend: CustomMaterial.One
        destinationBlend: CustomMaterial.OneMinusSrcAlpha
        vertexShader: "dash.vert"
        fragmentShader: "dash.frag"
    }
    component Shape: RFSolidGeometry { source: EngineHardware.shapes }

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

        // ---- the parts ----------------------------------------------------------
        Repeater3D {
            model: EngineHardware.parts
            Node {
                id: part
                required property string partKey
                required property string partName
                required property real partLift
                required property string partTone
                required property string partText
                readonly property var metal: root.metals[partTone] || root.metals.steel
                readonly property bool picked: root.selected === partKey
                objectName: "hardwarePart_" + partKey
                y: partLift * root.explode
                visible: root.hiddenParts[partKey] !== true

                PrincipledMaterial {
                    id: skin
                    baseColor: part.picked ? Qt.tint(part.metal.tone, Qt.alpha(Theme.accent, 0.6)) : part.metal.tone
                    metalness: part.partTone === "seal" ? 0 : 1
                    roughness: part.metal.rough
                    vertexColorsEnabled: false
                    cullMode: Material.NoCulling
                }
                PrincipledMaterial {
                    id: edge
                    baseColor: root.clear && Theme.isDark ? "#aab4c0" : "#20242a"
                    opacity: root.clear ? 0.26 : 0.55
                    vertexColorsEnabled: false
                    lighting: PrincipledMaterial.NoLighting
                }
                // Whole and halved are two models: Qt 6.12 stops drawing a Model whose geometry changes.
                Model {
                    objectName: part.partKey
                    pickable: visible
                    visible: !root.clear && !root.cut
                    geometry: Shape { part: "part:" + part.partKey + ":whole" }
                    materials: [skin]
                }
                Model {
                    objectName: part.partKey
                    pickable: visible
                    visible: root.cut
                    geometry: Shape { part: "part:" + part.partKey + ":half" }
                    materials: [skin]
                }
                Model {
                    objectName: part.partKey
                    pickable: visible
                    visible: root.cut && capShape.filled
                    geometry: Shape { id: capShape; part: "part:" + part.partKey + ":cap" }
                    materials: PrincipledMaterial {
                        baseColor: Qt.lighter(skin.baseColor, 1.12)
                        metalness: 0
                        roughness: 0.85
                        vertexColorsEnabled: false
                        cullMode: Material.NoCulling
                        baseColorMap: Texture {
                            source: "hatch.png"
                            tilingModeHorizontal: Texture.Repeat
                            tilingModeVertical: Texture.Repeat
                            generateMipmaps: true
                            mipFilter: Texture.Linear
                        }
                    }
                }
                Model {                              // a clear shell around the coolant
                    visible: root.clear
                    castsShadows: false
                    geometry: Shape { part: "part:" + part.partKey + ":whole" }
                    materials: PrincipledMaterial {
                        baseColor: Theme.isDark ? "#c8d2de" : "#6d7784"
                        opacity: 0.055
                        vertexColorsEnabled: false
                        lighting: PrincipledMaterial.NoLighting
                        cullMode: Material.NoCulling
                        depthDrawMode: Material.NeverDepthDraw
                    }
                }
                Model {
                    visible: !root.cut
                    castsShadows: false
                    geometry: Shape { part: "part:" + part.partKey + ":edges" }
                    materials: [edge]
                }
                Model {
                    visible: root.cut
                    castsShadows: false
                    geometry: Shape { part: "part:" + part.partKey + ":half_edges" }
                    materials: [edge]
                }
            }
        }

        // ---- the propellants -------------------------------------------------------
        Node {
            visible: root.mode === "cooling"
            Model {
                objectName: "fluid"
                pickable: visible
                castsShadows: false
                geometry: Shape { part: "fluid:side" }
                materials: PrincipledMaterial { vertexColorsEnabled: true; metalness: 0; roughness: 0.45; cullMode: Material.NoCulling }
            }
            Model {
                castsShadows: false
                geometry: Shape { part: "fluid:dome" }
                materials: PrincipledMaterial { vertexColorsEnabled: true; metalness: 0; roughness: 0.4; opacity: 0.55; cullMode: Material.NoCulling }
            }
            Model {
                castsShadows: false
                geometry: Shape { part: "fluid:marks" }
                materials: Marks { period: EngineHardware.coolantPeriod }
            }
        }

        // ---- the gas ---------------------------------------------------------------
        Node {
            visible: root.mode === "gas" && EngineHardware.gasReady
            Repeater3D {
                model: EngineHardware.gasReady ? ["speed", "temperature", "mach", "pressure"] : []
                Node {
                    id: sheet
                    required property string modelData
                    visible: root.quantity === modelData
                    Model {
                        castsShadows: false
                        receivesShadows: false
                        geometry: Shape { part: "gas:" + sheet.modelData + "_left" }
                        materials: PrincipledMaterial { vertexColorsEnabled: true; lighting: PrincipledMaterial.NoLighting; cullMode: Material.NoCulling }
                    }
                    Model {                          // the wall behind stays visible through this half
                        castsShadows: false
                        receivesShadows: false
                        geometry: Shape { part: "gas:" + sheet.modelData + "_right" }
                        materials: PrincipledMaterial { vertexColorsEnabled: true; lighting: PrincipledMaterial.NoLighting; cullMode: Material.NoCulling; opacity: 0.5 }
                    }
                }
            }
            Repeater3D {
                model: EngineHardware.gasReady ? 1 : 0
                Node {
                    Model {
                        castsShadows: false
                        geometry: Shape { part: "gas:lines" }
                        materials: PrincipledMaterial { baseColor: "white"; opacity: 0.22; vertexColorsEnabled: false; lighting: PrincipledMaterial.NoLighting }
                    }
                    Model {
                        castsShadows: false
                        geometry: Shape { part: "gas:marks" }
                        materials: Marks { period: EngineHardware.gasPeriod }
                    }
                }
            }
        }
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
        channelMark = -1
        if (mode === "gas") {
            var p = onPlane(px, py)
            reading = EngineHardware.readGas(p.x, p.y)
            return
        }
        var hit = view.pick(px, py)
        if (!hit.objectHit) {
            reading = ""
        } else if (hit.objectHit.objectName === "fluid") {
            var station = EngineHardware.readChannel(hit.scenePosition.y)
            channelMark = station.along
            reading = station.text
        } else {
            var shown = hit.objectHit.parent
            reading = shown.partName + (shown.partText !== "" ? "\n" + shown.partText : "")
        }
    }
    MouseArea {
        id: mouse
        objectName: "hardwareMouse"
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
            if (Math.abs(e.x - first.x) + Math.abs(e.y - first.y) < 4 && root.mode === "engine") {
                var hit = view.pick(e.x, e.y)
                root.partPicked(hit.objectHit ? hit.objectHit.objectName : "")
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
                root.yaw -= 0.32 * dx
                root.pitch = Math.max(-89, Math.min(89, root.pitch - 0.32 * dy))
            } else {
                var k = eye.z * 2 * 0.2126 / root.height
                root.target = root.target.minus(eye.right.times(dx * k)).plus(eye.up.times(dy * k))
            }
        }
        onExited: { root.reading = ""; root.channelMark = -1 }
        onWheel: e => root.distance = Math.max(110, Math.min(8000, root.distance * Math.pow(0.86, e.angleDelta.y / 120)))
        onDoubleClicked: root.look("")
    }

    // ---- labels pinned to the engine ------------------------------------------------
    // They move after the camera has moved, not with the wish to move it.
    property int moved: 0
    function follow() { moved++ }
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
        model: EngineHardware.pins
        Item {
            id: pin
            required property string pinView
            required property real pinX
            required property real pinY
            required property string pinText
            required property real pinDx
            required property real pinDy
            readonly property vector3d spot: {
                root.moved; root.width; root.height
                return view.mapFrom3DScene(Qt.vector3d(pinX, pinY, 0))
            }
            visible: root.ready && root.mode === pinView
            Rectangle {
                x: pin.spot.x - 4; y: pin.spot.y - 4
                width: 8; height: 8; radius: 4
                color: Theme.text
                border.color: Theme.surface
            }
            Rectangle {
                x: pin.spot.x; y: pin.spot.y
                width: Math.hypot(pin.pinDx, pin.pinDy); height: 1.2
                color: Theme.text
                antialiasing: true
                transformOrigin: Item.TopLeft
                rotation: Math.atan2(pin.pinDy, pin.pinDx) * 180 / Math.PI
            }
            Note {
                x: Math.max(4, Math.min(root.width - width - 4, pin.spot.x + pin.pinDx - (pin.pinDx < 0 ? width : 0)))
                y: pin.spot.y + pin.pinDy - height / 2
                text: pin.pinText
            }
        }
    }

    component Note: Rectangle {
        property alias text: words.text
        width: words.implicitWidth + 2 * Metrics.spacing.s
        height: words.implicitHeight + Metrics.spacing.s
        radius: Metrics.radius.s
        color: Theme.surfaceElevated
        border.width: Metrics.hairline
        border.color: Theme.border
        Text {
            id: words
            anchors.centerIn: parent
            color: Theme.text
            font.family: Typography.sans
            font.pixelSize: Typography.bodySmall
        }
    }
    Note {
        objectName: "hardwareReading"
        visible: root.reading !== ""
        x: Math.min(root.pointer.x + 18, root.width - width - 10)
        y: Math.max(8, root.pointer.y - height - 12)
        text: root.reading
    }
    Text {
        objectName: "hardwarePreparing"
        visible: !root.ready
        anchors.centerIn: parent
        text: "Preparing the 3D view"
        color: Theme.textMuted
        font.family: Typography.sans
        font.pixelSize: Typography.body
    }
}
