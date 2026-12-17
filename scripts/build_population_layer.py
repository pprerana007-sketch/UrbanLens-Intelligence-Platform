"""Multi-year population layer builder & provenance synchronization script.

Supports:
1. Syncing the official Census 2011 baseline (``census2011_wards.json.gz``) with
   full provenance (year, source, licence, published date, ``data_type="official_census"``)
   into SQLite/PostGIS tables ``population_indicators`` and ``dataset_metadata``.
2. Ingesting verified gridded population GeoTIFF rasters (such as Copernicus
   GHS-POP E2025 R2023A 100 m GeoTIFFs) clipped to Bengaluru bounds
   (12.72-13.23 N, 77.38-77.95 E), aggregating counts to all 369 GBA wards,
   emitting compact committed-ready artifacts ``ghs_pop_2025_wards.json.gz`` and
   ``ghs_pop_2025_grid.json.gz``, storing ``data_type="gridded_estimate"``,
   and computing matched-footprint inter-epoch growth rates.
3. Ingesting official newer ward-level Census GeoJSON or CSV tables with
   ``data_type="official_census"``.

Never fabricates or extrapolates missing census/raster years.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
from pathlib import Path

import numpy as np
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from urbanlens import db, population  # noqa: E402
from urbanlens.datasets import REGISTRY  # noqa: E402
from urbanlens.features import gba_wards  # noqa: E402
from urbanlens.geo import point_in_polygon, ring_area, to_utm  # noqa: E402
from urbanlens.public_data import load  # noqa: E402

BENGALURU_BOUNDS = (12.72, 77.38, 13.23, 77.95)  # min_lat, min_lon, max_lat, max_lon
EPOCHS_PATH = population.EPOCHS_PATH
DEFAULT_GHS_TIF = ROOT / "data" / "raw" / "bengaluru_ghs_pop_2025.tif"


def _ward_spatial_buckets():
    """Index GBA ward polygons into 1 km UTM cells for fast raster pixel aggregation."""
    wards = gba_wards()
    buckets: dict[tuple[int, int], list[dict]] = {}
    for w in wards:
        x0, y0, x1, y1 = w["box"]
        area_m2 = sum(max(0.0, ring_area(p[0]) - sum(ring_area(h) for h in p[1:])) for p in w["polys"])
        w["area_m2"] = area_m2
        for gx in range(int(x0 // 1000), int(x1 // 1000) + 1):
            for gy in range(int(y0 // 1000), int(y1 // 1000) + 1):
                buckets.setdefault((gx, gy), []).append(w)
    return wards, buckets


def _find_ward(x: float, y: float, buckets: dict[tuple[int, int], list[dict]]) -> dict | None:
    for w in buckets.get((int(x // 1000), int(y // 1000)), ()):
        x0, y0, x1, y1 = w["box"]
        if x0 <= x <= x1 and y0 <= y <= y1 and any(point_in_polygon(x, y, p) for p in w["polys"]):
            return w
    return None


def _read_geotiff_bengaluru(path: Path):
    """Read pixels inside Bengaluru bounding box using rasterio (preferred) or Pillow GeoTIFF tags."""
    min_lat, min_lon, max_lat, max_lon = BENGALURU_BOUNDS
    try:
        import rasterio  # type: ignore
        from rasterio.windows import from_bounds  # type: ignore

        with rasterio.open(path) as src:
            win = from_bounds(min_lon, min_lat, max_lon, max_lat, src.transform)
            win = win.intersection(rasterio.windows.Window(0, 0, src.width, src.height))
            arr = src.read(1, window=win, masked=False).astype(np.float64)
            transform = src.window_transform(win)
            nodata = src.nodata
            rows, cols = arr.shape
            c_idx = np.arange(cols, dtype=np.float64) + 0.5
            r_idx = np.arange(rows, dtype=np.float64) + 0.5
            lons = transform.c + c_idx * transform.a
            lats = transform.f + r_idx * transform.e
            meta = {
                "origin_lon": float(transform.c),
                "origin_lat": float(transform.f),
                "dlon": float(transform.a),
                "dlat": float(transform.e),
                "rows": int(rows),
                "cols": int(cols),
            }
            return arr, lats, lons, nodata, meta
    except ImportError:
        pass

    from PIL import Image

    with Image.open(path) as im:
        tags = getattr(im, "tag_v2", {})
        scale = tags.get(33550)   # ModelPixelScaleTag (sx, sy, sz)
        tie = tags.get(33922)     # ModelTiepointTag (i, j, k, x, y, z)
        if not scale or not tie or len(scale) < 2 or len(tie) < 6:
            raise RuntimeError(
                "GeoTIFF tags missing or rasterio is not installed. "
                "Install rasterio (`pip install rasterio`) for full GeoTIFF support."
            )
        sx, sy = float(scale[0]), float(scale[1])
        ti, tj, _, tx, ty, _ = [float(v) for v in tie[:6]]
        nodata_raw = tags.get(42113)
        nodata = float(nodata_raw) if nodata_raw is not None else None
        arr = np.asarray(im, dtype=np.float64)
        rows, cols = arr.shape
        lons = tx + (np.arange(cols, dtype=np.float64) + 0.5 - ti) * sx
        lats = ty - (np.arange(rows, dtype=np.float64) + 0.5 - tj) * sy
        lon_mask = (lons >= min_lon) & (lons <= max_lon)
        lat_mask = (lats >= min_lat) & (lats <= max_lat)
        if not lon_mask.any() or not lat_mask.any():
            raise ValueError(f"GeoTIFF {path} does not intersect Bengaluru bounds {BENGALURU_BOUNDS}.")
        r_slice = np.where(lat_mask)[0]
        c_slice = np.where(lon_mask)[0]
        arr_sub = arr[r_slice[0]:r_slice[-1] + 1, c_slice[0]:c_slice[-1] + 1]
        lats_sub = lats[r_slice[0]:r_slice[-1] + 1]
        lons_sub = lons[c_slice[0]:c_slice[-1] + 1]
        meta = {
            "origin_lon": float(lons_sub[0] - 0.5 * sx),
            "origin_lat": float(lats_sub[0] + 0.5 * sy),
            "dlon": sx,
            "dlat": -sy,
            "rows": int(arr_sub.shape[0]),
            "cols": int(arr_sub.shape[1]),
        }
        return arr_sub, lats_sub, lons_sub, nodata, meta


def ingest_geotiff(
    path: Path,
    year: int,
    source: str,
    licence: str,
    published: str | None = None,
    dataset_key: str | None = None,
    url: str = population.GHS_POP_URL,
) -> dict:
    """Aggregate a verified gridded population GeoTIFF into GBA wards."""
    if not path.exists():
        raise FileNotFoundError(f"GeoTIFF file not found: {path}")
    arr, lats, lons, nodata, _ = _read_geotiff_bengaluru(path)
    wards, buckets = _ward_spatial_buckets()
    totals = {w["id"]: 0.0 for w in wards}
    pixel_counts = {w["id"]: 0 for w in wards}

    rows, cols = arr.shape
    for r in range(rows):
        lat = float(lats[r])
        if not (BENGALURU_BOUNDS[0] <= lat <= BENGALURU_BOUNDS[2]):
            continue
        row_vals = arr[r]
        for c in range(cols):
            val = float(row_vals[c])
            if not math.isfinite(val) or val < 0:
                continue
            if nodata is not None and math.isclose(val, float(nodata), rel_tol=1e-6, abs_tol=1e-6):
                continue
            lon = float(lons[c])
            if not (BENGALURU_BOUNDS[1] <= lon <= BENGALURU_BOUNDS[3]):
                continue
            x, y = to_utm(lat, lon)
            w = _find_ward(x, y, buckets)
            if w is not None:
                totals[w["id"]] += val
                pixel_counts[w["id"]] += 1

    ward_rows = []
    for w in wards:
        if pixel_counts[w["id"]] == 0:
            continue
        area_km2 = round(w["area_m2"] / 1e6, 4) if w.get("area_m2") else None
        pop_val = round(totals[w["id"]])
        density = round(pop_val / area_km2, 1) if area_km2 and area_km2 > 0 else None
        ward_rows.append({
            "ward_no": int(w["number"]) if str(w["number"]).isdigit() else None,
            "area_id": w["id"],
            "name": w["name"],
            "corporation": w.get("corporation"),
            "population": pop_val,
            "households": None,
            "workers": None,
            "literate": None,
            "area_km2": area_km2,
            "density_per_km2": density,
            "pixel_count": pixel_counts[w["id"]],
        })

    if not ward_rows or sum(r["population"] for r in ward_rows) <= 0:
        raise ValueError(f"No valid population pixels fell inside Bengaluru GBA wards in {path}.")

    if dataset_key:
        key = dataset_key
    elif "ghs" in path.name.lower() or "ghs-pop" in source.lower():
        key = f"ghs_pop_{year}"
    else:
        key = f"gridded_{year}"

    display_name = (
        population.GHS_2025_PROVENANCE_LABEL
        if key == "ghs_pop_2025"
        else f"{source or 'Gridded population'} {year} (aggregated to GBA wards)"
    )
    return {
        "dataset_key": key,
        "name": display_name,
        "year": int(year),
        "epoch": int(year),
        "source": source,
        "licence": licence,
        "published": published,
        "data_type": "gridded_estimate",
        "url": url,
        "coverage": f"GBA wards ({len(ward_rows)} wards covered from raster pixels)",
        "limitations": "Dasymetric gridded population estimate aggregated to GBA ward polygons.",
        "wards": ward_rows,
    }


def export_ghs_artifacts(path: Path, epoch: dict) -> tuple[Path, Path]:
    """Write compact ``ghs_pop_2025_wards.json.gz`` and ``ghs_pop_2025_grid.json.gz``."""
    arr, _, _, nodata, meta = _read_geotiff_bengaluru(path)
    if nodata is not None:
        arr = np.where(np.isclose(arr, float(nodata), rtol=1e-6, atol=1e-6), 0.0, arr)
    arr = np.where(np.isfinite(arr) & (arr > 0), arr, 0.0)

    wards_payload = [
        {
            "area_id": w["area_id"],
            "ward_no": w.get("ward_no"),
            "name": w["name"],
            "corporation": w.get("corporation"),
            "population": int(w["population"]),
            "area_km2": w.get("area_km2"),
            "density_per_km2": w.get("density_per_km2"),
            "pixel_count": w.get("pixel_count"),
        }
        for w in epoch["wards"]
    ]
    wards_path = population.GHS_WARDS_PATH
    wards_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(wards_path, "wt", encoding="utf-8") as fh:
        json.dump(wards_payload, fh, separators=(",", ":"))

    grid_payload = {
        "dataset_key": "ghs_pop_2025",
        "epoch": int(epoch["year"]),
        "source": epoch["source"],
        "provenance_label": population.GHS_2025_PROVENANCE_LABEL,
        "licence": epoch["licence"],
        "published": epoch.get("published"),
        "rows": meta["rows"],
        "cols": meta["cols"],
        "origin_lon": meta["origin_lon"],
        "origin_lat": meta["origin_lat"],
        "dlon": meta["dlon"],
        "dlat": meta["dlat"],
        "values": [[round(float(v), 2) if v > 0 else 0 for v in row] for row in arr],
    }
    grid_path = population.GHS_GRID_PATH
    with gzip.open(grid_path, "wt", encoding="utf-8") as fh:
        json.dump(grid_payload, fh, separators=(",", ":"))
    population.clear_epochs_cache()
    return wards_path, grid_path


def ingest_ward_csv(
    path: Path,
    year: int,
    source: str,
    licence: str,
    published: str | None = None,
    dataset_key: str | None = None,
    data_type: str = "official_census",
    url: str = "",
) -> dict:
    """Ingest a verified ward population CSV (columns: ward_no or name, population, optional households/workers/literate/area_km2)."""
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")
    wards = load("wards")
    by_num = {str(w.get("number", "")).strip(): w for w in wards}
    by_name = {w["name"].strip().lower(): w for w in wards}

    ward_rows = []
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            pop_val = row.get("population") or row.get("POP_TOTAL")
            if pop_val is None or str(pop_val).strip() == "":
                continue
            wno = str(row.get("ward_no") or row.get("WARD_NO") or "").strip()
            wname = str(row.get("name") or row.get("WARD_NAME") or "").strip()
            matched = by_num.get(wno) or by_name.get(wname.lower())
            ward_rows.append({
                "ward_no": int(wno) if wno.isdigit() else (int(matched["number"]) if matched and str(matched["number"]).isdigit() else None),
                "area_id": matched["id"] if matched else None,
                "name": matched["name"] if matched else (wname or f"Ward {wno}"),
                "population": int(round(float(pop_val))),
                "households": int(float(row["households"])) if row.get("households") else None,
                "workers": int(float(row["workers"])) if row.get("workers") else None,
                "literate": int(float(row["literate"])) if row.get("literate") else None,
                "area_km2": float(row["area_km2"]) if row.get("area_km2") else None,
            })
    if not ward_rows:
        raise ValueError(f"No valid ward population rows parsed from {path}.")

    key = dataset_key or f"census{year}"
    return {
        "dataset_key": key,
        "name": f"Population ward table ({year})",
        "year": int(year),
        "source": source,
        "licence": licence,
        "published": published,
        "data_type": data_type,
        "url": url,
        "coverage": f"{len(ward_rows)} ward rows",
        "limitations": "Official tabular ward population matched to GBA/BBMP wards.",
        "wards": ward_rows,
    }


def ingest_census_geojson(
    path: Path,
    year: int,
    source: str,
    licence: str,
    published: str | None = None,
    dataset_key: str | None = None,
    url: str = "",
) -> dict:
    """Ingest a verified official census ward GeoJSON (using WARD_NO/WARD_NAME/POP_TOTAL or lowercase equivalents)."""
    if not path.exists():
        raise FileNotFoundError(f"GeoJSON file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    ward_rows = []
    for feat in data.get("features", []):
        p = feat.get("properties") or {}
        wno = p.get("WARD_NO", p.get("ward_no"))
        wname = p.get("WARD_NAME", p.get("name"))
        pop = p.get("POP_TOTAL", p.get("population"))
        if pop is None:
            continue
        ward_rows.append({
            "ward_no": int(wno) if wno is not None and str(wno).isdigit() else None,
            "area_id": p.get("area_id") or (f"census-{year}-{wno}" if wno is not None else None),
            "name": str(wname or f"Ward {wno}"),
            "population": int(round(float(pop))),
            "households": int(p["TOT_HH"]) if p.get("TOT_HH") is not None else p.get("households"),
            "workers": int(p["POP_WORK"]) if p.get("POP_WORK") is not None else p.get("workers"),
            "literate": int(p["POP_LIT"]) if p.get("POP_LIT") is not None else p.get("literate"),
            "area_km2": float(p["AREA_SQ_KM"]) if p.get("AREA_SQ_KM") is not None else p.get("area_km2"),
        })
    if not ward_rows:
        raise ValueError(f"No valid ward features with population found in {path}.")
    key = dataset_key or f"census{year}"
    return {
        "dataset_key": key,
        "name": f"Census of India {year} ward population ({len(ward_rows)} wards)",
        "year": int(year),
        "source": source,
        "licence": licence,
        "published": published,
        "data_type": "official_census",
        "url": url,
        "coverage": f"{len(ward_rows)} census ward polygons",
        "limitations": "Official ward-level census release.",
        "wards": ward_rows,
    }


def save_epoch_bundle(epoch: dict, epochs_path: Path = EPOCHS_PATH) -> list[dict]:
    """Persist an ingested epoch to ``population_epochs.json.gz`` (replacing same or stale worldpop2025 keys)."""
    existing: list[dict] = []
    if epochs_path.exists():
        with gzip.open(epochs_path, "rt", encoding="utf-8") as fh:
            loaded = json.load(fh)
            if isinstance(loaded, list):
                existing = [
                    e for e in loaded
                    if e.get("dataset_key") not in (epoch["dataset_key"], "worldpop2025")
                ]
    existing.append(epoch)
    existing.sort(key=lambda e: int(e["year"]))
    epochs_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(epochs_path, "wt", encoding="utf-8") as fh:
        json.dump(existing, fh, separators=(",", ":"))
    population.clear_epochs_cache()
    return existing


def purge_stale_worldpop_rows() -> None:
    """Remove any stale ``worldpop2025`` / ``worldpop`` rows from SQLite metadata and population_indicators."""
    db.init()
    with db.engine.begin() as conn:
        conn.execute(db.population_indicators.delete().where(db.population_indicators.c.dataset_key == "worldpop2025"))
        conn.execute(db.data_confidence_metrics.delete().where(db.data_confidence_metrics.c.dataset.in_(("worldpop2025", "worldpop"))))
        conn.execute(db.dataset_metadata.delete().where(db.dataset_metadata.c.key.in_(("worldpop2025", "worldpop"))))


def sync_epoch_to_db(epoch: dict) -> None:
    """Upsert an ingested epoch into ``dataset_metadata`` and ``population_indicators``."""
    db.init()
    purge_stale_worldpop_rows()
    key = epoch["dataset_key"]
    with db.engine.begin() as conn:
        existing_meta = conn.execute(select(db.dataset_metadata.c.key).where(db.dataset_metadata.c.key == key)).first()
        meta_vals = dict(
            name=epoch["name"],
            source=epoch["source"],
            url=epoch.get("url", ""),
            collected=epoch.get("published"),
            updated=epoch.get("published"),
            coverage=epoch.get("coverage", "Bengaluru"),
            attributes="Ward-level population",
            limitations=epoch.get("limitations", ""),
            reliability=0.9 if epoch["data_type"] == "official_census" else 0.8,
            year=int(epoch["year"]),
            licence=epoch["licence"],
            published=epoch.get("published"),
            data_type=epoch["data_type"],
        )
        if existing_meta:
            conn.execute(db.dataset_metadata.update().where(db.dataset_metadata.c.key == key).values(**meta_vals))
        else:
            conn.execute(db.dataset_metadata.insert().values(key=key, **meta_vals))

        conn.execute(db.population_indicators.delete().where(db.population_indicators.c.dataset_key == key))
        conn.execute(
            db.population_indicators.insert(),
            [
                dict(
                    ward_no=w.get("ward_no"),
                    name=w["name"],
                    population=int(round(w["population"])),
                    households=w.get("households"),
                    workers=w.get("workers"),
                    literate=w.get("literate"),
                    area_km2=w.get("area_km2"),
                    census_year=int(epoch["year"]),
                    year=int(epoch["year"]),
                    source=epoch["source"],
                    licence=epoch["licence"],
                    published=epoch.get("published"),
                    data_type=epoch["data_type"],
                    dataset_key=key,
                    area_id=w.get("area_id"),
                )
                for w in epoch["wards"]
            ],
        )


def sync_baseline() -> dict:
    """Initialize DB, ensure census2011 baseline is synced cleanly, and return epoch summary."""
    db.init()
    purge_stale_worldpop_rows()
    c11 = REGISTRY["census2011"]
    with db.engine.begin() as conn:
        count_2011 = conn.execute(
            select(db.population_indicators.c.id).where(db.population_indicators.c.dataset_key == "census2011")
        ).first()
        if not count_2011:
            conn.execute(
                db.population_indicators.delete().where(db.population_indicators.c.census_year == 2011)
            )
            conn.execute(
                db.population_indicators.insert(),
                [
                    dict(
                        ward_no=w["ward_no"],
                        name=w["name"],
                        population=w["population"],
                        households=w["households"],
                        workers=w["workers"],
                        literate=w["literate"],
                        area_km2=w["area_km2"],
                        census_year=2011,
                        year=2011,
                        source=c11["source"],
                        licence=c11["licence"],
                        published=c11["published"],
                        data_type=c11["data_type"],
                        dataset_key="census2011",
                        area_id=f"bbmp-2011-{w['ward_no']}",
                    )
                    for w in load("census2011_wards")
                ],
            )
        summary = population.summarize_db_epochs(conn)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build & inspect multi-year population intelligence layers for UrbanLens.")
    parser.add_argument("--geotiff", type=Path, help="Path to verified GHS-POP / gridded population GeoTIFF")
    parser.add_argument("--census-geojson", type=Path, help="Path to verified official Census ward GeoJSON")
    parser.add_argument("--ward-csv", type=Path, help="Path to verified ward population CSV")
    parser.add_argument("--year", type=int, help="Epoch year for the ingested dataset (required with --geotiff/--census-geojson/--ward-csv)")
    parser.add_argument("--source", default="", help="Source attribution string")
    parser.add_argument("--licence", default="", help="Dataset licence (e.g. CC BY 4.0)")
    parser.add_argument("--published", default=None, help="Publication date YYYY-MM-DD")
    parser.add_argument("--dataset-key", default=None, help="Dataset key (e.g. ghs_pop_2025)")
    parser.add_argument("--data-type", choices=("official_census", "gridded_estimate"), default=None)
    parser.add_argument("--sync-baseline", action="store_true", help="Sync Historical Official Baseline (2011) into SQLite")
    parser.add_argument("--build-ghs-2025", action="store_true", help="Ingest data/raw/bengaluru_ghs_pop_2025.tif under key ghs_pop_2025")
    args = parser.parse_args(argv)

    summary = sync_baseline()

    if args.build_ghs_2025:
        args.geotiff = args.geotiff or DEFAULT_GHS_TIF
        args.year = args.year or 2025
        args.dataset_key = args.dataset_key or "ghs_pop_2025"
        args.source = args.source or "Copernicus GHS-POP E2025 R2023A (100m)"
        args.licence = args.licence or "CC BY 4.0"
        args.published = args.published or "2023-05-01"

    if args.geotiff or args.census_geojson or args.ward_csv:
        if not args.year:
            parser.error("--year is required when ingesting a dataset.")
        if args.geotiff:
            epoch = ingest_geotiff(
                args.geotiff,
                year=args.year,
                source=args.source or "Copernicus GHS-POP E2025 R2023A (100m)",
                licence=args.licence or "CC BY 4.0",
                published=args.published or ("2023-05-01" if args.year == 2025 else None),
                dataset_key=args.dataset_key,
            )
            if epoch["dataset_key"] == "ghs_pop_2025":
                wards_p, grid_p = export_ghs_artifacts(args.geotiff, epoch)
                print(f"Saved GHS-POP 2025 wards -> {wards_p}")
                print(f"Saved GHS-POP 2025 grid  -> {grid_p}")
        elif args.census_geojson:
            epoch = ingest_census_geojson(
                args.census_geojson,
                year=args.year,
                source=args.source or f"Census of India {args.year}",
                licence=args.licence or "Government Open Data",
                published=args.published,
                dataset_key=args.dataset_key,
            )
        else:
            epoch = ingest_ward_csv(
                args.ward_csv,
                year=args.year,
                source=args.source or f"Ward Population Table {args.year}",
                licence=args.licence or "See source",
                published=args.published,
                dataset_key=args.dataset_key,
                data_type=args.data_type or "official_census",
            )
        save_epoch_bundle(epoch)
        sync_epoch_to_db(epoch)
        with db.engine.connect() as conn:
            summary = population.summarize_db_epochs(conn)

    print(f"Population epochs loaded: {summary['epochs_available']} ({summary['status']})")
    for ep in summary["epochs"]:
        print(
            f"  - {ep['year']} [{ep['dataset_key']}] | {ep['provenance_label']} | "
            f"{ep['observed_vs_estimated']} | total={ep['total_population']:,} | wards={ep['ward_count']} | licence={ep['licence']}"
        )
    if summary["growth"]:
        g = summary["growth"]
        print(
            f"Inter-epoch growth ({g['from_year']}->{g['to_year']}): "
            f"{g['absolute_change']:+,} ({g['percent_change']:+.2f}%, CAGR {g['cagr_pct']:+.2f}%/yr)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
