"""Lazy-loaded unsupervised and supervised ML intelligence lookup layer.

Loads ``urbanlens/models/ml_bundle.joblib`` on first access (automatically
running ``scripts/train_ml.py`` if the bundle does not yet exist) and exposes
read-only insights for:
- Phase 1 unsupervised models: PCA+KMeans urban archetypes, IsolationForest
  outliers, and NearestNeighbors cosine similarity.
- Phase 2 supervised models: XGBoost Flood Susceptibility (+ SHAP drivers) and
  LightGBM Commercial Market-Gap (+ SHAP drivers).
"""
from __future__ import annotations

import copy
import importlib.util
import threading
from pathlib import Path

import joblib

from . import geo

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = Path(__file__).resolve().parent / "models"
BUNDLE_PATH = MODELS_DIR / "ml_bundle.joblib"
METRICS_PATH = MODELS_DIR / "ml_metrics.json"
TRAIN_SCRIPT = ROOT / "scripts" / "train_ml.py"

_lock = threading.Lock()
_bundle: dict | None = None

TRAINED_COMMERCIAL_CATEGORIES = (
    "Food & drink",
    "Healthcare",
    "Groceries",
    "Shopping",
    "Pharmacies",
    "Education",
    "Fitness",
    "Banks & ATMs",
    "Employment hubs",
)

COMMERCIAL_TO_ML_MAP = {
    "restaurant": {
        "ml_category": "Food & drink",
        "proxy_type": "direct",
        "note": "Direct match to bundled OSM Food & drink outlets.",
    },
    "healthcare": {
        "ml_category": "Healthcare",
        "proxy_type": "direct",
        "note": "Direct match to bundled OSM Healthcare facilities.",
    },
    "grocery": {
        "ml_category": "Groceries",
        "proxy_type": "direct",
        "note": "Direct match to bundled OSM Groceries outlets.",
    },
    "pharmacy": {
        "ml_category": "Pharmacies",
        "proxy_type": "direct",
        "note": "Direct match to bundled OSM Pharmacies.",
    },
    "education": {
        "ml_category": "Education",
        "proxy_type": "direct",
        "note": "Direct match to bundled OSM Education institutions.",
    },
    "fitness": {
        "ml_category": "Fitness",
        "proxy_type": "direct",
        "note": "Direct match to bundled OSM Fitness centres.",
    },
    "supermarket": {
        "ml_category": "Groceries",
        "proxy_type": "grouped_osm",
        "note": "Proxy model: Groceries (bundled OSM groups supermarkets, convenience stores, and greengrocers).",
    },
    "retail": {
        "ml_category": "Shopping",
        "proxy_type": "partial_osm",
        "note": "Proxy model: Shopping (malls and department stores; Clothing & retail tags require a live Overpass refresh).",
    },
    "office": {
        "ml_category": "Employment hubs",
        "proxy_type": "domain_proxy",
        "note": "Proxy model: Employment hubs (mapped commercial and industrial zones; Office tags require a live Overpass refresh).",
    },
    "electronics": {
        "ml_category": "Shopping",
        "proxy_type": "domain_proxy",
        "note": "Proxy model: Shopping (malls and department stores; Electronics tags require a live Overpass refresh).",
    },
    "salon": {
        "ml_category": "Fitness",
        "proxy_type": "domain_proxy",
        "note": "Proxy model: Fitness (neighbourhood discretionary lifestyle venues; Salon & beauty tags require a live Overpass refresh).",
    },
    "other": {
        "ml_category": "Banks & ATMs",
        "proxy_type": "domain_proxy",
        "note": "Proxy model: Banks & ATMs (general commercial corridor activity proxy).",
    },
}

