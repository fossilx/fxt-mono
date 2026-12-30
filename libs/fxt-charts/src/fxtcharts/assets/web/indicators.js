// Registers every Python indicator with the chart library, which then treats it like its own:
// Indicators menu, legend, settings dialog, panes, saved layouts, any number of copies.
window.registerPythonIndicators = (host, specs) => {
    "use strict";
    const { registerNativeIndicator, stableSeriesId } = window.VelaKit;

    function withOpacity(hex, opacity) {
        const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(hex);
        return m ? `rgba(${m.slice(1).map(h => parseInt(h, 16)).join(",")},${opacity})` : hex;
    }

    const running = window.fxtIndicators = new Set();            // for the console and the tests

    class PythonIndicator {
        constructor(spec) { this.spec = spec; this.ctx = null; this.reset(); }

        reset() { this.held = null; this.run = (this.run || 0) + 1; }

        start(ctx, inputs) { running.add(this); this.ctx = ctx; this.inputs = { ...inputs }; this.reset(); this.refresh(); }
        setInputs(inputs) { this.inputs = { ...this.inputs, ...inputs }; this.reset(); this.refresh(); }
        onBars() { this.refresh(); }
        onViewport() {}
        suspend() { this.hidden = true; }
        resume() { this.hidden = false; this.reset(); this.refresh(); }
        stop() { running.delete(this); this.ctx = null; this.run++; }

        // At most one request at a time; bars that arrive meanwhile lead to one more round.
        async refresh() {
            if (this.busy) { this.again = true; return; }
            this.busy = true;
            try {
                do { this.again = false; await this.ask(); } while (this.again && this.ctx && !this.hidden);
            } finally { this.busy = false; }
        }

        async ask() {
            const ctx = this.ctx, run = this.run;
            const bars = ctx && ctx.bars();
            if (!bars || !bars.length || this.hidden) return;
            const start = bars[0].time, end = bars[bars.length - 1].time;
            // Older history was loaded in front: start over. Otherwise only the newest bars changed.
            const fresh = !this.held || this.held.start !== start;
            let answer;
            try {
                answer = await host.request("indicator", {
                    id: this.spec.id, symbol: host.idOf(ctx.symbol), tf: ctx.timeframe,
                    params: this.inputs, start, end, since: fresh ? null : this.held.last });
            } catch (e) {
                // A mistake in it comes back with every bar: tell it once.
                if (run === this.run && this.failure !== e.message) {
                    this.failure = e.message;
                    host.call("pageError", `${this.spec.title}: ${e.message}`);
                }
                return;
            }
            this.failure = "";
            if (run !== this.run || !this.ctx) return;           // settings or market changed meanwhile
            if (fresh) this.held = { start, last: start, rows: new Map() };
            const keys = this.spec.plots.map(p => p.key);
            answer.time.forEach((t, i) => this.held.rows.set(t, keys.map(k => answer.values[k][i])));
            if (answer.time.length) this.held.last = answer.time[answer.time.length - 1];
            this.emit(ctx.bars());
        }

        emit(bars) {
            const { spec, inputs, held } = this;
            const color = c => c.startsWith("$") ? String(inputs[c.slice(1)]) : c;
            const id = (kind, title, ordinal) => stableSeriesId({ instanceId: "fxt." + spec.id, kind, title, ordinal });
            const ids = {};
            const series = spec.plots.map((p, n) => {
                ids[p.key] = id(p.kind, p.title, n);
                return {
                    id: ids[p.key], title: p.title, paneId: "", kind: p.kind,
                    // `base` belongs to bars and areas only: on a line it would pull zero into view
                    style: { color: color(p.color), width: p.width, lineStyle: p.style,
                             ...(["histogram", "columns", "area"].includes(p.kind) ? { base: 0 } : {}) },
                    points: bars.map(b => {
                        const row = held.rows.get(b.time);
                        const point = { time: b.time, value: row ? row[n] : null };
                        if (p.down_color && point.value < 0) point.color = color(p.down_color);
                        return point;
                    }),
                };
            });
            this.ctx.emit({
                series,
                fills: spec.fills.map((f, n) => ({
                    id: id("fill", f.top + "-" + f.bottom, n), paneId: "",
                    fromSeriesId: ids[f.top], toSeriesId: ids[f.bottom], color: withOpacity(color(f.color), f.opacity) })),
                priceLines: spec.levels.map((v, n) => ({
                    id: id("hline", v.title, n), paneId: "", price: v.price, title: v.title,
                    color: withOpacity(v.color, 0.6), lineStyle: "dashed", width: 1 })),
            });
        }
    }

    for (const spec of specs) {
        registerNativeIndicator({
            type: "fxt." + spec.id,
            title: spec.title + (spec.added ? "" : " (Python)"), // the library has its own of most of these
            shortTitle: spec.short,
            paneHint: spec.overlay ? "price" : "new",
            overlay: spec.overlay,
            multiInstance: true,
            waitsForHistory: true,
            inputsSchema: () => spec.inputs,
            defaultInputs: () => Object.fromEntries(spec.inputs.map(i => [i.key, i.defval])),
            create: () => new PythonIndicator(spec),
        });
    }
};
