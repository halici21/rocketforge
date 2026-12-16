import QtQuick
import RocketForge 1.0
import "../../theme"

/*
 * The one clock of a moving drawing. `value` counts mark spacings, modulo four:
 * a stream's marks use its fraction and a wheel turns once in four.
 *
 * It runs only while `shown` is true, playing, and the window is not minimised.
 * The motion setting decides the start; a press on Play or Pause wins from then
 * on (ENGINE_CONCEPT_ANIMATION.md 4.4).
 */
FrameAnimation {
    id: clock

    property bool shown: true
    property real value: 0.3
    readonly property bool playing: EngineAnimation.playChoice === "play"
                                    || (EngineAnimation.playChoice === "" && Motion.spatial)
    readonly property real turn: value * 90

    running: shown && playing
    onTriggered: {
        // A frame that comes late moves the marks no further than a tenth of a second.
        var next = value + Math.min(frameTime, 0.1) * EngineAnimation.markRate
        value = next >= 4 ? next - 4 : next
    }
}
