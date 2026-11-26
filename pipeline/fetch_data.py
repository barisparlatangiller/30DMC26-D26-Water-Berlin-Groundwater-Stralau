#!/usr/bin/env python3
"""Day 26 · A City Above Water — download the official Berlin open data for Rummelsburger Bucht / Stralau.

Run on your Mac, from the Day 26 folder:
    python3 03_scripts/fetch_data.py

Only the Python standard library and the system `curl` are used (no pip installs).
It resolves the INSPIRE ATOM feeds and WFS services itself, downloads only what touches the study area,
clips the big tiles (DGM1, LoD2) to the area so they are small, and writes a source manifest.
Everything lands in 01_raw_data/. Re-running uses the cache.
"""
import json, re, subprocess, sys, zipfile, hashlib, struct, time, io, os
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin, urlencode, quote

# study area, EPSG:25833 (ETRS89 / UTM 33N): 2 × 2 km around the Stralau peninsula and Rummelsburger Bucht
BBOX = (395700, 5816300, 397700, 5818300)
PAD = 100                                  # a little margin when picking tiles
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "01_raw_data"; FEEDS = RAW / "_feeds"
for d in ["01_raw_data", "02_processed_data", "03_scripts", "04_models", "05_visualizations", "06_webapp", "07_exports", "08_documentation"]:
    (ROOT / d).mkdir(exist_ok=True)
FEEDS.mkdir(parents=True, exist_ok=True)
LOG = []

ATOM = {   # dataset -> service feed
    "flurabstand_2020": "https://gdi.berlin.de/data/ua_flurabstand_2020/atom/",
    "dgm1": "https://gdi.berlin.de/data/dgm1/atom/",
    "lod2": "https://gdi.berlin.de/data/a_lod2/atom/",
}
PORTAL = {  # dataset -> daten.berlin.de page (the WFS address is read from it)
    "grundwassergleichen_2020": "https://daten.berlin.de/datensaetze/grundwassergleichen-2020-umweltatlas-wfs-3748d504",
    "zehgw": "https://daten.berlin.de/datensaetze/zu-erwartender-hochster-grundwasserstand-zehgw-umweltatlas-wfs-3551afd8",
    "gewaesser": "https://daten.berlin.de/datensaetze/gewasserverzeichnis-wfs-353f1716",
    "flurabstand_2020_page": "https://daten.berlin.de/datensaetze/flurabstand-des-grundwassers-2020-umweltatlas-d68eb498",
}
WFS_GUESS = {  # tried when the portal page does not show a WFS address
    "grundwassergleichen_2020": ["https://gdi.berlin.de/services/wfs/ua_grundwassergleichen_2020"],
    "zehgw": ["https://gdi.berlin.de/services/wfs/ua_zehgw", "https://gdi.berlin.de/services/wfs/ua_zu_erwartender_hoechster_gw"],
    "gewaesser": ["https://gdi.berlin.de/services/wfs/gewaesser", "https://gdi.berlin.de/services/wfs/gewaesserverzeichnis"],
    "grundwassermessstellen": ["https://gdi.berlin.de/services/wfs/grundwassermessstellen", "https://gdi.berlin.de/services/wfs/ua_grundwassermessstellen"],
}


