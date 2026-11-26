// LinkedIn video (1080 × 1350, ~30 s) from the live page: the four chapters, then a summary card.
//   node pipeline/film.mjs [TEST=s1,s2] → media/day26_city_above_water.mp4
import { chromium } from "playwright"; import fs from "node:fs"; import http from "node:http"; import path from "node:path"; import { spawn } from "node:child_process";
const W = 1080, H = 1350, FPS = 30, DUR = 30, OUT = "media"; fs.mkdirSync(OUT, { recursive: true });
const T = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".woff2": "font/woff2", ".f32": "application/octet-stream" };
http.createServer((q, r) => { let u = decodeURIComponent(new URL(q.url, "http://x").pathname); const f = path.join("docs", u.endsWith("/") ? u + "index.html" : u);
  if (!fs.existsSync(f)) { r.writeHead(404); return r.end(); } r.writeHead(200, { "Content-Type": T[path.extname(f)] || "application/octet-stream" }); fs.createReadStream(f).pipe(r); }).listen(+(process.env.PORT || 8142));
const br = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const p = await br.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
await p.route(/cdn\.jsdelivr\.net\/npm\/three@0\.160\.0\/(.*)/, r => { const m = r.request().url().match(/three@0\.160\.0\/(.*)$/); r.fulfill({ path: "/home/claude/d25/node_modules/three/" + m[1], contentType: "application/javascript" }); });
p.on("pageerror", e => console.log("ERR", e.message));
await p.goto(`http://localhost:${process.env.PORT || 8142}/?film=1`); await p.waitForFunction(() => window.__ready, null, { timeout: 180000 });
await p.evaluate(() => {
  const S = APP26.S, M = APP26.M, st = M.stats, o = document.createElement("div"); o.id = "outro"; document.body.appendChild(o);
  const f1 = v => v.toFixed(1);
  o.innerHTML = `<div class="c"><div class="eb">#30DayMapChallenge · Day 26 · Water</div><h2>The city stands on water</h2>
    <p>Under Stralau the groundwater is never far away: it fills the sand and gravel a few metres below every street.</p>
    <div class="g"><div><b>${f1(st.depth.median)} m</b><span>median depth to groundwater (2020)</span></div><div><b>${st.shallow_pct}%</b><span>of the land within 2 m</span></div>
    <div><b>${st.bld_shallow_pct}%</b><span>of buildings over groundwater less than 2 m below</span></div></div>
    <div class="f">Rummelsburger Bucht &amp; Stralau, Berlin · LoD2, DGM1, Umweltatlas Flurabstand 2020${M.zehgw ? ", zeHGW" : ""} · Geoportal Berlin (dl-de/zero-2-0) · interactive 3D: link in the post</div></div>`;
  window.FILM = (t) => {
    const e = x => x < 0 ? 0 : x > 1 ? 1 : x * x * (3 - 2 * x), cl = (x, a, b) => e((x - a) / (b - a));
    const ch = t < 7 ? 0 : t < 14 ? 1 : t < 21.5 ? 2 : 3;
    if (S.ch !== ch) { APP26.chapter(ch); }
    const D = 3000, cam = APP26.cam, ctr = APP26.ctr; let az, el, zoom;
    if (ch === 0) { az = -2.35 + 0.35 * cl(t, 0, 7); el = 0.55; zoom = 0.82 + 0.1 * cl(t, 0, 7); }
    else if (ch === 1) { az = -2.0 + 0.25 * cl(t, 7, 14); el = 0.55 - 0.22 * cl(t, 7, 9); zoom = 0.92; }
    else if (ch === 2) { az = 0.62 + 0.2 * cl(t, 14, 21.5); el = 0.42; zoom = 0.8; const k = cl(t, 15, 21); if (Math.abs(S.sec - (0.3 + 0.4 * k)) > 0.004) APP26.setSec(0.3 + 0.4 * k); }
    else { az = -2.2 + 0.3 * cl(t, 21.5, 30); el = 0.5; zoom = 0.9; }
    cam.position.set(Math.cos(el) * Math.cos(az) * D, Math.sin(el) * D, Math.cos(el) * Math.sin(az) * -D); cam.zoom = zoom; { const dy = ch === 2 ? 165 : 70; cam.setViewOffset(1080, 1350, ch === 2 ? 110 : 0, dy, 1080, 1350); } cam.updateProjectionMatrix(); ctr.target.set(0, 0, 0); cam.lookAt(0, 0, 0);
    if (ch === 3 && M.zehgw) { const r = cl(t, 22.5, 26.5); if (Math.abs(S.rise - r) > 0.01 || (r === 1 && S.rise !== 1)) APP26.setRise(r); }
    const k = cl(t, 26.6, 27.4), c = document.querySelector("#outro .c"); c.style.opacity = k; c.style.transform = `translateY(${(1 - k) * 30}px)`;
    document.querySelector("#story").style.opacity = 1 - k; if (S.ch === 2) document.querySelector("#profile").style.opacity = 1 - k;
  };
  window.__stopAnim = true; window.__manual = true; window.__lastCh = -1; window.__n = 0;
});
const TEST = process.env.TEST ? process.env.TEST.split(",").map(Number) : null;
const F0 = +(process.env.F0 || 0), F1 = +(process.env.F1 || DUR * FPS), NAME = process.env.NAME || "day26_city_above_water";
const frames = TEST || Array.from({ length: F1 - F0 }, (_, n) => (F0 + n) / FPS);
let ff;
if (!TEST) ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", `${OUT}/${NAME}.tmp.mp4`], { stdio: ["pipe", "inherit", "inherit"] });
for (const t of frames) {
  await p.evaluate(t => { FILM(t); const ch = APP26.S.ch; const sh = ch !== __lastCh || (ch === 2 && __n % 8 === 0) || (ch === 3 && __n % 8 === 0); __lastCh = ch; __n++; APP26.render(sh); }, t); await p.waitForTimeout(TEST ? 300 : 10);
  const buf = await p.screenshot({ type: "jpeg", quality: 92 });
  if (TEST) fs.writeFileSync(`${OUT}/test_${t}.jpg`, buf); else if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once("drain", r));
}
if (!TEST) { ff.stdin.end(); await new Promise(r => ff.on("close", r)); fs.renameSync(`${OUT}/${NAME}.tmp.mp4`, `${OUT}/${NAME}.mp4`); }
await br.close(); process.exit(0);
