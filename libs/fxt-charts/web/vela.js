// What the chart page uses from Vela, bundled into one script (the page loads from file://,
// where browsers refuse ES modules). `npm install && npm run build` rebuilds it.
export { VelaWorkspace, layoutForGrid } from "@luxalgo/vela/workspace";
export { registerNativeIndicator, registerRendererLayer, stableSeriesId } from "@luxalgo/vela/plugin";
export { sharedBarStore } from "@luxalgo/vela";
