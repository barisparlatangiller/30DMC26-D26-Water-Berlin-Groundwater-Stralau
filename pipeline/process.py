"""Day 26 · A City Above Water — spatial analysis and web geometry for Rummelsburger Bucht / Stralau (EPSG:25833).
Inputs in raw/ (from fetch_data.py + clip_tiff.py on the Mac); outputs in build/ (analysis) and docs/data/ (web).
  python pipeline/process.py"""
import json, glob, re
from pathlib import Path
import numpy as np
import geopandas as gpd
from shapely.geometry import box, shape, mapping, Point
from shapely.ops import unary_union
from scipy.interpolate import griddata
from scipy.ndimage import zoom, gaussian_filter
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin

X0, Y0, X1, Y1 = 395700, 5816300, 397700, 5818300
W, H = X1 - X0, Y1 - Y0
RAW, BUILD, WEB = Path("raw"), Path("build"), Path("docs/data")
BUILD.mkdir(exist_ok=True); WEB.mkdir(parents=True, exist_ok=True)
AOI = box(X0, Y0, X1, Y1)
REPORT = {}


def grid_f32(stem):
    m = json.load(open(f"{stem}.json" if Path(f"{stem}.json").exists() else f"{stem}.f32.json")); a = np.fromfile(f"{stem}.f32", "<f4").reshape(m["height"], m["width"]).astype("float64")
    if m.get("nodata") is not None: a[a == m["nodata"]] = np.nan
    a[(a < -9000) | (a > 900)] = np.nan          # 999 = no usable quaternary aquifer (Umweltatlas code)
    return a, m


def to_1m(a, m):
    """resample a north-up grid (origin x0,y1, cell res) onto the 1 m study grid (nearest/bilinear)"""
    r = m["res"]; xs = np.arange(W) + 0.5 + X0; ys = Y1 - (np.arange(H) + 0.5)
    ci = (xs - m["x0"]) / r - 0.5; ri = (m["y1"] - ys) / r - 0.5
    from scipy.ndimage import map_coordinates
    R, C = np.meshgrid(ri, ci, indexing="ij")
    valid = np.isfinite(a); fill = np.where(valid, a, 0.0)
    v = map_coordinates(fill, [R, C], order=1, mode="nearest"); w = map_coordinates(valid.astype(float), [R, C], order=1, mode="nearest")
    out = np.where(w > 0.5, v / np.maximum(w, 1e-9), np.nan)
    return out


def describe(name, a, unit):
    f = a[np.isfinite(a)]
    REPORT[name] = {"unit": unit, "cells": int(a.size), "valid": int(f.size), "min": round(float(f.min()), 2) if f.size else None,
                    "median": round(float(np.median(f)), 2) if f.size else None, "max": round(float(f.max()), 2) if f.size else None}
    print(name, REPORT[name])