_FEATURE_LABELS = {
    "score.residential_adjusted": "risk-adjusted residential score",
    "score.residential": "residential suitability",
    "score.commercial": "commercial suitability",
    "score.transport": "transport score",
    "score.environment": "environment score",
    "score.business_density": "business density (/km²)",
    "score.healthcare": "healthcare score",
    "score.education": "education score",
    "score.infrastructure": "civic infrastructure score",
    "flood.exposure": "flood exposure index",
    "flood.flood_prone_exposure": "flood-prone exposure",
    "flood.waterlogging_exposure": "waterlogging exposure",
    "flood.n500": "nearby flood points (500 m)",
    "flood_records": "flood records count",
    "risk.flood_level": "flood risk level",
    "air.aqi": "air quality index (AQI)",
    "air.station_m": "distance to air monitor",
    "cell.pop_density": "population density (GHS-POP 2025)",
    "pop.r1000": "1 km population (GHS-POP 2025)",
    "pop.growth_2011_2025": "2011–2025 population growth (%)",
    "workers.r1000": "1 km workers",
    "households.r1000": "1 km households",
    "pop.literacy": "literacy rate",
    "water.line_m": "water line distance",
    "drain.primary_m": "primary drain distance (m)",
    "drain.secondary_m": "secondary drain distance (m)",
    "drain.buffer_class": "drain buffer class",
    "pois.n300": "POIs within 300 m",
    "pois.n500": "POIs within 500 m",
    "elevation_m": "mean elevation (m)",
    "elevation_min_m": "minimum elevation (m)",
    "slope_deg": "terrain slope (°)",
    "relative_elevation_m": "relative elevation vs 3x3 neighbours (m)",
}


def _human_feature_name(name: str) -> str:
    if name in _FEATURE_LABELS:
        return _FEATURE_LABELS[name]
    if name.startswith("nearest."):
        return f"distance to {name[8:].lower()}"
    if name.startswith("n1000."):
        return f"{name[6:].lower()} within 1 km"
    if name.startswith("n500."):
        return f"{name[5:].lower()} within 500 m"
    return name


def _format_outlier_reason(bundle: dict, cell_id: str) -> str | None:
    """Compute standardized feature deviation explanation for an outlier cell."""
    index_map = bundle.get("_cell_index_map")
    if index_map is None:
        index_map = {cid: idx for idx, cid in enumerate(bundle.get("cell_ids", []))}
        bundle["_cell_index_map"] = index_map
    idx = index_map.get(cell_id)
    if idx is None or "X_scaled" not in bundle or "feature_names" not in bundle:
        return None
    z_row = bundle["X_scaled"][idx]
    feature_names = bundle["feature_names"]
    top_indices = sorted(range(len(feature_names)), key=lambda j: abs(z_row[j]), reverse=True)[:3]
    parts = []
    for j in top_indices:
        direction = "high" if z_row[j] >= 0 else "low"
        parts.append(f"{direction} {_human_feature_name(feature_names[j])} ({z_row[j]:+.1f}σ)")
    return "; ".join(parts)


def _enrich_cell_insight(bundle: dict, cell_id: str) -> dict | None:
    insight = bundle["cell_insights"].get(cell_id)
    if insight is None:
        return None
    out = copy.deepcopy(insight)
    if out.get("is_outlier") and not out.get("reason"):
        out["reason"] = _format_outlier_reason(bundle, cell_id)
    elif not out.get("is_outlier"):
        out.setdefault("reason", None)
    return out


