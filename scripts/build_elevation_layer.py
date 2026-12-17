"""Build Bengaluru terrain & elevation layer from Copernicus GLO-30 DEM (30 m).

Reads ``data/raw/bengaluru_dem_30m.tif`` via ``rasterio``, converts degree
pixel spacing to metres at Bengaluru's latitude before computing terrain slope
in degrees via ``np.gradient``, aggregates elevation and slope metrics onto all
714 Bengaluru 1 km grid cells (EPSG:32643), and writes compact
``urbanlens/public/elevation.json.gz``.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
from pathlib import Path

import numpy as np
import rasterio

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from urbanlens import geo  # noqa: E402
from urbanlens.config import CONFIG  # noqa: E402
from urbanlens.features import ELEVATION_PATH, clear_caches, gba_wards, in_gba  # noqa: E402

DEFAULT_DEM_PATH = ROOT / "data" / "raw" / "bengaluru_dem_30m.tif"


def _to_utm_grid(lat_2d: np.ndarray, lon_2d: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized EPSG:32643 forward projection matching ``urbanlens.geo.to_utm``."""
    phi = np.radians(lat_2d)
    lam = np.radians(lon_2d) - geo.LON0
    t = np.sinh(np.arctanh(np.sin(phi)) - geo._e * np.arctanh(geo._e * np.sin(phi)))
    xi_p = np.arctan2(t, np.cos(lam))
    eta_p = np.arctanh(np.sin(lam) / np.sqrt(1.0 + t * t))
    xi = xi_p.copy()
    eta = eta_p.copy()
    for j, a in enumerate(geo._alpha, 1):
        xi += a * np.sin(2 * j * xi_p) * np.cosh(2 * j * eta_p)
        eta += a * np.cos(2 * j * xi_p) * np.sinh(2 * j * eta_p)
    return geo.FALSE_E + geo.K0 * geo._A * eta, geo.K0 * geo._A * xi


