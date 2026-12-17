"""Raw, unnormalised indicators at a point, computed from bundled datasets.

A feature value of ``None`` means the data needed is unavailable at that point
(outside dataset coverage, or a live-only OSM tag without a snapshot). It is
never silently replaced by zero. Scoring treats ``None`` as missing.

Population & demographic indicators:
- Uses **Copernicus GHS-POP 2025 (100 m, R2023A)** for ``pop.r500``,
  ``pop.r1000``, ``pop.r1500``, ``pop.density``, and ``cell.pop_density`` across
  all 369 GBA wards and 714 grid cells (falling back to ``census2011`` if the
  2025 artifact is unavailable).
- Retains **Census 2011** strictly for ``pop.literacy`` and scales
  ``workers.r1000`` (and ``households.r1000``) by the 2011 Census
  worker-participation (and household) ratio in that 1 km circle where Census
  2011 covers >= 50% of the circle, returning ``None`` where 2011 lacks coverage.
- Computes ``pop.growth_2011_2025`` (%) and ``pop.growth_cagr_2011_2025`` (%/yr)
  strictly on **matched spatial footprints** (areal-weighted 2011 vs 2025
  inside the same 1 km circle / cell — never comparing mismatched 198 BBMP vs
  369 GBA ward totals).
"""
from __future__ import annotations

import gzip
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import population, public_data
from .config import CONFIG
from .geo import (PointIndex, circle, from_utm, overlap_area, point_in_polygon,
                  ring_area, segment_distance, to_utm)

RADII = CONFIG["radii"]["counts"]
NEAREST_LIMIT = CONFIG["radii"]["nearest_limit"]
RISK = CONFIG["risk"]
ELEVATION_PATH = Path(__file__).with_name("public") / "elevation.json.gz"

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


@lru_cache(maxsize=1)
def ghs_wards_by_id() -> dict[str, dict]:
    """Return Copernicus GHS-POP 2025 GBA ward aggregates keyed by ``area_id``."""
    return {w["area_id"]: w for w in population.load_ghs_wards() if w.get("area_id")}


