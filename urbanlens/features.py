"""Raw, unnormalised indicators at a point, computed from bundled datasets.

A feature value of ``None`` means the data needed is unavailable at that point
(outside dataset coverage, or a live-only OSM tag without a snapshot). It is
never silently replaced by zero. Scoring treats ``None`` as missing.
"""
from __future__ import annotations

import math
from functools import lru_cache

from . import public_data
from .config import CONFIG
from .geo import (PointIndex, circle, overlap_area, point_in_polygon, ring_area,
                  segment_distance, to_utm)

RADII = CONFIG["radii"]["counts"]
NEAREST_LIMIT = CONFIG["radii"]["nearest_limit"]
RISK = CONFIG["risk"]

BUNDLED = ["Healthcare", "Education", "Parks & play", "Groceries", "Shopping", "Food & drink",
           "Banks & ATMs", "Police", "Fire services", "Metro", "Bus stops", "Public facilities",
           "Pharmacies", "Childcare", "Rail stations", "Fuel and charging", "Fitness",
           "Places of worship", "Veterinary", "Employment hubs", "Waste and sewage", "Water bodies"]
LIVE_ONLY = ["Parking", "Clothing & retail", "Electronics", "Salons & beauty", "Offices"]
NOT_DESTINATIONS = {"Water bodies", "Waste and sewage", "Employment hubs", "Bus stops"}
COMMERCIAL = {"Food & drink", "Groceries", "Shopping", "Pharmacies", "Banks & ATMs", "Fitness",
              "Fuel and charging", "Clothing & retail", "Electronics", "Salons & beauty", "Offices"}


# ---------- lazily built, projected indexes ---------------------------------------

@lru_cache(maxsize=1)
def facility_indexes():
    rows = [dict(r) for r in public_data.load("facilities")]
    by_cat: dict[str, list] = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r)
    return PointIndex(rows, 500), {c: PointIndex(v, 1000) for c, v in by_cat.items()}


@lru_cache(maxsize=1)
def flood_index():
    return PointIndex([dict(r) for r in public_data.load("flood")], 500)


