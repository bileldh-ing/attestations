// Construit les bundles servis localement (aucune dépendance CDN) dans ../static/vendor.
import { build } from "esbuild";
import { cpSync, mkdirSync, copyFileSync, existsSync } from "node:fs";

const out = new URL("../static/vendor/", import.meta.url).pathname;
mkdirSync(out + "grapesjs", { recursive: true });
mkdirSync(out + "licenses", { recursive: true });

await build({
  entryPoints: ["src_zxing.js"],
  bundle: true,
  minify: true,
  format: "iife",
  globalName: "ZXingBrowser",
  target: ["es2019"],
  outfile: out + "zxing-browser.min.js",
  legalComments: "eof",
});

copyFileSync("node_modules/grapesjs/dist/grapes.min.js", out + "grapesjs/grapes.min.js");
copyFileSync("node_modules/grapesjs/dist/css/grapes.min.css", out + "grapesjs/grapes.min.css");
for (const [pkg, name] of [["grapesjs", "grapesjs-LICENSE.txt"], ["@zxing/browser", "zxing-browser-LICENSE.txt"], ["@zxing/library", "zxing-library-LICENSE.txt"]]) {
  const p = `node_modules/${pkg}/LICENSE`;
  if (existsSync(p)) copyFileSync(p, out + "licenses/" + name);
}
console.log("Bundles écrits dans", out);

// ---- Polices locales (SIL OFL 1.1) — aucune dépendance CDN au rendu PDF.
import { readFileSync, writeFileSync } from "node:fs";
const fontsOut = new URL("../static/fonts/", import.meta.url).pathname;
mkdirSync(fontsOut, { recursive: true });
const FAMILIES = {
  "playfair-display": ["400", "700", "400-italic"],
  "cormorant-garamond": ["400", "600", "400-italic"],
  "inter": ["400", "500", "700"],
  "montserrat": ["400", "600", "800"],
  "great-vibes": ["400"],
  "amiri": ["400", "700"],
  "noto-naskh-arabic": ["400", "700"],
  "cinzel": ["400", "700"],
  "eb-garamond": ["400", "600", "400-italic"],
  "lora": ["400", "700", "400-italic"],
  "source-sans-3": ["400", "600", "700"],
  "oswald": ["400", "600"],
};
const KEEP = ["-latin-", "-latin-ext-", "-arabic-"];
let css = "/* Généré par frontend/build.mjs — polices Fontsource (SIL Open Font License 1.1). */\n";
for (const [fam, weights] of Object.entries(FAMILIES)) {
  for (const w of weights) {
    const src = readFileSync(`node_modules/@fontsource/${fam}/${w}.css`, "utf8");
    for (const block of src.split("@font-face").slice(1)) {
      const m = block.match(/url\(\.\/files\/([^)]+\.woff2)\)/);
      if (!m || !KEEP.some((k) => m[1].includes(k))) continue;
      copyFileSync(`node_modules/@fontsource/${fam}/files/${m[1]}`, fontsOut + m[1]);
      css += "@font-face" + block.replace(/url\(\.\/files\/([^)]+\.woff2)\)\s*format\(woff2\)(,\s*url\([^)]+\)\s*format\(woff\))?/, "url(__FONT_BASE__/$1) format('woff2')").replace(/font-display: swap;/, "font-display: block;");
    }
  }
  const lic = `node_modules/@fontsource/${fam}/LICENSE`;
  if (existsSync(lic)) copyFileSync(lic, out + `licenses/font-${fam}-LICENSE.txt`);
}
writeFileSync(fontsOut + "fonts.template.css", css);
console.log("Polices écrites dans", fontsOut);
writeFileSync(fontsOut + "fonts.editor.css", css.replaceAll("__FONT_BASE__", "/app/static/fonts"));
