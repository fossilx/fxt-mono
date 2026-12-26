// What the chart page uses from Vela, bundled into one script (the page loads from file://,
// where browsers refuse ES modules). `npm install && npm run build` rebuilds it.
export { VelaWorkspace } from "@luxalgo/vela/workspace";
export { registerNativeIndicator, stableSeriesId } from "@luxalgo/vela/plugin";
export { registerTheme, sharedBarStore } from "@luxalgo/vela";
