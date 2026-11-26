"""Real LoD2 buildings (Berlin, CityGML, EPSG:25833) of the study area → web geometry with absolute heights (m NHN).
Roof, wall and ground surfaces are kept as delivered; ids and the main attributes stay with each building.
  python pipeline/lod2.py raw/lod2_studyarea.gml build/buildings.json build/footprints.geojson"""
import sys, json
from lxml import etree
from shapely.geometry import Polygon, mapping
from shapely.ops import unary_union
X0, Y0, X1, Y1 = 395700, 5816300, 397700, 5818300
ln = lambda t: t.rsplit("}", 1)[-1] if isinstance(t, str) else ""
loc = lambda e, n: [x for x in e.iter() if ln(x.tag) == n]
src, out_json, out_fp = sys.argv[1:4]
B, F = [], []
for ev, el in etree.iterparse(src, events=("end",), huge_tree=True, recover=True):
    if ln(el.tag) != "Building":
        continue
    if any(ln(a.tag) == "Building" for a in el.iterancestors()):      # parts are handled by their parent
        continue
    bid = el.get("{http://www.opengis.net/gml}id") or next((v for k, v in el.attrib.items() if k.endswith("id")), None)
    attrs = {}
    for a in el.iter():
        t = ln(a.tag)
        if t in ("measuredHeight", "storeysAboveGround", "function", "roofType", "yearOfConstruction") and a.text:
            attrs[t] = a.text.strip()
        if t == "stringAttribute" and a.get("name") in ("Gemeindeschluessel", "AnzahlDerOberirdischenGeschosse", "Grundrissaktualitaet"):
            v = next((q.text for q in a.iter() if ln(q.tag) == "value"), None); attrs[a.get("name")] = v
    rec = {"id": bid, "a": attrs, "r": [], "w": [], "g": []}
    for kind, key in (("RoofSurface", "r"), ("WallSurface", "w"), ("GroundSurface", "g"), ("ClosureSurface", "w")):
        for s in loc(el, kind):
            for pl in loc(s, "posList"):
                v = list(map(float, pl.text.split()))
                rec[key].append([[round(x - X0, 2), round(y - Y0, 2), round(z, 2)] for x, y, z in zip(v[0::3], v[1::3], v[2::3])])
    if not rec["g"] and not rec["r"]:
        el.clear(); continue
    polys = [Polygon([(p[0] + X0, p[1] + Y0) for p in ring]).buffer(0) for ring in (rec["g"] or rec["r"]) if len(ring) >= 3]
    fp = unary_union([p for p in polys if p.area > 0.5]) if polys else None
    if fp is None or fp.is_empty:
        el.clear(); continue
    zs = [p[2] for ring in rec["g"] for p in ring] or [p[2] for ring in rec["w"] for p in ring]
    rec["z0"] = round(min(zs), 2); rec["z1"] = round(max(p[2] for k in ("r", "w") for ring in rec[k] for p in ring), 2)
    rec["c"] = [round(fp.centroid.x - X0, 1), round(fp.centroid.y - Y0, 1)]; rec["area"] = round(fp.area, 1)
    B.append(rec)
    F.append({"type": "Feature", "properties": {"id": bid, "z0": rec["z0"], "z1": rec["z1"], "area": rec["area"], **attrs}, "geometry": mapping(fp)})
    el.clear()
json.dump(B, open(out_json, "w"), separators=(",", ":"))
json.dump({"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:25833"}}, "features": F}, open(out_fp, "w"))
print(len(B), "buildings,", sum(len(b["r"]) for b in B), "roof,", sum(len(b["w"]) for b in B), "wall surfaces")
