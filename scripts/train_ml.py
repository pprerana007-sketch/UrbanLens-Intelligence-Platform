"""Train unsupervised ML intelligence models over the 1 km Bengaluru grid.

Builds a scikit-learn preprocessing pipeline (median imputation + standard scaling)
and fits three models without modifying any core UrbanLens scoring logic:
1. PCA (3 components) + KMeans (best k in [3, 4, 5, 6] by silhouette score)
   for Urban Archetype Clustering.
2. IsolationForest (contamination=0.05) on the full 49-feature space for
   infrastructure/hazard anomaly detection.
3. NearestNeighbors (cosine) on the full 49-feature space for
   "Find Similar Bengaluru Areas".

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
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.metrics import silhouette_score
from sklearn.neighbors import NearestNeighbors
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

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
    "score.business_density": "business density",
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
    "cell.pop_density": "population density",
    "pop.r1000": "1 km population",
    "workers.r1000": "1 km workers",
    "households.r1000": "1 km households",
    "pop.literacy": "literacy rate",
    "water.line_m": "water line distance",
    "drain.primary_m": "primary drain distance",
    "drain.secondary_m": "secondary drain distance",
    "drain.buffer_class": "drain buffer class",
    "pois.n300": "POIs within 300 m",
    "pois.n500": "POIs within 500 m",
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


def train_and_save(
    bundle_path: Path = BUNDLE_PATH,
    metrics_path: Path = METRICS_PATH,
) -> dict:
    """Train all ML models, persist artifacts, and return the bundle dictionary."""
    cells, X, feature_names = extract_feature_matrix()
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
    # Positive anomaly_score indicates an outlier (matches IsolationForest.predict == -1)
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
        f"Trained ML bundle on {m['n_cells']} cells x {m['n_features']} features | "
        f"k={m['n_clusters']} silhouette={m['silhouette_score']} | outliers={m['outlier_count']}"
    )
    print(f"Saved bundle -> {BUNDLE_PATH}")
    print(f"Saved metrics -> {METRICS_PATH}")


if __name__ == "__main__":
    main()
