// A City Above Water · Day 26 · real LoD2 buildings, DGM1 terrain and the 2020 groundwater surface, Rummelsburger Bucht / Stralau
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
const $ = s => document.querySelector(s);
const FILM = new URLSearchParams(location.search).has("film");
const CLS = [[0, 1, "#7fe0ee", "0–1 m"], [1, 2, "#3cc2dc", "1–2 m"], [2, 3, "#1a95c0", "2–3 m"], [3, 5, "#11689c", "3–5 m"], [5, 99, "#0b3f66", "> 5 m"]];
const clsOf = d => CLS.findIndex(c => d >= c[0] && d < c[1]);
const S = { ve: 3, ch: 0, sec: 0.47, layers: { bld: 1, ter: 1, gw: 1, wat: 1, sec: 1, zh: 0, wells: 1 }, rise: 0 };
window.S = S;

const f32 = async u => new Float32Array(await (await fetch(u)).arrayBuffer());
const M = await (await fetch("data/meta.json?v=1")).json();
const [TER, GW, ZH] = await Promise.all([f32("data/terrain.f32?v=1"), f32("data/gw.f32?v=1"), M.zehgw ? f32("data/zehgw.f32?v=1") : null]);
const BLD = await (await fetch("data/buildings.json?v=1")).json();
const WAT = await (await fetch("data/water.json?v=1")).json();
const NX = M.nx, NY = M.ny, R = M.res, Z0 = M.zbase;          // grid, metres per cell, base of the block (m NHN)
const at = (A, x, y) => { const c = Math.min(NX - 1, Math.max(0, Math.round(x / R - 0.5))), r = Math.min(NY - 1, Math.max(0, Math.round((M.h - y) / R - 0.5))); return A[r * NX + c]; };

// ── renderer, orthographic axonometric camera, soft studio light ──
const cv = $("#gl"), ren = new THREE.WebGLRenderer({ canvas: cv, antialias: true, preserveDrawingBuffer: true });
ren.setPixelRatio(Math.min(2, devicePixelRatio)); ren.shadowMap.enabled = true; ren.shadowMap.type = THREE.PCFSoftShadowMap; ren.localClippingEnabled = true;
ren.outputColorSpace = THREE.SRGBColorSpace;
const scene = new THREE.Scene(); scene.background = new THREE.Color(0xf4f1ea);
const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, -5000, 20000);
const ctr = new OrbitControls(cam, cv); ctr.enableDamping = true; ctr.dampingFactor = 0.08; ctr.minZoom = 0.6; ctr.maxZoom = 12; ctr.maxPolarAngle = Math.PI * 0.49;
scene.add(new THREE.HemisphereLight(0xffffff, 0xd9d2c4, 1.25));
const sun = new THREE.DirectionalLight(0xffffff, 1.45); sun.position.set(-900, 1400, 700); sun.castShadow = true;
sun.shadow.mapSize.set(4096, 4096); Object.assign(sun.shadow.camera, { left: -1400, right: 1400, top: 1400, bottom: -1400, near: 10, far: 5000 }); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.6;
scene.add(sun); scene.add(sun.target);
const W2 = M.w / 2, H2 = M.h / 2;
const P = (x, y, z) => new THREE.Vector3(x - W2, (z - Z0) * S.ve, -(y - H2));     // local metres → scene

// ── geometry builders (rebuilt when the vertical exaggeration changes) ──
const G = {}; const root = new THREE.Group(); scene.add(root);
const matT = new THREE.MeshLambertMaterial({ color: 0xe4e0d6 });
const matB = new THREE.MeshLambertMaterial({ color: 0xffffff, side: THREE.DoubleSide });
const matW = new THREE.MeshLambertMaterial({ color: 0x8fb1c4, transparent: true, opacity: 0.92 });
const matSoil = new THREE.MeshLambertMaterial({ color: 0xcfc5b2, side: THREE.DoubleSide });
const matSat = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide, transparent: true, opacity: 0.94 });
const matGW = new THREE.MeshLambertMaterial({ vertexColors: true, transparent: true, opacity: 0.78, side: THREE.DoubleSide, depthWrite: false });
const matZH = new THREE.MeshBasicMaterial({ color: 0x0b4f78, wireframe: true, transparent: true, opacity: 0.18 });
const matSecSoil = new THREE.MeshLambertMaterial({ color: 0xbfb39c, side: THREE.DoubleSide });
const matSecSat = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide });
const deepC = new THREE.Color("#0b3f66"), cyC = new THREE.Color("#33c3dd");