def log(kind, name, url, ok, note="", path=None):
    e = {"kind": kind, "name": name, "url": url, "ok": ok, "note": note}
    if path and Path(path).exists():
        p = Path(path); e["file"] = str(p.relative_to(ROOT)); e["bytes"] = p.stat().st_size
        e["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest() if p.stat().st_size < 3e8 else None
    LOG.append(e); print(("  ✓ " if ok else "  ✗ ") + f"{name}: {note or url}")


def curl(url, out, tries=3):
    out = Path(out)
    if out.exists() and out.stat().st_size > 0:
        return True
    tmp = out.with_suffix(out.suffix + ".part")
    for k in range(tries):
        r = subprocess.run(["curl", "-L", "-sS", "--fail", "--retry", "2", "-A", "30DMC26-D26/1.0", "-o", str(tmp), url], capture_output=True, text=True)
        if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
            tmp.rename(out); return True
        time.sleep(2 * (k + 1))
    if tmp.exists(): tmp.unlink()
    print("    curl:", (r.stderr or "").strip()[:200]); return False


def text(url, name):
    p = FEEDS / (re.sub(r"[^A-Za-z0-9]+", "_", name)[:90] + ".xml")
    return p.read_text("utf-8", "replace") if curl(url, p) else None


def ln(tag):
    return tag.rsplit("}", 1)[-1]


def inside_bbox(b):
    x0, y0, x1, y1 = b
    return not (x1 < BBOX[0] - PAD or x0 > BBOX[2] + PAD or y1 < BBOX[1] - PAD or y0 > BBOX[3] + PAD)


def bbox_from_name(s):
    """Berlin tiles carry their lower-left corner in km, e.g. ..._392_5818_... or ..._3925818..."""
    m = re.search(r"(?<!\d)(3\d\d)[_-]?(58\d\d)(?!\d)", s)
    if not m: return None
    x, y = int(m.group(1)) * 1000, int(m.group(2)) * 1000
    size = 2000 if re.search(r"_2_|_2km|2x2", s, re.I) else 1000
    return (x, y, x + size, y + size)


def to_25833(lon, lat):
    """lon/lat (ETRS89) → UTM 33N; enough for picking tiles"""
    import math
    a, f, k0 = 6378137.0, 1 / 298.257222101, 0.9996
    e2 = f * (2 - f); ep2 = e2 / (1 - e2); lon0 = math.radians(15)
    phi, lam = math.radians(lat), math.radians(lon)
    N = a / math.sqrt(1 - e2 * math.sin(phi) ** 2); T = math.tan(phi) ** 2; C = ep2 * math.cos(phi) ** 2; A = math.cos(phi) * (lam - lon0)
    M = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64) * phi - (3 * e2 / 8 + 3 * e2 ** 2 / 32) * math.sin(2 * phi) + (15 * e2 ** 2 / 256) * math.sin(4 * phi))
    x = 500000 + k0 * N * (A + (1 - T + C) * A ** 3 / 6)
    y = k0 * (M + N * math.tan(phi) * (A ** 2 / 2 + (5 - T + 9 * C) * A ** 4 / 24))
    return x, y


def entry_bbox(entry):
    for el in entry.iter():
        t = ln(el.tag)
        if t in ("polygon", "box") and el.text:
            v = [float(q) for q in el.text.split()]
            lats, lons = v[0::2], v[1::2]
            if max(lats) > 1000:      # already metric
                xs, ys = v[0::2], v[1::2]; return (min(xs), min(ys), max(xs), max(ys))
            pts = [to_25833(lo, la) for la, lo in zip(lats, lons)]
            return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
    return None


def atom_files(name, url):
    """service feed → dataset feeds → file links touching the study area"""
    s = text(url, f"{name}_service")
    if not s:
        log("atom", name, url, False, "service feed not reachable"); return []
    root = ET.fromstring(s.encode())
    feeds = []
    for e in root.iter():
        if ln(e.tag) == "link" and "atom" in (e.get("type") or "") and e.get("rel") in ("alternate", "describedby", None) and e.get("href"):
            h = urljoin(url, e.get("href"))
            if h.rstrip("/") != url.rstrip("/") and h not in feeds: feeds.append(h)
    feeds = feeds or [url]
    files = []
    for k, fu in enumerate(feeds):
        ds = text(fu, f"{name}_dataset_{k}")
        if not ds: continue
        droot = ET.fromstring(ds.encode())
        entries = [e for e in droot.iter() if ln(e.tag) == "entry"] or [droot]
        for en in entries:
            eb = entry_bbox(en); title = " ".join((t.text or "") for t in en.iter() if ln(t.tag) in ("title", "id"))
            for l in en.iter():
                if ln(l.tag) != "link" or not l.get("href"): continue
                h = urljoin(fu, l.get("href")); ty = (l.get("type") or "").lower()
                if "atom" in ty or h.endswith("/atom/"): continue
                if not re.search(r"\.(zip|tif|tiff|xyz|txt|gml|xml|json|geojson|csv|gpkg|las|laz)(\?|$)", h, re.I) and not any(q in ty for q in ("zip", "tiff", "gml", "json", "octet")):
                    continue
                b = None
                if l.get("bbox"):
                    v = [float(q) for q in l.get("bbox").split()]; b = tuple(v[:4]) if max(v) > 1000 else None
                b = b or bbox_from_name(h.rsplit("/", 1)[-1]) or eb or bbox_from_name(title)
                files.append({"url": h, "bbox": b, "title": title.strip()[:120]})
    # tile size from the grid of tile names (Berlin: DGM1 2 km, LoD2 1 km), not from a guess
    xs = sorted({int(f["bbox"][0]) for f in files if f["bbox"]})
    step = min((b_ - a_ for a_, b_ in zip(xs, xs[1:]) if b_ > a_), default=1000)
    for f in files:
        if f["bbox"] and f["bbox"][2] - f["bbox"][0] in (1000, 2000) and bbox_from_name(f["url"].rsplit("/", 1)[-1]):
            x, y = f["bbox"][0], f["bbox"][1]; f["bbox"] = (x, y, x + step, y + step)
    tiled = [f for f in files if f["bbox"]]
    pick = [f for f in tiled if inside_bbox(f["bbox"])] if len(tiled) > 3 else files
    seen = set(); out = []
    for f in pick:
        if f["url"] not in seen: seen.add(f["url"]); out.append(f)
    print(f"  {name}: {len(files)} files in the feeds, {len(out)} touch the study area")
    if not out: log("atom", name, url, False, f"no file found for the study area ({len(files)} links in the feed; see 01_raw_data/_feeds)")
    return out


