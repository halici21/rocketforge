import QtQuick
import QtQuick3D
import RocketForge 1.0
import RocketForge.Viewport3D 1.0
import "../../theme"
import "../../components/viewport"

/*
 * Two propellant tanks in three dimensions, each under its gas bottle: the parts, the liquid that
 * leaves, and the stress of the pressure on the walls.
 *
 * It draws only. Every shape and every word comes from TankHardware (HW3_TANK_HARDWARE.md).
 */
RFSolidStage {
    id: root

    property string mode: "parts"                 // parts | expulsion | stress
    property bool section: true
    readonly property var at: TankHardware.places

    shapes: TankHardware.shapes
    partModel: TankHardware.parts
    pinModel: TankHardware.pins
    pinView: explode > 0.02 ? "" : mode
    partsShown: mode !== "stress"
    cut: mode === "expulsion" || section
    picking: mode === "parts"
    nearest: 60
    apart: at.top === undefined ? 1 : (at.apartHigh - at.apartLow) / (at.top - at.bottom)
    apartShift: at.top === undefined ? 0 : (at.apartHigh + at.apartLow - at.top - at.bottom) / 2

    function look(name) {
        if (at.top === undefined)
            return
        reading = ""
        if (name === "bottles")
            aim(-14, -8, at.bottles, at.top, 0.95 * at.wide)
        else if (name === "outlets")
            aim(-14, 10, at.bottom, 0.3 * at.tankTop, 1.35 * at.wide)
        else
            aim(-24, -10, at.bottom - 20, at.top + 20, 1.1 * at.wide)
    }
    onModeChanged: { explode = 0; look("") }
    onAtChanged: look("")
    onWidthChanged: if (!ready) look("")
    onHeightChanged: if (!ready) look("")
    onReset: look("")

    reader: function (px, py, hit) {
        if (mode !== "stress")
            return undefined
        return hit && hit.objectHit.objectName === "walls"
             ? TankHardware.readStress(hit.scenePosition.x, hit.scenePosition.y) : ""
    }

    // ---- the liquids ---------------------------------------------------------------
    Repeater3D {
        model: [{ key: "oxidiser", tone: "#4f8fe0" }, { key: "fuel", tone: "#e08a3c" }]
        Node {
            id: tank
            required property var modelData
            visible: root.mode === "expulsion"
            Model {
                castsShadows: false
                geometry: RFSolidGeometry { source: TankHardware.moving; part: tank.modelData.key + ":half" }
                materials: PrincipledMaterial { baseColor: tank.modelData.tone; metalness: 0; roughness: 0.25; vertexColorsEnabled: false; cullMode: Material.NoCulling }
            }
            Model {
                castsShadows: false
                geometry: RFSolidGeometry { source: TankHardware.moving; part: tank.modelData.key + ":cap" }
                materials: PrincipledMaterial { baseColor: tank.modelData.tone; metalness: 0; roughness: 0.6; vertexColorsEnabled: false; cullMode: Material.NoCulling }
            }
        }
    }

    // ---- the stress ----------------------------------------------------------------
    Node {
        visible: root.mode === "stress"
        Model {
            objectName: "walls"
            pickable: visible
            castsShadows: false
            geometry: RFSolidGeometry { source: TankHardware.moving; part: "stress" }
            materials: PrincipledMaterial { vertexColorsEnabled: true; metalness: 0; roughness: 0.55; cullMode: Material.NoCulling }
        }
        Repeater3D {                                 // the lines, plain
            model: TankHardware.parts
            Model {
                required property string partKey
                visible: /outlet|gas|feed/.test(partKey)
                castsShadows: false
                geometry: RFSolidGeometry { source: TankHardware.shapes; part: "part:" + partKey + ":whole" }
                materials: PrincipledMaterial { baseColor: "#8d949d"; metalness: 0; roughness: 0.6; vertexColorsEnabled: false; cullMode: Material.NoCulling }
            }
        }
    }
}