function gridMesh(A, mat, colorFn, zAdd = 0) {
  const pos = [], col = [], idx = [];
  for (let r = 0; r < NY; r++) for (let c = 0; c < NX; c++) {
    const z = A[r * NX + c]; const v = P((c + 0.5) * R, M.h - (r + 0.5) * R, (isFinite(z) ? z : Z0) + zAdd); pos.push(v.x, v.y, v.z);
    if (colorFn) { const k = colorFn(r * NX + c); col.push(k.r, k.g, k.b); }
  }
  for (let r = 0; r < NY - 1; r++) for (let c = 0; c < NX - 1; c++) {
    const a = r * NX + c, b = a + 1, d = a + NX, e = d + 1;
    if ([a, b, d, e].some(i => !isFinite(A[i]))) continue;
    idx.push(a, d, b, b, d, e);
  }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  if (colorFn) g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.setIndex(idx); g.computeVertexNormals(); return new THREE.Mesh(g, mat);
}
const depthCol = i => { const d = TER[i] - gwNow(i); const k = clsOf(Math.max(0, d)); return new THREE.Color(CLS[Math.max(0, k)][2]); };
const gwNow = i => (S.rise > 0 && ZH && isFinite(ZH[i])) ? GW[i] + (Math.max(ZH[i], GW[i]) - GW[i]) * S.rise : GW[i];

function walls() {          // the four sides of the block: soil above the groundwater, saturated sediment below
  const soil = [], sat = [], scol = [];
  const edge = (pts) => {
    for (let k = 0; k < pts.length - 1; k++) {
      const [x1, y1] = pts[k], [x2, y2] = pts[k + 1];
      const t1 = at(TER, x1, y1), t2 = at(TER, x2, y2); let g1 = gwAt(x1, y1), g2 = gwAt(x2, y2);
      if (!isFinite(g1)) g1 = Math.min(t1, Z0); if (!isFinite(g2)) g2 = Math.min(t2, Z0);
      const q = (x, y, z) => P(x, y, z).toArray();
      soil.push(...q(x1, y1, g1), ...q(x2, y2, g2), ...q(x2, y2, t2), ...q(x1, y1, g1), ...q(x2, y2, t2), ...q(x1, y1, t1));
      const a = q(x1, y1, Z0), b = q(x2, y2, Z0), c = q(x2, y2, g2), d = q(x1, y1, g1);
      sat.push(...a, ...b, ...c, ...a, ...c, ...d);
      [deepC, deepC, cyC, deepC, cyC, cyC].forEach(k => scol.push(k.r, k.g, k.b));
    }
  };
  const n = 120, L = (f) => Array.from({ length: n + 1 }, (_, i) => f(i / n));
  edge(L(t => [t * M.w, 0.01])); edge(L(t => [M.w - 0.01, t * M.h])); edge(L(t => [(1 - t) * M.w, M.h - 0.01])); edge(L(t => [0.01, (1 - t) * M.h]));
  const g1 = new THREE.BufferGeometry(); g1.setAttribute("position", new THREE.Float32BufferAttribute(soil, 3)); g1.computeVertexNormals();
  const g2 = new THREE.BufferGeometry(); g2.setAttribute("position", new THREE.Float32BufferAttribute(sat, 3)); g2.setAttribute("color", new THREE.Float32BufferAttribute(scol, 3)); g2.computeVertexNormals();
  const grp = new THREE.Group(); grp.add(new THREE.Mesh(g1, matSoil), new THREE.Mesh(g2, matSat)); return grp;
}
const gwAt = (x, y) => { const c = Math.min(NX - 1, Math.max(0, Math.round(x / R - 0.5))), r = Math.min(NY - 1, Math.max(0, Math.round((M.h - y) / R - 0.5))); return gwNow(r * NX + c); };

