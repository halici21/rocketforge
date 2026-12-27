import QtQuick
import QtQuick3D
import RocketForge 1.0
import RocketForge.Viewport3D 1.0
import "../../theme"
import "../../components/viewport"

/*
 * The engine in three dimensions: its parts, the coolant in its channels, and the hot gas.
 *
 * It draws only. Every shape comes from EngineHardware.shapes and every word under the pointer
 * from EngineHardware, which read the recorded concept (HW1_ENGINE_HARDWARE.md).
 */
RFSolidStage {
    id: root

    property string mode: "engine"                // engine | cooling | gas
    property bool section: true
    property string quantity: "speed"
    property bool playing: true
    property real channelMark: -1                 // mm from the injector, while the pointer reads the channel
    readonly property var at: EngineHardware.places

    shapes: EngineHardware.shapes
    partModel: EngineHardware.parts
    pinModel: EngineHardware.pins
    pinView: mode
    cut: mode === "gas" || (mode === "engine" && section)
    clear: mode === "cooling"
    picking: mode === "engine"
    marksMoving: playing && mode !== "engine"
    apart: at.top === undefined ? 1 : (at.apartHigh - at.apartLow) / (at.top - at.bottom)
    apartShift: at.top === undefined ? 0 : (at.apartHigh + at.apartLow - at.top - at.bottom) / 2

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
    onReset: look("")
    onPointerLeft: channelMark = -1

    reader: function (px, py, hit) {
        channelMark = -1
        if (mode === "gas") {
            var p = onPlane(px, py)
            return EngineHardware.readGas(p.x, p.y)
        }
        if (!hit || hit.objectHit.objectName !== "fluid")
            return undefined
        var station = EngineHardware.readChannel(hit.scenePosition.y)
        channelMark = station.along
        return station.text
    }

    component Marks: CustomMaterial {
        property real phase: root.phase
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
