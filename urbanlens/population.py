"""Multi-year population provenance and growth-rate intelligence.

Never fabricates population numbers. When only ``census2011`` is loaded, every
output clearly identifies it as **Census 2011 (Historical Official Baseline)** with
``data_type="official_census"`` and ``growth=None``. When additional verified
epochs (such as Copernicus GHS-POP 2025 R2023A 100 m gridded estimates ingested
via ``scripts/build_population_layer.py``) are present, this module calculates
exact period change and compound annual growth rate (CAGR) strictly on **matched
spatial footprints** (areal-weighted 2011 vs 2025 inside the same 1 km circle or
grid cell — never subtracting mismatched 198 BBMP vs 369 GBA ward IDs).
"""
from __future__ import annotations

from functools import lru_cache
import gzip
import json
from pathlib import Path
from typing import Sequence

from sqlalchemy import func, select

from .datasets import REGISTRY

PUBLIC_DIR = Path(__file__).with_name("public")
EPOCHS_PATH = PUBLIC_DIR / "population_epochs.json.gz"
GHS_WARDS_PATH = PUBLIC_DIR / "ghs_pop_2025_wards.json.gz"
GHS_GRID_PATH = PUBLIC_DIR / "ghs_pop_2025_grid.json.gz"

CENSUS_2011_PROVENANCE_LABEL = "Census 2011 (Historical Official Baseline)"
GHS_2025_PROVENANCE_LABEL = "Copernicus GHS-POP 2025 (100 m, Gridded Estimate — R2023A)"
GHS_POP_URL = "https://human-settlement.emergency.copernicus.eu/ghs_pop2023.php"
GHS_POP_INGEST_COMMAND = (
    "./.venv/bin/python scripts/build_population_layer.py "
    "--geotiff data/raw/bengaluru_ghs_pop_2025.tif --year 2025 "
    "--dataset-key ghs_pop_2025 "
    "--source \"Copernicus GHS-POP E2025 R2023A (100m)\" "
    "--licence \"CC BY 4.0\" --published \"2023-05-01\""
)

DATA_TYPE_LABELS = {
    "official_census": "Observed (Official Census)",
    "gridded_estimate": "Estimated (Gridded Model)",
}

WORLDPOP_INGEST_COMMAND = GHS_POP_INGEST_COMMAND
WORLDPOP_URL = GHS_POP_URL


