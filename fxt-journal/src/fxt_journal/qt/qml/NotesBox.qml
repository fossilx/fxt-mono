import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtJournal
import "components"

// Notes cell (spec 50), modeled on JupyterLab Markdown cells:
//   command mode  – the cell has focus (accent border) and shows the rendered note;
//                   Enter (or double-click) starts editing.
//   edit mode     – Markdown source with syntax highlighting; Ctrl+Enter or Esc renders it and returns
//                   to command mode. Autosaves ~0.5 s after typing stops and when editing ends.
// Ctrl+E (handled by the period page) moves focus between a panel and its notes cell; see focusPair.
Rectangle {
    id: box
    property string title: "Notes"
    property string text: ""
    property string placeholder: ""
    property bool editing: false
    property string editedAfterReveal: ""      // ISO time; shows a small marker when set
    property bool markEdits: false             // analysis notes after Reveal: edits set the marker
    property string focusPair: ""              // "<row id>/<side>": the panel this cell belongs to
    property string periodId: ""               // the note's period ("" = session notes): resolves links
    readonly property string focusRole: "notes"
    readonly property bool cellFocused: box.activeFocus || area.activeFocus
    signal edited(string text)

    function commit() {
        saveTimer.stop()
        if (area.text !== box.text) {
            box.text = area.text
            box.edited(area.text)
            if (box.markEdits) box.editedAfterReveal = new Date().toISOString()
        }
    }
    function startEdit() {
        if (area.text !== box.text) area.text = box.text
        box.editing = true
        area.forceActiveFocus()
        area.cursorPosition = area.length
    }
    function stopEdit(keepFocus) {
        tagPopup.close()
        commit()
        box.editing = false
        if (keepFocus) box.forceActiveFocus()
    }
    function takeFocus() { box.forceActiveFocus() }          // command mode
    // Flip a task checkbox from the rendered view (saves like an edit).
    property int lastCursor: -1                // where a pin goes when this was the last cell edited
    // Insert a link (e.g. a pin) at the last cursor position and select its label to overwrite.
    function insertSnippet(md) {
        if (!editing) startEdit()
        let pos = lastCursor >= 0 ? Math.min(lastCursor, area.length) : area.length
        const prev = pos > 0 ? area.text.charAt(pos - 1) : ""
        const pre = prev !== "" && !/\s/.test(prev) ? " " : ""
        area.insert(pos, pre + md)
        pos += pre.length
        area.forceActiveFocus()
        area.select(pos + 1, pos + md.indexOf("]("))
        saveTimer.restart()
        win.lastNotesBox = box
    }
    function toggleTask(line) {
        const next = markdown.toggleTask(box.text, line)
        if (next === box.text) return
        area.text = next
        commit()
    }
    function followLink(link) {
        if (link.startsWith("task:")) toggleTask(parseInt(link.slice(5)))
        else if (/^(https?|mailto):/i.test(link)) Qt.openUrlExternally(link)
        else if (link.startsWith("#")) return                          // footnote anchors
        else markdown.follow(link, box.periodId)
    }
    function screenSlug() {
        const i = session.isOpen ? JSON.parse(session.infoJson) : null
        return i ? i.slug : ""
    }
    function linkTip(link) {
        if (!link) return ""
        if (link.startsWith("task:")) return "Toggle"
        if (link.startsWith("tag:")) return "Notes tagged #" + link.slice(4)
        if (link.startsWith("period:")) return "Open period " + link.slice(7).split("#")[0]
        if (link.startsWith("pin:")) return "Go to the pinned panel"
        if (link.startsWith("fxt:")) return "Go to " + (link.startsWith("fxt://") ? link : "fxt://" + screenSlug() + link.slice(4))
        if (link.startsWith("locked:")) return "This period hasn't been analyzed yet"
        if (link.startsWith("broken:")) return "Broken link: " + link.slice(7)
        return link
    }
    function leave() { if (box.editing) stopEdit(false) }   // used when Ctrl+E moves focus away

    activeFocusOnTab: true
    color: theme.c.surface
    radius: theme.radius.md
    border.width: box.cellFocused ? 2 : 1
    border.color: box.cellFocused ? theme.c.accent : theme.c.border
    onTextChanged: if (!area.activeFocus && area.text !== text) area.text = text

    Keys.onPressed: event => {
        if (!box.editing && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) {
            box.startEdit()
            event.accepted = true
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: box.border.width
        spacing: 0

        // ---- header
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 10
            Layout.rightMargin: 4
            Layout.preferredHeight: 28
            spacing: 6
            AppLabel { text: box.title; level: "caption" }
            AppLabel {
                Layout.fillWidth: true
                visible: box.cellFocused
                text: box.editing ? "editing · " + platform.primaryModifier + "+Enter to finish"
                                  : "Enter to edit · " + platform.primaryModifier + "+E to panel"
                level: "caption"
                color: theme.c.textFaint
                elide: Text.ElideRight
            }
            Item { Layout.fillWidth: true; visible: !box.cellFocused }
            AppLabel {
                visible: box.editedAfterReveal !== ""
                text: "edited after reveal"
                level: "caption"
                color: theme.c.warning
                ToolTip.visible: markerHover.hovered
                ToolTip.text: "Last edited " + new Date(box.editedAfterReveal).toLocaleString()
                HoverHandler { id: markerHover }
            }
            IconButton {
                iconName: box.editing ? "eye" : "pencil"
                iconSize: 14
                tip: box.editing ? "Finish editing (" + platform.primaryModifier + "+Enter)" : "Edit (Enter)"
                onClicked: box.editing ? box.stopEdit(true) : box.startEdit()
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: theme.c.border }

        // ---- edit mode: source editor (TextArea.flickable fills the view and keeps the cursor visible)
        Flickable {
            id: sourceView
            visible: box.editing
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            TextArea.flickable: TextArea {
                id: area
                text: box.text
                textFormat: TextEdit.PlainText
                placeholderText: box.placeholder
                placeholderTextColor: theme.c.textFaint
                color: theme.c.text
                selectionColor: theme.c.accent
                selectedTextColor: theme.c.accentText
                wrapMode: TextEdit.Wrap
                font.family: theme.fonts.mono
                font.pointSize: theme.fonts.monoSize
                font.features: theme.fonts.ligatures ? ({}) : ({ "calt": 0, "liga": 0 })
                padding: 10
                background: null
                persistentSelection: true
                activeFocusOnTab: false            // Tab indents while editing; cells are tabbed to in command mode

                onTextChanged: if (activeFocus) { saveTimer.restart(); box.updateTagQuery(); box.updateLinkQuery() }
                onCursorPositionChanged: {
                    box.updateTagQuery(); box.updateLinkQuery()
                    if (activeFocus) box.lastCursor = cursorPosition
                }
                onActiveFocusChanged: {
                    if (activeFocus) win.lastNotesBox = box
                    if (!activeFocus) {
                        box.commit()
                        tagPopup.close()
                        linkPopup.close()
                        if (!box.activeFocus) box.editing = false      // focus left the cell: show it rendered
                    }
                }

                Keys.onPressed: event => box.handleKey(event)

                // Ctrl+click follows a link, pin or #tag in the source (spec 50)
                TapHandler {
                    acceptedModifiers: Qt.ControlModifier
                    onTapped: point => box.followAt(area.positionAt(point.position.x, point.position.y))
                }
            }
        }
        MarkdownHighlighter {
            document: area.textDocument
            colors: theme.c
            monoFamily: theme.fonts.mono
            baseSize: theme.fonts.monoSize
        }

        // ---- command mode: rendered view
        ScrollView {
            id: renderedView
            visible: !box.editing
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            TextEdit {
                id: rendered
                width: renderedView.availableWidth
                height: Math.max(implicitHeight, renderedView.availableHeight)
                padding: 10
                readOnly: true
                activeFocusOnPress: false          // clicks select the cell, not this text
                textFormat: box.text !== "" ? TextEdit.RichText : TextEdit.PlainText
                // Rendered in Python (app/markdown_html.py); `markdown.version` re-renders on theme
                // or period changes. Only computed while the cell shows its rendered view.
                text: box.text === "" ? (box.placeholder || "No notes")
                      : (!box.editing ? markdown.render(box.text, box.periodId, markdown.version) : "")
                wrapMode: TextEdit.Wrap
                color: box.text !== "" ? theme.c.text : theme.c.textFaint
                font.family: box.text !== "" ? theme.fonts.ui : theme.fonts.mono
                font.pointSize: box.text !== "" ? theme.fonts.uiSize : theme.fonts.monoSize
                onLinkActivated: link => box.followLink(link)
                HoverHandler { cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
                // Own tooltip instance: the shared attached one could show up empty when another
                // item (e.g. the summary grid cell under the panel dialog) used it at the same time.
                ToolTip {
                    readonly property string tipText: box.linkTip(rendered.hoveredLink)
                    visible: tipText !== ""
                    delay: 500
                    text: tipText
                }
                TapHandler {
                    // single click selects the cell (or starts editing an empty one); double-click edits
                    onTapped: if (!parent.hoveredLink) { if (box.text === "") box.startEdit(); else box.takeFocus() }
                    onDoubleTapped: if (!parent.hoveredLink) box.startEdit()
                }
            }
        }
    }

    Timer { id: saveTimer; interval: 500; onTriggered: box.commit() }

    // ------------------------------------------------------------------ editing helpers
    function lineBounds(pos) {
        const t = area.text
        const start = t.lastIndexOf("\n", pos - 1) + 1
        let end = t.indexOf("\n", pos)
        if (end < 0) end = t.length
        return { start: start, end: end, text: t.slice(start, end) }
    }

    function wrapSelection(marker) {
        const a = area.selectionStart, b = area.selectionEnd
        if (a === b) {
            area.insert(a, marker + marker)
            area.cursorPosition = a + marker.length
            return
        }
        const sel = area.text.slice(a, b)
        area.remove(a, b)
        area.insert(a, marker + sel + marker)
        area.select(a + marker.length, b + marker.length)
    }

    function continueList() {
        const pos = area.cursorPosition
        const line = lineBounds(pos)
        const before = area.text.slice(line.start, pos)
        const m = before.match(/^(\s*)([-*+]|(\d+)([.)]))(\s+)(\[[ xX]\]\s+)?(.*)$/)
        const q = before.match(/^(\s*>+\s?)(.*)$/)
        if (m) {
            if (m[7].trim() === "" && pos === line.end) {        // empty item: end the list
                area.remove(line.start, line.end)
                return true
            }
            let marker = m[2]
            if (m[3] !== undefined) marker = (parseInt(m[3]) + 1) + m[4]
            const task = m[6] ? "[ ] " : ""
            area.insert(pos, "\n" + m[1] + marker + m[5] + task)
            return true
        }
        if (q) {
            if (q[2].trim() === "" && pos === line.end) {
                area.remove(line.start, line.end)
                return true
            }
            area.insert(pos, "\n" + q[1])
            return true
        }
        return false
    }

    function indentLine(outdent) {
        const line = lineBounds(area.cursorPosition)
        const isList = /^\s*([-*+]|\d+[.)])\s/.test(line.text)
        if (!isList && !outdent) {
            area.insert(area.cursorPosition, "    ")
            return
        }
        if (outdent) {
            const n = Math.min(4, line.text.length - line.text.trimStart().length)
            if (n > 0) area.remove(line.start, line.start + n)
        } else {
            area.insert(line.start, "    ")
        }
    }

    function handleKey(event) {
        const ctrl = event.modifiers & Qt.ControlModifier
        if (linkPopup.visible) {
            if (event.key === Qt.Key_Down) { linkList.incrementCurrentIndex(); event.accepted = true; return }
            if (event.key === Qt.Key_Up) { linkList.decrementCurrentIndex(); event.accepted = true; return }
            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                acceptLink(linkList.currentIndex, false); event.accepted = true; return
            }
            if (event.key === Qt.Key_Tab) { acceptLink(linkList.currentIndex, true); event.accepted = true; return }
            if (event.key === Qt.Key_Backspace && linkMode === "parts") {
                linkMode = "periods"; updateLinkQuery(); event.accepted = true; return
            }
            if (event.key === Qt.Key_Escape) { linkPopup.close(); linkMode = "periods"; event.accepted = true; return }
        }
        if (tagPopup.visible) {
            if (event.key === Qt.Key_Down) { tagList.incrementCurrentIndex(); event.accepted = true; return }
            if (event.key === Qt.Key_Up) { tagList.decrementCurrentIndex(); event.accepted = true; return }
            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Tab) {
                acceptTag(tagList.currentIndex); event.accepted = true; return
            }
            if (event.key === Qt.Key_Escape) { tagPopup.close(); event.accepted = true; return }
        }
        if (ctrl && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) { box.stopEdit(true); event.accepted = true; return }
        if (event.key === Qt.Key_Escape) { box.stopEdit(true); event.accepted = true; return }
        if (ctrl && event.key === Qt.Key_B) { wrapSelection("**"); event.accepted = true; return }
        if (ctrl && event.key === Qt.Key_I) { wrapSelection("*"); event.accepted = true; return }
        if (ctrl && event.key === Qt.Key_QuoteLeft) { wrapSelection("`"); event.accepted = true; return }
        if (!ctrl && event.key === Qt.Key_QuoteLeft && area.selectionStart !== area.selectionEnd) {
            wrapSelection("`"); event.accepted = true; return
        }
        if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier)) {
            if (continueList()) { event.accepted = true; return }
        }
        if (event.key === Qt.Key_Tab) { indentLine(false); event.accepted = true; return }
        if (event.key === Qt.Key_Backtab) { indentLine(true); event.accepted = true; return }
    }

    // ------------------------------------------------------------------ [[ period link picker (spec 50)
    property var linkItems: []
    property int linkStart: -1
    property string linkMode: "periods"         // "periods" → Tab → "parts" (pages and rows of one period)
    property var linkPeriod: null

    function updateLinkQuery() {
        if (!area.activeFocus || !box.editing) { linkPopup.close(); return }
        if (linkMode === "parts" && linkPopup.visible) return
        const pos = area.cursorPosition
        const before = area.text.slice(Math.max(0, pos - 80), pos)
        const m = before.match(/\[\[([^\[\]\n]*)$/)
        if (!m) { linkPopup.close(); return }
        linkStart = pos - m[0].length
        const r = JSON.parse(session.linkTargets(m[1], box.periodId))
        linkItems = r.ok ? r.data : []
        linkMode = "periods"
        const rect = area.cursorRectangle
        const p = area.mapToItem(box, rect.x, rect.y + rect.height)
        linkPopup.x = Math.min(Math.max(0, p.x - 12), Math.max(0, box.width - linkPopup.width))
        linkPopup.y = p.y + 4
        linkList.currentIndex = 0
        linkPopup.open()
    }
    function acceptLink(index, toParts) {
        const it = linkItems[index]
        if (!it) return
        if (linkMode === "periods" && toParts) {
            const r = JSON.parse(session.linkTargetParts(it.period_id, box.periodId))
            if (!r.ok) { win.toast(r.error); return }
            linkPeriod = it
            linkMode = "parts"
            linkItems = r.data
            linkList.currentIndex = 0
            return
        }
        insertLink(it.markdown)
    }
    function insertLink(md) {
        const pos = area.cursorPosition
        linkPopup.close()
        linkMode = "periods"
        area.remove(linkStart, pos)
        area.insert(linkStart, md)
        area.select(linkStart + 1, linkStart + md.indexOf("]("))     // the label, ready to overwrite
    }

    // Ctrl+click in the source: follow the link, pin, URL or #tag under the cursor.
    function followAt(pos) {
        const text = area.text
        const start = text.lastIndexOf("\n", pos - 1) + 1
        let end = text.indexOf("\n", pos)
        if (end < 0) end = text.length
        const line = text.slice(start, end)
        const at = pos - start
        const patterns = [
            { re: /\[(?:[^\[\]\\]|\\.)*\]\(\s*([^)\s]+)\s*\)/g, url: m => m[1] },
            { re: /https?:\/\/[^\s<>()]+/g, url: m => m[0] },
            { re: /(^|[^\w#&À-￿])#([\wÀ-￿][\wÀ-￿\/-]*)/g, url: m => "tag:" + m[2].replace(/[\/-]+$/, "").toLowerCase() },
        ]
        for (const p of patterns) {
            let m
            while ((m = p.re.exec(line)) !== null) {
                if (at >= m.index && at <= m.index + m[0].length) { box.followLink(p.url(m)); return true }
            }
        }
        return false
    }

    Popup {
        id: linkPopup
        width: 340
        padding: 4
        focus: false
        closePolicy: Popup.CloseOnPressOutside
        background: Rectangle { radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
        contentItem: ColumnLayout {
            spacing: 2
            AppLabel {
                Layout.fillWidth: true
                Layout.margins: 6
                Layout.bottomMargin: 2
                level: "caption"
                wrapMode: Text.Wrap
                text: box.linkMode === "parts"
                      ? (box.linkPeriod ? box.linkPeriod.label : "") + " — pick a page or row · Enter inserts · ⌫ back"
                      : box.linkItems.length ? "Link to a period · Enter inserts · Tab picks a page or row"
                      : "No analyzed periods match. Links can only point at periods you've analyzed."
            }
            ListView {
                id: linkList
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(contentHeight, 300)
                clip: true
                model: box.linkItems
                delegate: AbstractButton {
                    id: linkItem
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    implicitHeight: 28
                    hoverEnabled: true
                    focusPolicy: Qt.NoFocus
                    onClicked: box.acceptLink(index, false)
                    background: Rectangle {
                        radius: theme.radius.sm
                        color: linkItem.index === linkList.currentIndex || linkItem.hovered ? theme.c.surfaceHover : "transparent"
                    }
                    contentItem: RowLayout {
                        spacing: 6
                        Icon {
                            Layout.leftMargin: 8
                            name: box.linkMode === "parts" ? (linkItem.modelData.kind === "page" ? "page" : "chart-row")
                                  : linkItem.modelData.bookmarked ? "star" : "calendar"
                            filled: box.linkMode !== "parts" && !!linkItem.modelData.bookmarked
                            size: 14
                            color: box.linkMode !== "parts" && linkItem.modelData.bookmarked ? theme.c.warning : theme.c.textMuted
                        }
                        AppLabel {
                            Layout.fillWidth: true
                            Layout.leftMargin: box.linkMode === "parts" && linkItem.modelData.kind === "row" ? 12 : 0
                            text: (box.linkMode === "parts" ? linkItem.modelData.title : linkItem.modelData.label) || ""
                            elide: Text.ElideRight
                        }
                        AppLabel {
                            Layout.rightMargin: 8
                            text: (box.linkMode === "parts" ? linkItem.modelData.id
                                  : linkItem.modelData.period_id + (linkItem.modelData.status === "analyzed" ? " · analyzed" : "")) || ""
                            level: "faint"
                            font.family: theme.fonts.mono
                            font.pointSize: theme.fonts.monoSize * 0.85
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------ tag autocomplete
    property var allTags: []
    property var tagMatches: []
    property int tagStart: -1

    function updateTagQuery() {
        if (!area.activeFocus || !box.editing) { tagPopup.close(); return }
        const pos = area.cursorPosition
        const before = area.text.slice(Math.max(0, pos - 64), pos)
        const m = before.match(/(?:^|[^\w#&À-￿])#([\wÀ-￿][\wÀ-￿\/-]*)$/)
        if (!m) { tagPopup.close(); return }
        const prefix = m[1].toLowerCase()
        if (!tagPopup.visible) {
            const r = JSON.parse(session.tags())
            allTags = r.ok ? r.data : []
        }
        tagMatches = allTags.filter(t => t.tag.startsWith(prefix) && t.tag !== prefix).slice(0, 8)
        tagStart = pos - m[1].length
        if (tagMatches.length === 0) { tagPopup.close(); return }
        const rect = area.cursorRectangle
        const p = area.mapToItem(box, rect.x, rect.y + rect.height)
        tagPopup.x = Math.min(Math.max(0, p.x - 12), box.width - tagPopup.width)
        tagPopup.y = p.y + 4
        tagList.currentIndex = 0
        tagPopup.open()
    }
    function acceptTag(index) {
        const t = tagMatches[index]
        if (!t) return
        const pos = area.cursorPosition
        area.remove(tagStart, pos)
        area.insert(tagStart, t.display + " ")
        tagPopup.close()
    }

    Popup {
        id: tagPopup
        width: 220
        padding: 4
        focus: false
        closePolicy: Popup.CloseOnPressOutside
        background: Rectangle { radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
        contentItem: ListView {
            id: tagList
            implicitHeight: contentHeight
            model: box.tagMatches
            clip: true
            delegate: AbstractButton {
                id: tagItem
                required property var modelData
                required property int index
                width: ListView.view.width
                implicitHeight: 26
                hoverEnabled: true
                onClicked: box.acceptTag(index)
                background: Rectangle {
                    radius: theme.radius.sm
                    color: tagItem.index === tagList.currentIndex || tagItem.hovered ? theme.c.surfaceHover : "transparent"
                }
                contentItem: RowLayout {
                    AppLabel {
                        text: "#" + tagItem.modelData.display
                        color: theme.c.accent
                        font.family: theme.fonts.mono
                        Layout.leftMargin: 8
                        Layout.fillWidth: true
                    }
                    AppLabel { text: tagItem.modelData.count; level: "faint"; Layout.rightMargin: 8 }
                }
            }
        }
    }
}
