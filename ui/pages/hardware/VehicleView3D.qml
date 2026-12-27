import QtQuick
import QtQuick3D
import RocketForge 1.0
import RocketForge.Viewport3D 1.0
import "../../theme"
import "../../components/viewport"

/*
 * The vehicle in three dimensions: its skin, tanks and fins, its liquids during the burn, and
 * the loads of its flight on the skin.
 *
 * It draws only. Every shape and every word comes from VehicleHardware (HW2_VEHICLE_HARDWARE.md).
 */
RFSolidStage {
    id: root

    property string mode: "body"                  // body | burn | loads
    property bool section: true
    property real loadMark: -1                    // m from the nose tip, while the pointer reads the loads
    readonly property var at: VehicleHardware.places
    readonly property var burn: VehicleHardware.burn

    shapes: VehicleHardware.shapes
    partModel: VehicleHardware.parts
    pinModel: VehicleHardware.pins
    pinView: mode
    partsShown: mode !== "loads"
    cut: mode === "burn" || section
    picking: mode === "body"
    nearest: 40
    lying: mode !== "burn"                        // a rocket is long: it fills the picture on its side
    apart: at.top === undefined ? 1 : (at.apartHigh - at.apartLow) / (at.top - at.bottom)
    apartShift: at.top === undefined ? 0 : (at.apartHigh + at.apartLow - at.top - at.bottom) / 2

    function look(name) {
        if (at.top === undefined)
            return
        reading = ""
        loadMark = -1
        if (name === "nose")
            aim(-32, -12, 1000 - 6 * at.body, 1000, 3 * at.body)
        else if (name === "tanks")
            aim(-24, -12, at.tankMiddle - 2.4 * at.body, at.tankMiddle + 2.4 * at.body, 4 * at.body)
        else if (name === "engine")
            aim(-30, -10, -0.3 * at.wide, Math.max(at.engineTop, at.body) * 1.35, 2.3 * at.wide)
        else
            aim(mode === "loads" ? 0 : -32, mode === "loads" ? 0 : -14, at.bottom - 25, at.top + 25, 2 * at.wide)
    }
    onModeChanged: { explode = 0; look("") }
    onLyingChanged: look("")                     // after a change of mode, once the axis has turned
    onAtChanged: look("")
    onWidthChanged: if (!ready) look("")
    onHeightChanged: if (!ready) look("")
    onReset: look("")
    onPointerLeft: loadMark = -1

    reader: function (px, py, hit) {
        loadMark = -1
        if (mode !== "loads")
            return undefined
        if (!hit)
            return ""
        var station = VehicleHardware.readLoads(hit.scenePosition.y)
        loadMark = station.along
        return station.text
    }

    component Shape: RFSolidGeometry { source: VehicleHardware.shapes }

    // ---- the engine it carries, at its own scale ------------------------------------
    Node {
        visible: VehicleHardware.hasEngine && root.mode !== "loads" && root.hiddenParts["engine"] !== true
        y: (root.at.engineLift || 0) - 90 * root.explode
        scale: Qt.vector3d(root.at.engineScale || 1, root.at.engineScale || 1, root.at.engineScale || 1)
        RFSolidParts {
            shapes: VehicleHardware.shapes
            partModel: VehicleHardware.engineParts
            prefix: "engine:"
            cut: root.cut
        }
    }

    // ---- the liquids ---------------------------------------------------------------
    Repeater3D {
        model: [{ key: "oxidiser", tone: "#4f8fe0" }, { key: "fuel", tone: "#e08a3c" }]
        Node {
            id: tank
            required property var modelData
            visible: root.mode === "burn"
            Model {
                castsShadows: false
                geometry: RFSolidGeometry { source: VehicleHardware.liquids; part: tank.modelData.key + ":half" }
                materials: PrincipledMaterial { baseColor: tank.modelData.tone; metalness: 0; roughness: 0.25; vertexColorsEnabled: false; cullMode: Material.NoCulling }
            }
            Model {
                castsShadows: false
                geometry: RFSolidGeometry { source: VehicleHardware.liquids; part: tank.modelData.key + ":cap" }
                materials: PrincipledMaterial { baseColor: tank.modelData.tone; metalness: 0; roughness: 0.6; vertexColorsEnabled: false; cullMode: Material.NoCulling }
            }
        }
    }

    // ---- the loads -----------------------------------------------------------------
    Node {
        visible: root.mode === "loads"
        Model {
            objectName: "skin"
            pickable: visible
            castsShadows: false
            geometry: Shape { part: "load:skin" }
            materials: PrincipledMaterial { vertexColorsEnabled: true; metalness: 0; roughness: 0.55; cullMode: Material.NoCulling }
        }
        Repeater3D {                                 // the fins, plain
            model: VehicleHardware.parts
            Model {
                required property string partKey
                visible: partKey.startsWith("fins")
                castsShadows: false
                geometry: Shape { part: "part:" + partKey + ":whole" }
                materials: PrincipledMaterial { baseColor: "#8d949d"; metalness: 0; roughness: 0.6; vertexColorsEnabled: false; cullMode: Material.NoCulling }
            }
        }
        Model {
            castsShadows: false
            geometry: Shape { part: "load:forces" }
            materials: PrincipledMaterial { baseColor: Theme.isDark ? "#e6ebf2" : "#2b313a"; metalness: 0; roughness: 0.7; vertexColorsEnabled: false; cullMode: Material.NoCulling }
        }
    }

    // ---- centre of gravity and centre of pressure -------------------------------------
    overlay: [
        RFPin {
            stage: root
            visible: root.ready && root.mode === "burn" && root.burn.cg !== undefined
            sceneY: root.burn.cg || 0
            words: "Centre of gravity  " + (root.burn.cgText || "")
            dx: 110; dy: -46
        },
        RFPin {
            stage: root
            visible: root.ready && root.mode === "burn" && root.burn.cp !== undefined
            sceneY: root.burn.cp || 0
            words: "Centre of pressure  " + (root.burn.cpText || "")
            tint: Theme.accent
            dx: 110; dy: 46
        }
    ]
}
