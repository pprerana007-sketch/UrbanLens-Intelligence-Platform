"""Data Confidence Score (0-10), reported separately from suitability.

For each parameter, dataset confidence is the mean of its datasets' component
scores (completeness, reliability, recency, positional accuracy, spatial
coverage), with location-specific overrides (e.g. census coverage of the 1 km
catchment, distance to the AQI station). The assessment confidence is

    sum(parameter weight x indicator coverage x dataset confidence) / sum(weights)

so unavailable parameters lower confidence instead of the rating.
"""
from __future__ import annotations

from datetime import date

from .config import CONFIG
from .datasets import REGISTRY, confidence as dataset_confidence
from .scoring import band, rnd

W = CONFIG["confidence"]["component_weights"]


def overrides_for(features: dict, live: bool) -> dict:
    o = {}
    cov = features.get("pop.coverage")
    c11_cov = features.get("pop.c11_coverage")
    o["ghs_pop_2025"] = dict(coverage=cov if cov is not None else 0.0)
    o["census2011"] = dict(coverage=(c11_cov if c11_cov is not None else cov) if (c11_cov is not None or cov is not None) else 0.0)
    d = features.get("air.station_m")
    o["aqi"] = dict(positional=max(0.0, 1 - d / 8000) if d is not None else 0.0)
    o["osm_roads"] = dict(coverage=1.0 if live else 0.0)
    o["osm_live"] = dict(coverage=1.0 if live else 0.0)
    if features.get("flood.exposure") is None:
        for k in ("flood", "drains", "water"):
            o[k] = dict(coverage=0.0)
    return o


def assess(result: dict, features: dict, live: bool = False, today: date | None = None) -> dict:
    over = overrides_for(features, live)
    cache = {k: dataset_confidence(k, W, over.get(k), today) for k in REGISTRY}
    num = den = 0.0
    rows = []
    for p in result["parameters"]:
        ds = [cache[k]["score"] / 10 for k in p["datasets"]]
        dconf = sum(ds) / len(ds) if ds else 0.0
        eff = p["coverage"] * dconf if p["score"] is not None else 0.0
        num += p["weight"] * eff
        den += p["weight"]
        rows.append(dict(key=p["key"], name=p["name"], coverage=p["coverage"], dataset_confidence=rnd(10 * dconf),
                         confidence=rnd(10 * eff), datasets=p["datasets"]))
    score = rnd(10 * num / den) if den else None
    used = sorted({k for p in result["parameters"] for k in p["datasets"]})
    outdated = [dict(key=k, name=REGISTRY[k]["name"], recency=cache[k]["components"]["recency"],
                     updated=REGISTRY[k].get("updated")) for k in used if cache[k]["components"]["recency"] < 0.5]
    incomplete = [dict(key=k, name=REGISTRY[k]["name"], coverage=cache[k]["components"]["coverage"])
                  for k in used if cache[k]["components"]["coverage"] < 0.5]
    level = band(score)["label"].replace("suitability", "confidence") if score is not None else "Not rated"
    return dict(score=score, level=level, parameters=rows,
                datasets={k: cache[k] for k in used}, outdated=outdated, incomplete=incomplete,
                note="Data confidence describes the evidence, not the location. A high rating with low confidence should be verified on site.")
