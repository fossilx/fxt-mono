// Chart page glue (spec 11). One small message API, no front-end assumptions:
//   in:  setBars(json), applyState(json), applySettings(json), setTheme(json), setLocked(bool),
//        setCarried(json), setTool(kind), deleteSelected(), clearDrawings(), undo(), redo()
//        focusTarget(json {x, x2?, y?}), setPriceScale(json {px_per_pip|null, factor, adjustable}),
//        setHighlights(json {list, scroll}), setIcons(json {id: svg}), setMarkerIcon(drawingId, icon)
//   out: ready(), viewportChanged(json), drawingsChanged(json), toolChanged(kind), selectionChanged(bool),
//        pinRequested(json {x, x2?, y?, copy}), focusRefused(reason),
//        iconsNeeded(json [ids]), iconPickRequested(drawingId, icon), markerLinkRequested(name),
//        priceScaleChanged(px_per_pip), priceScaleReset()
// On Qt the transport is a QWebChannel object named "host"; a web front end can call
// window.fxtChart.* directly and set window.fxtChart.host to receive the out-messages.

(function () {
    "use strict";
    const LWC = window.LightweightCharts;
    const el = document.getElementById("chart");
    const overlay = document.getElementById("overlay");
    const empty = document.getElementById("empty");

    let host = null;
    let chart = null;
    let series = null;
    let bars = [];
    let future = [];            // calendar bar times past the cutoff (analysis chart): time axis, no prices
    let carried = [];           // analysis drawings shown read-only on the reveal chart
    let draw = null;            // drawing tools (drawings.js)
    let state = { markers: [], shade: [], viewport: null };
    let settings = { style: "candles" };
    let colors = {};
    let locked = false;
    let restoring = false;
    let viewportTimer = null;
    let userMoved = false;      // only viewports the user chose are saved (not resize/fit effects)
    // Fixed price scale (spec 11): one pip = px_per_pip * factor pixels; null = fit the visible bars.
    // factor scales small copies (summary grid) so they show the same pip range as the full row.
    let scale = { px_per_pip: null, factor: 1, adjustable: false };
    let pip = 0.0001;
    let scaleTimer = null;
    // Vertical pan under a fixed scale: the price at the pane's centre while the user has dragged
    // the chart up or down; null = follow the bars (and keep the latest close in view).
    let panCenter = null;
    let lastWidth = 0, keptRange = null, widthChanging = false;
    let pendingHighlights = null;
    // Several series (spec 21): one line per symbol, shown as % change from a baseline.
    let lines = [];             // [{name, points: [[t, close], ...]}]
    let lineSeries = [];
    let anchor = null;          // UTC seconds of the period's analysis start ("week" baseline)
    let rebaseTimer = null, rebasing = false, lastBaseIndex = -1;
    const LINE_COLORS = { EUR: "#3b82f6", USD: "#22c55e", JPY: "#ef4444", GBP: "#a855f7",
                          CHF: "#f97316", AUD: "#eab308", CAD: "#a16207", NZD: "#06b6d4" };
    const FALLBACK_COLORS = ["#3b82f6", "#22c55e", "#ef4444", "#a855f7", "#f97316", "#eab308", "#06b6d4", "#ec4899"];
    function lineColor(name, i) { return LINE_COLORS[name] || FALLBACK_COLORS[i % FALLBACK_COLORS.length]; }
    function baselineMode() { return settings.baseline || "week"; }
    // index into `bars` (the first series' times) of the left edge of the view
    function leftIndex() {
        const lr = chart.timeScale().getVisibleLogicalRange();
        return lr ? Math.max(0, Math.min(bars.length - 1, Math.ceil(lr.from))) : 0;
    }
    function baseValue(points, mode, leftTime) {
        if (mode === "raw" || !points.length) return null;
        const at = mode === "week" ? anchor : leftTime;
        if (at === null || at === undefined) return points[0][1];
        let v = null;
        for (const p of points) { if (p[0] <= at) v = p[1]; else break; }
        return v === null ? points[0][1] : v;
    }
    function lineValues(points, base) {
        return points.map(p => ({ time: p[0], value: base ? (p[1] / base - 1) * 100 : p[1] }));
    }
    function setLineData(withWhitespace) {
        const mode = baselineMode();
        const li = bars.length ? leftIndex() : 0;
        lastBaseIndex = li;
        const leftTime = bars.length ? bars[li][0] : null;
        const last = bars.length ? bars[bars.length - 1][0] : -Infinity;
        const ahead = future.filter(t => t > last).map(t => ({ time: t }));
        lineSeries.forEach((s, i) => {
            const data = lineValues(lines[i].points, baseValue(lines[i].points, mode, leftTime));
            s.setData(i === 0 && withWhitespace ? data.concat(ahead) : data);
            if (i === 0) draw.setBars(data.map(d => [d.time, d.value, d.value, d.value, d.value]));
        });
    }
    function rebaseToView() {
        if (!lines.length || baselineMode() !== "view" || rebasing || !bars.length) return;
        if (leftIndex() === lastBaseIndex) return;
        const lr = chart.timeScale().getVisibleLogicalRange();
        rebasing = true;
        setLineData(true);
        if (lr) chart.timeScale().setVisibleLogicalRange(lr);
        setTimeout(() => { rebasing = false; }, 30);
    }
    function applyHighlights() {
        if (!pendingHighlights) return;
        const h = pendingHighlights;
        pendingHighlights = null;
        const y = draw.setHighlights(h.list || [], !!h.scroll);
        // under a fixed price scale, pan so the highlighted price is in view
        if (y !== null && y !== undefined && effectivePxPerPip()) {
            const top = series.coordinateToPrice(paneHeight() * MARGIN);
            const bottom = series.coordinateToPrice(paneHeight() * (1 - MARGIN));
            if (top !== null && bottom !== null && (y > Math.max(top, bottom) || y < Math.min(top, bottom))) {
                panCenter = y;
                reapplyScale();
            }
        }
    }
    let panDrag = null;
    const MARGIN = 0.1;         // price scale top/bottom margins (fraction of the pane height)

    function decimalsFor(price) {
        if (price >= 1000) return 2;
        if (price >= 20) return 3;
        return 5;
    }

    function formatTime(t) {
        return new Date(t * 1000).toISOString().slice(0, 16).replace("T", " ");
    }

    function createChart() {
        chart = LWC.createChart(el, {
            autoSize: true,
            layout: { background: { type: "solid", color: "transparent" }, attributionLogo: false },
            rightPriceScale: { borderVisible: false, scaleMargins: { top: MARGIN, bottom: MARGIN } },
            timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false, rightOffset: 4 },
            crosshair: { mode: LWC.CrosshairMode.Normal },
            localization: {
                timeFormatter: t => formatTime(t) + " UTC",
            },
        });
        chart.timeScale().subscribeVisibleTimeRangeChange(onRangeChange);
        // Keep the same bars in view when the width changes (row/grid resize), instead of the
        // library's default of keeping the bar spacing (which leaves empty space or crops bars).
        new ResizeObserver(() => {
            const w = el.clientWidth;
            if (lastWidth && Math.abs(w - lastWidth) > 1 && keptRange && series && bars.length) {
                const r = keptRange;
                widthChanging = true;
                requestAnimationFrame(() => {
                    chart.timeScale().setVisibleLogicalRange(r);
                    requestAnimationFrame(() => { widthChanging = false; });
                    drawOverlay();
                });
            }
            lastWidth = w;
            drawOverlay();
        }).observe(el);
        for (const ev of ["pointerdown", "wheel", "keydown", "touchstart"])
            el.addEventListener(ev, () => { userMoved = true; }, { passive: true, capture: true });
        el.addEventListener("wheel", onScaleWheel, { passive: false, capture: true });
        el.addEventListener("dblclick", onScaleDblClick, { capture: true });
        el.addEventListener("mousedown", onAxisDown, { capture: true });
        el.addEventListener("mousedown", onPanDown, { capture: true });
        window.addEventListener("mousemove", onAxisMove);
        window.addEventListener("mouseup", onAxisUp);
        el.addEventListener("mousedown", onDragDown, { capture: true });
        window.addEventListener("mousemove", onPanMove);
        window.addEventListener("mousemove", onCursorMove);
        window.addEventListener("mouseup", onPanUp);
        window.addEventListener("mouseup", onDragUp);
        el.addEventListener("mouseleave", () => { if (!dragCursor) setCursor(""); reportCursor(null); });
        window.addEventListener("mousemove", reportCursor);
        window.addEventListener("mousedown", reportCursor);
        window.addEventListener("mouseup", e => setTimeout(() => reportCursor(e), 0));
        draw = window.FxtDrawings.create({
            chart, el, formatTime,
            onChange: list => { if (host && !locked) host.drawingsChanged(JSON.stringify(list)); },
            onTool: tool => { if (host) host.toolChanged(tool); },
            onSelection: any => { if (host) host.selectionChanged(any); },
            onPin: pin => { if (host) host.pinRequested(JSON.stringify(pin)); },
            // markers (spec 07)
            onIconsNeeded: ids => { if (host && host.iconsNeeded) host.iconsNeeded(JSON.stringify(ids)); },
            onIconPick: (id, icon) => { if (host && host.iconPickRequested) host.iconPickRequested(id, icon); },
            onMarkerLink: name => { if (host && host.markerLinkRequested) host.markerLinkRequested(name); },
        });
    }

    function buildSeries() {
        for (const s of new Set([series, ...lineSeries])) if (s) chart.removeSeries(s);
        series = null;
        lineSeries = [];
        if (lines.length) {
            const pct = baselineMode() !== "raw";
            const sample = lines[0].points.length ? lines[0].points[lines[0].points.length - 1][1] : 1;
            const d = decimalsFor(sample);
            lines.forEach((ln, i) => {
                const s = chart.addSeries(LWC.LineSeries, {
                    color: lineColor(ln.name, i), lineWidth: 2, title: ln.name, priceLineVisible: false,
                    priceFormat: pct ? { type: "custom", minMove: 0.01,
                                         formatter: v => (v > 0 ? "+" : "") + v.toFixed(2) + "%" }
                                     : { type: "price", precision: d, minMove: Math.pow(10, -d) } });
                lineSeries.push(s);
            });
            series = lineSeries[0];
            draw.attach(series);
            pushData();
            return;
        }
        const up = colors.upCandle || "#26a69a", down = colors.downCandle || "#ef5350";
        const style = settings.style || "candles";
        if (style === "line") {
            series = chart.addSeries(LWC.LineSeries, { color: colors.line || up, lineWidth: 2 });
        } else if (style === "area") {
            series = chart.addSeries(LWC.AreaSeries, {
                lineColor: up, topColor: up + "55", bottomColor: up + "05", lineWidth: 2 });
        } else if (style === "bars") {
            series = chart.addSeries(LWC.BarSeries, { upColor: up, downColor: down });
        } else {
            series = chart.addSeries(LWC.CandlestickSeries, {
                upColor: up, downColor: down, borderVisible: false, wickUpColor: up, wickDownColor: down });
        }
        const sample = bars.length ? bars[bars.length - 1][4] : 1;
        const d = decimalsFor(sample);
        series.applyOptions({ priceFormat: { type: "price", precision: d, minMove: Math.pow(10, -d) },
                              autoscaleInfoProvider: fixedScale });
        draw.attach(series);
        pushData();
    }

    // ---- fixed price scale
    function paneHeight() {
        const s = chart.paneSize ? chart.paneSize(0) : null;
        return s ? s.height : el.clientHeight - 28;
    }
    function usableHeight() { return paneHeight() * (1 - 2 * MARGIN); }
    function effectivePxPerPip() { return scale.px_per_pip ? scale.px_per_pip * scale.factor : null; }
    function fixedScale(original) {
        const res = original();
        const ppp = effectivePxPerPip();
        if (!ppp || !res || !res.priceRange) return res;
        const span = usableHeight() / ppp * pip;
        if (panCenter !== null)
            return { priceRange: { minValue: panCenter - span / 2, maxValue: panCenter + span / 2 } };
        let mid = (res.priceRange.minValue + res.priceRange.maxValue) / 2;
        // keep the latest visible close on screen (a trend can push it out of a centred window)
        const lr = chart.timeScale().getVisibleLogicalRange();
        const i = lr ? Math.min(bars.length - 1, Math.floor(lr.to)) : bars.length - 1;
        if (i >= 0 && bars[i]) {
            const last = bars[i][4], room = span * 0.4;
            mid = Math.min(Math.max(mid, last - room), last + room);
        }
        return { priceRange: { minValue: mid - span / 2, maxValue: mid + span / 2 } };
    }
    function currentPxPerPip() {
        const ppp = effectivePxPerPip();
        if (ppp) return ppp;
        const h = usableHeight();
        const top = series.coordinateToPrice(paneHeight() * MARGIN);
        const bottom = series.coordinateToPrice(paneHeight() * (1 - MARGIN));
        if (top === null || bottom === null || top === bottom) return null;
        return h / (Math.abs(top - bottom) / pip);
    }
    function currentPxPerPipDrawn() {
        const a = series.coordinateToPrice(100), b = series.coordinateToPrice(200);
        return 100 / (Math.abs(a - b) / pip);
    }
    function onPriceAxis(e) {
        const w = chart.priceScale("right").width();
        const r = el.getBoundingClientRect();
        return e.clientX >= r.right - w && e.clientY <= r.top + paneHeight();
    }
    function reapplyScale() {
        chart.priceScale("right").applyOptions({ autoScale: true });
        // With a fixed scale the price axis is dragged by onAxisDown (it changes pixels per pip);
        // Lightweight Charts' own axis drag would set a range the fixed scale then snaps back from.
        chart.applyOptions({ handleScale: { axisPressedMouseMove: { time: true, price: !effectivePxPerPip() } } });
        drawOverlay();
    }
    // ---- dragging the price axis under a fixed scale: up = taller candles, down = shorter
    let axisDrag = null;
    function onAxisDown(e) {
        if (e.button !== 0 || !effectivePxPerPip() || !scale.adjustable || !series || !bars.length) return;
        if (!onPriceAxis(e)) return;
        e.preventDefault();
        e.stopPropagation();
        userMoved = true;
        axisDrag = { y: e.clientY };
    }
    function onAxisMove(e) {
        if (!axisDrag) return;
        const dy = e.clientY - axisDrag.y;
        if (Math.abs(dy) < 1) return;
        axisDrag.y = e.clientY;
        zoomPrice(Math.pow(1.01, -dy), null);
    }
    function onAxisUp() { axisDrag = null; }
    // ---- wheel zoom (the host only lets the wheel through when the chart is focused or Ctrl is held)
    //   over the plot:       zoom both axes around the pointer (price only with a fixed scale;
    //                        with Auto the price range refits to the visible bars anyway)
    //   over the time axis:  zoom time only
    //   over the price axis: change the fixed scale (pixels per pip)
    //   sideways (trackpad): scroll time
    function onTimeAxis(e) {
        const r = el.getBoundingClientRect();
        return e.clientY > r.top + paneHeight() && !onPriceAxis(e);
    }
    function wheelFactor(e) {
        const dy = e.deltaMode === 1 ? e.deltaY * 33 : e.deltaMode === 2 ? e.deltaY * 400 : e.deltaY;
        return Math.min(2, Math.max(0.5, Math.pow(1.1, -dy / 100)));   // >1 zooms in
    }
    function zoomTime(f, x) {
        const ts = chart.timeScale();
        const lr = ts.getVisibleLogicalRange();
        if (!lr) return;
        const a = x === null ? lr.to : (ts.coordinateToLogical(x) ?? lr.to);
        let from = a - (a - lr.from) / f, to = a + (lr.to - a) / f;
        const minBars = 8, maxBars = Math.max(minBars, (bars.length + future.length) * 1.5);
        const w = to - from;
        if (w < minBars || w > maxBars) {
            const k = Math.min(maxBars, Math.max(minBars, w)) / w;
            from = a - (a - from) * k; to = a + (to - a) * k;
        }
        ts.setVisibleLogicalRange({ from, to });
    }
    function scrollTime(dx) {
        const ts = chart.timeScale();
        const lr = ts.getVisibleLogicalRange();
        if (!lr) return;
        const perPx = (lr.to - lr.from) / Math.max(1, ts.width());
        ts.setVisibleLogicalRange({ from: lr.from + dx * perPx, to: lr.to + dx * perPx });
    }
    // anchorY: pane y to keep fixed (plot zoom), or null to keep the centre / keep following (axis zoom)
    function zoomPrice(f, anchorY) {
        const cur = currentPxPerPip();
        if (!cur) return;
        let next = cur * f / scale.factor;
        next = Math.min(200, Math.max(0.001, Number(next.toPrecision(3))));
        const real = next * scale.factor / cur;          // the factor after rounding and limits
        if (anchorY !== null) {
            const p = series.coordinateToPrice(anchorY);
            const c = panCenter !== null ? panCenter : series.coordinateToPrice(paneHeight() / 2);
            if (p !== null && c !== null) panCenter = p + (c - p) / real;
        }
        scale.px_per_pip = next;
        reapplyScale();
        clearTimeout(scaleTimer);
        scaleTimer = setTimeout(() => { if (host) host.priceScaleChanged(next); }, 300);
    }
    function onScaleWheel(e) {
        if (!series || !bars.length) return;
        e.preventDefault();
        e.stopPropagation();
        userMoved = true;
        if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) { scrollTime(e.deltaX); return; }
        const f = wheelFactor(e);
        const r = el.getBoundingClientRect();
        if (onPriceAxis(e)) {
            if (scale.adjustable) zoomPrice(f, null);
            return;
        }
        if (onTimeAxis(e)) { zoomTime(f, e.clientX - r.left); return; }
        zoomTime(f, e.clientX - r.left);
        if (effectivePxPerPip() && scale.adjustable) zoomPrice(f, e.clientY - r.top);
    }
    function onPanDown(e) {
        if (e.button !== 0 || e.ctrlKey || e.shiftKey || e.altKey || !effectivePxPerPip() || !series || !bars.length) return;
        if (draw.ownsPress() || onPriceAxis(e)) return;
        const r = el.getBoundingClientRect();
        if (e.clientY > r.top + paneHeight()) return;          // the time axis
        const center = series.coordinateToPrice(paneHeight() / 2);
        if (center === null) return;
        panDrag = { y: e.clientY, center, moved: false };
    }
    function onPanMove(e) {
        if (!panDrag) return;
        const dy = e.clientY - panDrag.y;
        if (!panDrag.moved && Math.abs(dy) < 4) return;
        panDrag.moved = true;
        panCenter = panDrag.center + dy * pip / effectivePxPerPip();
        reapplyScale();
    }
    function onPanUp() {
        if (panDrag && panDrag.moved) reapplyScale();
        panDrag = null;
    }
    // ---- cursors: ↔ over the time axis, ↕ over the price axis, a gripping hand while dragging
    // the chart (any pan: time, or price under a fixed scale). Drawing tools keep their own.
    let cursorClass = "";
    let dragCursor = null;          // {x, y, active} for a press on the plot that isn't a drawing's
    function setCursor(c) {
        if (c === cursorClass) return;
        if (cursorClass) el.classList.remove(cursorClass);
        cursorClass = c;
        if (c) el.classList.add(c);
        if (lastPoint) reportCursor({ clientX: lastPoint[0], clientY: lastPoint[1] });
    }
    function onDragDown(e) {
        if (e.button !== 0 || e.shiftKey || e.altKey || e.ctrlKey || !series) return;
        if (draw.ownsPress() || onPriceAxis(e) || onTimeAxis(e)) return;
        dragCursor = { x: e.clientX, y: e.clientY, active: false };
    }
    function onCursorMove(e) {
        if (dragCursor) {
            if (!dragCursor.active && Math.hypot(e.clientX - dragCursor.x, e.clientY - dragCursor.y) >= 4)
                dragCursor.active = true;
            if (dragCursor.active) setCursor("cur-grab");
            return;
        }
        if (e.buttons) return;                       // another drag (drawing, axis) keeps its cursor
        const r = el.getBoundingClientRect();
        const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
        setCursor(!inside || !series ? "" : onPriceAxis(e) ? "cur-ns" : onTimeAxis(e) ? "cur-ew" : "");
    }
    function onDragUp(e) {
        if (!dragCursor) return;
        dragCursor = null;
        setCursor("");
        onCursorMove(e);
    }
    // Qt WebEngine inside QML doesn't reliably pass page cursors to the window, so the page reports
    // the effective CSS cursor under the pointer (ours, the library's, the drawing tools') and the
    // host applies it. Browsers (the future web front end) just ignore the message.
    let lastReported = null;
    let lastPoint = null;
    function reportCursor(e) {
        if (e) lastPoint = [e.clientX, e.clientY];
        let css = "";
        if (e !== null && lastPoint) {
            const t = document.elementFromPoint(lastPoint[0], lastPoint[1]);
            if (t && el.contains(t)) css = getComputedStyle(t).cursor;
            else if (t) css = getComputedStyle(t).cursor;   // style bar, menus, editor
            if (dragCursor && dragCursor.active) css = "grabbing";
        }
        if (css === lastReported) return;
        lastReported = css;
        if (host && host.cursorChanged) host.cursorChanged(css);
    }
    function followBars() {
        if (panCenter === null) return;
        panCenter = null;
        reapplyScale();
    }
    function onScaleDblClick(e) {
        if (!e.ctrlKey && onPriceAxis(e)) { followBars(); return; }   // plain double-click: follow the bars again
        if (!e.ctrlKey || !scale.adjustable || !onPriceAxis(e)) return;
        e.preventDefault();
        e.stopPropagation();
        clearTimeout(scaleTimer);
        if (host) host.priceScaleReset();
    }

    function pushData() {
        if (!series) return;
        if (lines.length) {
            setLineData(true);
            draw.setTimeline(bars.map(b => b[0]).concat(future.filter(t => !bars.length || t > bars[bars.length - 1][0])));
            empty.style.display = bars.length ? "none" : "flex";
            restoreViewport();
            return;
        }
        const lineLike = settings.style === "line" || settings.style === "area";
        const last = bars.length ? bars[bars.length - 1][0] : -Infinity;
        const ahead = future.filter(t => t > last);
        series.setData(bars.map(b => lineLike
            ? { time: b[0], value: b[4] }
            : { time: b[0], open: b[1], high: b[2], low: b[3], close: b[4] })
            .concat(ahead.map(t => ({ time: t }))));            // whitespace: axis only
        draw.setTimeline(bars.map(b => b[0]).concat(ahead));
        empty.style.display = bars.length ? "none" : "flex";
        restoreViewport();
    }

    function restoreViewport() {
        if (!bars.length) return;
        restoring = true;
        const vp = state.viewport;
        if (vp && vp.from_time && vp.to_time) {
            try {
                chart.timeScale().setVisibleRange({ from: vp.from_time, to: vp.to_time });
            } catch (e) {
                chart.timeScale().setVisibleLogicalRange({ from: -1, to: bars.length + 3 });
            }
        } else {
            // fit the bars, not the empty time axis past the cutoff
            chart.timeScale().setVisibleLogicalRange({ from: -1, to: bars.length + 3 });
        }
        setTimeout(() => { restoring = false; drawOverlay(); applyHighlights(); }, 50);
    }

    function onRangeChange(range) {
        // a change caused by the library's own resize (width differs from the last we saw) isn't kept
        if (!widthChanging && (!lastWidth || Math.abs(el.clientWidth - lastWidth) <= 1))
            keptRange = chart.timeScale().getVisibleLogicalRange();
        drawOverlay();
        if (lines.length && baselineMode() === "view") {
            clearTimeout(rebaseTimer);
            rebaseTimer = setTimeout(rebaseToView, 120);
        }
        if (restoring || locked || !userMoved || !range || !host) return;
        clearTimeout(viewportTimer);
        viewportTimer = setTimeout(() => {
            host.viewportChanged(JSON.stringify({ from_time: range.from, to_time: range.to }));
        }, 250);
    }

    // ---- cutoff marker + reveal shading (HTML overlay positioned in time coordinates)
    function xFor(seconds) {
        const ts = chart.timeScale();
        let x = ts.timeToCoordinate(seconds);
        if (x !== null) return x;
        // between bars (e.g. weekend): use the first bar at/after the time
        const next = bars.find(b => b[0] >= seconds);
        if (next) {
            x = ts.timeToCoordinate(next[0]);
            if (x !== null) return x - 2;
        }
        return null;
    }

    function drawOverlay() {
        if (!chart) return;
        overlay.innerHTML = "";
        const width = el.clientWidth - chart.priceScale("right").width();
        for (const r of state.shade || []) {
            const x0 = xFor(Date.parse(r.start) / 1000);
            const x1Raw = xFor(Date.parse(r.end) / 1000);
            if (x0 === null) continue;
            const x1 = x1Raw === null ? width : Math.min(x1Raw, width);
            const d = document.createElement("div");
            d.className = "shade";
            d.style.left = Math.max(0, x0) + "px";
            d.style.width = Math.max(0, x1 - Math.max(0, x0)) + "px";
            d.style.background = colors.revealShade || "rgba(240,180,41,0.08)";
            overlay.appendChild(d);
        }
        for (const m of state.markers || []) {
            const x = xFor(Date.parse(m.time) / 1000);
            if (x === null || x < 0 || x > width) continue;
            const d = document.createElement("div");
            d.className = "marker";
            d.style.left = x + "px";
            d.style.borderColor = colors.cutoffMarker || "#f0b429";
            if (m.label) {
                const s = document.createElement("span");
                s.textContent = m.label;
                s.style.background = colors.cutoffMarker || "#f0b429";
                s.style.color = colors.mode === "light" ? "#ffffff" : "#111111";
                d.appendChild(s);
            }
            overlay.appendChild(d);
        }
    }

    // ---- API
    const api = {
        setBars(json) {
            const payload = JSON.parse(json);
            bars = payload.bars || [];
            panCenter = null;
            pip = payload.pip || 0.0001;
            lines = payload.lines || [];
            anchor = payload.anchor === undefined ? null : payload.anchor;
            draw.setInterval(payload.interval || null);
            lastBaseIndex = -1;
            draw.setBars(bars);
            future = payload.future || [];
            buildSeries();
        },
        applyState(json) {
            state = Object.assign({ markers: [], shade: [], viewport: null, drawings: [] }, JSON.parse(json));
            draw.load(state.drawings, carried);
            restoreViewport();
        },
        applySettings(json) {
            const before = settings.style, beforeBase = settings.baseline;
            settings = Object.assign({ style: "candles", magnet: false, show_carried: true, baseline: "week" }, JSON.parse(json));
            draw.setMagnet(settings.magnet);
            draw.setShowCarried(settings.show_carried);
            if (!series || settings.style !== before || (lines.length && settings.baseline !== beforeBase)) {
                const lr = series && lines.length ? chart.timeScale().getVisibleLogicalRange() : null;
                buildSeries();
                if (lr) chart.timeScale().setVisibleLogicalRange(lr);
            }
        },
        setTheme(json) {
            colors = JSON.parse(json);
            chart.applyOptions({
                layout: {
                    background: { type: "solid", color: colors.background },
                    textColor: colors.text,
                    fontFamily: (colors.fontFamily || "Inter") + ", sans-serif",
                    fontSize: 11,
                },
                grid: { vertLines: { color: colors.grid }, horzLines: { color: colors.grid } },
                crosshair: {
                    vertLine: { color: colors.crosshair, labelBackgroundColor: colors.crosshair },
                    horzLine: { color: colors.crosshair, labelBackgroundColor: colors.crosshair },
                },
            });
            empty.style.color = colors.text;
            document.body.style.background = colors.background;
            draw.setColors(colors);
            buildSeries();
        },
        setLocked(value) {
            locked = !!value;
            draw.setLocked(locked);
        },
        setCarried(json) {
            carried = JSON.parse(json) || [];
            draw.setCarried(carried);
        },
        setTool(kind) { draw.setTool(kind); },
        // following a pin: center on its target and highlight it; not saved as the panel's viewport
        focusTarget(json) {
            const t = JSON.parse(json);
            userMoved = false;
            setTimeout(() => {                   // after any viewport restore from applyState
                const reason = draw.focusTarget(t);
                if (reason && host) host.focusRefused(reason);
            }, 120);
        },
        // persistent highlights from the address (spec 07): {list: [{x, x2, y, marker}], scroll}
        setHighlights(json) {
            const h = JSON.parse(json);
            pendingHighlights = h;
            if (!series || !bars.length) return;           // applied once bars arrive
            applyHighlights();
        },
        setIcons(json) { draw.setIcons(JSON.parse(json)); },
        // earlier periods' drawings (spec 11): read-only, never saved here
        setImported(json) { draw.setImported(JSON.parse(json)); },
        setMarkerIcon(id, icon) { draw.setMarkerIcon(id, icon); },
        setPriceScale(json) {
            const s = JSON.parse(json);
            const before = effectivePxPerPip();
            scale = { px_per_pip: s.px_per_pip || null, factor: s.factor || 1, adjustable: !!s.adjustable };
            if (series && effectivePxPerPip() !== before) reapplyScale();
            chart.applyOptions({ handleScale: { axisPressedMouseMove: { time: true, price: !effectivePxPerPip() } } });
        },
        deleteSelected() { draw.deleteSelected(); },
        clearDrawings() { draw.clearAll(); },
        undo() { draw.undo(); },
        redo() { draw.redo(); },
        // tests: the effective pixels per pip as drawn (null before bars)
        debugRange() { const r = chart.timeScale().getVisibleLogicalRange(); return r ? [r.from, r.to] : null; },
        debugPriceAt(y) { return series ? series.coordinateToPrice(y) : null; },
        debugCenter() { return series ? series.coordinateToPrice(paneHeight() / 2) : null; },
        debugScale() { return series && bars.length ? Number(currentPxPerPipDrawn().toFixed(3)) : null; },
        set host(h) { host = h; },          // web front ends / tests: receive the out-messages
    };
    window.fxtChart = api;

    // Ctrl+wheel must zoom the chart, never the page.
    window.addEventListener("wheel", e => { if (e.ctrlKey) e.preventDefault(); }, { passive: false });

    createChart();

    if (window.qt && window.qt.webChannelTransport) {
        new QWebChannel(window.qt.webChannelTransport, channel => {
            host = channel.objects.host;
            host.setBars.connect(api.setBars);
            host.applyState.connect(api.applyState);
            host.applySettings.connect(api.applySettings);
            host.setTheme.connect(api.setTheme);
            host.setLocked.connect(api.setLocked);
            host.setCarried.connect(api.setCarried);
            host.setTool.connect(api.setTool);
            host.focusTarget.connect(api.focusTarget);
            host.setPriceScale.connect(api.setPriceScale);
            if (host.setHighlights) host.setHighlights.connect(api.setHighlights);
            if (host.setIcons) host.setIcons.connect(api.setIcons);
            if (host.setImported) host.setImported.connect(api.setImported);
            if (host.setMarkerIcon) host.setMarkerIcon.connect(api.setMarkerIcon);
            host.deleteSelected.connect(api.deleteSelected);
            host.clearDrawings.connect(api.clearDrawings);
            host.undo.connect(api.undo);
            host.redo.connect(api.redo);
            host.ready();
        });
    }
})();
