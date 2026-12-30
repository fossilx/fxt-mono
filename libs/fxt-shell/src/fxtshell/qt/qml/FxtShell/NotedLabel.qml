import QtQuick

// Names that each have a softer note behind them: "lake (local) + prices (web)".
AppLabel {
    id: label
    property string prefix: ""
    property var parts: []                   // of {text, note}; the note can be empty
    readonly property color noteColor: Qt.alpha(label.color, 0.8)

    function plain(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/ (?= )/g, "&nbsp;") }
    textFormat: Text.StyledText
    text: plain(prefix) + parts.map(p => plain(p.text) + (p.note ? " <font color=\"" + noteColor + "\">(" + plain(p.note) + ")</font>" : "")).join(" + ")
}