function buildings() {
  const pos = [], ids = [];
  const tri = (ring, b) => {          // buildings keep their true height on the exaggerated ground
    const z0 = BLD[b].z0, pts = ring.map(p => P(p[0], p[1], z0 + (p[2] - z0) / S.ve));
    if (pts.length > 4) {             // ear clipping in the polygon's own plane for concave roofs
      const n = new THREE.Vector3(); for (let i = 0; i < pts.length; i++) { const a = pts[i], c = pts[(i + 1) % pts.length]; n.x += (a.y - c.y) * (a.z + c.z); n.y += (a.z - c.z) * (a.x + c.x); n.z += (a.x - c.x) * (a.y + c.y); }
      const ax = Math.abs(n.x) > Math.abs(n.y) && Math.abs(n.x) > Math.abs(n.z) ? 0 : Math.abs(n.y) > Math.abs(n.z) ? 1 : 2;
      const p2 = pts.map(p => ax === 0 ? new THREE.Vector2(p.y, p.z) : ax === 1 ? new THREE.Vector2(p.x, p.z) : new THREE.Vector2(p.x, p.y));
      const tris = THREE.ShapeUtils.triangulateShape(p2.slice(0, p2[0].equals(p2[p2.length - 1]) ? -1 : undefined), []);
      tris.forEach(t => t.forEach(i => { pos.push(pts[i].x, pts[i].y, pts[i].z); ids.push(b); }));
    } else for (let i = 1; i < pts.length - 1; i++) [pts[0], pts[i], pts[i + 1]].forEach(p => { pos.push(p.x, p.y, p.z); ids.push(b); });
  };
  BLD.forEach((b, k) => { b.r.forEach(r => tri(r, k)); b.w.forEach(r => tri(r, k)); });
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.computeVertexNormals();
  const m = new THREE.Mesh(g, matB); m.castShadow = true; m.receiveShadow = true; m.userData.ids = ids; return m;
}

function water() {
  const grp = new THREE.Group();
  WAT.forEach(w => {
    const sh = new THREE.Shape(w.rings[0].map(p => new THREE.Vector2(p[0] - W2, p[1] - H2)));
    w.rings.slice(1).forEach(h => sh.holes.push(new THREE.Path(h.map(p => new THREE.Vector2(p[0] - W2, p[1] - H2)))));
    const g = new THREE.ShapeGeometry(sh); g.rotateX(-Math.PI / 2);
    const m = new THREE.Mesh(g, matW); m.position.y = (w.z - Z0) * S.ve + 0.05; m.receiveShadow = true; grp.add(m);
  });
  return grp;
}

function wells() {
  const grp = new THREE.Group(); const mat = new THREE.MeshBasicMaterial({ color: 0x0b3f66 });
  (M.wells || []).forEach(w => {
    const t = at(TER, w.x, w.y), top = P(w.x, w.y, t + 6 / S.ve), bot = P(w.x, w.y, Z0 + 1);
    const g = new THREE.CylinderGeometry(1.3, 1.3, top.y - bot.y, 8); const m = new THREE.Mesh(g, mat); m.position.set(top.x, (top.y + bot.y) / 2, top.z); grp.add(m);
    const s = new THREE.Mesh(new THREE.SphereGeometry(4, 12, 8), mat); s.position.copy(top); grp.add(s);
  });
  return grp;
}

