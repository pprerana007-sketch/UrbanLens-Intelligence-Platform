"""Lazy-loaded unsupervised ML intelligence lookup layer.

Loads ``urbanlens/models/ml_bundle.joblib`` on first access (automatically
running ``scripts/train_ml.py`` if the bundle does not yet exist) and exposes
read-only insights for the city summary, grid cells, and arbitrary lat/lon points.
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
                _bundle = joblib.load(BUNDLE_PATH)
            else:
                _bundle = _run_training()
    return _bundle


def clear_cache() -> None:
    """Clear the in-memory cached ML bundle."""
    global _bundle
    with _lock:
        _bundle = None


def get_ml_summary() -> dict:
    """Return summary metrics, cluster profiles, and top outlier cells."""
    bundle = _get_bundle()
    return copy.deepcopy(bundle["metrics"])


def get_cell_ml_insights(cell_id: str) -> dict | None:
    """Return ML archetype, outlier status, and top-5 similar cells for ``cell_id``."""
    bundle = _get_bundle()
    insight = bundle["cell_insights"].get(cell_id)
    return copy.deepcopy(insight) if insight is not None else None


def get_point_ml_insights(lat: float, lon: float) -> dict:
    """Snap (lat, lon) to the nearest 1 km grid cell and return its ML insights."""
    bundle = _get_bundle()
    best_meta = None
    best_dist = float("inf")
    for meta in bundle["cell_meta"]:
        d = geo.haversine(lat, lon, meta["lat"], meta["lon"])
        if d < best_dist:
            best_dist = d
            best_meta = meta
    if best_meta is None:
        raise RuntimeError("ML bundle contains no grid cells")
    insight = copy.deepcopy(bundle["cell_insights"][best_meta["cell_id"]])
    insight["distance_m"] = round(float(best_dist), 1)
    insight["query"] = {"lat": float(lat), "lon": float(lon)}
    return insight
