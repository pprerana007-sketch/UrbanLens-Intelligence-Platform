"""Train unsupervised and supervised ML intelligence models over the 1 km Bengaluru grid.

Unsupervised models (Phase 1, preserved verbatim):
1. PCA (3 components) + KMeans (best k in [3, 4, 5, 6] by silhouette score)
   for Urban Archetype Clustering.
2. IsolationForest (contamination=0.05) on the 49-feature space for
   infrastructure/hazard anomaly detection.
3. NearestNeighbors (cosine) on the 49-feature space for
   "Find Similar Bengaluru Areas".

Supervised models (Phase 2, zero-leakage Spatial Block CV + SHAP):
4. Flood Susceptibility (XGBClassifier + 5-fold Spatial Block CV + TreeExplainer)
   trained strictly on terrain, drainage, water proximity, and urban density
   features (no flood.*, flood_records, or composite scores).
5. Commercial Market-Gap (LGBMRegressor + 5-fold Spatial Block CV + TreeExplainer)
   for Food & drink, Healthcare, Groceries, and Shopping (1 km outlet counts),
   with programmatic anti-leakage assertions and out-of-fold residual z-scores.

Saves:
- ``urbanlens/models/ml_bundle.joblib``
- ``urbanlens/models/ml_metrics.json``
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import shap
from lightgbm import LGBMRegressor
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    mean_absolute_error,
    r2_score,
    roc_auc_score,
    silhouette_score,
)
from sklearn.model_selection import GroupKFold
from sklearn.neighbors import NearestNeighbors
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from urbanlens import grid, risk  # noqa: E402

MODELS_DIR = ROOT / "urbanlens" / "models"
BUNDLE_PATH = MODELS_DIR / "ml_bundle.joblib"
METRICS_PATH = MODELS_DIR / "ml_metrics.json"

RAW_FEATURES = [
    # Nearest distances (metres)
    "nearest.Metro",
    "nearest.Bus stops",
    "nearest.Rail stations",
    "nearest.Healthcare",
    "nearest.Education",
    "nearest.Parks & play",
    "nearest.Groceries",
    "nearest.Shopping",
    "nearest.Employment hubs",
    "nearest.Waste and sewage",
    "nearest.Water bodies",
    # Local facility counts & POIs
    "n1000.Metro",
    "n1000.Bus stops",
    "n1000.Healthcare",
    "n1000.Education",
    "n1000.Parks & play",
    "n1000.Food & drink",
    "n1000.Shopping",
    "n1000.Employment hubs",
    "n500.Food & drink",
    "n500.Groceries",
    "pois.n300",
    "pois.n500",
    # Flood, drainage, and water proximity
    "flood.exposure",
    "flood.flood_prone_exposure",
    "flood.waterlogging_exposure",
    "flood.n500",
    "drain.buffer_class",
    "drain.primary_m",
    "drain.secondary_m",
    "water.line_m",
    # Air quality
    "air.aqi",
    "air.station_m",
    # Population & demographics
    "cell.pop_density",
    "pop.r1000",
    "workers.r1000",
    "households.r1000",
    "pop.literacy",
]

SCORED_FEATURES = [
    "residential",
    "residential_adjusted",
    "commercial",
    "healthcare",
    "education",
    "transport",
    "environment",
    "business_density",
    "infrastructure",
]

FEATURE_NAMES = (
    RAW_FEATURES
    + [f"score.{k}" for k in SCORED_FEATURES]
    + ["flood_records", "risk.flood_level"]
)

# Strict zero-leakage allowlist for Flood Susceptibility (Model 1)
FLOOD_FEATURES = [
    "elevation_m",
    "elevation_min_m",
    "slope_deg",
    "relative_elevation_m",
    "drain.primary_m",
    "drain.secondary_m",
    "drain.buffer_class",
    "nearest.Water bodies",
    "cell.pop_density",
    "pois.n500",
    "score.business_density",
]

FLOOD_FORBIDDEN_EXACT = {
    "flood_records",
    "risk.flood_level",
    "score.residential",
    "score.residential_adjusted",
    "score.environment",
}

# Commercial Market-Gap (Model 2) configuration & strict anti-leakage pool
COMMERCIAL_TARGETS = [
    "Food & drink",
    "Healthcare",
    "Groceries",
    "Shopping",
    "Pharmacies",
    "Education",
    "Fitness",
    "Banks & ATMs",
    "Employment hubs",
]
COMMERCIAL_BASE_CONTEXT = [
    "cell.pop_density",
    "pop.r1000",
    "pop.growth_2011_2025",
    "nearest.Metro",
    "nearest.Bus stops",
    "n1000.Metro",
    "n1000.Bus stops",
    "nearest.Employment hubs",
    "n1000.Employment hubs",
    "air.aqi",
    "flood.exposure",
    "elevation_m",
]
COMMERCIAL_COMPLEMENTARY_POOL = [
    "Food & drink",
    "Healthcare",
    "Groceries",
    "Shopping",
    "Pharmacies",
    "Education",
    "Banks & ATMs",
    "Fitness",
    "Parks & play",
]

CENTROID_SUMMARY_MAP = {
    "residential_adjusted": "score.residential_adjusted",
    "commercial": "score.commercial",
    "transport": "score.transport",
    "environment": "score.environment",
    "flood_exposure": "flood.exposure",
    "air_aqi": "air.aqi",
    "pop_density": "cell.pop_density",
    "pois_n500": "pois.n500",
    "nearest_metro_m": "nearest.Metro",
    "water_line_m": "water.line_m",
}

FEATURE_LABELS = {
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
    if name in FEATURE_LABELS:
        return FEATURE_LABELS[name]
    if name.startswith("nearest."):
        return f"distance to {name[8:].lower()}"
    if name.startswith("n1000."):
        return f"{name[6:].lower()} within 1 km"
    if name.startswith("n500."):
        return f"{name[5:].lower()} within 500 m"
    return name


def assert_no_flood_leakage(feature_names: list[str]) -> None:
    """Programmatically verify the flood feature allowlist contains zero leakage."""
    if set(feature_names) != set(FLOOD_FEATURES):
        raise AssertionError(f"Flood feature list drifted from strict allowlist: {feature_names}")
    for feat in feature_names:
        if feat.startswith("flood.") or feat in FLOOD_FORBIDDEN_EXACT:
            raise AssertionError(f"Leakage detected in flood model features: {feat}")


def commercial_feature_list(target: str, include_growth: bool = True) -> list[str]:
    """Build strict anti-leakage feature list for a commercial Market-Gap target."""
    forbidden_for_target = {f"nearest.{target}", f"n1000.{target}"}
    base = [
        f
        for f in COMMERCIAL_BASE_CONTEXT
        if f not in forbidden_for_target and (include_growth or f != "pop.growth_2011_2025")
    ]
    comp = [f"n1000.{cat}" for cat in COMMERCIAL_COMPLEMENTARY_POOL if cat != target]
    feats = base + [c for c in comp if c not in base]
    assert_no_commercial_leakage(target, feats)
    return feats


def assert_no_commercial_leakage(target: str, feature_names: list[str]) -> None:
    """Programmatically assert zero target or aggregate leakage in commercial features."""
    forbidden = {
        f"nearest.{target}",
        f"n300.{target}",
        f"n500.{target}",
        f"n1000.{target}",
        f"n1500.{target}",
        "pois.n300",
        "pois.n500",
        "score.business_density",
        "score.commercial",
        f"score.{target.lower()}",
    }
    for feat in feature_names:
        if feat in forbidden or feat.startswith("score."):
            raise AssertionError(f"Leakage detected for target '{target}': {feat}")


def _spatial_block_groups(cells: list[dict], y: np.ndarray | None = None, block_width: int = 5) -> tuple[np.ndarray, int]:
    """Build 5 km x 5 km spatial block IDs, widening only if needed for binary class coverage."""
    gkf = GroupKFold(n_splits=5)
    for bw in (block_width, block_width + 1, block_width + 2, block_width - 1):
        if bw < 2:
            continue
        groups = np.asarray([f"{c['i'] // bw}_{c['j'] // bw}" for c in cells])
        if y is None or all(len(np.unique(y[va])) == 2 for _, va in gkf.split(groups, y, groups)):
            return groups, bw
    return np.asarray([f"{c['i'] // block_width}_{c['j'] // block_width}" for c in cells]), block_width


def extract_feature_matrix() -> tuple[list[dict], np.ndarray, list[str]]:
    """Build the raw numeric matrix (with NaNs for missing values) from grid cells."""
    cells = grid.cells()
    scored_by_id = {row["id"]: row for row in grid.scored("other")}
    level_index = {lvl: float(i) for i, lvl in enumerate(risk.LEVELS)}

    rows: list[list[float]] = []
    for cell in cells:
        feats = cell["features"]
        sc = scored_by_id[cell["id"]]
        vec = [np.nan if feats.get(k) is None else float(feats[k]) for k in RAW_FEATURES]
        vec.extend(np.nan if sc.get(k) is None else float(sc[k]) for k in SCORED_FEATURES)
        vec.append(float(cell.get("flood_records", 0)))
        fl = sc.get("flood_level")
        vec.append(level_index[fl] if fl in level_index else np.nan)
        rows.append(vec)

    return cells, np.asarray(rows, dtype=float), list(FEATURE_NAMES)


def _assign_cluster_labels(
    X_imputed: np.ndarray,
    X_scaled: np.ndarray,
    labels: np.ndarray,
    feature_names: list[str],
    n_clusters: int,
) -> tuple[dict[int, str], list[dict]]:
    """Assign distinct human-readable archetype labels from cluster centroids."""
    idx = {name: i for i, name in enumerate(feature_names)}
    scaled_centroids = {
        cid: X_scaled[labels == cid].mean(axis=0) for cid in range(n_clusters)
    }

    def zscore_sum(cid: int, weights: dict[str, float]) -> float:
        c = scaled_centroids[cid]
        return sum(w * float(c[idx[feat]]) for feat, w in weights.items() if feat in idx)

    remaining = set(range(n_clusters))
    cluster_labels: dict[int, str] = {}

    rules = [
        (
            "Transit-Rich Commercial Core",
            {
                "score.transport": 1.0,
                "score.commercial": 1.0,
                "pois.n500": 1.0,
                "nearest.Metro": -0.7,
            },
        ),
        (
            "Flood-Prone Dense Urban Belt",
            {
                "flood.exposure": 1.2,
                "flood_records": 0.8,
                "cell.pop_density": 0.7,
                "risk.flood_level": 0.8,
            },
        ),
        (
            "Green Established Residential",
            {
                "score.residential_adjusted": 1.0,
                "score.environment": 1.0,
                "air.aqi": -0.8,
                "flood.exposure": -0.5,
            },
        ),
        (
            "Peripheral Developing Fringe",
            {
                "pois.n500": -0.8,
                "score.commercial": -1.0,
                "score.transport": -1.0,
                "water.line_m": 0.7,
                "nearest.Metro": 0.6,
            },
        ),
    ]

    for archetype, weights in rules:
        if not remaining:
            break
        best_cid = max(remaining, key=lambda cid: zscore_sum(cid, weights))
        cluster_labels[best_cid] = archetype
        remaining.remove(best_cid)

    fallback_labels = ["Outer Suburban Residential", "Emerging Urban Corridor"]
    for idx_rem, cid in enumerate(sorted(remaining)):
        cluster_labels[cid] = fallback_labels[idx_rem % len(fallback_labels)]

    profiles = []
    for cid in range(n_clusters):
        mask = labels == cid
        raw_mean = X_imputed[mask].mean(axis=0)
        centroid_averages = {
            out_key: round(float(raw_mean[idx[feat_key]]), 2)
            for out_key, feat_key in CENTROID_SUMMARY_MAP.items()
        }
        profiles.append(
            {
                "id": int(cid),
                "label": cluster_labels[cid],
                "count": int(mask.sum()),
                "centroid_averages": centroid_averages,
            }
        )
    profiles.sort(key=lambda item: item["id"])
    return cluster_labels, profiles


def _format_outlier_reason(z_row: np.ndarray, feature_names: list[str]) -> str:
    """Build a concise explanation from the largest standardized deviations."""
    top_indices = sorted(range(len(feature_names)), key=lambda j: abs(z_row[j]), reverse=True)[:3]
    parts = []
    for j in top_indices:
        direction = "high" if z_row[j] >= 0 else "low"
        parts.append(f"{direction} {_human_feature_name(feature_names[j])} ({z_row[j]:+.1f}σ)")
    return "; ".join(parts)


def _flood_band(prob: float) -> str:
    if prob >= 0.75:
        return "High"
    if prob >= 0.50:
        return "Elevated"
    if prob >= 0.25:
        return "Moderate"
    return "Low"


def _top_shap_drivers(
    shap_row: np.ndarray,
    x_row: np.ndarray,
    feature_names: list[str],
    pos_dir: str,
    neg_dir: str,
    top_k: int = 3,
) -> list[dict]:
    order = sorted(range(len(feature_names)), key=lambda j: abs(float(shap_row[j])), reverse=True)[:top_k]
    drivers = []
    for j in order:
        sv = float(shap_row[j])
        xv = x_row[j]
        drivers.append(
            {
                "feature": feature_names[j],
                "label": _human_feature_name(feature_names[j]),
                "value": None if np.isnan(xv) else round(float(xv), 2),
                "shap_impact": round(sv, 4),
                "direction": pos_dir if sv >= 0 else neg_dir,
            }
        )
    return drivers


def _train_flood_susceptibility(cells: list[dict], scored_by_id: dict[str, dict]) -> tuple[dict, dict]:
    """Train XGBoost flood susceptibility with 5-fold Spatial Block CV + SHAP."""
    assert_no_flood_leakage(FLOOD_FEATURES)
    X_rows: list[list[float]] = []
    y_rows: list[int] = []
    for c in cells:
        f = c["features"]
        sc = scored_by_id[c["id"]]
        merged = dict(f)
        merged["score.business_density"] = sc.get("business_density")
        X_rows.append([np.nan if merged.get(k) is None else float(merged[k]) for k in FLOOD_FEATURES])
        is_pos = (c.get("flood_records", 0) > 0) or ((f.get("flood.flood_prone_exposure") or 0.0) >= 0.5)
        y_rows.append(1 if is_pos else 0)

    X = np.asarray(X_rows, dtype=float)
    y = np.asarray(y_rows, dtype=int)
    n_pos = int(y.sum())
    n_neg = int((y == 0).sum())
    print(f"Flood Susceptibility class balance: n_pos={n_pos}, n_neg={n_neg} (pos_rate={n_pos / len(y):.3f})")

    groups, bw = _spatial_block_groups(cells, y=y, block_width=5)
    gkf = GroupKFold(n_splits=5)

    imbalance = max(n_pos, n_neg) / max(1, min(n_pos, n_neg))
    spw = float(n_neg / n_pos) if imbalance > 2.0 else 1.0

    xgb_params = dict(
        n_estimators=150,
        max_depth=3,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_lambda=2.0,
        scale_pos_weight=spw,
        random_state=42,
        eval_metric="logloss",
    )

    oof_probs = np.zeros(len(y), dtype=float)
    for tr_idx, va_idx in gkf.split(X, y, groups):
        clf_cv = XGBClassifier(**xgb_params)
        clf_cv.fit(X[tr_idx], y[tr_idx])
        oof_probs[va_idx] = clf_cv.predict_proba(X[va_idx])[:, 1]

    roc_auc = round(float(roc_auc_score(y, oof_probs)), 4)
    pr_auc = round(float(average_precision_score(y, oof_probs)), 4)
    brier = round(float(brier_score_loss(y, oof_probs)), 4)

    final_clf = XGBClassifier(**xgb_params)
    final_clf.fit(X, y)
    final_probs = final_clf.predict_proba(X)[:, 1]

    explainer = shap.TreeExplainer(final_clf)
    shap_vals = np.asarray(explainer.shap_values(X), dtype=float)

    mean_abs_shap = np.abs(shap_vals).mean(axis=0)
    importances = [
        {"feature": feat, "label": _human_feature_name(feat), "mean_abs_shap": round(float(imp), 4)}
        for feat, imp in sorted(zip(FLOOD_FEATURES, mean_abs_shap), key=lambda x: -x[1])
    ]

    limitations = (
        "Trained on historical BBMP/KSRSAC flood and low-lying point locations where absence of a "
        "reported point is not guaranteed safety. Captures static terrain, storm-drain proximity, and "
        "urbanization only; excludes rainfall intensity, sewer capacity, and temporal weather—real-time "
        "flood forecasting is not implemented."
    )

    cell_preds: dict[str, dict] = {}
    band_counts = {"Low": 0, "Moderate": 0, "Elevated": 0, "High": 0}
    for i, c in enumerate(cells):
        prob = float(final_probs[i])
        band = _flood_band(prob)
        band_counts[band] += 1
        cell_preds[c["id"]] = {
            "cell_id": c["id"],
            "ward": c["ward"],
            "corporation": c["corporation"],
            "lat": c["lat"],
            "lon": c["lon"],
            "probability": round(prob, 4),
            "probability_pct": round(prob * 100.0, 1),
            "cv_probability": round(float(oof_probs[i]), 4),
            "band": band,
            "terrain": {
                "elevation_m": c["features"].get("elevation_m"),
                "elevation_min_m": c["features"].get("elevation_min_m"),
                "slope_deg": c["features"].get("slope_deg"),
                "relative_elevation_m": c["features"].get("relative_elevation_m"),
            },
            "top_drivers": _top_shap_drivers(
                shap_vals[i],
                X[i],
                FLOOD_FEATURES,
                pos_dir="increases_susceptibility",
                neg_dir="decreases_susceptibility",
            ),
        }

    metrics = {
        "model": "XGBClassifier",
        "cv_method": f"5-fold Spatial Block CV (GroupKFold, {bw} km x {bw} km blocks)",
        "n_blocks": int(len(set(groups.tolist()))),
        "n_pos": n_pos,
        "n_neg": n_neg,
        "base_rate": round(n_pos / len(y), 4),
        "scale_pos_weight": round(spw, 4),
        "roc_auc": roc_auc,
        "pr_auc": pr_auc,
        "brier_score": brier,
        "band_counts": band_counts,
        "feature_names": list(FLOOD_FEATURES),
        "feature_importances": importances,
        "limitations": limitations,
    }
    bundle_part = {
        "model": final_clf,
        "feature_names": list(FLOOD_FEATURES),
        "band_thresholds": {"Low": "<0.25", "Moderate": "0.25-0.50", "Elevated": "0.50-0.75", "High": ">=0.75"},
        "limitations": limitations,
        "metrics": metrics,
        "cells": cell_preds,
    }
    return bundle_part, metrics


def _classify_market_gap(residual_gap: float, residual_z: float) -> str:
    if residual_z >= 0.5 and residual_gap > 0:
        return "Underserved Opportunity"
    if residual_z <= -0.5 and residual_gap < 0:
        return "Saturated"
    return "Balanced Market"


def _train_commercial_market_gap(cells: list[dict]) -> tuple[dict, dict]:
    """Train LightGBM Market-Gap regressors with 5-fold Spatial Block CV + SHAP."""
    has_growth = any(c["features"].get("pop.growth_2011_2025") is not None for c in cells)
    groups, bw = _spatial_block_groups(cells, y=None, block_width=5)
    gkf = GroupKFold(n_splits=5)

    disclaimer = (
        "Structural supply-vs-expected indicator comparing out-of-fold Spatial Block CV expectations "
        "against mapped OSM outlets within 1 km. Never guarantees revenue, profit, or proven unmet demand."
    )

    bundle_models: dict[str, dict] = {}
    metrics_out: dict[str, dict] = {}

    for target in COMMERCIAL_TARGETS:
        feats = commercial_feature_list(target, include_growth=has_growth)
        X_rows: list[list[float]] = []
        y_actual: list[float] = []
        for c in cells:
            f = c["features"]
            X_rows.append([np.nan if f.get(k) is None else float(f[k]) for k in feats])
            y_actual.append(float(f.get(f"n1000.{target}") or 0.0))

        X = np.asarray(X_rows, dtype=float)
        actual = np.asarray(y_actual, dtype=float)
        y_log = np.log1p(actual)

        lgb_params = dict(
            n_estimators=180,
            max_depth=4,
            num_leaves=15,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_lambda=2.0,
            random_state=42,
            verbose=-1,
        )

        oof_log = np.zeros(len(y_log), dtype=float)
        for tr_idx, va_idx in gkf.split(X, y_log, groups):
            reg_cv = LGBMRegressor(**lgb_params)
            reg_cv.fit(X[tr_idx], y_log[tr_idx])
            oof_log[va_idx] = reg_cv.predict(X[va_idx])

        expected = np.maximum(0.0, np.expm1(oof_log))
        residual_gap = expected - actual
        gap_mean = float(residual_gap.mean())
        gap_std = float(residual_gap.std()) or 1.0
        residual_z = (residual_gap - gap_mean) / gap_std

        r2_log = round(float(r2_score(y_log, oof_log)), 4)
        r2_count = round(float(r2_score(actual, expected)), 4)
        mae_count = round(float(mean_absolute_error(actual, expected)), 4)
        mae_log = round(float(mean_absolute_error(y_log, oof_log)), 4)

        final_reg = LGBMRegressor(**lgb_params)
        final_reg.fit(X, y_log)
        explainer = shap.TreeExplainer(final_reg)
        shap_vals = np.asarray(explainer.shap_values(X), dtype=float)

        mean_abs_shap = np.abs(shap_vals).mean(axis=0)
        top_features = [
            {"feature": feat, "label": _human_feature_name(feat), "mean_abs_shap": round(float(imp), 4)}
            for feat, imp in sorted(zip(feats, mean_abs_shap), key=lambda x: -x[1])[:6]
        ]

        status_counts = {"Underserved Opportunity": 0, "Balanced Market": 0, "Saturated": 0}
        cell_preds: dict[str, dict] = {}
        for i, c in enumerate(cells):
            gap_i = float(residual_gap[i])
            z_i = float(residual_z[i])
            status = _classify_market_gap(gap_i, z_i)
            status_counts[status] += 1
            cell_preds[c["id"]] = {
                "cell_id": c["id"],
                "ward": c["ward"],
                "corporation": c["corporation"],
                "lat": c["lat"],
                "lon": c["lon"],
                "expected_outlets": round(float(expected[i]), 2),
                "actual_outlets": int(round(float(actual[i]))),
                "residual_gap": round(gap_i, 2),
                "residual_z": round(z_i, 3),
                "status": status,
                "top_drivers": _top_shap_drivers(
                    shap_vals[i],
                    X[i],
                    feats,
                    pos_dir="increases_expected_outlets",
                    neg_dir="decreases_expected_outlets",
                ),
            }

        cat_metrics = {
            "model": "LGBMRegressor",
            "target": f"log1p(n1000.{target})",
            "cv_method": f"5-fold Spatial Block CV (GroupKFold, {bw} km x {bw} km blocks)",
            "r2": r2_log,
            "r2_log": r2_log,
            "r2_count": r2_count,
            "mae": mae_count,
            "mae_count": mae_count,
            "mae_log": mae_log,
            "mean_actual": round(float(actual.mean()), 4),
            "mean_expected": round(float(expected.mean()), 4),
            "residual_mean": round(gap_mean, 4),
            "residual_std": round(gap_std, 4),
            "status_counts": status_counts,
            "feature_names": feats,
            "top_features": top_features,
            "disclaimer": disclaimer,
        }
        metrics_out[target] = cat_metrics
        bundle_models[target] = {
            "model": final_reg,
            "feature_names": feats,
            "metrics": cat_metrics,
            "disclaimer": disclaimer,
            "cells": cell_preds,
        }

    return bundle_models, metrics_out


def train_and_save(
    bundle_path: Path = BUNDLE_PATH,
    metrics_path: Path = METRICS_PATH,
) -> dict:
    """Train all ML models, persist artifacts, and return the bundle dictionary."""
    cells, X, feature_names = extract_feature_matrix()
    scored_by_id = {row["id"]: row for row in grid.scored("other")}
    n_cells, n_features = X.shape

    pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    X_scaled = pipeline.fit_transform(X)
    X_imputed = pipeline.named_steps["imputer"].transform(X)

    # 1. Urban Archetype Clustering: PCA (3 components) + KMeans k in [3, 4, 5, 6]
    pca = PCA(n_components=3, random_state=42)
    X_cluster = pca.fit_transform(X_scaled)
    pca_variance_explained = round(float(pca.explained_variance_ratio_.sum()), 4)

    k_scores: dict[int, float] = {}
    best_k = 4
    best_sil = -1.0
    best_kmeans: KMeans | None = None
    best_cluster_ids: np.ndarray | None = None

    for k in (3, 4, 5, 6):
        candidate_km = KMeans(n_clusters=k, n_init="auto", random_state=42)
        candidate_labels = candidate_km.fit_predict(X_cluster)
        candidate_sil = float(silhouette_score(X_cluster, candidate_labels))
        k_scores[k] = round(candidate_sil, 4)
        if candidate_sil > best_sil:
            best_sil = candidate_sil
            best_k = k
            best_kmeans = candidate_km
            best_cluster_ids = candidate_labels

    assert best_kmeans is not None and best_cluster_ids is not None
    kmeans = best_kmeans
    cluster_ids = best_cluster_ids
    sil_score = round(best_sil, 4)
    cluster_labels_map, cluster_profiles = _assign_cluster_labels(
        X_imputed, X_scaled, cluster_ids, feature_names, n_clusters=best_k
    )

    # 2. Infrastructure / Hazard Outlier Detection
    iso_forest = IsolationForest(contamination=0.05, random_state=42)
    iso_preds = iso_forest.fit_predict(X_scaled)
    anomaly_scores = -iso_forest.decision_function(X_scaled)

    # 3. Similar Bengaluru Areas (cosine similarity)
    nn_model = NearestNeighbors(n_neighbors=6, metric="cosine")
    nn_model.fit(X_scaled)
    distances, neighbor_indices = nn_model.kneighbors(X_scaled, n_neighbors=6)

    cell_ids = [c["id"] for c in cells]
    cell_meta = [
        {
            "cell_id": c["id"],
            "ward": c["ward"],
            "corporation": c["corporation"],
            "lat": c["lat"],
            "lon": c["lon"],
        }
        for c in cells
    ]

    cell_insights: dict[str, dict] = {}
    for i, meta in enumerate(cell_meta):
        cid = int(cluster_ids[i])
        is_outlier = bool(iso_preds[i] == -1)
        a_score = round(float(anomaly_scores[i]), 4)
        similar = []
        for dist, nb_idx in zip(distances[i], neighbor_indices[i]):
            nb_idx = int(nb_idx)
            if nb_idx == i:
                continue
            nb_meta = cell_meta[nb_idx]
            similar.append(
                {
                    "cell_id": nb_meta["cell_id"],
                    "ward": nb_meta["ward"],
                    "corporation": nb_meta["corporation"],
                    "lat": nb_meta["lat"],
                    "lon": nb_meta["lon"],
                    "similarity": round(float(1.0 - dist), 4),
                }
            )
            if len(similar) == 5:
                break
        similar.sort(key=lambda item: item["similarity"], reverse=True)

        cell_insights[meta["cell_id"]] = {
            "cell_id": meta["cell_id"],
            "ward": meta["ward"],
            "corporation": meta["corporation"],
            "lat": meta["lat"],
            "lon": meta["lon"],
            "cluster_id": cid,
            "cluster_label": cluster_labels_map[cid],
            "is_outlier": is_outlier,
            "anomaly_score": a_score,
            "similar_cells": similar,
        }

    outlier_order = np.argsort(-anomaly_scores)
    top_outliers = []
    for idx_cell in outlier_order[:10]:
        idx_cell = int(idx_cell)
        meta = cell_meta[idx_cell]
        top_outliers.append(
            {
                "cell_id": meta["cell_id"],
                "ward": meta["ward"],
                "corporation": meta["corporation"],
                "lat": meta["lat"],
                "lon": meta["lon"],
                "anomaly_score": round(float(anomaly_scores[idx_cell]), 4),
                "reason": _format_outlier_reason(X_scaled[idx_cell], feature_names),
            }
        )

    # 4. Supervised Model 1: Flood Susceptibility (XGBoost + Spatial Block CV + SHAP)
    flood_bundle, flood_metrics = _train_flood_susceptibility(cells, scored_by_id)

    # 5. Supervised Model 2: Commercial Market-Gap (LightGBM + Spatial Block CV + SHAP)
    commercial_bundle, commercial_metrics = _train_commercial_market_gap(cells)

    outlier_count = int((iso_preds == -1).sum())
    metrics = {
        "n_cells": int(n_cells),
        "n_features": int(n_features),
        "feature_names": feature_names,
        "clustering_method": "PCA(n_components=3) + KMeans",
        "pca_variance_explained": pca_variance_explained,
        "n_clusters": int(best_k),
        "k_silhouette_scores": {str(k): v for k, v in k_scores.items()},
        "silhouette_score": sil_score,
        "outlier_count": outlier_count,
        "outlier_rate": round(outlier_count / n_cells, 4) if n_cells else 0.0,
        "clusters": cluster_profiles,
        "top_outliers": top_outliers,
        "flood_susceptibility": flood_metrics,
        "commercial_market_gap": commercial_metrics,
    }

    bundle = {
        "pipeline": pipeline,
        "pca": pca,
        "kmeans": kmeans,
        "isolation_forest": iso_forest,
        "nearest_neighbors": nn_model,
        "feature_names": feature_names,
        "cell_ids": cell_ids,
        "cell_meta": cell_meta,
        "X_scaled": X_scaled,
        "X_cluster": X_cluster,
        "cluster_labels_map": cluster_labels_map,
        "cluster_profiles": cluster_profiles,
        "cell_insights": cell_insights,
        "flood_susceptibility": flood_bundle,
        "commercial_market_gap": commercial_bundle,
        "metrics": metrics,
    }

    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, bundle_path, compress=3)
    with open(metrics_path, "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, indent=2)

    return bundle


def main() -> None:
    bundle = train_and_save()
    m = bundle["metrics"]
    print(
        f"Trained unsupervised ML bundle on {m['n_cells']} cells x {m['n_features']} features | "
        f"k={m['n_clusters']} silhouette={m['silhouette_score']} | outliers={m['outlier_count']}"
    )
    fm = m["flood_susceptibility"]
    print(
        f"Flood Susceptibility (XGBoost): ROC-AUC={fm['roc_auc']} PR-AUC={fm['pr_auc']} "
        f"Brier={fm['brier_score']} (n_pos={fm['n_pos']}, n_neg={fm['n_neg']})"
    )
    for cat, cm in m["commercial_market_gap"].items():
        print(
            f"Commercial Market-Gap ({cat}): log_R2={cm['r2']} count_R2={cm['r2_count']} "
            f"count_MAE={cm['mae']} log_MAE={cm['mae_log']} mean_actual={cm['mean_actual']}"
        )
    print(f"Saved bundle -> {BUNDLE_PATH}")
    print(f"Saved metrics -> {METRICS_PATH}")


if __name__ == "__main__":
    main()
