"""Grid-based micro-location intelligence.

Grid: square cells of ``grid.cell_m`` metres (default 1000 m) in WGS 84 / UTM 43N
(EPSG:32643), aligned to multiples of the cell size. A cell is included when its
centroid falls inside a GBA ward polygon (2025). Each cell's indicators are the
point features at its centroid, so a cell score equals the point assessment at
that centroid. Cell population uses Copernicus GHS-POP 2025 (100 m, R2023A)
areal-weighted inside the square (with Census 2011 fallback if absent).

Why 1 km: it is roughly a 12-15 minute walk, matches the 500 m-1.5 km counting
radii (finer cells would be strongly autocorrelated), keeps ~714 cells for the
city, and avoids implying parcel-level precision. Set URBANLENS_GRID_M=500 for a
finer grid (about 4x the cells and compute time).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import threading
from functools import lru_cache
from pathlib import Path

from . import confidence, population, risk, scoring
from .config import CONFIG, PATH as CONFIG_PATH
from .db import db_path
from .features import (BUNDLED, COMMERCIAL, gba_wards, ghs_population_in,
                       ghs_raster, in_gba, point_features, population_in)
from .geo import from_utm, square

CELL = int(os.getenv("URBANLENS_GRID_M", CONFIG["grid"]["cell_m"]))
_lock = threading.Lock()
LAYERS = {
    "residential": "Residential suitability",
    "commercial": "Commercial suitability",
    "flood": "Flood-risk (exposure index)",
    "flood_susceptibility": "Flood susceptibility (ML)",
    "healthcare": "Healthcare accessibility",
    "business_density": "Business density",
    "opportunity": "Market opportunity",
    "population": "Population density (GHS-POP 2025)",
    "transport": "Transport accessibility",
    "education": "Education accessibility",
    "environment": "Environmental quality",
}


def _cache_file():
    src = Path(__file__).with_name("public")
    h = hashlib.sha256()
    for p in sorted(src.glob("*")):
        h.update(p.name.encode()); h.update(str(p.stat().st_size).encode())
    h.update(Path(CONFIG_PATH).read_bytes()); h.update(str(CELL).encode()); h.update(b"grid-v2")
    return db_path / f"grid-{CELL}-{h.hexdigest()[:12]}.json.gz"


def clear_caches() -> None:
    cells.cache_clear()
    scored.cache_clear()


def _build():
    xs = [x for w in gba_wards() for x in (w["box"][0], w["box"][2])]
    ys = [y for w in gba_wards() for y in (w["box"][1], w["box"][3])]
    x0, x1 = int(min(xs) // CELL) * CELL, int(max(xs) // CELL + 1) * CELL
    y0, y1 = int(min(ys) // CELL) * CELL, int(max(ys) // CELL + 1) * CELL
    has_ghs = ghs_raster() is not None
    min_cov = CONFIG["grid"]["min_population_coverage"]
    cells_out = []
    for gx in range(x0, x1, CELL):
        for gy in range(y0, y1, CELL):
            cx, cy = gx + CELL / 2, gy + CELL / 2
            ward = in_gba(cx, cy)
            if not ward:
                continue
            lat, lon = from_utm(cx, cy)
            f, ev = point_features(lat, lon)
            sq = square(gx, gy, CELL)
            box = (gx, gy, gx + CELL, gy + CELL)
            tot_2011, covered_2011 = population_in(sq, box)
            share_2011 = min(1.0, covered_2011 / (CELL * CELL))
            if has_ghs:
                tot_2025, covered_2025 = ghs_population_in(sq, box, census_only=False)
                share = min(1.0, covered_2025 / (CELL * CELL)) if covered_2025 else 0.0
                f["cell.population"] = round(tot_2025 / share) if tot_2025 is not None and share >= min_cov and share > 0 else None
                f["cell.pop_density"] = round(tot_2025 / (covered_2025 / 1e6)) if tot_2025 is not None and share >= 0.5 and covered_2025 else None
                if share_2011 >= min_cov and tot_2011["population"] > 0 and tot_2025 is not None:
                    matched_2025 = tot_2025 if share_2011 >= 0.999 else ghs_population_in(sq, box, census_only=True)[0]
                    matched_2025_val = round(matched_2025) if matched_2025 is not None else None
                    g = population.compute_growth_rate(round(tot_2011["population"]), 2011, matched_2025_val, 2025)
                    f["cell.growth_2011_2025"] = g["percent_change"] if g else None
                else:
                    f["cell.growth_2011_2025"] = None
            else:
                f["cell.population"] = round(tot_2011["population"]) if share_2011 >= min_cov else None
                f["cell.pop_density"] = round(tot_2011["population"] / (covered_2011 / 1e6)) if share_2011 >= 0.5 and covered_2011 else None
                f["cell.growth_2011_2025"] = None

            corners = [from_utm(gx, gy), from_utm(gx + CELL, gy + CELL)]
            cells_out.append(dict(
                id=f"{gx // CELL}_{gy // CELL}", i=gx // CELL, j=gy // CELL,
                lat=round(lat, 6), lon=round(lon, 6),
                bounds=[[round(corners[0][0], 6), round(corners[0][1], 6)],
                        [round(corners[1][0], 6), round(corners[1][1], 6)]],
                ward=ward["name"], ward_id=ward["id"], corporation=ward["corporation"],
                features=f, flood_records=len(ev["flood"]),
            ))
    return cells_out


@lru_cache(maxsize=1)
def cells():
    with _lock:
        path = _cache_file()
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                return json.load(fh)
        data = _build()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump(data, fh, separators=(",", ":"))
        tmp.replace(path)
        return data


def by_id():
    return {c["id"]: c for c in cells()}


@lru_cache(maxsize=32)
def scored(category: str = "other"):
    """Score every cell for residential and the given commercial category."""
    out = []
    for c in cells():
        f = c["features"]
        r = scoring.residential(f)
        m = scoring.commercial(f, category)
        rk = risk.assess(f, dict(air=None))
        pr = {p["key"]: p for p in r["parameters"]}
        biz = sum((f.get(f"n500.{k}") or 0) for k in COMMERCIAL)
        out.append(dict(
            id=c["id"], lat=c["lat"], lon=c["lon"], bounds=c["bounds"], ward=c["ward"], corporation=c["corporation"],
            residential=r["score"], residential_adjusted=risk.adjust(r["score"], rk)["score"],
            residential_coverage=r["coverage"], commercial=m["score"], commercial_coverage=m["coverage"],
            opportunity=m["opportunity"]["score"], competition=m["competition_level"]["level"],
            competitors=m["category_features"]["comp.count"],
            healthcare=pr["healthcare"]["score"], education=pr["education"]["score"],
            transport=pr["transport"]["score"], environment=pr["environment"]["score"],
            flood=f.get("flood.exposure"), flood_level=rk["cap_level"],
            business_density=round(biz / 0.785, 1),  # named businesses per km² (500 m circle)
            population=f.get("cell.population"), pop_density=f.get("cell.pop_density"),
            pop_coverage=f.get("pop.coverage"),
            pop_growth_2011_2025=f.get("cell.growth_2011_2025"),
            elevation_m=f.get("elevation_m"),
            elevation_min_m=f.get("elevation_min_m"),
            slope_deg=f.get("slope_deg"),
            relative_elevation_m=f.get("relative_elevation_m"),
            infrastructure=pr["civic"]["score"],
        ))
    return out


LAYER_FIELD = {"residential": "residential_adjusted", "commercial": "commercial", "flood": "flood",
               "flood_susceptibility": "flood_susceptibility",
               "healthcare": "healthcare", "business_density": "business_density", "opportunity": "opportunity",
               "population": "pop_density", "transport": "transport", "education": "education",
               "environment": "environment"}


def layer(name: str, category: str = "other"):
    if name not in LAYER_FIELD:
        raise KeyError(name)
    if name == "flood_susceptibility":
        from . import ml
        flood_map = ml.get_flood_susceptibility_map()
        rows = scored(category)
        out_cells = []
        vals = []
        for r in rows:
            pred = flood_map.get(r["id"])
            v = pred["probability"] if pred else None
            if v is not None:
                vals.append(v)
            out_cells.append(dict(
                id=r["id"],
                b=r["bounds"],
                v=v,
                band=pred["band"] if pred else None,
                ward=r["ward"],
                coverage=round(float(r.get("residential_coverage") or 0.0), 3),
            ))
        return dict(
            layer=name,
            label=LAYERS[name],
            field="flood_susceptibility",
            category=category,
            cell_m=CELL,
            crs="EPSG:32643 grid, WGS84 output",
            scale="0-1",
            higher_is_better=False,
            stats=dict(min=min(vals, default=None), max=max(vals, default=None), count=len(vals),
                       missing=len(rows) - len(vals)),
            cells=out_cells,
        )
    field = LAYER_FIELD[name]
    cov_field = ("commercial_coverage" if name in ("commercial", "opportunity")
                 else "pop_coverage" if name == "population" else "residential_coverage")
    rows = scored(category)
    vals = [r[field] for r in rows if r[field] is not None]
    return dict(layer=name, label=LAYERS[name], field=field, category=category, cell_m=CELL,
                crs="EPSG:32643 grid, WGS84 output",
                scale="0-10" if name not in ("flood", "business_density", "population") else "raw",
                higher_is_better=name not in ("flood",),
                stats=dict(min=min(vals, default=None), max=max(vals, default=None), count=len(vals),
                           missing=len(rows) - len(vals)),
                cells=[dict(id=r["id"], b=r["bounds"], v=r[field], ward=r["ward"],
                            coverage=round(float(r.get(cov_field) or 0.0), 3)) for r in rows])


def cell_detail(cell_id: str, category: str = "other"):
    c = by_id().get(cell_id)
    if not c:
        return None
    from .assessment import explain
    f = c["features"]
    res = scoring.residential(f)
    com = scoring.commercial(f, category)
    rk = risk.assess(f, dict(air=None))
    conf = confidence.assess(res, f, live=False)
    row = next(r for r in scored(category) if r["id"] == cell_id)
    nb = []
    ids = by_id()
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            if di == dj == 0:
                continue
            k = f"{c['i'] + di}_{c['j'] + dj}"
            if k in ids:
                nb.append(next(r for r in scored(category) if r["id"] == k))
    c11_cov = f.get("pop.c11_coverage")
    observations = {
        "pois_500m": int(f.get("pois.n500") or 0),
        "facilities_1000m": sum(int(f.get(f"n1000.{k}") or 0) for k in BUNDLED),
        "facilities_1500m": sum(int(f.get(f"n1500.{k}") or 0) for k in BUNDLED),
        "flood_records": int(c.get("flood_records", 0)),
        "air_station_within_8km": f.get("air.aqi") is not None,
        "census_coverage_pct": round(float((c11_cov if c11_cov is not None else f.get("pop.coverage")) or 0.0) * 100),
        "ghs_pop_2025_coverage_pct": round(float(f.get("pop.coverage") or 0.0) * 100),
        "elevation_m": f.get("elevation_m"),
        "slope_deg": f.get("slope_deg"),
        "relative_elevation_m": f.get("relative_elevation_m"),
        "scored_parameters": len(res["scored"]),
        "total_parameters": len(res["parameters"]),
        "available_indicators": sum(1 for p in res["parameters"] for i in p["indicators"] if i["available"]),
        "total_indicators": sum(len(p["indicators"]) for p in res["parameters"]),
    }
    from . import ml
    flood_ml = ml.get_flood_susceptibility_by_cell(cell_id)
    terrain = {
        "elevation_m": f.get("elevation_m"),
        "elevation_min_m": f.get("elevation_min_m"),
        "slope_deg": f.get("slope_deg"),
        "relative_elevation_m": f.get("relative_elevation_m"),
    }
    return dict(cell=row, residential=res, commercial=com, risk=rk, confidence=conf,
                observations=observations,
                terrain=terrain,
                flood_susceptibility=flood_ml,
                residential_explanation=explain("residential", res, f),
                commercial_explanation=explain("commercial", com, f, category),
                features={k: v for k, v in f.items() if v is not None and not k.startswith("n300")},
                neighbours=nb, method=__doc__.strip().split("\n\n")[1])


def best(field="residential_adjusted", category="other", limit=10):
    if field == "flood_susceptibility":
        from . import ml
        flood_map = ml.get_flood_susceptibility_map()
        rows = [
            dict(r, flood_susceptibility=flood_map[r["id"]]["probability"])
            for r in scored(category)
            if r["id"] in flood_map
        ]
        return sorted(rows, key=lambda r: -r["flood_susceptibility"])[:limit]
    rows = [r for r in scored(category) if r.get(field) is not None]
    return sorted(rows, key=lambda r: -r[field])[:limit]
