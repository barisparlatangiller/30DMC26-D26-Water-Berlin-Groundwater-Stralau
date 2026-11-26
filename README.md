# A City Above Water: the invisible groundwater under Stralau

**#30DayMapChallenge 2026 · Day 26 · Water · Berlin**
Live: https://barisparlatangiller.github.io/30DMC26-D26-Water-Berlin-Groundwater-Stralau/

An interactive 3D block of Rummelsburger Bucht and Stralau (2 × 2 km) with the groundwater shown as a second surface
under the city. Four chapters: the visible city, the invisible water, a cut through the peninsula, and the highest
groundwater level to expect.

## Key numbers
| | |
|---|---|
| Buildings (LoD2) | 1,941 (1,870 over mapped groundwater) |
| Terrain | 29.9–44.0 m NHN |
| Median depth to groundwater (2020) | 2.35 m |
| Land with groundwater within 2 m | 29.2% |
| Buildings with groundwater within 2 m (median under footprint) | 12.8% |
| Median depth under buildings | 2.56 m |
| Rise to the highest expected level (zeHGW), median / 99th percentile | 0.6 m / ~1.0 m |
| Land within 1 m of the surface at zeHGW | 11.7% |

## Data (all Geoportal Berlin, licence dl-de/zero-2-0)
* **DGM1**: digital terrain model, 1 m (ATOM feed, XYZ tiles).
* **LoD2**: 3D building models, CityGML (ATOM feed).
* **Umweltatlas 02.07 Flurabstand 2020**: depth to groundwater, 1 m raster.
* **Umweltatlas zeHGW**: highest expected groundwater level (isolines and water areas, WFS).

Study area: EPSG:25833, x 395700–397700, y 5816300–5818300.

## Method
* Groundwater surface = DGM1 − Flurabstand 2020. The depth map was made on an older terrain, so cells more than 0.75 m
  from the 28 m local median are replaced by that median (0.69% of cells).
* zeHGW is interpolated from its isolines to the same grid; the rise is zeHGW − groundwater surface 2020.
* Per building: min / median / max depth under the LoD2 footprint.
* In the viewer, ground and water are exaggerated vertically (×3, ×6 in the section); buildings keep their true height.

Limits: groundwater isolines 2020 and monitoring wells could not be downloaded, so the result is not cross-checked against
them. Depths are a modelled raster, not measurements at each building.

## Reproduce
```
python3 pipeline/fetch_data.py        # on a machine that reaches gdi.berlin.de → raw/
python3 pipeline/clip_tiff.py <Flurabstand zip>   # streams the 3.3 GB raster, clips the study area
python3 pipeline/lod2.py && python3 pipeline/process.py   # → build/ (GeoTIFFs, GPKG, OBJ) and docs/data/
node pipeline/stills.mjs              # 4 stills → media/
node pipeline/film.mjs                # 30 s video (1080 × 1350) → media/
```
Viewer: Three.js 0.160, self-hosted fonts (Instrument Serif, Manrope, JetBrains Mono).

Map by Barış Parlatangiller.
