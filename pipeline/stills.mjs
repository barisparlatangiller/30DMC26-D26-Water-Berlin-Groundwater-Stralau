// Four still images of the chapters, 3200 × 2000 px, from the live page: node pipeline/stills.mjs
import { chromium } from "playwright"; import fs from "node:fs"; import http from "node:http"; import path from "node:path";
fs.mkdirSync("media", { recursive: true });
const T = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".woff2": "font/woff2", ".f32": "application/octet-stream" };
http.createServer((q, r) => { let u = decodeURIComponent(new URL(q.url, "http://x").pathname); const f = path.join("docs", u.endsWith("/") ? u + "index.html" : u);
  if (!fs.existsSync(f)) { r.writeHead(404); return r.end(); } r.writeHead(200, { "Content-Type": T[path.extname(f)] || "application/octet-stream" }); fs.createReadStream(f).pipe(r); }).listen(8143);
const br = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const p = await br.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 });
await p.route(/cdn\.jsdelivr\.net\/npm\/three@0\.160\.0\/(.*)/, r => { const m = r.request().url().match(/three@0\.160\.0\/(.*)$/); r.fulfill({ path: "/home/claude/d25/node_modules/three/" + m[1], contentType: "application/javascript" }); });
await p.goto("http://localhost:8143/"); await p.waitForFunction(() => window.__ready, null, { timeout: 180000 });
const names = ["01_the_visible_city", "02_the_invisible_water", "03_architecture_meets_water", "04_when_water_rises"];
for (let c = 0; c < 4; c++) {
  await p.evaluate(c => { APP26.chapter(c); document.body.classList.add("still"); }, c);
  await p.waitForTimeout(c === 3 ? 5200 : 2500);
  await p.evaluate(() => document.body.classList.add("still"));
  await p.screenshot({ path: `media/Day26_${names[c]}.png` }); console.log(names[c]);
}
await br.close(); process.exit(0);
