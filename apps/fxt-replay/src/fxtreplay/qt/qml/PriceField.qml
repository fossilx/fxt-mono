import QtQuick
import FxtShell

// A price that follows `value` until the user types; `committed` fires when they finish.
AppTextField {
    id: field
    property string value: ""
    signal committed(string text)
    mono: true
    text: value
    placeholderText: "none"
    onEditingFinished: {
        if (text !== value) committed(text)
        text = Qt.binding(() => field.value)
    }
}
