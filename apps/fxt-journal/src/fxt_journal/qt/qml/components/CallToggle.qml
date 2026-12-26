import QtQuick
import QtQuick.Controls.Basic

// A row call (spec 21): a segmented choice such as Weak / Neutral / Strong, saved per period.
// Click an option to choose it, click it again to clear. Read-only once the period is revealed.
Rectangle {
    id: root
    property var call: null                 // {key, options: [{value, label, tone}], title}
    property string periodId: ""
    property string value: ""
    property bool locked: false
    property bool compact: false
    signal pagesChanged()

    implicitWidth: segs.implicitWidth + 4
    implicitHeight: compact ? 20 : 24
    radius: 6
    color: Qt.alpha(theme.c.surface, 0.9)
    border.color: theme.c.border
    opacity: locked && value === "" ? 0.6 : 1

    function toneColor(tone) {
        return tone === "positive" ? theme.c.positive : tone === "negative" ? theme.c.negative : theme.c.textMuted
    }
    function choose(v) {
        if (locked) return
        const next = v === value ? "" : v
        const r = JSON.parse(session.setInput(periodId, call.key, next))
        if (!r.ok) { win.toast(r.error); return }
        value = r.data.inputs[call.key] || ""
        if (r.data.pages_changed) pagesChanged()
    }

    Row {
        id: segs
        anchors.centerIn: parent
        spacing: 1
        Repeater {
            model: root.call ? root.call.options : []
            delegate: AbstractButton {
                id: opt
                required property var modelData
                readonly property bool on: root.value === modelData.value
                objectName: "call-" + (root.call ? root.call.key : "") + "-" + modelData.value
                hoverEnabled: !root.locked
                focusPolicy: Qt.NoFocus
                implicitHeight: root.implicitHeight - 4
                implicitWidth: optText.implicitWidth + (root.compact ? 10 : 14)
                onClicked: root.choose(modelData.value)
                ToolTip.visible: hovered && root.call && root.call.title !== ""
                ToolTip.delay: 600
                ToolTip.text: root.locked ? "Locked after Reveal" : (root.call ? root.call.title : "")
                background: Rectangle {
                    radius: 4
                    color: opt.on ? Qt.alpha(root.toneColor(opt.modelData.tone), 0.18)
                         : opt.hovered ? theme.c.surfaceHover : "transparent"
                    border.color: opt.on ? Qt.alpha(root.toneColor(opt.modelData.tone), 0.7) : "transparent"
                }
                contentItem: AppLabel {
                    id: optText
                    text: opt.modelData.label
                    level: "caption"
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    color: opt.on ? root.toneColor(opt.modelData.tone) : theme.c.textFaint
                    font.weight: opt.on ? Font.DemiBold : Font.Normal
                }
            }
        }
    }
}