// the cross-section: a vertical slice along x = const (moved with the slider), soil above, saturated sediment below
function section() {
  const x = S.sec * M.w, n = 240, soil = [], sat = [], scol = [], line = [];
  for (let k = 0; k < n; k++) {
    const y1 = k / n * M.h, y2 = (k + 1) / n * M.h;
    const t1 = at(TER, x, y1), t2 = at(TER, x, y2); let g1 = gwAt(x, y1), g2 = gwAt(x, y2);
    if (!isFinite(g1)) g1 = t1; if (!isFinite(g2)) g2 = t2;
    const q = (y, z) => P(x, y, z).toArray();
    soil.push(...q(y1, g1), ...q(y2, g2), ...q(y2, t2), ...q(y1, g1), ...q(y2, t2), ...q(y1, t1));
    const a = q(y1, Z0), b = q(y2, Z0), c = q(y2, g2), d = q(y1, g1); sat.push(...a, ...b, ...c, ...a, ...c, ...d);
    [deepC, deepC, cyC, deepC, cyC, cyC].forEach(k => scol.push(k.r, k.g, k.b));
  }
  const g1 = new THREE.BufferGeometry(); g1.setAttribute("position", new THREE.Float32BufferAttribute(soil, 3)); g1.computeVertexNormals();
  const g2 = new THREE.BufferGeometry(); g2.setAttribute("position", new THREE.Float32BufferAttribute(sat, 3)); g2.setAttribute("color", new THREE.Float32BufferAttribute(scol, 3)); g2.computeVertexNormals();
  const grp = new THREE.Group(); grp.add(new THREE.Mesh(g1, matSecSoil), new THREE.Mesh(g2, matSecSat));
  return grp;
}

const CLIP = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);          // cuts away everything east of the section in chapter 03
function rebuild(what = "all") {
  const put = (k, o) => { if (G[k]) { root.remove(G[k]); G[k].traverse(q => q.geometry && q.geometry.dispose()); } G[k] = o; root.add(o); };
  if (what === "all" || what === "ter") { const t = gridMesh(TER, matT); t.receiveShadow = true; put("ter", t); put("walls", walls()); put("wat", water()); put("wells", wells()); }
  if (what === "all") put("bld", buildings());
  if (what === "all" || what === "gw" || what === "ter") { put("gw", gridMesh(GW.map((_, i) => gwNow(i)), matGW, depthCol)); put("walls", walls()); if (ZH) put("zh", gridMesh(ZH, matZH)); }
  put("sec", section());
  apply();
}
function apply() {
  const L = S.layers, cut = S.ch === 2;
  G.bld.visible = !!L.bld; G.ter.visible = !!L.ter; G.wat.visible = !!L.wat; G.gw.visible = !!L.gw; G.sec.visible = !!L.sec && (S.ch >= 2);
  G.wells.visible = !!L.wells && S.ch === 1; if (G.zh) G.zh.visible = !!L.zh;
  CLIP.constant = S.sec * M.w - W2;
  [matT, matB, matW, matSoil, matSat, matGW, matZH].forEach(m => { m.clippingPlanes = cut ? [CLIP] : []; m.needsUpdate = true; });
  const ghost = S.ch === 1 || S.ch === 3;            // see through the city to the water below
  matT.opacity = ghost ? 0.16 : 1; matT.transparent = ghost; matT.depthWrite = !ghost;
  matB.opacity = ghost ? 0.22 : 1; matB.transparent = ghost; matB.depthWrite = !ghost;
  matW.opacity = ghost ? 0.25 : 0.92; matGW.opacity = ghost ? 0.95 : 0.78;
  $("#vev").textContent = "×" + S.ve; $("#vel").textContent = S.ve === 1 ? "no vertical exaggeration" : `ground & water ×${S.ve} · buildings true height`; 
  profile();
}

