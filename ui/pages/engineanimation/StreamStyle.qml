import QtQuick
import "../../theme"

/*
 * How one kind of stream looks, the same in every drawing: its ink, its width
 * and its pattern. The marks differ as well, so nothing rests on colour alone.
 */
QtObject {
    function ink(kind) {
        switch (kind) {
        case "oxidiser": return Theme.series[0]
        case "fuel": return Theme.series[3]
        case "gas": return Theme.series[5]
        case "shaft": return Theme.series[2]
        }
        return Theme.textSecondary
    }
    function weight(kind) { return kind === "gas" ? 3 : kind === "heat" ? 1.5 : 2 }
    // In units of the line's width; the legend repeats it.
    function dash(kind) { return kind === "shaft" ? [4, 2] : kind === "heat" ? [1, 2] : [] }
}