def get_atom(name):
    d = RAW / name; d.mkdir(exist_ok=True)
    got = []
    for f in atom_files(name, ATOM[name]):
        fn = d / re.sub(r"[?&=]", "_", f["url"].rsplit("/", 1)[-1])[:150]
        ok = curl(f["url"], fn); log("atom", name, f["url"], ok, fn.name if ok else "download failed", fn); ok and got.append(fn)
    return got


# ── shrink the big ones on this computer, so they can be handed over ──
def clip_xyz(src_files, out):
    """DGM1 as XYZ text (x y z per metre) → float32 grid of the study area, 1 m, north-up"""
    W, H = BBOX[2] - BBOX[0], BBOX[3] - BBOX[1]; nod = -9999.0
    grid = [nod] * (W * H); n = 0
    for f in src_files:
        streams = []
        if zipfile.is_zipfile(f):
            z = zipfile.ZipFile(f); streams = [(z, m) for m in z.namelist() if re.search(r"\.(xyz|txt|asc)$", m, re.I)]
        elif re.search(r"\.(xyz|txt)$", str(f), re.I):
            streams = [(None, f)]
        for z, m in streams:
            fh = io.TextIOWrapper(z.open(m), "utf-8", "replace") if z else open(m, encoding="utf-8", errors="replace")
            for line in fh:
                p = line.replace(",", " ").split()
                if len(p) < 3: continue
                try: x, y, zv = float(p[0]), float(p[1]), float(p[2])
                except ValueError: continue
                c, r = int(x - BBOX[0]), int(BBOX[3] - y)
                if 0 <= c < W and 0 < r + 1 <= H:
                    grid[min(r, H - 1) * W + c] = zv; n += 1
    if not n: return False
    with open(out, "wb") as fo: fo.write(struct.pack(f"<{W * H}f", *grid))
    json.dump({"width": W, "height": H, "res": 1.0, "x0": BBOX[0], "y1": BBOX[3], "crs": "EPSG:25833", "z": "m DHHN2016 (as delivered)", "nodata": nod, "points": n},
              open(str(out) + ".json", "w"), indent=1)
    return True


def clip_citygml(src_files, out):
    """keep only the buildings of the study area (first vertex inside), with their ids, attributes and roofs"""
    kept = total = 0
    with open(out, "w", encoding="utf-8") as fo:
        fo.write('<?xml version="1.0" encoding="UTF-8"?>\n<CityModelSubset bbox="%d %d %d %d" crs="EPSG:25833">\n' % BBOX)
        for f in src_files:
            members = []
            if zipfile.is_zipfile(f):
                z = zipfile.ZipFile(f); members = [z.open(m) for m in z.namelist() if re.search(r"\.(gml|xml)$", m, re.I)]
            elif re.search(r"\.(gml|xml)$", str(f), re.I):
                members = [open(f, "rb")]
            for fh in members:
                for ev, el in ET.iterparse(fh, events=("end",)):
                    if ln(el.tag) != "cityObjectMember": continue
                    total += 1; pos = None
                    for q in el.iter():
                        if ln(q.tag) in ("posList", "pos") and q.text: pos = q.text.split(); break
                    if pos and len(pos) >= 2:
                        x, y = float(pos[0]), float(pos[1])
                        if BBOX[0] - 30 <= x <= BBOX[2] + 30 and BBOX[1] - 30 <= y <= BBOX[3] + 30:
                            fo.write(ET.tostring(el, encoding="unicode")); fo.write("\n"); kept += 1
                    el.clear()
        fo.write("</CityModelSubset>\n")
    return kept, total


# ── WFS ──
def wfs_urls(name):
    urls = []
    page = PORTAL.get(name)
    if page:
        s = text(page, f"{name}_portal")
        if s: urls += re.findall(r"https?://(?:fbinter\.stadt-berlin\.de/fb/wfs/[^\s\"'<>?]+|gdi\.berlin\.de/services/wfs/[A-Za-z0-9_]+)", s)
        api = "https://daten.berlin.de/api/3/action/package_show?id=" + quote(page.rstrip("/").rsplit("/", 1)[-1])
        js = text(api, f"{name}_ckan")
        if js:
            urls += re.findall(r"https?://(?:fbinter\.stadt-berlin\.de/fb/wfs/[^\s\"'<>?\\]+|gdi\.berlin\.de/services/wfs/[A-Za-z0-9_]+)", js)
    urls += WFS_GUESS.get(name, [])
    out = []
    for u in urls:
        u = u.split("?")[0].rstrip("/")
        if u not in out: out.append(u)
    return out