@lru_cache(maxsize=1)
def load_extra_epochs() -> list[dict]:
    """Load verified additional population epochs from ``population_epochs.json.gz`` if present."""
    if not EPOCHS_PATH.exists():
        return []
    with gzip.open(EPOCHS_PATH, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        return []
    return [e for e in data if e.get("dataset_key") != "worldpop2025"]


@lru_cache(maxsize=1)
def load_ghs_wards() -> list[dict]:
    """Load Copernicus GHS-POP 2025 aggregates for all 369 GBA wards if present."""
    if not GHS_WARDS_PATH.exists():
        return []
    with gzip.open(GHS_WARDS_PATH, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, list) else []


@lru_cache(maxsize=1)
def load_ghs_grid() -> dict | None:
    """Load clipped 100 m Copernicus GHS-POP 2025 raster grid for fast areal lookups."""
    if not GHS_GRID_PATH.exists():
        return None
    with gzip.open(GHS_GRID_PATH, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, dict) and "values" in data else None


def clear_epochs_cache() -> None:
    load_extra_epochs.cache_clear()
    load_ghs_wards.cache_clear()
    load_ghs_grid.cache_clear()


def compute_growth_rate(
    pop_start: float | int | None,
    year_start: int | None,
    pop_end: float | int | None,
    year_end: int | None,
) -> dict | None:
    """Compute absolute change, percentage change, and CAGR (%) between two epochs."""
    if pop_start is None or pop_end is None or year_start is None or year_end is None:
        return None
    if year_end <= year_start or pop_start <= 0 or pop_end < 0:
        return None
    span = int(year_end) - int(year_start)
    abs_change = round(float(pop_end) - float(pop_start), 1)
    pct_change = round(((float(pop_end) - float(pop_start)) / float(pop_start)) * 100.0, 2)
    cagr = round((((float(pop_end) / float(pop_start)) ** (1.0 / span)) - 1.0) * 100.0, 2) if pop_end > 0 else -100.0
    return {
        "from_year": int(year_start),
        "to_year": int(year_end),
        "years": span,
        "from_population": round(float(pop_start)),
        "to_population": round(float(pop_end)),
        "absolute_change": round(abs_change),
        "percent_change": pct_change,
        "cagr_pct": cagr,
    }


def _provenance_label(year: int, data_type: str, source: str = "", dataset_key: str = "") -> str:
    if year == 2011 and data_type == "official_census":
        return CENSUS_2011_PROVENANCE_LABEL
    if dataset_key == "ghs_pop_2025" or "ghs-pop" in source.lower() or "ghs_pop" in dataset_key.lower():
        return GHS_2025_PROVENANCE_LABEL
    if data_type == "official_census":
        return f"Official Census ({year})"
    return f"Gridded Population Estimate ({year})"


def summarize_epochs_from_rows(rows: Sequence[dict]) -> dict:
    """Build city-wide multi-year summary and inter-epoch growth rates from epoch aggregates."""
    ordered = sorted(rows, key=lambda r: (int(r["year"]), 0 if r["data_type"] == "official_census" else 1))
    epochs = []
    for r in ordered:
        yr = int(r["year"])
        dt = r["data_type"] or "official_census"
        dkey = r.get("dataset_key") or f"pop_{yr}"
        src = r.get("source") or ""
        epochs.append({
            "year": yr,
            "epoch": yr,
            "dataset_key": dkey,
            "source": src,
            "licence": r.get("licence") or "",
            "published": r.get("published"),
            "data_type": dt,
            "is_estimated": dt != "official_census",
            "observed_vs_estimated": DATA_TYPE_LABELS.get(dt, dt),
            "provenance_label": _provenance_label(yr, dt, src, dkey),
            "total_population": int(round(r["total_population"])) if r.get("total_population") is not None else None,
            "ward_count": int(r.get("ward_count", 0)),
        })

    growth = None
    step_growths = []
    if len(epochs) >= 2:
        for prev, curr in zip(epochs, epochs[1:]):
            g = compute_growth_rate(prev["total_population"], prev["year"], curr["total_population"], curr["year"])
            if g:
                g["from_data_type"] = prev["data_type"]
                g["to_data_type"] = curr["data_type"]
                step_growths.append(g)
        growth = compute_growth_rate(
            epochs[0]["total_population"], epochs[0]["year"],
            epochs[-1]["total_population"], epochs[-1]["year"],
        )
        if growth:
            growth["from_data_type"] = epochs[0]["data_type"]
            growth["to_data_type"] = epochs[-1]["data_type"]

    latest = epochs[-1] if epochs else None
    status = (
        "trend" if len(epochs) >= 3
        else "change between two observations" if len(epochs) == 2
        else "single observation (no trend)"
    )
    return {
        "status": status,
        "epochs_available": len(epochs),
        "epochs": epochs,
        "latest": latest,
        "growth_available": growth is not None,
        "growth": growth,
        "period_growths": step_growths,
        "ghs_pop_integration": {
            "available": any(e["dataset_key"] == "ghs_pop_2025" or e["data_type"] == "gridded_estimate" for e in epochs),
            "url": GHS_POP_URL,
            "command": GHS_POP_INGEST_COMMAND,
        },
        "worldpop_integration": {
            "available": any(e["data_type"] == "gridded_estimate" for e in epochs),
            "url": WORLDPOP_URL,
            "command": WORLDPOP_INGEST_COMMAND,
        },
        "note": (
            f"Comparing {len(epochs)} population epochs ({epochs[0]['year']}–{epochs[-1]['year']}): "
            "Census 2011 (198 BBMP wards, ~712 km²) is labelled observed; Copernicus GHS-POP 2025 "
            "(100 m R2023A across 369 GBA wards, ~717 km²) is labelled estimated. "
            "Local growth rates are computed strictly on matched 1 km circle footprints."
            if len(epochs) >= 2
            else "Census 2011 (Historical Official Baseline) only. No newer verified census or gridded population raster is loaded yet."
        ),
    }


def summarize_db_epochs(conn) -> dict:
    """Query ``population_indicators`` and summarize all loaded population epochs."""
    from . import db

    q = (
        select(
            func.coalesce(db.population_indicators.c.year, db.population_indicators.c.census_year).label("year"),
            db.population_indicators.c.dataset_key,
            db.population_indicators.c.data_type,
            db.population_indicators.c.source,
            db.population_indicators.c.licence,
            db.population_indicators.c.published,
            func.sum(db.population_indicators.c.population).label("total_population"),
            func.count(db.population_indicators.c.id).label("ward_count"),
        )
        .group_by(
            func.coalesce(db.population_indicators.c.year, db.population_indicators.c.census_year),
            db.population_indicators.c.dataset_key,
            db.population_indicators.c.data_type,
            db.population_indicators.c.source,
            db.population_indicators.c.licence,
            db.population_indicators.c.published,
        )
    )
    c11 = REGISTRY["census2011"]
    rows = []
    for r in conn.execute(q).mappings():
        dkey = r["dataset_key"] or f"census{r['year'] or 2011}"
        if dkey == "worldpop2025":
            continue
        yr = r["year"] or 2011
        dt = r["data_type"] or "official_census"
        rows.append({
            "year": yr,
            "dataset_key": dkey,
            "data_type": dt,
            "source": r["source"] or c11["source"],
            "licence": r["licence"] or c11["licence"],
            "published": r["published"] or c11["published"],
            "total_population": r["total_population"],
            "ward_count": r["ward_count"],
        })
    if not rows:
        from .public_data import load
        wards = load("census2011_wards")
        rows = [{
            "year": 2011,
            "dataset_key": "census2011",
            "data_type": c11["data_type"],
            "source": c11["source"],
            "licence": c11["licence"],
            "published": c11["published"],
            "total_population": sum(w["population"] for w in wards),
            "ward_count": len(wards),
        }]
    return summarize_epochs_from_rows(rows)


def point_population_provenance(
    census_ward: dict | None,
    gba_ward: dict | None,
    pop_ev: dict | None,
    extra_epochs: Sequence[dict] | None = None,
) -> dict:
    """Build explicit population provenance for a study point / grid cell."""
    c11 = REGISTRY["census2011"]
    extra = list(extra_epochs if extra_epochs is not None else load_extra_epochs())
    ev_1k = pop_ev.get(1000, {}) if pop_ev else {}
    cov = ev_1k.get("coverage")

    base_epoch = {
        "year": 2011,
        "epoch": 2011,
        "dataset_key": "census2011",
        "source": c11["source"],
        "licence": c11["licence"],
        "published": c11["published"],
        "data_type": c11["data_type"],
        "is_estimated": False,
        "observed_vs_estimated": DATA_TYPE_LABELS["official_census"],
        "provenance_label": CENSUS_2011_PROVENANCE_LABEL,
        "ward_name": census_ward["name"] if census_ward else None,
        "ward_population": census_ward["population"] if census_ward else None,
        "circle_population_1km": ev_1k.get("population_2011"),
    }

    epochs = [base_epoch]
    extra_entries = []

    for ep in extra:
        yr = int(ep["year"])
        dt = ep.get("data_type", "gridded_estimate")
        dkey = ep["dataset_key"]
        src = ep.get("source", "")
        matched_ward = None
        if gba_ward:
            matched_ward = next(
                (w for w in ep.get("wards", []) if w.get("area_id") == gba_ward["id"] or w.get("name") == gba_ward["name"]),
                None,
            )
        ep_entry = {
            "year": yr,
            "epoch": yr,
            "dataset_key": dkey,
            "source": src,
            "licence": ep["licence"],
            "published": ep.get("published"),
            "data_type": dt,
            "is_estimated": dt != "official_census",
            "observed_vs_estimated": DATA_TYPE_LABELS.get(dt, dt),
            "provenance_label": _provenance_label(yr, dt, src, dkey),
            "ward_name": matched_ward["name"] if matched_ward else None,
            "ward_population": matched_ward["population"] if matched_ward else None,
            "circle_population_1km": ev_1k.get("population_2025") if yr == 2025 else None,
        }
        epochs.append(ep_entry)
        extra_entries.append(ep_entry)

    epochs.sort(key=lambda e: e["year"])

    # Strictly matched spatial footprint growth (never subtract 198 BBMP vs 369 GBA ward totals)
    matched = ev_1k.get("matched_footprint")
    growth = None
    if matched and matched.get("growth"):
        growth = dict(matched["growth"])
        growth["from_data_type"] = "official_census"
        growth["to_data_type"] = "gridded_estimate"
        growth["footprint"] = "matched_1km_circle"

    ghs_active = bool(extra_entries) and (ev_1k.get("source") == "ghs_pop_2025" or (gba_ward is not None and load_ghs_grid() is not None))
    active = extra_entries[-1] if (extra_entries and (ghs_active or (cov is not None and cov > 0))) else base_epoch
    available_here = census_ward is not None or (cov is not None and cov > 0) or ghs_active

    if not available_here:
        return {
            "available": False,
            "year": 2011,
            "epoch": 2011,
            "dataset_key": "census2011",
            "source": c11["source"],
            "licence": c11["licence"],
            "published": c11["published"],
            "data_type": c11["data_type"],
            "is_estimated": False,
            "observed_vs_estimated": "Unavailable outside coverage",
            "provenance_label": CENSUS_2011_PROVENANCE_LABEL,
            "baseline_label": CENSUS_2011_PROVENANCE_LABEL,
            "coverage_pct": round((cov or 0.0) * 100),
            "epochs_available": len(epochs),
            "epochs": epochs,
            "growth": growth,
            "note": "Point falls outside population dataset coverage; population is reported as unavailable rather than zero.",
        }

    note_parts = [f"Active: {active['provenance_label']} (epoch {active['year']}, published {active.get('published') or 'undated'}, {active['licence']})."]
    if active["dataset_key"] == "ghs_pop_2025":
        note_parts.append(f"Baseline: {CENSUS_2011_PROVENANCE_LABEL} (retained for literacy & 2011 worker-participation ratio).")
        if growth is None:
            note_parts.append("2011–2025 growth is unavailable here because Census 2011 BBMP limits cover under 50% of this 1 km circle.")
    elif active["dataset_key"] == "census2011":
        note_parts.append("Areal-weighted from 2011 BBMP ward polygons.")

    return {
        "available": True,
        "year": active["year"],
        "epoch": active["year"],
        "dataset_key": active["dataset_key"],
        "source": active["source"],
        "licence": active["licence"],
        "published": active["published"],
        "data_type": active["data_type"],
        "is_estimated": active["is_estimated"],
        "observed_vs_estimated": active["observed_vs_estimated"],
        "provenance_label": active["provenance_label"],
        "baseline_label": CENSUS_2011_PROVENANCE_LABEL,
        "coverage_pct": round((cov or 0.0) * 100),
        "epochs_available": len(epochs),
        "epochs": epochs,
        "growth": growth,
        "note": " ".join(note_parts),
    }