# 1) terrain and groundwater depth
dgm, dm = grid_f32(next(iter(glob.glob(str(RAW / "dgm1_studyarea_1m.f32")))).replace(".f32", ""))
describe("terrain_m_nhn", dgm, "m NHN (DHHN2016)")
fl_stem = sorted(glob.glob(str(RAW / "*lurabstand*_studyarea.f32")))[0].replace(".f32", "")
fl, fm = grid_f32(fl_stem); depth = to_1m(fl, fm)
describe("depth_below_terrain_m", depth, "m below terrain (Flurabstand 2020)")
gw = dgm - depth                                   # groundwater surface, m NHN
describe("groundwater_surface_m_nhn_raw", gw, "m NHN")
# The depth map was made on an older terrain model; where today's DGM1 has new cuts or fills (rail cuttings, building pits,
# embankments) "terrain − depth" makes spikes that a groundwater surface cannot have. Replace cells that differ more than
# 0.75 m from the 28 m median of their surroundings by that median. Depth statistics keep using the published depth map.
from scipy.ndimage import median_filter, distance_transform_edt
g4 = np.nanmedian(gw.reshape(H // 4, 4, W // 4, 4), axis=(1, 3))
bad4 = ~np.isfinite(g4); idx = distance_transform_edt(bad4, return_distances=False, return_indices=True); g4f = g4[tuple(idx)]
gs = zoom(median_filter(g4f, size=7), 4, order=1)[:H, :W]
spike = np.isfinite(gw) & (np.abs(gw - gs) > 0.75)
REPORT["spike_cells_pct"] = round(100 * float(spike.sum()) / float(np.isfinite(gw).sum()), 2)
gw = np.where(spike, gs, gw)
describe("groundwater_surface_m_nhn", gw, "m NHN (spikes from terrain changes replaced by the local median)")


# 2) vector layers from the WFS (GeoJSON or GML, whatever the service gave)
def read_any(folder):
    fs = sorted(glob.glob(str(RAW / folder / "*.geojson")) + glob.glob(str(RAW / folder / "*.gml")))
    out = []
    for f in fs:
        try:
            g = gpd.read_file(f)
            if g.crs is None: g = g.set_crs(25833)
            g = g.to_crs(25833); g["_src"] = Path(f).name; out.append(g); print(" ", f, len(g), list(g.columns)[:12])
        except Exception as e:
            print("  could not read", f, e)
    return out


def num(col):
    import pandas as pd
    return pd.to_numeric(col.astype(str).str.replace(",", ".", regex=False), errors="coerce")


def level_col(g, lo=20, hi=50):
    """the attribute holding a groundwater level in m NHN"""
    best = None
    for c in g.columns:
        if c in ("geometry", "_src"): continue
        v = num(g[c])
        if v.notna().mean() > 0.8 and lo < v.median() < hi:
            if best is None or ("gw" in c.lower() or "hoeh" in c.lower() or "wert" in c.lower() or "gleich" in c.lower()): best = c
    return best


def surface_from(gs, name):
    """interpolate isolines / points / polygons with a level attribute to the 1 m grid (linear), NaN outside their hull"""
    pts, vals = [], []
    for g in gs:
        c = level_col(g)
        if not c: print("  no level attribute in", g["_src"].iloc[0]); continue
        for geom, v in zip(g.geometry, num(g[c])):
            if geom is None or not np.isfinite(v): continue
            geoms = getattr(geom, "geoms", [geom])
            for q in geoms:
                if q.geom_type == "Point": pts.append((q.x, q.y)); vals.append(v)
                else:
                    line = q.exterior if q.geom_type == "Polygon" else q
                    L = line.length; n = max(2, int(L / 10))
                    for k in range(n + 1):
                        p = line.interpolate(k / n, normalized=True); pts.append((p.x, p.y)); vals.append(v)
        REPORT.setdefault("levels", {})[name] = {"attribute": c, "source": g["_src"].iloc[0]}
    if len(pts) < 10: return None
    pts = np.array(pts); vals = np.array(vals)
    xs = np.arange(0, W, 4) + 2 + X0; ys = Y1 - (np.arange(0, H, 4) + 2)
    XX, YY = np.meshgrid(xs, ys)
    s4 = griddata(pts, vals, (XX, YY), method="linear")
    return zoom(s4, 4, order=1)[:H, :W]


print("WFS layers"); GWG = read_any("grundwassergleichen_2020"); ZALL = read_any("zehgw"); WELLS = read_any("grundwassermessstellen")
ZEH = [g for g in ZALL if "zehgw_linien" in g["_src"].iloc[0]]                 # isolines of the expected highest level (m NHN)
ZPOLY = [g for g in ZALL if "zehgw_flaechen" in g["_src"].iloc[0]]             # the bands between them, used where the lines do not reach
GEW = [g for g in ZALL if "gewaesser_fl" in g["_src"].iloc[0]] + read_any("gewaesser")      # open water, as published with the zeHGW map
gwg = surface_from(GWG, "grundwassergleichen_2020")
if gwg is not None:
    d = gw - gwg; describe("check_dgm_minus_flurabstand_vs_isolines_m", d, "m (positive = surface from depth map lies higher)")
zeh = surface_from(ZEH, "zehgw")
if ZPOLY:
    zp = ZPOLY[0]; c = level_col(zp)
    band = rasterize([(geom, float(v)) for geom, v in zip(zp.geometry, num(zp[c])) if geom is not None and np.isfinite(v)],
                     out_shape=(H, W), transform=from_origin(X0, Y1, 1, 1), fill=np.nan, dtype="float32").astype("float64")
    band = np.where(np.isfinite(band), band, np.nan)
    zeh = band if zeh is None else np.where(np.isfinite(zeh), zeh, band)
    REPORT["zehgw_coverage_pct"] = round(100 * float(np.isfinite(zeh).mean()), 1)
if zeh is not None:
    zeh = np.where(zeh < gw, gw, zeh)       # where the expected highest level is below today's, keep today's (no "falling" water)
    describe("zehgw_m_nhn", zeh, "m NHN"); describe("rise_to_zehgw_m", zeh - gw, "m")
    describe("depth_at_zehgw_m", dgm - zeh, "m below terrain")

# water surfaces: polygons of the WFS layers; their level from the terrain model (water surface in the DGM)
water_polys = []
for g in GEW:
    for geom in g.geometry:
        if geom is None: continue
        for q in getattr(geom, "geoms", [geom]):
            if q.geom_type == "Polygon" and q.intersects(AOI): water_polys.append(q.intersection(AOI))
WATER = unary_union(water_polys) if water_polys else None
if WATER is not None and not WATER.is_empty:
    wmask = rasterize([(WATER, 1)], out_shape=(H, W), transform=from_origin(X0, Y1, 1, 1), fill=0).astype(bool)
    REPORT["water_area_pct"] = round(100 * wmask.mean(), 1)
else:
    wmask = np.zeros((H, W), bool); REPORT["water_area_pct"] = 0
land = ~wmask & np.isfinite(depth)

# 3) statistics on land (open water excluded)
dl = depth[land]
CLS = [(0, 1), (1, 2), (2, 3), (3, 5), (5, 999)]
REPORT["class_pct"] = [round(100 * float(((dl >= a) & (dl < b)).mean()), 1) for a, b in CLS]
REPORT["shallow_pct"] = round(100 * float((dl < 2).mean()), 1)

# 4) buildings: depth to groundwater under each footprint
B = json.load(open(BUILD / "buildings.json")); FP = gpd.read_file(BUILD / "footprints.geojson")
tr = from_origin(X0, Y1, 1, 1); deps = []
for b, geom in zip(B, FP.geometry):
    m = rasterize([(geom, 1)], out_shape=(H, W), transform=tr, fill=0, all_touched=True).astype(bool)
    v = depth[m & np.isfinite(depth)]
    if v.size:
        b["dep"] = {"min": round(float(v.min()), 2), "med": round(float(np.median(v)), 2), "max": round(float(v.max()), 2), "cls": int(np.digitize(np.median(v), [1, 2, 3, 5]))}
        if zeh is not None:
            z = (dgm - zeh)[m]; z = z[np.isfinite(z)]
            if z.size: b["dep"]["zh"] = round(float(np.median(z)), 2)
        deps.append(b["dep"]["med"])
deps = np.array(deps)
REPORT["buildings"] = {"n": len(B), "with_depth": int(deps.size), "median_depth": round(float(np.median(deps)), 2), "pct_lt_2m": round(100 * float((deps < 2).mean()), 1),
                       "pct_lt_1m": round(100 * float((deps < 1).mean()), 1)}
FP["gw_depth_med"] = [b.get("dep", {}).get("med") for b in B]; FP["gw_depth_min"] = [b.get("dep", {}).get("min") for b in B]
FP.to_file(BUILD / "buildings_groundwater.gpkg", driver="GPKG")

# 5) rasters for GIS (02_processed_data) and web grids (4 m)
prof = dict(driver="GTiff", width=W, height=H, count=1, dtype="float32", crs="EPSG:25833", transform=tr, nodata=-9999, compress="deflate", predictor=3, tiled=True)
for nm, a in (("terrain_dgm1_m_nhn", dgm), ("gw_depth_2020_m", depth), ("gw_surface_2020_m_nhn", gw)) + ((("zehgw_m_nhn", zeh), ("rise_to_zehgw_m", zeh - gw)) if zeh is not None else ()):
    with rasterio.open(BUILD / f"{nm}.tif", "w", **prof) as o: o.write(np.where(np.isfinite(a), a, -9999).astype("float32"), 1)
cls = np.full((H, W), 0, "uint8"); cls[land] = 1 + np.digitize(depth[land], [1, 2, 3, 5])
with rasterio.open(BUILD / "gw_depth_class_2020.tif", "w", **{**prof, "dtype": "uint8", "nodata": 0, "predictor": 1}) as o: o.write(cls, 1)


def g4(a):
    return a.reshape(H // 4, 4, W // 4, 4).swapaxes(1, 2).reshape(H // 4, W // 4, 16).__array__()


def block(a, how=np.nanmean):
    import warnings; warnings.filterwarnings("ignore")
    return how(a.reshape(H // 4, 4, W // 4, 4), axis=(1, 3))


ter4 = block(dgm); gw4 = block(gw); zbase = float(np.floor(np.nanmin(gw4) - 10))
ter4 = np.where(np.isfinite(ter4), ter4, np.nanmin(ter4)).astype("f4")
gw4 = np.where(np.isfinite(gw4), gw4, np.nan)
# fill the few gaps (e.g. under water where the depth map has no value) from the nearest neighbour, to keep the surface closed
from scipy.ndimage import distance_transform_edt
for A in (gw4,):
    bad = ~np.isfinite(A)
    if bad.any():
        idx = distance_transform_edt(bad, return_distances=False, return_indices=True); A[bad] = A[tuple(idx)][bad]
gw4 = np.minimum(gw4, ter4).astype("f4")
ter4.tofile(WEB / "terrain.f32"); gw4.tofile(WEB / "gw.f32")
if zeh is not None:
    z4 = block(zeh); z4 = np.where(np.isfinite(z4), np.minimum(np.maximum(z4, gw4), ter4 + 0.0), np.nan).astype("f4"); z4.tofile(WEB / "zehgw.f32")
json.dump(B, open(WEB / "buildings.json", "w"), separators=(",", ":"))
# water polygons for the web, with the water level from the terrain model
WJ = []
if WATER is not None and not WATER.is_empty:
    for q in getattr(WATER.simplify(1.0), "geoms", [WATER.simplify(1.0)]):
        if q.geom_type != "Polygon" or q.area < 200: continue
        m = rasterize([(q, 1)], out_shape=(H, W), transform=tr, fill=0).astype(bool); z = float(np.nanpercentile(dgm[m], 10)) if m.any() else float(np.nanmin(dgm))
        WJ.append({"rings": [[[round(x - X0, 1), round(y - Y0, 1)] for x, y in q.exterior.coords]] + [[[round(x - X0, 1), round(y - Y0, 1)] for x, y in i.coords] for i in q.interiors], "z": round(z, 2)})
json.dump(WJ, open(WEB / "water.json", "w"), separators=(",", ":"))
wells = []
for g in WELLS:
    idc = next((c for c in g.columns if c.lower() in ("messstelle", "nummer", "mst_nr", "id", "name", "bezeichnung")), None)
    for k, geom in enumerate(g.geometry):
        if geom is not None and geom.geom_type == "Point" and AOI.contains(geom):
            wells.append({"x": round(geom.x - X0, 1), "y": round(geom.y - Y0, 1), "id": str(g[idc].iloc[k]) if idc else str(k)})
REPORT["wells"] = len(wells)
REPORT["zbase"] = zbase
json.dump(REPORT, open(BUILD / "report.json", "w"), indent=1)
print(json.dumps({k: REPORT[k] for k in ("class_pct", "shallow_pct", "buildings", "water_area_pct", "wells")}, indent=1))

# 6) reusable 3D geometry (OBJ, metres, EPSG:25833 minus the study-area origin, z = m NHN)
MOD = Path("build/models"); MOD.mkdir(exist_ok=True)


def obj_grid(A, path, step=1):
    a = A[::step, ::step]; ny, nx = a.shape; r = 4 * step
    with open(path, "w") as f:
        f.write(f"# {path.name} · origin x {X0}, y {Y0} (EPSG:25833), z m NHN, cell {r} m\n")
        for i in range(ny):
            for j in range(nx): f.write(f"v {j * r + r / 2:.1f} {Y1 - Y0 - (i * r + r / 2):.1f} {a[i, j]:.2f}\n")
        for i in range(ny - 1):
            for j in range(nx - 1):
                p = i * nx + j + 1
                if np.isfinite(a[i:i + 2, j:j + 2]).all(): f.write(f"f {p} {p + nx} {p + 1}\nf {p + 1} {p + nx} {p + nx + 1}\n")


obj_grid(ter4, MOD / "terrain_dgm1_4m.obj"); obj_grid(gw4, MOD / "groundwater_surface_2020_4m.obj")
if zeh is not None: obj_grid(np.fromfile(WEB / "zehgw.f32", "<f4").reshape(H // 4, W // 4), MOD / "zehgw_surface_4m.obj")
with open(MOD / "buildings_lod2.obj", "w") as f:
    f.write(f"# real LoD2 roof and wall surfaces · origin x {X0}, y {Y0} (EPSG:25833), z m NHN\n"); n = 1
    for b in B:
        f.write(f"o {b['id']}\n")
        for ring in b["r"] + b["w"]:
            pts = ring[:-1] if ring[0] == ring[-1] else ring
            for p in pts: f.write(f"v {p[0]} {p[1]} {p[2]}\n")
            f.write("f " + " ".join(str(n + k) for k in range(len(pts))) + "\n"); n += len(pts)

# 7) web meta
st = {"terrain": REPORT["terrain_m_nhn"], "depth": {k: round(float(v), 2) for k, v in (("min", np.nanmin(dl)), ("median", np.nanmedian(dl)), ("max", np.nanmax(dl)))},
      "shallow_pct": REPORT["shallow_pct"], "class_pct": REPORT["class_pct"], "bld_shallow_pct": REPORT["buildings"]["pct_lt_2m"], "bld_depth_median": REPORT["buildings"]["median_depth"]}
if zeh is not None:
    rr = (zeh - gw)[land]; dz = (dgm - zeh)[land]
    st.update({"rise_median": round(float(np.nanmedian(rr)), 2), "rise_max": round(float(np.nanpercentile(rr, 99)), 2), "rise_shallow_pct": round(100 * float(np.nanmean(dz < 1)), 1)})
METHOD = open("pipeline/method.html").read() if Path("pipeline/method.html").exists() else ""
json.dump({"w": W, "h": H, "nx": W // 4, "ny": H // 4, "res": 4, "zbase": zbase, "zehgw": zeh is not None, "wells": wells, "water_area_pct": REPORT["water_area_pct"],
           "bbox_25833": [X0, Y0, X1, Y1], "stats": st, "method_html": METHOD}, open(WEB / "meta.json", "w"), indent=1)
print("stats", json.dumps(st))
