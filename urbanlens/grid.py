"""Grid-based micro-location intelligence.

Grid: square cells of ``grid.cell_m`` metres (default 1000 m) in WGS 84 / UTM 43N
(EPSG:32643), aligned to multiples of the cell size. A cell is included when its
centroid falls inside a GBA ward polygon (2025). Each cell's indicators are the
point features at its centroid, so a cell score equals the point assessment at
that centroid. Cell population is the Census 2011 areal-weighted population
inside the square.

Why 1 km: it is roughly a 12-15 minute walk, matches the 500 m-1.5 km counting
radii (finer cells would be strongly autocorrelated), keeps ~750 cells for the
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

from . import risk, scoring
from .config import CONFIG, PATH as CONFIG_PATH
from .db import db_path
from .features import COMMERCIAL, gba_wards, in_gba, point_features, population_in
from .geo import from_utm, square

CELL = int(os.getenv("URBANLENS_GRID_M", CONFIG["grid"]["cell_m"]))
_lock = threading.Lock()
LAYERS = {
    "residential": "Residential suitability",
    "commercial": "Commercial suitability",
    "flood": "Flood-risk (exposure index)",
    "healthcare": "Healthcare accessibility",
    "business_density": "Business density",
    "opportunity": "Market opportunity",
    "population": "Population density (Census 2011)",
    "transport": "Transport accessibility",
    "education": "Education accessibility",
    "environment": "Environmental quality",
}


def _cache_file():
    src = Path(__file__).with_name("public")
    h = hashlib.sha256()
    for p in sorted(src.glob("*")):
        h.update(p.name.encode()); h.update(str(p.stat().st_size).encode())
    h.update(Path(CONFIG_PATH).read_bytes()); h.update(str(CELL).encode()); h.update(b"grid-v1")
    return db_path / f"grid-{CELL}-{h.hexdigest()[:12]}.json.gz"


def _build():
    xs = [x for w in gba_wards() for x in (w["box"][0], w["box"][2])]
    ys = [y for w in gba_wards() for y in (w["box"][1], w["box"][3])]
    x0, x1 = int(min(xs) // CELL) * CELL, int(max(xs) // CELL + 1) * CELL
    y0, y1 = int(min(ys) // CELL) * CELL, int(max(ys) // CELL + 1) * CELL
    cells = []
    for gx in range(x0, x1, CELL):
        for gy in range(y0, y1, CELL):
            cx, cy = gx + CELL / 2, gy + CELL / 2
            ward = in_gba(cx, cy)
            if not ward:
                continue
            lat, lon = from_utm(cx, cy)
            f, ev = point_features(lat, lon)
            tot, covered = population_in(square(gx, gy, CELL), (gx, gy, gx + CELL, gy + CELL))
            share = covered / (CELL * CELL)
            f["cell.population"] = round(tot["population"]) if share >= CONFIG["grid"]["min_population_coverage"] else None
            f["cell.pop_density"] = round(tot["population"] / (covered / 1e6)) if share >= 0.5 and covered else None
            corners = [from_utm(gx, gy), from_utm(gx + CELL, gy + CELL)]
            cells.append(dict(id=f"{gx // CELL}_{gy // CELL}", i=gx // CELL, j=gy // CELL, lat=round(lat, 6),
                              lon=round(lon, 6), bounds=[[round(corners[0][0], 6), round(corners[0][1], 6)],
                                                         [round(corners[1][0], 6), round(corners[1][1], 6)]],
                              ward=ward["name"], ward_id=ward["id"], corporation=ward["corporation"],
                              features=f, flood_records=len(ev["flood"])))
    return cells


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
            infrastructure=pr["civic"]["score"]))
    return out


LAYER_FIELD = {"residential": "residential_adjusted", "commercial": "commercial", "flood": "flood",
               "healthcare": "healthcare", "business_density": "business_density", "opportunity": "opportunity",
               "population": "pop_density", "transport": "transport", "education": "education",
               "environment": "environment"}


def layer(name: str, category: str = "other"):
    if name not in LAYER_FIELD:
        raise KeyError(name)
    field = LAYER_FIELD[name]
    rows = scored(category)
    vals = [r[field] for r in rows if r[field] is not None]
    return dict(layer=name, label=LAYERS[name], field=field, category=category, cell_m=CELL,
                crs="EPSG:32643 grid, WGS84 output",
                scale="0-10" if name not in ("flood", "business_density", "population") else "raw",
                higher_is_better=name not in ("flood",),
                stats=dict(min=min(vals, default=None), max=max(vals, default=None), count=len(vals),
                           missing=len(rows) - len(vals)),
                cells=[dict(id=r["id"], b=r["bounds"], v=r[field]) for r in rows])


def cell_detail(cell_id: str, category: str = "other"):
    c = by_id().get(cell_id)
    if not c:
        return None
    from .assessment import explain
    f = c["features"]
    res = scoring.residential(f)
    com = scoring.commercial(f, category)
    rk = risk.assess(f, dict(air=None))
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
    return dict(cell=row, residential=res, commercial=com, risk=rk,
                residential_explanation=explain("residential", res, f),
                features={k: v for k, v in f.items() if v is not None and not k.startswith("n300")},
                neighbours=nb, method=__doc__.strip().split("\n\n")[1])


def best(field="residential_adjusted", category="other", limit=10):
    rows = [r for r in scored(category) if r.get(field) is not None]
    return sorted(rows, key=lambda r: -r[field])[:limit]
