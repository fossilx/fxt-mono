import { copyFileSync, readdirSync, readFileSync, writeFileSync } from "node:fs";

const to = "../src/fxtcharts/assets/web/vendor/", vela = "node_modules/@luxalgo/vela/";
copyFileSync(vela + "LICENSE", to + "LICENSE-vela.txt");
copyFileSync(vela + "NOTICE", to + "NOTICE-vela.txt");
const version = dir => JSON.parse(readFileSync(dir + "package.json"));
writeFileSync(to + "VERSION", "@luxalgo/vela " + version(vela).version + "\n");

// Everything bundled along with it (esbuild is only the build tool).
const dirs = readdirSync("node_modules").filter(n => !n.startsWith(".")).flatMap(n =>
    n.startsWith("@") ? readdirSync("node_modules/" + n).map(m => `${n}/${m}`) : [n])
    .filter(n => !n.includes("esbuild") && n !== "@luxalgo/vela");
const text = dirs.sort().map(n => {
    const dir = `node_modules/${n}/`, p = version(dir);
    const file = readdirSync(dir).find(f => /^licen[cs]e/i.test(f));
    return `${n} ${p.version} (${p.license})\n\n${file ? readFileSync(dir + file, "utf8").trim() : "See " + (p.homepage || n)}\n`;
});
writeFileSync(to + "LICENSES-third-party.txt", text.join("\n" + "-".repeat(70) + "\n\n"));