// ── chapters ──
const ST = M.stats;
const f1 = v => v == null ? "–" : v.toFixed(1).replace("-0.0", "0.0");
const CH = [
  { k: "01 · The visible city", t: "Stralau, as built", p: `${BLD.length.toLocaleString("en")} real buildings from Berlin's LoD2 model with their true roofs, on a 1 m terrain model. The peninsula sits between the Spree and Rummelsburger Bucht, a few metres above the water.`,
    n: [[BLD.length.toLocaleString("en"), "LoD2 buildings"], [f1(ST.terrain.min) + "–" + f1(ST.terrain.max), "terrain, m above sea level (NHN)"], [M.water_area_pct + "%", "of the area is open water"]], cam: [-0.62, 0.62, 0.72], z: 1.15 },
  { k: "02 · The invisible water", t: "A second surface, just below", p: `Under the streets the sand is full of water. The 2020 groundwater surface lies at a median of ${f1(ST.depth.median)} m below ground; ${ST.shallow_pct}% of the land has groundwater within 2 m. It is water held in the pores of sand and gravel, not an underground lake.`,
    n: [[f1(ST.depth.median) + " m", "median depth to groundwater"], [ST.shallow_pct + "%", "of the land within 2 m"], [f1(ST.depth.min) + "–" + f1(ST.depth.max) + " m", "range of depths"]], cam: [-0.62, 0.42, 0.72], z: 1.15 },
  { k: "03 · Architecture meets water", t: "Cut through the peninsula", p: `A vertical section through terrain, buildings and groundwater. Move the line on the right. Under ${ST.bld_shallow_pct}% of the building footprints the groundwater is less than 2 m below the ground; that is where basements meet the water table.`,
    n: [[ST.bld_shallow_pct + "%", "of buildings over groundwater < 2 m"], [f1(ST.bld_depth_median) + " m", "median depth under buildings"], ["×6", "ground & water scale; buildings true"]], cam: [0.97, 0.22, 0.12], z: 1.9, ve: 6 },
  { k: "04 · When water rises", t: "The highest level to expect", p: M.zehgw ? `Berlin's zeHGW map gives the highest groundwater level to expect. Here it lies a median of ${f1(ST.rise_median)} m above the 2020 surface, up to about ${f1(ST.rise_max)} m in most places. Watch the surface rise; ${ST.rise_shallow_pct}% of the land would then have groundwater within 1 m.` : "The expected highest groundwater level (zeHGW) is not available for this area in the open data.",
    n: M.zehgw ? [[f1(ST.rise_median) + " m", "median rise to zeHGW"], [f1(ST.rise_max) + " m", "rise on 99% of the land, at most"], [ST.rise_shallow_pct + "%", "of land within 1 m at zeHGW"]] : [], cam: [-0.6, 0.38, 0.75], z: 1.2 }];
let camGoal = null;
function chapter(c) {
  S.ch = c; document.body.className = "ch" + c + (FILM ? " film" : "");
  document.querySelectorAll("#chap button").forEach(b => b.classList.toggle("on", +b.dataset.c === c));
  const h = CH[c]; $("#sk").textContent = h.k; $("#st").textContent = h.t; $("#sp").innerHTML = h.p;
  $("#nums").innerHTML = h.n.map(([a, b]) => `<div><b>${a}</b><span>${b}</span></div>`).join("");
  $("#profile").hidden = c !== 2;
  S.layers.zh = c === 3 ? 1 : 0; document.querySelector('[data-l="zh"]').checked = !!S.layers.zh;
  if (c !== 3 && S.rise) { S.rise = 0; rebuild("gw"); }
  if (c === 3 && ZH) riseAnim();
  const ve = h.ve || 3; if (ve !== S.ve) { S.ve = ve; $("#ve").value = ve; rebuild(); }
  camGoal = { dir: new THREE.Vector3(...h.cam).normalize(), zoom: h.z, t0: performance.now() };
  apply();
}
function riseAnim() { const t0 = performance.now(); const step = () => { if (S.ch !== 3) return; const k = Math.min(1, (performance.now() - t0) / 3500); S.rise = k * k * (3 - 2 * k); rebuild("gw"); if (k < 1) requestAnimationFrame(step); }; step(); }
window.APP26 = { chapter, rebuild, S, setRise: k => { S.rise = k; rebuild("gw"); }, setSec: v => { S.sec = v; rebuild("sec"); }, cam, ctr, M, render: (sh) => { if (sh !== undefined) { ren.shadowMap.autoUpdate = false; ren.shadowMap.needsUpdate = !!sh; } ren.render(scene, cam); } };