def get_wfs(name):
    d = RAW / name; d.mkdir(exist_ok=True)
    for base in wfs_urls(name):
        cap = text(base + "?" + urlencode({"SERVICE": "WFS", "REQUEST": "GetCapabilities"}), f"{name}_caps_{base.rsplit('/', 1)[-1]}")
        if not cap or "FeatureType" not in cap: continue
        types = re.findall(r"<(?:wfs:)?FeatureType[^>]*>\s*<(?:wfs:)?Name>([^<]+)</", cap) or re.findall(r"<Name>([^<]+)</Name>", cap)
        ver = "2.0.0" if 'version="2.0.0"' in cap else "1.1.0"
        okany = False
        for tn in types:
            safe = re.sub(r"[^A-Za-z0-9]+", "_", tn)
            for fmt, ext in (("application/json", "geojson"), ("application/geo+json", "geojson"), (None, "gml")):
                fn = d / f"{safe}.{ext}"
                q = {"SERVICE": "WFS", "VERSION": ver, "REQUEST": "GetFeature", ("TYPENAMES" if ver == "2.0.0" else "TYPENAME"): tn,
                     "SRSNAME": "EPSG:25833", "BBOX": "%d,%d,%d,%d,urn:ogc:def:crs:EPSG::25833" % (BBOX[0] - 300, BBOX[1] - 300, BBOX[2] + 300, BBOX[3] + 300)}
                if fmt: q["OUTPUTFORMAT"] = fmt
                if curl(base + "?" + urlencode(q), fn) and fn.stat().st_size > 200 and b"ExceptionReport" not in fn.read_bytes()[:2000]:
                    log("wfs", name, base, True, f"{tn} → {fn.name}", fn); okany = True; break
                if fn.exists(): fn.unlink()
            else:
                log("wfs", name, base, False, f"{tn}: no features or no supported format")
        if okany: return True
    log("wfs", name, "", False, "no working WFS found (addresses tried are in 01_raw_data/_feeds)")
    return False


def main():
    print(f"Study area EPSG:25833 {BBOX}\n→ {RAW}\n")
    if "--skip-flur" not in sys.argv:
        print("1/5 Groundwater depth 2020 (ATOM)"); get_atom("flurabstand_2020")
    print("2/5 Terrain DGM1 (ATOM)"); dgm = get_atom("dgm1")
    if dgm:
        if any(re.search(r"\.(tif|tiff)$", str(f), re.I) for f in dgm):
            log("clip", "dgm1", "", True, "GeoTIFF tiles kept as delivered")
        elif clip_xyz(dgm, RAW / "dgm1_studyarea_1m.f32"):
            log("clip", "dgm1", "", True, "clipped to the study area → dgm1_studyarea_1m.f32 (+ .json)", RAW / "dgm1_studyarea_1m.f32")
    print("3/5 LoD2 buildings (ATOM)"); lod = get_atom("lod2")
    if lod:
        k, t = clip_citygml(lod, RAW / "lod2_studyarea.gml")
        log("clip", "lod2", "", k > 0, f"{k} of {t} buildings in the study area → lod2_studyarea.gml", RAW / "lod2_studyarea.gml")
    print("4/5 Groundwater surface 2020, zeHGW, surface water (WFS)")
    for n in ("grundwassergleichen_2020", "zehgw", "gewaesser"): get_wfs(n)
    print("5/5 Groundwater monitoring wells (optional)"); get_wfs("grundwassermessstellen")
    man = {"study_area_epsg25833": BBOX, "created": time.strftime("%Y-%m-%d %H:%M"), "licence": "Berlin open data, mostly dl-de/zero-2-0; check each dataset page",
           "sources": {**ATOM, **PORTAL, "wasserportal": "https://wasserportal.berlin.de/recherche.php"}, "log": LOG}
    json.dump(man, open(RAW / ("manifest_rest.json" if "--skip-flur" in sys.argv else "manifest.json"), "w"), indent=1, ensure_ascii=False)
    bad = [e for e in LOG if not e["ok"]]
    print(f"\nDone. {sum(e['ok'] for e in LOG)} ok, {len(bad)} problems. Manifest: 01_raw_data/manifest.json")
    big = [p for p in RAW.rglob("*") if p.is_file() and p.stat().st_size > 300e6]
    if big: print("Large files (>300 MB):", ", ".join(p.name for p in big))
    print("Tell Claude: 'indirme bitti'.")


if __name__ == "__main__":
    main()
