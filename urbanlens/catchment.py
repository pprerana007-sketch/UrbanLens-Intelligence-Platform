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

from . import routing
from .db import db_path
from .features import BUNDLED, census, facility_indexes, ghs_raster
from .geo import circle, from_utm, point_in_polygon, ring_area, to_utm

VALHALLA = os.getenv("URBANLENS_VALHALLA", "https://valhalla1.openstreetmap.de")
SPEEDS = {"walk": 4.8, "drive": 22.0, "bicycle": 14.0}  # km/h; drive reflects typical Bengaluru urban speeds
PRESETS = {
    "residential": [("walk", 5), ("walk", 10), ("walk", 15), ("drive", 15)],
    "commercial": [("walk", 5), ("walk", 10), ("drive", 15), ("drive", 20)],
}


def _route(lat, lon, mode, minutes):
    key = hashlib.sha256(f"{lat:.5f},{lon:.5f},{mode},{minutes}".encode()).hexdigest()[:20]
    cache = db_path / "isochrones" / f"{key}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    iso_key = routing._iso_cache_key(lat, lon, mode, minutes)
    cached_sql = routing._cache_get(iso_key)
    if cached_sql is not None and "rings" in cached_sql:
        return cached_sql["rings"]
    costing = routing.COSTING.get(mode, "pedestrian" if mode == "walk" else "auto")
    body = dict(locations=[dict(lat=lat, lon=lon)], costing=costing, contours=[dict(time=minutes)], polygons=True)
    r = httpx.get(VALHALLA.rstrip("/") + "/isochrone", params={"json": json.dumps(body)},
                  headers={"User-Agent": "UrbanLens-Local/3.0"}, timeout=20)
    r.raise_for_status()
    geom = r.json()["features"][0]["geometry"]
    rings = geom["coordinates"] if geom["type"] == "Polygon" else geom["coordinates"][0]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(rings))
    routing._cache_put_rows([
        {
            "cache_key": iso_key,
            "kind": "isochrone",
            "mode": mode,
            "from_lat": round(float(lat), 6),
            "from_lon": round(float(lon), 6),
            "to_lat": None,
            "to_lon": None,
            "minutes": int(minutes),
            "routing_source": routing.ROUTING_SOURCE_NETWORK,
            "road_distance_m": None,
            "travel_time_min": float(minutes),
            "payload": {"rings": rings},
            "created": routing._now(),
        }
    ])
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
    # Population: isochrones can be concave. Prefer Copernicus GHS-POP 2025 (100 m grid);
    # fall back to 200 m raster sample of Census 2011 ward densities if unavailable.
    rast = ghs_raster()
    pop, covered = 0.0, 0.0
    pop_year, pop_source = 2025, "ghs_pop_2025"
    if rast is not None:
        corners = [from_utm(box[0], box[1]), from_utm(box[2], box[1]), from_utm(box[2], box[3]), from_utm(box[0], box[3])]
        min_lat, max_lat = min(c[0] for c in corners), max(c[0] for c in corners)
        min_lon, max_lon = min(c[1] for c in corners), max(c[1] for c in corners)
        r0 = max(0, int((rast["origin_lat"] - max_lat) // (-rast["dlat"])) - 1)
        r1 = min(rast["rows"], int((rast["origin_lat"] - min_lat) // (-rast["dlat"])) + 2)
        c0 = max(0, int((min_lon - rast["origin_lon"]) // rast["dlon"]) - 1)
        c1 = min(rast["cols"], int((max_lon - rast["origin_lon"]) // rast["dlon"]) + 2)
        vals = rast["vals"]
        lat_c, lon_c, row_area = rast["lat_centers"], rast["lon_centers"], rast["row_px_area"]
        for r in range(r0, r1):
            la = float(lat_c[r])
            px_area = float(row_area[r])
            for c in range(c0, c1):
                px, py = to_utm(la, float(lon_c[c]))
                if box[0] <= px <= box[2] and box[1] <= py <= box[3] and point_in_polygon(px, py, proj):
                    pop += float(vals[r, c])
                    covered += px_area
    else:
        pop_year, pop_source = 2011, "census2011"
        step = 200.0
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
    cov = min(1.0, covered / area) if area else 0
    return dict(area_km2=round(area / 1e6, 2), counts={c: counts.get(c, 0) for c in BUNDLED},
                population=round(pop) if cov >= 0.5 else None, population_coverage=round(cov, 2),
                population_year=pop_year, population_source=pop_source)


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