// ── profile (SVG) along the section ──
function profile() {
  if (S.ch !== 2) return; const x = S.sec * M.w, n = 400, sv = $("#pf"); const zs = [], gs = [], bs = [];
  for (let k = 0; k <= n; k++) { const y = k / n * M.h; zs.push(at(TER, x, y)); gs.push(gwAt(x, y)); }
  BLD.forEach(b => { b.g.forEach(r => { const xs = r.map(p => p[0]); if (Math.min(...xs) <= x && Math.max(...xs) >= x) { const ys = r.map(p => p[1]); bs.push([Math.min(...ys), Math.max(...ys), b.z0, b.z1]); } }); });
  const zmin = Math.min(...gs.filter(isFinite), ...zs) - 2, zmax = Math.max(...zs) + 3, VE = S.ve * 4;
  const X = y => y / M.h * 1000, Y = z => 210 - (z - zmin) / Math.max(1, (zmax - zmin)) * 200;
  $("#pfve").textContent = `· ground & water ×${Math.round((200 / (zmax - zmin)) / (1000 / M.h) * (sv.clientWidth / 1000) / (sv.clientHeight / 220))} · buildings true height`;
  const pts = (a) => a.map((z, k) => `${X(k / n * M.h).toFixed(1)},${Y(isFinite(z) ? z : zmin).toFixed(1)}`).join(" ");
  sv.innerHTML = `<polygon points="0,220 ${pts(gs)} 1000,220" fill="url(#gg)"/><defs><linearGradient id="gg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#33c3dd"/><stop offset="1" stop-color="#0b3f66"/></linearGradient></defs>
    <polygon points="${pts(gs)} ${pts(zs).split(" ").reverse().join(" ")}" fill="#d8cfbd"/>
    ${bs.map(b => { const hp = (b[3] - b[2]) * 1000 / M.h; return `<rect x="${X(b[0])}" y="${Y(b[2]) - hp}" width="${Math.max(1, X(b[1]) - X(b[0]))}" height="${hp}" fill="#fff" stroke="#1d2327" stroke-width=".6"/>`; }).join("")}
    <polyline points="${pts(zs)}" fill="none" stroke="#1d2327" stroke-width="1.2"/><polyline points="${pts(gs)}" fill="none" stroke="#0b4f78" stroke-width="1.4" stroke-dasharray="4 3"/>
    <text x="6" y="14" font-size="11" font-family="JetBrains Mono" fill="#6b7177">S</text><text x="986" y="14" font-size="11" font-family="JetBrains Mono" fill="#6b7177">N</text>
    <text x="6" y="${Y(zmax - 1) + 12}" font-size="10" font-family="JetBrains Mono" fill="#6b7177">${zmax.toFixed(0)} m NHN</text><text x="6" y="206" font-size="10" font-family="JetBrains Mono" fill="#6b7177">${zmin.toFixed(0)} m</text>`;
}

// ── UI ──
$("#legend").innerHTML = CLS.map((c, i) => `<div class="row"><i style="background:${c[2]}"></i>${c[3]}<em>${ST.class_pct[i]}%</em></div>`).join("") + `<div class="row" style="color:#6b7177;font-size:11px;margin-top:4px">share of the land area · 2020</div>`;
if (!ZH) $("#lzh").style.display = "none"; if (!(M.wells || []).length) $("#lwl").style.display = "none";
document.querySelectorAll("#chap button").forEach(b => b.onclick = () => chapter(+b.dataset.c));
document.querySelectorAll("[data-l]").forEach(i => i.onchange = () => { S.layers[i.dataset.l] = i.checked ? 1 : 0; apply(); });
$("#ve").oninput = e => { S.ve = +e.target.value; rebuild(); };
$("#secp").oninput = e => { S.sec = +e.target.value; rebuild("sec"); if (S.ch !== 2) chapter(2); };
$("#about").onclick = () => { $("#drawer").hidden = false; }; $("#dclose").onclick = () => { $("#drawer").hidden = true; };
$("#method").innerHTML = M.method_html;

