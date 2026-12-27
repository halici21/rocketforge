import QtQuick
import QtQuick3D
import RocketForge.Viewport3D 1.0
import "../../theme"

/*
 * RFSolidParts - the parts of one object, whole, cut in half, or as clear shells.
 *
 * `partModel` has the roles partKey, partName, partLift, partTone and partText; `shapes` gives
 * the mesh `<prefix><partKey>:<whole|half|cap|edges|half_edges>`.
 */
Node {
    id: root

    property var shapes
    property var partModel
    property string prefix: "part:"
    property bool cut: false
    property bool clear: false
    property real explode: 0
    property string selected: ""
    property var hiddenParts: ({})
    property bool pickable: true

    // The materials themselves, the same in both themes.
    readonly property var metals: ({
        steel: { tone: "#b4b1ab", rough: 0.38 }, copper: { tone: "#d08a62", rough: 0.32 },
        brass: { tone: "#d9c48c", rough: 0.28 }, bolt: { tone: "#585b61", rough: 0.42 },
        seal: { tone: "#17181a", rough: 0.70, plain: true }, oxidiser: { tone: "#3f78c9", rough: 0.30 },
        fuel: { tone: "#d9772b", rough: 0.30 }, skin: { tone: "#d5d8dc", rough: 0.42 },
        oxidiserTank: { tone: "#9db9dd", rough: 0.40 }, fuelTank: { tone: "#dfb993", rough: 0.40 },
        fin: { tone: "#8d949d", rough: 0.45 }, grain: { tone: "#6b5a4a", rough: 0.85, plain: true }
    })

    component Shape: RFSolidGeometry { source: root.shapes }

    Repeater3D {
        model: root.partModel
        Node {
            id: part
            required property string partKey
            required property string partName
            required property real partLift
            required property string partTone
            required property string partText
            readonly property var metal: root.metals[partTone] || root.metals.steel
            readonly property bool picked: root.selected === partKey
            objectName: "solidPart_" + partKey
            y: partLift * root.explode
            visible: root.hiddenParts[partKey] !== true

            PrincipledMaterial {
                id: skin
                baseColor: part.picked ? Qt.tint(part.metal.tone, Qt.alpha(Theme.accent, 0.6)) : part.metal.tone
                metalness: part.metal.plain ? 0 : 1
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
                pickable: root.pickable && visible
                visible: !root.clear && !root.cut
                geometry: Shape { part: root.prefix + part.partKey + ":whole" }
                materials: [skin]
            }
            Model {
                objectName: part.partKey
                pickable: root.pickable && visible
                visible: root.cut
                geometry: Shape { part: root.prefix + part.partKey + ":half" }
                materials: [skin]
            }
            Model {
                objectName: part.partKey
                pickable: root.pickable && visible
                visible: root.cut && capShape.filled
                geometry: Shape { id: capShape; part: root.prefix + part.partKey + ":cap" }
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
            Model {                              // a clear shell around what flows inside
                visible: root.clear
                castsShadows: false
                geometry: Shape { part: root.prefix + part.partKey + ":whole" }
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
                geometry: Shape { part: root.prefix + part.partKey + ":edges" }
                materials: [edge]
            }
            Model {
                visible: root.cut
                castsShadows: false
                geometry: Shape { part: root.prefix + part.partKey + ":half_edges" }
                materials: [edge]
            }
        }
    }
}
