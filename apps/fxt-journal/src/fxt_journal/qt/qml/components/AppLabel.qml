import QtQuick

// Theme-aware text. `level`: "body" | "muted" | "faint" | "title" | "heading" | "caption"
Text {
    property string level: "body"
    font.family: theme.fonts.ui
    font.pointSize: level === "title" ? theme.fonts.uiSize * 1.9
                  : level === "heading" ? theme.fonts.uiSize * 1.25
                  : level === "caption" ? theme.fonts.uiSize * 0.88
                  : theme.fonts.uiSize
    font.weight: level === "title" || level === "heading" ? Font.DemiBold : Font.Normal
    color: level === "muted" || level === "caption" ? theme.c.textMuted
         : level === "faint" ? theme.c.textFaint : theme.c.text
    elide: Text.ElideRight
}