// click a building
const ray = new THREE.Raycaster(); let down = null;
cv.addEventListener("pointerdown", e => down = [e.clientX, e.clientY]);
cv.addEventListener("pointerup", e => {
  if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
  const p = new THREE.Vector2(e.clientX / innerWidth * 2 - 1, -e.clientY / innerHeight * 2 + 1); ray.setFromCamera(p, cam);
  const hit = G.bld.visible && ray.intersectObject(G.bld)[0];
  if (!hit) { $("#card").hidden = true; return; }
  const b = BLD[G.bld.userData.ids[hit.face.a]]; const d = b.dep || {};
  $("#card").hidden = false;
  $("#card").innerHTML = `<div class="k">Building · LoD2</div><h3>${b.a.function ? fn(b.a.function) : "Building"}</h3>
    <div class="r"><span>Height</span><b>${(b.z1 - b.z0).toFixed(1)} m</b></div>
    <div class="r"><span>Footprint</span><b>${Math.round(b.area)} m²</b></div>
    <div class="r"><span>Ground level</span><b>${b.z0.toFixed(1)} m NHN</b></div>
    <div class="r"><span>Groundwater 2020 below it</span><b>${d.med != null ? d.med.toFixed(1) + " m" : "–"}</b></div>
    <div class="r"><span>… shallowest / deepest</span><b>${d.min != null ? d.min.toFixed(1) + " / " + d.max.toFixed(1) + " m" : "–"}</b></div>
    ${d.zh != null ? `<div class="r"><span>At highest expected level</span><b>${d.zh.toFixed(1)} m</b></div>` : ""}
    <div class="note">ID ${b.id}. Depth from terrain to the 2020 groundwater surface under the footprint. Not a statement about basements or damage.</div>`;
});
const FN = { "31001_1000": "Residential building", "31001_2000": "Commercial building", "31001_3000": "Public building", "31001_1010": "Residential building", "31001_2463": "Garage", "31001_1313": "Garden house" };
const fn = c => FN[c] || (String(c).startsWith("31001_1") ? "Residential building" : String(c).startsWith("31001_2") ? "Commercial building" : String(c).startsWith("31001_3") ? "Public building" : "Building");

// ── loop ──
function resize() { const a = innerWidth / innerHeight, s = 1250; cam.left = -s * a; cam.right = s * a; cam.top = s; cam.bottom = -s; cam.updateProjectionMatrix(); ren.setSize(innerWidth, innerHeight, false); }
addEventListener("resize", resize); resize();
const D0 = 3000; cam.position.set(-0.62 * D0, 0.62 * D0, 0.72 * D0); cam.zoom = 1.15; cam.updateProjectionMatrix(); ctr.target.set(0, 0, 0);
rebuild(); chapter(0);
function frame(now) {
  if (camGoal && FILM) camGoal = null;
  if (camGoal) {
    const k = Math.min(1, (now - camGoal.t0) / 1200), e = k * k * (3 - 2 * k);
    const cur = cam.position.clone().sub(ctr.target).normalize(), dir = cur.lerp(camGoal.dir, e * 0.25 + (k === 1 ? 1 : 0)).normalize();
    cam.position.copy(ctr.target).addScaledVector(dir, D0); cam.zoom += (camGoal.zoom - cam.zoom) * (k === 1 ? 1 : 0.12); cam.updateProjectionMatrix();
    if (k === 1) camGoal = null;
  }
  if (window.__manual) return;
  if (!FILM) ctr.update(); ren.render(scene, cam); requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
window.__ready = true;
