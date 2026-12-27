import QtQuick
import QtQuick3D

// The view only draws: every number and every shape comes from scene.py.
Rectangle {
    id: root
    property string mode: "engine"               // engine | cooling | gas
    property bool section: true
    property real explode: 0
    property string quantity: "speed"
    property bool dark: false
    property bool still: false                   // a captured picture: no easing
    property bool playing: true
    property string look_at: ""                // set by the tour
    onLook_atChanged: look(look_at)
    property real yaw: -32
    property real pitch: -14
    property real distance: 1500
    property vector3d target: Qt.vector3d(0, 120, 0)
    readonly property bool cut: mode === "gas" || (mode === "engine" && section)
    readonly property bool ghost: mode === "cooling"
    readonly property color ink: dark ? "#eef0f3" : "#1c2026"
    readonly property color soft: dark ? "#9aa3b0" : "#5c6572"
    readonly property color sheet: dark ? "#e61b1f26" : "#ebffffff"
    readonly property color hair: dark ? "#343a45" : "#d3d8df"
    gradient: Gradient {
        GradientStop { position: 0; color: root.dark ? "#1a1e25" : "#f4f6f8" }
        GradientStop { position: 1; color: root.dark ? "#0d0f13" : "#cfd5dc" }
    }

    function look(name) {
        if (name === "engine") { yaw = -32; pitch = -14; distance = 1760; target = Qt.vector3d(0, 136, 0) }
        else if (name === "cooling") { yaw = -28; pitch = -12; distance = 1760; target = Qt.vector3d(0, 136, 0) }
        else if (name === "gas") { yaw = -16; pitch = -7; distance = 2420; target = Qt.vector3d(0, 10, 0) }
        else if (name === "throat") { yaw = -14; pitch = -8; distance = 330; target = Qt.vector3d(-20, 10, 0) }
        else if (name === "injector") { yaw = -24; pitch = -16; distance = 480; target = Qt.vector3d(0, 325, 0) }
    }
    onModeChanged: { look(mode); if (mode !== "engine") explode = 0 }
    Component.onCompleted: look(mode)
    Behavior on yaw { enabled: !root.still && !mouse.pressed; NumberAnimation { duration: 450; easing.type: Easing.InOutCubic } }
    Behavior on pitch { enabled: !root.still && !mouse.pressed; NumberAnimation { duration: 450; easing.type: Easing.InOutCubic } }
    Behavior on distance { enabled: !root.still; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
    Behavior on target { enabled: !root.still && !mouse.pressed; Vector3dAnimation { duration: 450; easing.type: Easing.InOutCubic } }
    Behavior on explode { enabled: !root.still; NumberAnimation { duration: 180 } }

    FrameAnimation { id: clock; running: root.playing && !root.still && root.mode !== "engine"; property real phase: 0.3
        onTriggered: phase = (phase + 0.55 * frameTime) % 1000 }

    component Metal: PrincipledMaterial {
        property color tone: "#b9b6b0"
        baseColor: tone; metalness: 1; roughness: 0.36
        vertexColorsEnabled: false
        cullMode: Material.NoCulling
    }
    component Part: Node {
        id: part
        property string name
        property alias tone: skinMaterial.tone
        property alias rough: skinMaterial.roughness
        property alias metal: skinMaterial.metalness
        property color cap: Qt.lighter(tone, 1.12)
        property real lift: 0
        property bool shown: true
        y: lift * root.explode
        visible: shown
        // Qt 6.12 stops drawing a Model whose geometry changes, so whole and cut are separate models.
        Model {
            objectName: part.name; pickable: visible
            visible: !root.ghost && !root.cut
            geometry: shapes[part.name + ".full"] ?? null
            materials: [skinMaterial]
        }
        Model {
            objectName: part.name; pickable: visible
            visible: root.cut
            geometry: shapes[part.name + ".half"] ?? null
            materials: Metal { id: skinMaterial }
        }
        Model {
            objectName: part.name; pickable: visible
            visible: root.cut && geometry !== null
            geometry: shapes[part.name + ".half.cap"] ?? null
            materials: PrincipledMaterial { baseColor: part.cap; metalness: 0; roughness: 0.85; cullMode: Material.NoCulling
                baseColorMap: Texture { source: "hatch.png"; tilingModeHorizontal: Texture.Repeat; tilingModeVertical: Texture.Repeat; generateMipmaps: true; mipFilter: Texture.Linear } }
        }
        Model {                                  // clear shell of the cooling view
            visible: root.ghost
            geometry: shapes[part.name + ".full"] ?? null
            materials: PrincipledMaterial { baseColor: root.dark ? "#c8d2de" : "#6d7784"; opacity: 0.055; lighting: PrincipledMaterial.NoLighting; cullMode: Material.NoCulling; depthDrawMode: Material.NeverDepthDraw }
            castsShadows: false
        }
        Model {
            visible: !root.cut && geometry !== null
            geometry: shapes[part.name + ".full.edge"] ?? null
            castsShadows: false
            materials: [edgeMaterial]
        }
        Model {
            visible: root.cut && geometry !== null
            geometry: shapes[part.name + ".half.edge"] ?? null
            castsShadows: false
            materials: PrincipledMaterial { id: edgeMaterial; baseColor: root.dark && root.ghost ? "#aab4c0" : "#20242a"; opacity: root.ghost ? 0.26 : 0.55; lighting: PrincipledMaterial.NoLighting }
        }
    }
    component Flat: PrincipledMaterial { vertexColorsEnabled: true; lighting: PrincipledMaterial.NoLighting; cullMode: Material.NoCulling }
    component Marks: CustomMaterial {
        property real phase: clock.phase
        shadingMode: CustomMaterial.Unshaded
        cullMode: Material.NoCulling
        depthDrawMode: Material.NeverDepthDraw
        sourceBlend: CustomMaterial.One; destinationBlend: CustomMaterial.OneMinusSrcAlpha
        vertexShader: "dash.vert"; fragmentShader: "dash.frag"
    }

    View3D {
        id: view
        anchors.fill: parent
        camera: eye
        environment: SceneEnvironment {
            backgroundMode: SceneEnvironment.Transparent
            antialiasingMode: SceneEnvironment.MSAA; antialiasingQuality: SceneEnvironment.VeryHigh
            lightProbe: Texture { source: "studio.hdr"; mappingMode: Texture.LightProbe }
            probeExposure: 1.0
            tonemapMode: SceneEnvironment.TonemapModeLinear
            aoEnabled: !root.ghost; aoStrength: 55; aoDistance: 14; aoSoftness: 30; aoSampleRate: 4
        }
        Node {
            position: root.target
            eulerRotation: Qt.vector3d(root.pitch, root.yaw, 0)
            PerspectiveCamera { id: eye; z: root.distance * (1 + 0.85 * root.explode); fieldOfView: 24; clipNear: 10; clipFar: 8000 }
        }
        DirectionalLight { eulerRotation: Qt.vector3d(-42, -48, 0); brightness: 0.85; castsShadow: true; shadowFactor: 45
            shadowMapQuality: Light.ShadowMapQualityVeryHigh; shadowMapFar: 4000; softShadowQuality: Light.PCF16; pcfFactor: 3; shadowBias: 12 }

        Part { name: "dome"; tone: "#c4c6c8"; rough: 0.32; lift: 150 }
        Part { name: "lox_nut"; tone: "#3f78c9"; rough: 0.30; lift: 205 }
        Part { name: "lox_line"; tone: "#c9cbcd"; rough: 0.25; lift: 240 }
        Part { name: "bolts"; tone: "#55585e"; rough: 0.42; lift: 285; shown: !(root.cut && root.mode === "gas") || true }
        Part { name: "posts"; tone: "#d9c48c"; rough: 0.28; lift: 105 }
        Part { name: "block"; tone: "#aeb0b3"; rough: 0.38; lift: 62 }
        Part { name: "seals"; tone: "#17181a"; rough: 0.7; metal: 0; lift: 32 }
        Part { name: "flange"; tone: "#b1aca3"; rough: 0.40 }
        Part { name: "jacket"; tone: "#b1aca3"; rough: 0.40 }
        Part { name: "ring"; tone: "#b1aca3"; rough: 0.36 }
        Part { name: "nut"; tone: "#d9772b"; rough: 0.30 }
        Part { name: "line"; tone: "#c9cbcd"; rough: 0.25 }
        Node {                                    // copper liner, it slides out downwards
            y: -330 * root.explode
            Repeater3D { model: ["full.out", "full.in", "half.out", "half.in"]
                Model { required property string modelData
                    objectName: "liner"; pickable: visible
                    visible: !root.ghost && (modelData[0] === "h") === root.cut
                    geometry: shapes["liner." + modelData] ?? null
                    materials: Metal { tone: "#d08a62"; roughness: 0.32 } } }
            Model { visible: root.cut; geometry: (shapes["liner.half.cap"] ?? null)
                materials: PrincipledMaterial { baseColor: "#d98a5a"; metalness: 0; roughness: 0.85; cullMode: Material.NoCulling } }
        }
        Node {
            visible: root.mode === "cooling"
            Model { objectName: "fuel"; pickable: visible; geometry: (shapes["fuel"] ?? null); castsShadows: false
                materials: PrincipledMaterial { vertexColorsEnabled: true; metalness: 0; roughness: 0.45; cullMode: Material.NoCulling } }
            Model { geometry: (shapes["lox"] ?? null); castsShadows: false
                materials: PrincipledMaterial { vertexColorsEnabled: true; metalness: 0; roughness: 0.4; opacity: 0.55; cullMode: Material.NoCulling } }
            Model { geometry: (shapes["fuel.marks"] ?? null); castsShadows: false; materials: Marks {} }
        }
        Node {
            visible: root.mode === "gas"
            Repeater3D { model: ["speed", "temperature", "mach", "pressure"]
                Node { required property string modelData
                    visible: root.quantity === modelData
                    Model { geometry: shapes["gas." + parent.modelData + ".a"] ?? null; castsShadows: false; receivesShadows: false; materials: Flat {} }
                    Model { geometry: shapes["gas." + parent.modelData + ".b"] ?? null; castsShadows: false; receivesShadows: false; materials: Flat { opacity: 0.5 } } } }
            Model { geometry: (shapes["gas.lines"] ?? null); castsShadows: false
                materials: PrincipledMaterial { baseColor: "white"; opacity: 0.22; lighting: PrincipledMaterial.NoLighting } }
            Model { geometry: (shapes["gas.marks"] ?? null); castsShadows: false; materials: Marks {} }
        }
    }

    // ---- pointer: orbit, pan, zoom, read -----------------------------------------------------
    property string reading: ""
    property point pointer
    property real readHeight: -9999
    function plane(px, py) {                      // where the pointer meets the section plane
        const a = view.mapTo3DScene(Qt.vector3d(px, py, 20)), b = view.mapTo3DScene(Qt.vector3d(px, py, 4000))
        const k = a.z / (a.z - b.z)
        return Qt.vector3d(a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k, 0)
    }
    readonly property var partNames: ({
        dome: "Oxygen dome", lox_nut: "Oxygen inlet nut", lox_line: "Oxygen line", bolts: "Flange bolt " + facts.structure[6][1],
        posts: "Oxygen post, one of " + facts.injector[0][1].split(" ")[0], block: "Injector body", seals: "Seal", flange: "Chamber flange",
        jacket: "Jacket, " + root.g.t_jacket.toFixed(1) + " mm", ring: "Methane inlet ring", nut: "Methane inlet nut", line: "Methane line", liner: "Copper liner" })
    function read(px, py) {
        pointer = Qt.point(px, py); readHeight = -9999
        if (mode === "gas") {
            const p = plane(px, py)
            reading = engine.gas(quantity, p.x, p.y)
            return
        }
        const hit = view.pick(px, py)
        if (!hit.objectHit) { reading = ""; return }
        const name = hit.objectHit.objectName
        if (name === "fuel" || name === "liner") {
            const y = hit.scenePosition.y + (name === "liner" ? 330 * explode : 0)
            if (name === "fuel" && (y > facts.layout.z_top || y < facts.layout.z_exit)) { reading = ""; return }
            const s = engine.station(y)
            readHeight = s.y; reading = (name === "liner" ? partNames.liner + "\n" : "") + s.text
        } else reading = partNames[name] || ""
    }
    MouseArea {
        id: mouse
        anchors.fill: parent; hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
        property point last
        onPressed: (e) => { last = Qt.point(e.x, e.y); root.reading = "" }
        onPositionChanged: (e) => {
            if (!pressed) { root.read(e.x, e.y); return }
            const dx = e.x - last.x, dy = e.y - last.y
            last = Qt.point(e.x, e.y)
            if (pressedButtons & Qt.LeftButton) {
                root.yaw -= 0.32 * dx; root.pitch = Math.max(-89, Math.min(89, root.pitch - 0.32 * dy))
            } else {
                const k = root.distance * 0.425 / root.height
                root.target = root.target.minus(eye.right.times(dx * k)).plus(eye.up.times(dy * k))
            }
        }
        onExited: root.reading = ""
        onWheel: (e) => root.distance = Math.max(110, Math.min(4000, root.distance * Math.pow(0.86, e.angleDelta.y / 120)))
        onDoubleClicked: root.look(root.mode)
    }

    // ---- labels pinned to the engine -----------------------------------------------------------
    component Pin: Item {
        id: pin
        property vector3d at
        property string text
        property real dx: 120
        property real dy: -40
        readonly property vector3d s: { root.width; root.height; return follow.count > 0 ? view.mapFrom3DScene(at) : Qt.vector3d(-999, -999, 0) }
        Rectangle { x: pin.s.x - 4; y: pin.s.y - 4; width: 8; height: 8; radius: 4; color: root.ink; border.color: "white" }
        Rectangle { x: pin.s.x; y: pin.s.y; width: Math.hypot(pin.dx, pin.dy); height: 1.2; color: root.ink; transformOrigin: Item.TopLeft; rotation: Math.atan2(pin.dy, pin.dx) * 180 / Math.PI; antialiasing: true }
        Rectangle {
            x: pin.s.x + pin.dx - (pin.dx < 0 ? width : 0); y: pin.s.y + pin.dy - height / 2
            width: caption.implicitWidth + 18; height: 28; radius: 5; color: "#ee1d2128"
            Text { id: caption; anchors.centerIn: parent; text: pin.text; color: "white"; font { family: "Segoe UI"; pixelSize: 14 } }
        }
    }
    Connections {                                // the labels move after the camera has moved, not with the wish to move it
        id: follow
        property int count: 0
        target: eye
        function onSceneTransformChanged() { Qt.callLater(() => follow.count++) }
    }
    onDistanceChanged: Qt.callLater(() => follow.count++)
    Timer { interval: 300; running: true; onTriggered: follow.count++ }
    readonly property var g: facts.layout
    Pin { visible: root.mode === "cooling"; at: Qt.vector3d(root.g.reach + 30, root.g.ring_z, 0); text: facts.tags.fuel_in; dx: 40; dy: 70 }
    Pin { visible: root.mode === "cooling"; at: Qt.vector3d(-root.g.outer, root.g.z_top - 4, 0); text: facts.tags.fuel_out; dx: -70; dy: 60 }
    Pin { visible: root.mode === "cooling"; at: Qt.vector3d(root.g.outer, facts.hottest - 6, 0); text: facts.tags.hot; dx: 80; dy: 80 }
    Pin { visible: root.mode === "cooling"; at: Qt.vector3d(0, root.g.neck + 40, 0); text: facts.tags.lox; dx: 90; dy: -10 }
    Pin { visible: root.mode === "gas"; at: Qt.vector3d(facts.throat, 0, 0); text: "Mach 1"; dx: 110; dy: -20 }
    Pin { visible: root.mode === "gas"; at: Qt.vector3d(0, facts.shock, 0); text: "First shock on the axis"; dx: -170; dy: 30 }

    // ---- panels --------------------------------------------------------------------------------
    component Label: Text { color: root.ink; font { family: "Segoe UI"; pixelSize: 14 } }
    component Tab: Rectangle {
        id: tab
        property string text
        property bool on
        signal clicked()
        width: name.implicitWidth + 28; height: 34; radius: 7
        color: on ? (root.dark ? "#eef0f3" : "#1c2026") : over.containsMouse ? root.hair : "transparent"
        Label { id: name; anchors.centerIn: parent; text: tab.text; color: tab.on ? (root.dark ? "#1c2026" : "white") : root.ink }
        MouseArea { id: over; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tab.clicked() }
    }
    component Bar: Rectangle { default property alias items: line.data; width: line.implicitWidth + 10; height: 44; radius: 10; color: root.sheet; border.color: root.hair
        Row { id: line; anchors.centerIn: parent; spacing: 2 } }

    Column {
        x: 28; y: 22; spacing: 3
        Label { text: "LOX / methane engine, " + facts.engine[0][1]; font.pixelSize: 25; font.weight: Font.DemiBold }
        Label { text: root.mode === "engine" ? "Solid model. Every size that carries load, heat or flow is calculated." : root.mode === "cooling" ? "Methane through the inlet ring, the milled channels and the injector." : "Gas on the section plane. Marks move with the local flow speed, slowed down."; color: root.soft }
    }
    Bar {
        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 22 }
        Tab { text: "Engine"; on: root.mode === "engine"; onClicked: root.mode = "engine" }
        Tab { text: "Cooling"; on: root.mode === "cooling"; onClicked: root.mode = "cooling" }
        Tab { text: "Hot gas"; on: root.mode === "gas"; onClicked: root.mode = "gas" }
    }
    Row {
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 24 }
        spacing: 12
        Bar { visible: root.mode === "engine"
            Tab { text: "Section"; on: root.section; onClicked: root.section = !root.section }
            Item { width: 200; height: 34
                Label { x: 12; anchors.verticalCenter: parent.verticalCenter; text: "Explode" }
                Rectangle { id: groove; x: 78; width: 108; height: 4; radius: 2; anchors.verticalCenter: parent.verticalCenter; color: root.hair
                    Rectangle { x: root.explode * parent.width - 8; y: -6; width: 16; height: 16; radius: 8; color: root.ink } }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; preventStealing: true
                    function put(x) { root.explode = Math.max(0, Math.min(1, (x - groove.x) / groove.width)) }
                    onPressed: (e) => put(e.x); onPositionChanged: (e) => put(e.x) } } }
        Bar { visible: root.mode === "gas"
            Tab { text: "Speed"; on: root.quantity === "speed"; onClicked: root.quantity = "speed" }
            Tab { text: "Temperature"; on: root.quantity === "temperature"; onClicked: root.quantity = "temperature" }
            Tab { text: "Mach"; on: root.quantity === "mach"; onClicked: root.quantity = "mach" }
            Tab { text: "Pressure"; on: root.quantity === "pressure"; onClicked: root.quantity = "pressure" } }
        Bar { visible: root.mode !== "engine"; Tab { text: root.playing ? "Pause" : "Play"; onClicked: root.playing = !root.playing } }
        Bar {
            Tab { text: "Whole"; onClicked: root.look(root.mode) }
            Tab { text: "Throat"; onClicked: root.look("throat") }
            Tab { text: "Injector"; onClicked: root.look("injector") } }
        Bar { Tab { text: root.dark ? "Light" : "Dark"; onClicked: root.dark = !root.dark } }
    }

    Rectangle {
        id: side
        anchors { right: parent.right; rightMargin: 24; top: parent.top; topMargin: 84 }
        width: 308; height: stack.implicitHeight + 32; radius: 12; color: root.sheet; border.color: root.hair
        Column {
            id: stack
            x: 18; y: 16; width: parent.width - 36; spacing: 14
            component Table: Column {
                id: table
                property string title
                property var rows: []
                width: stack.width; spacing: 5
                Label { text: table.title; font.weight: Font.DemiBold }
                Repeater { model: table.rows
                    Item { width: table.width; height: 20; required property var modelData
                        Label { text: parent.modelData[0]; color: root.soft }
                        Label { anchors.right: parent.right; text: parent.modelData[1] } } }
            }
            component Scale: Column {
                id: ramp
                property var info: ({ label: "", unit: "", lo: 0, hi: 1, stops: ["#000", "#fff"] })
                width: stack.width; spacing: 5
                Label { text: ramp.info.label; font.weight: Font.DemiBold }
                Canvas { width: parent.width; height: 12; property var stops: ramp.info.stops; onStopsChanged: requestPaint()
                    onPaint: { const c = getContext("2d"), f = c.createLinearGradient(0, 0, width, 0); stops.forEach((s, i) => f.addColorStop(i / (stops.length - 1), s)); c.fillStyle = f; c.fillRect(0, 0, width, height) } }
                Item { width: parent.width; height: 18
                    Repeater { model: 3
                        Label { required property int index; color: root.soft; font.pixelSize: 13; x: index * (parent.width - width) / 2
                            text: Number(ramp.info.lo + index * (ramp.info.hi - ramp.info.lo) / 2).toLocaleString(Qt.locale("C"), "f", 0).replace(",", "\u2009") + " " + ramp.info.unit } } }
            }
            Scale { visible: root.mode === "gas"; info: facts.gas[root.quantity] }
            Scale { visible: root.mode === "cooling"; info: facts.cool }
            Table { visible: root.mode !== "cooling"; title: "Engine"; rows: facts.engine }
            Table { visible: root.mode === "engine"; title: "Injector"; rows: facts.injector }
            Table { visible: root.mode === "engine"; title: "Structure: needed → made"; rows: facts.structure }
            Table { visible: root.mode === "cooling"; title: "Cooling"; rows: facts.cooling }
            Column {
                visible: root.mode === "cooling"; width: parent.width; spacing: 5
                Label { text: "Along the engine, K"; font.weight: Font.DemiBold }
                Canvas {
                    id: plot
                    width: parent.width; height: 170
                    property real mark: root.readHeight
                    property bool night: root.dark
                    onMarkChanged: requestPaint(); onNightChanged: requestPaint()
                    onPaint: {
                        const c = getContext("2d"), d = facts.curve, a = d[0][0], b = d[d.length - 1][0]
                        const X = (h) => 30 + (a - h) / (a - b) * (width - 36), Y = (t) => height - 20 - t / 900 * (height - 28)
                        c.clearRect(0, 0, width, height); c.font = "12px 'Segoe UI'"; c.lineWidth = 1
                        for (let t = 0; t <= 900; t += 300) { c.strokeStyle = root.hair; c.beginPath(); c.moveTo(30, Y(t)); c.lineTo(width - 6, Y(t)); c.stroke(); c.fillStyle = root.soft; c.fillText(t, 2, Y(t) + 4) }
                        c.setLineDash([4, 3]); c.strokeStyle = "#c0392b"; c.beginPath(); c.moveTo(30, Y(facts.limit)); c.lineTo(width - 6, Y(facts.limit)); c.stroke(); c.setLineDash([])
                        const draw = (k, col) => { c.strokeStyle = col; c.lineWidth = 2; c.beginPath(); d.forEach((p, i) => i ? c.lineTo(X(p[0]), Y(p[k])) : c.moveTo(X(p[0]), Y(p[k]))); c.stroke() }
                        draw(1, "#e0702a"); draw(2, "#2f7fd6")
                        c.fillStyle = "#c0392b"; c.fillText("limit " + facts.limit, width - 62, Y(facts.limit) - 5)
                        c.fillStyle = "#e0702a"; c.fillText("wall", 36, Y(d[4][1]) + 20); c.fillStyle = "#2f7fd6"; c.fillText("methane", 36, Y(d[4][2]) + 18)
                        c.fillStyle = root.soft; c.fillText("injector", 30, height - 4); c.fillText("exit", width - 28, height - 4)
                        if (mark > -9000) { c.strokeStyle = root.ink; c.lineWidth = 1; c.beginPath(); c.moveTo(X(mark), 6); c.lineTo(X(mark), height - 20); c.stroke() }
                    }
                }
            }
            Label { width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: 12; color: root.soft
                text: root.mode === "gas" ? "Above the throat: one-dimensional. Nozzle and jet: two-dimensional, no friction, no mixing."
                    : root.mode === "cooling" ? "LIQ-15 channel march with real methane properties. Expected accuracy 10 to 20 %."
                    : "Chosen, not calculated: fitting shapes, line lengths, corner radii. A wall is at least 2 mm. Not drawn, because no calculation exists: igniter, valves, sensors, thrust mount." }
        }
    }
    Rectangle {
        visible: root.reading !== ""
        x: Math.min(root.pointer.x + 18, root.width - width - 10); y: Math.max(8, root.pointer.y - height - 12)
        width: tip.implicitWidth + 20; height: tip.implicitHeight + 14; radius: 6; color: "#f01d2128"
        Text { id: tip; anchors.centerIn: parent; text: root.reading; color: "white"; font { family: "Segoe UI"; pixelSize: 14 } lineHeight: 1.12 }
    }
}
