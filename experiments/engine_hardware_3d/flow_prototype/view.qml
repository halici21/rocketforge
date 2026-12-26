import QtQuick
import QtQuick3D
Rectangle { id: root; color: "#111318"
  property bool cool: info.mode === "C"
  Timer { id: tick; property int n: 0; interval: 400; running: true; repeat: true; onTriggered: n++ }
  component M: Model { property real op: 1; property bool lit: true; property real metal: 0.35
    materials: PrincipledMaterial { baseColor: "white"; vertexColorsEnabled: true; roughness: 0.42; metalness: parent.metal; opacity: parent.op; cullMode: Material.NoCulling; lighting: parent.lit ? PrincipledMaterial.FragmentLighting : PrincipledMaterial.NoLighting } }
  View3D { id: view; anchors.fill: parent; camera: cam
    environment: SceneEnvironment { backgroundMode: SceneEnvironment.Color; clearColor: "#111318"; antialiasingMode: SceneEnvironment.MSAA; antialiasingQuality: SceneEnvironment.VeryHigh; tonemapMode: SceneEnvironment.TonemapModeLinear }
    Node { id: rig; position: root.cool ? Qt.vector3d(-75,-6,0) : Qt.vector3d(-5,-14,0); eulerRotation: root.cool ? Qt.vector3d(-14,-30,0) : Qt.vector3d(-24,-30,0)
      PerspectiveCamera { id: cam; position: Qt.vector3d(0,0, root.cool ? 700 : 830); fieldOfView: 28; clipNear: 5; clipFar: 6000 } }
    DirectionalLight { eulerRotation: Qt.vector3d(-35,-25,0); brightness: 1.5 }
    DirectionalLight { eulerRotation: Qt.vector3d(25,140,0); brightness: 0.7 }
    DirectionalLight { eulerRotation: Qt.vector3d(70,20,0); brightness: 0.5 }
    M { visible: !root.cool; geometry: g_inner }
    M { visible: !root.cool; geometry: g_outer }
    M { visible: !root.cool; geometry: g_face; metal: 0.1 }
    M { visible: !root.cool; geometry: g_coolface; lit: false }
    M { visible: !root.cool; geometry: g_field; lit: false }
    M { visible: !root.cool; geometry: g_field2; lit: false; op: 0.45 }
    M { visible: !root.cool; geometry: g_lines; lit: false; op: 0.38 }
    M { visible: root.cool; geometry: g_ribs; metal: 0.0 }
    M { visible: root.cool; geometry: g_ghost; op: 0.13; metal: 0 }
  }
  component Tag: Item { id: t; property vector3d at; property string text; property real dx: 0; property real dy: -70
    property vector3d s: Qt.vector3d(-900,-900,0)
    Connections { target: tick; function onNChanged() { t.s = view.mapFrom3DScene(t.at) } }
    Rectangle { x: t.s.x-4; y: t.s.y-4; width: 8; height: 8; radius: 4; color: "white" }
    Rectangle { x: t.s.x; y: t.s.y; width: Math.hypot(t.dx,t.dy); height: 1.4; color: "#d8dbe0"; transformOrigin: Item.TopLeft; rotation: Math.atan2(t.dy,t.dx)*180/Math.PI }
    Rectangle { x: t.s.x+t.dx-width/2; y: t.s.y+t.dy-height/2; width: l.implicitWidth+20; height: 30; radius: 6; color: "#f01d2027"; border.color: "#4a4f5a"; Text { id: l; anchors.centerIn: parent; text: t.text; color: "white"; font.pixelSize: 16; font.family: "Segoe UI" } } }
  Tag { visible: !root.cool; at: Qt.vector3d(0, info.rt, 0); text: "Mach 1"; dy: -120 }
  Tag { visible: !root.cool; at: Qt.vector3d(info.px, -info.py, 0.3); text: info.pt; dx: -60; dy: 210 }
  Tag { visible: !root.cool; at: Qt.vector3d(info.shock, 0, 0.3); text: "First shock on the axis"; dx: 60; dy: 210 }
  Tag { visible: root.cool; at: Qt.vector3d(info.exitx, -info.exitr-4, 0); text: "Coolant in  " + info.tcin; dx: 40; dy: 90 }
  Tag { visible: root.cool; at: Qt.vector3d(-info.L, 2*info.rt+5, 0); text: "Coolant out  " + info.tcout; dx: 30; dy: -90 }
  Tag { visible: root.cool; at: Qt.vector3d(0, info.rt+4, 0); text: "Hottest wall  " + info.tw; dx: 60; dy: -170 }
  Column { x: 36; y: 28; spacing: 6
    Text { text: root.cool ? "Cooling channels" : info.mode === "T" ? "Gas temperature" : "Flow speed"; color: "white"; font.pixelSize: 30; font.family: "Segoe UI Semibold" }
    Text { text: "Prototype - 20 kN LOX/LCH4, 100 bar, area ratio 8, sea level"; color: "#9aa1ad"; font.pixelSize: 17; font.family: "Segoe UI" } }
  Column { x: 36; anchors.bottom: parent.bottom; anchors.bottomMargin: 30; spacing: 6
    Rectangle { width: 420; height: 14; radius: 3; gradient: Gradient { orientation: Gradient.Horizontal
      GradientStop { position: 0; color: info.stops[0] } GradientStop { position: .25; color: info.stops[Math.round((info.stops.length-1)*.25)] } GradientStop { position: .5; color: info.stops[Math.round((info.stops.length-1)*.5)] } GradientStop { position: .75; color: info.stops[Math.round((info.stops.length-1)*.75)] } GradientStop { position: 1; color: info.stops[info.stops.length-1] } } }
    Text { width: 420; color: "#c9ced6"; font.pixelSize: 16; font.family: "Segoe UI"; text: root.cool ? "150 K  to  " + Math.round(info.tcmax) + " K  (coolant)" : info.lo + (info.mode === "T" ? " K" : " m/s") + "  to  " + info.hi + (info.mode === "T" ? " K" : " m/s") }
    Text { color: "#8b929e"; font.pixelSize: 15; font.family: "Segoe UI"; text: root.cool ? "50 channels, LIQ-15 march. Coolant and gas transport properties are assumed values." : "Throat to exit and jet: 2-D inviscid march. Chamber to throat: one-dimensional. No mixing, no friction, one gamma." } }
}
