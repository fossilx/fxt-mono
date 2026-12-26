import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

// Installed plugins (spec 60): state, source, contributions, enable switch.
ColumnLayout {
    id: list
    spacing: 8
    property var settingsSections: []          // section dicts, for "Settings" links
    signal openSection(string id)

    Repeater {
        model: plugins.statuses
        delegate: Rectangle {
            id: pcard
            required property var modelData
            readonly property bool bundled: modelData.source === "bundled"
            Layout.fillWidth: true
            implicitHeight: pcol.implicitHeight + 16
            radius: theme.radius.md
            color: theme.c.surfaceAlt
            border.color: modelData.state === "error" ? theme.c.negative : theme.c.border
            ColumnLayout {
                id: pcol
                x: 10; y: 8
                width: parent.width - 20
                spacing: 3
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    AppLabel { text: pcard.modelData.name; font.weight: Font.DemiBold }
                    AppLabel { text: pcard.modelData.version; level: "faint"; font.family: theme.fonts.mono }
                    Rectangle {
                        radius: height / 2
                        implicitHeight: stateLabel.implicitHeight + 4
                        implicitWidth: stateLabel.implicitWidth + 12
                        color: pcard.modelData.state === "loaded" ? theme.c.accentSoft : "transparent"
                        border.color: pcard.modelData.state === "loaded" ? "transparent"
                                      : pcard.modelData.state === "error" ? theme.c.negative : theme.c.border
                        AppLabel {
                            id: stateLabel
                            anchors.centerIn: parent
                            text: pcard.modelData.state + (pcard.bundled ? " · bundled" : pcard.modelData.source === "folder" ? " · folder" : " · package")
                            level: "caption"
                            color: pcard.modelData.state === "loaded" ? theme.c.accent
                                   : pcard.modelData.state === "error" ? theme.c.negative : theme.c.textMuted
                        }
                    }
                    Item { Layout.fillWidth: true }
                    AppButton {
                        readonly property var target: list.settingsSections.find(s => s.owner === pcard.modelData.id)
                        visible: !!target && pcard.modelData.state === "loaded"
                        text: "Settings"
                        subtle: true
                        onClicked: list.openSection(target.id)
                    }
                    AppSwitch {
                        visible: !pcard.bundled || pcard.modelData.id !== "core-panels"
                        checked: pcard.modelData.enabled
                        onToggled: plugins.setEnabled(pcard.modelData.id, checked)
                    }
                }
                AppLabel {
                    visible: text !== ""
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    level: "muted"
                    text: pcard.modelData.description
                }
                AppLabel {
                    visible: text !== ""
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    level: "faint"
                    text: [pcard.modelData.strategies.length ? "Strategies: " + pcard.modelData.strategies.join(", ") : "",
                           pcard.modelData.panel_types.length ? "Panel types: " + pcard.modelData.panel_types.join(", ") : "",
                           (pcard.modelData.source_types || []).length ? "Data sources: " + pcard.modelData.source_types.join(", ") : "",
                           Object.keys(pcard.modelData.requires).length
                               ? "Requires: " + Object.keys(pcard.modelData.requires).map(k => k + " " + pcard.modelData.requires[k]).join(", ") : ""]
                          .filter(x => x).join("   ·   ")
                }
                AppLabel {
                    visible: pcard.modelData.reason !== ""
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    color: pcard.modelData.state === "error" ? theme.c.negative : theme.c.warning
                    text: pcard.modelData.reason
                }
            }
        }
    }
    AppLabel {
        visible: plugins.restartNeeded
        Layout.fillWidth: true
        level: "faint"
        text: "Plugin changes take effect after a restart."
    }
}
