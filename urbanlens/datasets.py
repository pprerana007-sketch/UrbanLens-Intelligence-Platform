"""Dataset registry: provenance, coverage, limitations and confidence components.

Every analytical output names the datasets it used. Confidence components are
documented judgements (0-1) except recency, which is computed from the dataset
date at request time. Edit this file when a dataset is replaced or refreshed.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

REGISTRY = {
    "osm": dict(
        name="OpenStreetMap named places (bundled extract)",
        source="OpenStreetMap contributors via Overpass, ODbL",
        url="https://www.openstreetmap.org/copyright",
        collected="2026-11-12", updated="2026-11-12", half_life_days=365,
        coverage="Bengaluru urban bounding box (12.72-13.23 N, 77.38-77.95 E)",
        attributes="Name, category (22 groups), coordinates, optional address, phone and opening hours",
        limitations="Crowd-mapped. Only named features are included. Coverage is uneven between core and peripheral areas; one site may appear as several features. Hospital/clinic and supermarket/convenience subtypes are grouped.",
        components=dict(completeness=0.7, reliability=0.75, positional=0.85, coverage=0.8),
        evidence="observation"),
    "osm_roads": dict(
        name="OpenStreetMap road geometry (live snapshot)",
        source="OpenStreetMap contributors via Overpass, ODbL",
        url="https://wiki.openstreetmap.org/wiki/Overpass_API",
        collected=None, updated=None, half_life_days=365,
        coverage="Only localities refreshed from OpenStreetMap in this installation (1.5 km around the centre)",
        attributes="Road length by class, nearest arterial road",
        limitations="Not bundled. Available after 'Refresh from OpenStreetMap' for a locality centre. Grid cells and arbitrary points do not have road metrics.",
        components=dict(completeness=0.8, reliability=0.75, positional=0.9, coverage=0.0),
        evidence="observation"),
    "osm_live": dict(
        name="OpenStreetMap parking, retail, salon, electronics and office tags (live snapshot)",
        source="OpenStreetMap contributors via Overpass, ODbL",
        url="https://wiki.openstreetmap.org/wiki/Overpass_API",
        collected=None, updated=None, half_life_days=365,
        coverage="Only localities refreshed from OpenStreetMap in this installation",
        attributes="Named parking, clothing, electronics, salon and office features",
        limitations="These tags are not in the bundled extract. Unnamed parking is excluded by the named-feature query.",
        components=dict(completeness=0.5, reliability=0.7, positional=0.85, coverage=0.0),
        evidence="observation"),
    "census2011": dict(
        name="Census of India 2011 ward population (198 BBMP wards)",
        source="Census of India 2011 Primary Census Abstract merged to BBMP ward polygons by S. Sen (github.com/suvajit/opendata), CC BY-SA 3.0",
        url="https://github.com/suvajit/opendata/tree/master/BBMP/data",
        collected="2011-03-01", updated="2011-03-01", half_life_days=3650,
        coverage="BBMP 2011 limits (198 wards, ~712 km²). Areas outside are unavailable, not zero.",
        attributes="Population, households, workers, literate persons, ward area",
        limitations="Fifteen years old; fast-growing peripheral wards have changed substantially. Values are spread across space by areal weighting, which assumes even density inside each ward.",
        components=dict(completeness=0.95, reliability=0.95, positional=0.7, coverage=0.85),
        evidence="observation"),
    "flood": dict(
        name="Published flood, flood-prone and low-lying points",
        source="BBMP / KSRSAC via OpenCity; coordinates compiled by Neer Vazhvu",
        url="https://data.opencity.in/dataset/flooding-locations-in-bengaluru-urban",
        collected=None, updated="2025-01-01", half_life_days=1825,
        coverage="BBMP area; 398 point records",
        attributes="Name, record type (vulnerable point, flood-prone locality, low-lying area), coordinates",
        limitations="Undated screening records without depth, frequency or extent. A locality name is represented by one point. Absence of a record is not evidence of safety.",
        components=dict(completeness=0.6, reliability=0.8, positional=0.6, coverage=0.75),
        evidence="historical_observation"),
    "drains": dict(
        name="Primary and secondary storm-water drains",
        source="KSRSAC via OpenCity and Neer Vazhvu",
        url="https://www.neervazhvu.org/bangalore/flood-risk",
        collected=None, updated="2025-01-01", half_life_days=1825,
        coverage="BBMP area; 1,033 simplified line segments",
        attributes="Drain class and simplified geometry",
        limitations="Simplified for display; no capacity, condition or tertiary drains. Buffer screening uses 50 m (primary) and 35 m (secondary) and is not a survey.",
        components=dict(completeness=0.6, reliability=0.75, positional=0.6, coverage=0.75),
        evidence="observation"),
    "water": dict(
        name="BWSSB water supply lines (simplified subset)",
        source="BWSSB maps via OpenCity, public domain; converted by the water-stress dashboard project",
        url="https://data.opencity.in/dataset/bwssb-water-supply-lines-map-of-bengaluru",
        collected=None, updated="2024-01-01", half_life_days=1825,
        coverage="Core BWSSB service area; 6,926 simplified line segments",
        attributes="Line geometry only",
        limitations="Mapped proximity does not establish connection eligibility, supply hours or water availability.",
        components=dict(completeness=0.55, reliability=0.7, positional=0.6, coverage=0.65),
        evidence="observation"),
    "aqi": dict(
        name="CPCB / KSPCB air-quality station readings",
        source="Bengaluru Smart City public AQI feed",
        url="https://www.opendata.benscl.com/wss/getaqidata.htm",
        collected="2026-11-09", updated="2026-11-09", half_life_days=30,
        coverage="11 monitoring stations; values apply at the station and timestamp",
        attributes="Station, agency, AQI, observation time",
        limitations="One snapshot per station (6-9 Nov 2026), not an annual average. Interpolating to a location is approximate; confidence falls with station distance.",
        components=dict(completeness=0.4, reliability=0.9, positional=0.5, coverage=0.5),
        evidence="historical_observation"),
    "wards": dict(
        name="GBA ward boundaries (2025 delimitation)",
        source="GBA ward lookup and Civic Data Commons boundary layer",
        url="https://data.kaun.city/bengaluru/wards/",
        collected="2025-01-01", updated="2025-01-01", half_life_days=3650,
        coverage="369 wards across five corporations",
        attributes="Ward name, number, corporation, simplified polygon",
        limitations="Simplified for display and point-in-polygon screening.",
        components=dict(completeness=0.95, reliability=0.9, positional=0.8, coverage=0.95),
        evidence="observation"),
    "heat": dict(
        name="Urban heat (land surface temperature)",
        source="Not bundled. Integration point: urbanlens/public/heat.json.gz with cell-level LST from Landsat 8/9 or MODIS.",
        url="https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products",
        collected=None, updated=None, half_life_days=365,
        coverage="Unavailable", attributes="Land surface temperature by grid cell",
        limitations="Not available in this installation. Heat exposure is reported as unavailable.",
        components=dict(completeness=0.0, reliability=0.0, positional=0.0, coverage=0.0),
        evidence="unavailable", available=False),
}

EVIDENCE_TYPES = {
    "proximity_screening": "Proximity-based screening",
    "historical_observation": "Historical observation",
    "model_prediction": "Model-based prediction",
    "validated_forecast": "Validated forecast",
    "observation": "Mapped observation",
    "unavailable": "Unavailable",
}


def recency(key: str, today: date | None = None) -> float:
    meta = REGISTRY[key]
    stamp = meta.get("updated")
    if not stamp:
        return 0.5
    today = today or datetime.now(timezone.utc).date()
    age = max(0, (today - date.fromisoformat(stamp[:10])).days)
    return round(0.5 ** (age / meta["half_life_days"]), 3)


def confidence(key: str, weights: dict, overrides: dict | None = None, today: date | None = None) -> dict:
    """Return component scores (0-1) and a 0-10 dataset confidence."""
    meta = REGISTRY[key]
    comp = dict(meta["components"], recency=recency(key, today))
    if overrides:
        comp.update(overrides)
    total = sum(weights.values())
    value = sum(comp[k] * w for k, w in weights.items()) / total
    return dict(components={k: round(v, 3) for k, v in comp.items()}, score=round(10 * value, 1))


def describe(today: date | None = None):
    from .config import CONFIG
    weights = CONFIG["confidence"]["component_weights"]
    out = []
    for key, meta in REGISTRY.items():
        row = {k: v for k, v in meta.items() if k != "components"}
        row["key"] = key
        row["evidence_label"] = EVIDENCE_TYPES[meta["evidence"]]
        row["confidence"] = confidence(key, weights, today=today)
        row["available"] = meta.get("available", True)
        out.append(row)
    return out