@lru_cache(maxsize=1)
def ghs_raster() -> dict | None:
    """Prepare numpy raster structures for fast areal-weighted GHS-POP 2025 lookups."""
    raw = population.load_ghs_grid()
    if not raw:
        return None
    vals = np.asarray(raw["values"], dtype=np.float64)
    rows, cols = vals.shape
    origin_lon = float(raw["origin_lon"])
    origin_lat = float(raw["origin_lat"])
    dlon = float(raw["dlon"])
    dlat = float(raw["dlat"])
    lon_edges = origin_lon + np.arange(cols + 1, dtype=np.float64) * dlon
    lat_edges = origin_lat + np.arange(rows + 1, dtype=np.float64) * dlat
    lat_centers = origin_lat + (np.arange(rows, dtype=np.float64) + 0.5) * dlat
    lon_centers = origin_lon + (np.arange(cols, dtype=np.float64) + 0.5) * dlon
    row_px_area = np.empty(rows, dtype=np.float64)
    mid_lon0 = origin_lon + (cols // 2) * dlon
    mid_lon1 = mid_lon0 + dlon
    for r in range(rows):
        p0 = to_utm(float(lat_edges[r + 1]), mid_lon0)
        p1 = to_utm(float(lat_edges[r]), mid_lon1)
        row_px_area[r] = abs(p1[0] - p0[0]) * abs(p1[1] - p0[1])
    return {
        "vals": vals,
        "rows": rows,
        "cols": cols,
        "origin_lon": origin_lon,
        "origin_lat": origin_lat,
        "dlon": dlon,
        "dlat": dlat,
        "lon_edges": lon_edges,
        "lat_edges": lat_edges,
        "lat_centers": lat_centers,
        "lon_centers": lon_centers,
        "row_px_area": row_px_area,
    }


@lru_cache(maxsize=1)
def elevation_by_cell() -> dict[str, dict]:
    """Load precomputed 1 km cell terrain summary (Copernicus GLO-30 DEM) if present."""
    if not ELEVATION_PATH.exists():
        return {}
    with gzip.open(ELEVATION_PATH, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    cells = data.get("cells") if isinstance(data, dict) else data
    if isinstance(cells, dict):
        return cells
    if isinstance(cells, list):
        return {c["id"]: c for c in cells if "id" in c}
    return {}


def clear_caches() -> None:
    """Clear cached spatial layers and elevation/GHS-POP lookup tables."""
    ghs_wards_by_id.cache_clear()
    ghs_raster.cache_clear()
    elevation_by_cell.cache_clear()
    population.clear_epochs_cache()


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
    """Areal-weighted Census 2011 population, workers, households and literate persons in a convex shape."""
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


def ghs_population_in(shape, box, census_only: bool = False) -> tuple[float | None, float]:
    """Areal-weighted GHS-POP 2025 population and covered area (m²) inside a convex UTM shape.

    Returns ``(None, 0.0)`` when the GHS-POP 2025 raster artifact is absent.
    When ``census_only=True``, restricts summation strictly to pixels falling
    inside the 198-ward Census 2011 BBMP boundary so inter-epoch growth rates
    compare identical spatial footprints.
    """
    rast = ghs_raster()
    if rast is None:
        return None, 0.0

    bx0, by0, bx1, by1 = box
    corners = [from_utm(bx0, by0), from_utm(bx1, by0), from_utm(bx1, by1), from_utm(bx0, by1)]
    min_lat = min(c[0] for c in corners)
    max_lat = max(c[0] for c in corners)
    min_lon = min(c[1] for c in corners)
    max_lon = max(c[1] for c in corners)

    origin_lat = rast["origin_lat"]
    origin_lon = rast["origin_lon"]
    dlat = rast["dlat"]  # negative
    dlon = rast["dlon"]  # positive
    rows, cols = rast["rows"], rast["cols"]

    r0 = max(0, int(math.floor((origin_lat - max_lat) / (-dlat))) - 1)
    r1 = min(rows, int(math.ceil((origin_lat - min_lat) / (-dlat))) + 1)
    c0 = max(0, int(math.floor((min_lon - origin_lon) / dlon)) - 1)
    c1 = min(cols, int(math.ceil((max_lon - origin_lon) / dlon)) + 1)
    if r0 >= r1 or c0 >= c1:
        return 0.0, 0.0

    vals = rast["vals"]
    lat_edges = rast["lat_edges"]
    lon_edges = rast["lon_edges"]
    lat_c = rast["lat_centers"][r0:r1]
    lon_c = rast["lon_centers"][c0:c1]
    sub = vals[r0:r1, c0:c1]

    # Classify pixels quickly into interior vs boundary using center geometry
    cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
    center_lat, center_lon = from_utm(cx, cy)
    dy_m = (lat_c[:, None] - center_lat) * 110600.0
    dx_m = (lon_c[None, :] - center_lon) * (111320.0 * math.cos(math.radians(center_lat)))
    margin = 80.0
    is_rect = len(shape) == 4 and abs((bx1 - bx0) - (by1 - by0)) < 1.0 and abs(shape[0][0] - bx0) < 1.0
    if is_rect:
        half_w = (bx1 - bx0) / 2.0
        half_h = (by1 - by0) / 2.0
        interior = (np.abs(dx_m) <= half_w - margin) & (np.abs(dy_m) <= half_h - margin)
        outside = (np.abs(dx_m) >= half_w + margin) | (np.abs(dy_m) >= half_h + margin)
    elif len(shape) >= 16:
        radius = (bx1 - bx0) / 2.0
        dist = np.hypot(dx_m, dy_m)
        interior = dist <= (radius - margin)
        outside = dist >= (radius + margin)
    else:
        interior = np.zeros_like(sub, dtype=bool)
        outside = np.zeros_like(sub, dtype=bool)

    tot = 0.0
    covered = 0.0

    if not census_only and interior.any():
        tot += float(sub[interior].sum())
        row_counts = interior.sum(axis=1)
        covered += float((row_counts * rast["row_px_area"][r0:r1]).sum())
        check_mask = (~interior) & (~outside)
    elif census_only:
        check_mask = ~outside
    else:
        check_mask = (~interior) & (~outside)

    bi, bj = np.where(check_mask)
    for k in range(len(bi)):
        ri = r0 + int(bi[k])
        ci = c0 + int(bj[k])
        la_s, la_n = float(lat_edges[ri + 1]), float(lat_edges[ri])
        lo_w, lo_e = float(lon_edges[ci]), float(lon_edges[ci + 1])
        if census_only:
            px, py = to_utm(0.5 * (la_s + la_n), 0.5 * (lo_w + lo_e))
            if census_ward_at(px, py) is None:
                continue
            if interior[int(bi[k]), int(bj[k])]:
                tot += float(vals[ri, ci])
                covered += float(rast["row_px_area"][ri])
                continue
        px_poly = [to_utm(la_s, lo_w), to_utm(la_s, lo_e), to_utm(la_n, lo_e), to_utm(la_n, lo_w)]
        px_area = ring_area(px_poly)
        ov = overlap_area([px_poly], shape)
        if ov > 0 and px_area > 0:
            frac = min(1.0, ov / px_area)
            tot += float(vals[ri, ci]) * frac
            covered += ov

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

    # terrain & elevation (Copernicus GLO-30 DEM, 1 km grid summary)
    cell_m = int(CONFIG["grid"]["cell_m"])
    cell_id = f"{int(x // cell_m)}_{int(y // cell_m)}"
    elev_rec = elevation_by_cell().get(cell_id)
    if elev_rec:
        f["elevation_m"] = elev_rec.get("elevation_m")
        f["elevation_min_m"] = elev_rec.get("elevation_min_m")
        f["slope_deg"] = elev_rec.get("slope_deg")
        f["relative_elevation_m"] = elev_rec.get("relative_elevation_m")
    else:
        f["elevation_m"] = None
        f["elevation_min_m"] = None
        f["slope_deg"] = None
        f["relative_elevation_m"] = None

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

    # population: Copernicus GHS-POP 2025 primary for density & catchments (fallback to Census 2011);
    # Census 2011 strictly retained for literacy & worker-participation ratio where coverage >= 50%.
    min_cov = CONFIG["grid"]["min_population_coverage"]
    cw = census_ward_at(x, y)
    ghs_wards = ghs_wards_by_id()
    has_ghs = ghs_raster() is not None

    if cw:
        f["pop.literacy"] = round(100 * cw["literate"] / cw["population"], 1) if cw["population"] else None
        ev["census_ward"] = dict(ward_no=cw["ward_no"], name=cw["name"], population=cw["population"])
    else:
        f["pop.literacy"] = None

    if has_ghs and gba and gba["id"] in ghs_wards and ghs_wards[gba["id"]].get("density_per_km2") is not None:
        f["pop.density"] = float(ghs_wards[gba["id"]]["density_per_km2"])
    elif not has_ghs and cw:
        f["pop.density"] = round(cw["population"] / (cw["area_m2"] / 1e6), 1)
    else:
        f["pop.density"] = round(cw["population"] / (cw["area_m2"] / 1e6), 1) if (not has_ghs and cw) else None

    pop_ev = {}
    f["pop.growth_2011_2025"] = None
    f["pop.growth_cagr_2011_2025"] = None

    for r in (500, 1000, 1500):
        shape = circle(x, y, r, 32)
        box = (x - r, y - r, x + r, y + r)
        area_circle = ring_area(shape)
        tot_2011, covered_2011 = population_in(shape, box)
        share_2011 = min(1.0, covered_2011 / area_circle) if area_circle else 0.0
        ok_2011 = share_2011 >= min_cov and tot_2011["population"] > 0
        scale_2011 = (1.0 / share_2011) if (ok_2011 and share_2011 > 0) else 0.0
        pop_2011_est = round(tot_2011["population"] * scale_2011) if ok_2011 else None

        if has_ghs:
            tot_2025, covered_2025 = ghs_population_in(shape, box, census_only=False)
            share_2025 = min(1.0, covered_2025 / area_circle) if (area_circle and covered_2025) else 0.0
            ok_2025 = tot_2025 is not None and share_2025 >= min_cov
            scale_2025 = (1.0 / share_2025) if (ok_2025 and share_2025 > 0) else 0.0
            pop_2025_est = round(tot_2025 * scale_2025) if ok_2025 else None

            pop_ev[r] = dict(
                source="ghs_pop_2025",
                coverage=round(share_2025, 3),
                coverage_2025=round(share_2025, 3),
                coverage_2011=round(share_2011, 3),
                population=round(tot_2025) if tot_2025 is not None else None,
                population_2025=round(tot_2025) if tot_2025 is not None else None,
                population_2011=round(tot_2011["population"]) if ok_2011 else None,
                workers=round(pop_2025_est * (tot_2011["workers"] / tot_2011["population"])) if (ok_2025 and ok_2011 and pop_2025_est is not None) else None,
                households=round(pop_2025_est * (tot_2011["households"] / tot_2011["population"])) if (ok_2025 and ok_2011 and pop_2025_est is not None) else None,
                literate=round(tot_2011["literate"]) if ok_2011 else None,
            )
            f[f"pop.r{r}"] = pop_2025_est
            if r == 1000:
                f["pop.coverage"] = round(share_2025, 3)
                f["pop.c11_coverage"] = round(share_2011, 3)
                if ok_2025 and ok_2011 and pop_2025_est is not None:
                    f["workers.r1000"] = round(pop_2025_est * (tot_2011["workers"] / tot_2011["population"]))
                    f["households.r1000"] = round(pop_2025_est * (tot_2011["households"] / tot_2011["population"]))
                    # Matched spatial footprint (exact intersection with Census 2011 polygons)
                    if share_2011 >= 0.999:
                        matched_2025 = tot_2025
                    else:
                        matched_2025, _ = ghs_population_in(shape, box, census_only=True)
                    matched_2011 = round(tot_2011["population"])
                    matched_2025_val = round(matched_2025) if matched_2025 is not None else None
                    growth = population.compute_growth_rate(matched_2011, 2011, matched_2025_val, 2025)
                    if growth:
                        f["pop.growth_2011_2025"] = growth["percent_change"]
                        f["pop.growth_cagr_2011_2025"] = growth["cagr_pct"]
                        pop_ev[1000]["matched_footprint"] = {
                            "area_km2": round(covered_2011 / 1e6, 3),
                            "pop_2011": matched_2011,
                            "pop_2025": matched_2025_val,
                            "growth": growth,
                        }
                else:
                    f["workers.r1000"] = None
                    f["households.r1000"] = None
        else:
            pop_ev[r] = dict(
                source="census2011",
                coverage=round(share_2011, 3),
                coverage_2011=round(share_2011, 3),
                **{k: round(v) for k, v in tot_2011.items()},
            )
            f[f"pop.r{r}"] = pop_2011_est
            if r == 1000:
                f["workers.r1000"] = round(tot_2011["workers"] * scale_2011) if ok_2011 else None
                f["households.r1000"] = round(tot_2011["households"] * scale_2011) if ok_2011 else None
                f["pop.coverage"] = round(share_2011, 3)
                f["pop.c11_coverage"] = round(share_2011, 3)

    ev["population"] = pop_ev
    ev["population_provenance"] = population.point_population_provenance(ev["census_ward"], ev["ward"], pop_ev)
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