def _run_training() -> dict:
    spec = importlib.util.spec_from_file_location("urbanlens_train_ml", TRAIN_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load training script at {TRAIN_SCRIPT}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.train_and_save(bundle_path=BUNDLE_PATH, metrics_path=METRICS_PATH)


def _get_bundle() -> dict:
    global _bundle
    if _bundle is not None:
        return _bundle
    with _lock:
        if _bundle is None:
            if BUNDLE_PATH.exists():
                loaded = joblib.load(BUNDLE_PATH)
                if (
                    "flood_susceptibility" in loaded
                    and "commercial_market_gap" in loaded
                    and all(cat in loaded["commercial_market_gap"] for cat in TRAINED_COMMERCIAL_CATEGORIES)
                ):
                    _bundle = loaded
                else:
                    _bundle = _run_training()
            else:
                _bundle = _run_training()
    return _bundle


def clear_cache() -> None:
    """Clear the in-memory cached ML bundle."""
    global _bundle
    with _lock:
        _bundle = None


def get_health_status() -> dict:
    """Return loaded ML bundle health status without forcing full training when absent."""
    bundle_exists = BUNDLE_PATH.exists()
    metrics_exists = METRICS_PATH.exists()
    loaded = _bundle is not None
    if not loaded and bundle_exists:
        _get_bundle()
        loaded = _bundle is not None
    n_cells = len(_bundle["cell_ids"]) if _bundle is not None else None
    return {
        "loaded": loaded,
        "bundle_exists": bundle_exists,
        "metrics_exists": metrics_exists,
        "n_cells": n_cells,
        "models": 5 if loaded else 0,
    }


def _snap_cell(bundle: dict, lat: float, lon: float) -> tuple[dict, float]:
    best_meta = None
    best_dist = float("inf")
    for meta in bundle["cell_meta"]:
        d = geo.haversine(lat, lon, meta["lat"], meta["lon"])
        if d < best_dist:
            best_dist = d
            best_meta = meta
    if best_meta is None:
        raise RuntimeError("ML bundle contains no grid cells")
    return best_meta, best_dist


def get_ml_summary() -> dict:
    """Return summary metrics, cluster profiles, and top outlier cells."""
    bundle = _get_bundle()
    return copy.deepcopy(bundle["metrics"])


def get_ml_cells() -> dict:
    """Return cluster assignments and outlier flags for all 714 grid cells."""
    bundle = _get_bundle()
    metrics = bundle["metrics"]
    return {
        "n_cells": int(metrics["n_cells"]),
        "clusters": [
            {"id": c["id"], "label": c["label"], "count": c["count"]}
            for c in metrics["clusters"]
        ],
        "cells": [
            {
                "cell_id": ins["cell_id"],
                "ward": ins["ward"],
                "corporation": ins["corporation"],
                "lat": ins["lat"],
                "lon": ins["lon"],
                "cluster_id": ins["cluster_id"],
                "cluster_label": ins["cluster_label"],
                "is_outlier": ins["is_outlier"],
                "anomaly_score": ins["anomaly_score"],
            }
            for ins in bundle["cell_insights"].values()
        ],
    }


def get_cell_ml_insights(cell_id: str) -> dict | None:
    """Return ML archetype, outlier status, and top-5 similar cells for ``cell_id``."""
    bundle = _get_bundle()
    return _enrich_cell_insight(bundle, cell_id)


def get_point_ml_insights(lat: float, lon: float) -> dict:
    """Snap (lat, lon) to the nearest 1 km grid cell and return its ML insights."""
    bundle = _get_bundle()
    best_meta, best_dist = _snap_cell(bundle, lat, lon)
    insight = _enrich_cell_insight(bundle, best_meta["cell_id"])
    if insight is None:
        raise RuntimeError(f"Missing ML insight for cell {best_meta['cell_id']}")
    insight["distance_m"] = round(float(best_dist), 1)
    insight["query"] = {"lat": float(lat), "lon": float(lon)}
    return insight


def get_flood_susceptibility_by_cell(cell_id: str) -> dict | None:
    """Return precomputed XGBoost flood susceptibility & SHAP drivers for a grid cell."""
    bundle = _get_bundle()
    flood_part = bundle["flood_susceptibility"]
    rec = flood_part["cells"].get(cell_id)
    if rec is None:
        return None
    m = flood_part["metrics"]
    out = copy.deepcopy(rec)
    out.update(
        {
            "evidence_type": "model_based_susceptibility",
            "model": "XGBoost Classifier (Spatial Block CV + SHAP)",
            "cv_metrics": {
                "roc_auc": m["roc_auc"],
                "pr_auc": m["pr_auc"],
                "brier_score": m["brier_score"],
                "n_pos": m["n_pos"],
                "n_neg": m["n_neg"],
                "cv_method": m["cv_method"],
            },
            "limitations": m["limitations"],
            "real_time_forecast_available": False,
            "forecast_note": "Real-time flood forecasting is not implemented. Outputs represent static spatial susceptibility only, not a confirmed flood forecast.",
        }
    )
    return out


def get_flood_susceptibility(lat: float, lon: float) -> dict:
    """Return XGBoost Flood Susceptibility + top 3 SHAP drivers for the nearest 1 km cell."""
    bundle = _get_bundle()
    best_meta, best_dist = _snap_cell(bundle, lat, lon)
    res = get_flood_susceptibility_by_cell(best_meta["cell_id"])
    if res is None:
        raise RuntimeError(f"Missing flood susceptibility for cell {best_meta['cell_id']}")
    res["distance_m"] = round(float(best_dist), 1)
    res["query"] = {"lat": float(lat), "lon": float(lon)}
    return res


def get_flood_susceptibility_map() -> dict[str, dict]:
    """Return lightweight flood susceptibility probabilities and bands keyed by cell_id."""
    bundle = _get_bundle()
    return {
        cid: {
            "probability": rec["probability"],
            "probability_pct": rec["probability_pct"],
            "band": rec["band"],
        }
        for cid, rec in bundle["flood_susceptibility"]["cells"].items()
    }


def resolve_commercial_category(category: str) -> tuple[str, dict]:
    """Resolve an UrbanLens commercial key or trained OSM category to its ML mapping."""
    cat = (category or "").strip()
    if cat in TRAINED_COMMERCIAL_CATEGORIES:
        return cat, {
            "ml_category": cat,
            "proxy_type": "direct",
            "note": f"Direct match to bundled OSM {cat} establishments.",
        }
    lowered = cat.lower()
    if lowered in COMMERCIAL_TO_ML_MAP:
        return lowered, COMMERCIAL_TO_ML_MAP[lowered]
    for ml_cat in TRAINED_COMMERCIAL_CATEGORIES:
        if ml_cat.lower() == lowered:
            return ml_cat, {
                "ml_category": ml_cat,
                "proxy_type": "direct",
                "note": f"Direct match to bundled OSM {ml_cat} establishments.",
            }
    raise KeyError(category)


def get_commercial_gap(lat: float, lon: float, category: str) -> dict:
    """Return LightGBM Commercial Market-Gap + SHAP drivers for the nearest 1 km cell."""
    resolved_key, mapping = resolve_commercial_category(category)
    bundle = _get_bundle()
    best_meta, best_dist = _snap_cell(bundle, lat, lon)
    ml_cat = mapping["ml_category"]

    if ml_cat is None:
        return {
            "supported": False,
            "status": "unsupported",
            "category": resolved_key,
            "mapped_category": None,
            "proxy_type": mapping["proxy_type"],
            "proxy_note": mapping["note"],
            "cell_id": best_meta["cell_id"],
            "ward": best_meta["ward"],
            "corporation": best_meta["corporation"],
            "lat": best_meta["lat"],
            "lon": best_meta["lon"],
            "distance_m": round(float(best_dist), 1),
            "query": {"lat": float(lat), "lon": float(lon)},
            "trained_categories": list(TRAINED_COMMERCIAL_CATEGORIES),
            "category_mapping": COMMERCIAL_TO_ML_MAP,
            "disclaimer": (
                f"{mapping['note']} Structural supply-vs-expected indicators are only available "
                "for Food & drink (restaurant), Healthcare (healthcare), Groceries (grocery/supermarket), "
                "and Shopping (retail proxy). Never implies revenue, profit, or proven unmet demand."
            ),
        }

    cat_bundle = bundle["commercial_market_gap"][ml_cat]
    rec = copy.deepcopy(cat_bundle["cells"][best_meta["cell_id"]])
    m = cat_bundle["metrics"]
    rec.update(
        {
            "supported": True,
            "category": resolved_key,
            "mapped_category": ml_cat,
            "proxy_type": mapping["proxy_type"],
            "proxy_note": mapping["note"],
            "distance_m": round(float(best_dist), 1),
            "query": {"lat": float(lat), "lon": float(lon)},
            "model": "LightGBM Regressor (Spatial Block CV + SHAP)",
            "cv_metrics": {
                "r2": m["r2"],
                "r2_count": m["r2_count"],
                "mae": m["mae"],
                "mae_log": m["mae_log"],
                "mean_actual": m["mean_actual"],
                "mean_expected": m["mean_expected"],
                "cv_method": m["cv_method"],
            },
            "trained_categories": list(TRAINED_COMMERCIAL_CATEGORIES),
            "category_mapping": COMMERCIAL_TO_ML_MAP,
            "disclaimer": m["disclaimer"],
        }
    )
    return rec
