"""Catchment analysis: network isochrones when a routing service is reachable,
otherwise transparently labelled straight-line buffers.

Routing uses a Valhalla-compatible /isochrone endpoint (URBANLENS_VALHALLA,
default: the FOSSGIS public instance). Results are cached on disk. If routing
fails, the fallback returns circles whose radius is the straight-line distance
covered at the stated speed. These are labelled "straight-line buffer" and must
not be read as travel time.
"""
from __future__ import annotations

import hashlib
import json
import os

import httpx

from .db import db_path
from .features import BUNDLED, census, facility_indexes
from .geo import circle, from_utm, point_in_polygon, ring_area, to_utm

VALHALLA = os.getenv("URBANLENS_VALHALLA", "https://valhalla1.openstreetmap.de")
SPEEDS = {"walk": 4.8, "drive": 22.0}  # km/h; drive reflects typical Bengaluru urban speeds
PRESETS = {
    "residential": [("walk", 5), ("walk", 10), ("walk", 15), ("drive", 15)],
    "commercial": [("walk", 5), ("walk", 10), ("drive", 15), ("drive", 20)],
}


def _route(lat, lon, mode, minutes):
    key = hashlib.sha256(f"{lat:.5f},{lon:.5f},{mode},{minutes}".encode()).hexdigest()[:20]
    cache = db_path / "isochrones" / f"{key}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    costing = "pedestrian" if mode == "walk" else "auto"
    body = dict(locations=[dict(lat=lat, lon=lon)], costing=costing, contours=[dict(time=minutes)], polygons=True)
    r = httpx.get(VALHALLA.rstrip("/") + "/isochrone", params={"json": json.dumps(body)},
                  headers={"User-Agent": "UrbanLens-Local/3.0"}, timeout=20)
    r.raise_for_status()
    geom = r.json()["features"][0]["geometry"]
    rings = geom["coordinates"] if geom["type"] == "Polygon" else geom["coordinates"][0]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(rings))
    return rings


def _stats(rings_lonlat):
    proj = [[to_utm(lat, lon) for lon, lat in ring] for ring in rings_lonlat]
    xs = [p[0] for p in proj[0]]
    ys = [p[1] for p in proj[0]]
    box = (min(xs), min(ys), max(xs), max(ys))
    area = max(0.0, ring_area(proj[0]) - sum(ring_area(h) for h in proj[1:]))
    all_idx, _ = facility_indexes()
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    reach = max(box[2] - box[0], box[3] - box[1])
    counts = {}
    for row, _d in all_idx.within(cx, cy, reach):
        x, y = row["_xy"]
        if box[0] <= x <= box[2] and box[1] <= y <= box[3] and point_in_polygon(x, y, proj):
            counts[row["category"]] = counts.get(row["category"], 0) + 1
    # Population: isochrones can be concave, so sample the polygon on a 200 m raster
    # and assign each sample its Census 2011 ward density.
    pop, covered, step = 0.0, 0.0, 200.0
    cell_area = step * step
    wards = [w for w in census() if not (w["box"][2] < box[0] or w["box"][0] > box[2]
                                          or w["box"][3] < box[1] or w["box"][1] > box[3])]
    x = box[0] + step / 2
    while x < box[2]:
        y = box[1] + step / 2
        while y < box[3]:
            if point_in_polygon(x, y, proj):
                for w in wards:
                    if any(point_in_polygon(x, y, p) for p in w["polys"]):
                        pop += w["population"] * cell_area / w["area_m2"]
                        covered += cell_area
                        break
            y += step
        x += step
    cov = covered / area if area else 0
    return dict(area_km2=round(area / 1e6, 2), counts={c: counts.get(c, 0) for c in BUNDLED},
                population=round(pop) if cov >= 0.5 else None, population_coverage=round(cov, 2))


def catchments(lat, lon, kind="residential", allow_network=True):
    out = []
    for mode, minutes in PRESETS[kind]:
        rings, used = None, "network"
        if allow_network:
            try:
                rings = _route(lat, lon, mode, minutes)
            except (httpx.HTTPError, KeyError, ValueError, IndexError):
                rings = None
        if rings is None:
            used = "straight_line"
            radius = SPEEDS[mode] * 1000 * minutes / 60
            x, y = to_utm(lat, lon)
            ring = [from_utm(px, py) for px, py in circle(x, y, radius, 48)]
            rings = [[[lo, la] for la, lo in ring + ring[:1]]]
        out.append(dict(mode=mode, minutes=minutes, method=used,
                        label=f"{minutes}-minute {'walk' if mode == 'walk' else 'drive'}" +
                              ("" if used == "network" else f" · straight-line buffer {round(SPEEDS[mode] * minutes / 60, 2)} km"),
                        polygon=rings, **_stats(rings)))
    methods = {o["method"] for o in out}
    method = methods.pop() if len(methods) == 1 else "mixed"
    return dict(lat=lat, lon=lon, kind=kind, method=method, catchments=out,
                note=("Network isochrones from a Valhalla routing service over OpenStreetMap roads."
                      if method == "network" else
                      "Routing service unavailable. Buffers show straight-line distance at "
                      f"{SPEEDS['walk']} km/h walking and {SPEEDS['drive']} km/h driving. They are not travel times."))
