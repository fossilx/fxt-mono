// Drawing tools for the chart page (spec 11), built on the Lightweight Charts primitives API.
//
// Drawings live in time/price coordinates in our own format:
//     { id, kind, points: [[utcSeconds, price], ...], style: {}, text }
// kinds: hline, vline, trendline, ray, extline, channel, fib, rect, text.
// "measure" is a tool too, but its result is transient and never saved.
// Times snap to bar times. Past the last bar, times come from the timeline the page was given
// (calendar bar times past the cutoff on an analysis chart), then from a constant step.
//
// The controller owns the editable drawings of this panel plus a read-only "carried" set
// (the analysis drawings shown on the reveal chart). It reports every committed change
// through onChange(drawings); nothing is kept that isn't reported.

(function () {
    "use strict";

    const POINTS = { hline: 1, vline: 1, text: 1, marker: 1, trendline: 2, ray: 2, extline: 2, rect: 2, fib: 2, channel: 3, measure: 2 };
    const SAVED = new Set(["hline", "vline", "text", "marker", "trendline", "ray", "extline", "rect", "fib", "channel"]);
    const MARKER_NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;
    const DEFAULT_ICON = "lucide:map-pin";
    const PALETTE = ["blue", "green", "red", "yellow", "purple", "gray"];
    const FIB = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1, 1.618];
    const MAGNET_PX = 24;       // the magnet snaps when the pointer is this close to an O/H/L/C
    const HIT = 6;              // px tolerance for lines
    const HANDLE = 4.5;         // handle radius
    const DRAG_MIN = 4;         // px before a press becomes a drag
    const UNDO_MAX = 100;

    // ------------------------------------------------------------------ helpers

    function toSeconds(t) {
        return typeof t === "number" ? t : Date.parse(t) / 1000;
    }

    function withAlpha(color, a) {
        if (!color) return `rgba(76,154,255,${a})`;
        let m = /^#([0-9a-f]{6})$/i.exec(color);
        if (m) {
            const n = parseInt(m[1], 16);
            return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`;
        }
        m = /^rgba?\(([^)]+)\)$/.exec(color);
        if (m) {
            const p = m[1].split(",").map(s => s.trim());
            return `rgba(${p[0]},${p[1]},${p[2]},${a})`;
        }
        return color;
    }

    function distToSegment(px, py, x1, y1, x2, y2) {
        const dx = x2 - x1, dy = y2 - y1;
        const len2 = dx * dx + dy * dy;
        let t = len2 ? ((px - x1) * dx + (py - y1) * dy) / len2 : 0;
        t = Math.max(0, Math.min(1, t));
        const cx = x1 + t * dx, cy = y1 + t * dy;
        return Math.hypot(px - cx, py - cy);
    }

    // Clip the line through (x1,y1)->(x2,y2) to the box [0,w]x[0,h].
    // extendStart/extendEnd extend the segment past its first/second point.
    function extendLine(x1, y1, x2, y2, w, h, extendStart, extendEnd) {
        const dx = x2 - x1, dy = y2 - y1;
        if (!dx && !dy) return [x1, y1, x2, y2];
        let t0 = extendStart ? -Infinity : 0, t1 = extendEnd ? Infinity : 1;
        // Liang-Barsky against the box, only on the open ends
        const clip = (p, q) => {
            if (p === 0) return q >= 0;
            const r = q / p;
            if (p < 0) { if (r > t1) return false; if (r > t0) t0 = r; }
            else { if (r < t0) return false; if (r < t1) t1 = r; }
            return true;
        };
        if (!(clip(-dx, x1) && clip(dx, w - x1) && clip(-dy, y1) && clip(dy, h - y1))) return null;
        if (!extendStart) t0 = Math.max(t0, 0); if (!extendEnd) t1 = Math.min(t1, 1);
        if (!isFinite(t0) || !isFinite(t1)) return null;
        return [x1 + t0 * dx, y1 + t0 * dy, x1 + t1 * dx, y1 + t1 * dy];
    }

    function newId() {
        return "d" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
    }

    function clone(list) {
        return JSON.parse(JSON.stringify(list));
    }

    // ------------------------------------------------------------------ timeline (time <-> logical index)

    function Timeline() {
        let times = [];
        let step = 3600;

        function set(list) {
            times = list.slice();
            const diffs = [];
            for (let i = 1; i < Math.min(times.length, 200); i++) diffs.push(times[i] - times[i - 1]);
            if (diffs.length) {
                // the most common spacing is the bar size (weekend gaps are rarer)
                const counts = new Map();
                for (const d of diffs) counts.set(d, (counts.get(d) || 0) + 1);
                step = [...counts.entries()].sort((a, b) => b[1] - a[1])[0][0] || 3600;
            }
        }

        function logicalOf(t) {
            const n = times.length;
            if (!n) return null;
            if (t <= times[0]) return (t - times[0]) / step;
            if (t >= times[n - 1]) return n - 1 + (t - times[n - 1]) / step;
            let lo = 0, hi = n - 1;
            while (hi - lo > 1) {
                const mid = (lo + hi) >> 1;
                if (times[mid] <= t) lo = mid; else hi = mid;
            }
            return lo + (t - times[lo]) / (times[hi] - times[lo]);
        }

        function timeOf(logical) {
            const n = times.length;
            if (!n) return null;
            const i = Math.round(logical);
            if (i < 0) return times[0] + i * step;
            if (i >= n) return times[n - 1] + (i - n + 1) * step;
            return times[i];
        }

        return { set, logicalOf, timeOf, get length() { return times.length; } };
    }

    // ------------------------------------------------------------------ controller

    function create(opts) {
        const { chart, el } = opts;
        const timeline = Timeline();
        let series = null;
        let colors = {};
        let drawings = [];          // editable, this panel
        let carried = [];           // read-only, from the analysis panel
        // read-only, from earlier periods (spec 11); each has src {period, label, age, side}. Never saved.
        let imported = [];
        let hoverImported = null;
        // the timeframe showing (spec 21): new drawings remember it as `tf`; hovering one shows it
        let interval = null;
        let hoverTag = null;        // { d, x, y } while the pointer is over a drawing that has a `tf`   // { d, x, y } while the pointer is over one (shows where it's from)
        let locked = false;
        let tool = "select";
        let selectedId = null;
        let hoverId = null;
        let draft = null;           // { d, press: {x,y}, dragged, clickMode }
        let drag = null;            // { id, index (null = body), startL, startP, orig, moved, press }
        let swallow = false;        // the current press is ours: keep it from panning the chart
        let undo = [], redo = [];
        let textBoxes = new Map();  // id -> {x, y, w, h} from the last paint, for hit tests
        let requestUpdate = () => {};
        let editor = null;
        let ohlc = [];              // [t, o, h, l, c] per bar, for the magnet and measure
        let magnet = false;
        let showCarried = true;
        let measure = null;         // the last measurement, shown until the next press or Esc
        let styleBar = null;
        // marker icons (spec 07): SVG text per icon id (from the host), images per id + colour
        const iconSvgs = new Map();
        const iconImages = new Map();
        const iconsAsked = new Set();
        let lastIcon = DEFAULT_ICON;
        let markerBoxes = new Map();                 // id -> label box, for hit testing
        let pinDraft = null;        // Alt+Shift+drag: { a, b } times of a range pin being chosen
        let highlight = null;       // { x, x2, y, start } shown after following a pin (fades)
        // Persistent highlights from the address (spec 07): [{ x, x2, y, marker }], shown until cleared.
        // They pulse for a few seconds when set, then stay steady (no constant redraws).
        let highlights = [];
        let highlightStart = 0;
        let menu = null;            // right-click menu

        // ---------------------------------------------------------- coordinates

        const ts = () => chart.timeScale();

        function paneSize() {
            const s = chart.paneSize ? chart.paneSize(0) : null;
            if (s && s.width) return s;
            return { width: el.clientWidth - chart.priceScale("right").width(), height: el.clientHeight - ts().height() };
        }

        function xOf(t) {
            const l = timeline.logicalOf(t);
            return l === null ? null : ts().logicalToCoordinate(l);
        }

        function yOf(p) {
            return series ? series.priceToCoordinate(p) : null;
        }

        // Shift inverts the magnet while drawing or moving a point.
        function pointAt(x, y, e) {
            const l = ts().coordinateToLogical(x);
            let p = series ? series.coordinateToPrice(y) : null;
            if (l === null || p === null) return null;
            const t = timeline.timeOf(l);
            if (t === null) return null;
            if (magnet !== !!(e && e.shiftKey)) {
                const bar = ohlc[Math.round(l)];
                if (bar) {
                    let best = null;
                    for (const v of bar.slice(1, 5)) {
                        const vy = yOf(v);
                        if (vy !== null && Math.abs(vy - y) <= MAGNET_PX && (!best || Math.abs(vy - y) < best.d))
                            best = { v, d: Math.abs(vy - y) };
                    }
                    if (best) p = best.v;
                }
            }
            return [t, p];
        }

        function localPos(e) {
            const r = el.getBoundingClientRect();
            return { x: e.clientX - r.left, y: e.clientY - r.top };
        }

        function inPane(pos) {
            const s = paneSize();
            return pos.x >= 0 && pos.y >= 0 && pos.x < s.width && pos.y < s.height;
        }

        // channel: the price offset of the parallel line, from the third point
        function channelOffset(d) {
            const [[t1, p1], [t2, p2], [t3, p3]] = d.points;
            const l1 = timeline.logicalOf(t1), l2 = timeline.logicalOf(t2), l3 = timeline.logicalOf(t3);
            const onLine = l2 === l1 ? p1 : p1 + (p2 - p1) * (l3 - l1) / (l2 - l1);
            return p3 - onLine;
        }

        // pixel geometry used by both painting and hit testing
        function geometry(d) {
            const { width: w, height: h } = paneSize();
            const P = d.points.map(([t, p]) => [xOf(t), yOf(p)]);
            switch (d.kind) {
                case "hline": return P[0][1] === null ? null : { line: [0, P[0][1], w, P[0][1]], handles: [[clampX(P[0][0], w), P[0][1]]] };
                case "vline": return P[0][0] === null ? null : { line: [P[0][0], 0, P[0][0], h], handles: [[P[0][0], h / 2]] };
                case "text": return P[0][0] === null || P[0][1] === null ? null : { anchor: P[0], handles: [] };
                case "marker": return P[0][0] === null || P[0][1] === null ? null : { anchor: P[0], handles: [] };
            }
            if (P.some(([x, y]) => x === null || y === null)) return null;
            const [[x1, y1], [x2, y2]] = P;
            switch (d.kind) {
                case "trendline": return { line: [x1, y1, x2, y2], handles: P };
                case "ray": return { line: extendLine(x1, y1, x2, y2, w, h, false, true) || [x1, y1, x2, y2], handles: P };
                case "extline": return { line: extendLine(x1, y1, x2, y2, w, h, true, true) || [x1, y1, x2, y2], handles: P };
                case "rect":
                case "measure":
                    return { rect: [Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1)], handles: P };
                case "fib": {
                    const [[, p1], [, p2]] = d.points;
                    const xl = Math.min(x1, x2), xr = Math.max(x1, x2);
                    const levels = FIB.map(level => ({ level, price: p2 + (p1 - p2) * level }))
                        .map(v => ({ ...v, y: yOf(v.price) })).filter(v => v.y !== null);
                    return { fib: { xl, xr, levels }, line: [x1, y1, x2, y2], handles: P };
                }
                case "channel": {
                    if (d.points.length < 3) return { line: [x1, y1, x2, y2], handles: P };
                    const off = channelOffset(d);
                    const u1 = yOf(d.points[0][1] + off), u2 = yOf(d.points[1][1] + off);
                    const m1 = yOf(d.points[0][1] + off / 2), m2 = yOf(d.points[1][1] + off / 2);
                    if (u1 === null || u2 === null) return { line: [x1, y1, x2, y2], handles: P };
                    const x3 = P[2][0];
                    const l1 = timeline.logicalOf(d.points[0][0]), l2 = timeline.logicalOf(d.points[1][0]);
                    const l3 = timeline.logicalOf(d.points[2][0]);
                    const k = l2 === l1 ? 0 : (l3 - l1) / (l2 - l1);
                    return {
                        line: [x1, y1, x2, y2], line2: [x1, u1, x2, u2], mid: [x1, m1, x2, m2],
                        poly: [[x1, y1], [x2, y2], [x2, u2], [x1, u1]],
                        handles: [P[0], P[1], [x3, u1 + (u2 - u1) * k]],
                    };
                }
            }
            return null;
        }

        function clampX(x, w) {
            if (x === null || x < 12 || x > w - 12) return w / 2;
            return x;
        }

        // ---------------------------------------------------------- hit testing

        function hitDrawing(d, x, y) {
            const g = geometry(d);
            if (!g) return false;
            if (d.kind === "marker") {
                const [ax, ay] = g.anchor;
                if (Math.hypot(x - ax, y - ay) <= 14) return true;
                const b = markerBoxes.get(d.id);
                return !!b && x >= b.x - 2 && x <= b.x + b.w + 2 && y >= b.y - 2 && y <= b.y + b.h + 2;
            }
            if (d.kind === "text") {
                const b = textBoxes.get(d.id);
                return !!b && x >= b.x - 3 && x <= b.x + b.w + 3 && y >= b.y - 3 && y <= b.y + b.h + 3;
            }
            if (g.rect) {
                const [rx, ry, rw, rh] = g.rect;
                return x >= rx - HIT && x <= rx + rw + HIT && y >= ry - HIT && y <= ry + rh + HIT;
            }
            if (g.fib) {
                const { xl, xr, levels } = g.fib;
                if (x >= xl - HIT && x <= xr + HIT && levels.some(v => Math.abs(y - v.y) < HIT)) return true;
                return distToSegment(x, y, ...g.line) < HIT;
            }
            if (g.poly) {
                if (pointInPoly(x, y, g.poly)) return true;
                return distToSegment(x, y, ...g.line) < HIT || distToSegment(x, y, ...g.line2) < HIT;
            }
            return g.line ? distToSegment(x, y, ...g.line) < HIT : false;
        }

        function pointInPoly(x, y, poly) {
            let inside = false;
            for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
                const [xi, yi] = poly[i], [xj, yj] = poly[j];
                if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
            }
            return inside;
        }

        function hitHandle(x, y) {
            const d = drawings.find(v => v.id === selectedId);
            if (!d) return null;
            const g = geometry(d);
            if (!g) return null;
            for (let i = g.handles.length - 1; i >= 0; i--) {
                const [hx, hy] = g.handles[i];
                if (hx !== null && hy !== null && Math.hypot(x - hx, y - hy) <= HANDLE + 3) return { d, index: i };
            }
            return null;
        }

        function hitAny(x, y) {
            const h = hitHandle(x, y);
            if (h) return h;
            for (let i = drawings.length - 1; i >= 0; i--)
                if (hitDrawing(drawings[i], x, y)) return { d: drawings[i], index: null };
            return null;
        }

        // ---------------------------------------------------------- painting

        function paint(ctx) {
            textBoxes = new Map();
            markerBoxes = new Map();
            const { width: w, height: h } = paneSize();
            ctx.save();
            ctx.beginPath();
            ctx.rect(0, 0, w, h);
            ctx.clip();
            for (const d of imported)
                paintOne(ctx, d, { carried: true, fade: importFade(d), hover: hoverImported && hoverImported.d === d });
            if (showCarried) for (const d of carried) paintOne(ctx, d, { carried: true });
            for (const d of drawings) paintOne(ctx, d, { selected: d.id === selectedId, hover: d.id === hoverId });
            if (hoverImported) paintSourceTag(ctx, hoverImported);
            else if (hoverTag && !draft && !drag) paintSourceTag(ctx, hoverTag, "Drawn on " + hoverTag.d.tf);
            if (measure) paintMeasure(ctx, measure);
            if (pinDraft) paintBand(ctx, pinDraft.a, pinDraft.b, null, 1);
            if (highlights.length) {
                const age = (performance.now() - highlightStart) / 1000;
                const pulseAge = age < 3 ? age : undefined;
                for (const hl of highlights) {
                    if (hl.marker) paintMarkerRing(ctx, hl.marker, pulseAge);
                    else if (hl.x !== null && hl.x !== undefined) paintBand(ctx, hl.x, hl.x2, hl.y, 1, pulseAge);
                }
            }
            if (highlight) {
                const age = (performance.now() - highlight.start) / 1000;
                const k = age < 2.2 ? 1 : Math.max(0, 1 - (age - 2.2) / 0.8);
                if (k > 0) paintBand(ctx, highlight.x, highlight.x2, highlight.y, k, age);
            }
            if (draft) {
                if (draft.d.kind === "measure") paintMeasure(ctx, draft.d);
                else paintOne(ctx, draft.d, { selected: true });
            }
            ctx.restore();
        }

        function paintOne(ctx, d, flags) {
            const g = geometry(d);
            if (!g) return;
            const st = d.style || {};
            const base = colorOf(d);
            // carried drawings keep their colour, faded and dashed
            const color = flags.carried ? withAlpha(base, flags.fade || 0.6) : base;
            const width = { 1: 1, 2: 2, 3: 3 }[st.width] || 1.5;
            ctx.lineWidth = width + (flags.selected || flags.hover ? 0.5 : 0);
            ctx.strokeStyle = color;
            ctx.setLineDash(st.dash === "dotted" ? [1, 3 + width] : (st.dash === "dashed" || flags.carried) ? [6, 4] : []);
            ctx.lineCap = "round";
            const line = seg => { if (!seg) return; ctx.beginPath(); ctx.moveTo(seg[0], seg[1]); ctx.lineTo(seg[2], seg[3]); ctx.stroke(); };

            if (d.kind === "text") {
                paintText(ctx, d, g.anchor, color, flags);
            } else if (d.kind === "marker") {
                paintMarker(ctx, d, g.anchor, color, flags);
            } else if (g.fib) {
                paintFib(ctx, g, color, flags, line);
            } else if (g.rect) {
                ctx.fillStyle = withAlpha(color, flags.carried ? 0.06 : 0.12);
                ctx.fillRect(...g.rect);
                ctx.strokeRect(...g.rect);
            } else if (g.poly) {
                ctx.fillStyle = withAlpha(color, flags.carried ? 0.05 : 0.10);
                ctx.beginPath();
                g.poly.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
                ctx.closePath();
                ctx.fill();
                line(g.line);
                line(g.line2);
                ctx.save();
                ctx.setLineDash([3, 4]);
                ctx.lineWidth = 1;
                line(g.mid);
                ctx.restore();
            } else {
                line(g.line);
            }

            if (flags.selected && !flags.carried) {
                ctx.setLineDash([]);
                ctx.lineWidth = 1.5;
                for (const [hx, hy] of g.handles) {
                    if (hx === null || hy === null) continue;
                    ctx.beginPath();
                    ctx.arc(hx, hy, HANDLE, 0, Math.PI * 2);
                    ctx.fillStyle = colors.background || "#111";
                    ctx.fill();
                    ctx.stroke();
                }
            }
        }

        // ---- markers: an icon at the point and its name beside it
        function iconImage(icon, color) {
            const key = icon + "|" + color;
            let img = iconImages.get(key);
            if (img) return img.complete && img.naturalWidth ? img : null;
            const svg = iconSvgs.get(icon);
            if (!svg) {
                if (!iconsAsked.has(icon)) {
                    iconsAsked.add(icon);
                    Promise.resolve().then(() => opts.onIconsNeeded && opts.onIconsNeeded([icon]));
                }
                return null;
            }
            img = new Image();
            img.onload = () => refresh();
            img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg.replaceAll("currentColor", color));
            iconImages.set(key, img);
            return null;
        }
        function paintMarker(ctx, d, anchor, color, flags) {
            const [x, y] = anchor;
            const R = 12;
            ctx.save();
            ctx.setLineDash([]);
            ctx.globalAlpha = flags.carried ? 0.6 : 1;
            ctx.fillStyle = withAlpha(colors.background || "#111", 0.85);
            ctx.strokeStyle = color;
            ctx.lineWidth = flags.selected || flags.hover ? 2 : 1.4;
            if (flags.carried) ctx.setLineDash([3, 2]);
            ctx.beginPath(); ctx.arc(x, y, R, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
            const img = iconImage(d.icon || DEFAULT_ICON, color);
            if (img) ctx.drawImage(img, x - 8, y - 8, 16, 16);
            else { ctx.fillStyle = color; ctx.beginPath(); ctx.arc(x, y, 3, 0, Math.PI * 2); ctx.fill(); }
            if (d.name) {
                ctx.font = `600 11px ${colors.fontFamily || "Inter, sans-serif"}`;
                const tw = ctx.measureText(d.name).width;
                const bx = x + R + 9, by = y - 8;
                ctx.fillStyle = withAlpha(colors.background || "#111", 0.75);
                ctx.fillRect(bx - 3, by - 1, tw + 6, 17);
                ctx.fillStyle = color;
                ctx.textBaseline = "top";
                ctx.fillText(d.name, bx, by + 2);
                markerBoxes.set(d.id, { x: bx - 3, y: by - 1, w: tw + 6, h: 17 });
            }
            if (flags.selected) {
                ctx.strokeStyle = withAlpha(color, 0.5);
                ctx.lineWidth = 1;
                ctx.beginPath(); ctx.arc(x, y, R + 4, 0, Math.PI * 2); ctx.stroke();
            }
            ctx.restore();
        }
        // earlier periods fade with age: 1 period back 0.5, then less, down to 0.2
        function importFade(d) {
            const age = (d.src && d.src.age) || 1;
            return Math.max(0.2, 0.55 - 0.1 * (age - 1));
        }
        function paintSourceTag(ctx, h, own) {
            const src = h.d.src || {};
            const text = own || ((src.label || src.period || "") + (src.side === "reveal" ? " · reveal" : "")
                                 + (h.d.tf ? " · " + h.d.tf : ""));
            ctx.save();
            ctx.font = `500 11px ${colors.fontFamily || "Inter, sans-serif"}`;
            const w = ctx.measureText(text).width + 12;
            const x = Math.min(h.x + 12, paneSize().width - w - 4), y = Math.max(4, h.y - 26);
            ctx.fillStyle = withAlpha(colors.background || "#111", 0.92);
            ctx.strokeStyle = withAlpha(colorOf(h.d), 0.8);
            ctx.lineWidth = 1;
            ctx.beginPath(); ctx.roundRect ? ctx.roundRect(x, y, w, 19, 4) : ctx.rect(x, y, w, 19); ctx.fill(); ctx.stroke();
            ctx.fillStyle = colors.text || "#ddd";
            ctx.textBaseline = "middle";
            ctx.fillText(text, x + 6, y + 10);
            ctx.restore();
        }
        function hitImported(x, y) {
            for (let i = imported.length - 1; i >= 0; i--) if (hitDrawing(imported[i], x, y)) return imported[i];
            return null;
        }
        // copy an earlier period's drawing into this period as an ordinary drawing
        function adopt(src) {
            const d = { id: newId(), kind: src.kind, points: src.points.map(p => [...p]),
                        style: { ...(src.style || {}) } };
            if (src.text) d.text = src.text;
            if (src.tf) d.tf = src.tf;
            if (src.kind === "marker") {
                d.icon = src.icon;
                d.name = src.name && !drawings.some(o => o.name === src.name) ? src.name : nextMarkerName();
            }
            drawings.push(d);
            commit();
            select(d.id);
        }
        function nextMarkerName() {
            const used = new Set(drawings.map(d => d.name).filter(Boolean));
            for (let i = 1; ; i++) if (!used.has("m" + i)) return "m" + i;
        }

        // a pin's target: a vertical line (point) or band (range), plus a level line for y
        function paintBand(ctx, x, x2, y, k, age) {
            const { width: w, height: h } = paneSize();
            const c = colors.drawing || "#4c9aff";
            const pulse = age === undefined ? 1 : 0.65 + 0.35 * Math.cos(age * 6);
            ctx.save();
            const xa = xOf(x);
            const xb = x2 !== null && x2 !== undefined ? xOf(x2) : null;
            if (xa !== null && xb !== null && xb !== xa) {
                ctx.fillStyle = withAlpha(c, 0.16 * k);
                ctx.fillRect(Math.min(xa, xb), 0, Math.abs(xb - xa), h);
            }
            ctx.strokeStyle = withAlpha(c, 0.9 * k);
            ctx.lineWidth = 1.5;
            ctx.setLineDash([4, 3]);
            for (const xx of [xa, xb]) {
                if (xx === null) continue;
                ctx.beginPath(); ctx.moveTo(xx, 0); ctx.lineTo(xx, h); ctx.stroke();
            }
            if (y !== null && y !== undefined) {
                const yy = yOf(y);
                if (yy !== null) {
                    ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(w, yy); ctx.stroke();
                    if (xa !== null && (xb === null || xb === xa)) {
                        ctx.setLineDash([]);
                        ctx.fillStyle = withAlpha(c, 0.25 * k * pulse);
                        ctx.beginPath(); ctx.arc(xa, yy, 11 * pulse, 0, Math.PI * 2); ctx.fill();
                        ctx.fillStyle = withAlpha(c, k);
                        ctx.beginPath(); ctx.arc(xa, yy, 4, 0, Math.PI * 2); ctx.fill();
                    }
                }
            }
            ctx.restore();
        }

        function markerByName(name) {
            return drawings.find(d => d.name === name) || carried.find(d => d.name === name) || null;
        }
        function paintMarkerRing(ctx, name, age) {
            const d = markerByName(name);
            if (!d || (d.carried && !showCarried && !drawings.includes(d))) return;
            const x = xOf(d.points[0][0]), y = yOf(d.points[0][1]);
            if (x === null || y === null) return;
            const c = colors.drawing || "#4c9aff";
            const pulse = age === undefined ? 1 : 0.7 + 0.3 * Math.cos(age * 6);
            ctx.save();
            ctx.fillStyle = withAlpha(c, 0.18 * pulse);
            ctx.beginPath(); ctx.arc(x, y, 22 * pulse, 0, Math.PI * 2); ctx.fill();
            ctx.strokeStyle = withAlpha(c, 0.95);
            ctx.lineWidth = 2;
            ctx.beginPath(); ctx.arc(x, y, 15, 0, Math.PI * 2); ctx.stroke();
            ctx.restore();
        }
        function animateHighlights() {
            if (!highlights.length) return;
            refresh();
            if ((performance.now() - highlightStart) / 1000 < 3.0) requestAnimationFrame(animateHighlights);
            else refresh();                                     // settle on the steady look
        }
        // Set the persistent highlights; `scroll`: bring the first one into view.
        // Returns the price to centre on (for a fixed price scale), or null.
        function setHighlights(list, scroll) {
            highlights = list || [];
            highlightStart = performance.now();
            highlight = null;
            refresh();
            if (!highlights.length) return null;
            requestAnimationFrame(animateHighlights);
            if (!scroll || !series || !timeline.length) return null;
            const first = highlights[0];
            let x = first.x, x2 = first.x2 ?? null, y = first.y ?? null;
            if (first.marker) {
                const d = markerByName(first.marker);
                if (!d) return null;
                x = d.points[0][0]; x2 = null; y = d.points[0][1];
            }
            if (x === null || x === undefined) return null;
            const a = timeline.logicalOf(x);
            const b = x2 !== null ? timeline.logicalOf(x2) : a;
            if (a === null || b === null) return null;
            const vis = ts().getVisibleLogicalRange();
            const span = Math.max(vis ? vis.to - vis.from : 80, Math.abs(b - a) * 1.6 + 10);
            const lo = Math.min(a, b), hi = Math.max(a, b);
            if (!vis || lo < vis.from + 2 || hi > vis.to - 2) {
                const mid = (a + b) / 2;
                ts().setVisibleLogicalRange({ from: mid - span / 2, to: mid + span / 2 });
            }
            return y;
        }

        function animateHighlight() {
            if (!highlight) return;
            refresh();
            if ((performance.now() - highlight.start) / 1000 < 3.0) requestAnimationFrame(animateHighlight);
            else { highlight = null; refresh(); }
        }

        // ---------------------------------------------------------- pins (spec 50)

        function pinAt(pos, e) {
            const pt = pointAt(pos.x, pos.y, e);
            if (!pt) return null;
            return { x: pt[0], y: series ? series.priceFormatter().format(pt[1]) : String(pt[1]) };
        }

        function closeMenu() {
            if (menu) { menu.remove(); menu = null; }
        }

        function openMenu(pos, pin, marker, earlier) {
            closeMenu();
            menu = document.createElement("div");
            menu.className = "ctx-menu";
            const item = (label, hint, fn) => {
                const b = document.createElement("button");
                b.innerHTML = `<span>${label}</span><span class="hint">${hint}</span>`;
                b.addEventListener("pointerdown", ev => ev.stopPropagation());
                b.addEventListener("click", ev => { ev.stopPropagation(); closeMenu(); fn(); });
                menu.appendChild(b);
            };
            if (earlier && !locked) item("Copy into this period", (earlier.src && earlier.src.label) || "", () => adopt(earlier));
            if (marker && opts.onMarkerLink && !(marker.src)) item("Copy marker link", marker.name, () => opts.onMarkerLink(marker.name));
            item("Pin here", "Alt+click", () => opts.onPin({ ...pin, copy: false }));
            item("Copy pin link", "", () => opts.onPin({ ...pin, copy: true }));
            const note = document.createElement("div");
            note.className = "hint-row";
            note.textContent = "Alt+Shift+drag pins a time range";
            menu.appendChild(note);
            menu.style.setProperty("--bg", colors.background || "#111");
            menu.style.setProperty("--fg", colors.text || "#ddd");
            menu.style.setProperty("--line", colors.grid || "#333");
            document.body.appendChild(menu);
            const r = el.getBoundingClientRect();
            menu.style.left = Math.min(pos.x, r.width - menu.offsetWidth - 4) + "px";
            menu.style.top = Math.min(pos.y, r.height - menu.offsetHeight - 4) + "px";
        }

        el.addEventListener("contextmenu", e => {
            e.preventDefault();
            const pos = localPos(e);
            if (!inPane(pos) || !series) return;
            const pin = pinAt(pos, e);
            const hit = hitAny(pos.x, pos.y);
            const marker = hit && hit.d.kind === "marker" ? hit.d
                         : carried.find(d => d.kind === "marker" && showCarried && hitDrawing(d, pos.x, pos.y)) || null;
            if (pin) openMenu(pos, pin, marker, hitImported(pos.x, pos.y));
        });
        window.addEventListener("pointerdown", e => { if (menu && !menu.contains(e.target)) closeMenu(); }, { capture: true });

        function focusTarget(t) {
            const n = timeline.length;
            if (!n || !series) return "The chart has no data yet";
            const a = timeline.logicalOf(t.x);
            const b = t.x2 !== null && t.x2 !== undefined ? timeline.logicalOf(t.x2) : a;
            if (a === null || b === null) return "out of range";
            if (Math.min(a, b) < -0.5 || Math.max(a, b) > n - 0.5) return "This point is outside what this panel shows";
            const vis = ts().getVisibleLogicalRange();
            const span = Math.max(vis ? vis.to - vis.from : 80, Math.abs(b - a) * 1.6 + 10);
            const mid = (a + b) / 2;
            ts().setVisibleLogicalRange({ from: mid - span / 2, to: mid + span / 2 });
            highlight = { x: t.x, x2: t.x2 ?? null, y: t.y ?? null, start: performance.now() };
            requestAnimationFrame(animateHighlight);
            return "";
        }

        function colorOf(d) {
            const name = d.style && d.style.color;
            if (name) {
                const key = "drawing" + name[0].toUpperCase() + name.slice(1);
                if (colors[key]) return colors[key];
            }
            return colors.drawing || "#4c9aff";
        }

        function paintFib(ctx, g, color, flags, line) {
            const { xl, xr, levels } = g.fib;
            const fmt = series ? series.priceFormatter() : { format: v => v.toFixed(5) };
            ctx.save();
            for (let i = 1; i < levels.length; i++) {          // light alternating bands
                const a = levels[i - 1], b = levels[i];
                ctx.fillStyle = withAlpha(color, (i % 2 ? 0.07 : 0.035) * (flags.carried ? 0.6 : 1));
                ctx.fillRect(xl, Math.min(a.y, b.y), xr - xl, Math.abs(b.y - a.y));
            }
            for (const v of levels) line([xl, v.y, xr, v.y]);
            ctx.setLineDash([2, 4]);
            ctx.lineWidth = 1;
            line(g.line);
            ctx.setLineDash([]);
            ctx.font = `500 10px ${colors.fontFamily || "Inter"}, sans-serif`;
            ctx.fillStyle = color;
            ctx.textBaseline = "bottom";
            ctx.textAlign = "left";             // inside the drawing, so labels survive the pane edge
            let lastY = null;                   // skip labels that would overlap the previous one
            for (const v of [...levels].sort((p, q) => q.y - p.y)) {
                if (lastY !== null && lastY - v.y < 12) continue;
                ctx.fillText(`${v.level} (${fmt.format(v.price)})`, Math.max(xl, 0) + 4, v.y - 2);
                lastY = v.y;
            }
            ctx.restore();
        }

        function pipSize() {
            const last = ohlc.length ? ohlc[ohlc.length - 1][4] : 1;
            return last >= 1000 ? 0.1 : last >= 20 ? 0.01 : 0.0001;
        }

        function span(seconds) {
            const s = Math.abs(seconds), d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600),
                  m = Math.floor((s % 3600) / 60);
            return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
        }

        function paintMeasure(ctx, d) {
            const g = geometry(d);
            if (!g) return;
            const [[t1, p1], [t2, p2]] = d.points;
            const up = p2 >= p1;
            const color = up ? (colors.upCandle || "#26a69a") : (colors.downCandle || "#ef5350");
            const [rx, ry, rw, rh] = g.rect;
            const [[x1, y1], [x2, y2]] = g.handles;
            ctx.save();
            ctx.fillStyle = withAlpha(color, 0.15);
            ctx.fillRect(rx, ry, rw, rh);
            ctx.strokeStyle = color;
            ctx.lineWidth = 1;
            ctx.beginPath(); ctx.moveTo(x1, (y1 + y2) / 2); ctx.lineTo(x2, (y1 + y2) / 2); ctx.stroke();
            ctx.beginPath(); ctx.moveTo((x1 + x2) / 2, y1); ctx.lineTo((x1 + x2) / 2, y2); ctx.stroke();
            const fmt = series ? series.priceFormatter() : { format: v => v.toFixed(5) };
            const diff = p2 - p1;
            const bars = Math.round(timeline.logicalOf(t2) - timeline.logicalOf(t1));
            const sign = diff >= 0 ? "+" : "−";
            const lines = [
                `${sign}${fmt.format(Math.abs(diff))}  (${sign}${(Math.abs(diff) / pipSize()).toFixed(1)} pips, ${sign}${Math.abs(diff / p1 * 100).toFixed(2)}%)`,
                `${Math.abs(bars)} bars, ${span(t2 - t1)}`,
            ];
            ctx.font = `500 11px ${colors.fontFamily || "Inter"}, sans-serif`;
            const w = Math.max(...lines.map(l => ctx.measureText(l).width)) + 14, h = 36;
            const bx = (x1 + x2) / 2 - w / 2, by = up ? ry - h - 6 : ry + rh + 6;
            ctx.fillStyle = color;
            ctx.beginPath();
            ctx.roundRect ? ctx.roundRect(bx, by, w, h, 4) : ctx.rect(bx, by, w, h);
            ctx.fill();
            ctx.fillStyle = "#ffffff";
            ctx.textBaseline = "top";
            ctx.textAlign = "center";
            lines.forEach((l, i) => ctx.fillText(l, bx + w / 2, by + 5 + i * 15));
            ctx.restore();
        }

        function paintText(ctx, d, [x, y], color, flags) {
            const text = d.text || "";
            if (!text && !(editor && editor.id === d.id)) return;
            const font = `500 12px ${colors.fontFamily || "Inter"}, sans-serif`;
            ctx.font = font;
            const lines = text.split("\n");
            const lh = 15;
            const w = Math.max(...lines.map(l => ctx.measureText(l).width), 8);
            const h = lines.length * lh;
            const bx = x, by = y - h - 4;          // the point is the text's bottom-left corner
            ctx.save();
            ctx.setLineDash([]);
            ctx.fillStyle = withAlpha(colors.background || "#111", 0.75);
            ctx.fillRect(bx - 4, by - 2, w + 8, h + 6);
            if (flags.selected || flags.hover) {
                ctx.strokeStyle = color;
                ctx.lineWidth = 1;
                ctx.setLineDash(flags.selected ? [] : [3, 3]);
                ctx.strokeRect(bx - 4.5, by - 2.5, w + 9, h + 7);
            }
            ctx.fillStyle = flags.carried || (d.style && d.style.color) ? color : (colors.drawingText || colors.text || "#ddd");
            ctx.textBaseline = "top";
            lines.forEach((l, i) => ctx.fillText(l, bx, by + 1 + i * lh));
            // anchor dot
            ctx.beginPath();
            ctx.arc(x, y, 2, 0, Math.PI * 2);
            ctx.fillStyle = color;
            ctx.fill();
            ctx.restore();
            textBoxes.set(d.id, { x: bx - 4, y: by - 2, w: w + 8, h: h + 6 });
        }

        // axis labels for horizontal / vertical lines
        function priceLabels() {
            const out = [];
            const add = (d, carriedFlag) => {
                if (d.kind !== "hline") return;
                const y = yOf(d.points[0][1]);
                if (y === null) return;
                const c = carriedFlag ? withAlpha(colorOf(d), 0.6) : colorOf(d);
                out.push(axisView(y, series ? series.priceFormatter().format(d.points[0][1]) : "", c));
            };
            imported.forEach(d => add(d, true));
            if (showCarried) carried.forEach(d => add(d, true));
            drawings.forEach(d => add(d, false));
            if (draft) add(draft.d, false);
            return out;
        }

        function timeLabels() {
            const out = [];
            const add = (d, carriedFlag) => {
                if (d.kind !== "vline") return;
                const x = xOf(d.points[0][0]);
                if (x === null) return;
                const c = carriedFlag ? withAlpha(colorOf(d), 0.6) : colorOf(d);
                out.push(axisView(x, opts.formatTime(d.points[0][0]), c));
            };
            imported.forEach(d => add(d, true));
            if (showCarried) carried.forEach(d => add(d, true));
            drawings.forEach(d => add(d, false));
            if (draft) add(draft.d, false);
            return out;
        }

        function axisView(coord, text, back) {
            return {
                coordinate: () => coord, text: () => text, textColor: () => colors.mode === "light" ? "#ffffff" : "#0b0e13",
                backColor: () => back, visible: () => true, tickVisible: () => true,
            };
        }

        const primitive = {
            attached(p) { requestUpdate = p.requestUpdate; },
            detached() { requestUpdate = () => {}; },
            updateAllViews() {},
            paneViews() {
                return [{
                    zOrder: () => "top",
                    renderer: () => ({
                        draw(target) { target.useMediaCoordinateSpace(({ context }) => paint(context)); },
                    }),
                }];
            },
            priceAxisViews() { return priceLabels(); },
            timeAxisViews() { return timeLabels(); },
            hitTest(x, y) {
                if (locked) return null;
                if (tool !== "select" || draft) return { cursorStyle: "crosshair", externalId: "fxt-tool", zOrder: "top" };
                const h = hitAny(x, y);
                if (!h) return null;
                return { cursorStyle: drag ? "grabbing" : (h.index !== null ? "move" : "pointer"), externalId: h.d.id, zOrder: "top" };
            },
        };

        function refresh() {
            requestUpdate();
        }

        // ---------------------------------------------------------- style bar (selected drawing)

        const SVG = inner => `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-linecap="round">${inner}</svg>`;

        function updateStyleBar() {
            const d = drawings.find(v => v.id === selectedId);
            if (!d || locked) {
                if (styleBar) styleBar.style.display = "none";
                return;
            }
            if (!styleBar) {
                styleBar = document.createElement("div");
                styleBar.className = "style-bar";
                styleBar.addEventListener("pointerdown", e => e.stopPropagation());
                document.body.appendChild(styleBar);
            }
            const st = d.style || {};
            const cur = st.color || "blue";
            const lineLike = d.kind !== "text" && d.kind !== "marker";
            let html = PALETTE.map(c => {
                const key = "drawing" + c[0].toUpperCase() + c.slice(1);
                const col = colors[key] || "#888";
                return `<button data-color="${c}" title="${c}" class="sw${c === cur ? " on" : ""}" style="--c:${col}"></button>`;
            }).join("");
            if (lineLike) {
                html += `<span class="sep"></span>`;
                for (const w of [1, 2, 3]) {
                    const on = (st.width || 0) === w || (!st.width && w === 1 && false);
                    html += `<button data-width="${w}" title="Line width ${w}" class="${on ? "on" : ""}">${SVG(`<path d="M4 12 L20 12" stroke-width="${w + 0.5}"/>`)}</button>`;
                }
                html += `<span class="sep"></span>`;
                const dashes = { solid: "", dashed: 'stroke-dasharray="4 3"', dotted: 'stroke-dasharray="0.5 3.5"' };
                for (const [k, a] of Object.entries(dashes)) {
                    const on = (st.dash || "solid") === k;
                    html += `<button data-dash="${k}" title="${k}" class="${on ? "on" : ""}">${SVG(`<path d="M4 12 L20 12" stroke-width="2" ${a}/>`)}</button>`;
                }
            }
            if (d.kind === "marker") {
                const svg = iconSvgs.get(d.icon || DEFAULT_ICON);
                const icon = svg ? svg.replace("<svg ", '<svg width="18" height="18" ') : SVG('<circle cx="12" cy="12" r="4" stroke-width="2"/>');
                html += `<span class="sep"></span>`
                      + `<input class="mk-name" value="${(d.name || "").replace(/"/g, "")}" title="Name: used in links (a-z, 0-9, - and _)" spellcheck="false" maxlength="40">`
                      + `<button data-act="icon" title="Change icon">${icon}</button>`
                      + `<button data-act="link" title="Copy marker link">${SVG('<path stroke-width="1.8" d="M10 14 L14 10 M8.5 11.5 L6.5 13.5 A3.5 3.5 0 0 0 11.5 18.5 L13.5 16.5 M15.5 12.5 L17.5 10.5 A3.5 3.5 0 0 0 12.5 5.5 L10.5 7.5"/>')}</button>`;
            }
            html += `<span class="sep"></span><button data-act="delete" title="Delete (Del)">${SVG('<path stroke-width="1.7" stroke-linejoin="round" d="M4.5 7 L19.5 7 M9.5 7 L9.5 4.5 L14.5 4.5 L14.5 7 M6.5 7 L7.5 19.5 L16.5 19.5 L17.5 7 M10.5 10.5 L10.5 16 M13.5 10.5 L13.5 16"/>')}</button>`;
            styleBar.innerHTML = html;
            styleBar.style.setProperty("--bg", colors.background || "#111");
            styleBar.style.setProperty("--fg", colors.text || "#aaa");
            styleBar.style.setProperty("--line", colors.grid || "#333");
            styleBar.style.setProperty("--accent", colors.drawing || "#4c9aff");
            styleBar.style.display = "flex";
            styleBar.style.left = Math.max(4, paneSize().width / 2 - styleBar.offsetWidth / 2) + "px";
            const nameInput = styleBar.querySelector(".mk-name");
            if (nameInput) {
                const check = () => {
                    const v = nameInput.value.trim();
                    const taken = drawings.some(o => o.id !== d.id && o.name === v);
                    nameInput.classList.toggle("bad", !MARKER_NAME.test(v) || taken);
                    nameInput.title = !MARKER_NAME.test(v) ? "Use a-z, 0-9, - and _ (start with a letter or digit)"
                                    : taken ? "Another drawing on this chart has that name" : "Name: used in links";
                    return MARKER_NAME.test(v) && !taken ? v : null;
                };
                nameInput.addEventListener("input", check);
                nameInput.addEventListener("keydown", ev => {
                    ev.stopPropagation();
                    if (ev.key === "Enter") nameInput.blur();
                    if (ev.key === "Escape") { nameInput.value = d.name || ""; nameInput.blur(); }
                });
                nameInput.addEventListener("change", () => {
                    const v = check();
                    const sel = drawings.find(o => o.id === selectedId);
                    if (v && sel && sel.name !== v) { sel.name = v; commit(); }
                });
            }
            styleBar.onclick = e => {
                const b = e.target.closest("button");
                if (!b) return;
                const sel = drawings.find(v => v.id === selectedId);
                if (!sel) return;
                if (b.dataset.act === "delete") { api.deleteSelected(); return; }
                if (b.dataset.act === "icon") { if (opts.onIconPick) opts.onIconPick(sel.id, sel.icon || DEFAULT_ICON); return; }
                if (b.dataset.act === "link") { if (opts.onMarkerLink) opts.onMarkerLink(sel.name); return; }
                const next = { ...(sel.style || {}) };
                if (b.dataset.color) next.color = b.dataset.color === "blue" ? undefined : b.dataset.color;
                if (b.dataset.width) next.width = next.width === +b.dataset.width ? undefined : +b.dataset.width;
                if (b.dataset.dash) next.dash = b.dataset.dash === "solid" ? undefined : b.dataset.dash;
                for (const k of Object.keys(next)) if (next[k] === undefined) delete next[k];
                sel.style = next;
                commit();
                updateStyleBar();
            };
        }

        // ---------------------------------------------------------- changes

        function commit() {
            undo.push(clone(lastCommitted));
            if (undo.length > UNDO_MAX) undo.shift();
            redo = [];
            lastCommitted = clone(drawings);
            opts.onChange(clone(drawings));
            refresh();
        }
        let lastCommitted = [];

        function restore(list) {
            drawings = clone(list);
            lastCommitted = clone(list);
            if (!drawings.some(d => d.id === selectedId)) select(null);
            opts.onChange(clone(drawings));
            refresh();
        }

        function select(id) {
            if (id === selectedId) return;
            selectedId = id;
            opts.onSelection(!!id);
            updateStyleBar();
            refresh();
        }

        function setTool(t) {
            if (t !== "select" && !POINTS[t]) t = "select";
            cancelDraft();
            tool = locked ? "select" : t;
            if (tool !== "select") select(null);
            opts.onTool(tool);
            refresh();
        }

        function cancelDraft() {
            if (draft) { draft = null; refresh(); }
        }

        function finishDraft() {
            const d = draft.d;
            draft = null;
            if (d.kind === "measure") {
                measure = d;
                setTool("select");
                refresh();
                return;
            }
            if (interval && !d.tf) d.tf = interval;
            drawings.push(d);
            select(d.id);
            commit();
            setTool("select");
        }

        // ---------------------------------------------------------- pointer handling

        function onPointerDown(e) {
            if (e.button === 0 && e.altKey && series && !draft) {        // pins work on locked panels too
                const pos = localPos(e);
                if (!inPane(pos)) return;
                own(e);
                const pin = pinAt(pos, e.shiftKey ? null : e);
                if (!pin) return;
                if (e.shiftKey) { pinDraft = { a: pin.x, b: pin.x, y: null }; refresh(); }
                else opts.onPin({ ...pin, copy: false });
                return;
            }
            if (locked || e.button !== 0 || !series) return;
            if (editor) { closeEditor(true); }
            const pos = localPos(e);
            if (!inPane(pos)) return;
            if (measure && !draft) { measure = null; refresh(); }

            if (tool !== "select") {
                own(e);
                const pt = pointAt(pos.x, pos.y, e);
                if (!pt) return;
                if (draft) {                      // click-click mode: this click fixes the moving point
                    advanceDraft(pt);
                    return;
                }
                const kind = tool;
                const d = { id: newId(), kind, points: [pt], style: {} };
                if (interval) d.tf = interval;
                if (kind === "marker") { d.name = nextMarkerName(); d.icon = lastIcon; }
                if (POINTS[kind] === 1) {
                    drawings.push(d);
                    select(d.id);
                    if (kind === "text") {
                        d.text = "";
                        setTool("select");
                        openEditor(d, true);
                        refresh();
                        return;
                    }
                    commit();
                    setTool("select");
                    return;
                }
                d.points.push(pt.slice());
                draft = { d, press: pos, dragged: false, pressing: true };
                refresh();
                return;
            }

            const h = hitAny(pos.x, pos.y);
            if (!h && e.shiftKey) {                  // Shift+drag on empty space: quick measure
                own(e);
                select(null);
                const pt = pointAt(pos.x, pos.y, null);
                if (pt) draft = { d: { id: "measure", kind: "measure", points: [pt, pt.slice()] }, press: pos, dragged: false, pressing: true };
                refresh();
                return;
            }
            if (!h) { select(null); return; }       // empty space: let the chart pan
            own(e);
            select(h.d.id);
            const l = ts().coordinateToLogical(pos.x);
            drag = {
                id: h.d.id, index: h.index, startL: l === null ? 0 : Math.round(l),
                startP: series.coordinateToPrice(pos.y), orig: clone(h.d.points), moved: false, press: pos,
            };
        }

        // a press that ends a click-click draft step
        function advanceDraft(pt) {
            const d = draft.d;
            d.points[d.points.length - 1] = pt;
            if (d.points.length < POINTS[d.kind]) {
                d.points.push(pt.slice());
                draft.pressing = false;
                draft.dragged = false;
                refresh();
                return;
            }
            finishDraft();
        }

        function onPointerMove(e) {
            const pos = localPos(e);
            if (pinDraft) {
                const pt = pointAt(pos.x, pos.y, null);
                if (pt) { pinDraft.b = pt[0]; refresh(); }
                return;
            }
            if (draft) {
                const pt = pointAt(pos.x, pos.y, draft.d.kind === "measure" ? null : e);
                if (pt) {
                    const d = draft.d;
                    if (draft.pressing && Math.hypot(pos.x - draft.press.x, pos.y - draft.press.y) > DRAG_MIN) draft.dragged = true;
                    d.points[d.points.length - 1] = pt;
                    refresh();
                }
                return;
            }
            if (drag) {
                if (!drag.moved && Math.hypot(pos.x - drag.press.x, pos.y - drag.press.y) <= DRAG_MIN) return;
                if (!drag.moved && styleBar) styleBar.style.display = "none";
                drag.moved = true;
                const d = drawings.find(v => v.id === drag.id);
                if (!d) return;
                const l = ts().coordinateToLogical(pos.x);
                const p = series.coordinateToPrice(pos.y);
                if (l === null || p === null) return;
                if (drag.index !== null) {
                    const pt = pointAt(pos.x, pos.y, e);
                    if (pt) d.points[drag.index] = pt;
                } else {
                    const dl = Math.round(l) - drag.startL, dp = p - drag.startP;
                    d.points = drag.orig.map(([t, pr]) => [timeline.timeOf(Math.round(timeline.logicalOf(t)) + dl), pr + dp]);
                }
                refresh();
                return;
            }
            if (!locked && tool === "select" && inPane(pos)) {
                const h = hitAny(pos.x, pos.y);
                const id = h ? h.d.id : null;
                if (id !== hoverId) { hoverId = id; refresh(); }
            }
            // which timeframe a drawing was made on (also on locked charts)
            if (tool === "select" && !drag) {
                let hd = inPane(pos) ? (hitAny(pos.x, pos.y) || {}).d : null;
                if (!hd && inPane(pos) && showCarried)
                    hd = carried.find(c => hitDrawing(c, pos.x, pos.y)) || null;
                const tag = hd && hd.tf ? { d: hd, x: pos.x, y: pos.y } : null;
                if (tag || hoverTag) { hoverTag = tag; refresh(); }
            }
            // where an earlier period's drawing came from (also on locked charts)
            const imp = tool === "select" && inPane(pos) && !(hoverId) ? hitImported(pos.x, pos.y) : null;
            if (imp || hoverImported) {
                hoverImported = imp ? { d: imp, x: pos.x, y: pos.y } : null;
                refresh();
            }
        }

        function onPointerUp() {
            swallow = false;
            if (pinDraft) {
                const { a, b } = pinDraft;
                pinDraft = null;
                refresh();
                if (a === b) return;
                opts.onPin({ x: Math.min(a, b), x2: Math.max(a, b), copy: false });
                return;
            }
            if (draft && draft.pressing) {
                draft.pressing = false;
                if (draft.dragged) {
                    // press-drag-release: the release fixes the point
                    advanceDraft(draft.d.points[draft.d.points.length - 1]);
                }
                return;
            }
            if (drag) {
                const moved = drag.moved;
                drag = null;
                if (moved) commit();
                updateStyleBar();
            }
        }

        function own(e) {
            swallow = true;
            e.stopPropagation();
        }

        // keep presses we handle away from the chart's own pan/scale handling
        for (const ev of ["mousedown", "touchstart"]) {
            el.addEventListener(ev, e => {
                if (!swallow) return;
                e.stopPropagation();
                if (editor) e.preventDefault();       // keep focus in a text editor opened by this press
            }, { capture: true });
        }
        el.addEventListener("pointerdown", onPointerDown, { capture: true });
        window.addEventListener("pointermove", onPointerMove);
        window.addEventListener("pointerup", onPointerUp);
        window.addEventListener("pointercancel", onPointerUp);
        el.addEventListener("pointerleave", () => {
            if (hoverId || hoverImported || hoverTag) { hoverId = null; hoverImported = null; hoverTag = null; refresh(); }
        });

        el.addEventListener("dblclick", e => {
            if (locked) return;
            const pos = localPos(e);
            const h = hitAny(pos.x, pos.y);
            if (h && h.d.kind === "text") { e.stopPropagation(); openEditor(h.d, false); }
        }, { capture: true });

        // ---------------------------------------------------------- text editor

        function openEditor(d, isNew) {
            closeEditor(true);
            const g = geometry(d);
            if (!g) return;
            const input = document.createElement("textarea");
            input.className = "draw-editor";
            input.value = d.text || "";
            input.rows = Math.max(1, (d.text || "").split("\n").length);
            input.placeholder = "Text";
            input.style.left = (g.anchor[0] - 4) + "px";
            input.style.top = (g.anchor[1] - 22 - 15 * (input.rows - 1)) + "px";
            input.style.color = colors.drawingText || colors.text || "#ddd";
            input.style.background = colors.background || "#111";
            input.style.borderColor = colors.drawing || "#4c9aff";
            document.body.appendChild(input);
            editor = { id: d.id, input, isNew, before: d.text || "" };
            input.addEventListener("keydown", e => {
                e.stopPropagation();
                if (e.key === "Escape") { e.preventDefault(); closeEditor(false); }
                else if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); closeEditor(true); }
            });
            input.addEventListener("input", () => { input.rows = Math.max(1, input.value.split("\n").length); });
            input.addEventListener("blur", () => setTimeout(() => closeEditor(true), 0));
            input.focus();
            refresh();
        }

        function closeEditor(keep) {
            if (!editor) return;
            const { id, input, isNew, before } = editor;
            editor = null;
            input.remove();
            const d = drawings.find(v => v.id === id);
            if (!d) return;
            const text = keep ? input.value.replace(/\s+$/, "") : before;
            if (!text) {
                drawings = drawings.filter(v => v.id !== id);
                select(null);
                if (!isNew) commit(); else refresh();
                return;
            }
            d.text = text;
            if (isNew || text !== before) commit(); else refresh();
        }

        // ---------------------------------------------------------- keyboard

        window.addEventListener("keydown", e => {
            if (locked) return;
            const mod = e.ctrlKey || e.metaKey;
            if (e.key === "Escape") {
                if (measure) { measure = null; refresh(); }
                else if (draft) { cancelDraft(); setTool("select"); }
                else if (tool !== "select") setTool("select");
                else if (selectedId) select(null);
                else return;
                e.preventDefault();
            } else if ((e.key === "Delete" || e.key === "Backspace") && selectedId) {
                api.deleteSelected();
                e.preventDefault();
            } else if (mod && !e.shiftKey && e.key.toLowerCase() === "z") {
                api.undo(); e.preventDefault();
            } else if (mod && (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))) {
                api.redo(); e.preventDefault();
            } else if (e.altKey && !mod) {
                const k = { h: "hline", v: "vline", t: "trendline", r: "rect", c: "channel", n: "text",
                            f: "fib", m: "measure", k: "marker" }[e.key.toLowerCase()];
                if (k) { setTool(tool === k ? "select" : k); e.preventDefault(); }
            }
        });

        // ---------------------------------------------------------- api

        const api = {
            // true while the current press belongs to a drawing (the chart must not pan with it)
            ownsPress() { return swallow; },
            focusTarget,
            setHighlights,
            attach(s) {
                series = s;
                series.attachPrimitive(primitive);
            },
            setTimeline(times) { timeline.set(times); refresh(); },
            setBars(list) { ohlc = list; },
            setColors(c) { colors = c; updateStyleBar(); refresh(); },
            setMagnet(v) { magnet = !!v; },
            setInterval(v) { interval = v || null; },
            setShowCarried(v) { showCarried = v !== false; refresh(); },
            setLocked(v) {
                locked = !!v;
                if (locked) { cancelDraft(); closeEditor(true); select(null); setTool("select"); measure = null; }
                refresh();
            },
            load(list, carriedList) {
                const norm = arr => (arr || []).filter(d => SAVED.has(d.kind))
                    .map(d => ({ id: d.id, kind: d.kind, text: d.text || undefined,
                                 name: d.name || undefined, icon: d.icon || undefined, tf: d.tf || undefined,
                                 style: Object.fromEntries(Object.entries(d.style || {}).filter(([, v]) => v != null)),
                                 points: d.points.map(([t, p]) => [toSeconds(t), p]) }));
                drawings = norm(list);
                carried = norm(carriedList);
                lastCommitted = clone(drawings);
                undo = []; redo = [];
                measure = null;
                select(null);
                refresh();
            },
            setImported(list) {
                imported = (list || []).filter(d => SAVED.has(d.kind))
                    .map(d => ({ ...d, points: d.points.map(([t, p]) => [toSeconds(t), p]) }));
                hoverImported = null;
                refresh();
            },
            setCarried(list) {
                carried = (list || []).filter(d => SAVED.has(d.kind))
                    .map(d => ({ ...d, points: d.points.map(([t, p]) => [toSeconds(t), p]) }));
                refresh();
            },
            setTool,
            get tool() { return tool; },
            // icon SVGs from the host: {id: svg}
            setIcons(map) {
                for (const [k, v] of Object.entries(map || {})) {
                    iconSvgs.set(k, v);
                    for (const key of [...iconImages.keys()]) if (key.startsWith(k + "|")) iconImages.delete(key);
                }
                updateStyleBar();
                refresh();
            },
            setMarkerIcon(id, icon) {
                const d = drawings.find(v => v.id === id);
                if (!d || d.kind !== "marker" || !icon) return;
                d.icon = icon;
                lastIcon = icon;
                commit();
                updateStyleBar();
            },
            deleteSelected() {
                if (!selectedId) return;
                drawings = drawings.filter(d => d.id !== selectedId);
                select(null);
                commit();
            },
            clearAll() {
                if (!drawings.length) return;
                drawings = [];
                select(null);
                commit();
            },
            undo() {
                if (!undo.length) return;
                redo.push(clone(drawings));
                restore(undo.pop());
            },
            redo() {
                if (!redo.length) return;
                undo.push(clone(drawings));
                restore(redo.pop());
            },
            get count() { return drawings.length; },
        };
        return api;
    }

    window.FxtDrawings = { create, POINTS };
})();
