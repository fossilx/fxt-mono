import QtQuick
import QtQuick.Controls.Basic

// One menu of an AppMenuBar, a nested menu, or a context menu (`popup()`).
Menu {
    id: menu
    padding: 5
    overlap: 4
    // as wide as its widest entry
    implicitWidth: {
        let w = 180
        for (let i = 0; i < count; i++) {
            const item = itemAt(i)
            if (item) w = Math.max(w, item.implicitWidth)
        }
        return Math.ceil(w) + leftPadding + rightPadding
    }
    delegate: AppMenuItem {}
    background: Rectangle {
        radius: theme.radius.md
        color: theme.c.surface
        border.color: theme.c.borderStrong
    }
}