@lru_cache(maxsize=1)
def line_layers():
    """Project drain and water lines once; bucket by 1 km cells for nearest queries."""
    out = {}
    for name in ("drains", "water"):
        lines = []
        buckets: dict = {}
        for item in public_data.load(name):
            pts = [to_utm(lat, lon) for lon, lat in item["line"]]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            idx = len(lines)
            lines.append(dict(kind=item.get("kind", "water"), pts=pts, line=item["line"]))
            for i in range(int(min(xs) // 1000), int(max(xs) // 1000) + 1):
                for j in range(int(min(ys) // 1000), int(max(ys) // 1000) + 1):
                    buckets.setdefault((i, j), []).append(idx)
        out[name] = (lines, buckets)
    return out


def nearest_line(name, x, y, limit, kind=None):
    lines, buckets = line_layers()[name]
    r = int(limit // 1000) + 1
    seen, best = set(), None
    cx, cy = int(x // 1000), int(y // 1000)
    for i in range(cx - r, cx + r + 1):
        for j in range(cy - r, cy + r + 1):
            for idx in buckets.get((i, j), ()):
                if idx in seen:
                    continue
                seen.add(idx)
                if kind and lines[idx]["kind"] != kind:
                    continue
                d = segment_distance(x, y, lines[idx]["pts"])
                if d <= limit and (best is None or d < best):
                    best = d
    return best


@lru_cache(maxsize=1)
def census():
    wards = []
    for w in public_data.load("census2011_wards"):
        polys = [[[to_utm(lat, lon) for lon, lat in ring] for ring in poly] for poly in w["polygons"]]
        area = sum(max(0.0, ring_area(p[0]) - sum(ring_area(h) for h in p[1:])) for p in polys)
        xs = [x for p in polys for x, _ in p[0]]
        ys = [y for p in polys for _, y in p[0]]
        wards.append(dict(w, polys=polys, area_m2=area, box=(min(xs), min(ys), max(xs), max(ys))))
    return wards


@lru_cache(maxsize=1)
def gba_wards():
    out = []
    for w in public_data.load("wards"):
        polys = [[[to_utm(lat, lon) for lon, lat in ring] for ring in poly] for poly in w["polygons"]]
        xs = [x for p in polys for x, _ in p[0]]
        ys = [y for p in polys for _, y in p[0]]
        out.append(dict(id=w["id"], name=w["name"], number=w["number"], corporation=w["corporation"],
                        polys=polys, box=(min(xs), min(ys), max(xs), max(ys))))
    return out


def in_gba(x, y):
    for w in gba_wards():
        x0, y0, x1, y1 = w["box"]
        if x0 <= x <= x1 and y0 <= y <= y1 and any(point_in_polygon(x, y, p) for p in w["polys"]):
            return w
    return None


def census_ward_at(x, y):
    for w in census():
        x0, y0, x1, y1 = w["box"]
        if x0 <= x <= x1 and y0 <= y <= y1 and any(point_in_polygon(x, y, p) for p in w["polys"]):
            return w
    return None


def population_in(shape, box):
    """Areal-weighted population, workers, households and literate persons in a convex shape."""
    tot = dict(population=0.0, workers=0.0, households=0.0, literate=0.0)
    covered = 0.0
    bx0, by0, bx1, by1 = box
    for w in census():
        x0, y0, x1, y1 = w["box"]
        if x1 < bx0 or x0 > bx1 or y1 < by0 or y0 > by1:
            continue
        ov = sum(overlap_area(p, shape) for p in w["polys"])
        if ov <= 0:
            continue
        covered += ov
        share = ov / w["area_m2"]
        for k in tot:
            tot[k] += w[k] * share
    return tot, covered


# ---------- feature extraction ---------------------------------------------------

def _decay(d, full, zero):
    if d <= full:
        return 1.0
    if d >= zero:
        return 0.0
    return (zero - d) / (zero - full)


def point_features(lat: float, lon: float, live: dict | None = None) -> tuple[dict, dict]:
    """Return (features, evidence) for a WGS84 point.

    ``live`` optionally carries a fresh OSM snapshot centred within 50 m of the
    point: {"points": [...], "road_density": float|None, "arterial_m": float|None}.
    """
    x, y = to_utm(lat, lon)
    f: dict[str, float | None] = {}
    ev: dict = dict(nearest={}, flood=[], air=None, population=None, ward=None, census_ward=None)
    gba = in_gba(x, y)
    ev["ward"] = gba and {k: gba[k] for k in ("id", "name", "number", "corporation")}
    civic = gba is not None

    all_idx, cat_idx = facility_indexes()
    counts = {r: {} for r in RADII}
    pois = {300: 0, 500: 0}
    for row, d in all_idx.within(x, y, max(RADII)):
        c = row["category"]
        for r in RADII:
            if d <= r:
                counts[r][c] = counts[r].get(c, 0) + 1
        if c not in NOT_DESTINATIONS:
            for r in pois:
                if d <= r:
                    pois[r] += 1
    for c in BUNDLED:
        for r in RADII:
            f[f"n{r}.{c}"] = float(counts[r].get(c, 0))
        idx = cat_idx.get(c)
        row, d = idx.nearest(x, y, NEAREST_LIMIT) if idx else (None, None)
        f[f"nearest.{c}"] = round(d, 1) if d is not None else float(NEAREST_LIMIT)
        if row is not None:
            ev["nearest"][c] = dict(name=row["name"], metres=round(d), lat=row["lat"], lon=row["lon"],
                                    address=row.get("address", ""), osm_id=row.get("osm_id", ""))
    f["pois.n300"], f["pois.n500"] = float(pois[300]), float(pois[500])

    # live-only OSM categories and road metrics
    for c in LIVE_ONLY:
        for r in RADII:
            f[f"n{r}.{c}"] = None
        f[f"nearest.{c}"] = None
    f["road.density"] = None
    f["road.arterial_m"] = None
    if live:
        pts = [p for p in live.get("points", []) if p.get("category") in LIVE_ONLY]
        for c in LIVE_ONLY:
            ds = sorted(math.hypot(*(a - b for a, b in zip(to_utm(p["lat"], p["lon"]), (x, y))))
                        for p in pts if p["category"] == c)
            for r in RADII:
                f[f"n{r}.{c}"] = float(sum(d <= r for d in ds))
            f[f"nearest.{c}"] = round(ds[0], 1) if ds else None
        f["road.density"] = live.get("road_density")
        f["road.arterial_m"] = live.get("arterial_m")

    # flood exposure (published screening records)
    if civic:
        w = RISK["flood_record_weights"]
        full, zero = RISK["flood_full_weight_within"], RISK["flood_zero_weight_at"]
        exp_all = exp_fp = exp_wl = 0.0
        n500 = 0
        nearest_flood = None
        for row, d in flood_index().within(x, y, zero):
            k = w.get(row["record_type"], 0.6) * _decay(d, full, zero)
            exp_all += k
            if row["record_type"] == "named_flood_prone":
                exp_fp += k
            else:
                exp_wl += k
            n500 += d <= 500
            nearest_flood = d if nearest_flood is None else min(nearest_flood, d)
            ev["flood"].append(dict(name=row["name"], category=row["category"], record_type=row["record_type"],
                                    metres=round(d), lat=row["lat"], lon=row["lon"], weight=round(k, 3)))
        ev["flood"].sort(key=lambda r: r["metres"])
        f["flood.exposure"] = round(exp_all, 3)
        f["flood.flood_prone_exposure"] = round(exp_fp, 3)
        f["flood.waterlogging_exposure"] = round(exp_wl, 3)
        f["flood.n500"] = float(n500)
        f["flood.nearest_m"] = round(nearest_flood, 1) if nearest_flood is not None else None
        p = nearest_line("drains", x, y, 1500, "primary")
        s = nearest_line("drains", x, y, 1500, "secondary")
        f["drain.primary_m"] = round(p, 1) if p is not None else None
        f["drain.secondary_m"] = round(s, 1) if s is not None else None
        buf = RISK["drain_buffers"]
        f["drain.buffer_class"] = 2.0 if p is not None and p <= buf["primary"] else (
            1.0 if s is not None and s <= buf["secondary"] else 0.0)
        wl = nearest_line("water", x, y, 3000)
        f["water.line_m"] = round(wl, 1) if wl is not None else 3000.0
    else:
        for k in ("flood.exposure", "flood.flood_prone_exposure", "flood.waterlogging_exposure", "flood.n500",
                  "flood.nearest_m", "drain.primary_m", "drain.secondary_m", "drain.buffer_class", "water.line_m"):
            f[k] = None

    # air quality: nearest station within 8 km
    stations = sorted((dict(s, metres=public_data.distance(lat, lon, s["lat"], s["lon"]))
                       for s in public_data.air_stations()), key=lambda s: s["metres"])
    if stations and stations[0]["metres"] <= 8000:
        st = stations[0]
        f["air.aqi"], f["air.station_m"] = float(st["aqi"]), round(st["metres"], 1)
        ev["air"] = dict(name=st["name"], agency=st["agency"], aqi=st["aqi"], observed=st["observed"],
                         metres=round(st["metres"]))
    else:
        f["air.aqi"] = f["air.station_m"] = None

    # population (Census 2011, areal weighting)
    min_cov = CONFIG["grid"]["min_population_coverage"]
    cw = census_ward_at(x, y)
    if cw:
        f["pop.density"] = round(cw["population"] / (cw["area_m2"] / 1e6), 1)
        f["pop.literacy"] = round(100 * cw["literate"] / cw["population"], 1) if cw["population"] else None
        ev["census_ward"] = dict(ward_no=cw["ward_no"], name=cw["name"], population=cw["population"])
    else:
        f["pop.density"] = f["pop.literacy"] = None
    pop_ev = {}
    for r in (500, 1000):
        shape = circle(x, y, r, 32)
        tot, covered = population_in(shape, (x - r, y - r, x + r, y + r))
        share = covered / ring_area(shape)
        pop_ev[r] = dict(coverage=round(share, 3), **{k: round(v) for k, v in tot.items()})
        ok = share >= min_cov
        scale = 1 / share if ok and share > 0 else 0
        f[f"pop.r{r}"] = round(tot["population"] * scale) if ok else None
        if r == 1000:
            f["workers.r1000"] = round(tot["workers"] * scale) if ok else None
            f["households.r1000"] = round(tot["households"] * scale) if ok else None
            f["pop.coverage"] = round(share, 3)
    ev["population"] = pop_ev
    return f, ev


def category_features(f: dict, cat: dict) -> dict:
    """Commercial features that depend on the business category's competitor set."""
    out = {}
    r = cat["competitor_radius"]
    comps = cat.get("competitors", [])
    vals = [f.get(f"n{r}.{c}") for c in comps]
    if not comps or any(v is None for v in vals):
        out["comp.count"] = None
        out["comp.pop_per_outlet"] = None
        out["comp.nearest"] = None
    else:
        n = sum(vals)
        out["comp.count"] = float(n)
        pop = f.get(f"pop.r{r}") if r in (500, 1000) else f.get("pop.r1000")
        out["comp.pop_per_outlet"] = round(pop / (n + 1)) if pop is not None else None
        near = [f.get(f"nearest.{c}") for c in comps if f.get(f"nearest.{c}") is not None]
        out["comp.nearest"] = min(near) if near else None
    anchors = [f.get(f"n500.{c}") for c in cat.get("complementary", [])]
    known = [v for v in anchors if v is not None]
    out["anchor.n500"] = float(sum(known)) if known else None
    return out


def snapshot_live(conn, lat, lon):
    """Return live OSM data if a cached snapshot is centred within 50 m of the point."""
    from sqlalchemy import select
    from . import db
    for area in conn.execute(select(db.areas).where(db.areas.c.lat.between(lat - .0006, lat + .0006),
                                                     db.areas.c.lon.between(lon - .0006, lon + .0006))).mappings():
        if public_data.distance(lat, lon, area["lat"], area["lon"]) > 50:
            continue
        snap = conn.execute(select(db.snapshots).where(db.snapshots.c.area == area["id"])).mappings().first()
        if snap:
            p = snap["payload"]
            roads = p.get("roads")
            return dict(points=p.get("points", []), arterial_m=p.get("arterial_m"),
                        road_density=round(roads / (math.pi * 1.5 ** 2), 2) if roads is not None else None,
                        updated=snap["updated"], source_date=p.get("source_date"))
    return None
