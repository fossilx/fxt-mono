import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

Rectangle {
    id: screen
    color: theme.c.bg

    property var view: null
    property var periods: []
    property bool notesOpen: false
    property string openedSid: ""
    // bookmark state kept outside `view` so toggling it doesn't rebuild the rows (and reload charts)
    property bool bookmarked: false
    property string bookmarkLabel: ""
    property var bookmarkList: []
    readonly property var info: session.isOpen ? JSON.parse(session.infoJson) : null
    readonly property var reachable: periods.filter(p => p.reachable)
    readonly property int reachIndex: view ? reachable.findIndex(p => p.id === view.id) : -1

    // ---- address, highlights, history (spec 07)
    readonly property string slug: info ? info.slug : ""
    property var currentHighlights: []          // resolved highlight dicts (row, side, marker, x, x2, y, raw)
    readonly property string currentAddress: !view || !slug ? ""
        : "fxt://" + slug + "/" + view.id + (currentPage ? "/" + currentPage : "")
          + (currentHighlights.length ? "?" + currentHighlights.map(h => "hl=" + h.raw).join("&") : "")
    function highlightsFor(rowId) { return currentHighlights.filter(h => h.row === rowId) }
    property var navHistory: []                 // [{ address, y }]
    property int navIndex: -1
    property bool restoringHistory: false
    property bool navigating: false             // a navigate() is applying its period/page/highlights
    property string pendingAddress: ""          // to apply after another session opens
    property bool replaceHistory: false         // the next address replaces the current entry (clearing highlights)
    onCurrentAddressChanged: if (currentAddress) Qt.callLater(recordHistory)
    function recordHistory() {
        const addr = currentAddress
        if (!addr || restoringHistory) return
        if (navIndex >= 0 && navHistory[navIndex].address === addr) return
        if (replaceHistory && navIndex >= 0) {
            replaceHistory = false
            navHistory[navIndex].address = addr
            navHistory = navHistory.slice()
            return
        }
        navHistory = navHistory.slice(0, navIndex + 1).concat([{ address: addr, y: 0 }]).slice(-100)
        navIndex = navHistory.length - 1
    }
    function rememberScroll() {
        if (navIndex >= 0 && navHistory[navIndex].address === currentAddress) navHistory[navIndex].y = flick.contentY
    }
    function historyStep(d) {
        const i = navIndex + d
        if (i < 0 || i >= navHistory.length) return
        rememberScroll()
        const entry = navHistory[i]
        restoringHistory = true
        navIndex = i
        const ok = navigate(entry.address, "", "nav", entry.y)
        Qt.callLater(() => { restoringHistory = false })
        if (!ok) navIndex = i - d
    }
    // Go to an address (address bar, bookmarks, links in notes). mode "link" applies the link rule.
    // Returns false when it couldn't (the reason is shown as a toast).
    function navigate(text, contextPeriod, mode, scrollY) {
        if (!text) return false
        const r = JSON.parse(session.resolveAddress(text, contextPeriod || "", mode || "nav"))
        if (!r.ok) { win.toast(r.error); return false }
        const a = r.data
        if (a.open_session) {                    // another session: open it, then come back here
            pendingAddress = a.absolute
            const o = JSON.parse(session.open(a.open_session))
            if (!o.ok) { pendingAddress = ""; win.toast(o.error); return false }
            return true
        }
        if (view && !restoringHistory) rememberScroll()
        navigating = true
        if (!view || view.id !== a.period_id) load(a.period_id)
        if (a.page && a.page !== currentPage) showPage(a.page)
        navigating = false
        currentHighlights = a.highlights
        for (const w of a.warnings) win.toast(w)
        if (scrollY !== undefined && scrollY !== null) {
            Qt.callLater(() => { flick.contentY = Math.max(0, Math.min(scrollY, flick.contentHeight - flick.height)) })
        } else if (a.highlights.length) {
            const first = a.highlights[0]
            Qt.callLater(scrollToRow, first.row, first.side || "")
        }
        return true
    }
    function clearHighlights() {
        if (!currentHighlights.length) return
        replaceHistory = true
        currentHighlights = []
    }

    // ---- pages of the period (spec 06)
    property string currentPage: ""
    property bool sidebarCollapsed: false
    property var collapsedSections: []
    readonly property var pageList: view ? view.pages.filter(p => p.kind !== "reveal" || view.phase === "reveal") : []
    readonly property var currentInfo: view ? (view.pages.find(p => p.id === currentPage) || null) : null
    readonly property bool onRevealPage: currentPage === "reveal"
    function rowsOf(pageId) { return view ? view.rows.filter(r => r.page === pageId) : [] }
    function rowById(rowId) { return view ? (view.rows.find(r => r.id === rowId) || null) : null }
    function showPage(pageId) {
        if (!view || pageId === currentPage) return
        if (!navigating) currentHighlights = []
        const r = JSON.parse(session.setPage(view.id, pageId))
        if (!r.ok) { win.toast(r.error); return }
        load(view.id)                     // fresh view: notes/drawings edited on other pages show up here
    }
    function stepPage(delta) {
        const ids = pageList.map(p => p.id)
        const i = ids.indexOf(currentPage) + delta
        if (i >= 0 && i < ids.length) showPage(ids[i])
    }
    // the pre-reveal page after the current one (null on the summary or after reveal)
    readonly property var nextPage: {
        if (!view || view.phase !== "analysis") return null
        const pre = view.pages.filter(p => p.kind !== "reveal")
        const i = pre.findIndex(p => p.id === currentPage)
        return i >= 0 && i < pre.length - 1 ? pre[i + 1] : null
    }
    // primary action: "Next: page" → "Reveal" → "Next period" (or back to the reveal page)
    readonly property string primaryKind: {
        if (!view) return ""
        if (view.phase === "analysis") return nextPage ? "page" : (view.is_current ? "reveal" : "")
        if (!onRevealPage) return "toReveal"
        return view.is_current ? "next" : ""
    }
    readonly property string primaryText: primaryKind === "page" ? "Next: " + nextPage.title + "  ▶"
                                        : primaryKind === "reveal" ? "Reveal  ▶"
                                        : primaryKind === "toReveal" ? "Go to reveal  ▶"
                                        : primaryKind === "next" ? "Next period  ▶" : ""
    function primaryAction() {
        if (primaryKind === "page") showPage(nextPage.id)
        else if (primaryKind === "reveal") doReveal()
        else if (primaryKind === "toReveal") showPage("reveal")
        else if (primaryKind === "next") doNext()
    }
    readonly property bool earlyReveal: view !== null && view.phase === "analysis" && view.is_current
                                        && view.allow_early_reveal && primaryKind === "page"
    function copyLink(target) {
        const r = JSON.parse(session.copyLink(view.id, target || ""))
        win.toast(r.ok ? "Link copied: paste it into any note" : r.error)
    }
    function setSidebarCollapsed(on) {
        sidebarCollapsed = on
        session.setUi("sidebar_collapsed", JSON.stringify(on))
    }
    function toggleSection(id) {
        collapsedSections = collapsedSections.indexOf(id) >= 0 ? collapsedSections.filter(x => x !== id)
                                                               : collapsedSections.concat([id])
        session.setUi("reveal_sections_collapsed", JSON.stringify(collapsedSections))
    }
    function findRow(item, rowId) {
        if (!item) return null
        if (item.isPanelRow && item.row && item.row.id === rowId && item.visible) return item
        for (let i = 0; i < item.children.length; ++i) {
            const hit = findRow(item.children[i], rowId)
            if (hit) return hit
        }
        return null
    }
    function scrollToItem(item) {
        Qt.callLater(() => {
            const y = item.mapToItem(flick.contentItem, 0, 0).y - 12
            flick.contentY = Math.max(0, Math.min(y, flick.contentHeight - flick.height))
        })
    }

    // ---- links in notes (spec 50, 07): addresses and legacy period:/pin: links; tags
    function followLink(url, contextPeriod) {
        if (url.startsWith("tag:")) { noteResults.showTag(url.slice(4)); return }
        if (url.startsWith("locked:")) { win.toast("This period hasn't been analyzed yet"); return }
        if (url.startsWith("broken:")) { win.toast("This link points to a period, page or row that doesn't exist"); return }
        if (url.startsWith("fxt:") || url.startsWith("period:") || url.startsWith("pin:"))
            navigate(url, contextPeriod, "link")
    }
    // `target` is a row id or a page id (they share one namespace, spec 06)
    function goTo(pid, target, side) {
        if (!pid) return
        navigate("fxt:/" + pid + (target ? "?hl=panel/" + target + (side ? ":" + side : "") : ""), "", "nav")
    }
    function scrollToRow(rowId, side) {
        const item = findRow(flick.contentItem, rowId)
        if (!item) return
        if (item.collapsed) { item.collapsed = false; item.saveLayout({ collapsed: false }) }
        if (side === "analysis" && item.revealPhase && item.analysisCollapsed) {
            item.analysisCollapsed = false
            item.saveLayout({ analysis_collapsed: false })
        }
        scrollToItem(item)
    }
    Connections {
        target: markdown
        function onLinkRequested(url, contextPeriod) { screen.followLink(url, contextPeriod) }
        function onPinRequested(json) { screen.insertPin(JSON.parse(json)) }
    }

    // A panel asked for a pin: put it into the last notes cell you edited, else this panel's own
    // notes; "copy" puts it on the clipboard instead (spec 50).
    function insertPin(pin) {
        let box = win.lastNotesBox
        if (!box || !box.visible) {
            const pair = pin.row + "/" + pin.side
            box = findPaired(flick.contentItem, pair, "notes") || findPaired(Overlay.overlay, pair, "notes")
        }
        const notePeriod = pin.copy ? "" : (box ? box.periodId : "")
        const r = JSON.parse(session.pinLink(pin.period, pin.row, pin.side,
                                             JSON.stringify({ x: pin.x, x2: pin.x2, y: pin.y, note_period: notePeriod })))
        if (!r.ok) { win.toast(r.error); return }
        if (pin.copy || !box) {
            session.copyText(r.data.markdown)
            win.toast(pin.copy ? "Pin copied: paste it into any note" : "No notes cell to pin into, so the pin was copied")
            return
        }
        box.insertSnippet(r.data.markdown)
        win.toast("Pinned into " + (box.title || "notes") + ": type to rename it")
    }

    function refreshPeriods() {
        const r = JSON.parse(session.periods())
        periods = r.ok ? r.data : []
    }
    function load(pid) {
        const r = JSON.parse(session.loadPeriod(pid))
        if (!r.ok) { win.toast(r.error); return }
        const samePage = view && view.id === r.data.id && currentPage === r.data.current_page
        if (!navigating && !samePage) currentHighlights = []
        view = r.data
        currentPage = r.data.current_page
        sidebarCollapsed = !!r.data.ui.sidebar_collapsed
        collapsedSections = r.data.ui.reveal_sections_collapsed || []
        bookmarked = r.data.bookmarked
        bookmarkLabel = r.data.bookmark_label
        if (!samePage) flick.contentY = 0
        refreshPeriods()
    }
    function refreshBookmarks() {
        const r = JSON.parse(session.bookmarks())
        bookmarkList = r.ok ? r.data : []
    }
    // the bookmark of the current address, if any (spec 07: bookmarks are addresses)
    readonly property var currentBookmark: bookmarkList.find(b => b.absolute === currentAddress) || null
    function bookmarkCurrent() {
        if (!currentBookmark) {
            const r = JSON.parse(session.addBookmark(currentAddress, ""))
            if (!r.ok) { win.toast(r.error); return }
            refreshBookmarks()
        }
        bookmarkPopup.open()
    }
    function setBookmarkLabel(label) {
        if (!currentBookmark) return
        session.updateBookmark(currentBookmark.id, label)
        refreshBookmarks()
    }
    function removeBookmark(id) {
        session.deleteBookmark(id)
        refreshBookmarks()
    }
    function loadCurrent() {
        refreshPeriods()
        const cur = info ? info.current_period_id : null
        if (cur) load(cur)
        else view = null
    }
    function doReveal() {
        const r = JSON.parse(session.reveal(view.id))
        if (!r.ok) { win.toast(r.error); return }
        load(view.id)                       // opens on the reveal page
    }
    function doNext() {
        const r = JSON.parse(session.nextPeriod())
        if (!r.ok) { win.toast(r.error); return }
        loadCurrent()
    }

    Connections {
        target: session
        function onSessionChanged() {
            if (!session.isOpen) { screen.openedSid = ""; screen.view = null; return }
            const sid = JSON.parse(session.infoJson).id
            if (sid !== screen.openedSid) {
                screen.openedSid = sid
                screen.notesOpen = false
                sessionNotes.text = session.sessionNotes()
                screen.refreshBookmarks()
                screen.navHistory = []
                screen.navIndex = -1
                screen.currentHighlights = []
                screen.loadCurrent()
                if (screen.pendingAddress) {
                    const addr = screen.pendingAddress
                    screen.pendingAddress = ""
                    Qt.callLater(screen.navigate, addr, "", "nav")
                }
            }
        }
    }

    // Ctrl+E: move focus between a panel and its notes cell (and back).
    Shortcut {
        sequence: "Ctrl+E"
        enabled: screen.view !== null && win.modalStack.length === 0
        context: Qt.WindowShortcut
        onActivated: screen.swapPanelNotesFocus()
    }
    function pairedAncestor(item) {
        while (item) {
            if (item.focusRole !== undefined && item.focusPair) return item
            item = item.parent
        }
        return null
    }
    function findPaired(item, pair, role) {
        if (!item) return null
        if (item.focusRole === role && item.focusPair === pair && item.visible) return item
        for (let i = 0; i < item.children.length; ++i) {
            const hit = findPaired(item.children[i], pair, role)
            if (hit) return hit
        }
        return null
    }
    function rowOf(item) {
        while (item) { if (item.isPanelRow) return item; item = item.parent }
        return null
    }
    function swapPanelNotesFocus() {
        const from = pairedAncestor(win.activeFocusItem)
        if (!from) return
        const role = from.focusRole === "panel" ? "notes" : "panel"
        let target = findPaired(page, from.focusPair, role)
        if (!target && role === "notes") {             // notes hidden or collapsed: show them, then retry
            const r = rowOf(from)
            if (r) r.showNotes(from.focusPair.split("/")[1])
            Qt.callLater(() => { const t = findPaired(page, from.focusPair, role); if (t) t.takeFocus() })
            return
        }
        if (!target) return
        if (from.focusRole === "notes") from.leave()
        target.takeFocus()
    }

    // Alt+←/→: address history (like a browser); Alt+↑/↓: previous/next reached period
    Shortcut {
        sequence: "Alt+Left"
        enabled: screen.navIndex > 0 && win.modalStack.length === 0
        onActivated: screen.historyStep(-1)
    }
    Shortcut {
        sequence: "Alt+Right"
        enabled: screen.navIndex >= 0 && screen.navIndex < screen.navHistory.length - 1 && win.modalStack.length === 0
        onActivated: screen.historyStep(1)
    }
    Shortcut {
        sequence: "Alt+Up"
        enabled: win.modalStack.length === 0 && screen.reachIndex > 0
        onActivated: screen.load(screen.reachable[screen.reachIndex - 1].id)
    }
    Shortcut {
        sequence: "Alt+Down"
        enabled: win.modalStack.length === 0 && screen.reachIndex >= 0 && screen.reachIndex < screen.reachable.length - 1
        onActivated: screen.load(screen.reachable[screen.reachIndex + 1].id)
    }
    Shortcut {
        sequence: "Ctrl+L"
        enabled: screen.view !== null && win.modalStack.length === 0
        onActivated: addressBar.focusField()
    }
    // Esc clears highlights, unless something that uses Esc itself has focus (text, the chart page)
    Shortcut {
        sequence: "Escape"
        enabled: screen.currentHighlights.length > 0 && win.modalStack.length === 0 && !screen.escapeBusy()
        onActivated: screen.clearHighlights()
    }
    function escapeBusy() {
        const f = win.activeFocusItem
        if (!f) return false
        const name = f.toString()
        return "cursorPosition" in f || name.indexOf("WebEngine") >= 0 || name.indexOf("RenderWidgetHost") >= 0
    }
    Shortcut { sequence: "Ctrl+PgDown"; enabled: screen.view !== null && win.modalStack.length === 0; onActivated: screen.stepPage(1) }
    Shortcut { sequence: "Ctrl+PgUp"; enabled: screen.view !== null && win.modalStack.length === 0; onActivated: screen.stepPage(-1) }
    Repeater {
        model: 9
        Item {
            required property int index
            Shortcut {
                sequence: "Alt+" + (index + 1)
                enabled: screen.view !== null && win.modalStack.length === 0 && index < screen.pageList.length
                onActivated: screen.showPage(screen.pageList[index].id)
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // ---------------------------------------------------------- address bar (spec 07)
            AddressBar {
                id: addressBar
                objectName: "addressBar"
                Layout.fillWidth: true
                visible: screen.view !== null
                address: screen.currentAddress
                canBack: screen.navIndex > 0
                canForward: screen.navIndex >= 0 && screen.navIndex < screen.navHistory.length - 1
                bookmarked: screen.currentBookmark !== null
                highlightCount: screen.currentHighlights.length
                bookmarks: screen.bookmarkList
                onGo: text => screen.navigate(text, "", "nav")
                onBack: screen.historyStep(-1)
                onForward: screen.historyStep(1)
                onCopyAddress: { session.copyText(screen.currentAddress); win.toast("Address copied") }
                onBookmarkClicked: screen.bookmarkCurrent()
                onClearHighlights: screen.clearHighlights()
                onOpenBookmark: address => screen.navigate(address, "", "nav")
                onRemoveBookmark: id => screen.removeBookmark(id)
            }

            // ---------------------------------------------------------- navigator
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 52
                color: theme.c.surface
                visible: screen.view !== null
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.c.border }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    spacing: 8
                    IconButton {
                        iconName: "chevron-left"
                        tip: "Previous period (Alt+↑)"
                        enabled: screen.reachIndex > 0
                        opacity: enabled ? 1 : 0.35
                        onClicked: screen.load(screen.reachable[screen.reachIndex - 1].id)
                    }
                    IconButton {
                        iconName: "chevron-right"
                        tip: "Next reached period (Alt+↓)"
                        enabled: screen.reachIndex >= 0 && screen.reachIndex < screen.reachable.length - 1
                        opacity: enabled ? 1 : 0.35
                        onClicked: screen.load(screen.reachable[screen.reachIndex + 1].id)
                    }
                    AppLabel {
                        text: screen.view ? screen.view.position + " / " + screen.view.total : ""
                        level: "muted"
                        font.family: theme.fonts.mono
                        font.pointSize: theme.fonts.monoSize
                        Layout.leftMargin: 4
                    }
                    AppLabel {
                        text: screen.view ? screen.view.label : ""
                        level: "heading"
                        Layout.leftMargin: 6
                    }
                    AppLabel {
                        text: screen.view ? screen.view.id : ""
                        level: "faint"
                        font.family: theme.fonts.mono
                        font.pointSize: theme.fonts.monoSize * 0.9
                    }
                    Rectangle {
                        visible: screen.view !== null
                        Layout.leftMargin: 6
                        implicitWidth: phaseText.implicitWidth + 16
                        implicitHeight: 22
                        radius: 11
                        color: screen.view && screen.view.phase === "reveal"
                               ? Qt.alpha(theme.chart.cutoffMarker, 0.18) : theme.c.accentSoft
                        AppLabel {
                            id: phaseText
                            anchors.centerIn: parent
                            text: !screen.view ? "" : screen.view.status === "complete" ? "COMPLETE"
                                  : screen.view.phase === "reveal" ? "REVEAL" : "ANALYSIS"
                            font.pointSize: theme.fonts.uiSize * 0.8
                            font.weight: Font.DemiBold
                            font.letterSpacing: 0.8
                            color: screen.view && screen.view.phase === "reveal" ? theme.chart.cutoffMarker : theme.c.accent
                        }
                    }
                    IconButton {
                        visible: screen.view !== null
                        iconName: "link"
                        tip: "Copy a link to this period, to paste into notes"
                        onClicked: screen.copyLink("")
                    }
                    AbstractButton {                          // backlinks: notes linking here
                        id: backBtn
                        visible: screen.view !== null && screen.view.backlink_count > 0
                        implicitHeight: 26
                        implicitWidth: backRow.implicitWidth + 14
                        hoverEnabled: true
                        focusPolicy: Qt.NoFocus
                        background: Rectangle {
                            radius: height / 2
                            color: backBtn.hovered ? theme.c.surfaceHover : theme.c.accentSoft
                        }
                        contentItem: Row {
                            id: backRow
                            spacing: 5
                            leftPadding: 7
                            Icon { name: "backlink"; size: 13; color: theme.c.accent; anchors.verticalCenter: parent.verticalCenter }
                            AppLabel {
                                text: screen.view ? screen.view.backlink_count : ""
                                color: theme.c.accent
                                font.weight: Font.DemiBold
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                        ToolTip.visible: hovered
                        ToolTip.delay: 500
                        ToolTip.text: screen.view ? screen.view.backlink_count + (screen.view.backlink_count === 1 ? " note links" : " notes link") + " to this period" : ""
                        onClicked: noteResults.showBacklinks()
                    }
                    Item { Layout.fillWidth: true }
                    // The page flow's primary action, also at the bottom of each page (spec 06).
                    AppButton {
                        visible: screen.earlyReveal
                        text: "Reveal now"
                        subtle: true
                        onClicked: screen.doReveal()
                    }
                    AppButton {
                        visible: screen.primaryText !== ""
                        primary: true
                        text: screen.primaryText
                        onClicked: screen.primaryAction()
                    }
                    AppButton {
                        visible: screen.view !== null && !screen.view.is_current && screen.info && screen.info.current_period_id
                        text: "Back to current"
                        subtle: true
                        onClicked: screen.loadCurrent()
                    }
                    AppButton {
                        text: "Session notes"
                        subtle: true
                        onClicked: screen.notesOpen = !screen.notesOpen
                    }
                }
            }

            // ---------------------------------------------------------- viewing-as-recorded banner
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 30
                visible: screen.view !== null && screen.view.status === "complete"
                color: theme.c.accentSoft
                AppLabel {
                    anchors.centerIn: parent
                    text: "Viewing as recorded — panels are locked, notes stay editable"
                    level: "caption"
                    color: theme.c.accent
                }
            }

            // ---------------------------------------------------------- data source problem (spec 31)
            Rectangle {
                id: sourceBanner
                objectName: "sourceBanner"
                readonly property var problem: screen.info ? screen.info.source_problem : null
                Layout.fillWidth: true
                Layout.preferredHeight: bannerRow.implicitHeight + 12
                visible: screen.view !== null && problem !== null
                color: Qt.alpha(problem && problem.level === "error" ? theme.c.negative : theme.c.warning, 0.12)
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.c.border }
                RowLayout {
                    id: bannerRow
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 14; rightMargin: 12 }
                    spacing: 10
                    AppLabel {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        level: "caption"
                        color: sourceBanner.problem && sourceBanner.problem.level === "error" ? theme.c.negative : theme.c.warning
                        text: !sourceBanner.problem ? "" : sourceBanner.problem.message
                              + (sourceBanner.problem.changes.length ? "  (" + sourceBanner.problem.changes.join("; ") + ")" : "")
                    }
                    AppButton {
                        visible: !!sourceBanner.problem && sourceBanner.problem.level === "warning"
                        text: "Use it"
                        subtle: true
                        onClicked: {
                            const r = JSON.parse(session.setSource(screen.info.source_slug))
                            if (!r.ok) win.toast(r.error)
                        }
                    }
                    AppButton {
                        text: "Choose source…"
                        subtle: true
                        onClicked: win.sourcePicker.openFor(screen.info.source_slug)
                    }
                }
            }

            // ---------------------------------------------------------- sidebar + page
            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: screen.view !== null
                spacing: 0

                PageSidebar {
                    Layout.fillHeight: true
                    Layout.preferredWidth: screen.sidebarCollapsed ? 44 : 212
                    view: screen.view
                    currentPage: screen.currentPage
                    collapsed: screen.sidebarCollapsed
                    onPageRequested: id => screen.showPage(id)
                    onSectionRequested: id => {
                        const item = sectionItem(id)
                        if (item) screen.scrollToItem(item)
                    }
                    onCollapseToggled: screen.setSidebarCollapsed(!screen.sidebarCollapsed)
                    function sectionItem(id) {
                        const rep = pageLoader.item ? pageLoader.item.sectionRepeater : null
                        if (!rep) return null
                        for (let i = 0; i < rep.count; i++) {
                            const it = rep.itemAt(i)
                            if (it && it.sectionId === id) return it
                        }
                        return null
                    }
                }

                Flickable {
                    id: flick
                    objectName: "pageFlick"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentHeight: page.implicitHeight + 40
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    ColumnLayout {
                        id: page
                        x: 16
                        y: 16
                        width: flick.width - 32
                        spacing: 12

                        // page heading
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.leftMargin: 4
                            spacing: 8
                            AppLabel {
                                text: screen.currentInfo ? screen.currentInfo.title : ""
                                level: "title"
                            }
                            IconButton {
                                visible: screen.currentPage !== "other"
                                iconName: "link"
                                iconSize: 15
                                tip: "Copy link to this page"
                                onClicked: screen.copyLink(screen.currentPage)
                            }
                            AppLabel {
                                visible: screen.view !== null && screen.view.phase === "reveal" && !screen.onRevealPage
                                text: "locked — as at reveal"
                                level: "caption"
                            }
                            Item { Layout.fillWidth: true }
                        }

                        Loader {
                            id: pageLoader
                            Layout.fillWidth: true
                            // keyed on the view too: a fresh view rebuilds the page
                            sourceComponent: !screen.view ? null
                                : screen.onRevealPage ? revealPage
                                : screen.currentPage === "summary" ? summaryPage
                                : rowsPage
                        }

                        // primary action
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.topMargin: 4
                            AppLabel {
                                Layout.fillWidth: true
                                level: "faint"
                                wrapMode: Text.Wrap
                                text: screen.primaryKind === "reveal"
                                      ? "Reveal locks the analysis panels and shows what happened next. Notes stay editable."
                                      : screen.primaryKind === "next" ? "Next period marks this one complete." : ""
                            }
                            AppButton {
                                visible: screen.earlyReveal
                                text: "Reveal now"
                                subtle: true
                                onClicked: screen.doReveal()
                            }
                            AppButton {
                                visible: screen.primaryText !== ""
                                primary: true
                                text: screen.primaryText
                                onClicked: screen.primaryAction()
                            }
                        }
                    }
                }
            }

            // ---------------------------------------------------------- session complete
            ColumnLayout {
                visible: screen.view === null && session.isOpen
                Layout.fillWidth: true
                Layout.fillHeight: true
                Item { Layout.fillHeight: true }
                AppLabel { text: "Session complete"; level: "title"; Layout.alignment: Qt.AlignHCenter }
                AppLabel {
                    text: screen.info ? "All " + screen.info.total + " periods are done. Completed periods stay viewable from the navigator." : ""
                    level: "muted"
                    Layout.alignment: Qt.AlignHCenter
                }
                AppButton {
                    visible: screen.reachable.length > 0
                    text: "Open last period"
                    Layout.alignment: Qt.AlignHCenter
                    onClicked: screen.load(screen.reachable[screen.reachable.length - 1].id)
                }
                Item { Layout.fillHeight: true }
            }
        }

        // ---------------------------------------------------------- session notes drawer
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: screen.notesOpen ? 360 : 0
            visible: Layout.preferredWidth > 0
            color: theme.c.surface
            clip: true
            Behavior on Layout.preferredWidth { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            Rectangle { width: 1; height: parent.height; color: theme.c.border }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                anchors.leftMargin: 13
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    AppLabel { text: "Session notes"; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    IconButton { iconName: "close"; iconSize: 14; onClicked: screen.notesOpen = false }
                }
                AppLabel {
                    text: "Findings and rules of thumb for this whole session."
                    level: "caption"
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                NotesBox {
                    id: sessionNotes
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    title: "Notes"
                    placeholder: "e.g. Monday gaps against the weekly trend tend to fill by Tuesday… #gaps"
                    onEdited: text => session.saveNote("", "", "", text)
                }
            }
        }
    }

    Popup {
        id: bookmarkPopup
        parent: addressBar
        y: addressBar.height - 2
        x: addressBar.width - width - 60
        width: 300
        padding: 12
        focus: true
        onOpened: { labelField.text = screen.currentBookmark ? screen.currentBookmark.label : ""; labelField.forceActiveFocus(); labelField.selectAll() }
        onClosed: if (screen.currentBookmark && labelField.text !== screen.currentBookmark.label) screen.setBookmarkLabel(labelField.text)
        background: Rectangle { radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
        contentItem: ColumnLayout {
            spacing: 8
            AppLabel { text: "Bookmark"; font.weight: Font.DemiBold }
            AppLabel {
                Layout.fillWidth: true
                text: screen.currentBookmark ? screen.currentBookmark.address : ""
                elide: Text.ElideMiddle
                level: "caption"
                font.family: theme.fonts.mono
            }
            AppTextField {
                id: labelField
                Layout.fillWidth: true
                placeholderText: "Label (optional), e.g. “wrong — check why”"
                onAccepted: bookmarkPopup.close()
            }
            RowLayout {
                Layout.fillWidth: true
                AppButton {
                    text: "Remove"
                    subtle: true
                    textColor: theme.c.negative
                    onClicked: { const b = screen.currentBookmark; bookmarkPopup.close(); if (b) screen.removeBookmark(b.id) }
                }
                Item { Layout.fillWidth: true }
                AppButton { text: "Done"; primary: true; onClicked: bookmarkPopup.close() }
            }
        }
    }

    // ---- notes with a tag (clicking a #tag in a rendered note)
    Popup {
        id: noteResults
        property string heading: ""
        property var hits: []
        function showTag(t) {
            const r = JSON.parse(session.notesWithTag(t))
            if (!r.ok) { win.toast(r.error); return }
            heading = "#" + t
            hits = r.data
            open()
        }
        function showBacklinks() {
            const r = JSON.parse(session.backlinks(screen.view.id))
            if (!r.ok) { win.toast(r.error); return }
            heading = "Links to " + screen.view.label
            hits = r.data
            open()
        }
        parent: Overlay.overlay
        x: Math.round((parent.width - width) / 2)
        y: 90
        width: Math.min(560, parent.width - 40)
        padding: 6
        modal: true
        dim: true
        focus: true
        background: Rectangle { radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
        contentItem: ColumnLayout {
            spacing: 4
            RowLayout {
                Layout.margins: 6
                AppLabel { text: noteResults.heading; font.weight: Font.DemiBold; color: theme.c.accent }
                AppLabel {
                    text: noteResults.hits.length + (noteResults.hits.length === 1 ? " note" : " notes")
                    level: "muted"
                    Layout.fillWidth: true
                }
                IconButton { iconName: "close"; iconSize: 14; onClicked: noteResults.close() }
            }
            ListView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(contentHeight, 420)
                clip: true
                model: noteResults.hits
                spacing: 2
                delegate: AbstractButton {
                    id: hit
                    required property var modelData
                    width: ListView.view.width
                    implicitHeight: hitCol.implicitHeight + 14
                    hoverEnabled: true
                    focusPolicy: Qt.NoFocus
                    background: Rectangle { radius: theme.radius.sm; color: hit.hovered ? theme.c.surfaceHover : "transparent" }
                    contentItem: ColumnLayout {
                        id: hitCol
                        spacing: 2
                        AppLabel {
                            Layout.leftMargin: 8
                            Layout.topMargin: 2
                            text: !hit.modelData.period_id ? "Session notes"
                                  : hit.modelData.period_label
                                    + (hit.modelData.row_id ? "  ·  " + hit.modelData.row_id : "  ·  period notes")
                                    + "  ·  " + hit.modelData.phase
                            font.weight: Font.DemiBold
                        }
                        AppLabel {
                            Layout.leftMargin: 8
                            Layout.rightMargin: 8
                            Layout.fillWidth: true
                            text: hit.modelData.snippet
                            level: "muted"
                            elide: Text.ElideRight
                            font.family: theme.fonts.mono
                            font.pointSize: theme.fonts.monoSize * 0.95
                        }
                    }
                    onClicked: {
                        noteResults.close()
                        const m = hit.modelData
                        if (!m.period_id) { screen.notesOpen = true; return }
                        screen.goTo(m.period_id, m.row_id || "", m.phase === "reveal" ? "reveal" : "analysis")
                    }
                }
            }
        }
    }

    // ================================================================ page components

    // analysis pages (and "other"): one panel row per row, analysis layout
    Component {
        id: rowsPage
        ColumnLayout {
            spacing: 12
            AppLabel {
                visible: screen.currentPage === "other"
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                level: "muted"
                text: "Rows the strategy no longer shows, kept because they have notes or drawings in this period."
            }
            Repeater {
                model: screen.rowsOf(screen.currentPage)
                delegate: PanelRow {
                    onCallPagesChanged: if (screen.view) screen.load(screen.view.id)
                    required property var modelData
                    Layout.fillWidth: true
                    row: modelData
                    view: screen.view
                    flickable: flick
                    revealPhase: false
                    highlights: screen.highlightsFor(modelData.id)
                }
            }
        }
    }

    // summary: grid of view-only panels, summary rows, analysis period notes
    Component {
        id: summaryPage
        ColumnLayout {
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                visible: summaryGrid.customized
                Item { Layout.fillWidth: true }
                AppButton {
                    text: "Reset layout"
                    subtle: true
                    onClicked: summaryGrid.resetLayout()
                    ToolTip.visible: hovered
                    ToolTip.delay: 600
                    ToolTip.text: "Make every column and row of the grid the same size again"
                }
            }
            SummaryGrid {
                id: summaryGrid
                objectName: "summaryGrid"
                Layout.fillWidth: true
                view: screen.view
                highlights: screen.currentHighlights
                onOpenCell: rowId => panelDialog.openRow(rowId)
                Connections {
                    target: panelDialog
                    function onClosedWithChanges(rowIds) {
                        // after the period view is reloaded, rebuild those cells so the charts redraw
                        Qt.callLater(() => summaryGrid.refreshRows(rowIds))
                    }
                }
            }
            Repeater {
                model: screen.rowsOf("summary")
                delegate: PanelRow {
                    onCallPagesChanged: if (screen.view) screen.load(screen.view.id)
                    required property var modelData
                    Layout.fillWidth: true
                    row: modelData
                    view: screen.view
                    flickable: flick
                    revealPhase: false
                    highlights: screen.highlightsFor(modelData.id)
                }
            }
            PeriodNotes { Layout.fillWidth: true; showReveal: false }
        }
    }

    // reveal: one section per analysis page (+ summary/other), then the period notes
    Component {
        id: revealPage
        ColumnLayout {
            property alias sectionRepeater: sections
            spacing: 14
            Repeater {
                id: sections
                model: screen.view ? screen.view.reveal_sections : []
                delegate: ColumnLayout {
                    id: sec
                    required property var modelData
                    readonly property string sectionId: modelData.id
                    readonly property bool closed: screen.collapsedSections.indexOf(modelData.id) >= 0
                    Layout.fillWidth: true
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        IconButton {
                            iconName: sec.closed ? "chevron-right" : "chevron-down"
                            tip: sec.closed ? "Expand section" : "Collapse section"
                            onClicked: screen.toggleSection(sec.modelData.id)
                        }
                        AppLabel { text: sec.modelData.title; font.weight: Font.DemiBold; font.pointSize: theme.fonts.uiSize * 1.15 }
                        Rectangle { Layout.fillWidth: true; Layout.leftMargin: 8; height: 1; color: theme.c.border }
                    }
                    Repeater {
                        model: sec.closed ? [] : sec.modelData.row_ids.map(id => screen.rowById(id)).filter(r => r)
                        delegate: PanelRow {
                            onCallPagesChanged: if (screen.view) screen.load(screen.view.id)
                            required property var modelData
                            Layout.fillWidth: true
                            row: modelData
                            view: screen.view
                            flickable: flick
                            revealPhase: true
                            highlights: screen.highlightsFor(modelData.id)
                        }
                    }
                }
            }
            PeriodNotes { Layout.fillWidth: true; showReveal: true }
        }
    }

    // period notes: analysis (summary page), analysis + reveal (reveal page)
    component PeriodNotes: Rectangle {
        property bool showReveal: false
        implicitHeight: pn.implicitHeight + 20
        color: theme.c.surface
        radius: theme.radius.lg
        border.color: theme.c.border
        ColumnLayout {
            id: pn
            x: 10; y: 10
            width: parent.width - 20
            spacing: 8
            AppLabel { text: "Period notes"; font.weight: Font.DemiBold; Layout.leftMargin: 4 }
            GridLayout {
                Layout.fillWidth: true
                columns: parent.parent.showReveal && flick.width > 900 ? 2 : 1
                columnSpacing: 10
                rowSpacing: 10
                NotesBox {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 170
                    title: "Analysis — overall read / prediction"
                    periodId: screen.view ? screen.view.id : ""
                    text: screen.view ? screen.view.analysis_notes : ""
                    markEdits: screen.view !== null && screen.view.phase === "reveal"
                    editedAfterReveal: screen.view ? (screen.view.analysis_edited_after_reveal || "") : ""
                    placeholder: "What's your overall read? What do you expect? (optional)"
                    onEdited: text => session.saveNote(screen.view.id, "", "analysis", text)
                }
                NotesBox {
                    visible: parent.parent.parent.showReveal
                    Layout.fillWidth: true
                    Layout.preferredHeight: 170
                    title: "Reveal — what happened, and why"
                    periodId: screen.view ? screen.view.id : ""
                    text: screen.view ? screen.view.reveal_notes : ""
                    placeholder: "Reflection (optional)"
                    onEdited: text => session.saveNote(screen.view.id, "", "reveal", text)
                }
            }
        }
    }

    PanelDialog {
        id: panelDialog
        view: screen.view
        onClosedWithChanges: rowIds => screen.load(screen.view.id)     // fresh views (notes, state) for the grid
    }

    // the strategy's settings or the data source changed: pages and chart ranges may differ (spec 21)
    property bool reloadQueued: false
    Connections {
        target: session
        function onDataChanged() {
            if (screen.reloadQueued || !screen.view) return
            screen.reloadQueued = true
            Qt.callLater(() => { screen.reloadQueued = false; if (screen.view) screen.load(screen.view.id) })
        }
    }
}