def _bengaluru_grid_cells(cell_m: int) -> list[dict]:
    """Return the exact 1 km UTM grid cell definitions inside GBA wards."""
    wards = gba_wards()
    xs = [x for w in wards for x in (w["box"][0], w["box"][2])]
    ys = [y for w in wards for y in (w["box"][1], w["box"][3])]
    x0, x1 = int(min(xs) // cell_m) * cell_m, int(max(xs) // cell_m + 1) * cell_m
    y0, y1 = int(min(ys) // cell_m) * cell_m, int(max(ys) // cell_m + 1) * cell_m
    cells = []
    for gx in range(x0, x1, cell_m):
        for gy in range(y0, y1, cell_m):
            cx, cy = gx + cell_m / 2.0, gy + cell_m / 2.0
            ward = in_gba(cx, cy)
            if not ward:
                continue
            lat, lon = geo.from_utm(cx, cy)
            i, j = gx // cell_m, gy // cell_m
            cells.append({"id": f"{i}_{j}", "i": i, "j": j, "lat": round(lat, 6), "lon": round(lon, 6), "ward": ward["name"]})
    return cells


def build_elevation_layer(
    dem_path: Path = DEFAULT_DEM_PATH,
    out_path: Path = ELEVATION_PATH,
    cell_m: int | None = None,
) -> dict:
    """Compute cell-level elevation, min elevation, slope (deg), and 3x3 relative elevation."""
    if not dem_path.exists():
        raise FileNotFoundError(f"DEM GeoTIFF not found: {dem_path}")

    cell_size = int(cell_m or CONFIG["grid"]["cell_m"])
    grid_cells = _bengaluru_grid_cells(cell_size)
    cell_coords = {(c["i"], c["j"]): c for c in grid_cells}

    with rasterio.open(dem_path) as src:
        arr = src.read(1).astype(np.float64)
        transform = src.transform
        nodata = src.nodata
        if nodata is not None:
            arr = np.where(np.isclose(arr, float(nodata), rtol=1e-6, atol=1e-6), np.nan, arr)

    rows, cols = arr.shape
    lat_center = float(transform.f + (rows / 2.0) * transform.e)
    dy_m = abs(float(transform.e)) * 111320.0
    dx_m = abs(float(transform.a)) * 111320.0 * math.cos(math.radians(lat_center))

    dz_dy, dz_dx = np.gradient(arr, dy_m, dx_m)
    slope_deg = np.degrees(np.arctan(np.hypot(dz_dx, dz_dy)))

    lats = transform.f + (np.arange(rows, dtype=np.float64) + 0.5) * transform.e
    lons = transform.c + (np.arange(cols, dtype=np.float64) + 0.5) * transform.a
    lon_2d, lat_2d = np.meshgrid(lons, lats)
    utm_x, utm_y = _to_utm_grid(lat_2d, lon_2d)

    ci = np.floor(utm_x / cell_size).astype(np.int32)
    cj = np.floor(utm_y / cell_size).astype(np.int32)
    valid = np.isfinite(arr) & np.isfinite(slope_deg)

    min_i = min(k[0] for k in cell_coords)
    max_i = max(k[0] for k in cell_coords)
    min_j = min(k[1] for k in cell_coords)
    max_j = max(k[1] for k in cell_coords)
    mask = valid & (ci >= min_i) & (ci <= max_i) & (cj >= min_j) & (cj <= max_j)

    elev_buckets: dict[tuple[int, int], list[float]] = {}
    slope_buckets: dict[tuple[int, int], list[float]] = {}
    for iv, jv, ev, sv in zip(
        ci[mask].tolist(),
        cj[mask].tolist(),
        arr[mask].tolist(),
        slope_deg[mask].tolist(),
    ):
        key = (iv, jv)
        if key in cell_coords:
            elev_buckets.setdefault(key, []).append(ev)
            slope_buckets.setdefault(key, []).append(sv)

    mean_elev: dict[tuple[int, int], float] = {
        key: float(np.mean(vals)) for key, vals in elev_buckets.items()
    }

    records: dict[str, dict] = {}
    for (i, j), c in cell_coords.items():
        els = elev_buckets.get((i, j))
        sls = slope_buckets.get((i, j))
        if not els:
            continue
        el_mean = mean_elev[(i, j)]
        el_min = float(np.min(els))
        sl_mean = float(np.mean(sls)) if sls else 0.0
        nb_means = [
            mean_elev[(i + di, j + dj)]
            for di in (-1, 0, 1)
            for dj in (-1, 0, 1)
            if not (di == 0 and dj == 0) and (i + di, j + dj) in mean_elev
        ]
        rel_el = (el_mean - float(np.mean(nb_means))) if nb_means else 0.0
        records[c["id"]] = {
            "id": c["id"],
            "i": i,
            "j": j,
            "elevation_m": round(el_mean, 2),
            "elevation_min_m": round(el_min, 2),
            "slope_deg": round(sl_mean, 2),
            "relative_elevation_m": round(rel_el, 2),
            "dem_pixels": len(els),
        }

    payload = {
        "dataset_key": "elevation",
        "source": "Copernicus DEM GLO-30 (30 m)",
        "licence": "Copernicus DEM Open Licence",
        "cell_m": cell_size,
        "dy_m": round(dy_m, 4),
        "dx_m": round(dx_m, 4),
        "cell_count": len(records),
        "cells": records,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out_path, "wt", encoding="utf-8") as fh:
        json.dump(payload, fh, separators=(",", ":"))
    clear_caches()
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build 1 km terrain & elevation layer from GLO-30 DEM.")
    parser.add_argument("--dem", type=Path, default=DEFAULT_DEM_PATH, help="Path to DEM GeoTIFF")
    parser.add_argument("--out", type=Path, default=ELEVATION_PATH, help="Output .json.gz path")
    args = parser.parse_args(argv)

    res = build_elevation_layer(args.dem, args.out)
    vals = list(res["cells"].values())
    els = [v["elevation_m"] for v in vals]
    sls = [v["slope_deg"] for v in vals]
    rels = [v["relative_elevation_m"] for v in vals]
    print(
        f"Built elevation layer -> {args.out} ({res['cell_count']} cells, "
        f"dx={res['dx_m']} m, dy={res['dy_m']} m)"
    )
    print(
        f"  elevation_m: {min(els):.2f}..{max(els):.2f} (mean {np.mean(els):.2f}) | "
        f"slope_deg: {min(sls):.2f}..{max(sls):.2f} (mean {np.mean(sls):.2f}) | "
        f"relative_elevation_m: {min(rels):+.2f}..{max(rels):+.2f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
